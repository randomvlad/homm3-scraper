"""Scrape the HoMM3 heroes from heroes.thelazy.net into output/heroes.json, and download
the portrait of each hero into output/images/heroes."""

import logging
import re
import time
import urllib.parse
from pathlib import Path

from homm3_scraper.models import Hero, HeroSkill
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    cell_text,
    download_image,
    fetch_soup,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_heroes"
IMAGE_DIR = OUTPUT_DIR / "images" / "heroes"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

# The hero's page shows its stats on a card drawn over an image named "Hero-box-small.png",
# or "Hero-box-small-2p.png" for a hero that also has a campaign portrait, and the heroes of
# its town on a box drawn over an image named e.g. "Heroes-box-10-8.png".
CARD_BACKGROUND = "Hero-box-small"
TOWN_BOX_BACKGROUND = "Heroes-box-"
# The town box is headed e.g. "Rampart Heroes".
TOWN_HEADER_SUFFIX = " Heroes"
# The card is headed e.g. "Gem the Druid", the class linking to its page.
CLASS_HEADER = re.compile(r".+ the (.+)")
GENDERS = ("Male", "Female")
# Each primary skill is an icon linking to the skill's page, followed by its value.
PRIMARY_SKILLS = ("Attack", "Defense", "Spell Power", "Knowledge")
# The movement points follow an empty link to the Movement page.
MOVEMENT_HREF = "/index.php/Movement"
# Names of the icons that the specialty, each secondary skill, each stack of the starting
# army and each spell follow, e.g. "Specialty_First_Aid.png", "Basic_Wisdom.png",
# "Mini_Portrait_Centaur.png" and "Scroll_Summon_Boat.png".
SPECIALTY_ICON = re.compile(r"Specialty_")
SKILL_ICON = re.compile(r"(Basic|Advanced|Expert)_")
ARMY_ICON = re.compile(r"Mini_Portrait_")
SPELL_ICON = re.compile(r"Scroll_")
# The portrait, e.g. "Hero_Gem_(HotA).png": the Horn of the Abyss one where it differs. A
# campaign portrait, e.g. "Hero_Christian_(campaign).png", follows it.
PORTRAIT_ICON = re.compile(r"Hero_")
# Each stack of the starting army is given with the chance of getting it, e.g.
# "12–24 Centaur (100%)", which is left out when it is certain.
CERTAIN = re.compile(r"\s*\(100%\)$")

# Spells that the card does not give in full, by hero: in Horn of the Abyss, Gem starts
# with Bless in place of Summon Boat on maps with no water, as the text below her card says.
SPELL_REPLACEMENTS = {
    "Gem": ["Summon Boat or Bless (on maps with no water)"],
}

# Seconds to wait before fetching each hero's page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 1.0

# Prefix of the log line for each table row, e.g. "🦸 [HERO: PROCESSED #1]".
LOG_TAG = "HERO"
LOG_EMOJI = "🦸"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole rows of the list, and parts of the pages.
SOD_ONLY = "onlysod"

logger = logging.getLogger(__name__)


def icon_name(img) -> str:
    """Return the file name of an image, e.g. "Hero_Gem_(HotA).png"."""
    return urllib.parse.unquote(Path(img["src"]).name)


def find_box(soup, background: str, page_url):
    """Return the box drawn over the image whose name starts with background."""
    for img in soup.select("#mw-content-text img[src]"):
        if icon_name(img).startswith(background):
            box = img.find_parent("div", style=re.compile(r"position:\s*relative"))
            if box is not None:
                return box
    raise ValueError(f"no box over {background} found at {page_url}")


class Card:
    """The innermost <div>s of a hero's card, in order. Each value on the card is the text
    of the first non-empty <div> after its icon or label."""

    def __init__(self, card):
        self.divs = [div for div in card.find_all("div") if not div.find("div")]
        self.texts = [cell_text(div) for div in self.divs]

    def value_after(self, index: int, what: str) -> tuple[int, str]:
        """Return the index and text of the first non-empty <div> after index."""
        for after in range(index + 1, len(self.texts)):
            if self.texts[after]:
                return after, self.texts[after]
        raise ValueError(f"no value for {what}")

    def icon_indexes(self, pattern: re.Pattern) -> list[int]:
        """Return the indexes of the <div>s that hold an icon whose name matches pattern."""
        return [
            index
            for index, div in enumerate(self.divs)
            if any(pattern.match(icon_name(img)) for img in div.find_all("img", src=True))
        ]

    def values_after_icons(self, pattern: re.Pattern, what: str) -> list[str]:
        return [self.value_after(index, what)[1] for index in self.icon_indexes(pattern)]

    def link_value(self, title: str) -> str:
        """Return the value after the icon that links to the page titled title."""
        for index, div in enumerate(self.divs):
            if div.find("a", title=title) and not self.texts[index]:
                return self.value_after(index, title)[1]
        raise ValueError(f"no {title}")


def parse_class(card: Card) -> str:
    for text in card.texts:
        match = CLASS_HEADER.fullmatch(text)
        if match:
            return match.group(1)
    raise ValueError("no class")


