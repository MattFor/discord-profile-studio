import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

FAILED = "failed"

type Listener = Callable[["Call"], None]


# One request to Discord or to another program, without its header, body and query: they can hold
# secrets
@dataclass(slots=True)
class Call:
    method: str
    target: str
    result: str = FAILED
    ms: int = 0
    at: datetime = field(default_factory=lambda: datetime.now().astimezone())

    def __str__(self) -> str:
        return f"{self.at:%H:%M:%S}  {self.method} {self.result} in {self.ms} ms  {self.target}"


listeners: list[Listener] = []


# Listeners hear of each finished call on the thread that made it
def listen(listener: Listener) -> Callable[[], None]:
    listeners.append(listener)

    return lambda: listeners.remove(listener)


# The caller sets the result, a call that raises before that has failed
@contextmanager
def record(method: str, target: str) -> Iterator[Call]:
    call = Call(method, _shown(target))
    start = time.perf_counter()

    try:
        yield call
    finally:
        call.ms = round((time.perf_counter() - start) * 1000)

        for listener in listeners:
            listener(call)


# A link keeps its host and path only
def _shown(target: str) -> str:
    if "://" not in target:
        return target

    try:
        parts = urlsplit(target)
    except ValueError:
        return "an address that is not valid"

    return f"{parts.hostname or ''}{parts.path}"
