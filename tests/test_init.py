"""`brg init`, end to end: the questions, the files, the refusals and the closing list (R2, R3,
R4, R6, R101, R103), and the same through the command line."""

import json
import re
import subprocess
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _canary import TOKEN, never_shown
from _git import environment, git, init_repo, with_default_branch
from _proc import run as run_process
from typer.testing import CliRunner

from bearing_register import __version__
from bearing_register import git as git_module
from bearing_register.cli import app
from bearing_register.commands import init as init_command
from bearing_register.commands.init import MAX_MEMBERS, MAX_ROLES, run
from bearing_register.core.roles import SAMPLE_ROLES
from bearing_register.errors import (
    InitChangedError,
    InputError,
    PromptCancelledError,
    RegisterExistsError,
    TooManyAttemptsError,
)
from bearing_register.lint.runner import lint
from bearing_register.prompts import ScriptedPrompter
from bearing_register.register import load_register
from bearing_register.registerfs import RegisterFs
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import AppetiteConfig, BearingConfig, RolesConfig
from bearing_register.yamlio.loader import load_mapping

runner = CliRunner()
CANARY = f"Bad-{TOKEN}-Do-Not-Echo"  # capitals: not a role name, so it is refused as one
EDGES = ["100000", "1000000", "5000000"]
FOLDERS = ["acceptances", "controls", "findings", "issues", "risks"]


@pytest.fixture(autouse=True)
def ci_like_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "80")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A fresh repository: the top of a working tree, no commits, no remote."""
    return init_repo(tmp_path / "reg")


def role_answers(picks: list[str]) -> list[str]:
    """The answers that choose `picks` (a sample slug, or `own:<name>`) one at a time and say done,
    worked out the way the command offers them: the sample roles not yet chosen, then "Add your
    own", then "Done"."""
    answers: list[str] = []
    chosen: list[str] = []
    for pick in picks:
        offered = [slug for slug, _ in SAMPLE_ROLES if slug not in chosen]
        if pick.startswith("own:"):
            answers += [str(len(offered) + 1), pick.removeprefix("own:")]
            chosen.append(pick.removeprefix("own:"))
        else:
            answers.append(str(offered.index(pick) + 1))
            chosen.append(pick)
    if len(chosen) < MAX_ROLES:
        offered = [slug for slug, _ in SAMPLE_ROLES if slug not in chosen]
        answers.append(str(len(offered) + 2))
    return answers


def script(
    picks: list[str] | None = None,
    members: list[str] | None = None,
    governance: str | None = None,
    edges: list[str] | None = None,
    branch: str | None = "main",
) -> list[str]:
    """Every answer of one `brg init`: empty register, roles, members, governance (only asked with
    two roles or more), the three edges and, when given, the default branch."""
    roles = picks or ["security"]
    answers = ["1", *role_answers(roles)]
    answers += members or [f"user-{index}" for index, _ in enumerate(roles)]
    if len(roles) > 1:
        answers.append(governance or "1")
    answers += edges or EDGES
    if branch is not None:
        answers.append(branch)
    return answers


def patch_terminal(monkeypatch: pytest.MonkeyPatch, answers: list[str]) -> ScriptedPrompter:
    prompter = ScriptedPrompter(answers)
    monkeypatch.setattr(init_command, "StdinPrompter", lambda: prompter)
    return prompter


def snapshot(path: Path) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for item in sorted(path.rglob("*")):
        name = str(item.relative_to(path))
        if name == ".git" or name.startswith(".git/"):
            continue
        if item.is_symlink():
            found.append((name, f"-> {item.readlink()}"))
        else:
            found.append((name, "dir" if item.is_dir() else item.read_text(encoding="utf-8")))
    return found


def written(path: Path) -> list[str]:
    return [name for name, _ in snapshot(path)]


def model[T](kind: type[T], path: Path, name: str) -> T:
    loaded = kind.model_validate(  # type: ignore[attr-defined]
        plain_tree(load_mapping((path / name).read_bytes()))
    )
    assert isinstance(loaded, kind)
    return loaded


# -- the register init writes --------------------------------------------------------------


