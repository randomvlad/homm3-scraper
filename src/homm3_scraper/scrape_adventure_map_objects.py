"""Scrape the HoMM3 adventure map objects from heroes.thelazy.net into
output/adventureMapObjects.json, and download each object's images and visiting
schemes into output/images/adventureMapObjects. Animated object images are converted to
GIF."""

import logging
import re
import urllib.parse
from dataclasses import replace
from pathlib import Path

from homm3_scraper.images import webp_to_gif
from homm3_scraper.models import AdventureMapObject
from homm3_scraper.wiki import (
    BASE_URL,
    EDITION_ICONS,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
    find_table,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_adventure_map_objects"
IMAGE_DIR = OUTPUT_DIR / "images" / "adventureMapObjects"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

COLUMNS = ("Picture", "Adventure map object", "Visiting scheme")

# Prefix of the log line for each table row, e.g. "📍 [ADVENTURE_MAP_OBJECT: PROCESSED #1]".
LOG_TAG = "ADVENTURE_MAP_OBJECT"
LOG_EMOJI = "📍"

# Table rows to ignore, by object name on the wiki.
IGNORED = {
    "Artifact",
    "Creature dwelling",
    "Event",
    # Superseded by "Hill Fort (New)".
    "Hill Fort",
}
# Object name on the wiki -> name to save.
RENAMED = {"Hill Fort (New)": "Hill Fort"}
# Object name -> text to remove from its description. Redundant once the object is split
# into one object for each environment.
REMOVED_TEXT = {"Portal Two Way": "Has a special appearance for water terrain."}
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

# Objects whose image is replaced by another one, by name: URL of the image. Their row
# images show several variants of the object in turn, these an animation of one.
IMAGE_REPLACEMENTS = {
    "Crypt": f"{BASE_URL}/images/3/38/Crypt.webp",
    "Ivory Tower": f"{BASE_URL}/images/f/f0/Ivory_Tower.webp",
}

# Objects whose images are kept as WebP instead of being converted to GIF, by name or by
# (name, environment). Most of their images show several variants of the object in turn,
# e.g. "Black_Tower_3in1.webp", rather than an animation.
STILL_IMAGES = {
    "Abandoned Mine",
    "Black Tower",
    "Boat",
    "Border Gate",
    "Border Guard",
    ("Cartographer", LAND),
    ("Cartographer", SUBTERRANEAN),
    "Churchyard",
    ("Garrison", LAND),
    "Hill Fort",
    "Keymaster's Tent",
    "Obelisk",
    ("Pandora's Box", LAND),
    ("Prison", LAND),
    "Resource Mercury",
    "Resource Ore",
    "Resource Sulfur",
    "Resource Wood",
    ("Seer's Hut", LAND),
    ("Shrine of Magic Gesture", WATER),
    ("Shrine of Magic Incantation", WATER),
    ("Shrine of Magic Thought", WATER),
    "Subterranean Gate",
    "Town",
    "Trading Post",
}

# Objects whose visiting schemes are not saved, by name or by (name, environment). They
# are 1x1 objects, where it is obvious where to visit them.
NO_VISITING_SCHEME = {
    "Airship",
    "Ancient Lamp",
    "Black Tower",
    "Border Guard",
    "Buoy",
    "Campfire",
    "Dragon Fly Hive",
    "Eye of the Magi",
    "Flotsam",
    "Fountain of Fortune",
    "Garden of Revelation",
    "Gazebo",
    "Grave",
    "Hut of the Magi",
    "Idol of Fortune",
    "Jetsam",
    "Learning Stone",
    "Lighthouse",
    "Magic Well",
    "Monolith One Way Entrance",
    "Monolith One Way Exit",
    "Monolith Two Way",
    "Obelisk",
    "Ocean Bottle",
    "Pandora's Box",
    "Pillar of Fire",
    "Quest Guard",
    "Red Tower",
    "Redwood Observatory",
    "Scholar",
    ("School of Magic", LAND),
    "Sea Barrel",
    "Sea Chest",
    ("Seer's Hut", LAND),
    "Shipwreck Survivor",
    "Shrine of Magic Gesture",
    "Shrine of Magic Incantation",
    "Shrine of Magic Mystery",
    "Shrine of Magic Thought",
    "Sign",
    "Spell Scroll",
    "Star Axis",
    "Treasure Chest",
    "Tree of Knowledge",
    "Vial of Mana",
    "Watering Place",
    "Windmill",
    "Witch Hut",
    "Wolf Raider Picket",
}

ARTIFACT_CLASSES = {
    "Artifact (t)": "Treasure Artifact",
    "Artifact (m)": "Minor Artifact",
    "Artifact (M)": "Major Artifact",
    "Artifact (R)": "Relic Artifact",
}

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole rows, images and text.
SOD_ONLY = "onlysod"

# Delimits the alt text of an icon while a description is being assembled.
ICON = "\0"

logger = logging.getLogger(__name__)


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

    # Content that differs between editions is given for both; keep Horn of the Abyss.
    for td in (picture_td, object_td, scheme_td):
        for tag in td.select(f".{SOD_ONLY}"):
            tag.extract()

    pictures = parse_images(picture_td)
    schemes = parse_images(scheme_td)

    # The cell reads "<b><a>name</a>:</b> description".
    link = object_td.select_one("b a[href]")
    name = link.get_text(strip=True)
    if not name:
        raise ValueError("object has no name")
    link.find_parent("b").extract()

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


def is_listed(map_object: AdventureMapObject, listed: set) -> bool:
    """Whether the object is in a set of names and (name, environment) pairs."""
    return map_object.name in listed or (map_object.name, map_object.environment) in listed


def replace_image(map_object: AdventureMapObject, image_urls: dict[str, str]):
    """Replace the object's images by the one in IMAGE_REPLACEMENTS, if any, adding its URL
    to image_urls."""
    url = IMAGE_REPLACEMENTS.get(map_object.name)
    if url is None:
        return
    image_file = f"{IMAGE_PATH}/{Path(urllib.parse.urlsplit(url).path).name}"
    map_object.image_files = [image_file]
    image_urls[image_file] = url


def merge_images(target: AdventureMapObject, other: AdventureMapObject):
    """Add the images of another object which the target does not have yet."""
    target.image_files = list(dict.fromkeys(target.image_files + other.image_files))
    target.visiting_scheme_image_files = list(
        dict.fromkeys(target.visiting_scheme_image_files + other.visiting_scheme_image_files)
    )


def download_images(session, map_object: AdventureMapObject, image_urls: dict[str, str]):
    for image_file in map_object.image_files + map_object.visiting_scheme_image_files:
        download_image(session, image_urls[image_file], OUTPUT_DIR / image_file)


def convert_animations(map_object: AdventureMapObject):
    """Point the object's animated images to GIFs converted from them, unless it is in
    STILL_IMAGES."""
    if is_listed(map_object, STILL_IMAGES):
        return
    image_files = []
    for image_file in map_object.image_files:
        gif = webp_to_gif(OUTPUT_DIR / image_file)
        image_files.append(gif.relative_to(OUTPUT_DIR).as_posix() if gif else image_file)
    map_object.image_files = image_files


def scrape(session, limit=None) -> list[AdventureMapObject]:
    table, columns = find_table(fetch_soup(session, PAGE_URL), COLUMNS, PAGE_URL)
    rows = table.find_all("tr")[1:][:limit]

    # Keyed by name, environment and description: rows that differ only in their images
    # are merged into one object.
    objects: dict[tuple[str, str, str], AdventureMapObject] = {}
    for number, tr in enumerate(rows, start=1):
        try:
            parsed, image_urls = parse_row(tr, columns)
            if parsed.name in IGNORED:
                logger.info("%s [%s: IGNORED #%s] %s", LOG_EMOJI, LOG_TAG, number, parsed.name)
                continue
            if SOD_ONLY in tr.get("class", []):
                logger.info(
                    "%s [%s: IGNORED #%s] %s (SoD)", LOG_EMOJI, LOG_TAG, number, parsed.name
                )
                continue
            row_objects = expand_resources(parsed) if parsed.name == RESOURCES else [parsed]
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue

        for row_object in row_objects:
            name = WIKI_SUFFIX.sub("", row_object.name)
            row_object.name = RENAMED.get(name, name)
            if removed := REMOVED_TEXT.get(row_object.name):
                if removed not in row_object.description:
                    logger.warning("Text to remove from %s not found: %s", row_object.name, removed)
                row_object.description = "\n".join(
                    line
                    for line in row_object.description.replace(removed, "").split("\n")
                    if line.strip()
                )
            replace_image(row_object, image_urls)
            if row_object.name in REPLACEMENTS:
                env_objects = [replace(item) for item in REPLACEMENTS[row_object.name]]
            else:
                env_objects = split_by_environment(row_object)

            for map_object in env_objects:
                if is_listed(map_object, NO_VISITING_SCHEME):
                    map_object.visiting_scheme_image_files = []
                key = (map_object.name, map_object.environment, map_object.description)
                if key in objects:
                    merge_images(objects[key], map_object)
                    action = "MERGED"
                else:
                    objects[key] = map_object
                    action = "PROCESSED"
                logger.info(
                    "%s [%s: %s #%s] %s (%s)",
                    LOG_EMOJI,
                    LOG_TAG,
                    action,
                    number,
                    map_object.name,
                    map_object.environment,
                )
                download_images(session, map_object, image_urls)

    # Once all rows are merged, as merged objects can gain images.
    for map_object in objects.values():
        convert_animations(map_object)
    return list(objects.values())


DATASET = Dataset(
    name="adventure-map-objects",
    label="adventure map objects",
    json_key="adventureMapObjects",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
