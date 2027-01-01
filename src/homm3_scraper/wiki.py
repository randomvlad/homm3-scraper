"""Constants and helpers shared by the heroes.thelazy.net scrapers."""

import json
import logging
import re
import sys
import time
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from homm3_scraper.images import set_dpi

BASE_URL = "https://heroes.thelazy.net"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"
# Images made by hand for items the wiki has none for.
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"
USER_AGENT = "homm3-scraper/1.0 (https://heroes.thelazy.net research script)"

# Icons marking which edition a stat or text applies to.
EDITION_ICONS = {"Horn of the Abyss", "The Shadow of Death"}

# Errors raised by parsing a table row that does not have the expected structure.
PARSE_ERRORS = (AttributeError, IndexError, KeyError, TypeError, ValueError)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Dataset:
    """A scraped dataset, written to output/<json_key>.json."""

    # Name on the command line, e.g. "external-dwellings".
    name: str
    # Plural name for log messages, e.g. "external dwellings".
    label: str
    # Top-level key of the JSON file, and its file name.
    json_key: str
    image_dir: Path
    # Starts each of the dataset's log lines, e.g. "🏺".
    log_emoji: str
    # Scrapes the items, downloading their images. Takes the session and the maximum
    # number of table rows to process (None for all).
    scrape: Callable[[requests.Session, int | None], Sequence[Any]]

    @property
    def output_json(self) -> Path:
        return OUTPUT_DIR / f"{self.json_key}.json"


def format_kb(size: int) -> str:
    return f"{size / 1024:,.1f} KB"


def summarize(dataset: Dataset, items) -> str:
    """Describe the written JSON file and the images its items reference, e.g.
    "🏺 [SUMMARY] artifacts.json: 156 items (98.2 KB); Images: 156 (310.5 KB)".

    Images count once each, and only if they are on disk: a failed download is left out.
    """
    image_paths = {OUTPUT_DIR / image for item in items for image in item.all_image_files()}
    image_sizes = [path.stat().st_size for path in image_paths if path.is_file()]
    return (
        f"{dataset.log_emoji} [SUMMARY] {dataset.output_json.name}: "
        f"{len(items)} items ({format_kb(dataset.output_json.stat().st_size)}); "
        f"Images: {len(image_sizes)} ({format_kb(sum(image_sizes))})"
    )


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def fetch_soup(session, url) -> BeautifulSoup:
    resp = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def icon_name(img) -> str:
    """Return the file name of an <img>, e.g. "Hero_Gem_(HotA).png"."""
    return urllib.parse.unquote(Path(img["src"]).name)


def find_table(soup, columns, page_url, selector="table.wikitable"):
    """Return the first table that has all the columns, and a mapping of column name to
    cell index."""
    for table in soup.select(selector):
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if all(column in headers for column in columns):
            return table, {column: headers.index(column) for column in columns}
    raise ValueError(f"No table with columns {', '.join(columns)} found at {page_url}")


def find_header_table(soup, header: str, page_url):
    """Return the first table whose header row reads header."""
    for table in soup.select("#mw-content-text table"):
        th = table.find("th")
        if th and th.get_text(strip=True) == header:
            return table
    raise ValueError(f"No table headed {header} found at {page_url}")


def cell_text(tag) -> str:
    """Convert a table cell to text, with a newline for each <br> or paragraph, and without
    edition icons. Removes the icons from the tag."""
    # Edition icons follow the text they apply to.
    for img in tag.find_all("img", alt=EDITION_ICONS):
        img.extract()

    parts = []
    for node in tag.descendants:
        if node.name in ("br", "p"):
            parts.append("\n")
        elif isinstance(node, str):
            # Newlines in the HTML source are not line breaks.
            parts.append(re.sub(r"\s+", " ", node))
    # Dropped icons can leave a space behind, e.g. "by 20% ." or "(power x 15 ))".
    text = re.sub(r" +(?=[.,;)])", "", "".join(parts))
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def download_image(session, image_url, dest: Path):
    """Download an image to dest, unless it already exists, and set its resolution to 72 DPI.
    The resolution is set on an existing image too, so a run fixes earlier downloads.
    A failure is logged, not raised."""
    if not dest.exists():
        try:
            resp = session.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("Failed to download %s: %s", image_url, exc)
            return
        dest.write_bytes(resp.content)
        time.sleep(0.1)
    set_dpi(dest)


def write_output(dataset: Dataset, items, generated_on: str):
    output = {
        dataset.json_key: {
            "generatedOn": generated_on,
            "count": len(items),
            "items": [item.to_dict() for item in items],
        }
    }
    dataset.output_json.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d %s to %s", len(items), dataset.label, dataset.output_json)
    logger.info("Images saved under %s", dataset.image_dir)
