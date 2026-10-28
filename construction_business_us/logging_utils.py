"""Console + file logging for construction leads scraper."""

from __future__ import annotations

import logging
import sys
from pathlib import Path


def setup_logging(log_file: Path, worker_id: int | None = None, workers: int = 1) -> logging.Logger:
    if workers > 1 and worker_id is not None:
        log_file = log_file.with_name(f"{log_file.stem}.worker{worker_id}{log_file.suffix}")
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("construction_business_us")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s  %(levelname)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    return logger
