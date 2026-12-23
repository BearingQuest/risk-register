"""The link rules (R65, R68): what is wrong with a link, and where it points.

Each rule reads the link fields of the records that loaded, and the `scheme://` links inside their
free-text fields, and asks `core.links.analyze` about each link. The schema keeps only a shape
check, so every judgement of a link is made here and the user gets the specific code and Fix. A
finding names the field, never the link or its host: a link can carry credentials or tracking
text. Nothing is fetched (R67).
"""

from collections.abc import Callable, Iterable, Iterator
from functools import cache

from bearing_register.core.links import LinkReport, analyze
from bearing_register.core.text_safety import find_urls
from bearing_register.data import read_data_file
from bearing_register.lint.examples import BEARING, RISK_PATH, risk_with
from bearing_register.lint.registry import rule
from bearing_register.lint.report import Finding
from bearing_register.lint.rules_records import _finding, free_texts
from bearing_register.register import LoadedRecord, RegisterLoad
from bearing_register.schema.config import EvidenceAction
from bearing_register.schema.refs import Loc, field_path
from bearing_register.schema.refs import walk as _walk

# Every field that holds a link, as `docs/fields.md` writes the path. tests/test_lint_links.py
# checks this against the schema, so a new link field can't be missed.
LINK_FIELDS = frozenset({"evidence[].url", "aiia.url", "dpia", "soa", "ticket_url"})
EVIDENCE_URL = "evidence[].url"
LIMIT = "A passing link is not a verified or safe destination."
SCOPE = (
    "Links written inside free text are checked too: a link there is a run that starts with a "
    "scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that "
    "closes nothing in it. A link with no // and a bare host are not found. "
)


@cache
def _shorteners() -> frozenset[str]:
    return frozenset(read_data_file("shorteners.txt").decode("utf-8").split())


@cache
def _report(url: str) -> LinkReport:
    return analyze(url, _shorteners())


# What each link rule flags, by code. The rules below and `link_codes` both read this table, so
# `brg new` refuses and warns about exactly what `brg lint` would.
LINK_FLAGS: dict[str, Callable[[LinkReport], bool]] = {
    "BRG-E400": lambda report: report.scheme_problem,
    "BRG-E401": lambda report: report.bare_ip,
    "BRG-E402": lambda report: report.shortener,
    "BRG-E403": lambda report: report.has_userinfo,
    "BRG-E404": lambda report: report.host_problem,
    "BRG-W406": lambda report: report.mixed_script,
    "BRG-W407": lambda report: report.punycode and not report.mixed_script,
}


def link_codes(url: str) -> tuple[str, ...]:
    """The codes of the link rules that flag `url`, in code order."""
    report = _report(url)
    return tuple(code for code, flagged in LINK_FLAGS.items() if flagged(report))


def text_link_codes(text: str) -> tuple[str, ...]:
    """The codes of the link rules that flag any `scheme://` link inside free text."""
    found = {code for url in find_urls(text) for code in link_codes(url)}
    return tuple(code for code in LINK_FLAGS if code in found)


def _links(
    register: RegisterLoad, fields: frozenset[str] = LINK_FIELDS
) -> Iterator[tuple[LoadedRecord, Loc, LinkReport]]:
    for loaded in register.records:
        for loc, value in _walk(loaded.record):
            if isinstance(value, str) and field_path(loc) in fields:
                yield loaded, loc, _report(value)


def _flag(
    register: RegisterLoad, code: str, flagged: Callable[[LinkReport], bool]
) -> Iterable[Finding]:
    """Link fields, then the links inside free-text fields, under the field's own path."""
    for loaded, loc, report in _links(register):
        if flagged(report):
            yield _finding(code, loaded, loc)
    for loaded, loc, text in free_texts(register):
        if any(flagged(_report(url)) for url in find_urls(text)):
            yield _finding(code, loaded, loc)


def _linking(url: str) -> str:
    """The valid risk with one evidence link."""
    return risk_with(f"evidence:\n  - url: {url}\n    collected_on: 2026-12-01\n")


PASSING = {RISK_PATH: _linking("https://example.org/report")}


def _with_domains(action: str, url: str) -> dict[str, str]:
    config = f"{BEARING}evidence_domains:\n  allow:\n    - example.org\n  action: {action}\n"
    return {"bearing.yaml": config, RISK_PATH: _linking(url)}


