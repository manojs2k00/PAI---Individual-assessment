"""Turns scripted menu sessions into terminal-style PNG screenshots in docs/screenshots/.

    python scripts/make_screenshots.py

  run_session()   runs the real menu with typed-in answers and records what it printed
  compact()       drops menus that were already shown once, so screenshots stay short
  render()        draws the lines as a terminal window PNG
  main()          the 7 menu sessions, plus a screenshot of the unit-test run

Nothing is faked. Sessions use an in-memory database and a temporary log, so the real
database and log in outputs/ are never touched.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from basket_system.app import Application  # noqa: E402
from basket_system.config import AppConfig  # noqa: E402
from basket_system.database import DatabaseManager  # noqa: E402
from basket_system.ui import UserInterface  # noqa: E402

# DejaVu Sans Mono: the Linux system copy if there is one, otherwise the copy bundled with matplotlib
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
if not Path(FONT).exists():
    import matplotlib
    FONT = str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSansMono.ttf")
BG = (30, 30, 30)  # window background
FG = (212, 212, 212)  # printed text
DIM = (130, 140, 150)  # prompts
INPUT = (233, 162, 59)  # what the "user" typed
TITLE_BG = (55, 55, 60)  # title bar
OPTION = re.compile(r"^\s{1,2}\d+\s{2}\S")  # a numbered menu line, e.g. " 4  Search"


def run_session(answers, preload=True):
    """Returns the session as lines: ("in", prompt, answer) or ("out", text, "")."""
    cfg = AppConfig.load()
    tmp = Path(tempfile.mkdtemp())
    cfg.output_dir, cfg.log_file = tmp, tmp / "activity.log"
    app = Application(cfg, db=DatabaseManager(":memory:"))
    if preload:
        app.load_dataset()
    feed, lines = iter(answers), []

    def fake_input(prompt):
        try:
            answer = next(feed)
        except StopIteration:  # out of answers: end the session like Ctrl+D would
            raise EOFError from None
        lines.append(("in", prompt, answer))
        return answer

    def out(text):
        for part in str(text).split("\n"):
            lines.append(("out", part, ""))

    UserInterface(app, fake_input, out).run()
    app.close()
    return lines


def is_rule(text):
    """A line of '=' signs (the top or bottom of a menu banner)."""
    return bool(text) and set(text) == {"="}


def is_option(text):
    return bool(OPTION.match(text)) or text.startswith("  0  ")


def compact(lines):
    """Show each menu in full the first time only; later repeats are dropped (the answers stay).

    A menu is a banner (=== / title / ===) followed by its numbered options.
    """
    out, seen, i = [], set(), 0
    while i < len(lines):
        kind, text, _ = lines[i]
        starts_banner = kind == "out" and is_rule(text) and i + 2 < len(lines) and is_rule(lines[i + 2][1])
        if starts_banner:
            title = lines[i + 1][1]
            j = i + 3  # first line after the banner
            while j < len(lines) and lines[j][0] == "out" and is_option(lines[j][1]):
                j += 1  # j ends just after the last option
            if title in seen:  # shown before: skip the banner and its options
                i = j
                continue
            seen.add(title)
        out.append(lines[i])
        i += 1
    return out


def render(lines, title, path, width_cols=None):
    """Draw the lines as a dark terminal window. The width fits the longest line (60-150 characters)."""
    font = ImageFont.truetype(FONT, 15)
    char_w = font.getlength("M")  # monospace, so every character is this wide
    line_h = 21
    cols = max(len(text) + len(answer) for _, text, answer in lines)
    cols = min(max(cols, 60), width_cols or 150)
    img = Image.new("RGB", (int(char_w * (cols + 4)), line_h * (len(lines) + 3) + 14), BG)
    draw = ImageDraw.Draw(img)

    # title bar with the three window dots
    
    draw.rectangle([0, 0, img.width, 34], fill=TITLE_BG)
    for i, colour in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        draw.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=colour)
    draw.text((100, 8), title, font=font, fill=FG)
    y = 46
    for kind, text, answer in lines:
        x = char_w * 2
        if kind == "out":
            draw.text((x, y), text[:cols], font=font, fill=FG)
        else:  # prompt in grey, then the typed answer in amber
            draw.text((x, y), text, font=font, fill=DIM)
            draw.text((x + font.getlength(text), y), answer, font=font, fill=INPUT)
        y += line_h
    img.save(path)
    return path


def main():
    out_dir = ROOT / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [  # (file name, window title, answers typed in order, load the dataset first?)
        ("1. load and clean.png", "1. Load / refresh dataset", ["1", "0"], False),
        ("2. search filter.png", "4. Search and filter: item + basket size + month + year",
         ["4", "2,6,8,9", "yogurt", "3", "7", "2015", "0"], True),
        ("3. sql console.png", "6. SQL console: example query, then a blocked DELETE",
         ["6", "7", "6", "DELETE FROM items", "0"], True),
        ("4. CRUD operations.png", "5. CRUD on a copy: add, update date, add item, delete",
         ["5", "2", "990001", "2016-01-15", "yogurt", "2", "whole milk", "1", "",
          "3", "990001", "2016-01-15", "soda", "3",
          "4", "990001", "2016-01-15", "2016-01-20",
          "8", "990001", "2016-01-20", "y", "0", "0"], True),
        ("5. analytics.png", "7. Statistics and analytics", ["7", "1", "2", "11", "yogurt", "0", "0"], True),
        ("6. algorithms.png", "8. Algorithms: graph recommendation, BFS path, heap top-k",
         ["8", "2", "yogurt", "", "5", "baking powder", "packaged fruit/vegetables", "", "1", "0", "0"], True),
        ("7. invalid input.png", "Invalid input is handled, not fatal",
         ["abc", "42", "4", "1", "not-a-number", "-5", "1808", "0"], True),
    ]
    for name, title, answers, preload in jobs:
        lines = compact(run_session(answers, preload=preload))
        render(lines, title, out_dir / name)
        print("wrote", name, f"({len(lines)} lines)")

    # unit-test run: the first 14 lines and the last 5
    
    result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],
                            cwd=ROOT, capture_output=True, text=True)
    output = (result.stderr + result.stdout).splitlines()
    summary = [("out", "$ python -m unittest discover -s tests -t . -v", "")]
    for text in output[:14] + ["   ..."] + output[-5:]:
        summary.append(("out", text, ""))
    render(summary, "Unit-test run", out_dir / "8. unit tests.png", width_cols=130)
    print("wrote 8. unit tests.png")


if __name__ == "__main__":
    main()
