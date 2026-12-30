"""Scrape the HoMM3 war machines from heroes.thelazy.net into output/warMachines.json, and
download the image of each war machine into output/images/warMachines."""

import logging
import re
import urllib.parse
from pathlib import Path

from homm3_scraper.models import WarMachine
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    cell_text,
    download_image,
    fetch_soup,
)

PAGE_URL = f"{BASE_URL}/index.php/War_Machine"
IMAGE_DIR = OUTPUT_DIR / "images" / "warMachines"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

# Each war machine has a stat card like a creature's, drawn over this background image.
CARD_BACKGROUND = "Creature-box.png"
# Labels on the card of the stats that are saved. A war machine that does not shoot has no
# Shots row: its shots are 0.
ATTACK = "Attack Skill"
DEFENSE = "Defense Skill"
SHOTS = "Shots"
DAMAGE = "Damage"
HEALTH = "Health"
COST = "Cost"
# A damage that ends with this, e.g. "2–3*", depends on the hero: a paragraph below the card
# gives its formula, e.g. "<b>*Ballista Damage:</b> ... according to the formula:
# (2–3)*(hero's attack + 5). This modified ...".
FOOTNOTE_MARK = "*"
FORMULA = re.compile(r"formula:\s*(.+?)\.(?:\s|$)")
# The formula is saved with a space on each side of its multiplication sign, e.g.
# "(2–3) * (hero's attack + 5)".
MULTIPLY = re.compile(r"\s*\*\s*")
# The card shows a gold cost as a number after a gold icon.
GOLD = "gold"

# Images of the war machines, by name: for most, an earlier version of the wiki's image is
# used in place of the current one.
IMAGE_URLS = {
    "Ballista": f"{BASE_URL}/images/archive/4/41/20250130224431%21Creature_Ballista.png",
    "Ammo Cart": f"{BASE_URL}/images/archive/8/88/20250130224508%21Creature_Ammo_Cart.png",
    "First Aid Tent": f"{BASE_URL}/images/6/61/Creature_First_Aid_Tent.png",
    "Catapult": f"{BASE_URL}/images/archive/9/94/20250130224457%21Creature_Catapult.png",
    "Cannon": f"{BASE_URL}/images/archive/6/62/20250130224450%21Creature_Cannon.png",
}

# Prefix of the log line for each card, e.g. "🏹 [WAR_MACHINE: PROCESSED #1]".
LOG_TAG = "WAR_MACHINE"
LOG_EMOJI = "🏹"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content.
SOD_ONLY = "onlysod"

logger = logging.getLogger(__name__)


def find_cards(soup) -> list:
    """Return the stat card of each war machine, in page order."""
    cards = []
    for img in soup.select(f'#mw-content-text img[src$="/{CARD_BACKGROUND}"]'):
        card = img.find_parent("div", style=re.compile(r"position:\s*relative"))
        if card is not None:
            cards.append(card)
    if not cards:
        raise ValueError(f"No war machine cards found at {PAGE_URL}")
    return cards


def card_texts(card) -> list[str]:
    """Return the texts of the card's innermost <div>s, in order, without the empty ones:
    its name, level, each stat label followed by its value, and its special abilities."""
    texts = (cell_text(div) for div in card.find_all("div") if not div.find("div"))
    return [text for text in texts if text]


def stat(texts: list[str], label: str, default: str | None = None) -> str:
    """Return the value that follows the label on the card."""
    if label not in texts:
        if default is None:
            raise ValueError(f"no {label}")
        return default
    index = texts.index(label) + 1
    if index >= len(texts):
        raise ValueError(f"no value for {label}")
    return texts[index]


def parse_cost(card) -> str:
    """E.g. "1500 gold", or "N/A" for the Catapult, which cannot be bought."""
    label = card.find("div", string=COST)
    if label is None:
        raise ValueError(f"no {COST}")
    value = label.find_next("div")
    text = cell_text(value)
    if text.isdigit():
        if value.find("img", src=re.compile("Gold")) is None:
            raise ValueError(f"cost {text} has no gold icon")
        return f"{text} {GOLD}"
    return text


def parse_damage(card, name: str, value: str) -> str:
    """Return the damage, replacing one marked with a footnote by the formula the footnote
    gives, e.g. "(4–7) * (hero's attack + 1)"."""
    if not value.endswith(FOOTNOTE_MARK):
        return value
    title = f"{FOOTNOTE_MARK}{name} {DAMAGE}:"
    label = card.find_next("b", string=lambda text: text and text.strip() == title)
    if label is None:
        raise ValueError(f"no footnote {title}")
    match = FORMULA.search(cell_text(label.parent))
    if match is None:
        raise ValueError(f"no formula in footnote {title}")
    return MULTIPLY.sub(" * ", match.group(1))


def parse_card(card) -> WarMachine:
    texts = card_texts(card)
    name = texts[0]
    return WarMachine(
        name=name,
        attack=int(stat(texts, ATTACK)),
        defense=int(stat(texts, DEFENSE)),
        shots=int(stat(texts, SHOTS, default="0")),
        damage=parse_damage(card, name, stat(texts, DAMAGE)),
        health=int(stat(texts, HEALTH)),
        cost=parse_cost(card),
        # The special abilities are the card's last text.
        special=texts[-1],
        url=PAGE_URL,
    )


def scrape(session, limit=None) -> list[WarMachine]:
    soup = fetch_soup(session, PAGE_URL)
    # Content that differs between editions, on the cards and in the damage footnotes, is
    # given for both; keep Horn of the Abyss.
    for tag in soup.select(f"#mw-content-text .{SOD_ONLY}"):
        tag.extract()
    cards = find_cards(soup)[:limit]

    war_machines: list[WarMachine] = []
    for number, card in enumerate(cards, start=1):
        try:
            war_machine = parse_card(card)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped card #%s, could not parse it: %s", number, exc)
            continue

        image_url = IMAGE_URLS.get(war_machine.name)
        if image_url is None:
            logger.warning("No image URL for %s", war_machine.name)
        else:
            war_machine.image_file = f"{IMAGE_PATH}/{Path(urllib.parse.unquote(image_url)).name}"
        war_machines.append(war_machine)
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, war_machine.name)
        if image_url is not None:
            download_image(session, image_url, OUTPUT_DIR / war_machine.image_file)

    missing = IMAGE_URLS.keys() - {war_machine.name for war_machine in war_machines}
    if missing and limit is None:
        logger.warning("War machines not found on the page: %s", ", ".join(sorted(missing)))
    return war_machines


DATASET = Dataset(
    name="war-machines",
    label="war machines",
    json_key="warMachines",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
