from typing import Any

import pytest

from discord_profile_studio.core.validation import validate_client_id, validate_presence
from discord_profile_studio.models import (
    Asset,
    Button,
    Party,
    Presence,
    TimestampMode,
    Timestamps,
)

CLIENT_ID = "123456789012345678"
LINK = "https://example.com"
TEXT_PATHS = ["name", "details", "state", "large_image.text", "small_image.text"]
URL_PATHS = ["details_url", "state_url", "large_image.url", "small_image.url"]
KEY_PATHS = ["large_image.key", "small_image.key"]
BAD_URLS = [
    "example.com",
    "ftp://example.com",
    "https://",
    "https://:80",
    "https://[",
    "https://exa mple.com",
    "https://example.com\n",
]


def link(length: int) -> str:
    return f"{LINK}/".ljust(length, "a")


def problems(**fields: Any) -> dict[str, str]:
    return validate_presence(Presence(client_id=CLIENT_ID, **fields))


def problems_at(path: str, value: str) -> dict[str, str]:
    name, _, part = path.partition(".")
    return problems(**{name: Asset(**{part: value}) if part else value})


def custom(start: int | None, end: int | None) -> Timestamps:
    return Timestamps(mode=TimestampMode.CUSTOM, start=start, end=end)


@pytest.mark.parametrize("length", [17, 20])
def test_client_id_of_allowed_length_is_valid(length: int):
    assert validate_client_id("1" * length) is None


@pytest.mark.parametrize(
    "client_id",
    [
        "1" * 16,
        "1" * 21,
        "1" * 17 + "a",
        "1" * 17 + "²",
        "\u0661" * 18,
        f" {CLIENT_ID}",
        f"{CLIENT_ID}\n",
    ],
)
def test_malformed_client_id_is_a_problem(client_id: str):
    assert validate_client_id(client_id) == "expected 17 to 20 digits"


def test_an_empty_presence_reports_only_the_client_id():
    assert validate_presence(Presence()) == {"client_id": "enter the client ID of your application"}


@pytest.mark.parametrize("path", TEXT_PATHS)
@pytest.mark.parametrize("length", [0, 2, 128])
def test_text_within_limits_is_valid(path: str, length: int):
    assert problems_at(path, "a" * length) == {}


@pytest.mark.parametrize("path", TEXT_PATHS)
@pytest.mark.parametrize(
    ("length", "problem"),
    [(1, "use at least 2 characters"), (129, "use at most 128 characters, now 129")],
)
def test_text_outside_limits_is_a_problem(path: str, length: int, problem: str):
    assert problems_at(path, "a" * length) == {path: problem}


@pytest.mark.parametrize("path", URL_PATHS + KEY_PATHS)
@pytest.mark.parametrize("url", ["", "http://example.com", LINK, link(256)])
def test_web_link_within_the_limit_is_valid(path: str, url: str):
    assert problems_at(path, url) == {}


@pytest.mark.parametrize("path", URL_PATHS + KEY_PATHS)
def test_too_long_link_is_a_problem(path: str):
    assert problems_at(path, link(257)) == {path: "use at most 256 characters, now 257"}


@pytest.mark.parametrize("path", URL_PATHS)
@pytest.mark.parametrize("url", BAD_URLS)
def test_link_without_a_web_scheme_and_host_is_a_problem(path: str, url: str):
    assert problems_at(path, url) == {path: "expected a link starting with http:// or https://"}


@pytest.mark.parametrize("path", KEY_PATHS)
@pytest.mark.parametrize("key", ["a", "logo", "a" * 256])
def test_asset_name_is_a_valid_image_key(path: str, key: str):
    assert problems_at(path, key) == {}


@pytest.mark.parametrize("path", KEY_PATHS)
@pytest.mark.parametrize(
    ("key", "problem"),
    [
        ("a" * 257, "use at most 256 characters, now 257"),
        ("https://", "expected a link starting with http:// or https://"),
        ("ftp://example.com/a.png", "expected a link starting with http:// or https://"),
    ],
)
def test_bad_image_key_is_a_problem(path: str, key: str, problem: str):
    assert problems_at(path, key) == {path: problem}