def parse_gender_race(card: Card) -> tuple[str, str]:
    """The gender is followed by the race, e.g. "Female", "Human"."""
    for index, text in enumerate(card.texts):
        if text in GENDERS:
            return text, card.value_after(index, "race")[1]
    raise ValueError("no gender")


def parse_skills(card: Card) -> list[HeroSkill]:
    """Each skill's icon is followed by its level, e.g. "Basic", then its name."""
    skills = []
    for index in card.icon_indexes(SKILL_ICON):
        index, level = card.value_after(index, "skill level")
        _, name = card.value_after(index, "skill name")
        skills.append(HeroSkill(name=name, level=level))
    if not skills:
        raise ValueError("no skills")
    return skills


def parse_movement(card: Card, soup) -> int:
    """The movement points are the last value on the card, after the Movement link."""
    link = soup.find("a", href=MOVEMENT_HREF)
    if link is None:
        raise ValueError("no Movement link")
    value = link.find_next("div")
    if value is None or not cell_text(value).isdigit():
        raise ValueError("no movement points")
    return int(cell_text(value))


def parse_hero_page(soup, name: str, url: str) -> tuple[Hero, str]:
    """Parse the hero's card and town box into a hero, and the URL of its portrait."""
    # Content that differs between editions is given for both; keep Horn of the Abyss.
    for tag in soup.select(f"#mw-content-text .{SOD_ONLY}"):
        tag.extract()

    town = None
    for div in find_box(soup, TOWN_BOX_BACKGROUND, url).find_all("div"):
        text = cell_text(div)
        if text.endswith(TOWN_HEADER_SUFFIX):
            town = text.removesuffix(TOWN_HEADER_SUFFIX)
            break
    if not town:
        raise ValueError("no town")

    card_tag = find_box(soup, CARD_BACKGROUND, url)
    portrait = next(
        (img for img in card_tag.find_all("img", src=True) if PORTRAIT_ICON.match(icon_name(img))),
        None,
    )
    if portrait is None:
        raise ValueError("no portrait")

    card = Card(card_tag)
    gender, race = parse_gender_race(card)
    specialty = card.values_after_icons(SPECIALTY_ICON, "specialty")
    if len(specialty) != 1:
        raise ValueError(f"{len(specialty)} specialties")
    hero = Hero(
        name=name,
        race=race,
        gender=gender,
        hero_class=parse_class(card),
        town=town,
        attack=int(card.link_value("Attack")),
        defense=int(card.link_value("Defense")),
        power=int(card.link_value("Spell Power")),
        knowledge=int(card.link_value("Knowledge")),
        movement=parse_movement(card, card_tag),
        specialty=specialty[0],
        skills=parse_skills(card),
        spells=SPELL_REPLACEMENTS.get(name) or card.values_after_icons(SPELL_ICON, "spell"),
        starter_army=[
            CERTAIN.sub("", stack) for stack in card.values_after_icons(ARMY_ICON, "army")
        ],
        url=url,
    )
    if not hero.starter_army:
        raise ValueError("no starting army")
    return hero, urllib.parse.urljoin(BASE_URL, portrait["src"])


def list_rows(soup):
    """Yield the rows of the list page's table of heroes."""
    table = soup.select_one("#mw-content-text table.sortable")
    if table is None:
        raise ValueError(f"No table of heroes found at {PAGE_URL}")
    for tr in table.find_all("tr"):
        if tr.find("td", recursive=False):
            yield tr


def scrape(session, limit=None) -> list[Hero]:
    rows = list(list_rows(fetch_soup(session, PAGE_URL)))[:limit]

    heroes: list[Hero] = []
    for number, tr in enumerate(rows, start=1):
        # Heroes that differ between editions have a row for each; keep Horn of the Abyss.
        sod_only = SOD_ONLY in tr.get("class", [])
        for tag in tr.select(f".{SOD_ONLY}"):
            tag.extract()
        name_td = tr.find("td")
        # The text link comes after the hero's icon.
        link = next((a for a in name_td.find_all("a", href=True) if a.get_text(strip=True)), None)
        if link is None:
            logger.warning("Skipped row #%s, it has no link", number)
            continue
        name = link.get_text(strip=True)
        if sod_only:
            logger.info("%s [%s: IGNORED #%s] %s (SoD)", LOG_EMOJI, LOG_TAG, number, name)
            continue

        url = urllib.parse.urljoin(BASE_URL, link["href"])
        time.sleep(PAGE_DELAY)
        try:
            hero, image_url = parse_hero_page(fetch_soup(session, url), name, url)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s (%s), could not parse %s: %s", number, name, url, exc)
            continue

        hero.image_file = f"{IMAGE_PATH}/{Path(urllib.parse.unquote(image_url)).name}"
        heroes.append(hero)
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, name)
        download_image(session, image_url, OUTPUT_DIR / hero.image_file)

    missing = SPELL_REPLACEMENTS.keys() - {hero.name for hero in heroes}
    if missing and limit is None:
        logger.warning("Heroes with replaced spells not found: %s", ", ".join(sorted(missing)))
    return heroes


DATASET = Dataset(
    name="heroes",
    label="heroes",
    json_key="heroes",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
