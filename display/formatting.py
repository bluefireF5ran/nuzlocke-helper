"""Formatting helpers (backward-compat facade).

Re-exports from cli.formatting. Import from there directly instead.
"""

from cli.formatting import (  # noqa: F401
    _shorten_calc,
    _ai_matchup_notes,
    _annotate_move,
    format_analysis,
)
