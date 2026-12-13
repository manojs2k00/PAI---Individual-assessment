"""Tests for the first step: reading the CSV and cleaning it.

  LoadCsvTests       the CSV is read correctly; a missing file, missing column or empty file
                     gives a clear error instead of a crash
  CleanerTests       bad rows are rejected with a reason, item names are tidied, repeated rows
                     become a quantity, and every row is accounted for
  InputHelperTests   values the user types (item names, member numbers, dates, numbers) are checked
  ConfigAndLogTests  settings come from config.ini, and actions and errors go into the log

Most tests use the 10-row toy dataset in helpers.py, where every answer was worked out by hand.
"""
import unittest

import pandas as pd

from basket_system.app import Application
from basket_system.cleaner import DataCleaner
from basket_system.config import (AppConfig, BasketError, normalise_item_name, parse_date, parse_int,
                                  parse_item_name, parse_member_id)
from basket_system.database import DatabaseManager
from basket_system.loader import DataLoader
from tests.helpers import TempDirMixin, make_config, raw_frame


class LoadCsvTests(TempDirMixin, unittest.TestCase):
    """Reading the CSV file (DataLoader)."""

    def test_loads_all_rows_as_text(self):
        path = self.tmp / "a.csv"
        raw_frame().to_csv(path, index=False)
        df = DataLoader().load_csv(path)
        self.assertEqual(len(df), 10)
        self.assertEqual(list(df.columns), ["Member_number", "Date", "itemDescription"])

    def test_missing_file(self):
        with self.assertRaises(BasketError):
            DataLoader().load_csv(self.tmp / "nope.csv")

    def test_missing_column_is_named_in_error(self):
        path = self.tmp / "b.csv"
        pd.DataFrame({"Member_number": [1], "Date": ["01-01-2015"]}).to_csv(path, index=False)
        with self.assertRaisesRegex(BasketError, "itemDescription"):
            DataLoader().load_csv(path)

    def test_header_case_and_whitespace_tolerated(self):
        path = self.tmp / "c.csv"
        pd.DataFrame({" member_number ": [1], "DATE": ["01-01-2015"], "ITEMDESCRIPTION": ["milk"]}).to_csv(path, index=False)
        self.assertEqual(list(DataLoader().load_csv(path).columns), ["Member_number", "Date", "itemDescription"])

    def test_empty_files(self):
        (self.tmp / "e.csv").write_text("")
        with self.assertRaises(BasketError):
            DataLoader().load_csv(self.tmp / "e.csv")
        (self.tmp / "h.csv").write_text("Member_number,Date,itemDescription\n")
        with self.assertRaises(BasketError):
            DataLoader().load_csv(self.tmp / "h.csv")


class CleanerTests(unittest.TestCase):
    """Cleaning the raw rows into basket lines (DataCleaner)."""

    def test_counts_and_basket_identifier(self):
        lines, _, report = DataCleaner().clean(raw_frame())
        self.assertEqual((report["rows_loaded"], report["basket_lines"], report["baskets"], report["members"]),
                         (10, 9, 4, 3))
        self.assertEqual(report["total_units"], 10)  # nothing lost: repeats become quantity
        self.assertEqual(report["duplicate_rows"], 1)
        self.assertIn("1_20150110", set(lines["basket_id"]))

    def test_repeats_become_quantity(self):
        lines, _, _ = DataCleaner().clean(raw_frame())
        row = lines[(lines.basket_id == "1_20150110") & (lines.item_name == "milk")]
        self.assertEqual(int(row["quantity"].iloc[0]), 2)

    def test_drop_policy_keeps_single_unit(self):
        _, _, report = DataCleaner(duplicate_policy="drop").clean(raw_frame())
        self.assertEqual(report["total_units"], 9)

    def test_every_row_is_accounted_for(self):
        _, _, r = DataCleaner().clean(raw_frame())
        self.assertEqual(r["rows_loaded"], r["clean_rows"] + r["rows_rejected"])
        self.assertEqual(r["total_units"], r["clean_rows"])           # quantity keeps every row
        self.assertEqual(r["basket_lines"], r["clean_rows"] - r["duplicate_rows"])
        self.assertEqual(r["repeated_groups"], 1)                     # milk twice in basket 1_20150110

    def test_name_changes_are_recorded_for_audit(self):
        _, _, r = DataCleaner().clean(raw_frame())
        self.assertEqual(r["item_name_changes"], [["Milk ", "milk", 1]])
        self.assertEqual(r["rows_item_name_changed"], 1)  # spaces and capital fixed in one row, counted once

    def test_item_standardisation_is_counted(self):
        raw = raw_frame([(1, "01-01-2015", " Cream  Cheese "), (1, "01-01-2015", "cream cheese")])
        _, _, report = DataCleaner().clean(raw)
        self.assertEqual(report["distinct_items_before"], 2)
        self.assertEqual(report["distinct_items_after"], 1)
        self.assertEqual(report["rows_item_whitespace_fixed"], 1)
        self.assertEqual(report["rows_item_case_fixed"], 1)

    def test_invalid_rows_are_rejected_with_reasons(self):
        raw = raw_frame([(1, "01-01-2015", "milk"), (2, "31-02-2015", "milk"), ("abc", "01-01-2015", "milk"),
                         (-4, "01-01-2015", "milk"), (5, "01-01-1990", "milk"), (6, "01-01-2015", "  "),
                         (1.5, "01-01-2015", "milk")])
        lines, rejected, report = DataCleaner().clean(raw)
        self.assertEqual(len(lines), 1)
        self.assertEqual(report["rows_rejected"], 6)
        reasons = " | ".join(rejected["reason"])
        for expected in ("invalid date", "invalid member", "outside", "missing value in itemDescription"):
            self.assertIn(expected, reasons)
        self.assertEqual(len(rejected), report["rows_rejected"])  # every dropped row is accounted for

    def test_missing_values_rejected(self):
        raw = raw_frame()
        raw.loc[0, "Date"] = None
        _, _, report = DataCleaner().clean(raw)
        self.assertEqual(report["rows_missing_value"], 1)

    def test_group_baskets(self):
        lines, _, _ = DataCleaner().clean(raw_frame())
        baskets = DataCleaner.group_baskets(lines)
        self.assertEqual(sorted(baskets["distinct_items"]), [2, 2, 2, 3])
        self.assertEqual(int(baskets["units"].sum()), 10)

    def test_near_duplicates_are_flagged_not_merged(self):
        raw = raw_frame([(1, "01-01-2015", "frankfurter"), (1, "01-01-2015", "frankfuter")])
        _, _, report = DataCleaner().clean(raw)
        self.assertEqual(report["distinct_items_after"], 2)
        self.assertEqual(len(report["near_duplicate_names"]), 1)

    def test_summary_lines(self):
        _, _, report = DataCleaner().clean(raw_frame())
        text = "\n".join(DataCleaner.summary_lines(report))
        self.assertIn("Baskets (member + date) .............       4", text)
        self.assertIn("Near-duplicate names flagged ........ none", text)

    def test_bad_policy(self):
        with self.assertRaises(BasketError):
            DataCleaner(duplicate_policy="merge")


