"""Block-aware HTML -> deterministic plain text.

``extract_sections`` splits on headings and collapses every whitespace run, so
it flattens a product description into one unreadable line. This renderer keeps
the block structure that makes a description citable — paragraphs, ordered and
unordered lists (including nesting), headings and simple tables — while still
guaranteeing byte-identical output for identical input.

Tags are classified by membership test, and anything that falls through is
inline: it emits nothing and consumes nothing. That is what lets editor debris
such as ``<meta charset="utf-8">`` vanish mid-sentence without injecting a
space or breaking a word, and what keeps ``<img>`` src/alt out of the corpus.

``BLOCK_RENDERER_VERSION`` identifies the rendering rules in corpus meta. Bump
it on any change to those rules so a shift in output is traceable.
"""

from dataclasses import dataclass
from html.parser import HTMLParser

from .text_norm import normalize_inline

BLOCK_RENDERER_VERSION = "1"

_HEADING_TAGS: dict[str, int] = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}

_PARAGRAPH_TAGS = frozenset(
    {
        "p", "div", "section", "article", "main", "header", "footer", "aside",
        "nav", "blockquote", "figure", "figcaption", "pre", "address", "form",
        "fieldset", "dl", "dt", "dd", "details", "summary",
    }
)  # fmt: skip

_LIST_TAGS = frozenset({"ul", "ol"})
_TABLE_CELL_TAGS = frozenset({"td", "th", "caption"})

# Only elements whose end tag is REQUIRED may be depth-counted. A void element
# (or one with an omissible end tag) never balances its opener, which would
# latch the skip counter on and silently delete the rest of the description.
# Everything else falls through as inline and contributes nothing anyway.
_DROP_TAGS = frozenset(
    {
        "script", "style", "noscript", "template", "svg", "math", "iframe",
        "object", "video", "audio", "canvas", "title",
    }
)  # fmt: skip

_INDENT = "  "
_MAX_LIST_DEPTH = 6
_CELL_SEPARATOR = " | "


@dataclass
class _ListFrame:
    ordered: bool
    counter: int = 1


