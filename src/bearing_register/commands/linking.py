"""What `brg new` links, and the link checks its answers get (R18, R25, R26).

`ask_risk_link` asks which risk an issue or a finding belongs to: the closest few active risks, one
by ID, or none with a reason. It only offers risks that are in the working tree and not closed or
superseded, so the link it writes is one `brg lint` agrees with (E111 reads the working tree). It
never edits the risk: the link is written on the new record alone.

The checks here use the lint rules' own table (`lint.rules_links.link_codes`), so a link brg
accepts is one lint finds no error in, and a link brg refuses is one lint would. A refusal is a
fixed sentence: the link, its host and its credentials are never printed or logged.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import typer

from bearing_register.core import triage
from bearing_register.core.triage import RiskChoice
from bearing_register.lint.report import Finding
from bearing_register.lint.rules_links import link_codes, text_link_codes
from bearing_register.prompts import LONG_ANSWER, Prompter

LINK_IN_TEXT = (
    "That has a link brg can't accept: use https, no user name or password, no shortener."
)
_ERROR = "BRG-E"


@dataclass(frozen=True)
class RiskLink:
    """Exactly one of the two: the linked risk's ID, or the reason no risk applies."""

    risk_id: str | None = None
    reason: str | None = None


def refuse_text_links(text: str) -> str | None:
    """A free-text answer whose `scheme://` link lint would call an error."""
    return LINK_IN_TEXT if any(code.startswith(_ERROR) for code in text_link_codes(text)) else None


def refuse_ticket(text: str) -> str | None:
    """A ticket link: the schema's shape, then every link rule that is an error."""
    if (refusal := triage.refuse_link_shape(text)) is not None:
        return refusal
    return triage.NOT_A_LINK if any(c.startswith(_ERROR) for c in link_codes(text)) else None


def link_warnings(path: str, texts: Sequence[tuple[str, str]], ticket: str | None) -> list[Finding]:
    """The link warnings (W406, W407) lint gives the new record, naming the field."""
    found: list[Finding] = []
    for field, text in texts:
        found += [Finding(c, path, None, field) for c in text_link_codes(text) if _is_warning(c)]
    if ticket is not None:
        found += [
            Finding(c, path, None, "ticket_url") for c in link_codes(ticket) if _is_warning(c)
        ]
    return found


def _is_warning(code: str) -> bool:
    return not code.startswith(_ERROR)


def ask_risk_link(ask: Prompter, title: str, risks: Sequence[RiskChoice]) -> RiskLink:
    """R25: a risk to link to, or the reason none applies. With no risk to offer it goes straight
    to the reason."""
    if not risks:
        typer.echo(triage.NO_RISKS_TO_LINK)
        return _no_risk(ask)
    matches = triage.rank_matches(title, risks)
    options = [triage.match_line(match) for match in matches]
    picked = ask.choice(triage.LINK_QUESTION, [*options, triage.ANOTHER_RISK, triage.NO_RISK])
    if picked < len(matches):
        return RiskLink(risk_id=str(matches[picked].id))
    if picked == len(matches):
        known = {str(risk.id) for risk in risks}
        given = ask.text(
            triage.RISK_ID_QUESTION,
            check=lambda text: None if text in known else triage.NOT_A_RISK,
        )
        return RiskLink(risk_id=given)
    return _no_risk(ask)


def _no_risk(ask: Prompter) -> RiskLink:
    reason = ask.text(triage.REASON_QUESTION, max_length=LONG_ANSWER, check=refuse_text_links)
    return RiskLink(reason=reason)
