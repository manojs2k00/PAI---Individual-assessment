#!/usr/bin/env python3
"""Start the program.

    python main.py          interactive menu
    python main.py demo     run everything without the menu and regenerate outputs/
"""
import argparse
import sys
from pathlib import Path

from basket_system.app import Application
from basket_system.config import AppConfig, BasketError
from basket_system.demo import run_demo
from basket_system.ui import UserInterface


def main(argv=None):
    parser = argparse.ArgumentParser(description="Supermarket Basket Data Management and AI-Ready Analytics System")
    parser.add_argument("command", nargs="?", choices=["menu", "demo"], default="menu")
    parser.add_argument("--config", type=Path, default=None, help="path to an alternative config.ini")
    args = parser.parse_args(argv)
    try:
        app = Application(AppConfig.load(args.config))
    except BasketError as exc:
        print(f"Configuration error: {exc}")
        return 2
    try:
        if args.command == "demo":
            run_demo(app)
        else:
            UserInterface(app).run()
    except BasketError as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
