"""Scrape the HoMM3 adventure map objects from heroes.thelazy.net into
output/adventureMapObjects.json, and download each object's images and visiting
schemes into output/images/adventureMapObjects. Animated object images are converted to
GIF."""

import logging
import re
import urllib.parse
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from homm3_scraper.adventure_map_overrides import (
    IGNORED,
    IMAGE_PATH,
    IMAGE_REPLACEMENTS,
    NO_VISITING_SCHEME,
    REMOVED_TEXT,
    RENAMED,
    REPLACEMENTS,
    STILL_IMAGES,
    WATER_OBJECTS,
)
from homm3_scraper.images import webp_to_gif
from homm3_scraper.models import LAND, SUBTERRANEAN, WATER, AdventureMapObject
from homm3_scraper.wiki import (
    BASE_URL,
    EDITION_ICONS,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
    find_table,
    format_ranges,
    image_filename,
    is_sod_only,
    remove_sod_content,
    warn_unused,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_adventure_map_objects"

COLUMNS = ("Picture", "Adventure map object", "Visiting scheme")

# Suffix the wiki adds to names shared with another page, e.g. "Scholar (Adventure Map)".
WIKI_SUFFIX = re.compile(r" \(adventure map\)$", re.IGNORECASE)
# A single row covering all 7 resources, which is expanded into one object for each.
RESOURCES = "Resources"

# Image names marking a variant of an object for another environment, e.g.
# "School_of_Magic_(water).webp", "Garrison_water.webp", "Red_Two_Way_Sea_Portal.webp" or
# "Cartographer_(subterranean)_(vs).png". Not "Water_Wheel.webp" or "Subterranean_Gate.webp".
ENVIRONMENT_IMAGES = {
    WATER: re.compile(r"\(water\)|_water(?=_|$)|_sea_", re.IGNORECASE),
    SUBTERRANEAN: re.compile(r"\(subterranean\)", re.IGNORECASE),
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
        image_file = f"{IMAGE_PATH}/{image_filename(path)}"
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

    text = format_ranges(text)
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
        remove_sod_content(td)

    pictures = parse_images(picture_td)
    schemes = parse_images(scheme_td)

    # The cell reads "<b><a>name</a>:</b> description".
    link = object_td.select_one("b a[href]")
    name = WIKI_SUFFIX.sub("", link.get_text(strip=True))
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

    Its description has lines such as "5–10 Wood or Ore;", and ends with a sentence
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
            if (match := re.match(r"(\d+–\d+) ", line)) and re.search(rf"\b{resource}\b", line)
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


def add_images(target: AdventureMapObject, other: AdventureMapObject):
    """Add the images of another object which the target does not have yet."""
    target.image_files = list(dict.fromkeys(target.image_files + other.image_files))
    target.visiting_scheme_image_files = list(
        dict.fromkeys(target.visiting_scheme_image_files + other.visiting_scheme_image_files)
    )


def download_images(
    session, output_dir, map_object: AdventureMapObject, image_urls: dict[str, str]
):
    for image_file in map_object.image_files + map_object.visiting_scheme_image_files:
        download_image(session, image_urls[image_file], output_dir / image_file)


def convert_animations(output_dir, map_object: AdventureMapObject):
    """Point the object's animated images to GIFs converted from them, unless it is in
    STILL_IMAGES."""
    if is_listed(map_object, STILL_IMAGES):
        return
    image_files = []
    for image_file in map_object.image_files:
        gif = webp_to_gif(output_dir / image_file)
        image_files.append(gif.relative_to(output_dir).as_posix() if gif else image_file)
    map_object.image_files = image_files


def remove_text(map_object: AdventureMapObject):
    """Remove the object's REMOVED_TEXT, if any, from its description."""
    removed = REMOVED_TEXT.get(map_object.name)
    if removed is None:
        return
    if removed not in map_object.description:
        logger.warning("Text to remove from %s not found: %s", map_object.name, removed)
    lines = map_object.description.replace(removed, "").split("\n")
    map_object.description = "\n".join(line for line in lines if line.strip())


def apply_overrides(
    map_object: AdventureMapObject, image_urls: dict[str, str]
) -> list[AdventureMapObject]:
    """Turn a parsed object into those to save, one for each environment, applying the
    exceptions in adventure_map_overrides.py. Adds the URLs of replaced images to
    image_urls."""
    map_object.name = RENAMED.get(map_object.name, map_object.name)
    remove_text(map_object)
    replace_image(map_object, image_urls)
    if map_object.name in REPLACEMENTS:
        map_objects = [replace(item) for item in REPLACEMENTS[map_object.name]]
    else:
        map_objects = split_by_environment(map_object)
    for item in map_objects:
        if is_listed(item, NO_VISITING_SCHEME):
            item.visiting_scheme_image_files = []
    return map_objects


def warn_unused_overrides(wiki_names: set[str], map_objects: Iterable[AdventureMapObject]):
    """Warn about exceptions that match none of the names on the wiki, or of the objects
    saved, depending on which of them the table is for."""
    warn_unused("IGNORED", IGNORED, wiki_names)
    warn_unused("RENAMED", RENAMED, wiki_names)

    saved: set[str | tuple[str, str]] = set()
    for map_object in map_objects:
        saved |= {map_object.name, (map_object.name, map_object.environment)}
    warn_unused("REMOVED_TEXT", REMOVED_TEXT, saved)
    warn_unused("WATER_OBJECTS", WATER_OBJECTS, saved)
    warn_unused("REPLACEMENTS", REPLACEMENTS, saved)
    warn_unused("IMAGE_REPLACEMENTS", IMAGE_REPLACEMENTS, saved)
    warn_unused("STILL_IMAGES", STILL_IMAGES, saved)
    warn_unused("NO_VISITING_SCHEME", NO_VISITING_SCHEME, saved)


def scrape(session, output_dir, limit=None) -> list[AdventureMapObject]:
    table, columns = find_table(fetch_soup(session, PAGE_URL), COLUMNS, PAGE_URL)
    rows = table.find_all("tr")[1:][:limit]

    # Keyed by name, environment and description: rows that differ only in their images
    # are merged into one object.
    objects: dict[tuple[str, str, str], AdventureMapObject] = {}
    wiki_names: set[str] = set()
    for number, tr in enumerate(rows, start=1):
        try:
            parsed, image_urls = parse_row(tr, columns)
            wiki_names.add(parsed.name)
            if parsed.name in IGNORED:
                DATASET.log_row("IGNORED", number, parsed.name)
                continue
            if is_sod_only(tr):
                DATASET.log_row("IGNORED", number, f"{parsed.name} (SoD)")
                continue
            row_objects = expand_resources(parsed) if parsed.name == RESOURCES else [parsed]
        except PARSE_ERRORS as exc:
            DATASET.skip_row(number, f"could not parse it: {exc}")
            continue

        for row_object in row_objects:
            for map_object in apply_overrides(row_object, image_urls):
                key = (map_object.name, map_object.environment, map_object.description)
                if key in objects:
                    add_images(objects[key], map_object)
                    action = "MERGED"
                else:
                    objects[key] = map_object
                    action = "PROCESSED"
                DATASET.log_row(action, number, f"{map_object.name} ({map_object.environment})")
                download_images(session, output_dir, map_object, image_urls)

    # Once all rows are merged, as merged objects can gain images.
    for map_object in objects.values():
        convert_animations(output_dir, map_object)
    if limit is None:
        warn_unused_overrides(wiki_names, objects.values())
    return list(objects.values())


DATASET = Dataset(
    name="adventure-map-objects",
    label="adventure map objects",
    json_key="adventureMapObjects",
    image_path=IMAGE_PATH,
    log_emoji="📍",
    log_tag="ADVENTURE_MAP_OBJECT",
    scrape=scrape,
)
