#!/usr/bin/env python3
"""Scrape the HoMM3 artifact list from heroes.thelazy.net into output/artifacts.json,
and download each artifact's image into output/images/artifacts."""

import argparse
import json
import logging
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from homm3_scraper.models import Artifact, Effect
from homm3_scraper.wiki import (
    BASE_URL,
    OUTPUT_DIR,
    USER_AGENT,
    configure_logging,
    download_image,
)

PAGE_URL = f"{BASE_URL}/index.php/List_of_artifacts"
OUTPUT_JSON = OUTPUT_DIR / "artifacts.json"
IMAGE_DIR = OUTPUT_DIR / "images" / "artifacts"
# Image paths in the JSON are relative to the output directory.
IMAGE_PATH = IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()

COLUMNS = ("Artifact", "Slot", "Class", "Cost", "Effect", "Combination")

logger = logging.getLogger(__name__)

SKILL_PATTERN = re.compile(r"([+-]\d+)\s*(Attack|Defense|Power|Knowledge)\s*skill", re.IGNORECASE)


def find_artifact_table(soup):
    """Return the artifact table and a mapping of column name to cell index."""
    for table in soup.select("table.sortable"):
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if all(column in headers for column in COLUMNS):
            return table, {column: headers.index(column) for column in COLUMNS}
    raise ValueError(f"No table with columns {', '.join(COLUMNS)} found at {PAGE_URL}")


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
    Anything else is kept verbatim as "text" effects so no information is lost.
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
            text_effects.append(Effect(type="text", description=remainder))

    if skills:
        return [Effect(type="primary_skill", **skills), *text_effects]
    return text_effects


def parse_combo_cell(td):
    text = td.get_text().replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_row(tr, columns) -> tuple[Artifact, str]:
    """Parse a row into its artifact and the image URL."""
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

    artifact = Artifact(
        name=name,
        slot=slot,
        artifact_class=artifact_class,
        cost=cost,
        effect=parse_effect_cell(effect_td),
        combo=parse_combo_cell(combo_td),
        url=urllib.parse.urljoin(BASE_URL, link["href"]),
        image_file=f"{IMAGE_PATH}/{image_filename}",
    )
    return artifact, urllib.parse.urljoin(BASE_URL, image_path)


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

    table, columns = find_artifact_table(BeautifulSoup(resp.text, "html.parser"))
    rows = table.find_all("tr")[1:][:limit]

    artifacts: list[Artifact] = []
    for number, tr in enumerate(rows, start=1):
        try:
            artifact, image_url = parse_row(tr, columns)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Skipped row #%s, could not parse it: %s", number, exc)
            continue
        artifacts.append(artifact)
        logger.info("[PROCESSED #%s] %s", number, artifact.name)
        download_image(session, image_url, OUTPUT_DIR / artifact.image_file)

    output = {
        "artifacts": {
            "generatedOn": generated_on,
            "count": len(artifacts),
            "items": [artifact.to_dict() for artifact in artifacts],
        }
    }
    OUTPUT_JSON.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d artifacts to %s", len(artifacts), OUTPUT_JSON)
    logger.info("Images saved under %s", IMAGE_DIR)


if __name__ == "__main__":
    args = parse_args()
    configure_logging()
    main(limit=args.limit)
