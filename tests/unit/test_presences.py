import pytest

from discord_profile_studio.core.exceptions import RpcError
from discord_profile_studio.models import Presence
from discord_profile_studio.models.presence import ActivityType
from discord_profile_studio.rpc import Presences, PresenceSession, session as rpc_session
from tests.unit.test_presence_session import FakeClient

LISTENING, WATCHING = ActivityType.LISTENING, ActivityType.WATCHING


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    @staticmethod
    def time() -> float:
        return 0.0


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr("discord_profile_studio.rpc.session.time", clock)
    monkeypatch.setattr("discord_profile_studio.rpc.presences.time", clock)
    return clock


@pytest.fixture
def clients() -> list[FakeClient]:
    return []


@pytest.fixture
def presences(clock: Clock, clients: list[FakeClient]) -> Presences:
    assert clock

    def session() -> PresenceSession:
        clients.append(FakeClient())
        return PresenceSession(clients[-1])

    return Presences(session)


def one(client_id: str, kind: ActivityType = LISTENING, name: str = "") -> Presence:
    return Presence(client_id=client_id, activity_type=kind, name=name)


def refresh(presences: Presences) -> None:
    while not presences.pause():
        presences.refresh()


def sent(clients: list[FakeClient]) -> list[int]:
    return [len(client.sent) for client in clients]


def test_each_presence_has_a_connection_and_there_is_no_maximum(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    for number in range(12):
        clock.now += rpc_session.PERIOD
        assert presences.show(f"No {number}", one(str(number))) == {"shown": True}

    assert len(presences.sessions) == 12
    assert [client.handshakes for client in clients] == [[str(number)] for number in range(12)]
    assert all(client.connected for client in clients)


@pytest.mark.parametrize(
    ("first", "second", "replaced"),
    [
        pytest.param(
            one("1", ActivityType.PLAYING), one("2", ActivityType.PLAYING), True, id="play"
        ),
        pytest.param(one("1", ActivityType.PLAYING), one("1"), False, id="other-type"),
        pytest.param(one("1"), one("2"), False, id="other-application"),
        pytest.param(one("1", name="A"), one("1", name="B"), False, id="other-name"),
        pytest.param(one("1", WATCHING, "A"), one("1", WATCHING, "A"), True, id="same"),
    ],
)
def test_one_that_discord_would_hide_ends(
    presences: Presences,
    clients: list[FakeClient],
    first: Presence,
    second: Presence,
    *,
    replaced: bool,
):
    presences.show("First", first)
    reply = presences.show("Second", second)

    assert reply == ({"shown": True, "replaced": ["First"]} if replaced else {"shown": True})
    assert list(presences.sessions) == (["Second"] if replaced else ["First", "Second"])
    # One of the same application goes on with the connection
    same = replaced and first.client_id == second.client_id
    assert [client.connected for client in clients] == ([True] if same else [not replaced, True])


def test_favourites_of_one_application_change_places_on_one_connection(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    for number in range(6):
        clock.now += rpc_session.PERIOD
        presences.show(str(number), one("1", ActivityType.PLAYING, f"Game {number}"))

    assert list(presences.sessions) == ["5"]
    assert [client.handshakes for client in clients] == [["1"]]
    assert [activity["name"] for activity in clients[0].sent] == [f"Game {n}" for n in range(6)]


def test_a_refused_successor_leaves_the_one_before_it(
    presences: Presences, clients: list[FakeClient]
):
    presences.show("Game", one("1", ActivityType.PLAYING))
    clients[0].failure = RpcError("rejected")

    with pytest.raises(RpcError):
        presences.show("Next", one("1", ActivityType.PLAYING, "x"))

    assert list(presences.sessions) == ["Game"]
    assert presences.sessions["Game"].current == one("1", ActivityType.PLAYING)


def test_a_connection_that_discord_lets_wait_is_looked_at_each_second(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    clients.append(queued := FakeClient())
    queued.busy = True
    presences.session = lambda: PresenceSession(queued)

    reply = presences.show("Late", one("1"))
    assert reply == {
        "shown": False,
        "warning": "Discord has not answered yet; it shows once Discord answers",
    }

    for _ in range(40):
        assert presences.pause() == 1
        clock.now += 1
        presences.refresh()

    assert not presences.budget.delay()
    queued.busy = False
    clock.now += 1
    presences.refresh()
    assert sent(clients) == [1]
    assert presences.pause() == 15


def test_a_refused_one_leaves_the_others(presences: Presences, clients: list[FakeClient]):
    presences.show("Game", one("1", ActivityType.PLAYING))
    clients.append(broken := FakeClient())
    broken.failure = RpcError("rejected")
    presences.session = lambda: PresenceSession(broken)

    with pytest.raises(RpcError):
        presences.show("Broken", one("2", ActivityType.PLAYING))

    assert list(presences.sessions) == ["Game"]
    assert clients[0].connected
    assert not broken.connected


def test_all_presences_share_the_changes_that_discord_takes(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    replies = [presences.show(str(number), one(str(number))) for number in range(7)]

    assert [reply["shown"] for reply in replies] == [True] * 5 + [False] * 2
    assert "it shows in 20 s" in replies[-1]["warning"]
    assert presences.pause() == 15

    refresh(presences)
    assert sent(clients) == [1] * 5 + [0] * 2

    clock.now += rpc_session.PERIOD
    refresh(presences)
    assert sent(clients) == [2] * 5 + [1] * 2


def test_a_waiting_one_ends_the_running_one_only_when_it_shows(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    for number in range(4):
        presences.show(str(number), one(str(number)))

    presences.show("Old", one("1", ActivityType.PLAYING))
    presences.show("Between", one("2", ActivityType.PLAYING))
    presences.show("New", one("3", ActivityType.PLAYING))
    assert list(presences.sessions)[4:] == ["Old", "New"]
    assert clients[4].connected

    clock.now += rpc_session.PERIOD
    refresh(presences)
    assert list(presences.sessions)[4:] == ["New"]
    assert not clients[4].connected


def test_refreshes_cost_nothing_until_discord_restarts(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    for number in range(7):
        clock.now += rpc_session.PERIOD
        presences.show(str(number), one(str(number)))

    clock.now += 100
    refresh(presences)
    assert not presences.budget.delay()

    for client in clients:
        client.close()

    clock.now += 100
    refresh(presences)
    assert [client.connected for client in clients] == [True] * 5 + [False] * 2
    assert presences.pause() == 15

    clock.now += rpc_session.PERIOD
    refresh(presences)
    assert presences.connected
    assert all(client.connected for client in clients)


def test_a_presence_that_discord_refuses_is_tried_less_and_less(
    presences: Presences, clients: list[FakeClient], clock: Clock
):
    presences.show("Gone", one("1"))
    clients[0].failure = RpcError("Invalid Client ID")
    waits: list[float] = []

    for _ in range(7):
        clock.now += presences.pause()
        refresh(presences)
        waits.append(presences.pause())

    assert waits == [30, 60, 120, 240, 300, 300, 300]

    # Four days of it
    for _ in range(1200):
        clock.now += 300
        presences.refresh()

    clients[0].failure = None
    clock.now += 300
    refresh(presences)
    assert presences.pause() == 15


def test_one_or_all_stop(presences: Presences, clients: list[FakeClient]):
    for name in "ABC":
        presences.show(name, one(name))

    assert presences.stop("B") == ["B"]
    assert [client.connected for client in clients] == [True, False, True]
    assert presences.stop("B") == []
    assert presences.stop() == ["A", "C"]
    assert not presences.connected
