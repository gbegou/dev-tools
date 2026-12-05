"""Pandoc, for the Word export and the LaTeX import (the optional ``pypandoc-binary`` package)."""

import importlib.util
import subprocess
from collections.abc import Sequence

__all__ = ["PandocError", "is_available", "run"]


class PandocError(RuntimeError):
    """Pandoc is missing (``pip install 'anatole[office]'``) or failed."""


def is_available() -> bool:
    """Whether pandoc is available through ``pypandoc`` (``pip install anatole[office]``)."""
    return importlib.util.find_spec("pypandoc") is not None


def _path() -> str:
    try:
        # An optional dependency, without type stubs.
        import pypandoc  # noqa: PLC0415  # pyright: ignore[reportMissingTypeStubs]

        path: object = pypandoc.get_pandoc_path()
        return str(path)
    except (ImportError, OSError) as error:
        raise PandocError("this needs pandoc: pip install 'anatole[office]'") from error


def run(arguments: Sequence[str], text: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run pandoc with ``arguments`` (and ``text`` on its standard input); return the process.

    Raises
    ------
    PandocError
        If pandoc is not available or exits with an error.
    """
    result = subprocess.run(
        [_path(), *arguments], input=text, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise PandocError(f"pandoc failed: {result.stderr.strip()}")
    return result
