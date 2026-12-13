# Test Coverage Report: Supermarket Basket System

**Date:** 12 December 2026
**Commands** (run from inside `supermarket_basket_system/`):

```
python -m coverage run --branch -m unittest discover -s tests -t .
python -m coverage report --include="basket_system/*"
python -m coverage html --include="basket_system/*" -d ../coverage_report
```

**Tools:** Coverage.py 7.18.0, Python 3.14.10, macOS

## Result

131 tests run, 131 passed, 0 failed.

| Measure | Covered | Total | Coverage |
|---|---:|---:|---:|
| Statements | 1,842 | 1,873 | **98.3%** |
| Branches | 396 | 430 | **92.1%** |
| Combined (what `coverage report` prints) | | | **97.2%** |

## Coverage by file

| File | Statements | Missed | Branches | Partly covered | Coverage |
|---|---:|---:|---:|---:|---:|
| `__init__.py` | 1 | 0 | 0 | 0 | 100% |
| `algorithms.py` | 376 | 4 | 134 | 6 | 98% |
| `analytics.py` | 99 | 4 | 16 | 7 | 90% |
| `app.py` | 83 | 1 | 8 | 2 | 97% |
| `cleaner.py` | 118 | 3 | 28 | 3 | 96% |
| `config.py` | 74 | 1 | 16 | 1 | 98% |
| `database.py` | 75 | 0 | 8 | 0 | 100% |
| `demo.py` | 154 | 4 | 16 | 2 | 96% |
| `exporter.py` | 86 | 0 | 24 | 1 | 99% |
| `loader.py` | 23 | 2 | 6 | 0 | 93% |
| `logger.py` | 28 | 1 | 2 | 1 | 93% |
| `repository.py` | 187 | 4 | 60 | 4 | 97% |
| `ui.py` | 394 | 6 | 86 | 5 | 98% |
| `visualisation.py` | 175 | 1 | 26 | 2 | 99% |
| **Total** | **1,873** | **31** | **430** | **34** | **97%** |

Open `index.html` in this folder to see the missed lines highlighted in each file.
`main.py` (the start-up script) is outside the package, so it is not measured.
