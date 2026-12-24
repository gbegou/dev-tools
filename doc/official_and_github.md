# The official repository and its GitHub copy

A project lives in two repositories that share no git history:

- the **official** one (e.g. GitLab), which the cluster CI builds and which the docs and
  package metadata link to;
- its **GitHub copy**, where Claude works, on stacked topic branches.

Files move between the two as plain copies, with no git trace, by `tools/sync_project.sh`.
Submodules are pinned on either side with `tools/git-pin-submodule`. This page is the
workflow; `--help` on each tool gives the details and the git commands behind them.

## Layout on the machine

```
project/                  <- ROOT ($ROOT, or the current directory)
    <name>/               official repository
    gh/<name>/            GitHub repository
```

Put `tools/` on your `PATH`: `git-pin-submodule` is then also `git pin-submodule`.

## From GitHub to the official repository (deploying a tip branch)

1. In the GitHub copy, the tip branch is pushed and validated (every compiler, Debug and
   Release, tests, linters, docs: the rules in `CLAUDE.md`).

2. Dry run, from `project/`:

   ```bash
   sync_project.sh <name> to-official origin/<tip>
   ```

   It fetches the GitHub copy, then prints what would change in the official checkout: the
   files added, updated or removed, and the submodules to align (see below). Nothing is
   written.

3. Apply:

   ```bash
   sync_project.sh --apply <name> to-official origin/<tip>
   ```

   The official checkout gets the files of the tip, as uncommitted changes. What stays
   untouched: `.git`, `.gitmodules` (the official URLs may differ), the submodule checkouts,
   the GitHub-only files (`.github/`), and every file the official git does not track: build
   directories, virtual environments, caches, local files.

   A file the official git tracks and the tip does not have is removed. When it was added on
   the official side and the GitHub copy does not have it yet (modulefiles of a new cluster,
   say), keep it with `--keep`, in the dry run and the apply alike:

   ```bash
   sync_project.sh --apply --keep 'modulefiles/*' <name> to-official origin/<tip>
   ```

   The pattern is relative to the project root, `*` matches `/` too, and a directory
   (`--keep modulefiles`) covers what is under it; quote it, or the shell may expand it. The
   dry run lists such files as `kept`, and a pattern that kept nothing (a typo) is reported.
   Only removals are prevented: a kept file that the tip has is updated. Then bring the file
   to the GitHub copy, so that the next sync no longer needs the option.

   To leave files as they are on the official side, updated there and older on GitHub (stubs
   regenerated on the cluster, say), freeze them: `--freeze` takes the same patterns, and a
   frozen file is neither updated, nor added, nor removed. The dry run lists as `frozen` the
   files the sync would have changed, and a pattern that froze nothing is reported:

   ```bash
   sync_project.sh --apply --freeze stubs <name> to-official <sha>
   ```

   Then bring the files to the GitHub copy as well.

4. Align the submodules. The dry run printed one command per submodule whose URL or commit
   differs, ready to paste:

   ```
   external/eigen: official commit none, github bc3b398
       (cd project/kord && git-pin-submodule external/eigen -u https://gitlab.com/libeigen/eigen.git -b 5.0 -c bc3b39870ecb690a623a3f49149a358b95c5781d)
   ```

   A submodule missing from the official `.gitmodules` is added by that command; a different
   URL is reported, and kept in the command only if the official one is wrong (a mirror on the
   official server is a legitimate difference: then drop the `-u`).

5. Review (`git status`, `git diff --cached` for the submodules), build and test in the official
   checkout, commit, push. The commit is yours; the copy carries no author.

A dependency that is itself a project of yours (pomac for kord) goes first: sync pomac, commit
it, then pin kord's `external/pomac` on that official commit, with the official URL.

## From the official repository to GitHub

```bash
sync_project.sh <name> to-github            # dry run, HEAD of the official repo
sync_project.sh --apply <name> to-github
```

`--keep PATTERN` works this way too: it keeps the GitHub files that the official repository
does not have.

The GitHub `.gitmodules` is kept: its URLs are those the GitHub side can reach. For each
submodule of the official repository, the dry run says what happens:

- same URL on both sides (a third-party dependency, e.g. `external/eigen`): the GitHub copy
  is registered at the official commit (gitlink), so that it builds the same thing; a
  different tracked branch is reported, with the command to align it;
- another URL (a project of yours with its own GitHub copy, e.g. `external/pomac` on the
  ONERA GitLab and on GitHub): the official commit does not exist on GitHub (the histories
  differ), so the submodule is left as it is. Sync that project first, then pin the tip of its
  GitHub branch with the printed command (`git-pin-submodule external/pomac`);
- missing from the GitHub `.gitmodules`: a `git-pin-submodule` command to add it is printed;
- a submodule only the GitHub copy has is reported, with the commands to remove it.

GitHub-only files are kept. Commit in the GitHub copy; then `git submodule update --init` to
populate the checkouts.

## Submodules: `git pin-submodule`

One command for every case: add a submodule, switch its URL or branch, pin a commit or a tag,
or update it to the tip of its branch. What is not given comes from `.gitmodules` (URL,
branch) or is fetched (the branch's tip):

```bash
git pin-submodule external/pomac                        # update to the tip of its recorded branch
git pin-submodule external/pomac -b dev/official        # switch branch, pin its tip
git pin-submodule external/eigen -b 5.0 -t 5.0.1        # a release tag
git pin-submodule external/eigen -b 5.0 -c bc3b398      # an exact commit
git pin-submodule external/new -u https://... -b main   # add a submodule
```

It stages `.gitmodules` and the new submodule commit, and does not commit. It says what it
does: the recorded URL, branch and commit, the target, what changed and by how many commits,
and the date and subject of the pinned commit.

Never `git pull` inside a submodule: on the detached HEAD that submodules normally have it
refuses, and on a branch it can create a merge commit that exists only on your machine, which
every other clone and the CI then fail to fetch. `git pin-submodule <path>` is the update.

## Checking the CI files

`tools/check_ci.py` reads `.gitlab-ci.yml` and the files it includes, and fails on the usual
traps: an unquoted `: ` in a script line becomes a mapping, a job names a job, a stage or a
`!reference` that does not exist, a new file is missing from `include`. Run it before pushing
CI changes on either side.
