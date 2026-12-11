from __future__ import annotations

import functools
import logging
import sys
import time
from typing import TYPE_CHECKING, Any, overload

if TYPE_CHECKING:
    from collections.abc import Callable


class _ElapsedFormatter(logging.Formatter):
    def __init__(self, started: float) -> None:
        super().__init__()
        self._started = started

    def format(self, record: logging.LogRecord) -> str:
        elapsed = time.perf_counter() - self._started
        message = record.getMessage()
        return _with_trace(
            self, record, f"[{elapsed:8.3f}s] {record.levelname:<7} {record.name}: {message}"
        )


# A quiet run shows only problems, worded like the CLI's own "warning ..." and "error ..." lines
class _PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return _with_trace(self, record, f"{record.levelname.lower()} {record.getMessage()}")


def _with_trace(formatter: logging.Formatter, record: logging.LogRecord, text: str) -> str:
    if record.exc_info:
        return f"{text}\n{formatter.formatException(record.exc_info)}"

    return text


# Looks sys.stderr up per record, so a stream swapped after start-up still gets the lines
class _StderrHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        stream = sys.stderr

        if stream is None:  # pythonw
            return

        try:
            stream.write(self.format(record) + "\n")
            stream.flush()
        except Exception:
            self.handleError(record)


class _LoggerManager:
    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.verbose = 0
        self.initialized = False
        self._handler: logging.Handler | None = None

    # 0 shows warnings and errors, 1 (-v) adds info, 2 (-vv) adds debug
    def setup(self, *, verbose: int = 0) -> None:
        self.verbose = verbose

        root = logging.getLogger()
        root.setLevel(
            logging.DEBUG if verbose > 1 else logging.INFO if verbose else logging.WARNING,
        )

        if self._handler is None:
            self._handler = _StderrHandler()

        self._handler.setFormatter(
            _ElapsedFormatter(self.started) if verbose else _PlainFormatter(),
        )

        if self._handler not in root.handlers:
            root.addHandler(self._handler)

        self.initialized = True

    def get(self, name: str) -> logging.Logger:
        if not self.initialized:
            self.setup()

        return logging.getLogger(name)


_manager = _LoggerManager()


def setup(*, verbose: int = 0) -> None:
    _manager.setup(verbose=verbose)


def get(name: str) -> logging.Logger:
    return _manager.get(name)


@overload
def logged[**P, R](func: Callable[P, R]) -> Callable[P, R]: ...


@overload
def logged[**P, R](
    *,
    logger: logging.Logger | None = None,
    level: int = logging.INFO,
) -> Callable[[Callable[P, R]], Callable[P, R]]: ...


def logged[**P, R](
    func: Callable[P, R] | None = None,
    *,
    logger: logging.Logger | None = None,
    level: int = logging.INFO,
) -> Callable[..., Any]:
    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        log = logger or get(fn.__module__)

        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            log.log(level, "-> %s()", fn.__qualname__)

            try:
                result = fn(*args, **kwargs)
            except Exception:
                log.exception("X %s()", fn.__qualname__)
                raise

            log.log(level, "<- %s()", fn.__qualname__)
            return result

        return wrapper

    if func is None:
        return decorator

    return decorator(func)
