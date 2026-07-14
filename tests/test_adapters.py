from lino_corpus_ingest import parse_sitemap_links


def test_parse_sitemap_links_scopes_to_osmap_div() -> None:
    html = (
        "<nav id='topnav'><a href='/login'>Login</a></nav>"
        "<div id='osmap'>"
        "<a href='/kinetics'>Kinetics</a>"
        "<a href='/immobilisation'>Immobilisation</a>"
        "</div>"
        "<footer><a href='/contact'>Contact</a></footer>"
    )
    links = parse_sitemap_links(html, "https://www.sprpages.nl")

    assert links == (
        "https://www.sprpages.nl/kinetics",
        "https://www.sprpages.nl/immobilisation",
    )


def test_parse_sitemap_links_excludes_off_host_and_dedupes() -> None:
    html = (
        "<div id='osmap'>"
        "<a href='/a'>A</a>"
        "<a href='/a'>A again</a>"
        "<a href='https://external.example.com/x'>external</a>"
        "<a href='mailto:x@example.com'>mail</a>"
        "</div>"
    )
    links = parse_sitemap_links(html, "https://www.sprpages.nl")

    assert links == ("https://www.sprpages.nl/a",)


def test_parse_sitemap_links_handles_nested_divs() -> None:
    html = (
        "<div id='osmap'>"
        "<div class='level'><a href='/deep'>Deep</a></div>"
        "</div>"
        "<a href='/after-osmap'>After</a>"
    )
    links = parse_sitemap_links(html, "https://www.sprpages.nl")

    # The link nested inside osmap is kept; the one after the closing div is not.
    assert links == ("https://www.sprpages.nl/deep",)
