# The players of macOS. It tells other programs nothing about what plays, so Music and Spotify are
# asked themselves
import json
import subprocess
from typing import Any, cast, override

from discord_profile_studio.core.exceptions import PlayerError
from discord_profile_studio.core.logging import get
from discord_profile_studio.players.base import Players, Track, artwork, seconds, text

# Long enough to answer the question for permission, which macOS asks once
TIMEOUT = 30.0
NOT_ALLOWED = -1743
# Spotify gives the length of a track in milliseconds, against its own dictionary
UNITS = {"Spotify": 1000}

# JavaScript finds a player when it runs: AppleScript asks where a missing one is. A question to a
# player that does not run would start it
SCRIPT = """
function run() {
    const answers = [];

    for (const [name, id] of [['Music', 'com.apple.Music'], ['Spotify', 'com.spotify.client']]) {
        try {
            const app = Application(id);

            if (!app.running()) {
                continue;
            }

            const state = app.playerState();

            if (state === 'stopped') {
                continue;
            }

            const track = app.currentTrack;
            answers.push({
                name,
                state,
                title: track.name(),
                artist: track.artist(),
                album: track.album(),
                artwork: name === 'Spotify' ? track.artworkUrl() : null,
                position: app.playerPosition(),
                length: track.duration(),
            });
        } catch (e) {
            answers.push({ name, error: e.errorNumber ?? 0, text: String(e) });
        }
    }

    return JSON.stringify(answers);
}
"""

log = get(__name__)


class MacPlayers(Players):
    @override
    def tracks(self) -> dict[str, Track]:
        found: dict[str, Track] = {}
        refused: list[str] = []

        for answer in _ask():
            name = text(answer.get("name"))

            if "error" in answer:
                # Also a player that is not installed
                log.debug("%s: %s", name, answer.get("text"))

                if answer["error"] == NOT_ALLOWED:
                    refused.append(name)

                continue

            found[name] = Track(
                player=name,
                title=text(answer.get("title")),
                artist=text(answer.get("artist")),
                album=text(answer.get("album")),
                artwork=artwork(answer.get("artwork")),
                position=seconds(answer.get("position")),
                length=seconds(answer.get("length"), UNITS.get(name, 1)),
                playing=answer.get("state") == "playing",
            )

        if refused and not found:
            msg = (
                f"macOS does not allow questions to {' and '.join(refused)}; "
                "allow them in System Settings > Privacy & Security > Automation"
            )
            raise PlayerError(msg)

        return found

    @override
    def close(self) -> None:
        pass


def _ask() -> list[dict[str, Any]]:
    try:
        done = subprocess.run(  # noqa: S603
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", SCRIPT],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        msg = "Music and Spotify did not answer; macOS may be waiting for a permission"
        raise PlayerError(msg) from e
    except OSError as e:
        msg = f"cannot ask Music and Spotify: {e}"
        raise PlayerError(msg) from e

    try:
        answers: object = json.loads(done.stdout)
    except ValueError as e:
        msg = f"cannot ask Music and Spotify: {done.stderr.decode(errors='replace').strip()}"
        raise PlayerError(msg) from e

    return cast("list[dict[str, Any]]", answers)
