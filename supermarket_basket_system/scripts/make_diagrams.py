"""Draws the two diagrams used in the report into docs/diagrams/.

    python scripts/make_diagrams.py

  architecture()   architecture.png - how the classes fit together
  er()             er_diagram.png   - the four database tables and how they link
  box(), arrow()   small drawing helpers used by both
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw straight to files, no window needed
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "diagrams"
TEAL, AMBER, SLATE, INK, PALE, PALE2 = "#1f7a8c", "#e9a23b", "#6b7280", "#1f2937", "#e6f2f4", "#fdf3e1"


def box(ax, x, y, w, h, text, fc=PALE, ec=TEAL, fs=9, bold=False, color=INK):
    """A rounded box with centred text. fc = fill colour, ec = edge colour, fs = font size."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=1.4))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.35)


def arrow(ax, x1, y1, x2, y2, label="", color=SLATE):
    """An arrow from (x1, y1) to (x2, y2), with an optional label beside it."""
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3))
    if label:
        ax.text((x1 + x2) / 2 + 0.08, (y1 + y2) / 2, label, fontsize=8, color=color, va="center")


def architecture():
    """How the parts fit together. Grey arrows follow the real imports and calls in the code;
    amber arrows show data being passed along."""
    fig, ax = plt.subplots(figsize=(14.3, 7.6))
    ax.set_xlim(0, 14.3)
    ax.set_ylim(0, 10.2)
    ax.axis("off")
    # menu and demo on top, then the Application that creates everything
    box(ax, 0.1, 9.35, 14.08, 0.7, "Presentation:  main.py   |   UserInterface (CLI menu, ui.py)   |   demo.py",
        fc=PALE2, ec=AMBER, fs=10.5, bold=True)
    box(ax, 0.1, 8.25, 14.08, 0.75, "Application  (app.py: creates every part once and runs the workflows: "
        "load -> clean -> store, exports, charts, dashboard)", fs=10.5, bold=True)
    arrow(ax, 7.14, 9.35, 7.14, 9.02)
    # one class per job, in a row of 8 equal boxes
    names = ["DataLoader\n(loader.py)\n\nread the CSV,\ncheck columns",
             "DataCleaner\n(cleaner.py)\n\nclean, basket ids,\ncleaning report",
             "BasketRepository\n(repository.py)\n\nCRUD, 11 filters,\nread-only SQL",
             "BasketAnalytics\n(analytics.py)\n\nSQL + pandas\nsummaries",
             "AlgorithmService\n(algorithms.py)\n\nrecommend, BFS,\nshuffle + hold-out",
             "VisualisationService\n(visualisation.py)\n\nthe 8 charts",
             "ReportExporter\n(exporter.py)\n\nCSV / Excel / JSON,\nHTML dashboard",
             "ActivityLogger\n(logger.py)\n\nactions and errors\nto the log file"]
    w, gap = 1.62, 0.16
    xs = [0.1 + i * (w + gap) for i in range(len(names))]
    centres = [x + w / 2 for x in xs]
    ax.plot([centres[0], centres[-1]], [7.85, 7.85], color=SLATE, lw=1.3)
    arrow(ax, 7.14, 8.25, 7.14, 7.85)
    for x, centre, name in zip(xs, centres, names):
        box(ax, x, 6.0, w, 1.45, name, fs=7.8)
        arrow(ax, centre, 7.85, centre, 7.47)
    ax.text(centres[0], 5.55, "reads data/\nSupermarket_dataset_PAI.csv", ha="center", va="center",
            fontsize=7.5, color=SLATE)
    # the two data structures live in algorithms.py
    box(ax, xs[4], 4.3, w, 0.95, "CoOccurrenceGraph\n(adjacency map)\nTopKHeap\n(bounded min-heap)",
        fc=PALE2, ec=AMBER, fs=7.6, bold=True)
    arrow(ax, centres[4], 6.0, centres[4], 5.27, color=AMBER)
    # database layer
    db_right = xs[3] + w
    box(ax, 0.1, 2.75, db_right - 0.1, 0.85, "DatabaseManager  (database.py)\nconnection, transactions, "
        "schema, bulk load", fs=9.5, bold=True)
    box(ax, 2.4, 1.55, 2.4, 0.65, "SQLite file  (schema.sql)\n4 tables, 2 views, 3 indexes",
        fc="#f3f4f6", ec=SLATE, fs=8.5)
    arrow(ax, 3.6, 2.75, 3.6, 2.22)
    arrow(ax, centres[1], 6.0, centres[1], 3.62, color=AMBER)  # cleaned lines -> bulk_load
    ax.text(centres[1] + 0.08, 4.6, "cleaned lines\n(bulk_load)", fontsize=8, color=AMBER, va="center")
    for i in (2, 3):
        arrow(ax, centres[i], 6.0, centres[i], 3.62)
        ax.text(centres[i] + 0.08, 4.6, "SQL", fontsize=8, color=SLATE)
    arrow(ax, xs[4] + 0.08, 6.0, db_right - 0.35, 3.62)
    ax.text(xs[4] - 0.3, 4.0, "SQL", fontsize=8, color=SLATE)
    # files written for people to use
    box(ax, xs[5], 2.75, xs[7] + w - xs[5], 0.85, "outputs/ folder\ncharts/*.png  |  exports/ (CSV, Excel, JSON, HTML)"
        "\nlogs/activity.log", fc="#f3f4f6", ec=SLATE, fs=8.5)
    for i in (5, 6, 7):
        arrow(ax, centres[i], 6.0, centres[i], 3.62, color=AMBER)
    ax.text(centres[5] + 0.08, 4.6, "writes files", fontsize=8, color=AMBER, va="center")
    # shared pieces (dashed box, so drawn directly rather than with box())
    ax.add_patch(FancyBboxPatch((0.1, 0.55), 14.08, 0.65, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="white", ec=SLATE, lw=1.2, ls="--"))
    ax.text(7.14, 0.875, "Shared by every part (config.py):  AppConfig (config.ini settings)  |  BasketError  |  "
            "input helpers (parse_date, normalise_item_name ...)", ha="center", va="center", fontsize=9, color=INK)
    ax.text(0.1, 0.15, "Imports only point downward: nothing imports the menu, and the database code never imports "
            "analytics.", fontsize=8.5, color=SLATE, style="italic")
    fig.savefig(OUT / "architecture.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def er():
    """Each table is a box with a teal title bar and one line per column."""
    fig, ax = plt.subplots(figsize=(11, 4.6))
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 4.6)
    ax.axis("off")
    tables = [  # (left edge, width, table name, columns)
        (0.1, 2.0, "members", ["member_id  PK", "created_at"]),
        (2.9, 2.6, "transactions", ["transaction_id  PK", "member_id  FK", "txn_date  (ISO date)",
                                    "basket_ref  (generated)", "UNIQUE(member_id, txn_date)"]),
        (6.0, 2.4, "basket_items", ["transaction_id  PK, FK", "item_id  PK, FK", "quantity  >= 1"]),
        (8.9, 2.0, "items", ["item_id  PK", "item_name  UNIQUE"]),
    ]
    top = 3.9
    for x, w, name, cols in tables:
        h = 0.5 + 0.42 * len(cols)  # taller box for more columns
        ax.add_patch(FancyBboxPatch((x, top - h), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc="white",
                                    ec=TEAL, lw=1.5))
        ax.add_patch(FancyBboxPatch((x, top - 0.45), w, 0.45, boxstyle="round,pad=0.02,rounding_size=0.08", fc=TEAL,
                                    ec=TEAL))
        ax.text(x + w / 2, top - 0.23, name, ha="center", va="center", color="white", fontweight="bold", fontsize=10)
        for i, c in enumerate(cols):
            ax.text(x + 0.12, top - 0.75 - 0.42 * i, c, fontsize=8.6, va="center", color=INK)
    # the links between tables, each one-to-many
    y = 3.1
    for x1, x2 in ((2.1, 2.9), (5.5, 6.0), (8.9, 8.4)):
        arrow(ax, x1, y, x2, y, color=AMBER)
    for x in (2.2, 5.55, 8.45):
        ax.text(x, y + 0.22, "1 : N", fontsize=8.5, color=AMBER, fontweight="bold")
    ax.text(0.1, 0.95, "ON DELETE CASCADE: member -> baskets -> lines.     "
            "ON DELETE RESTRICT: items still used by a basket cannot be deleted.", fontsize=8.8, color=SLATE)
    ax.text(0.1, 0.55, "Indexes: UNIQUE(member_id, txn_date) [member search]  |  idx_transactions_date [date range]  |  "
            "idx_basket_items_item(item_id, transaction_id) [item search, covering]", fontsize=8.8, color=SLATE)
    fig.savefig(OUT / "er_diagram.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    architecture()
    er()
    print("wrote", OUT)
