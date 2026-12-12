#!/usr/bin/env python3
"""Scrape the HoMM3 artifact list from heroes.thelazy.net into artifacts.json,
and download each artifact's image into a local "artifacts" folder."""

import argparse
import json
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://heroes.thelazy.net"
PAGE_URL = f"{BASE_URL}/index.php/List_of_artifacts"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"
OUTPUT_JSON = OUTPUT_DIR / "artifacts.json"
IMAGE_DIR = OUTPUT_DIR / "images"
USER_AGENT = "artifact-scraper/1.0 (https://heroes.thelazy.net research script)"
DEFAULT_LIMIT = 10

SKILL_KEYS = {
    "attack": "attack",
    "defense": "defense",
    "power": "spellPower",
    "knowledge": "knowledge",
}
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


def parse_effect_cell(td):
    """Turn the Effect cell into a list of structured effect dicts.

    Lines matching "+N Attack/Defense/Power/Knowledge skill" become
    {"type": "primary_skill", ...}; anything else is kept verbatim as
    {"type": "text", "description": ...} so no information is lost.
    """
    effects = []
    for line in get_cell_lines(td):
        skills = {}
        for match in SKILL_PATTERN.finditer(line):
            value = int(match.group(1))
            key = SKILL_KEYS[match.group(2).lower()]
            skills[key] = skills.get(key, 0) + value
        remainder = SKILL_PATTERN.sub("", line)
        remainder = re.sub(r"\s{2,}", " ", remainder).strip(" ,")

        if skills:
            effects.append({"type": "primary_skill", **skills})
            if remainder:
                effects.append({"type": "text", "description": remainder})
        else:
            effects.append({"type": "text", "description": line})
    return effects


def parse_combo_cell(td):
    text = td.get_text().replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_row(tr):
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

    artifact = {
        "name": name,
        "expansionId": expansion_id,
        "slot": slot,
        "class": artifact_class,
        "cost": cost,
        "effect": parse_effect_cell(tds[5]),
        "combo": parse_combo_cell(tds[6]),
        "url": url,
        "imageFile": f"artifacts/{image_filename}",
    }
    return artifact, image_url, image_filename


def download_image(session, image_url, filename):
    dest = IMAGE_DIR / filename
    if dest.exists():
        return
    resp = session.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    dest.write_bytes(resp.content)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help="maximum number of table rows to scrape and process (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def main(limit=DEFAULT_LIMIT):
    generated_on = datetime.now(timezone.utc).isoformat(timespec="seconds")
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    resp = session.get(PAGE_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")
    rows = table.find_all("tr")[1:][:limit]

    items = []
    for tr in rows:
        parsed = parse_row(tr)
        if parsed is None:
            continue
        artifact, image_url, image_filename = parsed
        items.append(artifact)

        try:
            download_image(session, image_url, image_filename)
        except requests.RequestException as exc:
            print(f"warning: failed to download {image_url}: {exc}")
        time.sleep(0.1)

    output = {
        "artifacts": {
            "generatedOn": generated_on,
            "count": len(items),
            "items": items,
        }
    }
    OUTPUT_JSON.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(items)} artifacts to {OUTPUT_JSON}")
    print(f"Images saved under {IMAGE_DIR}")


if __name__ == "__main__":
    main(limit=parse_args().limit)
