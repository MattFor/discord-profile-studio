from collections.abc import Callable

import pytest

from discord_profile_studio.core.entry import BAD_NUMBER, BAD_TIME, parse_number, parse_time
from discord_profile_studio.core.exceptions import ValidationError


@pytest.mark.parametrize(
    ("parse", "text", "problem"),
    [
        (parse_number, "two", BAD_NUMBER),
        (parse_time, "tomorrow", BAD_TIME),
        (parse_time, "2027-02-30 10:00:00", BAD_TIME),
    ],
)
def test_a_text_that_is_no_value_raises_a_validation_error(
    parse: Callable[[str], object], text: str, problem: str
):
    with pytest.raises(ValidationError, match=problem):
        parse(text)
