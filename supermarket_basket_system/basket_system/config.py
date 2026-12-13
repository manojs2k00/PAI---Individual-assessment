"""Small shared pieces that every other file imports:
  BasketError   a problem the user can fix - the menu shows it instead of crashing
  AppConfig     settings from config.ini (a missing setting falls back to the default below)
  parse_*       check and tidy user input: item names, numbers, member ids, dates
"""

import configparser
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class BasketError(Exception):
    """Bad input, a record that doesn't exist, no data loaded yet...

    Any other exception is a real bug and is left to crash with a traceback.
    """


@dataclass
class AppConfig:
    # Check config.ini to find all the meaning of these settings
    csv_path: Path
    database_path: Path
    output_dir: Path
    log_file: Path
    date_format: str = "%d-%m-%Y"
    duplicate_policy: str = "quantity"
    min_valid_date: str = "2000-01-01"
    max_valid_date: str = "2030-12-31"
    fuzzy_name_threshold: float = 0.90
    top_n: int = 10
    min_pair_support: int = 20
    top_k: int = 10
    null_model_permutations: int = 20000
    repeat_check_shuffles: int = 500
    random_seed: int = 42
    eval_k: int = 5
    eval_test_fraction: float = 0.2
    graph_min_edge_weight: int = 10
    page_size: int = 15

    @classmethod
    def load(cls, path=None):
        """Read config.ini. Any missing setting keeps the default above (cls.<name>)."""
        path = Path(path) if path else PROJECT_ROOT / "config.ini"
        # interpolation=None because the date format contains "%" signs
        parser = configparser.ConfigParser(inline_comment_prefixes=(";",), interpolation=None)
        if path.exists():
            parser.read(path)
        folder = path.parent if path.exists() else PROJECT_ROOT

        def get(section, key, default):
            return parser.get(section, key, fallback=default)

        def to_path(text):
            # relative paths in the file are relative to the file itself
            p = Path(text)
            return p if p.is_absolute() else (folder / p).resolve()

        return cls(
            csv_path=to_path(get("paths", "csv_path", "data/Supermarket_dataset_PAI.csv")),
            database_path=to_path(get("paths", "database_path", "outputs/supermarket_basket.db")),
            output_dir=to_path(get("paths", "output_dir", "outputs")),
            log_file=to_path(get("paths", "log_file", "outputs/logs/activity.log")),
            date_format=get("cleaning", "date_format", cls.date_format),
            duplicate_policy=get("cleaning", "duplicate_policy", cls.duplicate_policy).strip().lower(),
            min_valid_date=get("cleaning", "min_valid_date", cls.min_valid_date),
            max_valid_date=get("cleaning", "max_valid_date", cls.max_valid_date),
            fuzzy_name_threshold=float(get("cleaning", "fuzzy_name_threshold", cls.fuzzy_name_threshold)),
            top_n=int(get("analytics", "top_n", cls.top_n)),
            min_pair_support=int(get("analytics", "min_pair_support", cls.min_pair_support)),
            top_k=int(get("algorithms", "top_k", cls.top_k)),
            null_model_permutations=int(get("algorithms", "null_model_permutations", cls.null_model_permutations)),
            repeat_check_shuffles=int(get("algorithms", "repeat_check_shuffles", cls.repeat_check_shuffles)),
            random_seed=int(get("algorithms", "random_seed", cls.random_seed)),
            eval_k=int(get("algorithms", "eval_k", cls.eval_k)),
            eval_test_fraction=float(get("algorithms", "eval_test_fraction", cls.eval_test_fraction)),
            graph_min_edge_weight=int(get("algorithms", "graph_min_edge_weight", cls.graph_min_edge_weight)),
            page_size=int(get("display", "page_size", cls.page_size)),
        )


# Input helpers
# Shared by the cleaner, the repository and the menu, so an item typed at the menu
# is matched in exactly the same form the cleaner stored it in.

def normalise_item_name(name):
    """'  Whole   MILK ' -> 'whole milk'"""
    return re.sub(r"\s+", " ", str(name).strip()).lower()


def parse_item_name(value):
    name = normalise_item_name(value)
    if not name:
        raise BasketError("Item name cannot be empty.")
    return name


def parse_int(value, name, minimum=None, maximum=None):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise BasketError(f"{name} must be a whole number, got {value!r}.") from None
    if minimum is not None and number < minimum:
        raise BasketError(f"{name} must be at least {minimum}.")
    if maximum is not None and number > maximum:
        raise BasketError(f"{name} must be at most {maximum}.")
    return number


def parse_member_id(value):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise BasketError(f"Member number must be a whole number, got {value!r}.") from None
    if number <= 0:
        raise BasketError("Member number must be positive.")
    return number


def parse_date(value):
    """Accepts YYYY-MM-DD, DD-MM-YYYY or DD/MM/YYYY (or a date object)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise BasketError(f"Invalid date {value!r}. Use YYYY-MM-DD or DD-MM-YYYY.")
