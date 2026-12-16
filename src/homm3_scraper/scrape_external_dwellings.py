#!/usr/bin/env python3
"""Scrape the HoMM3 external dwellings from heroes.thelazy.net into
output/externalDwellings.json, and download each dwelling's image into
output/images/externalDwellings."""

import argparse
import json
import logging
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from homm3_scraper.models import DwellingUnit, ExternalDwelling
from homm3_scraper.scrape_artifacts import BASE_URL, OUTPUT_DIR, USER_AGENT, configure_logging

PAGE_URL = f"{BASE_URL}/index.php/Creature_dwelling"
OUTPUT_JSON = OUTPUT_DIR / "externalDwellings.json"
IMAGE_DIR = OUTPUT_DIR / "images" / "externalDwellings"

COLUMNS = ("Town", "Dwelling", "Guards", "Unit", "Level", "Growth", "Unit cost")
# Icons marking which edition a stat applies to.
EDITION_ICONS = {"Horn of the Abyss", "The Shadow of Death"}

# Incorrect table rows to ignore, as (dwelling name, town).
IGNORED = {
    # Only the Neutral entry is correct.
    ("Thatched Hut", "Factory"),
}

# Dwellings that are incorrect on the wiki page, by name. All table rows with that name
# are ignored and replaced by the single definition given here.
CORRECTIONS = {
    dwelling.name: dwelling
    for dwelling in [
        # The wiki lists it twice, as a Tower and a Neutral dwelling with two units each.
        ExternalDwelling(
            name="Golem Factory",
            guarded_by="Gold Golem x 9, Diamond Golem x 6",
            town="Neutral",
            units=[
                DwellingUnit(name="Stone Golem", level=3, cost="150 gold", growth=6),
                DwellingUnit(name="Iron Golem", level=3, cost="200 gold", growth=6),
                DwellingUnit(name="Gold Golem", level=5, cost="500 gold", growth=3),
                DwellingUnit(name="Diamond Golem", level=6, cost="750 gold", growth=2),
            ],
            url=f"{BASE_URL}/index.php/Golem_Factory",
            image_file="images/externalDwellings/Golem_Factory-dwelling.webp",
        ),
    ]
}

logger = logging.getLogger(__name__)


def find_dwelling_table(soup):
    """Return the dwelling table and a mapping of column name to cell index."""
    for table in soup.select("table.wikitable"):
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if all(column in headers for column in COLUMNS):
            return table, {column: headers.index(column) for column in COLUMNS}
    raise ValueError(f"No table with columns {', '.join(COLUMNS)} found at {PAGE_URL}")


def get_cell_lines(td) -> list[str]:
    """Split a cell into its non-empty <br>-separated lines.

    Images (unit portraits, resource icons) are replaced by their alt text, except
    for edition icons, which are ignored.
    """
    parts = []
    for node in td.descendants:
        if node.name == "br":
            parts.append("\n")
        elif node.name == "img":
            alt = node.get("alt", "")
            if alt not in EDITION_ICONS:
                parts.append(f" {alt} ")
        elif isinstance(node, str):
            # Newlines in the HTML source are not line breaks.
            parts.append(re.sub(r"\s+", " ", node))
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(parts).split("\n"))
    return [line for line in lines if line]


def parse_town(td) -> str:
    """The town is only shown as an image: its name is in the "data-link" attribute, or
    for "Neutral" in the title of a regular link."""
    tag = td.select_one("[data-link], a[title]")
    return tag.get("data-link") or tag["title"]


def parse_guards(td) -> str:
    """E.g. "Green Dragon x 3", or "Gold Golem x 9, Diamond Golem x 6"."""
    guards = []
    for line in get_cell_lines(td):
        # Portraits can have a disambiguated name, e.g. "Mammoth (HotA) x6".
        match = re.fullmatch(r"(.+?)(?: \([^)]*\))? x\s*(\d+)", line)
        guards.append(f"{match[1]} x {match[2]}" if match else line)
    return ", ".join(guards)


def parse_unit_names(td) -> list[str]:
    """Units are normally text links; "Elemental Conflux" shows only portraits."""
    names = [a.get_text(strip=True) for a in td.find_all("a")]
    names = [name for name in names if name]
    return names or [img["alt"] for img in td.find_all("img", alt=True)]


