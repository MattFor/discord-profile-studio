from discord_profile_studio.assets import GUIDE
from discord_profile_studio.gui.markdown import Span, inline, parse, plain, slug

TEXT = """# The *window*

A line that
goes on with `code`.

- **Load.** Click it,
  or press Enter.
- Second
1. First step

```console
$ dps gui

$ dps --help
```

| Key  | Effect        |
|------|:--------------|
| `F5` | Show it.      |
"""


def test_the_kinds_of_blocks_are_found():
    blocks = parse(TEXT)

    assert [block.kind for block in blocks] == [
        *("heading", "paragraph", "item", "item", "item", "code", "table"),
    ]
    assert blocks[1].text == "A line that goes on with code."
    assert blocks[2].text == "Load. Click it, or press Enter."
    assert [block.marker for block in blocks[2:5]] == ["-", "-", "1."]
    assert blocks[5].text == "$ dps gui\n\n$ dps --help"
    assert [[plain(cell) for cell in row] for row in blocks[6].rows] == [
        ["Key", "Effect"],
        ["F5", "Show it."],
    ]


def test_looks_inside_a_line():
    assert inline("a **b** `c` [d](#e) f") == [
        Span("a "),
        Span("b", "strong"),
        Span(" "),
        Span("c", "code"),
        Span(" "),
        Span("d", "link", "#e"),
        Span(" f"),
    ]


def test_a_heading_has_the_address_github_gives_it():
    assert slug("Show and stop a presence") == "show-and-stop-a-presence"
    assert slug("Close to tray, or not?") == "close-to-tray-or-not"


# What the parser does not know would show as raw signs in the guide
def test_the_guide_uses_only_what_the_parser_knows():
    blocks = parse(GUIDE.read_text(encoding="utf-8"))
    text = [span for block in blocks for span in block.spans if block.kind != "code"]
    text += [span for block in blocks for row in block.rows for cell in row for span in cell]
    topics = {slug(block.text) for block in blocks if block.kind == "heading"}

    for span in text:
        if span.look != "code":
            assert not {"**", "`", "](", "<", "|"} & set(span.text.split()), span

        if span.to.startswith("#"):
            assert span.to[1:] in topics

    assert all(len(row) == len(block.rows[0]) for block in blocks for row in block.rows)
