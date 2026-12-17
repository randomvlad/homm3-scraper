#!/usr/bin/env python3
"""Scrape the HoMM3 adventure map objects from heroes.thelazy.net into
output/adventureMapObjects.json, and download each object's images and visiting
schemes into output/images/adventureMapObjects."""

import argparse
import json
import logging
import re
import urllib.parse
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from homm3_scraper.models import AdventureMapObject
from homm3_scraper.scrape_artifacts import BASE_URL, OUTPUT_DIR, USER_AGENT, configure_logging
from homm3_scraper.scrape_external_dwellings import EDITION_ICONS, download_image

PAGE_URL = f"{BASE_URL}/index.php/List_of_adventure_map_objects"
OUTPUT_JSON = OUTPUT_DIR / "adventureMapObjects.json"
IMAGE_DIR = OUTPUT_DIR / "images" / "adventureMapObjects"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

COLUMNS = ("Picture", "Adventure map object", "Visiting scheme")

# Table rows to ignore, by object name on the wiki.
IGNORED = {
    "Creature dwelling",
    "Event",
    # Superseded by "Hill Fort (New)".
    "Hill Fort",
}
# Object name on the wiki -> name to save.
RENAMED = {"Hill Fort (New)": "Hill Fort"}
# Suffix the wiki adds to names shared with another page, e.g. "Scholar (Adventure Map)".
WIKI_SUFFIX = re.compile(r" \(adventure map\)$", re.IGNORECASE)
# A single row covering all 7 resources, which is expanded into one object for each.
RESOURCES = "Resources"

LAND, WATER, SUBTERRANEAN = "Land", "Water", "Subterranean"
# Objects found only on water. Their images are not named after the environment.
WATER_OBJECTS = {
    "Altar of Mana",
    "Beholders' Sanctuary",
    "Boat",
    "Buoy",
    "Derelict Ship",
    "Flotsam",
    "Jetsam",
    "Mermaids",
    "Observation Tower",
    "Observatory",
    "Ocean Bottle",
    "Sea Barrel",
    "Sea Chest",
    "Seafaring Academy",
    "Shipwreck",
    "Shipwreck Survivor",
    "Sirens",
    "Temple of the Sea",
    "Vial of Mana",
    "Whirlpool",
}
# Image names marking a variant of an object for another environment, e.g.
# "School_of_Magic_(water).webp", "Garrison_water.webp", "Red_Two_Way_Sea_Portal.webp" or
# "Cartographer_(subterranean)_(vs).png". Not "Water_Wheel.webp" or "Subterranean_Gate.webp".
ENVIRONMENT_IMAGES = {
    WATER: re.compile(r"\(water\)|_water(?=_|$)|_sea_", re.IGNORECASE),
    SUBTERRANEAN: re.compile(r"\(subterranean\)", re.IGNORECASE),
}

# Objects to save as given here instead of as parsed, by name. Their images must be in
# the table row.
REPLACEMENTS = {
    # Its row covers a cartographer for each environment in a single description.
    "Cartographer": [
        AdventureMapObject(
            name="Cartographer",
            environment=environment,
            description=f"Reveal all the {environment.lower()} tiles for a cost of 10,000 Gold.",
            url=f"{BASE_URL}/index.php/Cartographer",
            image_files=[f"{IMAGE_PATH}/{image}.webp"],
            visiting_scheme_image_files=[f"{IMAGE_PATH}/{scheme}.png"],
        )
        for environment, image, scheme in [
            (LAND, "Cartographer", "Cartographer_(vs)"),
            (WATER, "Cartographer_(water)", "Cartographer_(water)_(HotA)_(vs)"),
            (SUBTERRANEAN, "Cartographer_(subterranean)", "Cartographer_(subterranean)_(vs)"),
        ]
    ],
}

ARTIFACT_CLASSES = {
    "Artifact (t)": "Treasure Artifact",
    "Artifact (m)": "Minor Artifact",
    "Artifact (M)": "Major Artifact",
    "Artifact (R)": "Relic Artifact",
}

# Delimits the alt text of an icon while a description is being assembled.
ICON = "\0"

logger = logging.getLogger(__name__)


