"""Read the default branch into a `Baseline`: the snapshot the change rules compare with (R9, R11).

The default branch is named, in order, by `brg lint --default-branch`, by the remote's HEAD
(`refs/remotes/origin/HEAD`), and by `default_branch` in bearing.yaml. bearing.yaml is last on
purpose: a pull request can edit it, so a branch could name itself as the default branch and make
the baseline equal to its own history, which would switch the delete and collision guards off. The
flag comes from CI and the remote's HEAD is outside the pull request's reach.

Nothing here fetches. A baseline that can't be read (not a repository, a shallow clone, a remote
without the branch) is "skipped", and the rules say so; a repository with no commits yet has
nothing to delete or collide with, so its baseline is empty and compared.
"""

from dataclasses import dataclass
from pathlib import Path

from bearing_register import git
from bearing_register.core.baseline import Baseline, parse_config, parse_oids, parse_tree
from bearing_register.schema.config import BearingConfig

SKIPPED_BASELINE = Baseline("skipped")


@dataclass(frozen=True)
class BaselineOptions:
    """What `brg lint` asks of the comparison: `default_branch` is the flag's value, if given."""

    default_branch: str | None = None
    require: bool = False


def resolve(root: Path, bearing: BearingConfig | None, options: BaselineOptions) -> Baseline:
    """The default branch's tip and merge-base, as IDs, paths and object IDs, read from `root`'s
    repository. What the blobs say is added by `lint.content.read_content`."""
    skipped = Baseline("skipped", required=options.require)
    if not git.is_repository(root):
        return Baseline("skipped", required=options.require, has_history=False)
    if not git.has_commits(root):
        # A branch with no commits yet: nothing is deleted and nothing collides. Detached with no
        # commit can't happen, so anything else is a repository we can't read.
        if git.on_a_branch(root):
            return Baseline("compared", required=options.require)
        return skipped
    tip = _tip(root, bearing, options)
    if tip is None:
        return skipped
    base = git.merge_base(root, tip)
    if base is None:
        return skipped
    tip_files = git.record_files(root, tip)
    base_files = git.record_files(root, base)
    if tip_files is None or base_files is None:
        return skipped
    return Baseline(
        "compared",
        parse_tree(tip_files),
        parse_tree(base_files),
        options.require,
        parse_oids(tip_files),
        parse_oids(base_files),
        tip_bearing=parse_config(tip_files, git.BEARING),
    )


def default_branch_name(
    root: Path, bearing: BearingConfig | None, options: BaselineOptions
) -> str | None:
    """The name of the default branch, from the first source that names one (the order of
    `_candidates`, so the two can't drift), or None if no source does. Unlike `resolve` it does not
    ask whether the branch exists: R29 needs the name to compare with the branch HEAD is on."""
    candidates = _candidates(root, bearing, options)
    if not candidates:
        return None
    remote = candidates[0].removeprefix("refs/remotes/")
    return remote.split("/", 1)[1] if remote != candidates[0] else None


def _tip(root: Path, bearing: BearingConfig | None, options: BaselineOptions) -> str | None:
    """The commit the default branch points to, or None if no source names a branch that exists."""
    for ref in _candidates(root, bearing, options):
        commit = git.commit_of(root, ref)
        if commit is not None:
            return commit
    return None


def _candidates(root: Path, bearing: BearingConfig | None, options: BaselineOptions) -> list[str]:
    """Full refs to try, from the first source that names a branch. The remote copy comes before
    the local one: it is what a CI checkout has, and a local branch may be stale or absent."""
    if options.default_branch is not None:
        return _refs_for(options.default_branch)
    remote = git.remote_head(root)
    if remote is not None:
        return [remote]
    if bearing is not None and bearing.default_branch is not None:
        return _refs_for(bearing.default_branch)
    return []


def _refs_for(name: str) -> list[str]:
    return [f"refs/remotes/origin/{name}", f"refs/heads/{name}"]
