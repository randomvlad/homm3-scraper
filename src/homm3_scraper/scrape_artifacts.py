#!/usr/bin/env python3
"""Scrape the HoMM3 artifact list from heroes.thelazy.net into output/artifacts.json,
and download each artifact's image into output/images/artifacts."""

import argparse
import json
import logging
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from homm3_scraper.models import Artifact, Effect

BASE_URL = "https://heroes.thelazy.net"
PAGE_URL = f"{BASE_URL}/index.php/List_of_artifacts"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"
OUTPUT_JSON = OUTPUT_DIR / "artifacts.json"
IMAGE_DIR = OUTPUT_DIR / "images/artifacts"
USER_AGENT = "artifact-scraper/1.0 (https://heroes.thelazy.net research script)"

logger = logging.getLogger(__name__)

SKILL_PATTERN = re.compile(r"([+-]\d+)\s*(Attack|Defense|Power|Knowledge)\s*skill", re.IGNORECASE)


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


def parse_row(tr) -> tuple[Artifact, str, str] | None:
    tds = tr.find_all("td")
    if len(tds) < 7:
        return None

    links = tds[0].find_all("a", href=True)
    img = tds[0].find("img", src=True)
    if not links or img is None:
        return None
    # The first <a> wraps the thumbnail image (no text); the text link comes after it.
    link = next((a for a in links if a.get_text(strip=True)), links[-1])

    name = link.get_text(strip=True)
    url = BASE_URL + link["href"]
    image_url = BASE_URL + img["src"]
    image_filename = urllib.parse.unquote(Path(img["src"]).name)

    expansion_id = ""
    exp_img = tds[1].find("img")
    if exp_img and exp_img.get("alt"):
        expansion_id = exp_img["alt"].split(" - ")[0].strip()

    slot = tds[2].get_text(strip=True)
    artifact_class = tds[3].get_text(strip=True)

    cost_digits = re.sub(r"\D", "", tds[4].get_text(strip=True))
    cost = int(cost_digits) if cost_digits else None

    artifact = Artifact(
        name=name,
        expansion_id=expansion_id,
        slot=slot,
        artifact_class=artifact_class,
        cost=cost,
        effect=parse_effect_cell(tds[5]),
        combo=parse_combo_cell(tds[6]),
        url=url,
        image_file=f"{IMAGE_DIR.relative_to(OUTPUT_DIR).as_posix()}/{image_filename}",
    )
    return artifact, image_url, image_filename


def download_image(session, image_url, filename):
    dest = IMAGE_DIR / filename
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


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def main(limit=None):
    generated_on = datetime.now(timezone.utc).isoformat(timespec="seconds")
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    resp = session.get(PAGE_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")
    rows = table.find_all("tr")[1:][:limit]

    artifacts: list[Artifact] = []
    count = 0
    for tr in rows:
        parsed = parse_row(tr)
        if parsed is None:
            continue
        artifact, image_url, image_filename = parsed
        artifacts.append(artifact)
        count += 1
        logger.info("[PROCESSED #%s] %s", count, artifact.name)

        try:
            download_image(session, image_url, image_filename)
        except requests.RequestException as exc:
            logger.warning("Failed to download %s: %s", image_url, exc)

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
