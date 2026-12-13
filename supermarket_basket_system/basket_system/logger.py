"""This class has one line per user action, written to outputs/logs/activity.log.

  log(event, **details)   e.g. 'load_dataset rows=10', at INFO level
  log_error(event, msg)   bad input or a failed action, at ERROR level
  recent_activity(n)      the last n lines, for menu option 11
  close()                 release the file
"""

import logging
import uuid
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path


class ActivityLogger:
    def __init__(self, log_file):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        
        # a unique logger name per ActivityLogger, so creating several (as the tests do)
        # never attaches the same file handler twice
        
        self._logger = logging.getLogger(f"basket_system.{uuid.uuid4().hex}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False  # file only - don't also print to the screen
        
        # about 500 KB per file, keeping 2 old ones, so the log can't grow forever
        
        self._log_handler = RotatingFileHandler(self.log_file, maxBytes=512_000, backupCount=2, encoding="utf-8")
        self._log_handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S"))
        self._logger.addHandler(self._log_handler)

    def log(self, event, **details):
        """Write one line to the activity log, e.g. log("load_dataset", rows=10) -> 'load_dataset rows=10'."""
        extra = " ".join(f"{k}={v}" for k, v in details.items())
        self._logger.info(f"{event} {extra}".strip())

    def log_error(self, event, message):
        self._logger.error(f"{event} {message}")

    def recent_activity(self, n=15):
        """The last n lines of the log file."""
        if not self.log_file.exists():
            return []
        with open(self.log_file, encoding="utf-8") as fh:
            return [line.rstrip("\n") for line in deque(fh, maxlen=n)]  # deque keeps only the last n while reading

    def close(self):
        self._log_handler.close()
        self._logger.removeHandler(self._log_handler)
