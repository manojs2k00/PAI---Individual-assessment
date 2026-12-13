# Supermarket Basket Data Management and AI-Ready Analytics System

This is a Python program for the supermarket basket dataset. It reads the CSV file, checks and cleans the data,
and saves it in a SQLite database. After that you can search and filter baskets, add, change or delete records,
look at statistics, draw eight charts and export reports.

It also has two data structures, each with its own algorithms:

- a **co-occurrence graph**: every item is a node, and two items are linked if they were bought in the same
  basket. The weight of a link is the number of baskets that have both items.
- a **top-k min-heap**: it reads through a list and only keeps the k largest values, so it never grows bigger than k.

The dataset is `data/Supermarket_dataset_PAI.csv`. It has 38,765 rows and three columns: `Member_number`, `Date`
and `itemDescription`. There are no prices in it, so the program looks at shopping behaviour (baskets, members,
dates, items and which items go together). It does not look at money.

## 1. Installing

You need Python 3.10 or newer, and SQLite 3.31 or newer (older SQLite versions don't support the generated column
the database uses).

I made the submitted outputs on a Mac (arm64) with Python 3.14.10, pandas 3.1.1, numpy 2.5.5, matplotlib 3.11.2,
NetworkX 3.7, openpyxl 3.1.5 and SQLite 3.50.4. You don't need to note these down: every demo run saves the exact
versions, platform, seeds and settings it used in `outputs/exports/summary.json`, under the key `environment`.

`sqlite3`, `logging`, `configparser` and `unittest` come with Python, so there is nothing to install for those.

```bash
git clone https://github.com/manojs2k00/PAI---Individual-assessment.git
cd PAI---Individual-assessment/supermarket_basket_system
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

If you have the submitted zip instead of the GitHub copy, skip the `git clone` line and start with
`cd supermarket_basket_system`.

## 2. Running it

| Command | What it does |
|---|---|
| `python main.py` | Opens the menu. Choose option 1 first to load the data. |
| `python main.py demo` | Runs everything without the menu and rebuilds every file in `outputs/`. Takes about 25 s. |
| `python main.py --config other.ini` | Runs with a different settings file. |
| `python -m unittest discover -s tests -t .` | Runs the 131 unit and integration tests (about 15 s). |
| `python -m pytest` | Runs the same tests with pytest, if you have it installed. |
| `python scripts/make_screenshots.py` | Redraws the terminal screenshots in `docs/screenshots/`. |
| `python scripts/make_diagrams.py` | Redraws the architecture and database diagrams in `docs/diagrams/`. |

To get the submitted results again from scratch: delete (or move) the `outputs/` folder, run `python main.py demo`,
then run the tests. You don't have to edit anything by hand. The CSV in `data/` is only ever read, never changed.

The random parts (the shuffle tests and the hold-out split) use `random_seed` from `config.ini`, so a second run
gives the same numbers. If you want to check that a result isn't just luck, change the seed and run it again.
The only numbers that change between runs and between computers are the timings.

### Main menu

```
  1  Load / refresh dataset (CSV -> clean -> SQLite)
  2  View cleaned records (paged)
  3  Data-cleaning report
  4  Search & filter baskets
  5  Add / update / delete records (CRUD)
  6  SQL console (read-only) and example queries
  7  Statistics and analytics
  8  Algorithms: co-occurrence graph and top-k heap
  9  Visualisations (charts)
 10  Export (CSV / Excel / dashboard)
 11  Activity log
  0  Exit
```

Option 4 has 11 search filters, and you can use as many of them together as you like.

## 3. What's in the folder

```
main.py                      starts the program (menu or demo)
config.ini                   settings: file paths, cleaning rules, seeds, number of shuffles, algorithm settings
basket_system/
  config.py        AppConfig, BasketError   reads config.ini, the one error class, input checks
  loader.py        DataLoader           reads the CSV and checks the needed columns are there
  cleaner.py       DataCleaner          cleans the rows, tidies item names, makes basket ids, cleaning report
  schema.sql                            tables, keys, rules, indexes and views
  database.py      DatabaseManager      connection, transactions, creating the tables, bulk loading
  repository.py    BasketRepository     add / update / delete, 11 filters, read-only SQL console, example queries
  analytics.py     BasketAnalytics      statistics using SQL and pandas, the AI-ready feature table
  algorithms.py    CoOccurrenceGraph, TopKHeap, AlgorithmService
                                        the two data structures, plus recommendations, BFS, connected
                                        components, the shuffle (null model) test and the hold-out test
  visualisation.py VisualisationService draws the eight charts
  exporter.py      ReportExporter       CSV, Excel, JSON, one-hot matrix and the HTML dashboard
  logger.py        ActivityLogger       writes the activity log (actions and errors)
  app.py           Application          creates all the parts and runs the main jobs
  ui.py            UserInterface        the menu (input and output can be swapped, so tests can drive it)
  demo.py                               rebuilds everything in outputs/
