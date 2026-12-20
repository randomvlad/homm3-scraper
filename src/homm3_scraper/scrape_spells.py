"""Scrape the HoMM3 spells from heroes.thelazy.net into output/spells.json, and download
the image of each spell into output/images/spells."""

import logging
import time
import urllib.parse
from pathlib import Path

from homm3_scraper.models import Spell, SpellEffect
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    cell_text,
    download_image,
    fetch_soup,
    find_header_table,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_spells"
IMAGE_DIR = OUTPUT_DIR / "images" / "spells"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

# Spell type of the table under each section of the list page, by the section's id.
SECTIONS = {
    "Combat_Damage_Spells": "Combat Damage",
    "Combat_Utility_Spells": "Combat Utility",
    "Adventure_Map_Spells": "Adventure Map",
}
# Columns of the list page tables.
NAME = "Name"
SCHOOL = "School"
# The School column gives "All", or the icon of the school linking to e.g.
# "School of Air Magic", which is saved as "Air Magic".
ALL_SCHOOLS = "All"
SCHOOL_PREFIX = "School of "
SCHOOLS = {ALL_SCHOOLS, "Air Magic", "Earth Magic", "Fire Magic", "Water Magic"}

# Labels of the rows of the spell's table that are saved.
LEVEL = "Level"
COST = "Cost"
DURATION = "Duration"
# Effect levels, each the header of a row of the spell's table, e.g. "Basic Effect".
EFFECT_LEVELS = ("Basic", "Advanced", "Expert")
# Seconds to wait before fetching each spell's page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 1.0

# Prefix of the log line for each table row, e.g. "🔮 [SPELL: PROCESSED #1]".
LOG_TAG = "SPELL"
LOG_EMOJI = "🔮"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole rows and text.
SOD_ONLY = "onlysod"

logger = logging.getLogger(__name__)


def parse_school(td) -> str:
    """Return the school of a list page row: "All" or e.g. "Air Magic"."""
    text = td.get_text(strip=True)
    if not text:
        link = td.find("a", title=True)
        text = link["title"].removeprefix(SCHOOL_PREFIX) if link else ""
    if text not in SCHOOLS:
        raise ValueError(f"unknown school {text!r}")
    return text


def parse_level(text: str) -> str:
    """Return the level as an ordinal, e.g. "3rd": a few pages give only the number."""
    if not text.isdigit():
        return text
    suffix = {"1": "st", "2": "nd", "3": "rd"}.get(text[-1], "th")
    return text + suffix


def parse_spell_page(soup, name: str, page_url) -> tuple[dict[str, str], list[SpellEffect], str]:
    """Parse the spell's table on the right of its page into its stats by label (e.g.
    "Level"), its effects, and the URL of its image."""
    table = find_header_table(soup, name, page_url)
    # Content that differs between editions is given for both; keep Horn of the Abyss.
    for tag in table.select(f".{SOD_ONLY}"):
        tag.extract()

    image_url = urllib.parse.urljoin(BASE_URL, table.find("img", src=True)["src"])

    # Stat rows read "<td><b>Level:</b></td><td>1st</td>". Each effect is a header row,
    # e.g. "Basic Effect", followed by a row with its text.
    stats = {}
    effects = {}
    rows = table.find_all("tr")
    for index, tr in enumerate(rows):
        cells = tr.find_all(["td", "th"], recursive=False)
        if len(cells) == 2 and cells[0].name == "td" and cells[0].find("b"):
            label = cells[0].get_text(strip=True).removesuffix(":")
            stats[label] = cell_text(cells[1])
        elif len(cells) == 1 and cells[0].name == "th":
            level = cells[0].get_text(strip=True).removesuffix(" Effect")
            if level in EFFECT_LEVELS and index + 1 < len(rows):
                effects[level] = cell_text(rows[index + 1])

    for label in (LEVEL, COST, DURATION):
        if not stats.get(label):
            raise ValueError(f"no {label}")
    missing = [level for level in EFFECT_LEVELS if not effects.get(level)]
    if missing:
        raise ValueError(f"no {', '.join(missing)} effect")
    return (
        stats,
        [SpellEffect(type=level, effect=effects[level]) for level in EFFECT_LEVELS],
        image_url,
    )


def list_rows(soup):
    """Yield the spell type and row of each spell in the list page's tables."""
    for section_id, spell_type in SECTIONS.items():
        heading = soup.find(id=section_id)
        if heading is None:
            raise ValueError(f"No section {section_id} found at {PAGE_URL}")
        table = heading.find_next("table", class_="wikitable")
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if headers[:2] != [NAME, SCHOOL]:
            raise ValueError(f"Unexpected columns {headers} in {section_id} at {PAGE_URL}")
        for tr in table.find_all("tr"):
            if tr.find("td", recursive=False):
                yield spell_type, tr


def scrape(session, limit=None) -> list[Spell]:
    rows = list(list_rows(fetch_soup(session, PAGE_URL)))[:limit]

    spells: list[Spell] = []
    for number, (spell_type, tr) in enumerate(rows, start=1):
        name_td, school_td = tr.find_all("td", recursive=False)[:2]
        # The text link comes after the spell's icon.
        link = next((a for a in name_td.find_all("a", href=True) if a.get_text(strip=True)), None)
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
            school = parse_school(school_td)
            stats, effects, image_url = parse_spell_page(fetch_soup(session, url), name, url)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s (%s), could not parse %s: %s", number, name, url, exc)
            continue

        image_file = f"{IMAGE_PATH}/{Path(urllib.parse.unquote(image_url)).name}"
        spells.append(
            Spell(
                name=name,
                school=school,
                spell_type=spell_type,
                level=parse_level(stats[LEVEL]),
                cost=stats[COST],
                duration=stats[DURATION],
                effects=effects,
                url=url,
                image_file=image_file,
            )
        )
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, name)
        download_image(session, image_url, OUTPUT_DIR / image_file)
    return spells


DATASET = Dataset(
    name="spells",
    label="spells",
    json_key="spells",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
