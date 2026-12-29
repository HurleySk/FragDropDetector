"""
Logging setup shared by the monitor and the web server
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict

# Libraries that log every request at INFO
QUIET_LOGGERS = ('urllib3', 'prawcore', 'uvicorn', 'fastapi')


def setup_logging(settings: Dict[str, Any], file_path: Path) -> None:
    """
    Send all log messages to a rotating file, and to the console when someone is watching it

    Under systemd the console is a file that never rotates, so it only gets messages if the log file is off.

    Args:
        settings: The logging configuration section
        file_path: Log file of this process
    """
    handlers = []
    if settings['file_enabled']:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(
            file_path,
            maxBytes=settings['max_file_size'] * 1024 * 1024,
            backupCount=settings['backup_count'],
            encoding='utf-8'
        ))
    if not handlers or sys.stdout.isatty():
        handlers.append(logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=settings['level'],
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        handlers=handlers,
        force=True
    )
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