@pytest.mark.parametrize("party", [Party(0, 0), Party(0, 5), Party(1, 5), Party(5, 5)])
def test_party_within_its_maximum_is_valid(party: Party):
    assert problems(party=party) == {}


@pytest.mark.parametrize(
    ("party", "problem"),
    [
        (Party(-1, 5), "use numbers that are not negative"),
        (Party(0, -1), "use numbers that are not negative"),
        (Party(1, 0), "set the maximum too"),
        (Party(6, 5), "set a size that is not above the maximum"),
    ],
)
def test_inconsistent_party_is_a_problem(party: Party, problem: str):
    assert problems(party=party) == {"party": problem}


@pytest.mark.parametrize(("start", "end"), [(100, None), (None, 100), (100, 101), (0, None)])
def test_custom_time_with_a_start_or_a_later_end_is_valid(start: int | None, end: int | None):
    assert problems(timestamps=custom(start, end)) == {}


@pytest.mark.parametrize(
    ("start", "end", "problem"),
    [
        (None, None, "set a start or an end"),
        (100, 100, "set an end later than the start"),
        (100, 99, "set an end later than the start"),
    ],
)
def test_custom_time_without_a_usable_span_is_a_problem(
    start: int | None, end: int | None, problem: str
):
    assert problems(timestamps=custom(start, end)) == {"timestamps": problem}


@pytest.mark.parametrize("mode", [mode for mode in TimestampMode if mode != TimestampMode.CUSTOM])
def test_start_and_end_are_ignored_outside_custom_time(mode: TimestampMode):
    assert problems(timestamps=Timestamps(mode=mode, start=100, end=99)) == {}


@pytest.mark.parametrize(
    "button",
    [Button("a", LINK), Button("a" * 32, LINK), Button("Repo", link(512)), Button()],
)
def test_button_within_limits_or_empty_is_valid(button: Button):
    assert problems(buttons=[button]) == {}


@pytest.mark.parametrize(
    ("button", "path", "problem"),
    [
        (Button("", LINK), "buttons.0.label", "enter a label"),
        (Button("Repo", ""), "buttons.0.url", "enter a link"),
        (Button("a" * 33, LINK), "buttons.0.label", "use at most 32 characters, now 33"),
        (Button("Repo", link(513)), "buttons.0.url", "use at most 512 characters, now 513"),
        (
            Button("Repo", "example.com"),
            "buttons.0.url",
            "expected a link starting with http:// or https://",
        ),
    ],
)
def test_bad_button_is_a_problem_on_the_wrong_half(button: Button, path: str, problem: str):
    assert problems(buttons=[button]) == {path: problem}


def test_two_buttons_are_valid():
    assert problems(buttons=[Button("Repo", LINK)] * 2) == {}


def test_three_buttons_are_a_problem():
    assert problems(buttons=[Button("Repo", LINK)] * 3) == {
        "buttons": "keep at most 2 buttons, now 3"
    }


def test_empty_buttons_do_not_count_or_shift_the_paths_of_the_others():
    buttons = [Button("Repo", LINK), Button(), Button("Site", "")]

    assert problems(buttons=buttons) == {"buttons.2.url": "enter a link"}


def test_problems_come_in_form_order():
    bad_image = Asset(key="https://", text="a", url="a")
    presence = Presence(
        name="a",
        details="a",
        details_url="a",
        state="a",
        state_url="a",
        large_image=bad_image,
        small_image=bad_image,
        party=Party(1, 0),
        timestamps=custom(None, None),
        buttons=[Button("", "a"), Button("Repo", ""), Button("Site", LINK)],
    )

    assert list(validate_presence(presence)) == [
        "client_id",
        "name",
        "details",
        "details_url",
        "state",
        "state_url",
        "large_image.key",
        "large_image.text",
        "large_image.url",
        "small_image.key",
        "small_image.text",
        "small_image.url",
        "party",
        "timestamps",
        "buttons",
        "buttons.0.label",
        "buttons.0.url",
        "buttons.1.url",
    ]
