"""Constants and helpers shared by the heroes.thelazy.net scrapers."""

import json
import logging
import re
import sys
import time
import urllib.parse
from collections.abc import Callable, Container, Iterable, Sequence
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from homm3_scraper.images import set_dpi

BASE_URL = "https://heroes.thelazy.net"
# The repository, unless the package is installed elsewhere, outside of it.
ROOT = Path(__file__).resolve().parents[2]
# Where files are written by default: in the repository, or else in the current folder.
WORK_DIR = ROOT if (ROOT / "pyproject.toml").is_file() else Path.cwd()
OUTPUT_DIR = WORK_DIR / "output"
# Wiki pages saved with --cache.
CACHE_DIR = WORK_DIR / ".cache" / "pages"
# Images made by hand for items the wiki has none for.
ASSETS_DIR = ROOT / "assets"
USER_AGENT = (
    f"homm3-scraper/{version('homm3-scraper')} (https://heroes.thelazy.net research script)"
)

# Icons marking which edition a stat or text applies to.
EDITION_ICONS = {"Horn of the Abyss", "The Shadow of Death"}
# Class of the content shown only for The Shadow of Death edition, which the wiki gives
# beside the Horn of the Abyss content: whole table rows, cell contents, images and text.
SOD_ONLY = "onlysod"

# Seconds to wait before fetching each item's own page, so the wiki does not rate limit the
# scraper (HTTP 429 Too Many Requests).
PAGE_DELAY = 0.5

# Failed requests are retried this many times: on connection errors, timeouts and these HTTP
# statuses. The first retry is immediate, the next ones wait 4, 8 and 16 seconds, unless the
# wiki's Retry-After header asks for another wait, of which at most MAX_RETRY_WAIT is kept.
RETRIES = 4
RETRY_STATUSES = (429, 500, 502, 503, 504)
RETRY_BACKOFF = 2
MAX_RETRY_WAIT = 120
# An item whose page cannot be fetched is skipped, but after this many in a row the wiki is
# taken to be down and the dataset fails, which keeps its previous JSON file.
MAX_FAILED_PAGES = 3

# Errors raised by parsing a table row that does not have the expected structure.
PARSE_ERRORS = (AttributeError, IndexError, KeyError, TypeError, ValueError)
# Errors raised by fetching and parsing an item's own page.
PAGE_ERRORS = (requests.RequestException, *PARSE_ERRORS)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Dataset:
    """A scraped dataset, written to <json_key>.json in the output directory."""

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
    # Scrapes the items, downloading their images. Takes the session, the output directory
    # and the maximum number of table rows to process (None for all).
    scrape: Callable[[requests.Session, Path, int | None], Sequence[Any]]
    # The table rows that the last scrape skipped because of an error, e.g. "#12 Gem".
    skipped: list[str] = field(default_factory=list)

    @property
    def json_name(self) -> str:
        return f"{self.json_key}.json"

    def log_row(self, action: str, number: int, name: str):
        """Log what was done with a table row, e.g. "PROCESSED" or "IGNORED"."""
        logger.info("%s [%s: %s #%s] %s", self.log_emoji, self.log_tag, action, number, name)

    def skip_row(self, number: int, reason: str, name: str = ""):
        """Report a table row that is left out because of an error."""
        row = f"#{number} {name}".strip()
        logger.warning("Skipped row %s: %s", row, reason)
        self.skipped.append(row)


def format_kb(size: int) -> str:
    return f"{size / 1024:,.1f} KB"


def summarize(dataset: Dataset, items, output_dir: Path) -> str:
    """Describe the written JSON file and the images its items reference, e.g.
    "🏺 [SUMMARY] artifacts.json: 156 items (98.2 KB); Images: 156 (310.5 KB)",
    followed by e.g. "; Skipped rows: 2" if there are any.

    Images count once each, and only if they are on disk: a failed download is left out.
    """
    image_paths = {output_dir / image for item in items for image in item.all_image_files()}
    image_sizes = [path.stat().st_size for path in image_paths if path.is_file()]
    skipped = f"; Skipped rows: {len(dataset.skipped)}" if dataset.skipped else ""
    return (
        f"{dataset.log_emoji} [SUMMARY] {dataset.json_name}: "
        f"{len(items)} items ({format_kb((output_dir / dataset.json_name).stat().st_size)}); "
        f"Images: {len(image_sizes)} ({format_kb(sum(image_sizes))}){skipped}"
    )


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