class _BlockTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._blocks: list[str] = []
        self._lines: list[str] = []
        self._frags: list[str] = []
        self._pending_prefix = ""
        self._cont_prefix = ""
        self._heading_level = 0
        self._list_stack: list[_ListFrame] = []
        self._skip_depth = 0
        self._table_depth = 0
        self._row_cells: list[str] = []
        self._cell_frags: list[str] = []
        self._in_cell = False
        self._in_row = False

    # -- line/block assembly ------------------------------------------------

    def _flush_line(self) -> None:
        text = normalize_inline("".join(self._frags))
        self._frags.clear()
        if not text:
            # An empty line is dropped WITHOUT consuming the pending prefix, so
            # `<li><br>text</li>` still gets its bullet.
            return
        self._lines.append(self._pending_prefix + text)
        self._pending_prefix = self._cont_prefix

    def _flush_block(self) -> None:
        self._flush_line()
        if self._lines:
            dedent = min(len(line) - len(line.lstrip(" ")) for line in self._lines)
            self._blocks.append("\n".join(line[dedent:] for line in self._lines))
        self._lines.clear()
        self._pending_prefix = ""
        self._cont_prefix = ""
        self._heading_level = 0

    def _paragraph_boundary(self) -> None:
        if self._table_depth:
            if self._in_cell:
                self._cell_frags.append(" ")
            return
        if self._list_stack:
            self._flush_line()
            return
        self._flush_block()

    def _handle_br(self) -> None:
        if self._table_depth:
            if self._in_cell:
                self._cell_frags.append(" ")
            return
        if self._heading_level:
            self._frags.append(" ")
            return
        had_text = bool(normalize_inline("".join(self._frags)))
        self._flush_line()
        if not had_text and self._lines and not self._list_stack:
            self._flush_block()

    # -- tables -------------------------------------------------------------

    def _end_cell(self) -> None:
        if not self._in_cell:
            return
        self._row_cells.append(normalize_inline("".join(self._cell_frags)))
        self._cell_frags.clear()
        self._in_cell = False

    def _end_row(self) -> None:
        self._end_cell()
        if not self._in_row:
            self._row_cells.clear()
            return
        self._in_row = False
        cells = self._row_cells[:]
        self._row_cells.clear()
        if not any(cells):
            return
        # Cells are already normalized; normalizing the joined row again would
        # unescape a second time (normalize_inline is not idempotent), so a
        # doubly-escaped entity would decode one level deeper inside a table
        # than the same text in any other block.
        # Collapse whitespace only (an empty cell leaves a doubled space);
        # unescaping again is what must not happen.
        line = " ".join(_CELL_SEPARATOR.join(cells).split())
        if line:
            self._lines.append(line)

    def _table_starttag(self, tag: str) -> None:
        if tag == "tr":
            self._end_row()
            self._in_row = True
            return
        if tag in _TABLE_CELL_TAGS:
            self._end_cell()
            self._in_row = True
            self._in_cell = True
            return
        if tag == "table":
            self._table_depth += 1
            return
        if tag == "br":
            self._handle_br()
            return
        self._paragraph_boundary()

    def _table_endtag(self, tag: str) -> None:
        if tag == "tr":
            self._end_row()
            return
        if tag in _TABLE_CELL_TAGS:
            self._end_cell()
            return
        if tag == "table":
            self._table_depth -= 1
            if self._table_depth <= 0:
                self._table_depth = 0
                self._end_row()
                self._flush_block()

    # -- lists --------------------------------------------------------------

    def _start_list(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._list_stack:
            self._flush_line()
        else:
            self._flush_block()
        counter = 1
        if tag == "ol":
            for name, value in attrs:
                if name == "start" and value is not None:
                    text = value.strip()
                    if text.isdigit() and int(text) > 0:
                        counter = int(text)
        self._list_stack.append(_ListFrame(ordered=tag == "ol", counter=counter))

    def _start_item(self) -> None:
        self._flush_line()
        if not self._list_stack:
            self._flush_block()
            self._list_stack.append(_ListFrame(ordered=False))
        frame = self._list_stack[-1]
        depth = len(self._list_stack)
        if frame.ordered:
            marker = f"{frame.counter}. "
            frame.counter += 1
        else:
            marker = "- "
        indent = _INDENT * min(depth - 1, _MAX_LIST_DEPTH - 1)
        self._pending_prefix = indent + marker
        self._cont_prefix = indent + " " * len(marker)

    def _end_list(self) -> None:
        self._flush_line()
        if self._list_stack:
            self._list_stack.pop()
        if not self._list_stack:
            self._flush_block()
            return
        frame = self._list_stack[-1]
        depth = len(self._list_stack)
        indent = _INDENT * min(depth - 1, _MAX_LIST_DEPTH - 1)
        marker_width = 3 if frame.ordered else 2
        self._pending_prefix = indent + " " * marker_width
        self._cont_prefix = self._pending_prefix

    # -- HTMLParser hooks ---------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if self._table_depth:
            self._table_starttag(tag)
            return
        if tag == "br":
            self._handle_br()
            return
        if tag == "hr":
            self._flush_block()
            return
        if tag == "table":
            self._flush_block()
            self._table_depth = 1
            return
        if tag in _LIST_TAGS:
            self._start_list(tag, attrs)
            return
        if tag == "li":
            self._start_item()
            return
        if tag in _HEADING_TAGS:
            self._start_heading(tag)
            return
        if tag in _PARAGRAPH_TAGS:
            self._paragraph_boundary()
        # Anything else is inline: emit nothing, consume nothing.

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if self._table_depth:
            self._table_endtag(tag)
            return
        if tag in _LIST_TAGS:
            self._end_list()
            return
        if tag == "li":
            self._flush_line()
            self._pending_prefix = self._cont_prefix
            return
        if tag in _HEADING_TAGS:
            self._flush_block()
            return
        if tag in _PARAGRAPH_TAGS:
            self._paragraph_boundary()

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._table_depth:
            if self._in_cell:
                self._cell_frags.append(data)
            return
        self._frags.append(data)

    def _start_heading(self, tag: str) -> None:
        if self._list_stack:
            self._flush_line()
            return
        self._flush_block()
        level = _HEADING_TAGS[tag]
        self._heading_level = level
        self._pending_prefix = "#" * level + " "
        self._cont_prefix = self._pending_prefix

    def text(self) -> str:
        if self._table_depth:
            self._table_depth = 0
            self._end_row()
        self._flush_block()
        # The per-block dedent removes the common indent, but malformed markup
        # (a list whose first item is nested deeper than a later one) can still
        # leave the opening line indented. Stripping here only touches the
        # first and last lines, so interior list indentation is preserved and
        # the documented "result is stripped" guarantee holds unconditionally.
        return "\n\n".join(self._blocks).strip()


def render_block_text(html: str | None) -> str:
    """Render ``html`` as readable plain text, preserving block structure.

    Guarantees, for every input: the result is stripped, contains no run of
    more than one blank line, and contains no tab, carriage return or
    non-breaking space.
    """
    if not html:
        return ""
    parser = _BlockTextParser()
    parser.feed(html)
    parser.close()
    return parser.text()
