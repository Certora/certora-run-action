import logging

import structlog


def configure_logging(debug_level: int) -> None:
    """Configure structlog for the job log.

    Args:
        debug_level: The `debug-level` input. Level 0 logs `INFO`, a higher level logs `DEBUG`.
    """
    level = logging.INFO if debug_level == 0 else logging.DEBUG
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.dev.ConsoleRenderer(
                colors=True, exception_formatter=structlog.dev.plain_traceback
            ),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
    )
