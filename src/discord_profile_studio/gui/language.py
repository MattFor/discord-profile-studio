import os

from discord_profile_studio.core import config, language
from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.core.logging import get
from discord_profile_studio.storage import languages

log = get(__name__)


# Empty until there was a choice
def chosen() -> str:
    try:
        return os.environ.get(languages.VARIABLE) or config.load().language
    except StudioError as e:
        log.warning("using English, the settings could not be read: %s", e)
        return languages.ENGLISH


def picked() -> str:
    code = chosen()
    return code if code in languages.LANGUAGES else languages.ENGLISH


def start() -> None:
    try:
        language.use(languages.load(picked()))
    except StudioError as e:
        log.warning("using English: %s", e)


# On import, and imported before the other modules of the window: their constants hold texts
start()
