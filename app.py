"""Nuzlocke Helper -- Unified entry point.

Usage:
    python app.py              Start web dashboard (default)
    python app.py --web        Start web dashboard
    python app.py --cli        Start CLI REPL
    python app.py --cli --watch  CLI with save-file watcher
"""

import sys


def main():
    args = sys.argv[1:]

    if "--cli" in args:
        from cli.repl import main as cli_main
        cli_main()
    else:
        from web.routes import run_server
        run_server()


if __name__ == "__main__":
    main()