def find_object_table(soup):
    """Return the object table and a mapping of column name to cell index."""
    for table in soup.select("table.wikitable"):
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if all(column in headers for column in COLUMNS):
            return table, {column: headers.index(column) for column in COLUMNS}
    raise ValueError(f"No table with columns {', '.join(COLUMNS)} found at {PAGE_URL}")


def parse_images(td) -> dict[str, str]:
    """Map the file path (relative to the output directory) of each image to its URL."""
    images = {}
    # Pictures are "Media:" links which the site turns into images with JavaScript;
    # visiting schemes are regular <img> tags. Missing images are links to an upload
    # page, which match neither.
    for tag in td.select("a.internal[href], img[src]"):
        if tag.get("alt") in EDITION_ICONS:
            continue
        path = tag.get("src") or tag["href"]
        filename = Path(urllib.parse.unquote(path)).name
        image_file = f"{IMAGE_PATH}/{filename}"
        images[image_file] = urllib.parse.urljoin(BASE_URL, path)
    return images


def replace_icon(match) -> str:
    """Replace an icon by its alt text, unless the text after it already names it.

    E.g. "<Cyclops> Cyclops x20" -> "Cyclops x20", but "<Skeleton> x30" -> "Skeleton x30".
    The last letter is not compared, to allow for plurals such as "<Battle Dwarf>
    Battle Dwarves".
    """
    alt = match[1]
    following = match.string[match.end() :].lstrip()
    return "" if following.lower().startswith(alt[:-1].lower()) else alt


def parse_description(td) -> str:
    """Convert a cell to text, with a newline for each <br>."""
    parts = []
    for node in td.descendants:
        if node.name == "br":
            parts.append("\n")
        elif node.name == "img":
            alt = node.get("alt", "")
            if alt and alt not in EDITION_ICONS:
                parts.append(f"{ICON}{alt}{ICON}")
        elif isinstance(node, str):
            # Newlines in the HTML source are not line breaks.
            parts.append(re.sub(r"\s+", " ", node))
    text = re.sub(f"{ICON}([^{ICON}]+){ICON}", replace_icon, "".join(parts))

    # Dropped icons can leave a space behind, e.g. "10000 Gold ."
    text = re.sub(r" +(?=[.,;])", "", text)
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    text = "\n".join(line for line in lines if line)

    for old, new in ARTIFACT_CLASSES.items():
        text = text.replace(old, new)

    # Descriptions continue the bold name ("Airship: enables ..."), so they start in
    # lowercase, as do a few sentences. Abbreviations such as "i.e." do not end one.
    return re.sub(r"(^|(?<!\.\w)\. )([a-z])", lambda match: match[1] + match[2].upper(), text)


def parse_row(tr, columns) -> tuple[AdventureMapObject, dict[str, str]]:
    """Parse a row into its object, and a mapping of image file to URL."""
    tds = tr.find_all("td", recursive=False)
    picture_td, object_td, scheme_td = (tds[columns[column]] for column in COLUMNS)

    pictures = parse_images(picture_td)
    schemes = parse_images(scheme_td)

    # The cell reads "<b><a>name</a>:</b> description".
    link = object_td.select_one("b a[href]")
    name = link.get_text(strip=True)
    if not name:
        raise ValueError("object has no name")
    link.find_parent("b").extract()

    # Text that differs between editions is given for both; keep Horn of the Abyss.
    # Images are kept for all editions.
    for tag in object_td.select(".onlysod"):
        tag.extract()

    map_object = AdventureMapObject(
        name=name,
        description=parse_description(object_td),
        url=urllib.parse.urljoin(BASE_URL, link["href"]),
        image_files=list(pictures),
        visiting_scheme_image_files=list(schemes),
    )
    return map_object, pictures | schemes


