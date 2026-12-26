import json
from typing import Any

import pytest

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models import FieldType
from discord_profile_studio.models.widget import Slot, Source, Surface
from discord_profile_studio.widgets.config import read_config, to_surfaces
from discord_profile_studio.widgets.design import MAX_STATS, Stat, design, statistics
from discord_profile_studio.widgets.spec import PRIMARY, spec
from tests.conftest import WIDGET_CONFIG

STATS: list[Stat] = [
    ("Wins", FieldType.NUMBER),
    ("Time played", FieldType.DURATION),
    ("Rank", FieldType.TEXT),
]


@pytest.mark.parametrize("stats", [[], STATS, STATS[:1]])
def test_discord_gets_the_design_that_was_made(stats: list[Stat]):
    made = design(stats)
    sent = json.loads(json.dumps(to_surfaces(made)))

    assert read_config({"surfaces": sent}).surfaces == made
    assert statistics(made) == stats


# A layout made in the Developer Portal survives the way through this app
def test_a_config_from_discord_goes_back_as_it_came():
    surfaces: Any = WIDGET_CONFIG["surfaces"]

    assert to_surfaces(read_config(WIDGET_CONFIG).surfaces) == surfaces


def test_every_place_of_the_widget_has_a_layout():
    assert set(design([])) == {
        "widget_top",
        "widget_bottom",
        "add_widget_preview",
        "mini_profile",
        "activity_accessory",
    }


def test_the_fields_are_the_shared_ones_then_the_statistics():
    assert [(name, field.kind) for name, field in spec(design(STATS)).items()] == [
        ("title", FieldType.TEXT),
        ("subtitle", FieldType.TEXT),
        ("picture", FieldType.IMAGE),
        ("stat_wins", FieldType.NUMBER),
        ("stat_time_played", FieldType.DURATION),
        ("stat_rank", FieldType.TEXT),
    ]


def test_without_statistics_there_is_a_progress_bar():
    fields = spec(design([]))

    assert design([])["widget_bottom"].layout == "widget_bottom_progress"
    assert list(fields)[3:] == ["goal", "goal_details", "progress", "progress_max"]


# Discord keeps its own statistics in another place and with fixed types
def test_a_label_never_takes_a_name_that_discord_reserves():
    labels = [name.replace("_", " ") for name in PRIMARY]

    for label in labels:
        assert not set(spec(design([(label, FieldType.TEXT)]))) & set(PRIMARY)


def test_labels_in_any_script_have_a_field_name():
    fields = list(spec(design([("Zwycięstwa", FieldType.NUMBER), ("勝利", FieldType.NUMBER)])))

    assert fields[3:] == ["stat_zwyciestwa", "stat_2"]


@pytest.mark.parametrize(
    ("stats", "message"),
    [
        ([(f"S{n}", FieldType.TEXT) for n in range(MAX_STATS + 1)], "room for 6 statistics, got 7"),
        ([("Wins", FieldType.TEXT), (" wins ", FieldType.TEXT)], "two statistics are called"),
        ([("  ", FieldType.TEXT)], "statistic 1 needs a label"),
        ([("x" * 257, FieldType.TEXT)], "statistic 1 needs a label"),
    ],
)
def test_a_design_that_discord_cannot_take_is_refused(stats: list[Stat], message: str):
    with pytest.raises(WidgetError, match=message):
        design(stats)


def test_a_fallback_goes_along():
    slot = Slot(Source.DATA, FieldType.TEXT, "rank", Slot(Source.TEXT, FieldType.TEXT, "Unranked"))
    surfaces = {"widget_top": Surface("widget_top_hero", {"title.text": slot})}

    assert read_config({"surfaces": to_surfaces(surfaces)}).surfaces == surfaces


# The key of the image is gone by then, sending its address would break the widget
def test_a_layout_with_portal_images_is_not_sent():
    slot = Slot(Source.ASSET, FieldType.IMAGE, "https://cdn.discordapp.com/app-assets/1/2.png")
    surfaces = {"widget_top": Surface("widget_top_hero", {"hero_image.image": slot})}

    with pytest.raises(WidgetError, match="stored in the Developer Portal"):
        to_surfaces(surfaces)


def test_a_widget_without_a_layout_is_not_sent():
    with pytest.raises(WidgetError, match="has no layout"):
        to_surfaces({})
