"""`brg new`, the issue path end to end (R18, R21 to R23, R25, R26, R27): the four answers, the
optional fix-by date and ticket link, the dates, the link checks, the root-cause chain, linking to a
risk, what is written and printed, what is never echoed, and that nothing is written until the last
answer is in."""

from datetime import date
from pathlib import Path

import pytest
from _canary import TOKEN, never_shown
from _git import git
from _new_setup import (
    BRANCH,
    CHAIN,
    ISSUE_FILE,
    ISSUE_TITLE,
    ISSUE_WHAT,
    RISK_FILE,
    TODAY,
    StopAt,
    files,
    go,
    issue_answers,
    make_root,
    seed_risk,
    written,
)

from bearing_register.commands.new import run
from bearing_register.core import triage
from bearing_register.errors import PromptCancelledError, TooManyAttemptsError
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.runner import exit_status, lint
from bearing_register.prompts import ScriptedPrompter
from bearing_register.register import parse_file
from bearing_register.schema.common import plain_tree
from bearing_register.schema.issue import Issue
from bearing_register.yamlio.loader import load_mapping

LEVELS = "likelihood moderate, impact high"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_root(tmp_path)


@pytest.fixture
def with_risk(root: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    seed_risk(root)
    capsys.readouterr()
    return root


def issue_tree(folder: Path) -> dict[str, object]:
    tree = plain_tree(load_mapping((folder / "issues" / ISSUE_FILE).read_bytes()))
    assert isinstance(tree, dict)
    return tree


def lint_counts(folder: Path) -> tuple[int, int, int]:
    result = lint(folder, BaselineOptions(None, True))
    return result.errors, result.warnings, result.records


# -- the answers and the file -----------------------------------------------------------------


def test_an_issue_linked_to_a_risk_is_written(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prompter = ScriptedPrompter(issue_answers(occurred="2026-12-03", fix_by="2026-12-31"))
    assert run(with_risk, TODAY, None, prompter) == 0
    assert list(written(with_risk, "issues")) == [ISSUE_FILE]
    assert issue_tree(with_risk) == {
        "id": "I-0001",
        "status": "open",
        "title": ISSUE_TITLE,
        "what_happened": ISSUE_WHAT,
        "occurred_on": "2026-12-03",
        "owner": "engineering",
        "created": "2026-12-20",
        "risks": ("R-0001",),
        "root_cause": {"causes": (CHAIN[0],), "status": "actionable"},
        "fix_by": "2026-12-31",
    }
    parsed = parse_file(Issue, (with_risk / "issues" / ISSUE_FILE).read_bytes())
    assert isinstance(parsed.result, Issue)
    assert prompter.prompts[1:] == [
        "1/4 Title: what went wrong, in a few words",
        "2/4 What happened? A few sentences: what went wrong, and what it affected.",
        "3/4 When did it happen? (YYYY-MM-DD, Enter for today)",
        "Enter a number",
        "Fix-by date, optional (YYYY-MM-DD, Enter to skip)",
        "Incident or ticket link, optional (https, Enter to skip)",
        "Step 1 of up to 5: What caused this?",
        "Can someone act on this directly? (y/n)",
        "Enter a number",
    ]
    out = capsys.readouterr().out
    assert out.splitlines()[-3:] == [
        f"Created issues/{ISSUE_FILE}",
        "  status open · linked to R-0001 · root cause actionable, 1 step",
        "Next: commit it on this branch and open a pull request. brg lint checks it there.",
    ]
    assert "4/4 Owning role, from roles.yaml\n  1. engineering\n  2. security\n" in out


def test_the_issue_and_its_risk_lint_clean_and_the_risk_file_is_untouched(with_risk: Path) -> None:
    before = (with_risk / "risks" / RISK_FILE).read_bytes()
    go(with_risk, issue_answers())
    assert (with_risk / "risks" / RISK_FILE).read_bytes() == before  # R26: only the new file
    assert sorted(files(with_risk)) == sorted(
        [
            "bearing.yaml",
            "roles.yaml",
            "appetite.yaml",
            f"risks/{RISK_FILE}",
            f"issues/{ISSUE_FILE}",
        ]
    )
    assert lint_counts(with_risk) == (0, 0, 2)
    assert exit_status(lint(with_risk, BaselineOptions(None, True))) == 0


def test_the_owner_can_only_be_a_role_from_roles_yaml(with_risk: Path) -> None:
    for pick in ("3", "0", "-1", "admin"):
        before = files(with_risk)
        with pytest.raises(TooManyAttemptsError):
            go(with_risk, [*issue_answers()[:4], pick, pick, pick])
        assert files(with_risk) == before
    go(with_risk, issue_answers(role="2"))
    assert 'owner: "security"\n' in written(with_risk, "issues")[ISSUE_FILE]


def test_an_issue_id_follows_the_highest_one_in_the_tree_and_the_default_branch(
    with_risk: Path,
) -> None:
    (with_risk / "issues").mkdir()
    stub = "id: I-0007\nstatus: open\ntitle: Old\nwhat_happened: x\noccurred_on: 2026-01-01\n"
    (with_risk / "issues" / "I-0007-old.yaml").write_text(
        stub + "owner: security\ncreated: 2026-01-01\n"
    )
    go(with_risk, issue_answers())
    assert "issues/I-0008-backups-failed-for-three-nights.yaml" in files(with_risk)


def test_the_title_and_what_happened_are_held_to_their_limits(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    long_what = "x" * 4000
    given = issue_answers(title="t" * 200, what=long_what)
    given[1:3] = ["t" * 201, "t" * 200, "y" * 4001, long_what]
    go(with_risk, given)
    err = capsys.readouterr().err
    assert "Keep it to 200 characters." in err
    assert "Keep it to 4000 characters." in err


# -- dates (R18) ---------------------------------------------------------------------------------


def test_enter_at_the_date_means_today(with_risk: Path) -> None:
    go(with_risk, issue_answers(occurred=""))
    assert "occurred_on: 2026-12-20\n" in written(with_risk, "issues")[ISSUE_FILE]


@pytest.mark.parametrize("given", ["2026-12-20", "2024-02-29", "2000-01-01"])
def test_a_real_date_not_after_today_is_taken(with_risk: Path, given: str) -> None:
    go(with_risk, issue_answers(occurred=given))
    assert f"occurred_on: {given}\n" in written(with_risk, "issues")[ISSUE_FILE]


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ("2026-12-21", triage.AFTER_TODAY),
        ("2999-01-01", triage.AFTER_TODAY),
        ("2026-13-01", triage.NOT_A_DATE),
        ("2026-02-30", triage.NOT_A_DATE),
        ("2025-02-29", triage.NOT_A_DATE),
        ("20261220", triage.NOT_A_DATE),
        ("2026/12/20", triage.NOT_A_DATE),
        ("26-12-20", triage.NOT_A_DATE),
        ("\uff12\uff10\uff12\uff16-\uff11\uff12-\uff12\uff10", triage.NOT_A_DATE),  # full-width
        ("today", triage.NOT_A_DATE),
        (f"-{TOKEN}", triage.NOT_A_DATE),
    ],
)
def test_a_date_brg_cannot_use_is_asked_again_and_never_echoed(
    with_risk: Path, given: str, message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    go(with_risk, [*issue_answers()[:3], given, "2026-12-01", *issue_answers()[4:]])
    captured = capsys.readouterr()
    assert message in captured.err
    if TOKEN in given:
        never_shown(given, captured.out, captured.err)
    assert "occurred_on: 2026-12-01\n" in written(with_risk, "issues")[ISSUE_FILE]


def test_the_fix_by_date_is_optional_and_must_be_today_or_later(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go(with_risk, issue_answers(fix_by=""))
    assert "fix_by" not in written(with_risk, "issues")[ISSUE_FILE]
    (with_risk / "issues" / ISSUE_FILE).unlink()
    capsys.readouterr()
    given = issue_answers()
    given[5:6] = ["2026-12-19", "soon", "2026-12-20"]
    go(with_risk, given)
    err = capsys.readouterr().err
    assert triage.BEFORE_TODAY in err
    assert triage.NOT_A_DATE in err
    assert "fix_by: 2026-12-20\n" in written(with_risk, "issues")[ISSUE_FILE]


def test_the_date_follows_the_clock_it_was_given(with_risk: Path) -> None:
    run(with_risk, date(2027, 1, 31), None, ScriptedPrompter(issue_answers()))
    text = written(with_risk, "issues")[ISSUE_FILE]
    assert "created: 2027-01-31\n" in text
    assert "occurred_on: 2027-01-31\n" in text


# -- the ticket link (R18) -----------------------------------------------------------------------


def test_a_ticket_link_is_optional_and_is_kept(with_risk: Path) -> None:
    go(with_risk, issue_answers(ticket=""))
    assert "ticket_url" not in written(with_risk, "issues")[ISSUE_FILE]
    (with_risk / "issues" / ISSUE_FILE).unlink()
    go(with_risk, issue_answers(ticket="https://tickets.example.org/INC-42"))
    assert "https://tickets.example.org/INC-42" in written(with_risk, "issues")[ISSUE_FILE]
    assert lint_counts(with_risk) == (0, 0, 2)


@pytest.mark.parametrize(
    "link",
    [
        f"http://{TOKEN}.example.org/x",
        f"https://user:{TOKEN}@example.org/x",
        f"https://bit.ly/{TOKEN}",
        f"https://2130706433/{TOKEN}",
        f"https://EXAMPLE.org/{TOKEN}",
        f"javascript:{TOKEN}",
        f"{TOKEN}.example.org/ticket",
        f"https://example.org/{TOKEN} two",
    ],
)
def test_a_ticket_link_lint_would_refuse_is_asked_again_and_never_echoed(
    with_risk: Path, link: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = issue_answers(ticket=link)
    given[6:7] = [link, "https://tickets.example.org/INC-42"]
    go(with_risk, given)
    captured = capsys.readouterr()
    assert triage.NOT_A_LINK in captured.err
    never_shown(link, captured.out, captured.err)
    assert lint_counts(with_risk) == (0, 0, 2)


def test_a_third_refused_ticket_link_writes_nothing_and_echoes_nothing(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = files(with_risk)
    link = f"http://{TOKEN}.example.org/x"
    with pytest.raises(TooManyAttemptsError) as caught:
        go(with_risk, [*issue_answers()[:6], link, link, link])
    assert files(with_risk) == before
    captured = capsys.readouterr()
    never_shown(link, str(caught.value), captured.out, captured.err)


def test_a_punycode_link_is_kept_and_reported_as_a_warning(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    link = "https://" + "".join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440))) + ".com/t"
    go(with_risk, issue_answers(ticket=link))
    out = capsys.readouterr().out
    assert "BRG-W407" in out
    assert "ticket_url" in out
    never_shown(link, out)
    assert lint_counts(with_risk) == (0, 1, 2)


# -- free text may not hold a link lint refuses --------------------------------------------------


@pytest.mark.parametrize("where", ["title", "what", "cause", "reason"])
def test_a_link_lint_refuses_inside_a_text_answer_is_asked_again(
    with_risk: Path, where: str, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = f"See http://{TOKEN}.example.org/x for the details"
    good = "See the ticket for the details"
    if where == "title":
        given = issue_answers()
        given[1:2] = [bad, ISSUE_TITLE]
    elif where == "what":
        given = issue_answers()
        given[2:3] = [bad, ISSUE_WHAT]
    elif where == "cause":
        given = issue_answers(chain=[bad, CHAIN[0], "y"])
    else:
        given = issue_answers(link=["3", bad, good])
    go(with_risk, given)
    captured = capsys.readouterr()
    assert "That has a link brg can't accept" in captured.err
    never_shown(bad, captured.out, captured.err)
    assert lint_counts(with_risk) == (0, 0, 2)


# -- the root-cause chain (R21 to R23) -----------------------------------------------------------


def test_a_question_mark_ends_the_chain_and_the_issue_is_saved_for_follow_up(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go(with_risk, issue_answers(chain=["The check was skipped", "n", "?"]))
    assert issue_tree(with_risk)["root_cause"] == {
        "causes": ("The check was skipped",),
        "status": "follow_up",
    }
    out = capsys.readouterr().out.splitlines()
    assert out[-2] == "  status open · linked to R-0001 · root cause follow up, 1 step"
    assert out[-1].startswith("Next: the root-cause chain is marked for follow-up.")
    assert lint_counts(with_risk) == (0, 0, 2)


def test_a_question_mark_at_step_one_keeps_an_empty_chain(with_risk: Path) -> None:
    go(with_risk, issue_answers(chain=["?"]))
    assert issue_tree(with_risk)["root_cause"] == {"causes": (), "status": "follow_up"}
    assert lint_counts(with_risk) == (0, 0, 2)


def test_the_fifth_answer_ends_the_chain_as_the_step_limit(with_risk: Path) -> None:
    chain = ["one", "n", "two", "n", "three", "n", "four", "n", "five"]
    go(with_risk, issue_answers(chain=chain))
    assert issue_tree(with_risk)["root_cause"] == {
        "causes": ("one", "two", "three", "four", "five"),
        "status": "step_limit",
    }


# -- linking to a risk (R25, R26) ----------------------------------------------------------------


def two_more_risks(folder: Path) -> None:
    seed_risk(folder, "Backups are deleted by a mistaken script")
    seed_risk(folder, "Payroll data leaks through a shared drive")


def test_the_closest_three_risks_are_offered_with_their_levels_best_first(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_risk(root, "Payroll data leaks through a shared drive")
    seed_risk(root, "Backups are deleted by a mistaken script")
    seed_risk(root, "Backups cannot be restored after an outage")
    seed_risk(root, "Phishing email tricks a clerk")
    capsys.readouterr()
    go(root, issue_answers(link=["1"]))
    out = capsys.readouterr().out
    assert (
        "Which risk does this belong to?\n"
        f"  1. R-0003 · Backups cannot be restored after an outage · {LEVELS}\n"
        f"  2. R-0002 · Backups are deleted by a mistaken script · {LEVELS}\n"
        f"  3. R-0001 · Payroll data leaks through a shared drive · {LEVELS}\n"
        "  4. Another risk, by ID\n"
        "  5. No risk applies\n"
    ) in out
    assert issue_tree(root)["risks"] == ("R-0003",)


def test_another_risk_can_be_typed_by_id_if_it_is_an_active_risk(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for title in ("a", "b", "c", "Phishing email tricks a clerk"):
        seed_risk(root, title)
    capsys.readouterr()
    go(root, issue_answers(link=["4", "R-0009", "r-0004", "R-0004"]))
    err = capsys.readouterr().err
    assert err.count(triage.NOT_A_RISK) == 2
    assert issue_tree(root)["risks"] == ("R-0004",)


def test_a_risk_id_that_does_not_exist_is_never_accepted_or_echoed(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ghost = f"R-{TOKEN}"
    before = files(with_risk)
    with pytest.raises(TooManyAttemptsError):
        go(with_risk, issue_answers(link=["2", ghost, "R-0002", "R-0099"]))
    assert files(with_risk) == before
    captured = capsys.readouterr()
    never_shown(ghost, captured.out, captured.err)


def test_no_risk_applies_needs_a_reason_and_writes_no_risks_field(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reason = "No risk record covers backups yet."
    go(with_risk, issue_answers(link=["3", "", reason]))
    assert "This can't be empty." in capsys.readouterr().err
    tree = issue_tree(with_risk)
    assert tree["no_risk_reason"] == reason
    assert "risks" not in tree
    assert lint_counts(with_risk) == (0, 0, 2)


def test_no_risk_applies_with_three_empty_reasons_writes_nothing(with_risk: Path) -> None:
    before = files(with_risk)
    with pytest.raises(TooManyAttemptsError):
        go(with_risk, issue_answers(link=["3", "", "", ""]))
    assert files(with_risk) == before


def test_with_no_risk_in_the_register_it_goes_straight_to_the_reason(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prompter = ScriptedPrompter(issue_answers(link=["Nothing covers it yet."]))
    assert run(root, TODAY, None, prompter) == 0
    out = capsys.readouterr().out
    assert triage.NO_RISKS_TO_LINK in out
    assert "Which risk does this belong to?" not in out
    assert prompter.prompts[-1] == triage.REASON_QUESTION
    assert (
        "  status open · no risk linked, reason recorded · root cause actionable, 1 step\n" in out
    )
    assert lint_counts(root) == (0, 0, 1)


def hand_risk(folder: Path, number: int, status: str, title: str) -> None:
    (folder / "risks").mkdir(exist_ok=True)
    (folder / "risks" / f"R-{number:04d}-hand.yaml").write_text(
        f"id: R-{number:04d}\ntype: threat\nstatus: {status}\ntitle: {title}\n"
        'what_could_happen: "Because a, b, so c."\nowner: security\nlikelihood: low\n'
        "impact: low\nhorizon_months: 12\ncreated: 2026-12-01\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("status", ["closed", "superseded"])
def test_a_closed_or_superseded_risk_is_not_offered(
    root: Path, status: str, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_risk(root, 5, status, ISSUE_TITLE)
    capsys.readouterr()
    assert go(root, issue_answers(link=["Nothing covers it yet."])) == 0
    out = capsys.readouterr().out
    assert triage.NO_RISKS_TO_LINK in out
    assert "R-0005" not in out
    assert "no_risk_reason" in written(root, "issues")[ISSUE_FILE]


@pytest.mark.parametrize("status", ["closed", "superseded"])
def test_a_closed_risk_cannot_be_typed_by_id_either(
    root: Path, status: str, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_risk(root, 5, status, "Old closed risk")
    hand_risk(root, 6, "active", "Open risk")
    capsys.readouterr()
    go(root, issue_answers(link=["2", "R-0005", "R-0006"]))
    assert triage.NOT_A_RISK in capsys.readouterr().err
    assert issue_tree(root)["risks"] == ("R-0006",)


def test_a_risk_with_a_character_the_terminal_would_act_on_is_listed_by_its_id_alone(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hidden = "Backups ‮evil‬ fail"
    hand_risk(root, 5, "active", hidden)
    capsys.readouterr()
    go(root, issue_answers(link=["1"]))
    out = capsys.readouterr().out
    assert "  1. R-0005 · likelihood low, impact low\n" in out
    assert "‮" not in out
    assert "R-0005" in written(root, "issues")[ISSUE_FILE]


def test_a_risk_only_on_the_default_branch_tip_is_not_offered(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(root, "checkout", "--quiet", "main")
    hand_risk(root, 5, "active", "Only on main")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "a risk on main")
    git(root, "checkout", "--quiet", BRANCH)
    capsys.readouterr()
    assert not (root / "risks").exists()
    prompter = ScriptedPrompter(issue_answers(link=["Nothing covers it yet."]))
    assert run(root, TODAY, None, prompter) == 0
    assert triage.NO_RISKS_TO_LINK in capsys.readouterr().out
    assert "no_risk_reason" in written(root, "issues")[ISSUE_FILE]


# -- cancelling anywhere writes nothing ----------------------------------------------------------


def test_stopping_at_any_question_writes_nothing(with_risk: Path) -> None:
    full = issue_answers(
        occurred="2026-12-03", fix_by="2026-12-31", ticket="https://tickets.example.org/INC-42"
    )
    before = files(with_risk)
    for stop in range(len(full)):
        with pytest.raises(PromptCancelledError):
            run(with_risk, TODAY, None, StopAt(full, stop))
        assert files(with_risk) == before, stop
    assert go(with_risk, full) == 0


def test_stopping_in_the_linking_question_or_the_reason_writes_nothing(with_risk: Path) -> None:
    before = files(with_risk)
    everything_before_the_link = issue_answers(link=[])
    for link in ([], ["3"]):
        with pytest.raises(PromptCancelledError):
            go(with_risk, [*everything_before_the_link, *link])
        assert files(with_risk) == before


# -- warnings ------------------------------------------------------------------------------------


def test_a_text_warning_names_the_field_and_never_the_text(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = f"Write to {TOKEN}.person@example.org about it"
    go(with_risk, issue_answers(what=secret))
    out = capsys.readouterr().out
    assert "BRG-W420" in out
    assert "what_happened" in out
    never_shown(secret, out)
    assert lint_counts(with_risk) == (0, 1, 2)


def test_a_cause_with_a_warning_is_named_by_its_position(
    with_risk: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go(with_risk, issue_answers(chain=[f"Ask {TOKEN}.person@example.org", "y"]))
    out = capsys.readouterr().out
    assert "root_cause.causes[0]" in out
    never_shown(f"{TOKEN}.person@example.org", out)