class InputHelperTests(unittest.TestCase):
    """Checking values typed by the user (the parse_* helpers in config.py)."""

    def test_item_name(self):
        self.assertEqual(normalise_item_name("  Whole   MILK "), "whole milk")
        self.assertEqual(normalise_item_name("UHT-Milk"), "uht-milk")         # punctuation kept
        self.assertEqual(normalise_item_name("fruit/vegetable JUICE"), "fruit/vegetable juice")
        self.assertNotEqual(normalise_item_name("bottled beer"), normalise_item_name("bottled water"))
        for blank in ("", "   "):
            with self.assertRaises(BasketError):
                parse_item_name(blank)

    def test_member(self):
        self.assertEqual(parse_member_id(" 1808 "), 1808)
        for bad in ("abc", "0", "-3", "", None, "1.5"):
            with self.assertRaises(BasketError):
                parse_member_id(bad)

    def test_date_formats(self):
        for text in ("2015-07-21", "21-07-2015", "21/07/2015"):
            self.assertEqual(str(parse_date(text)), "2015-07-21")
        for bad in ("2015-02-30", "yesterday", "", "32-01-2015"):
            with self.assertRaises(BasketError):
                parse_date(bad)

    def test_int_bounds(self):
        self.assertEqual(parse_int("5", "x", 1, 10), 5)
        for bad in ("0", "11", "five"):
            with self.assertRaises(BasketError):
                parse_int(bad, "x", 1, 10)


class ConfigAndLogTests(TempDirMixin, unittest.TestCase):
    """Reading config.ini, and writing to the activity log."""

    def test_defaults_and_percent_in_date_format(self):
        cfg = AppConfig.load()
        self.assertEqual(cfg.date_format, "%d-%m-%Y")
        self.assertEqual(cfg.duplicate_policy, "quantity")
        self.assertTrue(cfg.csv_path.is_absolute())

    def test_invalid_policy_rejected(self):
        ini = self.tmp / "c.ini"
        ini.write_text("[cleaning]\nduplicate_policy = merge\n")
        cfg = AppConfig.load(ini)
        cfg.log_file = self.tmp / "a.log"
        with self.assertRaises(BasketError):
            Application(cfg, db=DatabaseManager(":memory:"))

    def test_missing_ini_falls_back_to_defaults(self):
        self.assertEqual(AppConfig.load(self.tmp / "none.ini").top_k, 10)

    def test_log_records_actions_and_errors(self):
        app = Application(make_config(self.tmp, log_file=self.tmp / "logs" / "a.log"),
                          db=DatabaseManager(":memory:"))
        app.logger.log("load", rows=5)
        app.logger.log_error("input", "bad date")
        lines = app.logger.recent_activity(5)
        app.close()
        self.assertEqual(len(lines), 2)
        self.assertIn("load rows=5", lines[0])
        self.assertIn("ERROR", lines[1])


if __name__ == "__main__":
    unittest.main()
