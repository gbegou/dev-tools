"""Sphinx configuration."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from anatole import __version__  # noqa: E402

project = "ANATOLE"
author = "Guillaume Begou"
copyright = "2026, Guillaume Begou"
release = __version__
version = __version__

extensions = ["sphinx.ext.autodoc", "sphinx.ext.napoleon"]
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_default_options = {"members": True, "show-inheritance": True}
napoleon_google_docstring = False
napoleon_numpy_docstring = True
nitpicky = True
nitpick_ignore_regex = [
    # The standard library: no intersphinx, so that the build needs no network.
    ("py:.*", r"(collections|logging|pathlib|subprocess|tkinter|tomllib|typing)(\..*)?"),
    # Type aliases (``type X = ...``), which autodoc documents as data, not classes.
    ("py:class", r"anatole\..*\.(Context|Definition|Entry|FileTypes|Format|Item|Kind|Language)"),
    ("py:class", r"anatole\..*\.(Pair|Target)"),
]

html_theme = "furo"
html_title = f"ANATOLE {release}"
exclude_patterns = ["_build"]
