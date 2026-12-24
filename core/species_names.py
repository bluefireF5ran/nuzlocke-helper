"""One spelling per species.

Most names agree everywhere; only these differ between the data files and the
save parsers. They are converted when the data or the save is loaded.
"""
_ALIASES = {
    "Nidoran♀": "Nidoran F", "Nidoran-F": "Nidoran F", "Nidoran\\sf": "Nidoran F",
    "Nidoran♂": "Nidoran M", "Nidoran-M": "Nidoran M", "Nidoran\\sm": "Nidoran M",
    "MrMime": "Mr. Mime", "Mr Mime": "Mr. Mime",
    "Farfetch\u2019d": "Farfetch'd", "Farfetchd": "Farfetch'd",
    "Ho-oh": "Ho-Oh", "Ho Oh": "Ho-Oh",
}


def canonical_species(name):
    """Return the shared spelling of *name*; unknown values pass through."""
    return _ALIASES.get(name, name) if isinstance(name, str) else name


def canonical_species_in(node):
    """Copy nested data, fixing every key and string that is a species name."""
    if isinstance(node, dict):
        return {canonical_species(k): canonical_species_in(v) for k, v in node.items()}
    if isinstance(node, list):
        return [canonical_species_in(x) for x in node]
    return canonical_species(node)
