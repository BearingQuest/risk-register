"""The walkthrough's scenarios, as data: what to wait for, what to type, what must be true after.

A scenario is a name, a starting folder (`setup`), one or more runs of `brg`, and the checks that
follow. A run is a list of steps; a step waits for text on the screen and then types an answer,
Enter alone (`""`), Ctrl-C, or nothing. The wording below is what a person sees: when a question
changes, this is where the walkthrough fails, and a PR that adds or changes a question changes the
scenario with it. All answers are invented. A canary (`brgzq9`, see `tests/_canary.py`) is typed as
a secret answer, so the transcript marks it by length only, and each canary is asserted absent from
the whole transcript.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from _canary import TOKEN

from walkthrough.ptydriver import CTRL_C, STEP_TIMEOUT, Key, Pattern

EMPTY = "empty repository"
SUBFOLDER = "empty repository, run from a subfolder"
TEMPLATE_MAIN = "register from the full brg init run, on main"
TEMPLATE_BRANCH = "register from the full brg init run, on a feature branch"
RISK_MAIN = "register with R-0001 (identified) on main, on a feature branch"
BRANCH = "feat/new-record"
CHOICE_PROMPT = "Enter a number: "


@dataclass(frozen=True)
class Step:
    """Wait for each pattern in order, then type `send` ("" is Enter alone; None types nothing)."""

    expect: tuple[Pattern, ...]
    send: str | Key | None = None
    secret: bool = False
    timeout: float = STEP_TIMEOUT


@dataclass(frozen=True)
class Run:
    """One start of `brg`. `absent` is text that must never appear on the screen."""

    argv: tuple[str, ...]
    steps: tuple[Step, ...]
    exit_code: int
    absent: tuple[str, ...] = ()
    cwd: str = "."


@dataclass(frozen=True)
class Command:
    """A command run after the scenario, not in a terminal: its exit code and last output line."""

    argv: tuple[str, ...]
    exit_code: int
    last_line: str


@dataclass(frozen=True)
class Land:
    """Not a run of `brg`: commit the working tree, bring `main` up to it and start a new branch.

    `brg edit` judges a status move against the default branch's merge-base, so a second move needs
    the first to be on the default branch, as it is once the pull request is merged."""


@dataclass(frozen=True)
class Rewrite:
    """Not a run of `brg`: change a file in the working tree by hand (`old` must be in it)."""

    path: str
    old: str
    new: str


@dataclass(frozen=True)
class Create:
    """Not a run of `brg`: add a file by hand, one `brg` cannot write yet (an acceptance)."""

    path: str
    text: str


@dataclass(frozen=True)
class Mainline:
    """Not a run of `brg`: another branch's file reaches `main` while this branch keeps its own.
    The working tree is committed on this branch, the file is committed on `main`, and HEAD comes
    back here. It is how two branches come to hold one ID (`brg renumber`)."""

    path: str
    text: str


# What a scenario does, in order: runs of brg, commands that follow it, and the hand edits between.
Action = Run | Command | Land | Rewrite | Create | Mainline


@dataclass(frozen=True)
class Scenario:
    name: str
    setup: str
    runs: tuple[Action, ...]
    must_exist: tuple[str, ...] = ()  # paths or globs, relative to the folder
    must_not_exist: tuple[str, ...] = ()
    unchanged: bool = False  # no file outside .git differs from what the setup left
    after: tuple[Command, ...] = ()
    canaries: tuple[str, ...] = ()  # never in the transcript

    @property
    def needs_template(self) -> bool:
        return self.setup in (TEMPLATE_MAIN, TEMPLATE_BRANCH, RISK_MAIN)


# -- step helpers ---------------------------------------------------------------------------------


def see(*patterns: Pattern) -> Step:
    return Step(patterns)


def choice(question: str, answer: str, *lines: str, secret: bool = False) -> Step:
    """A numbered question: its text, any lines to check, then the prompt, then the answer."""
    return Step((question, *lines, CHOICE_PROMPT), answer, secret)


def text(question: str, answer: str, *, secret: bool = False) -> Step:
    return Step((f"{question}: ",), answer, secret)


def confirm(question: str, answer: str) -> Step:
    return Step((f"{question} (y/n): ",), answer)


def refused(refusal: str, prompt: str, answer: str, *, secret: bool = False) -> Step:
    """A refusal sentence, then the same question asked again."""
    return Step((refusal, prompt), answer, secret)


def cancel(*prompt: Pattern) -> Step:
    return Step(prompt, CTRL_C)


# -- brg init -------------------------------------------------------------------------------------

START = choice(
    "Start an empty register, or copy the sample?",
    "1",
    "  1. Start empty",
    "  2. Copy the Lantern Bay sample",
)
ROLE_QUESTION = "Which role owns risks in this register?"
LATER_ROLE_QUESTION = "Which other role owns risks? Choose Done when the list is complete."
REGISTER_FILES = (
    "bearing.yaml",
    "roles.yaml",
    "appetite.yaml",
    ".github/workflows/bearing.yml",
    ".github/CODEOWNERS",
    ".github/pull_request_template.md",
    "risks",
    "issues",
    "findings",
    "controls",
    "acceptances",
)
INIT_FULL = Run(
    ("init",),
    (
        START,
        choice(ROLE_QUESTION, "1", "  1. Security", "  9. Risk Committee", "  10. Add your own"),
        choice(LATER_ROLE_QUESTION, "4", "  1. IT Operations", "  4. Finance", "  9. Add your own"),
        choice(LATER_ROLE_QUESTION, "9", "  8. Add your own", "  9. Done"),
        text("GitHub usernames of the security role, separated by commas", "alice-dev, bob"),
        text("GitHub usernames of the finance role, separated by commas", "carol"),
        choice(
            "Which role is the governance role? It approves changes to roles, appetite and "
            "mode, and the High and Critical tiers.",
            "1",
            "  1. security",
            "  2. finance",
        ),
        text("Where does Medium start? Loss in dollars, such as 100000", "100000"),
        text("Where does High start? Above that, such as 1000000", "1000000"),
        text("Where does Critical start? Above that, such as 5000000", "5000000"),
        text("What is the default branch called?", "main"),
        see(
            "Wrote:",
            "  bearing.yaml",
            "  roles.yaml",
            "  appetite.yaml",
            "Before the first risk:",
            "brg did not commit or push.",
            "It can only run once that version is on PyPI.",
        ),
    ),
    0,
)

CANARY_ROLE = (f"{TOKEN}-one", f"{TOKEN}-two", f"{TOKEN}-three")
INIT_UNUSABLE = Run(
    ("init",),
    (
        START,
        choice(ROLE_QUESTION, CANARY_ROLE[0], secret=True),
        refused("Type a number from 1 to 10.", CHOICE_PROMPT, CANARY_ROLE[1], secret=True),
        refused("Type a number from 1 to 10.", CHOICE_PROMPT, CANARY_ROLE[2], secret=True),
        see(
            "Type a number from 1 to 10.",
            "brg init: too many answers brg could not use; nothing was written",
        ),
    ),
    2,
)

INIT_CTRL_C = Run(
    ("init",),
    (
        cancel("Start an empty register, or copy the sample?", CHOICE_PROMPT),
        see("brg init: cancelled; nothing was written"),
    ),
    130,
)
INIT_REFUSED = Run(("init",), (see("already exists; brg init changed nothing"),), 2)
INIT_SUBFOLDER = Run(
    ("init",), (see("brg init runs at the top of a git working tree"),), 2, cwd="sub"
)

# -- brg new --------------------------------------------------------------------------------------

NEXT = "Next: commit it on this branch and open a pull request. brg lint checks it there."
NEXT_FOLLOW_UP = (
    "Next: the root-cause chain is marked for follow-up. Finish it in the file, then commit it "
    "on this branch and open a pull request. brg lint checks it there."
)
MENU = (
    "What are you adding?",
    "  1. Risk: something that could go wrong",
    "  2. Issue: something that has already gone wrong",
    "  3. Finding: a problem an audit, test or review found",
    "  4. Not sure: answer a few yes/no questions instead",
    CHOICE_PROMPT,
)
LEVELS = "status identified · horizon 12 months · tier unquantified"
LINT_ONE = Command(("lint", "--require-baseline"), 0, "0 errors, 0 warnings in 1 record checked")
LINT_TWO = Command(("lint", "--require-baseline"), 0, "0 errors, 0 warnings in 2 records checked")
LINT_THREE = Command(("lint", "--require-baseline"), 0, "0 errors, 0 warnings in 3 records checked")
NOTHING_NEW = ("risks/*.yaml", "issues/*.yaml", "findings/*.yaml")

RISK_TITLE = "Attacker signs in with a stolen password"
RISK_WHAT = (
    "Because staff reuse passwords, an attacker could sign in to the admin console, "
    "so customer data could be exposed."
)
RISK_FILE = "risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml"
ISSUE_TITLE = "Backups failed for three nights"
ISSUE_WHAT = "The nightly backup job failed from 1 to 3 December and nobody was told."
ISSUE_FILE = "issues/I-0001-backups-failed-for-three-nights.yaml"
FINDING_TITLE = "Admin accounts have no second factor"
FINDING_WHAT = "The access review found six admin accounts that sign in with a password only."
FINDING_FILE = "findings/F-0001-admin-accounts-have-no-second-factor.yaml"
CAUSE = "The restore test was never scheduled"
NO_RISK_REASON = "This came from a one-off migration, not from a risk we track."
TICKET_REFUSAL = (
    "That link is not one brg accepts: use https, no user name or password, no shortener."
)
CANARY_TICKET = f"http://{TOKEN}.example.org/INC-42"


def menu(answer: str) -> Step:
    return Step(MENU, answer)


def risk_questions(title: str = RISK_TITLE, what: str = RISK_WHAT) -> tuple[Step, ...]:
    """The five answers of a risk, from the title on."""
    return (
        text("1/5 Title: what could go wrong, in a few words", title),
        *risk_rest(what),
    )


def risk_rest(what: str = RISK_WHAT) -> tuple[Step, ...]:
    return (
        text(
            "2/5 What could happen? One sentence: Because [cause], [event], so [consequence].",
            what,
        ),
        choice("3/5 Owning role, from roles.yaml", "1", "  1. security", "  2. finance"),
        choice("4/5 Likelihood in the next 12 months", "3"),
        choice("5/5 Impact if it happens", "4"),
    )


def made(path: str, summary: str, next_step: str = NEXT) -> Step:
    return see(f"Created {path}", f"  {summary}", next_step)


def one_cause(cause: str = CAUSE) -> tuple[Step, ...]:
    """A root-cause chain of one step that someone can act on."""
    return (
        text("Step 1 of up to 5: What caused this?", cause),
        confirm("Can someone act on this directly?", "y"),
    )


def link_to_risk() -> Step:
    return choice(
        "Which risk does this belong to?",
        "1",
        "  1. R-0001 · ",
        "  2. Another risk, by ID",
        "  3. No risk applies",
    )


def no_risk(reason: str = NO_RISK_REASON) -> tuple[Step, ...]:
    return (
        see("There are no active risks to link to."),
        text("Reason no risk applies (one sentence)", reason),
    )


def optional_fields(ticket: str = "") -> tuple[Step, ...]:
    """The fix-by date and the ticket link, both skipped by default."""
    return (
        text("Fix-by date, optional (YYYY-MM-DD, Enter to skip)", ""),
        text("Incident or ticket link, optional (https, Enter to skip)", ticket),
    )


def issue_questions(*, ticket: str = "", secret_ticket: bool = False) -> tuple[Step, ...]:
    """An issue up to its root-cause chain."""
    return (
        text("1/4 Title: what went wrong, in a few words", ISSUE_TITLE),
        text(
            "2/4 What happened? A few sentences: what went wrong, and what it affected.", ISSUE_WHAT
        ),
        text("3/4 When did it happen? (YYYY-MM-DD, Enter for today)", ""),
        choice("4/4 Owning role, from roles.yaml", "1"),
        text("Fix-by date, optional (YYYY-MM-DD, Enter to skip)", ""),
        Step(
            ("Incident or ticket link, optional (https, Enter to skip): ",), ticket, secret_ticket
        ),
    )


def finding_questions(
    title: str | None = FINDING_TITLE, source: str = "4", source_line: str = "  4. Scanner"
) -> tuple[Step, ...]:
    """A finding up to its root-cause chain; no title question when `title` is None (a switch)."""
    return (
        *((text("1/5 Title: what was found, in a few words", title),) if title is not None else ()),
        text(
            "2/5 What was found? A few sentences: what the audit, test, scan or review reported.",
            FINDING_WHAT,
        ),
        choice("3/5 Who or what found it?", source, source_line),
        *(
            (text("Scanner's finding ID, as the scanner shows it", "SC-1042"),)
            if source == "4"
            else ()
        ),
        text("4/5 When was it found? (YYYY-MM-DD, Enter for today)", ""),
        choice("5/5 Owning role, from roles.yaml", "1"),
        *optional_fields(),
    )


def new(*steps: Step, exit_code: int = 0, absent: tuple[str, ...] = ()) -> Run:
    return Run(("new",), steps, exit_code, absent)


RISK_RUN = new(menu("1"), *risk_questions(), made(RISK_FILE, LEVELS))
ISSUE_LINKED_RUN = new(
    menu("2"),
    *issue_questions(ticket=CANARY_TICKET, secret_ticket=True),
    refused(
        TICKET_REFUSAL,
        "Incident or ticket link, optional (https, Enter to skip): ",
        "https://tickets.example.org/INC-42",
    ),
    *one_cause(),
    link_to_risk(),
    made(ISSUE_FILE, "status open · linked to R-0001 · root cause actionable, 1 step"),
    absent=("tickets.example.org",),
)
INIT_AND_NEW_SCENARIOS: tuple[Scenario, ...] = (
    # The first scenario is also the setup of every scenario that needs a register: it is run once,
    # in the folder the others copy.
    Scenario(
        "init: full run, two roles",
        EMPTY,
        (INIT_FULL,),
        must_exist=REGISTER_FILES,
    ),
    Scenario(
        "init: three unusable answers",
        EMPTY,
        (INIT_UNUSABLE,),
        unchanged=True,
        canaries=CANARY_ROLE,
    ),
    Scenario("init: Ctrl-C at the first question", EMPTY, (INIT_CTRL_C,), unchanged=True),
    Scenario(
        "init: a folder that already holds a register",
        TEMPLATE_MAIN,
        (INIT_REFUSED,),
        unchanged=True,
    ),
    Scenario(
        "init: a subfolder that is not the repository top",
        SUBFOLDER,
        (INIT_SUBFOLDER,),
        unchanged=True,
    ),
    Scenario(
        "new: no bearing.yaml",
        EMPTY,
        (new(see("brg new: no bearing.yaml here; run brg init or pass --root"), exit_code=2),),
        unchanged=True,
    ),
    Scenario(
        "new: on the default branch",
        TEMPLATE_MAIN,
        (
            new(
                see(
                    "brg new: you are on the default branch; create a branch first, "
                    "then run brg new again"
                ),
                exit_code=2,
                absent=("What are you adding?",),
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "new: a risk, five answers",
        TEMPLATE_BRANCH,
        (RISK_RUN,),
        must_exist=(RISK_FILE,),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: a gap title kept as a risk",
        TEMPLATE_BRANCH,
        (
            new(
                menu("1"),
                text(
                    "1/5 Title: what could go wrong, in a few words",
                    "No backups of the payroll database",
                ),
                choice(
                    "This sounds like a finding. Keep as risk, or switch?",
                    "1",
                    "  1. Keep as a risk",
                    "  2. Switch to a finding",
                ),
                *risk_rest(),
                made("risks/R-0001-no-backups-of-the-payroll-database.yaml", LEVELS),
            ),
        ),
        must_exist=("risks/R-0001-no-backups-of-the-payroll-database.yaml",),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: a gap title switched to a finding",
        TEMPLATE_BRANCH,
        (
            new(
                menu("1"),
                text(
                    "1/5 Title: what could go wrong, in a few words",
                    "Lack of MFA on the admin console",
                ),
                choice(
                    "This sounds like a finding. Keep as risk, or switch?",
                    "2",
                    "  1. Keep as a risk",
                    "  2. Switch to a finding",
                ),
                *finding_questions(None, "6", "  6. Other"),
                *one_cause(),
                *no_risk(),
                made(
                    "findings/F-0001-lack-of-mfa-on-the-admin-console.yaml",
                    "status open · found by other · no risk linked, reason recorded · "
                    "root cause actionable, 1 step",
                ),
                absent=("1/5 Title: what was found",),
            ),
        ),
        must_exist=("findings/F-0001-lack-of-mfa-on-the-admin-console.yaml",),
        must_not_exist=("risks/*.yaml",),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: an issue linked to a risk, a bad ticket link refused",
        TEMPLATE_BRANCH,
        (RISK_RUN, ISSUE_LINKED_RUN),
        must_exist=(RISK_FILE, ISSUE_FILE),
        after=(LINT_TWO,),
        canaries=(CANARY_TICKET,),
    ),
    Scenario(
        "new: a scanner finding, no risk, with a reason",
        TEMPLATE_BRANCH,
        (
            new(
                menu("3"),
                *finding_questions(),
                *one_cause(),
                *no_risk(),
                made(
                    FINDING_FILE,
                    "status open · found by scanner · no risk linked, reason recorded · "
                    "root cause actionable, 1 step",
                ),
            ),
        ),
        must_exist=(FINDING_FILE,),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: a root-cause chain ended by ? at step 2",
        TEMPLATE_BRANCH,
        (
            new(
                menu("2"),
                *issue_questions(),
                text("Step 1 of up to 5: What caused this?", "The check was skipped"),
                confirm("Can someone act on this directly?", "n"),
                text(
                    'Step 2 of up to 5: You said: "The check was skipped". What led to that?', "?"
                ),
                *no_risk(),
                made(
                    ISSUE_FILE,
                    "status open · no risk linked, reason recorded · root cause follow up, 1 step",
                    NEXT_FOLLOW_UP,
                ),
            ),
        ),
        must_exist=(ISSUE_FILE,),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: Ctrl-C inside the root-cause chain",
        TEMPLATE_BRANCH,
        (
            new(
                menu("2"),
                *issue_questions(),
                text("Step 1 of up to 5: What caused this?", CAUSE),
                cancel("Can someone act on this directly? (y/n): "),
                see("brg new: cancelled; nothing was written"),
                exit_code=130,
            ),
        ),
        must_not_exist=NOTHING_NEW,
        unchanged=True,
    ),
    Scenario(
        "new: Not sure, ending as a risk",
        TEMPLATE_BRANCH,
        (
            new(
                menu("4"),
                confirm("Did an audit, test, scan or review find this?", "n"),
                confirm("Has it already happened?", "n"),
                confirm("Could it happen in the next year?", "y"),
                *risk_questions(),
                made(RISK_FILE, LEVELS),
            ),
        ),
        must_exist=(RISK_FILE,),
        after=(LINT_ONE,),
    ),
    Scenario(
        "new: Not sure, three no answers",
        TEMPLATE_BRANCH,
        (
            new(
                menu("4"),
                confirm("Did an audit, test, scan or review find this?", "n"),
                confirm("Has it already happened?", "no"),
                confirm("Could it happen in the next year?", "N"),
                see("No entry is needed. Nothing was written."),
            ),
        ),
        must_not_exist=NOTHING_NEW,
        unchanged=True,
    ),
    Scenario(
        "new: every kind of record, then lint",
        TEMPLATE_BRANCH,
        (
            RISK_RUN,
            ISSUE_LINKED_RUN,
            new(
                menu("3"),
                *finding_questions(FINDING_TITLE, "5", "  5. Access review"),
                *one_cause(),
                link_to_risk(),
                made(
                    FINDING_FILE,
                    "status open · found by access review · linked to R-0001 · "
                    "root cause actionable, 1 step",
                ),
            ),
        ),
        must_exist=(RISK_FILE, ISSUE_FILE, FINDING_FILE),
        after=(LINT_THREE,),
        canaries=(CANARY_TICKET,),
    ),
)

# -- brg edit -------------------------------------------------------------------------------------

RISK_ID = "R-0001"
EDIT_NEXT = NEXT
NOT_A_DATE = "Type a date as YYYY-MM-DD, for example 2026-12-20."
CONTROLS = "Current controls: what is in place today that keeps this risk where it is?"
CONTROLS_ANSWER = "Password policy and a lockout after five tries."
RATIONALE_QUESTION = "Rationale: the reason for this response, in a sentence"
RATIONALE_ANSWER = "The exposure is small and a fix costs more than it saves."
NEEDS_ACCEPTANCE = (
    "accepted is not offered: an active acceptance record that names this risk is needed first."
)
APPROVAL_NOTE = (
    "Note: brg does not enforce approvals. The pull request review is the approval for this move."
)
LAYOUT_QUESTION = (
    "This file is not in brg's standard layout. brg will rewrite it in that layout, with the "
    "same content. Go on?"
)
ACCEPTANCE_FILE = "acceptances/A-0001-accept-the-password-risk.yaml"
ACCEPTANCE_TEXT = """\
id: A-0001
status: active
risk: R-0001
rationale: "The cost of a fix outweighs the exposure."
decided_on: 2026-12-02
expires_on: 2027-03-02
created: 2026-12-02
"""


def edit(*steps: Step, exit_code: int = 0, absent: tuple[str, ...] = ()) -> Run:
    return Run(("edit", RISK_ID), steps, exit_code, absent)


def moving(status: str, *offered: str) -> tuple[str, ...]:
    """The menu question and the lines it must show, in order."""
    return (
        f"{RISK_ID} is {status}. Move it to",
        *(f"  {n}. {name}" for n, name in enumerate(offered, 1)),
    )


def move(status: str, answer: str, *offered: str) -> Step:
    return Step((*moving(status, *offered), CHOICE_PROMPT), answer)


def updated(change: str, next_step: str = EDIT_NEXT) -> Step:
    return see(f"Updated {RISK_FILE}", f"  status {change}", next_step)


TO_ASSESSING = edit(
    move("identified", "1", "assessing", "closed", "superseded"),
    choice("Category", "3", "  1. Governance and strategy", "  3. Identity and access"),
    updated("identified to assessing · added category"),
)
TO_ACTIVE_ACCEPT = edit(
    move("assessing", "1", "active", "closed", "superseded"),
    text(CONTROLS, CONTROLS_ANSWER),
    choice("Response", "1", "  1. Accept: live with it as it is", "  3. Mitigate"),
    text(RATIONALE_QUESTION, RATIONALE_ANSWER),
    updated(
        "assessing to active · added current_control_baseline, response.kind, response.rationale"
    ),
)
LABEL = "Action 1:"
MITIGATE_STEPS = (
    move("assessing", "1", "active", "closed", "superseded"),
    text(CONTROLS, CONTROLS_ANSWER),
    choice("Response", "3", "  3. Mitigate: reduce it with planned actions"),
    text(RATIONALE_QUESTION, RATIONALE_ANSWER),
    choice("Target likelihood once the treatment is done", "2"),
    choice("Target impact once the treatment is done", "2"),
    text(f"{LABEL} what will be done", "Roll out a password manager"),
    choice(f"{LABEL} Owning role, from roles.yaml", "1", "  1. security", "  2. finance"),
    text(f"{LABEL} milestone 1: what is done by then", "Pick the product"),
    text(f"{LABEL} milestone 1: due date (YYYY-MM-DD)", "2027-3-31"),
    refused(NOT_A_DATE, f"{LABEL} milestone 1: due date (YYYY-MM-DD): ", "2027-03-31"),
    confirm("Add another milestone for this action?", "y"),
    text(f"{LABEL} milestone 2: what is done by then", "Roll it out to everyone"),
    text(f"{LABEL} milestone 2: due date (YYYY-MM-DD)", "2027-06-30"),
    confirm("Add another milestone for this action?", "n"),
    confirm("Add another treatment action?", "y"),
    text("Action 2: what will be done", "Turn on a second factor for admins"),
    choice("Action 2: Owning role, from roles.yaml", "2", "  2. finance"),
    text("Action 2: milestone 1: what is done by then", "Switch it on"),
    text("Action 2: milestone 1: due date (YYYY-MM-DD)", "2027-09-30"),
    confirm("Add another milestone for this action?", "n"),
    confirm("Add another treatment action?", "n"),
)
TO_ACTIVE_MITIGATE = edit(
    *MITIGATE_STEPS,
    updated(
        "assessing to active · added current_control_baseline, response.kind, response.rationale, "
        "assessment.target_residual.likelihood, assessment.target_residual.impact, "
        "treatment.actions"
    ),
)
PLAIN_TITLE = (f'title: "{RISK_TITLE}"', f"title: {RISK_TITLE}")
TO_CLOSED = edit(
    move("identified", "2", "assessing", "closed", "superseded"),
    updated("identified to closed · added no fields"),
)

EDIT_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "edit: no bearing.yaml",
        EMPTY,
        (edit(see("brg edit: no bearing.yaml here; run brg init or pass --root"), exit_code=2),),
        unchanged=True,
    ),
    Scenario(
        "edit: on the default branch",
        TEMPLATE_MAIN,
        (
            edit(
                see(
                    "brg edit: you are on the default branch; create a branch first, "
                    "then run brg edit again"
                ),
                exit_code=2,
                absent=("Move it to",),
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: a risk to assessing, then to active with an accept response",
        RISK_MAIN,
        (
            TO_ASSESSING,
            LINT_ONE,
            Land(),
            TO_ACTIVE_ACCEPT,
            LINT_ONE,
        ),
        must_exist=(RISK_FILE,),
    ),
    Scenario(
        "edit: a risk to active with a mitigate response, two actions",
        RISK_MAIN,
        (TO_ASSESSING, Land(), TO_ACTIVE_MITIGATE, LINT_ONE),
        must_exist=(RISK_FILE,),
    ),
    Scenario(
        "edit: a file in a layout brg does not write, answered no",
        RISK_MAIN,
        (
            Rewrite(RISK_FILE, *PLAIN_TITLE),
            edit(
                confirm(LAYOUT_QUESTION, "n"),
                see("Nothing was changed."),
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: a file in a layout brg does not write, answered yes",
        RISK_MAIN,
        (
            Rewrite(RISK_FILE, *PLAIN_TITLE),
            edit(
                confirm(LAYOUT_QUESTION, "y"),
                move("identified", "2", "assessing", "closed", "superseded"),
                updated("identified to closed · added no fields"),
            ),
            LINT_ONE,
        ),
    ),
    Scenario(
        "edit: a file with a comment is refused",
        RISK_MAIN,
        (
            Rewrite(RISK_FILE, "status: identified\n", "# a note\nstatus: identified\n"),
            edit(
                see(
                    "brg edit: that file has a comment, and brg would drop it when it rewrote "
                    "the file; nothing was written. Move the comment out of the file, then run "
                    "brg edit again"
                ),
                exit_code=2,
                absent=("Move it to",),
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: a closed record is refused",
        RISK_MAIN,
        (
            TO_CLOSED,
            Land(),
            edit(
                see("brg edit: that record is closed or superseded, and brg does not change it"),
                exit_code=2,
                absent=("Move it to",),
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: Ctrl-C in the middle of the treatment loop",
        RISK_MAIN,
        (
            TO_ASSESSING,
            Land(),
            edit(
                *MITIGATE_STEPS[:12],
                cancel(f"{LABEL} milestone 2: what is done by then: "),
                see("brg edit: cancelled; nothing was written"),
                exit_code=130,
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: accepted is not offered without an acceptance",
        RISK_MAIN,
        (
            TO_ASSESSING,
            Land(),
            TO_ACTIVE_ACCEPT,
            Land(),
            edit(
                cancel(
                    NEEDS_ACCEPTANCE,
                    *moving("active", "monitored", "closed", "superseded"),
                    CHOICE_PROMPT,
                ),
                see("brg edit: cancelled; nothing was written"),
                exit_code=130,
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "edit: a risk to accepted, with its acceptance, shows the approval note",
        RISK_MAIN,
        (
            TO_ASSESSING,
            Land(),
            TO_ACTIVE_ACCEPT,
            Land(),
            Create(ACCEPTANCE_FILE, ACCEPTANCE_TEXT),
            edit(
                move("active", "1", "accepted", "monitored", "closed", "superseded"),
                updated("active to accepted · added no fields", APPROVAL_NOTE),
                see(EDIT_NEXT),
            ),
            LINT_TWO,
        ),
        must_exist=(ACCEPTANCE_FILE,),
    ),
)

# -- brg renumber ---------------------------------------------------------------------------------

NEW_RISK_FILE = RISK_FILE.replace("R-0001", "R-0002")
OTHER_RISK_FILE = "risks/R-0001-vendor-outage-stops-billing.yaml"
OTHER_RISK_WHAT = (
    "Because the vendor has one data centre, an outage could stop billing, so cash flow could slip."
)
OTHER_RISK_TEXT = f"""\
id: R-0001
type: threat
status: identified
title: Vendor outage stops billing
what_could_happen: "{OTHER_RISK_WHAT}"
owner: security
likelihood: moderate
impact: high
horizon_months: 12
created: 2026-12-02
"""
RENUMBER_NEXT = (
    "Next: run brg lint --require-baseline, then commit it on this branch and open a pull request."
)
WHICH_RECORD = "More than one file holds that ID. Which record do you want to give a new ID?"
RENUMBER_LAYOUT = (
    "These files are not in brg's standard layout. brg will rewrite them in that layout, "
    "with the same content:"
)
ISSUE_RUN = new(
    menu("2"),
    *issue_questions(),
    *one_cause(),
    link_to_risk(),
    made(ISSUE_FILE, "status open · linked to R-0001 · root cause actionable, 1 step"),
)


def renumber(*steps: Step, exit_code: int = 0, absent: tuple[str, ...] = ()) -> Run:
    return Run(("renumber", RISK_ID), steps, exit_code, absent)


# The risk and an issue that names it are on this branch; `main` has taken R-0001 for another risk.
CLASH = (RISK_RUN, ISSUE_RUN, Mainline(OTHER_RISK_FILE, OTHER_RISK_TEXT))

RENUMBER_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "renumber: the ID main took, with an issue that names the risk",
        TEMPLATE_BRANCH,
        (
            *CLASH,
            renumber(
                see(
                    f"Renumbered {RISK_ID} to R-0002",
                    f"  {RISK_FILE} -> {NEW_RISK_FILE}",
                    f"  updated {ISSUE_FILE}: risks[]",
                    RENUMBER_NEXT,
                ),
                absent=(WHICH_RECORD, "Go on?"),
            ),
        ),
        must_exist=(NEW_RISK_FILE, ISSUE_FILE),
        must_not_exist=(RISK_FILE,),
        after=(LINT_TWO,),
    ),
    Scenario(
        "renumber: two new files hold the ID, and the person picks one",
        TEMPLATE_BRANCH,
        (
            RISK_RUN,
            Create(OTHER_RISK_FILE, OTHER_RISK_TEXT),
            renumber(
                choice(WHICH_RECORD, "2", f"  1. {RISK_FILE}", f"  2. {OTHER_RISK_FILE}"),
                Step((RENUMBER_LAYOUT, OTHER_RISK_FILE, "Go on? (y/n): "), "y"),
                see(
                    f"Renumbered {RISK_ID} to R-0002",
                    f"  {OTHER_RISK_FILE} -> {OTHER_RISK_FILE.replace('R-0001', 'R-0002')}",
                    "  rewritten in brg's standard layout: "
                    + OTHER_RISK_FILE.replace("R-0001", "R-0002"),
                    RENUMBER_NEXT,
                ),
            ),
        ),
        must_exist=(RISK_FILE, OTHER_RISK_FILE.replace("R-0001", "R-0002")),
        must_not_exist=(OTHER_RISK_FILE,),
        after=(LINT_TWO,),
    ),
    Scenario(
        "renumber: Ctrl-C at the choice of file",
        TEMPLATE_BRANCH,
        (
            RISK_RUN,
            Create(OTHER_RISK_FILE, OTHER_RISK_TEXT),
            renumber(cancel(WHICH_RECORD, CHOICE_PROMPT), exit_code=130),
        ),
        unchanged=True,
    ),
    Scenario(
        "renumber: a file out of brg's layout, and the person says no",
        TEMPLATE_BRANCH,
        (
            RISK_RUN,
            Rewrite(RISK_FILE, *PLAIN_TITLE),
            renumber(
                Step((RENUMBER_LAYOUT, RISK_FILE, "Go on? (y/n): "), "n"),
                see("Nothing was changed."),
            ),
        ),
        must_exist=(RISK_FILE,),
        must_not_exist=(NEW_RISK_FILE,),
        unchanged=True,
    ),
    Scenario(
        "renumber: a merged ID is refused",
        RISK_MAIN,
        (
            renumber(
                see(
                    "brg renumber: that record is already on the default branch, and a merged ID "
                    "never changes; nothing was written"
                ),
                exit_code=2,
            ),
        ),
        unchanged=True,
    ),
    Scenario(
        "renumber: a referring file with a comment is refused",
        TEMPLATE_BRANCH,
        (
            *CLASH,
            Rewrite(ISSUE_FILE, "status: open\n", "# a note\nstatus: open\n"),
            renumber(
                see(
                    "brg renumber: these files have a comment, and brg would drop it when it "
                    "rewrote them; nothing was written. Move the comments out of them, then run "
                    "brg renumber again:",
                    ISSUE_FILE,
                ),
                exit_code=2,
                absent=(WHICH_RECORD, "Go on?"),
            ),
        ),
        must_exist=(RISK_FILE, ISSUE_FILE),
        must_not_exist=(NEW_RISK_FILE,),
        unchanged=True,
    ),
    Scenario(
        "renumber: on the default branch",
        TEMPLATE_MAIN,
        (
            renumber(
                see(
                    "brg renumber: you are on the default branch; create a branch first, "
                    "then run brg renumber again"
                ),
                exit_code=2,
                absent=(WHICH_RECORD, "Go on?"),
            ),
        ),
        unchanged=True,
    ),
)

SCENARIOS: tuple[Scenario, ...] = (
    *INIT_AND_NEW_SCENARIOS,
    *EDIT_SCENARIOS,
    *RENUMBER_SCENARIOS,
)

# The name a scenario's checks and the transcript use for itself: unique, and safe in a file name.
_SLUG = re.compile(r"[^a-z0-9]+")


def slug(name: str) -> str:
    return _SLUG.sub("-", name.lower()).strip("-")
