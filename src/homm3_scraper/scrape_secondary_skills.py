"""Scrape the HoMM3 secondary skills from heroes.thelazy.net into
output/secondarySkills.json, and download the image of each skill level into
output/images/secondarySkills."""

import logging
import re
import urllib.parse

from homm3_scraper.models import SecondarySkill, SkillLevel
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    PAGE_ERRORS,
    Dataset,
    cell_text,
    download_image,
    fetch_item_page,
    fetch_soup,
    find_header_table,
    find_text_link,
    image_filename,
    is_sod_only,
    remove_sod_content,
    warn_unused,
)

PAGE_URL = f"{BASE_URL}/index.php/Secondary_skill"
# Folder of the images, relative to the output directory as in the JSON.
IMAGE_PATH = "images/secondarySkills"

# Header of the table listing the skills, on the right of the page.
LIST_HEADER = "Secondary Skills"
LEVELS = ("Basic", "Advanced", "Expert")

# Descriptions to save instead of the wiki's, by skill and level. Each is part of the
# wiki's description: the rest repeats the Basic level word for word.
DESCRIPTIONS = {
    ("Artillery", "Advanced"): (
        "The Ballista shoots twice and has a 75% chance to inflict 200% base Damage. "
        "The Cannon has an increased chance to hit fortifications and inflicts 200% base "
        "Damage to creatures."
    ),
    ("Artillery", "Expert"): (
        "The Ballista shoots twice and has a 100% chance to inflict 200% base Damage. "
        "The Cannon precisely hits fortifications at maximum Damage and inflicts 300% base "
        "Damage to creatures."
    ),
}

logger = logging.getLogger(__name__)


def parse_description(td, level: str) -> str:
    """Convert a level's cell to text, with a newline for each <br> or paragraph.

    The cell reads "<b>Basic:</b> description", where the description continues the
    level's name, so it starts in lowercase.
    """
    label = td.find("b")
    if label is None or label.get_text(strip=True) != f"{level}:":
        raise ValueError(f"expected {level} level, found {label}")
    label.extract()
    # Ranges are written either way, e.g. "level 1 – 3" and "level 1–4"; use the latter.
    text = re.sub(r"(?<=\d) *([–-]) *(?=\d)", r"\1", cell_text(td))
    if not text:
        raise ValueError(f"{level} level has no description")
    return text[0].upper() + text[1:]


def parse_skill_page(soup, name: str, page_url) -> tuple[list[SkillLevel], dict[str, str]]:
    """Parse the skill's table into its levels, and a mapping of image file to URL."""
    table = find_header_table(soup, name, page_url)
    # Content that differs between editions is given for both; keep Horn of the Abyss.
    remove_sod_content(table)

    rows = [tr for tr in table.find_all("tr") if tr.find("td", recursive=False)]
    if len(rows) != len(LEVELS):
        raise ValueError(f"expected {len(LEVELS)} levels, found {len(rows)}")

    levels = []
    image_urls = {}
    for level, tr in zip(LEVELS, rows, strict=True):
        image_td, description_td = tr.find_all("td", recursive=False)
        image_path = image_td.find("img", src=True)["src"]
        image_file = f"{IMAGE_PATH}/{image_filename(image_path)}"
        image_urls[image_file] = urllib.parse.urljoin(BASE_URL, image_path)
        description = parse_description(description_td, level)
        if replacement := DESCRIPTIONS.get((name, level)):
            # A wiki edit may have made the replacement out of date.
            if replacement not in description:
                logger.warning(
                    "%s %s description on the wiki no longer contains its replacement: %s",
                    level,
                    name,
                    description,
                )
            description = replacement
        levels.append(SkillLevel(level=level, description=description, image_file=image_file))
    return levels, image_urls


def scrape(session, limit=None) -> list[SecondarySkill]:
    table = find_header_table(fetch_soup(session, PAGE_URL), LIST_HEADER, PAGE_URL)
    rows = [tr for tr in table.find_all("tr") if tr.find("td", recursive=False)][:limit]

    skills: list[SecondarySkill] = []
    for number, tr in enumerate(rows, start=1):
        link = find_text_link(tr)
        if link is None:
            DATASET.skip_row(number, "it has no link")
            continue
        name = link.get_text(strip=True)
        if is_sod_only(tr):
            DATASET.log_row("IGNORED", number, f"{name} (SoD)")
            continue

        url = urllib.parse.urljoin(BASE_URL, link["href"])
        try:
            levels, image_urls = parse_skill_page(fetch_item_page(session, url), name, url)
        except PAGE_ERRORS as exc:
            DATASET.skip_row(number, f"could not fetch or parse {url}: {exc}", name)
            continue

        skills.append(SecondarySkill(name=name, url=url, levels=levels))
        DATASET.log_row("PROCESSED", number, name)
        for image_file, image_url in image_urls.items():
            download_image(session, image_url, OUTPUT_DIR / image_file)

    if limit is None:
        saved = {(skill.name, level.level) for skill in skills for level in skill.levels}
        warn_unused("DESCRIPTIONS", DESCRIPTIONS, saved)
    return skills


DATASET = Dataset(
    name="secondary-skills",
    label="secondary skills",
    json_key="secondarySkills",
    image_path=IMAGE_PATH,
    log_emoji="🎓",
    log_tag="SECONDARY_SKILL",
    scrape=scrape,
)
