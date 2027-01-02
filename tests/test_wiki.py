import pytest
import requests
from bs4 import BeautifulSoup
from conftest import response

from homm3_scraper import wiki
from homm3_scraper.wiki import BASE_URL, WikiSession

GEM_URL = f"{BASE_URL}/index.php/Gem"


def tag(html: str):
    return BeautifulSoup(html, "html.parser")


@pytest.fixture
def online(monkeypatch) -> list[str]:
    """Serve pages too. Returns the URLs requested."""
    urls: list[str] = []

    def get(self, url, **kwargs):
        urls.append(url)
        resp = response(url, "<p>Gem\r\n– é</p>".encode())
        if url.endswith("Missing"):
            resp.status_code = 404
        return resp

    monkeypatch.setattr(requests.Session, "get", get)
    return urls


def test_cached_page_is_fetched_once(online, tmp_path):
    first, second = WikiSession(tmp_path), WikiSession(tmp_path)
    html = wiki.fetch_html(first, GEM_URL)

    assert wiki.fetch_html(second, GEM_URL) == html
    assert online == [GEM_URL]
    assert (first.cached_pages, second.cached_pages) == (0, 1)
    assert [file.name for file in tmp_path.iterdir()] == ["Gem.html"]


def test_no_cache_by_default(online):
    session = WikiSession()
    wiki.fetch_html(session, GEM_URL)
    wiki.fetch_html(session, GEM_URL)
    assert online == [GEM_URL, GEM_URL]


def test_error_page_is_not_cached(online, tmp_path):
    with pytest.raises(requests.HTTPError):
        wiki.fetch_html(WikiSession(tmp_path), f"{BASE_URL}/index.php/Missing")
    assert list(tmp_path.iterdir()) == []


def test_only_pages_that_are_not_cached_wait(online, tmp_path, monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(wiki.time, "sleep", waits.append)
    session = WikiSession(tmp_path)
    wiki.fetch_item_page(session, GEM_URL)
    wiki.fetch_item_page(session, GEM_URL)
    assert waits == [wiki.PAGE_DELAY]


@pytest.mark.parametrize(
    ("page", "name"),
    [
        ("/Gem", "Gem.html"),
        ("/Titan%27s_Lightning_Bolt", "Titan%27s_Lightning_Bolt.html"),
        ("/A/B", "A%2FB.html"),
        ("?title=Category:X&filefrom=Y#media", "title=Category%3AX&filefrom=Y.html"),
    ],
)
def test_cache_file_name(tmp_path, page, name):
    assert WikiSession(tmp_path).cache_file(f"{BASE_URL}/index.php{page}") == tmp_path / name


def test_failed_pages_in_a_row(tmp_path):
    session = WikiSession()
    for _ in range(wiki.MAX_FAILED_PAGES - 1):
        with pytest.raises(requests.ConnectionError):
            wiki.fetch_item_page(session, GEM_URL)
    with pytest.raises(wiki.WikiUnavailableError):
        wiki.fetch_item_page(session, GEM_URL)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("20-30 Troglodyte", "20–30 Troglodyte"),
        ("300–500 Gold or 3-5 Gremlins", "300–500 Gold or 3–5 Gremlins"),
        ("yields 500-1000-1500-2000.", "yields 500-1000-1500-2000."),
        ("20% - 3-6 Gem", "20% - 3–6 Gem"),
        ("a two-way portal, -1 luck", "a two-way portal, -1 luck"),
    ],
)
def test_format_ranges(text, expected):
    assert wiki.format_ranges(text) == expected


@pytest.mark.parametrize(
    ("amount", "resource", "expected"),
    [("2400", "Gold", "2400 gold"), ("1", "Gem", "1 gem"), ("2", "Gem", "2 gems")],
)
def test_format_cost(amount, resource, expected):
    assert wiki.format_cost(amount, resource) == expected


def test_cell_text():
    cell = tag(
        '<td>Speed by\n 20% <img alt="Horn of the Abyss"/>.<br/>Flying <a>x</a> ,<p>Undead</p></td>'
    )
    assert wiki.cell_text(cell) == "Speed by 20%.\nFlying x,\nUndead"


def test_remove_sod_content():
    cell = tag('<td><i class="onlyhota">15%</i><i class="onlysod">30%</i></td>')
    wiki.remove_sod_content(cell)
    assert cell.get_text() == "15%"


def test_find_text_link():
    cell = tag('<td><a href="/image"><img/></a><a href="/Gem">Gem</a></td>')
    assert wiki.find_text_link(cell)["href"] == "/Gem"
    assert wiki.find_text_link(tag("<td>Gem</td>")) is None


def test_warn_unused(caplog):
    wiki.warn_unused("TABLE", ["Gem", ("Boat", "Land"), "Boat"], {"Gem"})
    assert caplog.messages == ["TABLE entries that match nothing: Boat, Boat / Land"]
