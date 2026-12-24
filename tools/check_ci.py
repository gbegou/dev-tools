"""Check the GitLab CI files before a push, without GitLab.

Run in the root of a project. Reads ``.gitlab-ci.yml`` and ``.gitlab/ci/*.yml``, and reports:

- a script line that is not a string (an unquoted ``: `` turns it into a mapping);
- a job that ``extends``, ``needs`` or refers to (``!reference``) something that does not exist
  (an optional need may be missing);
- a job in a stage that is not in ``stages``;
- a file of ``.gitlab/ci/`` that ``.gitlab-ci.yml`` does not include: its jobs would never run.

It does not evaluate the ``rules``: whether a needed job is in the same pipeline is not checked.
"""

import glob
import os
import sys

import yaml

SCRIPTS = ("script", "before_script", "after_script")
# stages that GitLab always defines
DEFAULT_STAGES = (".pre", ".post")


class Reference(list):
    """A ``!reference [job, key, ...]`` tag: the path of the value it is replaced with."""


class Loader(yaml.SafeLoader):
    """YAML loader that knows GitLab's ``!reference`` tag."""


Loader.add_constructor(
    "!reference", lambda loader, node: Reference(loader.construct_sequence(node, deep=True))
)


def as_list(value):
    """A GitLab value given alone or as a list (``extends: .a`` or ``extends: [.a, .b]``)."""
    if value is None:
        return []
    return value if isinstance(value, list) and not isinstance(value, Reference) else [value]


def references(value):
    """Every ``!reference`` found in a value, at any depth."""
    if isinstance(value, Reference):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)


def resolves(reference, jobs):
    """Whether the path of a ``!reference`` exists."""
    value = jobs
    try:
        for key in reference:
            value = value[key]
    except (KeyError, IndexError, TypeError):
        return False
    return True


def bad_lines(lines, where):
    """The script lines that are not strings (GitLab flattens nested lists)."""
    for i, line in enumerate(as_list(lines)):
        if isinstance(line, Reference):
            continue
        if isinstance(line, list):
            yield from bad_lines(line, f"{where}[{i}]")
        elif not isinstance(line, str):
            yield f"{where}[{i}] is a {type(line).__name__}: {line!r}"


def check(files):
    """The errors found in ``files``, a dictionary ``{path: parsed YAML}``."""
    errors = []
    jobs = {}
    stages = None
    for path, content in files.items():
        for name, job in (content or {}).items():
            if name == "stages":
                stages = [*job, *DEFAULT_STAGES]
            if isinstance(job, dict):
                jobs[name] = job
                for key in SCRIPTS:
                    errors += [f"{path}: {e}" for e in bad_lines(job.get(key), f"{name}.{key}")]
    for name, job in jobs.items():
        for parent in as_list(job.get("extends")):
            if parent not in jobs:
                errors.append(f"{name}: extends {parent}, which does not exist")
        for need in as_list(job.get("needs")):
            if isinstance(need, Reference):
                continue
            need = {"job": need} if isinstance(need, str) else need
            # a job of another project or pipeline cannot be checked here
            if "job" not in need or "project" in need or "pipeline" in need:
                continue
            if need["job"] not in jobs and not need.get("optional", False):
                errors.append(f"{name}: needs {need['job']}, which does not exist")
        for reference in references(job):
            if not resolves(reference, jobs):
                errors.append(f"{name}: !reference {list(reference)} does not exist")
        stage = job.get("stage")
        if stages is not None and isinstance(stage, str) and stage not in stages:
            errors.append(f"{name}: stage {stage} is not in stages")
    return errors


def not_included(main, paths):
    """The files of ``paths`` that the ``include`` of ``.gitlab-ci.yml`` does not list."""
    included = set()
    for entry in as_list((main or {}).get("include")):
        path = entry.get("local") if isinstance(entry, dict) else entry
        if isinstance(path, str):
            included.add(path.lstrip("/"))
    # a pattern (*.yml) includes what it matches
    return [p for p in paths if p not in included and not any(p in glob.glob(i) for i in included)]


def main():
    main_file = ".gitlab-ci.yml"
    paths = sorted(glob.glob(".gitlab/ci/*.yml"))
    if not os.path.exists(main_file):
        print(f"{main_file} not found: run this in the root of a project")
        return 1
    files = {}
    for path in (main_file, *paths):
        with open(path, encoding="utf-8") as stream:
            files[path] = yaml.load(stream, Loader=Loader)
    errors = [f"{p}: not included by {main_file}" for p in not_included(files[main_file], paths)]
    errors += check(files)
    for error in errors:
        print(error)
    print("errors:", len(errors))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
