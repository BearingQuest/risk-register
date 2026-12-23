"""The answers of one scripted `brg init`, shared by the tests that set a register up through it."""

from bearing_register.commands.init import MAX_ROLES
from bearing_register.core.roles import SAMPLE_ROLES

EDGES = ["100000", "1000000", "5000000"]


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
