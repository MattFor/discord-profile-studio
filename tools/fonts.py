# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools==4.60.1"]
# ///
"""Builds the fonts of the window from free ones: uv run tools/fonts.py [CODE...].

Studio Sans is Barlow with the scripts that Barlow lacks, from fonts that look like it. Studio Title
is the same for Chakra Petch. The scripts with thousands of characters, and the ones that only
Windows and macOS can draw, are files of their own, which come with their language.
"""

import json
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from fontTools import merge, subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).parents[1]
BUNDLED = ROOT / "src" / "discord_profile_studio" / "assets" / "fonts"
LANGUAGES = ROOT / "languages"
COMMIT = "d50d12f162efc7bde4ce60f64b03949c56c9f317"
ADDRESS = f"https://raw.githubusercontent.com/google/fonts/{COMMIT}/ofl"
CACHE = Path(tempfile.gettempdir()) / "studio-fonts"
REGULAR, STRONG = 400, 600
SPACE = 250
# Other weights and instances of a variable font, and tables that a merge cannot take
DROPPED = ["STAT", "MVAR", "HVAR", "VVAR", "avar", "BASE", "DSIG", "vhea", "vmtx", "VORG", "meta"]


@dataclass(frozen=True)
class Source:
    folder: str
    # The variable font, or the regular one
    regular: str
    strong: str = ""
    ranges: tuple[tuple[int, int], ...] = ()
    width: float = 0

    def get(self, weight: int) -> Path:
        return fetched(
            self.folder, self.strong if weight == STRONG and self.strong else self.regular
        )

    @property
    def notice(self) -> str:
        return fetched(self.folder, "OFL.txt").read_text(encoding="utf-8")


def fetched(folder: str, name: str) -> Path:
    path = CACHE / folder / name

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        address = f"{ADDRESS}/{folder}/{urllib.parse.quote(name)}"

        with urllib.request.urlopen(address, timeout=120) as reply:  # noqa: S310
            path.write_bytes(reply.read())

    return path


def static(folder: str, name: str, *ranges: tuple[int, int]) -> Source:
    return Source(folder, f"{name}-Regular.ttf", f"{name}-SemiBold.ttf", ranges)


def noto(script: str, *ranges: tuple[int, int], width: float = 87.5) -> Source:
    name = f"NotoSans{script}[wdth,wght].ttf"
    return Source(f"notosans{script.lower()}", name, "", ranges, width)


BARLOW = static("barlow", "Barlow")
CHAKRA = Source("chakrapetch", "ChakraPetch-SemiBold.ttf")
LATIN = ((0x20, 0x24F), (0x2B0, 0x36F), (0x1E00, 0x1EFF), (0x2000, 0x22FF), (0x25A0, 0x27BF))
SCRIPTS = (
    Source(
        "ibmplexsans",
        "IBMPlexSans[wdth,wght].ttf",
        ranges=(*LATIN, (0x370, 0x52F), (0x1F00, 0x1FFF)),
        width=88,
    ),
    noto("Georgian", (0x10A0, 0x10FF), (0x1C90, 0x1CBF)),
    noto("Armenian", (0x530, 0x58F)),
    static("ibmplexsanshebrew", "IBMPlexSansHebrew", (0x590, 0x5FF)),
    static("ibmplexsansthai", "IBMPlexSansThai", (0xE00, 0xE7F)),
    noto("Lao", (0xE80, 0xEFF)),
    # For what the others lack
    Source("notosans", "NotoSans[wdth,wght].ttf", ranges=LATIN, width=90),
)


@dataclass(frozen=True)
class Own:
    source: Source
    # Also the characters of this older encoding, which are the common ones
    codec: str = ""
    codes: tuple[str, ...] = field(default=())


# Big5 has 5,401 common characters up to here, then the rare ones
BIG5_COMMON = 0xC6
# Rare in Korean
HANJA = range(0x4E00, 0xA000)
PUNCTUATION = ((0x3000, 0x30FF), (0x31F0, 0x31FF), (0xFF00, 0xFFEF))
OWN = {
    "ja": Own(Source("mplus1", "MPLUS1[wght].ttf", ranges=PUNCTUATION), "shift_jis"),
    "ko": Own(
        static("ibmplexsanskr", "IBMPlexSansKR", *PUNCTUATION, (0x1100, 0x11FF), (0x3130, 0x318F)),
        "euc_kr",
    ),
    "zh-Hans": Own(Source("notosanssc", "NotoSansSC[wght].ttf", ranges=PUNCTUATION), "gb2312"),
    "zh-Hant": Own(Source("notosanstc", "NotoSansTC[wght].ttf", ranges=PUNCTUATION), "big5"),
    "ar": Own(
        static(
            "ibmplexsansarabic",
            "IBMPlexSansArabic",
            (0x600, 0x6FF),
            (0x750, 0x77F),
            (0xFB50, 0xFEFF),
        ),
        codes=("ar", "fa", "ur"),
    ),
    "hi": Own(static("ibmplexsansdevanagari", "IBMPlexSansDevanagari", (0x900, 0x97F))),
    "bn": Own(noto("Bengali", (0x964, 0x965), (0x980, 0x9FF))),
    "kn": Own(noto("Kannada", (0x964, 0x965), (0xC80, 0xCFF))),
    "ml": Own(noto("Malayalam", (0x964, 0x965), (0xD00, 0xD7F))),
    "my": Own(noto("Myanmar", (0x1000, 0x109F), (0xAA60, 0xAA7F))),
    "pa": Own(noto("Gurmukhi", (0x964, 0x965), (0xA00, 0xA7F))),
    "ta": Own(noto("Tamil", (0x964, 0x965), (0xB80, 0xBFF))),
}


