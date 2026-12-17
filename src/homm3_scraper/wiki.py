"""Constants and helpers shared by the heroes.thelazy.net scrapers."""

import logging
import sys
import time
from pathlib import Path

import requests

BASE_URL = "https://heroes.thelazy.net"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "output"
USER_AGENT = "artifact-scraper/1.0 (https://heroes.thelazy.net research script)"

logger = logging.getLogger(__name__)


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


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