@rule(
    "BRG-E400",
    area="content",
    title="Link isn't https",
    why="The link at {field} isn't an https link.",
    detail="A link that runs code (javascript:), embeds data (data:), reads a local file (file:) "
    "or isn't encrypted (http:) is refused, and so is a link with no scheme. " + SCOPE + LIMIT,
    fix="Use a full link that starts with https://.",
    passing=PASSING,
    failing={RISK_PATH: _linking("javascript:alert(1)")},
)
def link_is_https(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-E400", LINK_FLAGS["BRG-E400"])


@rule(
    "BRG-E401",
    area="content",
    title="Link points at a bare IP address",
    why="The link at {field} points at an IP address instead of a name.",
    detail="Every form is caught: 127.0.0.1, an IPv6 address in brackets, and the integer, octal "
    "and hex forms a browser also accepts (2130706433, 0177.0.0.1, 0x7f000001). " + SCOPE + LIMIT,
    fix="Link to a host name, not an IP address.",
    passing=PASSING,
    failing={RISK_PATH: _linking("https://2130706433/report")},
)
def link_is_not_an_address(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-E401", LINK_FLAGS["BRG-E401"])


@rule(
    "BRG-E402",
    area="content",
    title="Link uses a shortener",
    why="The link at {field} goes through a link shortener.",
    detail="A shortened link hides where it leads. The host and any subdomain of a host on the "
    "shipped list match. " + SCOPE + LIMIT,
    fix="Replace it with the full link to the destination.",
    passing=PASSING,
    failing={RISK_PATH: _linking("https://bit.ly/3abc")},
)
def link_is_not_shortened(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-E402", LINK_FLAGS["BRG-E402"])


@rule(
    "BRG-E403",
    area="content",
    title="Link holds a user name or password",
    why="The link at {field} holds user-info before the host.",
    detail="In https://a@b.example the host is b.example, which is a common way to make a link "
    "look like another site, and a password in a link ends up in every copy of the register. "
    + SCOPE
    + LIMIT,
    fix="Remove everything up to and including the @ sign.",
    passing=PASSING,
    failing={RISK_PATH: _linking("https://user:secret@example.org/report")},
)
def link_has_no_user_info(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-E403", LINK_FLAGS["BRG-E403"])


@rule(
    "BRG-E404",
    area="content",
    title="Link's host can't be read or isn't canonical",
    why="The host of the link at {field} can't be read or isn't written in its canonical form.",
    detail="Refused: no host, an uppercase letter, a trailing dot, percent-encoding, a backslash, "
    "a port outside 1 to 65535, a bad bracket, a host that doesn't convert to ASCII, and the "
    "characters ß, ς and the zero-width joiners, which the conversion would change without a "
    "word. " + SCOPE + LIMIT,
    fix="Write the host in lowercase, as plain text, with no trailing dot.",
    passing=PASSING,
    failing={RISK_PATH: _linking("https://exa%6dple.org/report")},
)
def link_host_is_canonical(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-E404", LINK_FLAGS["BRG-E404"])


def _outside_allow(register: RegisterLoad, action: EvidenceAction) -> Iterable[Finding]:
    domains = register.governing.evidence_domains if register.governing else None
    if domains is None or domains.action != action:
        return
    allowed = set(domains.allow)
    for loaded, loc, report in _links(register, frozenset({EVIDENCE_URL})):
        if report.ascii_host is not None and report.ascii_host not in allowed:
            yield _finding("BRG-E405" if action is EvidenceAction.FAIL else "BRG-W405", loaded, loc)


_ALLOW_DETAIL = (
    "Only evidence[].url is checked, and only when bearing.yaml sets evidence_domains. A host "
    "matches an entry exactly, so list every host: example.org doesn't cover docs.example.org, "
    "because a shared parent such as github.io would otherwise admit every tenant's pages. The "
    "port is ignored. The list is read from bearing.yaml on the default branch, not from the "
    "branch being linted, so a change to `evidence_domains` takes effect only after it merges: "
    "adding an allowed host takes two pull requests, the list first and then the link. Only a "
    "default branch with no bearing.yaml, or a folder with no git history, uses the branch's own "
    "copy. If the default branch's bearing.yaml can't be loaded, or the comparison with it was "
    "skipped, the check does not run and BRG-W301 (or BRG-E301) says so."
)


@rule(
    "BRG-E405",
    area="content",
    title="Evidence link outside the allowed hosts",
    why="The evidence link at {field} points at a host that evidence_domains doesn't allow.",
    detail=f"{_ALLOW_DETAIL} It applies when evidence_domains.action is fail. {LIMIT}",
    fix=(
        "Link to an allowed host, or add the host to evidence_domains.allow in bearing.yaml "
        "in a pull request that merges first."
    ),
    passing=_with_domains("fail", "https://example.org/report"),
    failing=_with_domains("fail", "https://other.example.net/report"),
)
def evidence_link_is_allowed(register: RegisterLoad) -> Iterable[Finding]:
    return _outside_allow(register, EvidenceAction.FAIL)


@rule(
    "BRG-W405",
    area="content",
    title="Evidence link outside the allowed hosts",
    why="The evidence link at {field} points at a host that evidence_domains doesn't allow.",
    detail=f"{_ALLOW_DETAIL} It applies when evidence_domains.action is warn. {LIMIT}",
    fix=(
        "Link to an allowed host, or add the host to evidence_domains.allow in bearing.yaml "
        "in a pull request that merges first."
    ),
    passing=_with_domains("warn", "https://example.org/report"),
    failing=_with_domains("warn", "https://other.example.net/report"),
)
def evidence_link_is_allowed_warn(register: RegisterLoad) -> Iterable[Finding]:
    return _outside_allow(register, EvidenceAction.WARN)


@rule(
    "BRG-W406",
    area="content",
    title="Link's host mixes scripts",
    why="The host of the link at {field} mixes letters from more than one script.",
    detail="A host that swaps a Latin letter for a lookalike from another script can pass for "
    "another site. "
    "The check is rough: it compares the first word of each letter's Unicode name within one "
    "label, so it can miss a lookalike and can flag an honest mix, such as Japanese. "
    + SCOPE
    + LIMIT,
    fix="Check the host is the one you mean, and link to a host written in one script.",
    passing=PASSING,
    failing={RISK_PATH: _linking(f"https://{chr(0x430)}pple.com/report")},
)
def link_host_is_one_script(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-W406", LINK_FLAGS["BRG-W406"])


@rule(
    "BRG-W407",
    area="content",
    title="Link's host is written in punycode",
    why="The host of the link at {field} is an internationalized name, which shows as punycode.",
    detail="The host is converted to ASCII first, so a Unicode host and its xn-- form are the "
    "same. A host that also mixes scripts gets BRG-W406 instead, since that says more. "
    + SCOPE
    + LIMIT,
    fix="Check the host is the one you mean; use an ASCII host where one exists.",
    passing=PASSING,
    failing={
        RISK_PATH: _linking(
            f"https://{''.join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440)))}.com/report"
        )
    },
)
def link_host_is_not_punycode(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-W407", LINK_FLAGS["BRG-W407"])
