
import logging


def setup_logging() -> logging.Logger:
    """
    Configure application-wide logging.
    """

    logger = logging.getLogger("dataflow")

    logger.setLevel(logging.INFO)

    # Prevent duplicate log handlers.
    if not logger.handlers:
        console_handler = logging.StreamHandler()

        formatter = logging.Formatter(
            fmt=(
                "%(asctime)s | %(levelname)s | "
                "%(name)s | %(message)s"
            ),
            datefmt="%Y-%m-%d %H:%M:%S"
        )

        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    logger.propagate = False

    return logger


logger = setup_logging()
