#!/usr/bin/env bash
# Coverage reports of a build made with -Dpomac_ENABLE_COVERAGE=ON, once its tests have run.
#
#   tools/coverage_report.sh <build directory> [<output directory>]
#
# Writes cobertura-cpp.xml and cobertura-python.xml in the output directory (the build directory
# by default), and prints the percentages and the least covered files. Needs gcovr (>= 8.4) and
# coverage. See "Coverage" in the developer guide.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build="$(cd "$1" && pwd)"
output="$(cd "${2:-$1}" && pwd)"
cd "${root}" # the paths in the reports are relative to the repository

# --merge-lines: a line of a template is covered when one of its instances runs it
gcovr --root "${root}" --filter "${root}/pomac/" \
      --exclude '.*\.(test|snippet)\.cpp$' \
      --merge-lines --exclude-throw-branches \
      --cobertura "${output}/cobertura-cpp.xml" \
      "${build}"

# --rcfile=/dev/null: with the `source` of pyproject.toml, the paths would be relative to pomac/
export COVERAGE_FILE="${build}/coverage/.coverage"
python3 -m coverage combine --rcfile=/dev/null --quiet "${build}/coverage"
python3 -m coverage xml --rcfile=/dev/null --quiet -o "${output}/cobertura-python.xml"

python3 "${root}/.gitlab/ci/coverage_summary.py" \
        "C++=${output}/cobertura-cpp.xml" "Python=${output}/cobertura-python.xml"
