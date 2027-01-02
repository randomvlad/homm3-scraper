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
# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole table rows, cell contents, images and text.
SOD_ONLY = "onlysod"

# Seconds to wait before fetching each item's own page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 1.0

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
    # Folder of the images, relative to the output directory as in the JSON, e.g.
    # "images/artifacts".
    image_path: str
    # Start each of the dataset's log lines, e.g. "🏺" and "ARTIFACT" for
    # "🏺 [ARTIFACT: PROCESSED #1] Centaur's Axe".
    log_emoji: str
    log_tag: str
    # Scrapes the items, downloading their images. Takes the session and the maximum
    # number of table rows to process (None for all).
    scrape: Callable[[requests.Session, int | None], Sequence[Any]]

    @property
    def output_json(self) -> Path:
        return OUTPUT_DIR / f"{self.json_key}.json"

    @property
    def image_dir(self) -> Path:
        return OUTPUT_DIR / self.image_path

    def log_row(self, action: str, number: int, name: str):
        """Log what was done with a table row, e.g. "PROCESSED" or "IGNORED"."""
        logger.info("%s [%s: %s #%s] %s", self.log_emoji, self.log_tag, action, number, name)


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


def fetch_item_page(session, url) -> BeautifulSoup:
    """Fetch the page of a single item, after a delay, as there is one for each item."""
    time.sleep(PAGE_DELAY)
    return fetch_soup(session, url)


def image_filename(url: str) -> str:
    """Return the file name in an image's URL or path, e.g. "Hero_Gem_(HotA).png"."""
    return Path(urllib.parse.unquote(url)).name


def icon_name(img) -> str:
    """Return the file name of an <img>, e.g. "Hero_Gem_(HotA).png"."""
    return image_filename(img["src"])


def is_sod_only(tr) -> bool:
    """Whether a table row is shown only for The Shadow of Death."""
    return SOD_ONLY in tr.get("class", [])


def remove_sod_content(tag):
    """Remove the content within the tag that is shown only for The Shadow of Death. Where
    editions differ the wiki gives both, so this keeps Horn of the Abyss."""
    for sod_tag in tag.select(f".{SOD_ONLY}"):
        sod_tag.extract()


def find_text_link(tag):
    """Return the first link that has text, or None. An item's link often comes after one
    that wraps only its image."""
    return next((a for a in tag.find_all("a", href=True) if a.get_text(strip=True)), None)


def find_cards(soup, background: str) -> list:
    """Return the cards drawn over an image whose file name starts with background, in page
    order. The wiki shows stats on such cards, e.g. over "Creature-box.png"."""
    cards = []
    for img in soup.select("#mw-content-text img[src]"):
        if icon_name(img).startswith(background):
            card = img.find_parent("div", style=re.compile(r"position:\s*relative"))
            if card is not None:
                cards.append(card)
    return cards


def format_cost(amount: str, resource: str) -> str:
    """E.g. "2400 gold" or "2 gems". The gem icon is named in singular, whatever the amount."""
    resource = resource.lower()
    if resource == "gem" and amount != "1":
        resource = "gems"
    return f"{amount} {resource}"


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
