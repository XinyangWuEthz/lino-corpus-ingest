"""Block-aware HTML -> plain text rendering.

``render_block_text`` is the renderer used for Shopify ``body_html`` and
collection descriptions. Unlike ``extract_sections`` (heading-driven, collapses
every whitespace run including structural ones), it preserves paragraphs,
lists, headings and simple tables while staying deterministic.
"""

from lino_corpus_ingest import (
    BLOCK_RENDERER_VERSION,
    normalize_inline,
    render_block_text,
)

# Real-world shapes lifted from Shopify body_html: paragraphs plus a list.
_SAMPLE_A = (
    "<p>QC Oligo Standards are designed for quality control.</p>\n"
    "<p>The sequence of choice is non-functionalized.</p>\n"
    "<ul>\n"
    "<li>Amount: 10 nmol</li>\n"
    "<li>Lyophilized</li>\n"
    "</ul>\n"
    "<p>Please select the desired sequence.</p>"
)
_EXPECTED_A = (
    "QC Oligo Standards are designed for quality control.\n"
    "\n"
    "The sequence of choice is non-functionalized.\n"
    "\n"
    "- Amount: 10 nmol\n"
    "- Lyophilized\n"
    "\n"
    "Please select the desired sequence."
)

# Bare text between block elements, single <br> line breaks, and <br> <br>
# pairs used by the author as paragraph breaks.
_SAMPLE_B = (
    "<p>Clean Solution 1 and 2 purge residual biomaterials.</p>"
    "Amount: 125 mL<br>"
    "<p>Form: Liquid</p>"
    "<p>Stages</p>"
    "* Clean with Clean 1 procedure<br>"
    "* Clean with Clean 2 procedure<br> <br>"
    "<p>Before executing this action:</p>"
    "2. Exchange the running buffer bottle.<br>"
    "4. Exchange the autosampler bottle.<br> <br>"
    "This process takes 7 minutes.<br>"
)
_EXPECTED_B = (
    "Clean Solution 1 and 2 purge residual biomaterials.\n"
    "\n"
    "Amount: 125 mL\n"
    "\n"
    "Form: Liquid\n"
    "\n"
    "Stages\n"
    "\n"
    "* Clean with Clean 1 procedure\n"
    "* Clean with Clean 2 procedure\n"
    "\n"
    "Before executing this action:\n"
    "\n"
    "2. Exchange the running buffer bottle.\n"
    "4. Exchange the autosampler bottle.\n"
    "\n"
    "This process takes 7 minutes."
)

# Inline <meta> injected mid-sentence by a rich-text editor, plus data-*
# attributes and an inline <strong>.
_SAMPLE_C = (
    '<p data-end="365" data-start="68">Oligonucleotide-based sensor chip where '
    'oligonucleotides of <meta charset="utf-8"><strong>sequence 0</strong> are '
    "immobilized on the ridges.</p>\n"
    "<ul>\n"
    "<li>Ridge oligonucleotide sequence: 0</li>\n"
    "<li>\n"
    '<meta charset="utf-8">Groove: PEG</li>\n'
    "</ul>"
)
_EXPECTED_C = (
    "Oligonucleotide-based sensor chip where oligonucleotides of sequence 0 "
    "are immobilized on the ridges.\n"
    "\n"
    "- Ridge oligonucleotide sequence: 0\n"
    "- Groove: PEG"
)

# <meta> at the very start of a paragraph, and a trailing <br> before </p>.
_SAMPLE_D = (
    '<p class="font-claude-response-body break-words">'
    '<meta charset="utf-8">QC Oligo Standards are ready-to-use.</p>\n'
    "<p>* Amount: 500 ul<br>* Liquid<br></p>"
)
_EXPECTED_D = (
    "QC Oligo Standards are ready-to-use.\n\n* Amount: 500 ul\n* Liquid"
)

_ALL_SAMPLES = (_SAMPLE_A, _SAMPLE_B, _SAMPLE_C, _SAMPLE_D)


def test_render_sample_a_paragraphs_and_unordered_list() -> None:
    assert render_block_text(_SAMPLE_A) == _EXPECTED_A


def test_render_sample_b_bare_text_becomes_its_own_paragraph() -> None:
    output = render_block_text(_SAMPLE_B)
    assert output == _EXPECTED_B
    assert "\n\nAmount: 125 mL\n\n" in output


def test_render_sample_c_drops_meta_without_injecting_space() -> None:
    output = render_block_text(_SAMPLE_C)
    assert output == _EXPECTED_C
    assert "of sequence 0 are" in output
    assert "of  sequence" not in output
    assert "ofsequence" not in output


def test_render_sample_d_meta_at_start_and_trailing_br() -> None:
    output = render_block_text(_SAMPLE_D)
    assert output == _EXPECTED_D
    assert not output.endswith("\n")
    assert output.startswith("QC Oligo")


def test_render_none_returns_empty_string() -> None:
    assert render_block_text(None) == ""


def test_render_empty_and_whitespace_only_return_empty_string() -> None:
    assert render_block_text("") == ""
    assert render_block_text("   \n\t ") == ""
    assert render_block_text("<p></p>\n<div>\n</div>") == ""