def test_init_writes_a_register_that_loads_and_lints_with_no_findings(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(root, None, ScriptedPrompter(script())) == 0
    assert written(root) == sorted(
        [
            ".github",
            ".github/CODEOWNERS",
            ".github/pull_request_template.md",
            ".github/workflows",
            ".github/workflows/bearing.yml",
            "acceptances",
            "appetite.yaml",
            "bearing.yaml",
            "controls",
            "findings",
            "issues",
            "risks",
            "roles.yaml",
        ]
    )
    loaded = load_register(root)
    assert not loaded.problems
    result = lint(root)
    assert (result.errors, result.warnings, result.records) == (0, 0, 0)
    assert "Wrote:" in capsys.readouterr().out


def test_the_three_config_files_are_the_emitters_exact_bytes(root: Path) -> None:
    run(root, None, ScriptedPrompter(script(["security", "finance"], ["alice-dev, bob", "carol"])))
    assert (root / "bearing.yaml").read_text() == 'mode: live\ndefault_branch: "main"\n'
    assert (root / "roles.yaml").read_text() == (
        "roles:\n"
        "  security:\n"
        "    members:\n"
        '      - "alice-dev"\n'
        '      - "bob"\n'
        "  finance:\n"
        "    members:\n"
        '      - "carol"\n'
        "approvals:\n"
        "  low:\n"
        '    - "owning-role"\n'
        "  medium:\n"
        '    - "owning-role"\n'
        "  high:\n"
        '    - "security"\n'
        "  critical:\n"
        '    - "security"\n'
        'governance: "security"\n'
    )
    assert (root / "appetite.yaml").read_text() == (
        "default:\n  medium_from: 100000\n  high_from: 1000000\n  critical_from: 5000000\n"
    )


def test_the_models_read_back_as_what_was_answered(root: Path) -> None:
    run(
        root,
        None,
        ScriptedPrompter(
            script(
                ["security", "own:risk-board", "finance"],
                ["a1, a2", "b1", "c1"],
                governance="2",
                edges=["1", "2.5", "10"],
                branch="release/2026.1",
            )
        ),
    )
    bearing = model(BearingConfig, root, "bearing.yaml")
    roles = model(RolesConfig, root, "roles.yaml")
    appetite = model(AppetiteConfig, root, "appetite.yaml")
    assert (bearing.mode.value, bearing.default_branch) == ("live", "release/2026.1")
    assert list(roles.roles) == ["security", "risk-board", "finance"]
    assert roles.roles["security"].members == ("a1", "a2")
    assert roles.governance == "risk-board"
    assert roles.approvals.low == roles.approvals.medium == ("owning-role",)
    assert roles.approvals.high == roles.approvals.critical == ("risk-board",)
    assert (appetite.default.medium_from, appetite.default.high_from) == (1, 2.5)
    assert str(appetite.default.critical_from) == "10"


def test_the_governance_roles_members_own_the_governed_paths(root: Path) -> None:
    run(
        root,
        None,
        ScriptedPrompter(
            script(["security", "finance"], [f"{TOKEN}-alice", "carol, dave"], governance="2")
        ),
    )
    codeowners = (root / ".github/CODEOWNERS").read_text()
    for path in ("/bearing.yaml", "/roles.yaml", "/appetite.yaml", "/.github/"):
        assert f"{path} @carol @dave\n" in codeowners
    never_shown(f"{TOKEN}-alice", codeowners)


def test_the_workflow_is_this_versions_pin_and_the_chosen_branch(root: Path) -> None:
    run(root, None, ScriptedPrompter(script(branch="trunk")))
    text = (root / ".github/workflows/bearing.yml").read_text()
    assert f'uvx --from "bearing-register=={__version__}" brg lint' in text
    assert 'branches: ["trunk"]' in text
    assert "@@" not in text


def test_the_pull_request_template_is_the_packaged_text(root: Path) -> None:
    run(root, None, ScriptedPrompter(script()))
    assert (root / ".github/pull_request_template.md").read_text().startswith("## What changed")


def test_the_governance_question_is_asked_only_when_there_are_two_roles_or_more(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(root, None, ScriptedPrompter(script()))
    assert "approves changes to roles" not in capsys.readouterr().out
    second = init_repo(tmp_path / "second")
    run(second, None, ScriptedPrompter(script(["security", "finance"])))
    assert "approves changes to roles" in capsys.readouterr().out


def test_roles_come_from_the_list_or_are_typed_and_the_list_shrinks_as_they_are_chosen(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(root, None, ScriptedPrompter(script(["security", "own:legal-ops", "hr"])))
    out = capsys.readouterr().out
    assert out.count("Which role owns risks") == 4  # three picks, then "Done"
    assert "Done" in out
    first = out.split("Which role owns risks")[1]
    assert "Security" in first and "Add your own" in first and "Done" not in first
    assert "Security" not in out.split("Which role owns risks")[2]
    assert list(model(RolesConfig, root, "roles.yaml").roles) == ["security", "legal-ops", "hr"]


def test_choosing_twenty_roles_ends_the_list_without_a_done(root: Path) -> None:
    picks = [slug for slug, _ in SAMPLE_ROLES] + [f"own:role-{n}" for n in range(11)]
    assert len(picks) == MAX_ROLES
    members = [f"user-{n}" for n in range(MAX_ROLES)]
    run(root, None, ScriptedPrompter(script(picks, members)))
    assert len(model(RolesConfig, root, "roles.yaml").roles) == MAX_ROLES


# -- answers brg can't use -----------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [CANARY, "owning-role", "owning-executive", "has space", "-lead", "x" * 65, "security"],
)
def test_a_role_name_that_is_not_allowed_is_asked_again(
    root: Path, capsys: pytest.CaptureFixture[str], bad: str
) -> None:
    answers = ["1", "1", "9", bad, "own-role", "10", "alice", "bob", "1", *EDGES, "main"]
    run(root, None, ScriptedPrompter(answers))
    assert "Write a role as lowercase letters" in capsys.readouterr().err
    assert list(model(RolesConfig, root, "roles.yaml").roles) == ["security", "own-role"]


def test_a_refused_role_name_is_never_printed(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = ["1", "1", "9", CANARY, "own-role", "10", "alice", "bob", "1", *EDGES, "main"]
    run(root, None, ScriptedPrompter(answers))
    captured = capsys.readouterr()
    never_shown(CANARY, captured.out, captured.err)


def test_three_bad_role_names_in_a_row_end_the_command_with_nothing_written(
    root: Path,
) -> None:
    answers = ["1", "9", CANARY, "x y", "-z"]
    with pytest.raises(TooManyAttemptsError):
        run(root, None, ScriptedPrompter(answers))
    assert written(root) == []


@pytest.mark.parametrize(
    "bad",
    [
        CANARY + "!",
        f"{TOKEN} and !",
        f"-{TOKEN}",
        f"{TOKEN}-",
        f"{TOKEN}--x",
        TOKEN + "x" * 40,
        ",".join(f"{TOKEN}-{n}" for n in range(MAX_MEMBERS + 1)),
    ],
)
def test_a_bad_list_of_usernames_is_asked_again_and_never_echoed(
    root: Path, capsys: pytest.CaptureFixture[str], bad: str
) -> None:
    run(
        root,
        None,
        ScriptedPrompter(["1", *role_answers(["security"]), bad, "alice", *EDGES, "main"]),
    )
    captured = capsys.readouterr()
    never_shown(bad, captured.out, captured.err)
    assert "GitHub usernames" in captured.err
    assert model(RolesConfig, root, "roles.yaml").roles["security"].members == ("alice",)


@pytest.mark.parametrize("bad", [",,,", ", ,", " , "])
def test_a_list_with_no_username_in_it_is_asked_again(
    root: Path, capsys: pytest.CaptureFixture[str], bad: str
) -> None:
    run(
        root,
        None,
        ScriptedPrompter(["1", *role_answers(["security"]), bad, "alice", *EDGES, "main"]),
    )
    assert "GitHub usernames" in capsys.readouterr().err
    assert model(RolesConfig, root, "roles.yaml").roles["security"].members == ("alice",)


@pytest.mark.parametrize(
    "edges",
    [
        ["0", "10", "20"],
        ["10", "10", "20"],
        ["30", "20", "10"],
        ["-1", "2", "3"],
        ["1e3", "2e3", "3e3"],
        ["1,000", "2,000", "3,000"],
        ["$100", "200", "300"],
        ["abc", "2", "3"],
        ["1" * 16, "2", "3"],
        ["1.1234567", "2", "3"],
    ],
)
def test_band_edges_the_schema_refuses_are_asked_again_as_a_set(
    root: Path, capsys: pytest.CaptureFixture[str], edges: list[str]
) -> None:
    answers = script(edges=[*edges, *EDGES])
    run(root, None, ScriptedPrompter(answers))
    err = capsys.readouterr().err
    assert "The edges must be dollar amounts above 0 that rise" in err
    assert model(AppetiteConfig, root, "appetite.yaml").default.medium_from == 100000


def test_a_refused_edge_is_never_printed(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(root, None, ScriptedPrompter(script(edges=[CANARY, "2", "3", *EDGES])))
    captured = capsys.readouterr()
    never_shown(CANARY, captured.out, captured.err)


def test_three_bad_sets_of_edges_end_the_command_with_nothing_written(root: Path) -> None:
    bad = ["0", "0", "0"] * 3
    with pytest.raises(TooManyAttemptsError):
        run(root, None, ScriptedPrompter(script(edges=bad, branch=None)))
    assert written(root) == []


# Each shape that is not a safe branch name, built around the token, with the sentence the person
# sees: the branch rule's, the prompter's for a character it can't write, or its length limit.
BRANCH_RULE = "Write a branch name such as main"
UNSAFE_CHARACTER = "That has a character brg can't write"
TOO_LONG = "Keep it to 255 characters."
BAD_BRANCHES = [
    (f'{TOKEN}"x', BRANCH_RULE),
    (f"{TOKEN}\\x", BRANCH_RULE),
    (f"-{TOKEN}", BRANCH_RULE),
    (f"{TOKEN}..x", BRANCH_RULE),
    (f"{TOKEN}@{{x", BRANCH_RULE),
    (f"${{{{ {TOKEN} }}}}", BRANCH_RULE),
    (f"$({TOKEN})", BRANCH_RULE),
    (f"{TOKEN}\nx", BRANCH_RULE),
    (f"{TOKEN}\u200bx", UNSAFE_CHARACTER),
    (TOKEN + "x" * 250, TOO_LONG),
]


@pytest.mark.parametrize(("bad", "sentence"), BAD_BRANCHES)
def test_a_default_branch_that_is_not_safe_is_asked_again_and_never_echoed(
    root: Path, capsys: pytest.CaptureFixture[str], bad: str, sentence: str
) -> None:
    run(root, None, ScriptedPrompter([*script(branch=bad), "trunk"]))
    captured = capsys.readouterr()
    never_shown(bad, captured.out, captured.err)
    assert sentence in captured.err
    assert model(BearingConfig, root, "bearing.yaml").default_branch == "trunk"


def test_three_bad_branch_names_end_the_command_with_nothing_written(root: Path) -> None:
    with pytest.raises(TooManyAttemptsError):
        run(root, None, ScriptedPrompter([*script(branch="-a"), "-b", "-c"]))
    assert written(root) == []


# -- the default branch --------------------------------------------------------------------


def test_the_flag_is_the_default_branch_and_nothing_is_asked(root: Path) -> None:
    prompter = ScriptedPrompter(script(branch=None))
    run(root, "develop", prompter)
    assert model(BearingConfig, root, "bearing.yaml").default_branch == "develop"
    assert 'branches: ["develop"]' in (root / ".github/workflows/bearing.yml").read_text()
    assert not any("default branch" in prompt for prompt in prompter.prompts)


def test_the_remote_heads_branch_is_used_when_there_is_no_flag(tmp_path: Path) -> None:
    repo = with_default_branch(tmp_path / "with-remote")
    prompter = ScriptedPrompter(script(branch=None))
    run(repo, None, prompter)
    assert model(BearingConfig, repo, "bearing.yaml").default_branch == "main"
    assert not any("default branch" in prompt for prompt in prompter.prompts)


def test_the_flag_beats_the_remote_head(tmp_path: Path) -> None:
    repo = with_default_branch(tmp_path / "with-remote")
    run(repo, "other", ScriptedPrompter(script(branch=None)))
    assert model(BearingConfig, repo, "bearing.yaml").default_branch == "other"


def test_a_repository_with_no_remote_head_is_asked(root: Path) -> None:
    prompter = ScriptedPrompter(script(branch="trunk"))
    run(root, None, prompter)
    assert prompter.prompts[-1] == "What is the default branch called?"
    assert model(BearingConfig, root, "bearing.yaml").default_branch == "trunk"


def test_a_remote_head_that_is_not_a_safe_branch_name_is_ignored_and_the_person_is_asked(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for ref in ("refs/remotes/upstream/main", "refs/remotes/origin/a..b", "refs/heads/main"):
        monkeypatch.setattr(init_command, "remote_head", lambda _folder, ref=ref: ref)
        assert init_command._default_branch(root) is None
    monkeypatch.setattr(init_command, "remote_head", lambda _folder: None)
    assert init_command._default_branch(root) is None


@pytest.mark.parametrize(
    "flag",
    [f'{TOKEN}"x', f"-{TOKEN}", f"{TOKEN}..x", TOKEN + "x" * 250, f"{TOKEN};x", f"{TOKEN} x"],
)
def test_a_bad_flag_is_refused_before_anything_is_asked_and_is_not_echoed(
    root: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    prompter = ScriptedPrompter([])
    with pytest.raises(InputError, match="--default-branch") as caught:
        run(root, flag, prompter)
    captured = capsys.readouterr()
    never_shown(flag, str(caught.value), captured.out, captured.err)
    assert prompter.prompts == []
    assert written(root) == []


def test_a_register_made_with_a_commit_lints_clean_with_the_default_branch_from_bearing_yaml(
    root: Path,
) -> None:
    run(root, None, ScriptedPrompter(script(branch="main")))
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "register")
    result = runner.invoke(app, ["lint", "--root", str(root), "--require-baseline"])
    assert result.exit_code == 0, result.output
    assert "0 errors, 0 warnings in 0 records checked" in result.output


# -- R2: the sample ------------------------------------------------------------------------


def test_the_sample_is_not_available_yet_and_writes_nothing(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prompter = ScriptedPrompter(["2", "1", "alice"])
    assert run(root, None, prompter) == 1
    assert "not available yet" in capsys.readouterr().out
    assert prompter.prompts == ["Enter a number"]
    assert written(root) == []


# -- R6: nothing is overwritten ------------------------------------------------------------


def make_taken(root: Path, kind: str) -> str:
    """Put one target in `root` the way `kind` says; returns the name `init` should report."""
    outside = root.parent / "outside"
    outside.mkdir(exist_ok=True)
    match kind:
        case "file":
            (root / "roles.yaml").write_text("mine\n")
            return "roles.yaml"
        case "empty record folder":
            (root / "risks").mkdir()
            return "risks"
        case "symlink":
            (root / "bearing.yaml").symlink_to(outside)
            return "bearing.yaml"
        case "dangling symlink":
            (root / "appetite.yaml").symlink_to(root.parent / "nowhere")
            return "appetite.yaml"
        case "symlinked record folder":
            (root / "issues").symlink_to(outside)
            return "issues"
        case "symlinked .github":
            (root / ".github").symlink_to(outside)
            return ".github"
        case "symlinked workflows":
            (root / ".github").mkdir()
            (root / ".github/workflows").symlink_to(outside)
            return ".github/workflows"
        case "workflow":
            (root / ".github/workflows").mkdir(parents=True)
            (root / ".github/workflows/bearing.yml").write_text("mine\n")
            return ".github/workflows/bearing.yml"
        case "codeowners":
            (root / ".github").mkdir()
            (root / ".github/CODEOWNERS").write_text("* @me\n")
            return ".github/CODEOWNERS"
        case "pull request template":
            (root / ".github").mkdir()
            (root / ".github/pull_request_template.md").write_text("mine\n")
            return ".github/pull_request_template.md"
    raise AssertionError(kind)


TAKEN = [
    "file",
    "empty record folder",
    "symlink",
    "dangling symlink",
    "symlinked record folder",
    "symlinked .github",
    "symlinked workflows",
    "workflow",
    "codeowners",
    "pull request template",
]


@pytest.mark.parametrize("kind", TAKEN)
def test_a_target_that_is_already_there_stops_init_before_the_first_question(
    root: Path, kind: str
) -> None:
    name = make_taken(root, kind)
    before = snapshot(root)
    prompter = ScriptedPrompter(script())
    with pytest.raises(RegisterExistsError, match=name):
        run(root, None, prompter)
    assert prompter.prompts == []
    assert snapshot(root) == before
    outside = root.parent / "outside"
    assert not outside.exists() or list(outside.iterdir()) == []


def test_init_over_an_existing_github_folder_keeps_what_is_in_it(root: Path) -> None:
    (root / ".github").mkdir()
    (root / ".github/FUNDING.yml").write_text("keep\n")
    (root / ".github/workflows").mkdir()
    (root / ".github/workflows/ci.yml").write_text("name: CI\n")
    run(root, None, ScriptedPrompter(script()))
    assert (root / ".github/FUNDING.yml").read_text() == "keep\n"
    assert (root / ".github/workflows/ci.yml").read_text() == "name: CI\n"
    assert (root / ".github/workflows/bearing.yml").is_file()


class Interfering(ScriptedPrompter):
    """A prompter that changes the folder after a given question, as another process might."""

    def __init__(self, answers: list[str], after: str, hook: Callable[[], None]) -> None:
        super().__init__(answers)
        self._after = after
        self._hook = hook

    def text(self, question: str, *, max_length: int = 500, required: bool = True) -> str:
        answer = super().text(question, max_length=max_length, required=required)
        if question == self._after:
            self._hook()
        return answer


def test_a_target_made_while_the_questions_are_asked_is_refused_by_the_second_check(
    root: Path,
) -> None:
    prompter = Interfering(
        script(branch="main"),
        "What is the default branch called?",
        lambda: (root / "roles.yaml").write_text("made meanwhile\n"),
    )
    with pytest.raises(RegisterExistsError, match=re.escape("roles.yaml")) as caught:
        run(root, None, prompter)
    assert not isinstance(caught.value, InitChangedError)
    assert written(root) == ["roles.yaml"]
    assert (root / "roles.yaml").read_text() == "made meanwhile\n"


def test_a_target_made_after_the_second_check_is_not_overwritten_and_the_run_is_undone(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = RegisterFs.require_free_targets
    calls = {"n": 0}

    def check_then_interfere(self: RegisterFs) -> None:
        """The first check is the command's, the second the writer's; the file appears right
        after the second, so only the writer's O_EXCL create can stop it being overwritten."""
        calls["n"] += 1
        real(self)
        if calls["n"] == 2:
            (root / "appetite.yaml").write_text("made later\n")

    monkeypatch.setattr(RegisterFs, "require_free_targets", check_then_interfere)
    with pytest.raises(InitChangedError, match=re.escape("appetite.yaml")):
        run(root, None, ScriptedPrompter(script()))
    assert written(root) == ["appetite.yaml"]
    assert (root / "appetite.yaml").read_text() == "made later\n"


@pytest.mark.parametrize("step", range(1, 16))
def test_a_failure_while_writing_leaves_the_folder_as_it_was(
    root: Path, monkeypatch: pytest.MonkeyPatch, step: int
) -> None:
    (root / "README.md").write_text("mine\n")
    before = snapshot(root)
    count = {"n": 0}
    real_file, real_folder = RegisterFs._create_file, RegisterFs._make_folder

    def failing(real: Callable[..., Any]) -> Callable[..., Any]:
        def inner(*args: Any, **kwargs: Any) -> Any:
            count["n"] += 1
            if count["n"] == step:
                raise KeyboardInterrupt
            return real(*args, **kwargs)

        return inner

    monkeypatch.setattr(RegisterFs, "_create_file", staticmethod(failing(real_file)))
    monkeypatch.setattr(RegisterFs, "_make_folder", staticmethod(failing(real_folder)))
    with pytest.raises(PromptCancelledError, match="nothing was written"):
        run(root, None, ScriptedPrompter(script()))
    assert snapshot(root) == before


def test_a_second_init_is_refused_and_changes_nothing(root: Path) -> None:
    run(root, None, ScriptedPrompter(script()))
    before = snapshot(root)
    with pytest.raises(RegisterExistsError, match=re.escape("bearing.yaml")):
        run(root, None, ScriptedPrompter(script()))
    assert snapshot(root) == before


# -- where init runs -----------------------------------------------------------------------


def test_a_folder_that_is_no_repository_is_refused_with_nothing_asked_or_written(
    tmp_path: Path,
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    prompter = ScriptedPrompter(script())
    with pytest.raises(InputError, match="top of a git working tree"):
        run(plain, None, prompter)
    assert prompter.prompts == []
    assert written(plain) == []


def test_a_subfolder_of_a_repository_is_refused_with_nothing_asked_or_written(
    root: Path,
) -> None:
    sub = root / "register"
    sub.mkdir()
    prompter = ScriptedPrompter(script())
    with pytest.raises(InputError, match="top of a git working tree"):
        run(sub, None, prompter)
    assert prompter.prompts == []
    assert written(root) == ["register"]


def test_a_missing_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="can't be opened"):
        run(tmp_path / "missing", None, ScriptedPrompter(script()))


def test_a_branch_that_already_has_commits_is_fine(root: Path) -> None:
    (root / "README.md").write_text("hello\n")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "first")
    assert run(root, None, ScriptedPrompter(script())) == 0
    assert (root / "bearing.yaml").is_file()


# -- stopping ------------------------------------------------------------------------------


@pytest.mark.parametrize("keep", range(0, 11))
def test_ending_the_questions_at_any_point_writes_nothing(root: Path, keep: int) -> None:
    answers = script(["security", "finance"], governance="2", branch="main")
    with pytest.raises(PromptCancelledError, match="nothing was written"):
        run(root, None, ScriptedPrompter(answers[:keep]))
    assert written(root) == []


# -- no commit, no push, no network ---------------------------------------------------------


def test_init_runs_only_read_only_git_and_makes_no_commit(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[list[str]] = []
    real_run = subprocess.run

    def recorder(args: list[str], **kwargs: Any) -> Any:
        recorded.append(list(args))
        return real_run(args, **kwargs)

    monkeypatch.setattr(
        git_module,
        "subprocess",
        types.SimpleNamespace(**{**vars(subprocess), "run": recorder}),
    )
    run(root, None, ScriptedPrompter(script()))
    subcommands = {args[3] for args in recorded}
    assert subcommands <= {"rev-parse", "symbolic-ref"}
    assert subcommands
    head = run_process(
        ["git", "rev-parse", "--verify", "--quiet", "HEAD"],
        cwd=root,
        env=environment(),
        capture_output=True,
        check=False,
    )
    assert head.returncode != 0  # no commit
    status = git(root, "status", "--porcelain")
    assert "bearing.yaml" in status  # left untracked, for the person to commit


# -- what is said --------------------------------------------------------------------------


def test_the_closing_text_lists_what_is_left_and_says_the_files_go_in_by_pull_request(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(root, None, ScriptedPrompter(script(branch="trunk")))
    out = capsys.readouterr().out
    assert "Review the approvers in roles.yaml" in out
    assert (
        "Low and Medium start as the owning role; High and Critical start as the governance" in out
    )
    assert "Make the `lint` and `gitleaks` checks required" in out
    assert 'In the ruleset for "trunk", turn on "Require branches to be up to date' in out
    assert '"Require review from Code Owners"' in out
    assert (
        "The new files must reach the default branch through a pull request. "
        "brg did not commit or push."
    ) in out
    assert "runs once v0.1 is published" in out
    for name in (
        "bearing.yaml",
        "roles.yaml",
        "appetite.yaml",
        ".github/workflows/bearing.yml",
        ".github/CODEOWNERS",
        ".github/pull_request_template.md",
    ):
        assert f"  {name}\n" in out


def test_the_log_holds_only_the_command_and_the_exit_code(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    patch_terminal(monkeypatch, script(members=[f"{TOKEN}-user"], branch=f"{TOKEN}-branch"))
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 0, result.output
    events = [json.loads(line) for line in result.output.splitlines() if line.startswith("{")]
    done = [event for event in events if event["event"] == "init_finished"]
    assert len(done) == 1
    assert set(done[0]) == {
        "time",
        "level",
        "logger",
        "request_id",
        "event",
        "command",
        "exit_code",
    }
    logged = "\n".join(line for line in result.output.splitlines() if line.startswith("{"))
    assert logged
    never_shown(f"{TOKEN}-user", logged)
    never_shown(f"{TOKEN}-branch", logged)


# -- the command line ----------------------------------------------------------------------


def test_the_command_line_writes_the_register_and_exits_0(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, script())
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 0, result.output
    assert "The new files must reach the default branch through a pull request." in result.output
    assert (root / "roles.yaml").is_file()


def test_the_command_line_takes_the_branch_flag(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, script(branch=None))
    result = runner.invoke(app, ["init", "--root", str(root), "--default-branch", "develop"])
    assert result.exit_code == 0, result.output
    assert 'branches: ["develop"]' in (root / ".github/workflows/bearing.yml").read_text()


def test_the_command_line_without_a_terminal_exits_2_and_writes_nothing(root: Path) -> None:
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 2
    assert "needs a terminal" in result.output
    assert "Traceback" not in result.output
    assert written(root) == []


def test_the_command_line_refuses_an_existing_target_with_exit_2(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "roles.yaml").write_text("mine\n")
    patch_terminal(monkeypatch, script())
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 2
    assert "brg init: roles.yaml: already exists; brg init changed nothing" in result.output
    assert (root / "roles.yaml").read_text() == "mine\n"


def test_the_command_line_refuses_a_subfolder_with_exit_2(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = root / "sub"
    sub.mkdir()
    patch_terminal(monkeypatch, script())
    result = runner.invoke(app, ["init", "--root", str(sub)])
    assert result.exit_code == 2
    assert "top of a git working tree" in result.output


def test_the_command_line_sample_choice_exits_1(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, ["2"])
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 1
    assert "not available yet" in result.output
    assert written(root) == []


def test_the_command_line_exits_130_when_the_person_stops(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, ["1", "1"])
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 130
    assert "cancelled; nothing was written" in result.output
    assert written(root) == []


def test_the_command_line_exits_2_after_three_unusable_answers_and_does_not_echo_them(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, ["1", "9", CANARY, CANARY + "1", CANARY + "2"])
    result = runner.invoke(app, ["init", "--root", str(root)])
    assert result.exit_code == 2
    never_shown(CANARY, result.output)
    assert written(root) == []


def test_the_command_line_does_not_echo_a_bad_branch_flag(root: Path) -> None:
    result = runner.invoke(app, ["init", "--root", str(root), "--default-branch", CANARY + '"'])
    assert result.exit_code == 2
    never_shown(CANARY, result.output)


def test_the_command_is_listed_in_the_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert "init" in result.output
    assert "Set up an empty register" in runner.invoke(app, ["init", "--help"]).output


def test_the_logged_failure_carries_only_the_command_the_code_and_the_type(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "roles.yaml").write_text("mine\n")
    patch_terminal(monkeypatch, script())
    result = runner.invoke(app, ["init", "--root", str(root)])
    events = [json.loads(line) for line in result.output.splitlines() if line.startswith("{")]
    failed = [event for event in events if event.get("event") == "command_failed"]
    assert len(failed) == 1
    assert failed[0]["command"] == "init"
    assert failed[0]["exit_code"] == 2
    assert failed[0]["error_type"] == "RegisterExistsError"
