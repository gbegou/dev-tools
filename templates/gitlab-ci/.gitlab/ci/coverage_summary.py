"""Print the percentages of Cobertura reports, and the least covered files.

GitLab reads the percentage of a job in its log, with a regular expression: the last line,
``Total coverage: 93.21%``, counts the lines of all the reports together.

Usage::

    python .gitlab/ci/coverage_summary.py C++=cobertura-cpp.xml Python=cobertura-python.xml
"""

import argparse
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import cast


def read_lines(report: Path) -> dict[str, dict[int, bool]]:
    """Whether each line of each file was run, from a Cobertura report."""
    files: dict[str, dict[int, bool]] = defaultdict(dict)
    for item in ET.parse(report).getroot().iter("class"):
        lines = files[item.attrib["filename"]]
        # ./lines: the methods, when the report has them, list the same lines again
        for line in item.iterfind("./lines/line"):
            number = int(line.attrib["number"])
            lines[number] = lines.get(number, False) or int(line.attrib["hits"]) > 0
    return files


def percent(covered: int, total: int) -> float:
    """Percentage of covered lines (100 for a file without executable lines)."""
    return 100.0 * covered / total if total else 100.0


def main() -> None:
    """Print the summary of the reports given on the command line."""
    parser = argparse.ArgumentParser(description="Print the percentages of Cobertura reports.")
    _ = parser.add_argument("reports", nargs="+", metavar="LANGUAGE=FILE")
    _ = parser.add_argument("--worst", type=int, default=15, help="files listed per report")
    args = parser.parse_args()
    all_covered = all_total = 0
    totals: list[str] = []
    for item in cast("list[str]", args.reports):
        language, _, path = item.partition("=")
        rows: list[tuple[int, int, str]] = []
        for name, lines in read_lines(Path(path)).items():
            rows.append((sum(lines.values()), len(lines), name))
        covered, total = sum(r[0] for r in rows), sum(r[1] for r in rows)
        all_covered += covered
        all_total += total
        totals.append(f"{language} coverage: {percent(covered, total):.2f}%")
        totals[-1] += f" ({covered} of {total} lines)"
        print(f"\n{language}, files with the most lines not run:")
        rows.sort(key=lambda row: (row[0] - row[1], row[2]))
        for file_covered, file_total, name in rows[: cast("int", args.worst)]:
            if file_covered < file_total:
                missing = file_total - file_covered
                print(f"  {missing:5d} lines, {percent(file_covered, file_total):6.2f}%  {name}")
    print("", *totals, sep="\n")
    print(f"Total coverage: {percent(all_covered, all_total):.2f}%")


if __name__ == "__main__":
    main()
