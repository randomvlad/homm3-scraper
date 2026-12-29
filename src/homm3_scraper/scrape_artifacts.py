"""Scrape the HoMM3 artifact list from heroes.thelazy.net into output/artifacts.json,
and download each artifact's image into output/images/artifacts."""

import logging
import re
import urllib.parse
from pathlib import Path

from bs4 import BeautifulSoup

from homm3_scraper.models import Artifact, Effect
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
    find_table,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_artifacts"
IMAGE_DIR = OUTPUT_DIR / "images" / "artifacts"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

COLUMNS = ("Artifact", "Slot", "Class", "Cost", "Effect", "Combination")

# Prefix of the log line for each table row, e.g. "🏺 [ARTIFACT: PROCESSED #1]".
LOG_TAG = "ARTIFACT"
LOG_EMOJI = "🏺"

# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content, e.g. "15% 30% Necromancy" for HotA then SoD.
SOD_ONLY = "onlysod"

# Artifact name -> description of an effect to remove. Notes about The Shadow of Death
# that don't apply with Horn of the Abyss as the baseline.
REMOVED_EFFECTS = {"Badge of Courage": "Bug: immunity to Mind spells (fixed in Horn of the Abyss)"}

# Artifact name -> effects that replace the parsed ones. The wiki words the Vial of Dragon
# Blood's bonus like a hero's primary skills ("+5 Attack skill, +5 Defense skill to allied
# Dragons"), but it goes to the Dragons, not the hero, so keep it as a single text effect.
REPLACED_EFFECTS = {
    "Vial of Dragon Blood": [
        Effect(type="text", description="Allied Dragons gain +5 attack skill and +5 defense skill")
    ],
}

logger = logging.getLogger(__name__)

SKILL_PATTERN = re.compile(r"([+-]\d+)\s*(Attack|Defense|Power|Knowledge)\s*skill", re.IGNORECASE)
# A single "+N Luck" or "+N Morale" bonus, e.g. one part of "+1 Luck, +1 Morale".
LUCK_MORALE_PATTERN = re.compile(r"[+-]\d+\s*(?:Luck|Morale)", re.IGNORECASE)


def split_luck_morale(text: str) -> list[str]:
    """Split a line made up only of comma-separated Luck/Morale bonuses into its parts.

    "+1 Luck, +1 Morale" becomes ["+1 Luck", "+1 Morale"]; any other line is
    returned unchanged as a single item.
    """
    parts = [part.strip() for part in text.split(",")]
    if len(parts) > 1 and all(LUCK_MORALE_PATTERN.fullmatch(part) for part in parts):
        return parts
    return [text]


def get_cell_lines(td):
    """Split a table cell into logical text lines, treating <p> and <br> as line breaks."""
    cell = BeautifulSoup(str(td), "html.parser").find("td")
    for br in cell.find_all("br"):
        br.replace_with("\n")

    lines = []
    buffer = []

    def flush(text):
        text = text.replace("\xa0", " ")
        for part in text.split("\n"):
            part = re.sub(r"\s{2,}", " ", part).strip(" •\t")
            if part:
                lines.append(part)

    for child in cell.children:
        if getattr(child, "name", None) == "p":
            flush("".join(buffer))
            buffer.clear()
            flush(child.get_text())
        else:
            buffer.append(child.get_text() if hasattr(child, "get_text") else str(child))
    flush("".join(buffer))
    return lines


def parse_effect_cell(td) -> list[Effect]:
    """Turn the Effect cell into a list of effects.

    All "+N Attack/Defense/Power/Knowledge skill" bonuses, even when spread over
    several lines, are combined into a single leading "primary_skill" effect.
    Anything else is kept verbatim as "text" effects so no information is lost,
    except that combined Luck/Morale bonuses ("+1 Luck, +1 Morale") become one
    "text" effect per bonus.
    """
    skills: dict[str, int] = {}
    text_effects = []
    for line in get_cell_lines(td):
        for value, skill in SKILL_PATTERN.findall(line):
            key = skill.lower()
            skills[key] = skills.get(key, 0) + int(value)

        remainder = SKILL_PATTERN.sub("", line)
        if remainder != line:
            remainder = re.sub(r"\s{2,}", " ", remainder).strip(" ,")
        if remainder:
            text_effects.extend(
                Effect(type="text", description=part) for part in split_luck_morale(remainder)
            )

    if skills:
        return [Effect(type="primary_skill", **skills), *text_effects]
    return text_effects


def parse_combo_cell(td):
    text = td.get_text().replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_row(tr, columns) -> tuple[Artifact, str]:
    """Parse a row into its artifact and the image URL."""
    # Values that differ between editions are given for both; keep Horn of the Abyss.
    for tag in tr.select(f".{SOD_ONLY}"):
        tag.extract()

    tds = tr.find_all("td", recursive=False)
    artifact_td, slot_td, class_td, cost_td, effect_td, combo_td = (
        tds[columns[column]] for column in COLUMNS
    )

    links = artifact_td.find_all("a", href=True)
    img = artifact_td.find("img", src=True)
    if not links or img is None:
        raise ValueError("artifact has no link or image")
    # The first <a> wraps the thumbnail image (no text); the text link comes after it.
    link = next((a for a in links if a.get_text(strip=True)), links[-1])

    name = link.get_text(strip=True)
    image_path = img["src"]
    image_filename = Path(urllib.parse.unquote(image_path)).name

    slot = slot_td.get_text(strip=True)
    artifact_class = class_td.get_text(strip=True)

    cost_digits = re.sub(r"\D", "", cost_td.get_text(strip=True))
    cost = int(cost_digits) if cost_digits else None

    effects = parse_effect_cell(effect_td)
    if removed := REMOVED_EFFECTS.get(name):
        kept = [effect for effect in effects if effect.description != removed]
        if len(kept) == len(effects):
            logger.warning("Effect to remove from %s not found: %s", name, removed)
        effects = kept
    if replaced := REPLACED_EFFECTS.get(name):
        effects = list(replaced)

    artifact = Artifact(
        name=name,
        slot=slot,
        artifact_class=artifact_class,
        cost=cost,
        effect=effects,
        combo=parse_combo_cell(combo_td),
        url=urllib.parse.urljoin(BASE_URL, link["href"]),
        image_file=f"{IMAGE_PATH}/{image_filename}",
    )
    return artifact, urllib.parse.urljoin(BASE_URL, image_path)


def scrape(session, limit=None) -> list[Artifact]:
    table, columns = find_table(
        fetch_soup(session, PAGE_URL), COLUMNS, PAGE_URL, selector="table.sortable"
    )
    rows = table.find_all("tr")[1:][:limit]

    artifacts: list[Artifact] = []
    for number, tr in enumerate(rows, start=1):
        try:
            artifact, image_url = parse_row(tr, columns)
        except PARSE_ERRORS as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue
        artifacts.append(artifact)
        logger.info("%s [%s: PROCESSED #%s] %s", LOG_EMOJI, LOG_TAG, number, artifact.name)
        download_image(session, image_url, OUTPUT_DIR / artifact.image_file)
    return artifacts


DATASET = Dataset(
    name="artifacts",
    label="artifacts",
    json_key="artifacts",
    image_dir=IMAGE_DIR,
    log_emoji=LOG_EMOJI,
    scrape=scrape,
)
