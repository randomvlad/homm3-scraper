"""Scrape the HoMM3 secondary skills from heroes.thelazy.net into
output/secondarySkills.json, and download the image of each skill level into
output/images/secondarySkills."""

import logging
import re
import time
import urllib.parse
from pathlib import Path

from homm3_scraper.models import SecondarySkill, SkillLevel
from homm3_scraper.wiki import (
    BASE_URL,
    EDITION_ICONS,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
)

PAGE_URL = f"{BASE_URL}/index.php/Secondary_skill"
IMAGE_DIR = OUTPUT_DIR / "images" / "secondarySkills"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

# Header of the table listing the skills, on the right of the page.
LIST_HEADER = "Secondary Skills"
LEVELS = ("Basic", "Advanced", "Expert")
# Seconds to wait before fetching each skill's page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 1.0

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

# Prefix of the log line for each table row, e.g. "🎓 [SECONDARY_SKILL: PROCESSED #1]".
LOG_TAG = "SECONDARY_SKILL"
LOG_EMOJI = "🎓"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole rows and text.
SOD_ONLY = "onlysod"

logger = logging.getLogger(__name__)


def find_header_table(soup, header: str, page_url):
    """Return the first table whose header row reads header."""
    for table in soup.select("#mw-content-text table"):
        th = table.find("th")
        if th and th.get_text(strip=True) == header:
            return table
    raise ValueError(f"No table headed {header} found at {page_url}")


def parse_description(td, level: str) -> str:
    """Convert a level's cell to text, with a newline for each <br> or paragraph.

    The cell reads "<b>Basic:</b> description", where the description continues the
    level's name, so it starts in lowercase.
    """
    label = td.find("b")
    if label is None or label.get_text(strip=True) != f"{level}:":
        raise ValueError(f"expected {level} level, found {label}")
    label.extract()
    # Edition icons follow the text they apply to.
    for img in td.find_all("img", alt=EDITION_ICONS):
        img.extract()

    parts = []
    for node in td.descendants:
        if node.name in ("br", "p"):
            parts.append("\n")
        elif isinstance(node, str):
            # Newlines in the HTML source are not line breaks.
            parts.append(re.sub(r"\s+", " ", node))
    # Dropped icons can leave a space behind, e.g. "by 20% ."
    text = re.sub(r" +(?=[.,;])", "", "".join(parts))
    # Ranges are written either way, e.g. "level 1 – 3" and "level 1–4"; use the latter.
    text = re.sub(r"(?<=\d) *([–-]) *(?=\d)", r"\1", text)
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    text = "\n".join(line for line in lines if line)
    if not text:
        raise ValueError(f"{level} level has no description")
    return text[0].upper() + text[1:]


def parse_skill_page(soup, name: str, page_url) -> tuple[list[SkillLevel], dict[str, str]]:
    """Parse the skill's table into its levels, and a mapping of image file to URL."""
    table = find_header_table(soup, name, page_url)
    # Content that differs between editions is given for both; keep Horn of the Abyss.
    for tag in table.select(f".{SOD_ONLY}"):
        tag.extract()

    rows = [tr for tr in table.find_all("tr") if tr.find("td", recursive=False)]
    if len(rows) != len(LEVELS):
        raise ValueError(f"expected {len(LEVELS)} levels, found {len(rows)}")

    levels = []
    image_urls = {}
    for level, tr in zip(LEVELS, rows, strict=True):
        image_td, description_td = tr.find_all("td", recursive=False)
        image_path = image_td.find("img", src=True)["src"]
        image_file = f"{IMAGE_PATH}/{Path(urllib.parse.unquote(image_path)).name}"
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
        # The text link comes after the skill's icon, and before any edition icon.
        link = next((a for a in tr.find_all("a", href=True) if a.get_text(strip=True)), None)
        if link is None:
            logger.warning("Skipped row #%s, it has no link", number)
            continue
        name = link.get_text(strip=True)
        if SOD_ONLY in tr.get("class", []):
            logger.info("%s [%s: IGNORED #%s] %s (SoD)", LOG_EMOJI, LOG_TAG, number, name)
            continue

        url = urllib.parse.urljoin(BASE_URL, link["href"])
        time.sleep(PAGE_DELAY)
        try:
            levels, image_urls = parse_skill_page(fetch_soup(session, url), name, url)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s (%s), could not parse %s: %s", number, name, url, exc)
            continue

        skills.append(SecondarySkill(name=name, url=url, levels=levels))
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, name)
        for image_file, image_url in image_urls.items():
            download_image(session, image_url, OUTPUT_DIR / image_file)
    return skills


DATASET = Dataset(
    name="secondary-skills",
    label="secondary skills",
    json_key="secondarySkills",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