def parse_numbers(td) -> list[int]:
    """One number per line, e.g. "+14" -> [14]; an upgraded unit's level "3+" -> [3]."""
    return [int(re.search(r"\d+", line)[0]) for line in get_cell_lines(td)]


def parse_unit_costs(td, unit_count: int) -> list[str]:
    """One cost per unit, e.g. ["2400 gold, 1 crystal"].

    With a single unit the lines are the different resources of its cost; with
    several units there is one line per unit.
    """
    lines = [line.lower() for line in get_cell_lines(td)]
    # The gem icon is named in singular, whatever the amount.
    lines = [re.sub(r"^(?!1 )(\d+) gem$", r"\1 gems", line) for line in lines]
    costs = lines if unit_count > 1 else [", ".join(lines)]
    return ["Free" if cost == "free" else cost for cost in costs]


def parse_row(tr, columns) -> tuple[ExternalDwelling, str]:
    """Parse a row into its dwelling and the image URL."""
    # Stats and images that differ between editions are listed as HotA first, then
    # SoD. Keep the first one throughout, so that stats and image match.
    for tag in tr.select(".onlysod"):
        tag.extract()

    tds = tr.find_all("td", recursive=False)
    town_td, dwelling_td, guards_td, unit_td, level_td, growth_td, cost_td = (
        tds[columns[column]] for column in COLUMNS
    )

    # Most images are "Media:" links which the site turns into images with
    # JavaScript; the others are regular <img> tags.
    image = dwelling_td.select_one("a.internal[href], img[src]")
    image_path = image.get("src") or image["href"]
    image_filename = Path(urllib.parse.unquote(image_path)).name

    link = dwelling_td.select("a[href]:not(.internal)")[-1]
    name = link.get_text(strip=True)
    if not name:
        raise ValueError("dwelling has no name")

    unit_names = parse_unit_names(unit_td)
    units = [
        DwellingUnit(name=unit_name, level=level, cost=cost, growth=growth)
        for unit_name, level, cost, growth in zip(
            unit_names,
            parse_numbers(level_td),
            parse_unit_costs(cost_td, len(unit_names)),
            parse_numbers(growth_td),
            strict=True,
        )
    ]
    if not units:
        raise ValueError(f"{name} has no units")

    dwelling = ExternalDwelling(
        name=name,
        guarded_by=parse_guards(guards_td),
        town=parse_town(town_td),
        units=units,
        url=urllib.parse.urljoin(BASE_URL, link["href"]),
        image_file=f"{IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()}/{image_filename}",
    )
    return dwelling, urllib.parse.urljoin(BASE_URL, image_path)


def download_image(session, image_url, dest):
    if dest.exists():
        return
    resp = session.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    time.sleep(0.1)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        help="maximum number of table rows to scrape and process (default: all)",
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def main(limit=None):
    generated_on = datetime.now(timezone.utc).isoformat(timespec="seconds")
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    resp = session.get(PAGE_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()

    table, columns = find_dwelling_table(BeautifulSoup(resp.text, "html.parser"))
    rows = table.find_all("tr")[1:][:limit]

    dwellings: list[ExternalDwelling] = []
    corrected: dict[str, ExternalDwelling] = {}
    for number, tr in enumerate(rows, start=1):
        try:
            dwelling, image_url = parse_row(tr, columns)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue
        if (dwelling.name, dwelling.town) in IGNORED:
            logger.info("[IGNORED #%s] %s (%s)", number, dwelling.name, dwelling.town)
            continue
        if dwelling.name in CORRECTIONS:
            dwelling = corrected[dwelling.name] = CORRECTIONS[dwelling.name]
            logger.info("[CORRECTED #%s] %s", number, dwelling.name)
        else:
            dwellings.append(dwelling)
            logger.info("[PROCESSED #%s] %s", number, dwelling.name)

        try:
            download_image(session, image_url, OUTPUT_DIR / dwelling.image_file)
        except requests.RequestException as exc:
            logger.warning("Failed to download %s: %s", image_url, exc)

    dwellings.extend(corrected.values())

    output = {
        "externalDwellings": {
            "generatedOn": generated_on,
            "count": len(dwellings),
            "items": [dwelling.to_dict() for dwelling in dwellings],
        }
    }
    OUTPUT_JSON.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d external dwellings to %s", len(dwellings), OUTPUT_JSON)
    logger.info("Images saved under %s", IMAGE_DIR)


if __name__ == "__main__":
    args = parse_args()
    configure_logging()
    main(limit=args.limit)