def expand_resources(resources: AdventureMapObject) -> list[AdventureMapObject]:
    """Split the "Resources" object into one object for each resource.

    Its description has lines such as "5-10 Wood or Ore;", and ends with a sentence
    that applies to all resources.
    """
    *lines, ending = resources.description.split("\n")
    objects = []
    for image_file in resources.image_files:
        # E.g. "images/adventureMapObjects/Resource_wood.webp"
        resource = Path(image_file).stem.removeprefix("Resource_").capitalize()
        amounts = [
            match[1]
            for line in lines
            if (match := re.match(r"(\d+-\d+) ", line)) and re.search(rf"\b{resource}\b", line)
        ]
        if len(amounts) != 1:
            raise ValueError(f"could not find the amount of {resource}")
        objects.append(
            AdventureMapObject(
                name=f"Resource {resource}",
                description=f"Gives {amounts[0]} {resource}. {ending}",
                url=resources.url,
                image_files=[image_file],
            )
        )
    return objects


def image_environment(image_file: str, default: str) -> str:
    stem = Path(image_file).stem
    for environment, pattern in ENVIRONMENT_IMAGES.items():
        if pattern.search(stem):
            return environment
    return default


def split_by_environment(map_object: AdventureMapObject) -> list[AdventureMapObject]:
    """Split an object into one object for each environment its images show."""
    default = WATER if map_object.name in WATER_OBJECTS else LAND
    images: dict[str, list[str]] = {}
    schemes: dict[str, list[str]] = {}
    for image_file in map_object.image_files:
        images.setdefault(image_environment(image_file, default), []).append(image_file)
    for scheme_file in map_object.visiting_scheme_image_files:
        schemes.setdefault(image_environment(scheme_file, default), []).append(scheme_file)

    return [
        replace(
            map_object,
            environment=environment,
            image_files=images.get(environment, []),
            visiting_scheme_image_files=schemes.get(environment, []),
        )
        for environment in list(dict.fromkeys([*images, *schemes])) or [default]
    ]


def merge_images(target: AdventureMapObject, other: AdventureMapObject):
    """Add the images of another object which the target does not have yet."""
    target.image_files = list(dict.fromkeys(target.image_files + other.image_files))
    target.visiting_scheme_image_files = list(
        dict.fromkeys(target.visiting_scheme_image_files + other.visiting_scheme_image_files)
    )


def download_images(session, map_object: AdventureMapObject, image_urls: dict[str, str]):
    for image_file in map_object.image_files + map_object.visiting_scheme_image_files:
        try:
            download_image(session, image_urls[image_file], OUTPUT_DIR / image_file)
        except requests.RequestException as exc:
            logger.warning("Failed to download %s: %s", image_urls[image_file], exc)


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

    table, columns = find_object_table(BeautifulSoup(resp.text, "html.parser"))
    rows = table.find_all("tr")[1:][:limit]

    # Keyed by name, environment and description: "Boat" has a row for each edition,
    # which differ only in their images and are merged into one object.
    objects: dict[tuple[str, str, str], AdventureMapObject] = {}
    for number, tr in enumerate(rows, start=1):
        try:
            parsed, image_urls = parse_row(tr, columns)
            if parsed.name in IGNORED:
                logger.info("[IGNORED #%s] %s", number, parsed.name)
                continue
            row_objects = expand_resources(parsed) if parsed.name == RESOURCES else [parsed]
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue

        for row_object in row_objects:
            name = WIKI_SUFFIX.sub("", row_object.name)
            row_object.name = RENAMED.get(name, name)
            if row_object.name in REPLACEMENTS:
                env_objects = [replace(item) for item in REPLACEMENTS[row_object.name]]
            else:
                env_objects = split_by_environment(row_object)

            for map_object in env_objects:
                key = (map_object.name, map_object.environment, map_object.description)
                if key in objects:
                    merge_images(objects[key], map_object)
                    action = "MERGED"
                else:
                    objects[key] = map_object
                    action = "PROCESSED"
                logger.info(
                    "[%s #%s] %s (%s)", action, number, map_object.name, map_object.environment
                )
                download_images(session, map_object, image_urls)

    output = {
        "adventureMapObjects": {
            "generatedOn": generated_on,
            "count": len(objects),
            "items": [map_object.to_dict() for map_object in objects.values()],
        }
    }
    OUTPUT_JSON.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d adventure map objects to %s", len(objects), OUTPUT_JSON)
    logger.info("Images saved under %s", IMAGE_DIR)


if __name__ == "__main__":
    args = parse_args()
    configure_logging()
    main(limit=args.limit)
