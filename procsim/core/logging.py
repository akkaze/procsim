import logging
import sys

import structlog

_DEBUG_ENABLED = False


def debug_enabled():
    """Return whether debug events are currently enabled."""
    return _DEBUG_ENABLED


class Logger:
    """Logger that skips structlog entirely when debug is disabled."""

    __slots__ = ('_logger',)

    def __init__(self, component):
        self._logger = structlog.get_logger(component=component)

    def debug(self, event, **kwargs):
        if _DEBUG_ENABLED:
            self._logger.debug(event, **kwargs)

    def __getattr__(self, name):
        return getattr(self._logger, name)


def configure_logging(debug=False):
    """Configure structured simulator logs on stderr."""
    global _DEBUG_ENABLED
    _DEBUG_ENABLED = debug
    level = logging.DEBUG if debug else logging.WARNING
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt='iso', utc=False),
            structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty()),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=False,
    )


def get_logger(component):
    return Logger(component)


configure_logging()
