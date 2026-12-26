import re
from datetime import datetime

from discord_profile_studio.core.exceptions import ValidationError

# The text forms of numbers and times, shared by the window and the command line
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
BAD_TIME = "expected a time like 2026-01-31 18:30:00"
BAD_NUMBER = "expected a whole number"


def parse_number(text: str) -> int:
    text = text.strip()

    if not text:
        return 0

    # int() alone would also accept "1_000" and digits of other scripts
    if re.fullmatch(r"-?[0-9]{1,18}", text) is None:
        raise ValidationError(BAD_NUMBER)

    return int(text)


def parse_time(text: str) -> int | None:
    text = text.strip()

    if not text:
        return None

    # strptime() alone would also accept "18:30:4", a time that is still being typed
    if re.fullmatch(r"[0-9]{4}(-[0-9]{2}){2} [0-9]{2}(:[0-9]{2}){2}", text) is None:
        raise ValidationError(BAD_TIME)

    try:
        return int(datetime.strptime(text, TIME_FORMAT).astimezone().timestamp())
    except (OSError, OverflowError, ValueError) as e:
        raise ValidationError(BAD_TIME) from e
