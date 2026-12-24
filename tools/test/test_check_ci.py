"""Tests of tools/check_ci.py, through its command line, on small CI files."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "check_ci.py"

MAIN = """\
stages: [build, test]
include:
  - local: .gitlab/ci/jobs.yml
"""

# what GitLab accepts: a !reference among the script lines and in the rules, a list of
# parents, needs given as a name or as a dictionary, an optional need that does not exist
VALID = """\
.modules:
  before_script:
    - module load gcc
.tools:
  script:
    - |
      configure() { cmake "$@"; }
.rules:
  rules:
    - if: '$CI_COMMIT_TAG'
job:build:
  stage: build
  extends: [.modules, .tools]
  script:
    - set -e
    - !reference [.tools, script]
    - configure ..
  rules:
    - !reference [.rules, rules]
job:test:
  stage: test
  extends: .modules
  needs:
    - job:build
    - job: job:build
      artifacts: false
    - job: job:absent
      optional: true
  script: ctest
"""


def run(folder: Path, jobs: str, main: str = MAIN) -> tuple[int, str]:
    """Write the CI files in a folder and check them: exit status and output."""
    ci = folder / ".gitlab" / "ci"
    ci.mkdir(parents=True)
    _ = (folder / ".gitlab-ci.yml").write_text(main, encoding="utf-8")
    _ = (ci / "jobs.yml").write_text(jobs, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(TOOL)], cwd=folder, capture_output=True, text=True, check=False
    )
    assert result.stderr == ""
    return result.returncode, result.stdout


def test_valid_files(tmp_path: Path) -> None:
    assert run(tmp_path, VALID) == (0, "errors: 0\n")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("- set -e", "- echo a: b", "job:build.script[0] is a dict: {'echo a': 'b'}"),
        ("[.tools, script]", "[.tools, scripts]", "!reference ['.tools', 'scripts']"),
        ("[.rules, rules]", "[.rule, rules]", "job:build: !reference ['.rule', 'rules']"),
        ("[.modules, .tools]", "[.modules, .tool]", "job:build: extends .tool,"),
        ("- job:build\n", "- job:buil\n", "job:test: needs job:buil,"),
        ("optional: true", "optional: false", "job:test: needs job:absent,"),
        ("stage: test", "stage: tests", "job:test: stage tests is not in stages"),
    ],
)
def test_errors(tmp_path: Path, old: str, new: str, message: str) -> None:
    assert old in VALID
    status, output = run(tmp_path, VALID.replace(old, new))
    assert status == 1
    assert message in output
    assert output.endswith("errors: 1\n")


def test_file_not_included(tmp_path: Path) -> None:
    status, output = run(tmp_path, VALID, main="stages: [build, test]\n")
    assert status == 1
    assert ".gitlab/ci/jobs.yml: not included by .gitlab-ci.yml" in output


def test_template() -> None:
    """The CI files of templates/gitlab-ci pass."""
    result = subprocess.run(
        [sys.executable, str(TOOL)],
        cwd=ROOT / "templates" / "gitlab-ci",
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode, result.stdout) == (0, "errors: 0\n")