def used(code: str) -> set[int]:
    held = json.loads((LANGUAGES / f"{code}.json").read_text(encoding="utf-8"))
    return {ord(char) for text in (held["name"], *held["texts"].values()) for char in text}


def common(codec: str) -> set[int]:
    found: set[int] = set()

    for first in range(0x81, 0xFD):
        if codec == "big5" and first > BIG5_COMMON:
            break

        for second in range(0x40, 0xFF):
            try:
                char = bytes((first, second)).decode(codec)
            except UnicodeDecodeError:
                continue

            if len(char) == 1 and not (codec == "euc_kr" and ord(char) in HANJA):
                found.add(ord(char))

    return found


# The characters of a font that are wanted, in one weight
def piece(source: Source, weight: int, wanted: set[int], folder: Path) -> Path:
    font = TTFont(source.get(weight))

    if "fvar" in font:
        axes = {"wght": weight, **({"wdth": source.width} if source.width else {})}
        font = instantiateVariableFont(font, axes)

    options = subset.Options(hinting=False, layout_features=["*"], notdef_outline=True)
    options.drop_tables += DROPPED
    cut = subset.Subsetter(options)
    cut.populate(unicodes=wanted & font.getBestCmap().keys())
    cut.subset(font)
    path = folder / f"{source.regular}-{weight}.ttf"
    font.save(path)
    return path


def build(
    target: Path, family: str, base: Source, extra: dict[Source, set[int]], weight: int
) -> set[int]:
    whole = TTFont(base.get(weight))
    have = set(whole.getBestCmap())

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        whole.save(folder / "base.ttf")
        files = [folder / "base.ttf"]

        for source, wanted in extra.items():
            new = (wanted - have) & TTFont(source.get(weight)).getBestCmap().keys()

            if new:
                files.append(piece(source, weight, new, folder))
                have |= new

        options = merge.Options(drop_tables=DROPPED)
        merged = merge.Merger(options).merge([str(path) for path in files])

    # The lines stay as high as the ones of the base, whatever script they hold
    for table, names in {
        "hhea": ("ascent", "descent", "lineGap"),
        "OS/2": (
            "sTypoAscender",
            "sTypoDescender",
            "sTypoLineGap",
            "usWinAscent",
            "usWinDescent",
        ),
    }.items():
        for name in names:
            setattr(merged[table], name, getattr(whole[table], name))

    # The one of Barlow is 2 pixels wide in small text, and words run together
    for space in (0x20, 0xA0):
        glyph = merged.getBestCmap()[space]
        merged["hmtx"][glyph] = (max(SPACE, merged["hmtx"][glyph][0]), 0)

    # A family of its own with one weight, which every system finds by its name
    merged["OS/2"].usWeightClass = REGULAR
    merged["head"].macStyle = 0
    merged["head"].created = merged["head"].modified = whole["head"].modified
    merged.recalcTimestamp = False
    names = merged["name"]
    names.names = []
    texts = {1: family, 2: "Regular", 4: family, 6: family.replace(" ", ""), 5: "Version 1.000"}

    for number, text in {**texts, 3: f"{texts[6]};1.000"}.items():
        names.setName(text, number, 3, 1, 0x409)
        names.setName(text, number, 1, 0, 0)

    merged.save(target)
    print(f"{target.relative_to(ROOT)}: {target.stat().st_size // 1024} KB, {len(have)} characters")
    return have


def spread(source: Source) -> set[int]:
    return {number for first, last in source.ranges for number in range(first, last + 1)}


# One licence text, and the copyright of each font that is in one of ours
def licence(target: Path, sources: list[Source]) -> None:
    notices = [source.notice for source in sources]
    lines = [line.strip() for text in notices for line in text.splitlines()]
    copyrights = dict.fromkeys(line for line in lines if line.startswith("Copyright"))
    body = notices[0][re.search(r"^This Font Software is", notices[0], re.M).start() :]
    target.write_text("\n".join([*copyrights, "", body.strip(), ""]), encoding="utf-8")


def main(codes: list[str]) -> int:
    scripts = {source: spread(source) for source in SCRIPTS}
    # The name of each language in the list of them. The ones that need shaping are left to the
    # system, which has them on Windows and macOS
    names = {OWN[code].source: used_name(code) for code in ("ja", "ko", "zh-Hans", "zh-Hant")}

    if not codes:
        for name, family, base, weight in (
            ("StudioSans-Regular", "Studio Sans", BARLOW, REGULAR),
            ("StudioSans-SemiBold", "Studio Sans SemiBold", BARLOW, STRONG),
            ("StudioTitle-SemiBold", "Studio Title SemiBold", CHAKRA, STRONG),
        ):
            build(BUNDLED / f"{name}.ttf", family, base, {**scripts, **names}, weight)

        licence(BUNDLED / "OFL.txt", [BARLOW, CHAKRA, *SCRIPTS, *names])

    (LANGUAGES / "fonts").mkdir(exist_ok=True)

    for code in codes or OWN:
        own = OWN[code]
        needed = set[int]().union(*(used(other) for other in own.codes or (code,)))
        wanted = spread(own.source) | needed

        if own.codec:
            wanted |= common(own.codec)

        for weight, end, style in ((REGULAR, "", ""), (STRONG, "-strong", " SemiBold")):
            target = LANGUAGES / "fonts" / f"{code}{end}.ttf"
            build(
                target,
                f"Studio Sans {code}{style}",
                BARLOW,
                {own.source: wanted, **scripts},
                weight,
            )

    licence(
        LANGUAGES / "fonts" / "OFL.txt", [BARLOW, *SCRIPTS, *(own.source for own in OWN.values())]
    )
    return 0


def used_name(code: str) -> set[int]:
    return {
        ord(char) for char in json.loads((LANGUAGES / f"{code}.json").read_text("utf-8"))["name"]
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
