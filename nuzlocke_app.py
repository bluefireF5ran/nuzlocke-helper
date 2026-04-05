"""Nuzlocke Battle Analyzer -- CLI (backward-compat facade).

Thin wrapper that re-exports from cli.repl so that
`python nuzlocke_app.py` keeps working.

Prefer `python app.py --cli` instead.
"""

from cli.repl import main, SaveWatcher  # noqa: F401

if __name__ == "__main__":
    main()
