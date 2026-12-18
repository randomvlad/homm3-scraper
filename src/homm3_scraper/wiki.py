"""Constants and helpers shared by the heroes.thelazy.net scrapers."""

import json
import logging
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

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


def find_table(soup, columns, page_url, selector="table.wikitable"):
    """Return the first table that has all the columns, and a mapping of column name to
    cell index."""
    for table in soup.select(selector):
        headers = [th.get_text(strip=True) for th in table.find("tr").find_all("th")]
        if all(column in headers for column in columns):
            return table, {column: headers.index(column) for column in columns}
    raise ValueError(f"No table with columns {', '.join(columns)} found at {page_url}")


def download_image(session, image_url, dest: Path):
    """Download an image to dest, unless it already exists. A failure is logged, not raised."""
    if dest.exists():
        return
    try:
        resp = session.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Failed to download %s: %s", image_url, exc)
        return
    dest.write_bytes(resp.content)
    time.sleep(0.1)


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
