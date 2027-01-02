"""Scrape the HoMM3 artifact list from heroes.thelazy.net into output/artifacts.json,
and download each artifact's image into output/images/artifacts."""

import logging
import re
import urllib.parse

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
    find_text_link,
    image_filename,
    remove_sod_content,
    warn_unused,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_artifacts"
# Folder of the images, relative to the output directory as in the JSON.
IMAGE_PATH = "images/artifacts"

COLUMNS = ("Artifact", "Slot", "Class", "Cost", "Effect", "Combination")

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


def effect_lines(td):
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
    for line in effect_lines(td):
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
    remove_sod_content(tr)

    tds = tr.find_all("td", recursive=False)
    artifact_td, slot_td, class_td, cost_td, effect_td, combo_td = (
        tds[columns[column]] for column in COLUMNS
    )

    link = find_text_link(artifact_td)
    img = artifact_td.find("img", src=True)
    if link is None or img is None:
        raise ValueError("artifact has no link or image")

    name = link.get_text(strip=True)
    image_path = img["src"]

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
        image_file=f"{IMAGE_PATH}/{image_filename(image_path)}",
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
            DATASET.skip_row(number, f"could not parse it: {exc}")
            continue
        artifacts.append(artifact)
        DATASET.log_row("PROCESSED", number, artifact.name)
        download_image(session, image_url, OUTPUT_DIR / artifact.image_file)

    if limit is None:
        names = {artifact.name for artifact in artifacts}
        warn_unused("REMOVED_EFFECTS", REMOVED_EFFECTS, names)
        warn_unused("REPLACED_EFFECTS", REPLACED_EFFECTS, names)
    return artifacts


DATASET = Dataset(
    name="artifacts",
    label="artifacts",
    json_key="artifacts",
    image_path=IMAGE_PATH,
    log_emoji="🏺",
    log_tag="ARTIFACT",
    scrape=scrape,
)
