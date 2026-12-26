# The file dialogs of a Linux desktop, which its portal shows for any program over D-Bus
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import Proxy, open_dbus_connection
from jeepney.wrappers import unwrap_msg

ROOT = "/org/freedesktop/portal/desktop"
CHOOSER = DBusAddress(
    ROOT,
    bus_name="org.freedesktop.portal.Desktop",
    interface="org.freedesktop.portal.FileChooser",
)
# Seconds until the portal has taken the request. The dialog itself may stay open
TAKEN = 5.0
CANCELLED = 1


# An empty list when the dialog was cancelled, an exception when there is no dialog to show
def choose(method: str, parent: str, title: str, options: dict[str, Any]) -> list[Path]:
    token = f"dps{secrets.token_hex(8)}"

    with open_dbus_connection() as bus:
        sender = str(bus.unique_name).removeprefix(":").replace(".", "_")
        # Known before the call, so an answer cannot come too early
        rule = MatchRule(
            type="signal",
            interface="org.freedesktop.portal.Request",
            member="Response",
            path=f"{ROOT}/request/{sender}/{token}",
        )
        Proxy(message_bus, bus, timeout=TAKEN).AddMatch(rule)
        body = (parent, title, {**options, "handle_token": ("s", token)})

        with bus.filter(rule) as answers:
            call = new_method_call(CHOOSER, method, "ssa{sv}", body)
            unwrap_msg(bus.send_and_get_reply(call, timeout=TAKEN))
            status, results = bus.recv_until_filtered(answers).body

    if status == CANCELLED:
        return []

    if status:
        msg = f"the portal ended the dialog with status {status}"
        raise OSError(msg)

    return [Path(unquote(urlsplit(uri).path)) for uri in results["uris"][1]]
