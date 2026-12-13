""" This class cleans the raw CSV data and groups items into baskets. Each row represents one member, one date and one item.

The clean() function follows these steps in order:
1. Removes rows with missing values.
2. Removes rows where the member number is not a positive whole number.
3. Removes rows with invalid dates or dates outside the allowed range.
4. Cleans item names by removing extra spaces and converting them to lowercase. Similar names are only flagged for review, not combined.
5. Handles repeated rows for the same member, date and item by counting them as a quantity or removing them, depending on config.ini.
6. Creates a basket ID using the member number and date (<member>_<YYYYMMDD>). 

All items bought by the same member on the same date go into one basket.
Every removed or changed row is recorded in the report with a reason. The final counts are also checked to make sure no rows are lost without explanation.
"""
import itertools
import re
from difflib import SequenceMatcher

import pandas as pd

from .config import BasketError, normalise_item_name
from .loader import REQUIRED_COLUMNS


class DataCleaner:
    def __init__(self, date_format="%d-%m-%Y", duplicate_policy="quantity",
                 min_date="2000-01-01", max_date="2030-12-31", fuzzy_threshold=0.90):
        if duplicate_policy not in ("quantity", "drop"):
            raise BasketError("duplicate_policy must be 'quantity' or 'drop'.")
        self.date_format = date_format
        self.duplicate_policy = duplicate_policy
        self.min_date = pd.Timestamp(min_date)
        self.max_date = pd.Timestamp(max_date)
        self.fuzzy_threshold = fuzzy_threshold

    def clean(self, raw):
        """Returns (lines, rejected, report).

        lines    - basket_id, member_number, txn_date, item_name, quantity
        rejected - the raw rows that failed a check, plus a 'reason' column
        report   - counts of what happened at each step
        """
        cols = REQUIRED_COLUMNS
        report = {
            "rows_loaded": len(raw), "rows_missing_value": 0, "rows_invalid_member": 0,
            "rows_invalid_date": 0, "rows_out_of_range_date": 0,
            "rows_item_whitespace_fixed": 0, "rows_item_case_fixed": 0,
            "distinct_items_before": 0, "distinct_items_after": 0,
            "rows_item_name_changed": 0, "item_name_changes": [],
            "duplicate_rows": 0, "repeated_groups": 0, "duplicate_policy": self.duplicate_policy,
            "clean_rows": 0, "basket_lines": 0, "baskets": 0, "members": 0, "total_units": 0,
            "date_min": "", "date_max": "", "near_duplicate_names": [], "rows_rejected": 0,
        }
        df = raw[cols].copy()
        df.insert(0, "csv_line", range(2, len(df) + 2))  # line 1 of the file is the header
        df["item_original"] = df["itemDescription"].astype("string")
        rejected = []

        # 1. missing values (a blank cell counts as missing)
        for c in cols:
            df[c] = df[c].astype("string").str.strip()
            df.loc[df[c] == "", c] = pd.NA
        bad = df[cols].isna().any(axis=1)
        if bad.any():
            reason = []
            for _, row in df.loc[bad, cols].isna().iterrows():
                reason.append("missing value in " + ", ".join(c for c in cols if row[c]))
            rejected.append(self._reject(df, bad, reason))
            report["rows_missing_value"] = int(bad.sum())
            df = df[~bad]

        # 2. member number
        member = pd.to_numeric(df["Member_number"], errors="coerce")
        bad = member.isna() | (member % 1 != 0) | (member <= 0)
        if bad.any():
            rejected.append(self._reject(df, bad, "invalid member number"))
            report["rows_invalid_member"] = int(bad.sum())
        df, member = df[~bad], member[~bad].astype("int64")

        # 3. dates: first the ones that can't be read, then the ones outside the allowed range
        dates = pd.to_datetime(df["Date"], format=self.date_format, errors="coerce")
        bad = dates.isna()
        if bad.any():
            rejected.append(self._reject(df, bad, f"invalid date (expected {self.date_format})"))
            report["rows_invalid_date"] = int(bad.sum())
        df, member, dates = df[~bad], member[~bad], dates[~bad]

        bad = (dates < self.min_date) | (dates > self.max_date)
        if bad.any():
            rejected.append(self._reject(
                df, bad, f"date outside {self.min_date.date()}..{self.max_date.date()}"))
            report["rows_out_of_range_date"] = int(bad.sum())
        df, member, dates = df[~bad], member[~bad], dates[~bad]

        # 4. item names - spaces and case are fixed separately so each fix can be counted
        typed = df["item_original"].astype(str)
        spaces_fixed = {name: re.sub(r"\s+", " ", name.strip()) for name in typed.unique()}
        final_name = {name: normalise_item_name(name) for name in typed.unique()}
        items = typed.map(final_name)
        report["distinct_items_before"] = len(final_name)
        report["rows_item_whitespace_fixed"] = int((typed != typed.map(spaces_fixed)).sum())
        report["rows_item_case_fixed"] = int((typed.map(spaces_fixed) != items).sum())
        changed = typed[typed != items]
        report["rows_item_name_changed"] = len(changed)  # a row with both fixes is only counted once here
        report["item_name_changes"] = [[name, final_name[name], int(n)]
                                       for name, n in sorted(changed.value_counts().items())]
        report["distinct_items_after"] = int(items.nunique())
        report["near_duplicate_names"] = self._similar_names(sorted(items.unique()))

        # 5. repeated rows -> quantity
        frame = pd.DataFrame({"member_number": member.to_numpy(),
                              "txn_date": dates.to_numpy(),
                              "item_name": items.to_numpy()})
        key = ["member_number", "txn_date", "item_name"]
        report["duplicate_rows"] = int(frame.duplicated(key).sum())  # extra copies beyond the first
        report["repeated_groups"] = int(frame.duplicated(key, keep=False).sum() - report["duplicate_rows"])
        if self.duplicate_policy == "quantity":
            lines = frame.groupby(key, as_index=False, sort=True).size().rename(columns={"size": "quantity"})
        else:
            lines = frame.drop_duplicates(key).assign(quantity=1)

        # 6. basket id
        lines["basket_id"] = (lines["member_number"].astype(str) + "_"
                              + lines["txn_date"].dt.strftime("%Y%m%d"))
        lines = (lines[["basket_id", "member_number", "txn_date", "item_name", "quantity"]]
                 .sort_values(["txn_date", "member_number", "item_name"])
                 .reset_index(drop=True))

        report["clean_rows"] = len(frame)
        report["basket_lines"] = len(lines)
        report["baskets"] = int(lines["basket_id"].nunique())
        report["members"] = int(lines["member_number"].nunique())
        report["total_units"] = int(lines["quantity"].sum())
        if len(lines):
            report["date_min"] = str(lines["txn_date"].min().date())
            report["date_max"] = str(lines["txn_date"].max().date())
        report["rows_rejected"] = (report["rows_missing_value"] + report["rows_invalid_member"]
                                   + report["rows_invalid_date"] + report["rows_out_of_range_date"])
        self._check_counts(report, frame)

        if rejected:  
            rejected = pd.concat(rejected, ignore_index=True).sort_values("csv_line").reset_index(drop=True)
        else:
            rejected = pd.DataFrame(columns=["csv_line", *cols, "reason"])
        return lines, rejected, report

    @staticmethod
    def group_baskets(lines):
        """One row per basket instead of one row per item."""
        grouped = lines.groupby(["basket_id", "member_number", "txn_date"], sort=False)
        baskets = grouped.agg(distinct_items=("item_name", "nunique"),
                              units=("quantity", "sum"),
                              items=("item_name", lambda s: ", ".join(sorted(s)))).reset_index()
        return baskets.sort_values(["txn_date", "member_number"]).reset_index(drop=True)

    @staticmethod
    def summary_lines(report):
        """The cleaning report as lines of text for the screen."""
        r = report
        lines = [
            f"Rows loaded from CSV ................ {r['rows_loaded']:>7,}",
            f"Rows rejected (missing/invalid) ..... {r['rows_rejected']:>7,}"
            f"  (missing={r['rows_missing_value']}, member={r['rows_invalid_member']},"
            f" date={r['rows_invalid_date']}, out-of-range={r['rows_out_of_range_date']})",
            f"Item names with whitespace fixed .... {r['rows_item_whitespace_fixed']:>7,} rows",
            f"Item names with case fixed .......... {r['rows_item_case_fixed']:>7,} rows",
            f"Rows with a name fix (no overlap) ... {r.get('rows_item_name_changed', 0):>7,} rows",
            f"Distinct item names before -> after . {r['distinct_items_before']} -> {r['distinct_items_after']}",
            f"Repeated member-date-item rows ...... {r['duplicate_rows']:>7,}"
            f"  (extra copies in {r.get('repeated_groups', 0)} groups; policy: {r['duplicate_policy']})",
            f"Basket lines (unique member-date-item) {r['basket_lines']:>6,}",
            f"Sum of quantity (from repeats) ...... {r['total_units']:>7,}",
            f"Baskets (member + date) ............. {r['baskets']:>7,}",
            f"Members ............................. {r['members']:>7,}",
            f"Date range .......................... {r['date_min']} to {r['date_max']}",
        ]
        if r["near_duplicate_names"]:
            pairs = "; ".join(f"'{a}' ~ '{b}' ({score:.2f})" for a, b, score in r["near_duplicate_names"])
            lines.append(f"Near-duplicate names flagged ........ {pairs}")
        else:
            lines.append("Near-duplicate names flagged ........ none")
        return lines

    @staticmethod
    def _check_counts(report, frame):
        """Every row must be accounted for. A failure here means a bug in clean(), so stop
        rather than store wrong data."""
        expected_units = report["clean_rows"] - (report["duplicate_rows"] if report["duplicate_policy"] == "drop" else 0)
        checks = {
            "rows loaded = rows kept + rows rejected": report["rows_loaded"] == report["clean_rows"] + report["rows_rejected"],
            "sum of quantity = rows kept (minus dropped repeats)": report["total_units"] == expected_units,
            "basket lines = rows kept - repeated rows": report["basket_lines"] == report["clean_rows"] - report["duplicate_rows"],
            "baskets = distinct member + date pairs":
                report["baskets"] == len(frame[["member_number", "txn_date"]].drop_duplicates()),
        }
        failed = [name for name, ok in checks.items() if not ok]
        if failed:
            raise BasketError("Row counts do not add up: " + "; ".join(failed))

    @staticmethod
    def _reject(df, mask, reason):
        out = df.loc[mask, ["csv_line", *REQUIRED_COLUMNS]].copy()
        out["reason"] = reason
        return out

    def _similar_names(self, names):
        """Pairs of names so alike that one could be a typo of the other, e.g. 'frankfurter' / 'frankfuter'.

        Compares every pair, which is fine because it runs on distinct names (a few hundred), not rows."""
        flagged = []
        for a, b in itertools.combinations(names, 2):
            score = SequenceMatcher(None, a, b).ratio()
            if score >= self.fuzzy_threshold:
                flagged.append([a, b, round(score, 3)])
        return flagged