class LoggedRetry(Retry):
    """Logs retries after an HTTP error status, as urllib3 logs only those after connection
    errors: a wait would look like the scraper hangs."""

    def sleep(self, response=None):
        if response is not None:
            logger.warning("HTTP %s from %s, retrying", response.status, self.history[-1].url)
        super().sleep(response)


class WikiUnavailableError(Exception):
    """Too many pages in a row could not be fetched."""


class WikiSession(requests.Session):
    """A session that retries failed requests. Once out of retries, it raises the connection
    error, or returns the response with the error status. With a cache_dir, pages are saved
    there, and read from there from then on."""

    def __init__(self, cache_dir: Path | None = None):
        super().__init__()
        self.cache_dir = cache_dir
        # Number of pages read from the cache.
        self.cached_pages = 0
        # Item pages in a row that could not be fetched.
        self.failed_pages = 0
        retry = LoggedRetry(
            total=RETRIES,
            status_forcelist=RETRY_STATUSES,
            backoff_factor=RETRY_BACKOFF,
            retry_after_max=MAX_RETRY_WAIT,
            raise_on_status=False,
        )
        self.mount("https://", HTTPAdapter(max_retries=retry))

    def cache_file(self, url: str) -> Path | None:
        """Return the file a page is saved in, e.g. "Gem.html", or None without a cache."""
        if self.cache_dir is None:
            return None
        page = urllib.parse.urldefrag(url).url.removeprefix(f"{BASE_URL}/index.php").lstrip("/?")
        return self.cache_dir / f"{urllib.parse.quote(page, safe="%'()=&+,!")}.html"

    def is_cached(self, url: str) -> bool:
        file = self.cache_file(url)
        return file is not None and file.is_file()


def fetch_html(session: WikiSession, url) -> str:
    """Return the HTML of a page, from the cache if the session has one."""
    file = session.cache_file(url)
    if file and file.is_file():
        session.cached_pages += 1
        return file.read_bytes().decode()
    resp = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    if file:
        file.parent.mkdir(parents=True, exist_ok=True)
        # Renamed once complete, so that an interrupted run leaves no partial page.
        partial = file.with_suffix(".partial")
        partial.write_bytes(resp.text.encode())
        partial.replace(file)
    return resp.text


def fetch_soup(session: WikiSession, url) -> BeautifulSoup:
    return BeautifulSoup(fetch_html(session, url), "html.parser")


def fetch_item_page(session: WikiSession, url) -> BeautifulSoup:
    """Fetch the page of a single item, after a delay unless it is cached, as there is one for
    each item. Raise WikiUnavailableError instead of the request's error after
    MAX_FAILED_PAGES in a row."""
    if not session.is_cached(url):
        time.sleep(PAGE_DELAY)
    try:
        soup = fetch_soup(session, url)
    except requests.RequestException as exc:
        session.failed_pages += 1
        if session.failed_pages < MAX_FAILED_PAGES:
            raise
        session.failed_pages = 0
        raise WikiUnavailableError(f"{MAX_FAILED_PAGES} pages in a row failed: {exc}") from exc
    session.failed_pages = 0
    return soup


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


def format_ranges(text: str) -> str:
    """Write number ranges with an en dash, as the wiki mostly does, e.g. "4-7" -> "4–7". Left
    as they are: lists of numbers such as "500-1000-1500"."""
    return re.sub(r"(?<![\d-])(\d+)-(\d+)(?![\d-])", r"\1–\2", text)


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


def warn_unused(table: str, keys: Iterable, used: Container):
    """Warn about entries of a table of exceptions whose key is not among those used: the
    wiki has changed, and they no longer do anything."""
    unused = [" / ".join(key) if isinstance(key, tuple) else key for key in keys if key not in used]
    if unused:
        logger.warning("%s entries that match nothing: %s", table, ", ".join(sorted(unused)))


def write_output(dataset: Dataset, items, generated_on: str, output_dir: Path):
    json_file = output_dir / dataset.json_name
    output = {
        dataset.json_key: {
            "generatedOn": generated_on,
            "count": len(items),
            "items": [item.to_dict() for item in items],
        }
    }
    json_file.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d %s to %s", len(items), dataset.label, json_file)
    logger.info("Images saved under %s", output_dir / dataset.image_path)