scripts/                     make_screenshots.py and make_diagrams.py
tests/                       131 tests (unittest; pytest works too)
data/                        the CSV we were given
outputs/                     everything the program produces (see below)
docs/screenshots/            screenshots of the program running
docs/diagrams/               architecture diagram and database (ER) diagram
docs/report_figures/         extra figures used in the report
```

The code only depends in one direction:
`ui -> app -> (loader, cleaner, repository, analytics, algorithms, visualisation, exporter, logger) -> database`.
Nothing imports the menu code, and the database code never imports the analytics code.

There are 15 classes in 13 modules, and each class has one job: loading, cleaning, managing the database,
running SQL queries, analytics, algorithms, charts, exporting, logging or talking to the user.

## 4. Outputs

Everything below is in `outputs/` unless the path says otherwise.

| What | Where |
|---|---|
| Python code | `basket_system/`, `main.py` |
| Database file | `outputs/supermarket_basket.db` |
| SQL schema | `outputs/sql/schema.sql` (a copy of `basket_system/schema.sql`) |
| Cleaned data | `outputs/exports/cleaned_basket_lines.csv`, `cleaned_baskets.csv`, `database_basket_lines.csv` |
| Rejected rows and the cleaning report | `outputs/exports/rejected_rows.csv`, `cleaning_report.json` |
| Item names before and after cleaning | `outputs/exports/item_name_changes.csv` |
| All the main numbers, versions and seeds | `outputs/exports/summary.json` |
| Example SQL queries and their results | `outputs/sql/example_queries.sql`, `outputs/example_queries_output.md` |
| CRUD demo (add, update, delete) | `outputs/crud_demo_log.md` |
| The 8 charts | `outputs/charts/*.png` |
| Excel report and HTML dashboard | `outputs/exports/basket_analytics_report.xlsx`, `dashboard.html` |
| Evidence for the data structures and algorithms | `outputs/algorithm_evidence.md`, `outputs/exports/pair_significance.csv` |
| AI-ready tables | `outputs/exports/member_features.csv`, `basket_item_matrix.csv.gz` |
| Screenshots | `docs/screenshots/*.png` |
| Architecture and ER diagrams | `docs/diagrams/architecture.png`, `er_diagram.png` |
| Activity log | `outputs/logs/activity.log` |

### Extra features and where to find them

| Feature | Where to see it |
|---|---|
| Export search results to CSV | Search with menu 4, then go to menu 10 and choose option 1. A `filters_used` column shows which filters you used. |
| Export reports to CSV, Excel or HTML | Menu 10, or run `python main.py demo` and look in `outputs/exports/` |
| Activity log | Menu 11, or open `outputs/logs/activity.log` |
| Safe handling of bad input | Anywhere in the menu, type letters, numbers that are out of range, or dates that don't exist. The menu asks again instead of crashing. |
| Add, update and delete records | Menu 5. `outputs/crud_demo_log.md` shows every operation, and every case that was rejected. |
| Settings file | `config.ini`. Add `--config other.ini` to use a different one. |
| Unit tests | `python -m unittest discover -s tests -t .` |

## 5. Design choices and why I made them

### Basket id

A basket is all the rows that have the same member and the same date. Its id is `basket_ref = <member>_<YYYYMMDD>`.
In the database `basket_ref` is a generated column. SQLite works it out from `member_id` and `txn_date` by itself,
so it can never get out of step with them.

One assumption here: if a member shopped twice on the same day, that counts as one basket. The data has no
times, so there is no way to split the two visits.

### Repeated rows are kept as a quantity

Some rows appear more than once (same member, same date, same item). I keep them and count them in a `quantity`
column. This is an assumption. The CSV has no quantity column, so `quantity` is just the number of times that
member + date + item row appears.

Three checks suggest these are real repeat purchases and not typing mistakes:

1. When all rows are shuffled between baskets 500 times, there are 805.5 repeats on average (SD 27.2).
   The real data has 759, which is close to that.
2. How often an item is repeated goes along with how often it is bought (correlation 0.92).
   Entry mistakes would not follow popularity like that.
3. No raw basket has fewer than two rows.

The code is `AlgorithmService.duplicate_row_check` and the results are in `outputs/algorithm_evidence.md`.
If you would rather treat repeats as errors, set `duplicate_policy = drop` in `config.ini`.

The cleaner also checks that no row gets lost on the way:

- 38,765 rows loaded = 38,765 kept + 0 rejected
- the total of `quantity` = 38,765
- 38,006 basket lines = 38,765 rows - 759 repeats
- 14,963 baskets = the number of different member + date pairs

If any of these doesn't add up, the program stops with an error.

### Item names

Item names have spaces trimmed from the ends, double spaces inside turned into single ones, and everything made
lower case. 440 rows had extra spaces and 383 had capital letters. No row had both, so 823 rows changed in total.
The same function cleans the CSV and whatever the user types in, so searches always match. Every change is listed
in `item_name_changes.csv`.

Names that look alike are only flagged for review. They are never merged automatically. With the setting in
`config.ini` (`fuzzy_name_threshold = 0.90`) nothing is flagged. If you lower it to 0.80, 10 pairs get flagged,
and every one of them is two different products, for example "bottled beer" and "bottled water".

### Database design

The tables link like this: `members 1-* transactions 1-* basket_items *-1 items`. In plain words, a member has many
baskets (transactions), a basket has many lines, and each line points to one item.

- `UNIQUE(member_id, txn_date)` makes sure a member can only have one basket per day. It also works as the index
  for searching by member.
- `idx_transactions_date` makes date searches fast.
- `idx_basket_items_item (item_id, transaction_id)` makes item searches fast. It is a covering index, so SQLite can
  answer from the index alone.

Foreign keys are switched on for every connection (`PRAGMA foreign_keys=ON`), which means:

- deleting a basket also deletes its lines,
- deleting a member also deletes their baskets,
- an item can't be deleted while any basket still uses it (`RESTRICT`).

### Security

- Values always go into SQL as bound parameters. They are never stuck into the SQL text.
- SQL typed into the console goes through a SQLite authorizer that only allows `SELECT` (plus `PRAGMA query_only`).
  `DELETE`, `DROP`, `ATTACH`, `PRAGMA` and tricks with several statements at once are all refused.
- In CSV and Excel exports, text starting with `=`, `+`, `-` or `@` is made safe, so Excel won't run it as a formula.
- File names for exports are cleaned before saving.
- The HTML dashboard escapes all text and doesn't load anything from the internet.

### Checking the statistics properly

Baskets here are small and their sizes are fixed, so raw lift gives the wrong idea. Even items that have nothing
to do with each other score below 1. For example, the top pairs with whole milk have a raw lift of about 0.77.

So `AlgorithmService.association_significance` runs a shuffle test instead. It shuffles the (basket, distinct item)
entries 20,000 times. Each basket keeps its size, and each item stays in the same number of baskets. Each of the
412 frequent pairs then gets a one-sided p-value from the shuffles:

```
p = (1 + number of shuffles that reached the real count) / (1 + number of shuffles)
```

After a Bonferroni correction (p < 0.05 / 412 = 0.000121), only one pair passes: curd + sausage. When the test is
run again with 40,000 shuffles and seeds 1 to 3, curd + sausage passes every time, but a second pair sometimes
passes too. So the pair results are best seen as a first look (exploratory), not a firm finding.

`obs_to_expected` is the observed count divided by the count you would expect by chance. It is not the same as
lift in association rules, where `lift = P(A and B) / (P(A) P(B))` and `confidence(A -> B) = P(A and B) / P(A)`.

`evaluate_recommenders` checks how well the recommenders guess items in later baskets. It splits the baskets by
date: 11,960 training baskets before 27 July 2015 and 2,964 test baskets from that date on. 39 later baskets with
only one item are left out. In each test basket it hides one item and sees whether each method can guess it. The
graph methods are compared with two simple baselines (the most popular items, and random picks), including a
paired comparison on the same baskets.

### BFS

`shortest_path` finds the route with the fewest links, using only links between items bought together at least
N times. It does not look for the strongest chain. The weight is only used to decide which links count.

## 6. Testing

- `tests/` has 131 tests. They cover:
  - loading the CSV, and the cleaner (good and bad data, both duplicate settings, checking every row is counted)
  - the database: table rules, foreign keys, undoing a failed write, every CRUD action and its error case, and
    changes still being there after closing and reopening
  - the 11 filters on their own, together, and at the start and end of a date range
  - SQL injection attempts, and attempts to get past the read-only console
  - analytics worked out by hand on a 10-row test file
  - the heap against `sorted()` and `heapq.nlargest` (ties, k bigger than the list, an empty list)
  - the graph against SQL pair counts and NetworkX (no item linked to itself, the same weight both ways)
  - BFS fewest links against strongest links
  - the shuffle test against a probability worked out by hand
  - the hold-out split adding up
  - the exporters, and scripted menu sessions
- `tests/test_integration_real_data.py` works out the main numbers again separately with pandas: 14,963 baskets,
  3,898 members, 167 items, 38,765 records, the item counts and 6,260 graph edges.
- Every number in the report comes from `outputs/exports/summary.json`, which `python main.py demo` writes.

## 7. Known limitations

- The data has no prices, times or stores, and no quantities apart from repeated rows. So there is no revenue
  analysis and nothing about time of day.
- The recommender test hides one random item in each test basket. The results come from one seeded split, not
  from cross-validation.
- The pair test is one-sided (it only asks if a pair turns up more often than chance), and Bonferroni is strict.
  Pairs close to the cut-off can pass or fail depending on the seed.
- The menu is for one person at a time, and SQLite only lets one write happen at a time. The graph is rebuilt
  from scratch after every edit, which is quick here (about 0.04 s).
- It has only been tested on one platform, with the library versions listed above.
