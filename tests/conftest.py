"""Shared fixtures. No test contacts the wiki: pages come from tests/fixtures/pages, through
the scraper's own page cache, and images are made up.

The pages are cut down to the table rows, cards and boxes of the items in items-sample.json,
plus a few rows that must be left out. To add an item, save its pages with --cache and cut
them down the same way.
"""

import io
from pathlib import Path
from urllib.parse import unquote

import pytest
import requests
from PIL import Image

from homm3_scraper import cli, wiki

PAGES_DIR = Path(__file__).parent / "fixtures" / "pages"
# WebP images that are not animated on the wiki. The others are, so that the tests cover
# objects that keep their WebP although it is animated.
STILL_WEBP = ("Black_Market", "Cyclops_Stockpile", "Resource_wood", "Guardhouse", "Dragon_Cliffs")


def make_image(url: str) -> bytes:
    """Return a small image in the format of the URL, animated if the wiki's is."""
    name = unquote(url).rsplit("/", 1)[-1]
    image_format = {"webp": "WEBP", "png": "PNG", "gif": "GIF"}[name.rsplit(".", 1)[-1].lower()]
    frames = [Image.new("RGBA", (4, 4), color) for color in ("red", "blue")]
    animated = image_format == "WEBP" and not name.startswith(STILL_WEBP)
    options = {"save_all": True, "append_images": frames[1:], "duration": 100} if animated else {}
    buffer = io.BytesIO()
    frames[0].save(buffer, image_format, **options)
    return buffer.getvalue()


def response(url: str, content: bytes) -> requests.Response:
    resp = requests.Response()
    resp.status_code = 200
    resp.url = url
    resp.encoding = "utf-8"
    resp._content = content
    return resp


@pytest.fixture(autouse=True)
def requested(monkeypatch) -> list[str]:
    """Replace the network, and the waits for it. Returns the URLs requested so far: images
    are served, and pages fail, as if the wiki were down."""
    urls: list[str] = []

    def get(self, url, **kwargs):
        urls.append(url)
        if "/images/" in url:
            return response(url, make_image(url))
        raise requests.ConnectionError(f"no network in tests: {url}")

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(wiki.time, "sleep", lambda seconds: None)
    return urls


@pytest.fixture
def scrape(monkeypatch, tmp_path):
    """Return a function that runs the command on the saved pages, writing to
    tmp_path / "output", and returns its exit code."""

    def run(*args: str, pages_dir: Path = PAGES_DIR) -> int:
        monkeypatch.setattr(cli, "CACHE_DIR", pages_dir)
        return cli.main([*args, "--cache", "--output-dir", str(tmp_path / "output")])

    return run
