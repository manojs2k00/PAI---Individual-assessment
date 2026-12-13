"""Tests for everything the user sees: exported files, charts and the command-line menu.

  ExportTests     CSV, Excel, matrix and dashboard files are written safely
                  (no Excel formula tricks, no HTML injection, no escaping the exports folder)
  AppOutputTests  the export, chart and dashboard workflows create real files
  MenuTests       the menu, run with typed-in answers: bad input is handled, and search,
                  add / delete, the SQL console, recommendations and logging all work;
                  then every option and sub-option, one menu per test

drive() below runs the menu with a list of answers, as if someone typed them, and returns
everything it printed.
"""
import gzip
import unittest

import pandas as pd
from openpyxl import load_workbook

from basket_system.app import Application
from basket_system.config import BasketError
from basket_system.database import DatabaseManager
from basket_system.exporter import ReportExporter
from basket_system.ui import UserInterface
from tests.helpers import TempDirMixin, make_app, make_config


def drive(app, answers):
    """Run the menu with these answers typed in; return everything it printed."""
    answers, printed = iter(answers), []

    def fake_input(prompt):
        printed.append(prompt)
        try:
            return next(answers)
        except StopIteration:
            raise EOFError from None

    UserInterface(app, fake_input, printed.append).run()
    return "\n".join(printed)


class ExportTests(TempDirMixin, unittest.TestCase):
    """ReportExporter on its own, writing into a temporary folder."""

    def setUp(self):
        super().setUp()
        self.reports = ReportExporter(self.tmp)

    def test_csv_neutralises_formula_injection(self):
        df = pd.DataFrame({"item": ["=HYPERLINK(\"http://evil\")", "+1+1", "@cmd", "-2+3", "milk"], "n": [1, 2, 3, 4, -5]})
        path = self.reports.to_csv(df, "inj")
        back = pd.read_csv(path)
        self.assertTrue(all(v.startswith("'") for v in back["item"][:4]))
        self.assertEqual(back["item"][4], "milk")
        self.assertEqual(back["n"][4], -5)  # real negative numbers are left alone

    def test_filename_sanitised(self):
        path = self.reports.to_csv(pd.DataFrame({"a": [1]}), "../../etc/passwd weird?.csv")
        self.assertEqual(path.parent, self.reports.exports_dir)

    def test_excel_sheets_and_header_style(self):
        path = self.reports.to_excel({"Top items": pd.DataFrame({"a": [1, 2]}),
                                      "Bad/Name:1": pd.DataFrame({"b": [3]})}, "rep")
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames, ["Top items", "Bad-Name-1"])
        self.assertTrue(wb["Top items"]["A1"].font.bold)

    def test_one_hot_matrix(self):
        app = make_app(self.tmp)
        path = self.reports.one_hot_matrix(app.algorithms.load_baskets())
        with gzip.open(path, "rt") as fh:
            m = pd.read_csv(fh)
        self.assertEqual(m.shape, (4, 1 + 4))
        self.assertEqual(int(m.drop(columns="transaction_id").to_numpy().sum()), 9)
        app.close()

    def test_dashboard_escapes_html_and_makes_no_external_requests(self):
        evil = pd.DataFrame({"item": ["<script>alert(1)</script>"]})
        path = self.reports.dashboard_html("T <b>", {"k": "<i>"}, [("H", evil, None, "cap <x>")])
        html_text = path.read_text()
        self.assertNotIn("<script>alert", html_text)
        self.assertNotIn("src=\"http", html_text)
        self.assertIn("&lt;script&gt;", html_text)


class AppTest(TempDirMixin, unittest.TestCase):
    """Shared set-up: self.app is a full Application with the toy data loaded, closed after each test."""

    def setUp(self):
        super().setUp()
        self.app = make_app(self.tmp)

    def tearDown(self):
        self.app.close()
        super().tearDown()


class AppOutputTests(AppTest):
    """The Application's export, chart and dashboard workflows."""

    def test_cleaned_dataset_export_and_database_export(self):
        files = self.app.export_cleaned_dataset()
        self.assertEqual(len(pd.read_csv(files["cleaned_lines"])), 9)
        self.assertEqual(len(pd.read_csv(files["rejected_rows"])), 0)
        self.assertEqual(len(pd.read_csv(self.app.export_database_records())), 9)

    def test_all_charts_and_dashboard_are_created(self):
        charts = self.app.generate_all_charts()
        self.assertEqual(len(charts), 8)
        for c in charts:
            self.assertGreater(c.stat().st_size, 5_000, c.name)
        self.assertTrue(self.app.build_dashboard().exists())

    def test_not_ready_without_data(self):
        self.app.db.reset_schema()
        with self.assertRaisesRegex(BasketError, "No data in the database yet"):
            self.app.ensure_ready()


