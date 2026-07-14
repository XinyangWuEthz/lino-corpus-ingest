from lino_corpus_ingest import extract_sections


def test_extract_sections_splits_on_headings() -> None:
    html = (
        "<h1 id='top'>Kinetics</h1><p>Binding over time.</p>"
        "<h2 id='one'>1:1 model</h2><p>k_obs equals k_on times C plus k_off.</p>"
    )
    sections = extract_sections(html)

    headings = [(s.heading_level, s.heading_text) for s in sections]
    assert (1, "Kinetics") in headings
    assert (2, "1:1 model") in headings
    one = next(s for s in sections if s.anchor_id == "one")
    assert "k_obs equals k_on" in one.text
    assert all(s.page_number is None for s in sections)


def test_extract_sections_skips_script_and_style() -> None:
    html = (
        "<h1 id='top'>Title</h1>"
        "<style>.x{color:red}</style>"
        "<script>var a = 1;</script>"
        "<p>Real body content here.</p>"
    )
    sections = extract_sections(html)
    body = " ".join(s.text for s in sections)
    assert "color:red" not in body
    assert "var a" not in body
    assert "Real body content here." in body


def test_extract_sections_normalizes_entities_and_whitespace() -> None:
    html = "<h1 id='t'>A&amp;B</h1><p>one   two\n\tthree</p>"
    sections = extract_sections(html)
    heading = next(s for s in sections if s.anchor_id == "t")
    assert heading.heading_text == "A&B"
    assert heading.text == "one two three"
