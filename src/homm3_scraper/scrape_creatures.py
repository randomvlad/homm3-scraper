"""Scrape the HoMM3 creature list from heroes.thelazy.net into output/creatures.json, and
download each creature's adventure map image and portrait into output/images/creatures.
Animated images are converted to GIF, and portraits are merged with their background."""

import hashlib
import logging
import re
import shutil
import time
import urllib.parse

import requests

from homm3_scraper.images import merge_images, webp_to_gif
from homm3_scraper.models import Creature
from homm3_scraper.wiki import (
    ASSETS_DIR,
    BASE_URL,
    EDITION_ICONS,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
    find_table,
    icon_name,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_creatures"
# Lists the maximum growth of the creatures, which PAGE_URL does not have.
COMPARISON_URL = f"{BASE_URL}/index.php/Comparison_of_All_Creatures"
# List the adventure map images and the portraits of the creatures, over several pages.
ADVENTURE_MAP_CATEGORY_URL = f"{BASE_URL}/index.php?title=Category:Adventure_Map_Creature_webp"
PORTRAIT_CATEGORY_URL = f"{BASE_URL}/index.php?title=Category:Creature_portraits"
IMAGE_DIR = OUTPUT_DIR / "images" / "creatures"
# Adventure map images made from map editor screenshots, for creatures the wiki has none
# for; see scripts/convert_creature_screenshots.py.
ASSET_IMAGE_DIR = ASSETS_DIR / "creatures"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

STAT_COLUMNS = ("Att", "Def", "Dmg-", "Dmg+", "HP", "Spd", "Grw")
# The column after "Cost" has no header: it holds the cost in resources other than gold.
COLUMNS = ("Name", "Town", "Lvl", *STAT_COLUMNS, "Cost", "Special")
# The header is "Max<br>Gr" on COMPARISON_URL.
GROWTH_MAX_COLUMN = "MaxGr"

# Names of a creature's images, in order of preference. Most creatures have a Horn of the
# Abyss version of their adventure map image on the wiki, and a few a version for their
# town. A creature without one (those of Bulwark) gets the image in ASSET_IMAGE_DIR, or
# else its portrait, whose Horn of the Abyss version is named either way.
ADVENTURE_MAP_IMAGES = (
    "{name} (HotA) (adventure map).webp",
    "{name} ({town}) (adventure map).webp",
    "{name} (adventure map).webp",
)
ASSET_IMAGE = "{name}_(adventure_map).webp"
PORTRAIT_IMAGES = (
    "{name} (HotA) portrait.png",
    "{name} portrait (HotA).png",
    "{name} ({town}) portrait.png",
    "{name} portrait.png",
)

# A creature's page shows its stats on a card drawn over an image named "Creature-box.png".
# It can hold several cards, as upgrades share a page. The card's first text is the name of
# the creature. Its portrait, e.g. "Creature_Pikeman_(HotA).png", has a transparent
# background and is shown over e.g. "CreatureBackground_Castle_(HotA).png".
CARD_BACKGROUND = "Creature-box"
PORTRAIT_ICON = re.compile(r"Creature_")
PORTRAIT_BACKGROUND_ICON = re.compile(r"CreatureBackground_")
# The images that portraits are made from. Only the merged portraits are in the JSON.
PORTRAIT_SOURCE_DIR = IMAGE_DIR / "portrait-sources"
PORTRAIT_IMAGE = "{name}_(portrait).png"

# Seconds to wait before fetching each creature's page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 1.0

# Prefix of the log line for each table row, e.g. "🐉 [CREATURE: PROCESSED #1]".
LOG_TAG = "CREATURE"
LOG_EMOJI = "🐉"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole rows and cell contents.
SOD_ONLY = "onlysod"

logger = logging.getLogger(__name__)


def cell_text(td) -> str:
    text = re.sub(r"\s+", " ", td.get_text()).strip()
    # Links within the text can leave a space before punctuation, e.g. "Flying , Undead".
    return re.sub(r" +(?=[,.;)])", "", text)


def parse_int(td) -> int:
    return int(cell_text(td))


def parse_cost(*tds) -> str:
    """E.g. "4000 gold, 2 crystal". Each amount is followed by its resource icon, and may
    have an edition icon in between, e.g. "2000 <Horn of the Abyss> <Gold>"."""
    costs = []
    amount = ""
    for td in tds:
        for node in td.descendants:
            if node.name == "img" and amount and node.get("alt") not in EDITION_ICONS:
                resource = node.get("alt", "").lower()
                # The gem icon is named in singular, whatever the amount.
                if resource == "gem" and amount != "1":
                    resource = "gems"
                costs.append(f"{amount} {resource}")
                amount = ""
            elif isinstance(node, str) and (match := re.search(r"\d+", node)):
                amount = match[0]
    if not costs:
        raise ValueError("creature has no cost")
    return ", ".join(costs)


def find_name_link(td):
    """Return the link to the creature's page in its name cell, or None if there is none."""
    # The first link wraps the portrait (no text); the text link comes after it.
    return next((a for a in td.find_all("a", href=True) if a.get_text(strip=True)), None)


def creature_url(link) -> str:
    return urllib.parse.urljoin(BASE_URL, link["href"])


def parse_row(tr, columns) -> Creature:
    # Stats that differ between editions are listed for both; keep Horn of the Abyss.
    for tag in tr.select(f".{SOD_ONLY}"):
        tag.extract()

    tds = tr.find_all("td", recursive=False)
    cells = {column: tds[columns[column]] for column in COLUMNS}

    link = find_name_link(cells["Name"])
    # The town is only shown as an image, with its name in the title of a <span>.
    town = cells["Town"].select_one("span[title]")["title"]
    attack, defense, damage_min, damage_max, health, speed, growth = (
        parse_int(cells[column]) for column in STAT_COLUMNS
    )

    return Creature(
        name=link.get_text(strip=True),
        town=town,
        # E.g. "1<sup>+</sup>" -> "1+".
        level=cell_text(cells["Lvl"]).replace(" ", ""),
        attack=attack,
        defense=defense,
        damage_min=damage_min,
        damage_max=damage_max,
        health=health,
        speed=speed,
        growth=growth,
        cost=parse_cost(cells["Cost"], tds[columns["Cost"] + 1]),
        special=cell_text(cells["Special"]),
        url=creature_url(link),
    )


def fetch_growth_max(session) -> dict[str, int]:
    """Return the maximum weekly growth of each creature, by the URL of its page. Names are
    no key, as they can differ from those on PAGE_URL, e.g. "Snow Elf (HotA)"."""
    table, columns = find_table(
        fetch_soup(session, COMPARISON_URL),
        ("Name", GROWTH_MAX_COLUMN),
        COMPARISON_URL,
        selector="table.sortable",
    )
    growth_max: dict[str, int] = {}
    for tr in table.find_all("tr"):
        if SOD_ONLY in tr.get("class", []):
            continue
        for tag in tr.select(f".{SOD_ONLY}"):
            tag.extract()
        tds = tr.find_all("td", recursive=False)
        link = find_name_link(tds[columns["Name"]]) if tds else None
        # Rows without a link are headers, or averages such as "Average Lvl 1".
        if not link:
            continue
        try:
            growth_max[creature_url(link)] = parse_int(tds[columns[GROWTH_MAX_COLUMN]])
        except PARSE_ERRORS as exc:
            name = link.get_text(strip=True)
            logger.warning("Could not parse the maximum growth of %s: %s", name, exc)
    logger.info("Found the maximum growth of %d creatures at %s", len(growth_max), COMPARISON_URL)
    return growth_max


def image_url(filename: str) -> str:
    """The URL of an uploaded file, which the wiki stores under a path made from the MD5
    hash of its name, e.g. "/images/9/95/Pikeman_(HotA)_(adventure_map).webp"."""
    digest = hashlib.md5(filename.encode()).hexdigest()
    return f"{BASE_URL}/images/{digest[0]}/{digest[:2]}/{urllib.parse.quote(filename)}"


def fetch_image_names(session, category_url) -> set[str]:
    """Return the names of all images in a category, e.g. "Pikeman (adventure map).webp",
    following its "next page" links."""
    names: set[str] = set()
    url = category_url
    while url:
        soup = fetch_soup(session, url)
        names.update(a.get_text(strip=True) for a in soup.select("a.galleryfilename"))
        next_page = soup.find("a", string="next page", href=True)
        url = urllib.parse.urljoin(BASE_URL, next_page["href"]) if next_page else None
    logger.info("Found %d images at %s", len(names), category_url)
    return names


def find_image(creature: Creature, image_names: set[str], templates) -> str | None:
    """Return the file name of the first of the creature's images, named after the
    templates, that is in image_names."""
    for template in templates:
        name = template.format(name=creature.name, town=creature.town)
        if name in image_names:
            return name.replace(" ", "_")
    return None


def save_image(session, creature: Creature, adventure_map_images, portraits) -> str | None:
    """Download or copy the creature's image into IMAGE_DIR. Return its file name, or None
    if there is no image for it."""
    image_name = find_image(creature, adventure_map_images, ADVENTURE_MAP_IMAGES)
    if image_name:
        download_image(session, image_url(image_name), IMAGE_DIR / image_name)
        return image_name

    asset = ASSET_IMAGE_DIR / ASSET_IMAGE.format(name=creature.name.replace(" ", "_"))
    if asset.is_file():
        logger.info(
            "No adventure map image for %s on the wiki, using %s",
            creature.name,
            asset.relative_to(ASSETS_DIR.parent),
        )
        # Copied on every run, as the asset may have been made again.
        shutil.copyfile(asset, IMAGE_DIR / asset.name)
        return asset.name

    image_name = find_image(creature, portraits, PORTRAIT_IMAGES)
    if image_name:
        logger.info("No adventure map image for %s, using its portrait", creature.name)
        download_image(session, image_url(image_name), IMAGE_DIR / image_name)
        return image_name

    logger.warning("No adventure map image or portrait found for %s", creature.name)
    return None


def find_card(soup, creature: Creature):
    """Return the creature's card on its page."""
    for img in soup.select("#mw-content-text img[src]"):
        if not icon_name(img).startswith(CARD_BACKGROUND):
            continue
        card = img.find_parent("div", style=re.compile(r"position:\s*relative"))
        if card and next(card.stripped_strings, None) == creature.name:
            return card
    raise ValueError("no card")


def find_card_image(card, pattern: re.Pattern):
    """Return the first image on the card whose file name matches pattern."""
    for img in card.find_all("img", src=True):
        if pattern.match(icon_name(img)):
            return img
    raise ValueError(f"no image named {pattern.pattern}")


def save_portrait(session, creature: Creature) -> str | None:
    """Download the portrait on the creature's page and its background, and merge them into
    IMAGE_DIR. Return the file name, or None if that failed (logged)."""
    time.sleep(PAGE_DELAY)
    try:
        soup = fetch_soup(session, creature.url)
        # Images are given for both editions; keep Horn of the Abyss.
        for tag in soup.select(f"#mw-content-text .{SOD_ONLY}"):
            tag.extract()
        card = find_card(soup, creature)
        images = [
            find_card_image(card, pattern) for pattern in (PORTRAIT_BACKGROUND_ICON, PORTRAIT_ICON)
        ]
    except (requests.RequestException, *PARSE_ERRORS) as exc:
        logger.warning("No portrait for %s, from %s: %s", creature.name, creature.url, exc)
        return None

    sources = []
    for img in images:
        source = PORTRAIT_SOURCE_DIR / icon_name(img)
        download_image(session, urllib.parse.urljoin(BASE_URL, img["src"]), source)
        sources.append(source)

    image_name = PORTRAIT_IMAGE.format(name=creature.name.replace(" ", "_"))
    # Merged on every run, so that it follows changes to the sources.
    return image_name if merge_images(*sources, IMAGE_DIR / image_name) else None


def scrape(session, limit=None) -> list[Creature]:
    table, columns = find_table(
        fetch_soup(session, PAGE_URL), COLUMNS, PAGE_URL, selector="table.sortable"
    )
    # Rows without cells are headers.
    rows = [tr for tr in table.find_all("tr") if tr.find("td", recursive=False)][:limit]
    growth_max = fetch_growth_max(session)
    adventure_map_images = fetch_image_names(session, ADVENTURE_MAP_CATEGORY_URL)
    portraits = fetch_image_names(session, PORTRAIT_CATEGORY_URL)

    PORTRAIT_SOURCE_DIR.mkdir(parents=True, exist_ok=True)

    creatures: list[Creature] = []
    for number, tr in enumerate(rows, start=1):
        if SOD_ONLY in tr.get("class", []):
            name = tr.find("a", string=True)
            logger.info(
                "%s [%s: IGNORED #%s] %s (SoD)",
                LOG_EMOJI,
                LOG_TAG,
                number,
                name.get_text(strip=True) if name else "",
            )
            continue
        try:
            creature = parse_row(tr, columns)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue

        creature.growth_max = growth_max.get(creature.url)
        if creature.growth_max is None:
            logger.warning("No maximum growth found for %s", creature.name)

        creatures.append(creature)
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, creature.name)
        image_name = save_image(session, creature, adventure_map_images, portraits)
        if image_name:
            gif = webp_to_gif(IMAGE_DIR / image_name)
            creature.image_file = f"{IMAGE_PATH}/{gif.name if gif else image_name}"
        portrait_name = save_portrait(session, creature)
        if portrait_name:
            creature.portrait_image_file = f"{IMAGE_PATH}/{portrait_name}"
    return creatures


DATASET = Dataset(
    name="creatures",
    label="creatures",
    json_key="creatures",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