def test_render_drops_script_and_style_content() -> None:
    html = (
        "<p>Keep</p><script>var a=1;</script>"
        "<style>.x{color:red}</style><p>Also keep</p>"
    )
    output = render_block_text(html)
    assert output == "Keep\n\nAlso keep"
    assert "var a" not in output
    assert "color:red" not in output


def test_render_drops_nested_and_stray_skip_tags() -> None:
    assert render_block_text("<noscript><script>x</script></noscript><p>B</p>") == "B"
    assert render_block_text("</script><p>kept</p>") == "kept"


def test_render_unwraps_inline_tags() -> None:
    html = (
        "<p>The <strong>k</strong><em>on</em> of <span>1.2</span> "
        '<a href="https://example.test/y">see</a>.</p>'
    )
    output = render_block_text(html)
    assert output == "The kon of 1.2 see."
    assert "example.test" not in output


def test_render_meta_between_word_halves_does_not_break_word() -> None:
    assert render_block_text('<p>ready-to<meta charset="utf-8">-use</p>') == (
        "ready-to-use"
    )


def test_render_drops_img_src_and_alt() -> None:
    html = '<p>Chip <img src="https://cdn.example.test/x.png" alt="photo"> ready.</p>'
    output = render_block_text(html)
    assert output == "Chip ready."
    assert "cdn.example.test" not in output
    assert "photo" not in output


def test_render_headings_use_atx_markers() -> None:
    html = "<h1>Top</h1><p>body</p><h2>Sub</h2><h6>Deep</h6>"
    assert render_block_text(html) == "# Top\n\nbody\n\n## Sub\n\n###### Deep"


def test_render_heading_br_stays_on_one_line() -> None:
    assert render_block_text("<h2>Line one<br>line two</h2>") == "## Line one line two"


def test_render_ordered_list_numbers_from_one() -> None:
    html = "<ol><li>first</li><li>second</li><li>third</li></ol>"
    assert render_block_text(html) == "1. first\n2. second\n3. third"


def test_render_ordered_list_honours_start_attribute() -> None:
    html = '<ol start="3"><li>third</li><li>fourth</li></ol>'
    assert render_block_text(html) == "3. third\n4. fourth"
    for bad in ('start="abc"', 'start="0"', 'start="-2"'):
        markup = f"<ol {bad}><li>a</li><li>b</li></ol>"
        assert render_block_text(markup) == "1. a\n2. b"


def test_render_nested_lists_indent_two_spaces_per_level() -> None:
    html = "<ul><li>A<ol><li>A1</li><li>A2</li></ol></li><li>B</li></ul>"
    assert render_block_text(html) == "- A\n  1. A1\n  2. A2\n- B"


def test_render_deeply_nested_lists_cap_indent() -> None:
    html = "<ul><li>x" * 9 + "</li></ul>" * 9
    output = render_block_text(html)
    indents = {len(line) - len(line.lstrip(" ")) for line in output.split("\n")}
    assert max(indents) <= 10


def test_render_multiline_list_item_uses_hanging_indent() -> None:
    unordered = "<ul><li>First<br>second</li><li>Other</li></ul>"
    assert render_block_text(unordered) == "- First\n  second\n- Other"
    ordered = "<ol><li>First<br>second</li><li>Other</li></ol>"
    assert render_block_text(ordered) == "1. First\n   second\n2. Other"


def test_render_list_stays_one_block_with_no_blank_lines() -> None:
    output = render_block_text("<ul><li>a</li><li>b</li><li>c</li></ul>")
    assert output == "- a\n- b\n- c"
    assert "\n\n" not in output


def test_render_orphan_li_without_list_parent() -> None:
    assert render_block_text("<li>one</li><li>two</li>") == "- one\n- two"


def test_render_list_without_top_level_li_is_dedented() -> None:
    assert render_block_text("<ul><ul><li>deep</li></ul></ul>") == "- deep"


def test_render_table_rows_use_pipe_delimiter() -> None:
    html = (
        "<table><tr><td>Volume</td><td>2 mL</td></tr>"
        "<tr><td>Form</td><td>Liquid</td></tr></table>"
    )
    assert render_block_text(html) == "Volume | 2 mL\nForm | Liquid"


def test_render_table_thead_and_th_render_like_td() -> None:
    html = (
        "<table><thead><tr><th>Name</th><th>Value</th></tr></thead>"
        "<tbody><tr><td>Volume</td><td>2 mL</td></tr></tbody></table>"
    )
    output = render_block_text(html)
    assert output == "Name | Value\nVolume | 2 mL"
    assert "---" not in output


def test_render_table_ignores_colspan() -> None:
    html = (
        '<table><tr><td colspan="2">Spanning</td></tr>'
        "<tr><td>a</td><td>b</td></tr></table>"
    )
    assert render_block_text(html) == "Spanning\na | b"


def test_render_table_preserves_empty_cells_and_drops_empty_rows() -> None:
    html = (
        "<table><tr><td>a</td><td></td><td>b</td></tr>"
        "<tr><td></td><td></td></tr></table>"
    )
    assert render_block_text(html) == "a | | b"


