"""Logger adapter that puts a config entry's masked prefix in front of every log line."""

from collections.abc import MutableMapping
import logging
from typing import Any


class TibberPricesLogAdapter(logging.LoggerAdapter[logging.Logger]):
    """
    Prepend the prefix that identifies a home and view to every message.

    Hand one instance per coordinator to its components, and let each of them call
    `for_logger()` with its own module logger, so the log level set per module still applies.
    The prefix comes from `time_travel.build_log_prefix()`, which masks the home ID.
    """

    def __init__(self, logger: logging.Logger, prefix: str) -> None:
        """Wrap a logger with the prefix of one home and view."""
        super().__init__(logger)
        self.prefix = prefix

    def process(self, msg: Any, kwargs: MutableMapping[str, Any]) -> tuple[Any, MutableMapping[str, Any]]:
        """Put the prefix in front of the message and leave the arguments to lazy formatting."""
        return f"{self.prefix} {msg}", kwargs

    def for_logger(self, logger: logging.Logger) -> TibberPricesLogAdapter:
        """Return an adapter with the same prefix for another module's logger."""
        return TibberPricesLogAdapter(logger, self.prefix)
