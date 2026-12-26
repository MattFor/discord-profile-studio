import traceback

from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.logging import get

log = get(__name__)


# Only the type reaches the window: the message and repr may quote a token, e.g. UnicodeEncodeError
def unexpected(error: Exception) -> str:
    log.error("unexpected error\n%s", scrub("".join(traceback.format_exception(error))))

    return tr("Unexpected error: {__name__}", __name__=type(error).__name__)
