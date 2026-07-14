"""SPR-Pages Joomla ``com_osmap`` sitemap adapter.

Ported verbatim from the ``_LinkParser`` / ``parse_sitemap_links`` logic in
``_ingest/_fetch.py``.

This adapter is deliberately named for the *specific* sitemap it handles — the
Joomla ``com_osmap`` component, which wraps all content links inside a
``<div id="osmap">``. Links outside that element (header/footer nav, login,
forum, search, contact) are excluded by tracking nesting depth. It is NOT a
generic sitemap parser; other sitemap formats need their own adapter.
"""

from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

# The Joomla com_osmap sitemap wraps all content links inside a div whose id
# is "osmap".  Links outside that element (header/footer nav, login, forum,
# search, contact) are excluded by tracking nesting depth.
_OSMAP_CONTAINER_TAG = "div"
_OSMAP_CONTAINER_ID = "osmap"


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self._inside_osmap: bool = False
        self._osmap_depth: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {name: value for name, value in attrs}
        if tag == _OSMAP_CONTAINER_TAG and attr_map.get("id") == _OSMAP_CONTAINER_ID:
            self._inside_osmap = True
            self._osmap_depth = 1
            return
        if self._inside_osmap:
            if tag == _OSMAP_CONTAINER_TAG:
                self._osmap_depth += 1
            if tag == "a":
                href = attr_map.get("href")
                if href is not None:
                    self.hrefs.append(href)

    def handle_endtag(self, tag: str) -> None:
        if self._inside_osmap and tag == _OSMAP_CONTAINER_TAG:
            self._osmap_depth -= 1
            if self._osmap_depth == 0:
                self._inside_osmap = False


def parse_sitemap_links(html: str, base_url: str) -> tuple[str, ...]:
    parser = _LinkParser()
    parser.feed(html)
    parser.close()
    host = urlparse(base_url).netloc
    links: list[str] = []
    seen: set[str] = set()
    for href in parser.hrefs:
        absolute = urljoin(base_url + "/", href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"} or parsed.netloc != host:
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append(absolute)
    return tuple(links)
