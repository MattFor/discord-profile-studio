import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner, Result

from discord_profile_studio.auth.token import TokenKind
from discord_profile_studio.cli import app
from discord_profile_studio.cli.commands import widgets as widgets_cli
from discord_profile_studio.models import Favourite, FieldType, Widget, WidgetField
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.widgets.api import API, token_account
from tests.conftest import (
    WIDGET_APP,
    WIDGET_CONFIG,
    WIDGET_OWNER,
    FakeDiscord,
    FakePortal,
    MemoryStore,
)

ACCOUNT = token_account(WIDGET_APP)
PROFILE = f"{API}/applications/{WIDGET_APP}/users/{WIDGET_OWNER}/identities/0/profile"

runner = CliRunner()


@pytest.fixture(autouse=True)
def repository(store: Path, monkeypatch: pytest.MonkeyPatch) -> FavouriteRepository:
    monkeypatch.setattr(widgets_cli, "favourites_file", lambda: store)
    repository = FavouriteRepository(store)
    repository.add(Favourite(name="Coding"))
    return repository


@pytest.fixture(autouse=True)
def tokens(monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    tokens = MemoryStore()
    monkeypatch.setattr(widgets_cli, "unlocked_store", lambda _backend, **_: tokens)  # pyright: ignore[reportUnknownLambdaType]
    return tokens


def dps(*args: str, prompt: str | None = None) -> Result:
    return runner.invoke(app, ["widget", *args], input=prompt)


def with_widget(repository: FavouriteRepository, **values: str) -> None:
    kinds = {"rank": FieldType.TEXT, "level": FieldType.NUMBER, "cover": FieldType.IMAGE}
    fields = [WidgetField(name, kind, values.get(name, "")) for name, kind in kinds.items()]
    favourite = repository.get("Coding")
    favourite.widgets = [Widget(WIDGET_APP, "Stats", fields)]
    repository.update(favourite)


def values(repository: FavouriteRepository) -> dict[str, str]:
    return {field.name: field.value for field in repository.get("Coding").widgets[0].fields}


def test_token_is_checked_with_discord_then_stored(tokens: MemoryStore, discord: FakeDiscord):
    tokens.tokens.clear()

    result = dps("token", prompt="  fresh-token  \n")

    assert result.exit_code == 0, result.output
    assert tokens.tokens[ACCOUNT].access_token == "fresh-token"
    assert tokens.tokens[ACCOUNT].kind is TokenKind.BOT
    assert discord.calls[0][2]["Authorization"] == "Bot fresh-token"
    assert "sdk.social_layer_presence" in result.output


def test_token_that_discord_rejects_is_not_stored(tokens: MemoryStore, discord: FakeDiscord):
    tokens.tokens.clear()
    discord.routes["GET", f"{API}/oauth2/applications/@me"] = httpx.Response(
        401,
        json={"code": 0, "message": "401: Unauthorized"},
    )

    result = dps("token", prompt="wrong\n")

    assert result.exit_code == 1
    assert "401: Unauthorized" in result.output
    assert tokens.tokens == {}


@pytest.mark.usefixtures("discord")
def test_commands_without_a_stored_token_say_how_to_add_one(tokens: MemoryStore):
    tokens.tokens.clear()

    result = dps("show", WIDGET_APP)

    assert result.exit_code == 1
    assert "dps widget token" in result.output


@pytest.mark.usefixtures("discord")
def test_show_lists_the_user_data_and_warns_about_a_draft():
    result = dps("show", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "draft" in result.output
    for name in ("rank", "level", "cover"):
        assert name in result.output


@pytest.mark.usefixtures("discord")
def test_add_takes_the_fields_from_the_live_config(repository: FavouriteRepository):
    result = dps("add", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    widget = repository.get("Coding").widgets[0]
    assert (widget.application_id, widget.name) == (WIDGET_APP, "Stats")
    assert [(field.name, field.kind) for field in widget.fields] == [
        ("rank", FieldType.TEXT),
        ("level", FieldType.NUMBER),
        ("cover", FieldType.IMAGE),
    ]
    assert "level: no value yet" in result.output


@pytest.mark.usefixtures("discord")
def test_add_with_a_sample_fills_the_values_that_fit(
    repository: FavouriteRepository,
    tmp_path: Path,
):
    sample = tmp_path / "sample.json"
    entries = [
        {"name": "rank", "type": 1, "value": "Gold"},
        {"name": "level", "type": 1, "value": "wrong type"},
        {"name": "extra", "type": 1, "value": "not in the config"},
    ]
    sample.write_text(json.dumps({"data": {"dynamic": entries}}))

    result = dps("add", "Coding", WIDGET_APP, "--sample", str(sample))

    assert result.exit_code == 0, result.output
    assert values(repository) == {"rank": "Gold", "level": "", "cover": ""}


@pytest.mark.usefixtures("discord")
def test_adding_again_keeps_values_that_still_fit(repository: FavouriteRepository):
    with_widget(repository, rank="Gold", level="7")

    result = dps("add", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "Updated" in result.output
    assert values(repository) == {"rank": "Gold", "level": "7", "cover": ""}
    assert len(repository.get("Coding").widgets) == 1


def test_set_checks_the_value_against_the_field_type(repository: FavouriteRepository):
    with_widget(repository)

    refused = dps("set", "Coding", WIDGET_APP, "level", "lots")
    accepted = dps("set", "Coding", WIDGET_APP, "level", "12")

    assert refused.exit_code == 1
    assert "expected a number" in refused.output
    assert accepted.exit_code == 0, accepted.output
    assert values(repository)["level"] == "12"


def test_set_of_an_unknown_field_lists_the_real_ones(repository: FavouriteRepository):
    with_widget(repository)

    result = dps("set", "Coding", WIDGET_APP, "lvl", "12")

    assert result.exit_code == 1
    assert "has no field 'lvl', it has: rank, level, cover" in result.output


def test_push_sends_nothing_while_a_value_is_missing(
    repository: FavouriteRepository,
    discord: FakeDiscord,
):
    with_widget(repository, rank="Gold")

    result = dps("push", "Coding")

    assert result.exit_code == 1
    assert "Stats: level: no value yet" in result.output
    assert all(method != "PATCH" for method, *_ in discord.calls)


def test_push_sends_the_values_to_the_owners_identity(
    repository: FavouriteRepository,
    discord: FakeDiscord,
):
    with_widget(repository, rank="Gold", level="7", cover="https://example.com/a.png")

    result = dps("push", "Coding")

    assert result.exit_code == 0, result.output
    patches = [payload for method, _, _, payload in discord.calls if method == "PATCH"]
    assert patches == [
        {
            "data": {
                "dynamic": [
                    {"name": "rank", "type": 1, "value": "Gold"},
                    {"name": "level", "type": 2, "value": 7},
                    {"name": "cover", "type": 3, "value": {"url": "https://example.com/a.png"}},
                ],
            },
        },
    ]


def test_remove_drops_the_widget(repository: FavouriteRepository):
    with_widget(repository)

    result = dps("remove", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert repository.get("Coding").widgets == []


def test_add_keeps_edits_made_while_it_waits_for_discord(
    repository: FavouriteRepository,
    discord: FakeDiscord,
    monkeypatch: pytest.MonkeyPatch,
):
    with_widget(repository, rank="Gold")

    def edit_then_answer(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: object,
        **kwargs: object,
    ) -> httpx.Response:
        edited = repository.get("Coding")
        edited.tags = ["edited"]
        edited.widgets[0].fields[0].value = "Platinum"
        repository.update(edited)
        return discord(method, url, headers=headers, json=json, **kwargs)

    monkeypatch.setattr(httpx, "request", edit_then_answer)

    result = dps("add", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert repository.get("Coding").tags == ["edited"]
    assert values(repository)["rank"] == "Platinum"


def config_fields(discord: FakeDiscord, *fields: dict[str, Any]) -> None:
    components = {f"stat_{i}": {"fields": {"value": field}} for i, field in enumerate(fields)}
    bottom = {"layout": "widget_bottom_stats", "components": components}
    discord.routes["GET", f"{API}/applications/{WIDGET_APP}/widget-configs"] = httpx.Response(
        200,
        json=[{"config_id": "99", "status": "draft", "surfaces": {"widget_bottom": bottom}}],
    )


def test_add_refuses_a_config_without_fields_that_would_wipe_stored_values(
    repository: FavouriteRepository,
    discord: FakeDiscord,
):
    with_widget(repository, rank="Gold", level="7")
    config_fields(discord)

    result = dps("add", "Coding", WIDGET_APP)

    assert result.exit_code == 1
    assert "has no data fields" in result.output
    assert "rank, level" in result.output
    assert values(repository) == {"rank": "Gold", "level": "7", "cover": ""}


def test_add_names_the_stored_values_it_drops(
    repository: FavouriteRepository,
    discord: FakeDiscord,
):
    with_widget(repository, rank="Gold", level="7")
    config_fields(
        discord,
        {"value_type": "data", "value": "rank", "presentation_type": "text"},
        {"value_type": "data", "value": "level", "presentation_type": "text"},
    )

    result = dps("add", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "dropped stored values that no longer fit the config: level\n" in result.output
    assert values(repository) == {"rank": "Gold", "level": ""}


def test_show_says_where_each_field_shows_and_which_may_stay_empty(discord: FakeDiscord):
    config_fields(
        discord,
        {
            "value_type": "data",
            "value": "rank_name",
            "presentation_type": "text",
            "fallback": {"value_type": "custom_string", "value": "Unranked"},
        },
        {"value_type": "data", "value": "played", "presentation_type": "duration"},
    )

    shown = dps("show", WIDGET_APP)
    as_json = dps("show", WIDGET_APP, "--json")

    assert "text, optional" in shown.output
    assert "duration" in shown.output
    assert "widget bottom" in shown.output
    assert json.loads(as_json.output) == {
        "application_id": WIDGET_APP,
        "config_id": "99",
        "status": "draft",
        "draft": True,
        "fields": {"rank_name": "text", "played": "duration"},
        "optional": ["rank_name"],
        "layouts": {"widget_bottom": "widget_bottom_stats"},
    }


def test_show_of_a_widget_without_user_data_says_so(discord: FakeDiscord):
    config_fields(discord)

    result = dps("show", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "nothing to fill in" in result.output


@pytest.mark.parametrize("offline", [True, False])
def test_add_from_a_copied_config_needs_no_token(
    repository: FavouriteRepository,
    tokens: MemoryStore,
    discord: FakeDiscord,
    tmp_path: Path,
    *,
    offline: bool,
):
    tokens.tokens.clear()
    config = tmp_path / "config.json"
    config.write_text(json.dumps(WIDGET_CONFIG))
    sample = tmp_path / "sample.json"
    entry = {"name": "rank", "type": 1, "value": "Gold"}
    sample.write_text(json.dumps({"data": {"dynamic": [entry]}}))
    options = ["--config", str(config), "--sample", str(sample)]

    result = dps("add", "Coding", WIDGET_APP, *options, *(["--offline"] if offline else []))

    assert result.exit_code == 0, result.output
    assert values(repository) == {"rank": "Gold", "level": "", "cover": ""}
    widget = repository.get("Coding").widgets[0]
    assert widget.name == "Season stats"
    assert list(widget.surfaces) == ["widget_top", "widget_bottom", "add_widget_preview"]
    assert discord.calls == []


def test_add_refuses_sample_data_as_a_config(repository: FavouriteRepository, tmp_path: Path):
    path = tmp_path / "sample.json"
    path.write_text('{"data": {"dynamic": []}}')

    result = dps("add", "Coding", WIDGET_APP, "--config", str(path))

    assert result.exit_code == 1
    assert "not a widget config, use --sample" in result.output
    assert repository.get("Coding").widgets == []


@pytest.mark.parametrize("offline", [True, False])
def test_add_refuses_a_config_as_sample_data(
    repository: FavouriteRepository, discord: FakeDiscord, tmp_path: Path, *, offline: bool
):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(WIDGET_CONFIG))

    result = dps(
        "add", "Coding", WIDGET_APP, "--sample", str(path), *(["--offline"] if offline else [])
    )

    assert result.exit_code == 1
    assert "a widget config, use --config for it" in " ".join(result.output.split())
    assert repository.get("Coding").widgets == []
    assert discord.calls == []


@pytest.mark.usefixtures("discord")
def test_add_stores_the_layout_and_icon_for_the_preview(
    repository: FavouriteRepository, discord: FakeDiscord
):
    discord.routes["GET", f"{API}/oauth2/applications/@me"] = httpx.Response(
        200, json={"id": WIDGET_APP, "name": "Stats", "owner": {"id": "7"}, "icon": "abc"}
    )

    dps("add", "Coding", WIDGET_APP)

    widget = repository.get("Coding").widgets[0]
    assert widget.icon.endswith(f"/{WIDGET_APP}/abc.png")
    assert widget.surfaces["widget_bottom"].slots["stat_1.label"].value == "Level"


def test_pull_fills_in_what_discord_stores(repository: FavouriteRepository, discord: FakeDiscord):
    with_widget(repository, rank="Gold", level="7")
    entries = [
        {"name": "level", "type": 2, "value": 99},
        {"name": "other", "type": 1, "value": "x"},
    ]
    discord.routes["GET", PROFILE] = httpx.Response(200, json={"data": {"dynamic": entries}})

    result = dps("pull", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "Filled in 1 value(s) of Stats" in result.output
    assert "cover: no value yet" in result.output
    assert values(repository) == {"rank": "Gold", "level": "99", "cover": ""}


def test_pull_before_the_first_push_changes_nothing(
    repository: FavouriteRepository, discord: FakeDiscord
):
    with_widget(repository, rank="Gold")
    discord.routes["GET", PROFILE] = httpx.Response(404, json={"message": "Unknown"})

    result = dps("pull", "Coding", WIDGET_APP)

    assert result.exit_code == 0, result.output
    assert "Discord stores no values for Stats" in result.output
    assert values(repository)["rank"] == "Gold"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"{", "not valid JSON"),
        (b"\xff\xfe\x00", "cannot read"),
        (b"{}", "expected a copied widget config or sample data"),
    ],
)
def test_add_names_a_file_it_cannot_use(
    repository: FavouriteRepository, tmp_path: Path, content: bytes, message: str
):
    path = tmp_path / "widget.json"
    path.write_bytes(content)

    result = dps("add", "Coding", WIDGET_APP, "--config", str(path))

    assert result.exit_code == 1
    assert message in result.output
    assert repository.get("Coding").widgets == []


@pytest.mark.parametrize("command", ["list", "push"])
def test_a_favourite_without_widgets_says_how_to_add_one(command: str, discord: FakeDiscord):
    result = dps(command, "Coding")

    assert result.exit_code == (command == "push")
    assert "add one with: dps widget add" in result.output
    assert discord.calls == []


def test_pull_needs_the_widget_in_the_favourite(discord: FakeDiscord):
    result = dps("pull", "Coding", WIDGET_APP)

    assert result.exit_code == 1
    assert f"has no widget for application {WIDGET_APP}" in result.output
    assert discord.calls == []


def test_set_takes_a_duration(repository: FavouriteRepository):
    favourite = repository.get("Coding")
    fields = [WidgetField("played", FieldType.DURATION)]
    favourite.widgets = [Widget(WIDGET_APP, "Stats", fields)]
    repository.update(favourite)

    refused = dps("set", "Coding", WIDGET_APP, "played", "a while")
    accepted = dps("set", "Coding", WIDGET_APP, "played", "6h 30m")

    assert refused.exit_code == 1
    assert "expected a duration like 6h 30m" in refused.output
    assert accepted.exit_code == 0, accepted.output
    assert values(repository) == {"played": "6h 30m"}


@pytest.mark.parametrize("value", ["-5", "-1.5", "-.5", "-1e3"])
def test_set_accepts_a_negative_number(repository: FavouriteRepository, value: str):
    with_widget(repository)

    result = dps("set", "Coding", WIDGET_APP, "level", value)

    assert result.exit_code == 0, result.output
    assert values(repository)["level"] == value


def test_set_still_refuses_unknown_options_and_shows_help(repository: FavouriteRepository):
    with_widget(repository)

    unknown = dps("set", "Coding", WIDGET_APP, "rank", "--typo")
    helped = dps("set", "Coding", WIDGET_APP, "level", "-5", "--help")

    assert unknown.exit_code == 2
    assert helped.exit_code == 0
    assert "Usage" in helped.output
    assert values(repository) == {"rank": "", "level": "", "cover": ""}


def test_a_widget_is_designed_sent_and_published_without_the_portal(
    repository: FavouriteRepository, portal: FakePortal
):
    first = dps("design", "Coding", WIDGET_APP, "--name", "Harbour", "--stat", "Wins")
    assert first.exit_code == 0, first.output
    assert portal.calls == []

    result = dps("layout", "Coding", WIDGET_APP, "--publish")

    assert result.exit_code == 0, result.output
    assert "Published the layout Harbour" in result.output
    assert portal.writes() == ["POST", "POST /c1/publish"]
    assert "stat_wins" in values(repository)

    again = dps("layout", "Coding", WIDGET_APP)
    assert "already has this layout" in again.output
    assert len(portal.writes()) == 2


def test_a_new_design_keeps_values_and_names_the_dropped_ones(repository: FavouriteRepository):
    dps("design", "Coding", WIDGET_APP, "--name", "Harbour", "--stat", "Wins", "--stat", "Games")
    dps("set", "Coding", WIDGET_APP, "stat_wins", "12")
    dps("set", "Coding", WIDGET_APP, "stat_games", "30")

    result = dps("design", "Coding", WIDGET_APP, "--stat", "Wins", "--stat", "Played:duration")

    assert result.exit_code == 0, result.output
    assert values(repository)["stat_wins"] == "12"
    assert "stat_games" in result.output
    assert repository.get("Coding").widgets[0].name == "Harbour"


@pytest.mark.parametrize(
    ("options", "answer", "replaced"),
    [([], "n\n", False), ([], "y\n", True), (["--yes"], None, True)],
)
def test_a_layout_on_discord_is_replaced_only_when_confirmed(
    portal: FakePortal, options: list[str], answer: str | None, *, replaced: bool
):
    portal.configs = [WIDGET_CONFIG.copy()]
    dps("design", "Coding", WIDGET_APP, "--stat", "Wins")

    result = dps("layout", "Coding", WIDGET_APP, *options, prompt=answer)

    assert result.exit_code == 0, result.output
    assert bool(portal.writes()) is replaced


def test_a_statistic_of_an_unknown_type_is_refused():
    result = dps("design", "Coding", WIDGET_APP, "--stat", "Wins:colour")

    assert result.exit_code == 2
    assert "text, number, duration" in result.output


def test_a_widget_without_a_layout_is_not_sent(repository: FavouriteRepository, portal: FakePortal):
    with_widget(repository, rank="Gold")

    result = dps("layout", "Coding", WIDGET_APP)

    assert result.exit_code == 1
    assert "has no layout" in result.output
    assert portal.calls == []
