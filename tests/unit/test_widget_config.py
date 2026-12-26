from typing import Any

import pytest

from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models import FieldType, Slot, Source, Surface, Widget, WidgetField
from discord_profile_studio.widgets.config import choose, read_config, read_file
from tests.conftest import WIDGET_CONFIG

APP = "118023148556686540"


def data(value: object, presentation: object = "text", **more: object) -> dict[str, Any]:
    return {"value_type": "data", "value": value, "presentation_type": presentation, **more}


def with_field(entry: object) -> dict[str, Any]:
    top = {"layout": "widget_top_hero", "components": {"title": {"fields": {"text": entry}}}}
    return {"surfaces": {"widget_top": top}}


def slot_of(entry: object, **more: object) -> Slot | None:
    return read_config(with_field(entry) | more, APP).surfaces["widget_top"].slots.get("title.text")


def test_reads_the_parts_of_every_surface_by_component_and_role():
    config = read_config(WIDGET_CONFIG)

    assert (config.id, config.name, config.draft) == ("99", "Season stats", True)
    assert config.surfaces["widget_bottom"] == Surface(
        "widget_bottom_stats",
        {
            "stat_1.value": Slot(Source.DATA, FieldType.NUMBER, "level"),
            "stat_1.label": Slot(Source.TEXT, FieldType.TEXT, "Level"),
        },
    )
    assert list(config.fields) == ["rank", "level", "cover"]


@pytest.mark.parametrize(
    ("presentation", "kind"),
    [
        ("text", FieldType.TEXT),
        ("number", FieldType.NUMBER),
        ("integer", FieldType.NUMBER),
        ("duration", FieldType.DURATION),
        ("image", FieldType.IMAGE),
        # Discord documents no presentation type for an image
        (None, FieldType.IMAGE),
    ],
)
def test_each_presentation_has_its_type(presentation: object, kind: FieldType):
    assert slot_of(data("key", presentation)) == Slot(Source.DATA, kind, "key")


@pytest.mark.parametrize("presentation", ["chart", 5, ["text"]])
def test_an_unknown_presentation_raises(presentation: object):
    with pytest.raises(WidgetError, match="'rank' has an unknown presentation_type"):
        slot_of(data("rank", presentation))


# A draft is saved with whatever its designer has filled in so far
@pytest.mark.parametrize(
    "entry",
    [
        data(""),
        data("  "),
        data(None),
        {},
        # Its text is in the application's translations, which a config does not hold
        {"value_type": "application_localized_string", "value": "7", "presentation_type": "text"},
        {"value_type": ["data"], "value": "rank", "presentation_type": "text"},
    ],
)
def test_a_part_without_content_is_left_out(entry: dict[str, Any]):
    assert slot_of(entry) is None


@pytest.mark.parametrize(
    ("fallback", "expected"),
    [
        (
            {"value_type": "custom_string", "value": "Unranked", "presentation_type": "text"},
            Slot(Source.TEXT, FieldType.TEXT, "Unranked"),
        ),
        (
            {"value_type": "application_asset", "value": "badge"},
            Slot(Source.ASSET, FieldType.IMAGE, "badge"),
        ),
        (None, None),
    ],
)
def test_a_fallback_is_kept_with_its_field(fallback: object, expected: Slot | None):
    config = read_config(with_field(data("rank", fallback=fallback)))

    assert config.surfaces["widget_top"].slots["title.text"].fallback == expected
    assert config.fields["rank"].optional is (expected is not None)


def test_an_asset_becomes_the_url_that_discord_resolved():
    asset = {"value_type": "application_asset", "value": "badge", "presentation_type": "image"}
    resolved: list[object] = [{"id": "77", "name": "badge", "type": 1}, {"name": "no id"}, "junk"]
    url = f"https://cdn.discordapp.com/app-assets/{APP}/77.png"

    assert slot_of(asset, resolved_assets=resolved) == Slot(Source.ASSET, FieldType.IMAGE, url)
    # Without the list, the preview looks the key up in the application's art
    assert slot_of(asset) == Slot(Source.ASSET, FieldType.IMAGE, "badge")


@pytest.mark.parametrize(
    ("config", "where"),
    [
        ({"surfaces": []}, "surfaces is not an object"),
        ({"surfaces": {"widget_top": 5}}, r"surfaces\.widget_top is not an object"),
        ({"surfaces": {"a": {"components": "x"}}}, r"surfaces\.a\.components is not an object"),
        (with_field("x"), r"surfaces\.widget_top\.title\.text is not an object"),
    ],
)
def test_a_config_of_another_shape_says_where(config: dict[str, object], where: str):
    with pytest.raises(WidgetError, match=where):
        read_config(config)


@pytest.mark.parametrize("config", [{}, {"surfaces": None}, {"surfaces": {"a": {}}}])
def test_a_config_without_content_has_no_fields(config: dict[str, object]):
    assert read_config(config).fields == {}


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ([{"config_id": "1", "status": "draft"}, {"config_id": "2", "status": "published"}], "2"),
        ([{"config_id": "1", "status": "draft"}, {"config_id": "2", "status": "draft"}], "1"),
        (["junk", {"config_id": "3"}], "3"),
        ({"config_id": "4"}, "4"),
    ],
)
def test_the_published_config_comes_first(data: object, expected: str):
    chosen = choose(data)

    assert chosen is not None
    assert chosen["config_id"] == expected


@pytest.mark.parametrize("data", [[], None, "x", [5]])
def test_no_config_at_all(data: object):
    assert choose(data) is None


def test_applied_keeps_the_values_that_fit_and_takes_the_sample_over_them():
    widget = Widget(
        APP,
        "Stats",
        [
            WidgetField("rank", FieldType.TEXT, "Gold"),
            WidgetField("level", FieldType.NUMBER, "1"),
            WidgetField("gone", FieldType.TEXT, "x"),
        ],
        "https://example.com/icon.png",
    )
    config = read_config(WIDGET_CONFIG)

    applied = config.applied(widget, [WidgetField("level", FieldType.NUMBER, "2")])

    assert [(field.name, field.value) for field in applied.fields] == [
        ("rank", "Gold"),
        ("level", "2"),
        ("cover", ""),
    ]
    assert (applied.name, applied.icon) == (widget.name, widget.icon)
    assert applied.surfaces == config.surfaces


def test_a_file_holds_a_copied_config_or_sample_data():
    copied = {"_type": "discord-widget", "version": 2, "assets": {}, **WIDGET_CONFIG}
    config, sample = read_file(copied)

    assert config is not None
    assert list(config.fields) == ["rank", "level", "cover"]
    assert sample == []
    assert read_file({"data": {"dynamic": [{"name": "a", "type": 1, "value": "x"}]}}) == (
        None,
        [WidgetField("a", FieldType.TEXT, "x")],
    )


@pytest.mark.parametrize("content", [{}, [], "x", None, {"name": "x"}])
def test_any_other_file_is_refused(content: object):
    with pytest.raises(WidgetError, match="expected a copied widget config or sample data"):
        read_file(content)
