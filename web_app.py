"""Nuzlocke Helper -- Web Dashboard (backward-compat facade).

Thin wrapper that re-exports from web.routes so that
`python web_app.py` keeps working.

Prefer `python app.py` (or `python app.py --web`) instead.
"""

from web.routes import app, run_server  # noqa: F401

if __name__ == "__main__":
    run_server()
