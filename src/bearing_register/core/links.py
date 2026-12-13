"""What is wrong with a link (R65): one parse, then the checks in a fixed order.

Pure and standard library only. Nothing is fetched or resolved (R67); a link that passes is not a
verified or safe destination, only one these checks found nothing in. The schema accepts any link
that is bounded text without spaces, so every judgement of a link is made here.

The order, each step using the one before it:

1. parse once with `urlsplit`;
2. the scheme, which must be `https`;
3. user-info before the host;
4. the host is present and canonical (lowercase, no percent-encoding, no trailing dot, no
   backslash, a sound port), judged for a link with an authority or an `https` scheme;
5. the host converted to ASCII with the standard library's IDNA codec, after refusing the four
   characters it silently changes, so every later check sees the form a browser would resolve;
6. a bare IP address, in any of the forms a browser accepts;
7. a link shortener host (a shipped list, passed in);
8. punycode left after the conversion;
9. a label that mixes scripts.
"""

import ipaddress
import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

# Characters IDNA 2003 maps to something else: the codec would turn them into other text without
# a word, so a host holding one is refused instead.
IDNA_DEVIATIONS = frozenset("ßς‌‍")
MAX_HOST = 253
_PORT = re.compile(r"[0-9]{1,5}")
_ASCII_HOST = re.compile(r"[a-z0-9.-]+")
# The last label of an IPv4 address in decimal, octal or hex (`2130706433`, `0177`, `0x7f000001`).
# A real top-level domain is never all digits, so a host that ends this way is an address.
_NUMERIC_LABEL = re.compile(r"[0-9]+|0x[0-9a-f]*")


@dataclass(frozen=True)
class LinkReport:
    """One flag per link rule. The host checks (bare IP, shortener, punycode, mixed script) are
    false when `host_problem` is set, because there is no host to judge."""

    scheme_problem: bool = False
    has_userinfo: bool = False
    host_problem: bool = False
    ascii_host: str | None = None
    bare_ip: bool = False
    shortener: bool = False
    punycode: bool = False
    mixed_script: bool = False


def analyze(url: str, shorteners: Collection[str]) -> LinkReport:
    """The report for `url`. `shorteners` holds lowercase hosts; a host matches an entry or any
    subdomain of one."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return LinkReport(scheme_problem=not url.startswith("https://"), host_problem=True)
    scheme_problem = parts.scheme != "https" or not url.startswith("https:")
    rest = url[len(parts.scheme) + 1 :] if parts.scheme else url
    has_authority = rest.startswith("//")
    _, at, host_port = parts.netloc.rpartition("@")
    report = LinkReport(scheme_problem=scheme_problem, has_userinfo=bool(at))
    if scheme_problem and not (has_authority and host_port):
        return report  # `javascript:x`, `example.com/x` or `file:///x`: no host to judge
    if "\\" in url:
        return replace(report, host_problem=True)
    host = _host_of(host_port)
    if host is None:
        return replace(report, host_problem=True)
    if host.startswith("["):
        return _address(report, host)
    return _name(report, host, frozenset(shorteners))


def _host_of(host_port: str) -> str | None:
    """The host, with its brackets if it is an IPv6 literal, or None when the host is absent or
    the port is not canonical."""
    if host_port.startswith("["):
        head, bracket, tail = host_port.partition("]")
        host = head + bracket
    else:
        host, colon, port = host_port.partition(":")
        tail = colon + port
    return host if host and _sound_port(tail) else None


def _sound_port(text: str) -> bool:
    """`text` is empty or a colon and a port from 1 to 65535."""
    if not text:
        return True
    number = text[1:]
    return text[0] == ":" and _PORT.fullmatch(number) is not None and 1 <= int(number) <= 65535


def _address(report: LinkReport, host: str) -> LinkReport:
    try:
        ipaddress.IPv6Address(host[1:-1])
    except ValueError:
        return replace(report, host_problem=True)
    return replace(report, ascii_host=host, bare_ip=True)


def _name(report: LinkReport, host: str, shorteners: frozenset[str]) -> LinkReport:
    if (
        "%" in host
        or host.endswith(".")
        or host != host.lower()
        or IDNA_DEVIATIONS.intersection(host)
    ):
        return replace(report, host_problem=True)
    try:
        ascii_host = host.encode("idna").decode("ascii")
        decoded = ascii_host.encode("ascii").decode("idna")
    except UnicodeError:
        return replace(report, host_problem=True)
    if len(ascii_host) > MAX_HOST or _ASCII_HOST.fullmatch(ascii_host) is None:
        return replace(report, host_problem=True)
    labels = ascii_host.split(".")
    return replace(
        report,
        ascii_host=ascii_host,
        bare_ip=_NUMERIC_LABEL.fullmatch(labels[-1]) is not None,
        shortener=any(".".join(labels[start:]) in shorteners for start in range(len(labels))),
        punycode=any(label.startswith("xn--") for label in labels),
        mixed_script=any(_mixes_scripts(label) for label in decoded.split(".")),
    )


def _mixes_scripts(label: str) -> bool:
    """More than one Unicode script among a label's letters, by the first word of each letter's
    name (`LATIN`, `CYRILLIC`). Rough: it can miss a lookalike and can flag a legitimate mix."""
    if label.isascii():
        return False
    scripts = {unicodedata.name(char, "").split(" ")[0] for char in label if char.isalpha()}
    return len(scripts) > 1
