# The notification service of macOS. It serves only a program that is signed with the ID of the
# bundle it runs from, which dps menu install makes
import uuid
from pathlib import Path
from typing import Any

import objc  # pyright: ignore[reportMissingImports]
import UserNotifications as Service  # pyright: ignore[reportMissingImports]
from Foundation import NSBundle, NSObject  # pyright: ignore[reportMissingImports]

from discord_profile_studio.core.logging import get
from discord_profile_studio.system.launcher import APP_ID

log = get(__name__)


class _Delegate(  # pyright: ignore[reportGeneralTypeIssues]
    NSObject,
    protocols=[  # pyright: ignore[reportCallIssue]
        objc.protocolNamed("UNUserNotificationCenterDelegate")
    ],
):
    # macOS hides the notifications of the active program, which the studio still is right after
    # its window was closed
    def userNotificationCenter_willPresentNotification_withCompletionHandler_(  # noqa: N802
        self, _center: Any, _notification: Any, done: Any
    ) -> None:
        done(
            Service.UNNotificationPresentationOptionBanner
            | Service.UNNotificationPresentationOptionList
        )


# Kept here, the service holds only a weak reference
_delegate: Any = _Delegate.alloc().init()


# False when this program is not the signed one. macOS refuses the others, and remembers that as
# the answer of the user
def notify(title: str, message: str) -> bool:
    bundle = NSBundle.mainBundle()

    if bundle.bundleIdentifier() != APP_ID or not _signed(Path(bundle.bundlePath())):
        return False

    center = Service.UNUserNotificationCenter.currentNotificationCenter()
    center.setDelegate_(_delegate)

    def show(granted: bool, error: Any) -> None:  # noqa: FBT001
        if not granted:
            log.info("notifications are off for the studio in macOS: %s", error)
            return

        content = Service.UNMutableNotificationContent.alloc().init()
        content.setTitle_(title)
        content.setBody_(message)
        request = Service.UNNotificationRequest.requestWithIdentifier_content_trigger_(
            str(uuid.uuid4()), content, None
        )
        center.addNotificationRequest_withCompletionHandler_(request, None)

    # The first time macOS asks the user, and the notification follows the answer
    center.requestAuthorizationWithOptions_completionHandler_(
        Service.UNAuthorizationOptionAlert, show
    )
    return True


def _signed(bundle: Path) -> bool:
    return (bundle / "Contents/_CodeSignature").is_dir()
