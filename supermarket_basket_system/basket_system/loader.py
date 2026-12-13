"""The class reads the CSV and checks the three required columns are there.

Nothing is cleaned here - that's cleaner.py. A missing, empty or unreadable file, or a
missing column, stops the load with a BasketError the menu can show.
"""
from pathlib import Path

import pandas as pd

from .config import BasketError

REQUIRED_COLUMNS = ["Member_number", "Date", "itemDescription"]


class DataLoader:
    def load_csv(self, path):
        """Returns just the three required columns, all as text.

        Text on purpose: a bad number or date reaches the cleaner as it was typed, so it
        can be counted and reported instead of quietly becoming NaN.
        """
        path = Path(path)
        if not path.exists():
            raise BasketError(f"CSV file not found: {path}")
        try:
            raw = pd.read_csv(path, dtype=str, keep_default_na=True, skipinitialspace=True)
        except pd.errors.EmptyDataError:
            raise BasketError(f"CSV file is empty: {path}") from None
        except (pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise BasketError(f"CSV file could not be parsed: {exc}") from exc
        if raw.empty:
            raise BasketError("CSV file contains a header but no data rows.")

        # match column names loosely (" member_number " still counts), then rename to the exact spelling
        found = {str(c).strip().lower(): c for c in raw.columns}
        missing = [c for c in REQUIRED_COLUMNS if c.lower() not in found]
        if missing:
            raise BasketError(f"Missing required column(s): {', '.join(missing)}. "
                              f"Found: {', '.join(map(str, raw.columns))}")
        raw = raw.rename(columns={found[c.lower()]: c for c in REQUIRED_COLUMNS})
        return raw[REQUIRED_COLUMNS].copy()