class MenuTests(AppTest):
    """The command-line menu, driven by drive() with scripted answers."""

    def test_exit_and_status_line(self):
        out = drive(self.app, ["0"])
        self.assertIn("4 baskets | 3 members | 4 items", out)
        self.assertIn("Goodbye", out)

    def test_invalid_menu_input_reprompts_instead_of_crashing(self):
        out = drive(self.app, ["abc", "99", "-1", "0"])
        self.assertEqual(out.count("Option must be"), 3)  # one friendly message per bad answer
        self.assertIn("Goodbye", out)

    def test_eof_ends_session_cleanly(self):
        self.assertIn("Session ended", drive(self.app, ["2"]))

    def test_search_filter_flow_with_bad_then_good_input(self):
        out = drive(self.app, ["4", "2,9", "butter", "twenty", "2015", "0"])
        self.assertIn("Year must be a whole number", out)
        self.assertIn("2 matching baskets", out)
        self.assertEqual(self.app.repository.count_baskets(), 4)  # searching never changes the data

    def test_filter_result_can_be_exported(self):
        out = drive(self.app, ["4", "1", "1", "10", "1", "0", "0"])
        self.assertIn("2 matching baskets", out)
        files = list((self.tmp / "out" / "exports").glob("filtered_baskets_*.csv"))
        self.assertEqual(len(files), 1)
        exported = pd.read_csv(files[0])
        self.assertEqual(len(exported), 2)
        self.assertEqual(set(exported["filters_used"]), {"member_id=1"})  # the export says which filters made it

    def test_crud_add_then_show_then_delete(self):
        out = drive(self.app, ["5", "2", "77", "2016-05-01", "tea", "2", "", "1", "77", "2016-05-01",
                               "8", "77", "2016-05-01", "y", "0", "0"])
        self.assertIn("Created.", out)
        self.assertIn("Deleted.", out)
        self.assertEqual(self.app.repository.count_baskets(), 4)

    def test_crud_missing_basket_gives_friendly_message(self):
        out = drive(self.app, ["5", "1", "1", "2020-01-01", "0", "0"])
        self.assertIn("has no basket on 2020-01-01", out)

    def test_sql_console_runs_select_and_refuses_delete(self):
        out = drive(self.app, ["6", "SELECT COUNT(*) AS n FROM items", "6", "DELETE FROM items", "0"])
        self.assertIn("n", out)
        self.assertIn("Query rejected", out)
        self.assertEqual(self.app.db.table_counts()["items"], 4)

    def test_algorithm_menu_recommend(self):
        out = drive(self.app, ["8", "2", "milk", "", "0", "0"])
        self.assertIn("Recommendations for 'milk'", out)
        self.assertIn("bread", out)

    def test_actions_are_logged(self):
        drive(self.app, ["4", "1", "1", "0"])
        log = "\n".join(self.app.logger.recent_activity(50))
        self.assertIn("filter_baskets", log)
        self.assertIn("load_dataset", log)

    # Every sub-option, one menu at a time

    def test_view_records_cleaning_report_and_activity_log(self):
        # 9 lines at 5 per page = 2 pages; a blank answer is re-asked, 'n' on the last page stays put
        out = drive(self.app, ["2", "", "n", "n", "p", "q", "3", "11", "0"])
        self.assertIn("A value is required", out)
        self.assertEqual(out.count("page 2 of 2"), 2)
        self.assertEqual(out.count("page 1 of 2"), 2)
        self.assertIn("kept as quantity > 1", out)
        self.assertIn("RECENT ACTIVITY", out)

    def test_cleaning_report_with_drop_policy(self):
        app = make_app(self.tmp, duplicate_policy="drop")
        self.assertIn("dropped (each kept once)", drive(app, ["3", "0"]))
        app.close()

    def test_empty_database_and_search_with_no_matches(self):
        self.assertIn("0 matching baskets", drive(self.app, ["4", "1", "999", "0"]))
        self.app.db.reset_schema()
        out = drive(self.app, ["0"])
        self.assertIn("The database is empty", out)
        self.assertIn("database empty", out)

    def test_load_from_menu_then_charts_sql_example_and_bad_picks(self):
        app = Application(make_config(self.tmp), db=DatabaseManager(":memory:"))  # nothing loaded yet
        out = drive(app, ["3", "1", "3", "6", "1", "4", "x", "0,99", "1", "1", "9", "0"])
        self.assertIn("No cleaning report in this session", out)  # option 3 before option 1
        self.assertIn("Done. Cleaning summary", out)
        self.assertIn("DATA-CLEANING REPORT", out)
        self.assertIn("-- Row count of every table", out)  # example query 1, picked by number
        self.assertIn("Enter numbers separated by commas", out)
        self.assertIn("Choose numbers between 1 and 11", out)
        self.assertIn("2 matching baskets", out)
        self.assertEqual(out.count("  saved "), 8)  # all 8 charts
        app.close()

    def test_every_crud_option(self):
        out = drive(self.app, [
            "5", "2", "77", "2016-05-01", "tea", "2", "",     # add a basket
            "3", "77", "2016-05-01", "milk", "1",             # add an item
            "4", "77", "2016-05-01", "2016-05-02",            # change its date
            "5", "77", "2016-05-02", "tea", "4",              # change a quantity
            "6", "tea", "green tea",                          # rename an item
            "7", "77", "2016-05-02", "milk",                  # remove one item
            "7", "77", "2016-05-02", "green tea",             # remove the last item
            "2", "77", "2016-06-01", "eggs", "1", "",         # add another basket
            "9", "77", "n", "9", "77", "y",                   # delete the member: cancel, then yes
            "8", "1", "2015-01-01", "n",                      # delete a basket: cancel
            "0", "0"])
        self.assertEqual(out.count("Created."), 2)
        self.assertIn("2016-05-02", out)
        self.assertIn("Renamed 'tea' to 'green tea'", out)
        self.assertIn("Item removed.", out)
        self.assertIn("the basket is now empty, so it was deleted too", out)
        self.assertEqual(out.count("Cancelled."), 2)
        self.assertIn("Deleted member 77 and 1 basket(s)", out)
        self.assertNotIn("  ! ", out)
        counts = self.app.db.table_counts()  # back to the toy data, plus the renamed item
        self.assertEqual((counts["members"], counts["transactions"], counts["basket_items"]), (3, 4, 9))

    def test_every_analytics_report(self):
        out = drive(self.app, ["7", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "milk", "12", "0", "0"])
        for title in ["OVERVIEW", "Top items", "Least frequent items", "Most active members", "Monthly activity",
                      "Weekday activity", "Basket sizes", "Repeat-purchase rate", "Days between",
                      "Top item pairs", "Customers who bought 'milk' also bought", "Member features"]:
            self.assertIn(title, out)
        self.assertNotIn("  ! ", out)

    def test_every_algorithm_option(self):
        out = drive(self.app, ["8", "1", "2", "milk", "lift", "3", "milk, bread", "4",
                               "5", "eggs", "butter", "", "5", "eggs", "butter", "5",
                               "6", "milk", "", "7", "8", "9", "10", "0", "0"])
        for text in ["Top 3 items", "ranked by lift", "Suggested additions", "Hub items",
                     "eggs -> bread -> butter   (2 hops)", "No path at this link strength",
                     "Items within 2 strong links of 'milk'", "Connected components",
                     "0 of 4 pairs are significant", "smallest possible p-value",  # only 20 shuffles in tests
                     "Hit rate @k", "Top-10 selection time"]:
            self.assertIn(text, out)
        self.assertNotIn("  ! ", out)

    def test_every_export_option(self):
        out = drive(self.app, ["10", "1", "2", "3", "4", "5", "6", "7", "0", "0"])
        self.assertIn("Run a search (option 4 on the main menu)", out)  # nothing searched yet
        saved = {p.name for p in (self.tmp / "out" / "exports").iterdir()}
        for name in ["basket_analytics_report.xlsx", "dashboard.html", "cleaned_basket_lines.csv",
                     "database_basket_lines.csv", "member_features.csv", "basket_item_matrix.csv.gz"]:
            self.assertIn(name, saved)


if __name__ == "__main__":
    unittest.main()