def test_render_table_caption_becomes_its_own_line() -> None:
    html = "<table><caption>Specs</caption><tr><td>a</td><td>b</td></tr></table>"
    assert render_block_text(html) == "Specs\na | b"


def test_render_table_cell_collapses_internal_blocks() -> None:
    html = "<table><tr><td><p>one</p><p>two</p></td><td>x<br>y</td></tr></table>"
    assert render_block_text(html) == "one two | x y"


def test_render_table_is_own_block_between_paragraphs() -> None:
    html = "<p>before</p><table><tr><td>x</td></tr></table><p>after</p>"
    assert render_block_text(html) == "before\n\nx\n\nafter"


def test_render_entities_are_unescaped() -> None:
    assert render_block_text("<p>Tris &amp; HCl &lt;note&gt;</p>") == (
        "Tris & HCl <note>"
    )


def test_render_nbsp_collapses_to_plain_space() -> None:
    output = render_block_text("<p>a&nbsp;b</p>")
    assert output == "a b"
    assert "\xa0" not in output
    assert render_block_text("<p>&nbsp;</p><p>Real</p>") == "Real"


def test_render_numeric_entity_preserves_en_dash() -> None:
    assert render_block_text("<p>2&#8211;3</p>") == "2\u20133"


def test_render_unclosed_tags_do_not_lose_text() -> None:
    assert render_block_text("<p>one<p>two<p>three") == "one\n\ntwo\n\nthree"
    assert render_block_text("<ul><li>a<li>b<li>c</ul>") == "- a\n- b\n- c"
    assert render_block_text("<ul><li>a</li><li>b</li>") == "- a\n- b"
    assert render_block_text("<table><tr><td>a</td><td>b</td>") == "a | b"


def test_render_double_br_starts_new_block() -> None:
    assert render_block_text("<p>a<br><br>b</p>") == "a\n\nb"
    assert render_block_text("<p><br>a</p>") == "a"
    assert render_block_text("<p>a<br><br><br></p>") == "a"


def test_render_double_br_inside_list_item_does_not_split_list() -> None:
    html = "<ul><li>a<br><br>b</li><li>c</li></ul>"
    assert render_block_text(html) == "- a\n  b\n- c"


def test_render_div_and_hr_are_block_boundaries() -> None:
    assert render_block_text("<div><p>a</p><p>b</p></div>") == "a\n\nb"
    assert render_block_text("<p>a</p><hr><p>b</p>") == "a\n\nb"


def test_render_uppercase_tags_and_attributes_ignored() -> None:
    assert render_block_text("<P>Upper</P><UL><LI>Item</LI></UL>") == (
        "Upper\n\n- Item"
    )
    assert render_block_text('<p data-start="1" style="color:red">text</p>') == "text"


def test_render_whitespace_invariants_hold_for_all_samples() -> None:
    for sample in _ALL_SAMPLES:
        output = render_block_text(sample)
        assert output == output.strip()
        assert "\n\n\n" not in output
        assert "\t" not in output
        assert "\r" not in output
        assert "\xa0" not in output
        for line in output.split("\n"):
            if not line:
                continue
            assert line == line.rstrip()
            assert line.lstrip(" ")
            assert not line.lstrip(" ").startswith(" ")


def test_render_is_deterministic_across_repeated_calls() -> None:
    for sample in _ALL_SAMPLES:
        assert len({render_block_text(sample) for _ in range(50)}) == 1


def test_block_renderer_version_is_a_nonempty_string() -> None:
    assert isinstance(BLOCK_RENDERER_VERSION, str)
    assert BLOCK_RENDERER_VERSION


def test_normalize_inline_matches_previous_html_extract_behaviour() -> None:
    assert normalize_inline("  one   two\n\tthree ") == "one two three"
    assert normalize_inline("A&amp;B") == "A&B"
    assert normalize_inline("") == ""


def test_render_void_drop_tag_does_not_swallow_the_rest() -> None:
    """A void element in the drop set must not latch the skip counter on."""
    html = (
        "<p>Intro paragraph.</p>"
        '<embed src="x.swf">'
        "<p>Specification: 100 vials per pack.</p>"
    )
    output = render_block_text(html)
    assert output == "Intro paragraph.\n\nSpecification: 100 vials per pack."


def test_render_unclosed_paired_drop_tag_is_still_depth_counted() -> None:
    assert render_block_text("<p>A</p><script>x=1</script><p>B</p>") == "A\n\nB"


def test_render_table_cell_is_not_unescaped_twice() -> None:
    """normalize_inline is not idempotent, so a cell must be normalized once."""
    paragraph = render_block_text("<p>R&amp;amp;D</p>")
    cell = render_block_text("<table><tr><td>R&amp;amp;D</td></tr></table>")
    assert cell == paragraph == "R&D"


def test_render_result_is_stripped_even_for_malformed_nesting() -> None:
    output = render_block_text("<ul><ul><li>a</li></ul><li>b</li></ul>")
    assert output == output.strip()
    assert not output.startswith(" ")
