import re
from dataclasses import dataclass, field

_INLINE = re.compile(
    r"\*\*(?P<strong>.+?)\*\*|`(?P<code>[^`]+)`|\[(?P<link>[^\]]+)\]\((?P<to>[^)]+)\)"
)
_HEADING = re.compile(r"(#{1,6}) (.+)")
_ITEM = re.compile(r"(-|\d+\.) (.+)")
FENCE = "```"


# A run of text in one look: "", "strong", "code" or "link"
@dataclass(frozen=True, slots=True)
class Span:
    text: str
    look: str = ""
    to: str = ""


# kind is heading, paragraph, item, code or table
@dataclass(slots=True)
class Block:
    kind: str
    spans: list[Span] = field(default_factory=list)
    # The level of a heading, and the bullet or number of an item
    level: int = 0
    marker: str = ""
    rows: list[list[list[Span]]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return plain(self.spans)


def plain(spans: list[Span]) -> str:
    return "".join(span.text for span in spans)


# The address GitHub gives a heading, so its links work here too
def slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def inline(text: str) -> list[Span]:
    spans: list[Span] = []
    at = 0

    for match in _INLINE.finditer(text):
        if match.start() > at:
            spans.append(Span(text[at : match.start()]))

        look = match.lastgroup if match.lastgroup != "to" else "link"
        spans.append(Span(match[look or ""], look or "", match["to"] or ""))
        at = match.end()

    if at < len(text):
        spans.append(Span(text[at:]))

    return spans


# The part of Markdown that the project's own guides use
def parse(text: str) -> list[Block]:
    blocks: list[Block] = []
    lines = iter(text.splitlines())
    # The paragraph or item that a following line belongs to
    parts: list[str] = []
    marker = ""

    def finish() -> None:
        nonlocal marker

        if parts:
            kind = "item" if marker else "paragraph"
            blocks.append(Block(kind, inline(" ".join(parts)), marker=marker))

        parts.clear()
        marker = ""

    for line in lines:
        found = line.strip()

        if found.startswith(FENCE):
            finish()
            code: list[str] = []

            for inside in lines:
                if inside.strip() == FENCE:
                    break

                code.append(inside)

            blocks.append(Block("code", [Span("\n".join(code), "code")]))
        elif heading := _HEADING.fullmatch(found):
            finish()
            blocks.append(Block("heading", inline(heading[2]), level=len(heading[1])))
        elif found.startswith("|"):
            finish()
            _row(blocks, found)
        elif item := _ITEM.fullmatch(found):
            finish()
            marker, first = item[1], item[2]
            parts.append(first)
        elif found:
            parts.append(found)
        else:
            finish()

    finish()
    return blocks


def _row(blocks: list[Block], line: str) -> None:
    cells = [cell.strip() for cell in line.strip("|").split("|")]

    # The line under the header
    if all(re.fullmatch(r":?-+:?", cell) for cell in cells):
        return

    if not blocks or blocks[-1].kind != "table":
        blocks.append(Block("table"))

    blocks[-1].rows.append([inline(cell) for cell in cells])
