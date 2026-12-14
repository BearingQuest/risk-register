"""core/links.py: what the link checks find, and in what order (R65). Nothing is fetched."""

import pytest

from bearing_register.core.links import IDNA_DEVIATIONS, LinkReport, analyze

SHORTENERS = frozenset({"bit.ly", "tinyurl.com"})
CYRILLIC_A = chr(0x430)


def report(url: str) -> LinkReport:
    return analyze(url, SHORTENERS)


def test_a_plain_https_link_has_nothing_to_report() -> None:
    assert report("https://example.org/a?b=1#c") == LinkReport(ascii_host="example.org")
    assert report("https://docs.example.org:8443/x") == LinkReport(ascii_host="docs.example.org")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "HTTPS://example.org",
        "ftp://example.org/x",
        "javascript:alert(1)",
        "data:text/html,hello",
        "file:///etc/passwd",
        "example.org/x",
        "//example.org/x",
        "",
    ],
)
def test_a_scheme_other_than_https_is_a_scheme_problem(url: str) -> None:
    assert report(url).scheme_problem


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "data:text/html,hello", "file:///etc/passwd"]
)
def test_a_link_with_no_host_to_judge_gets_the_scheme_problem_alone(url: str) -> None:
    assert report(url) == LinkReport(scheme_problem=True)


def test_a_host_is_still_judged_beside_a_wrong_scheme() -> None:
    assert report("http://EXAMPLE.org") == LinkReport(scheme_problem=True, host_problem=True)
    assert report("http://example.org") == LinkReport(scheme_problem=True, ascii_host="example.org")


@pytest.mark.parametrize(
    "url",
    ["https://user:pw@example.org", "https://user@example.org", "https://example.org@evil.com"],
)
def test_user_info_is_found_and_the_host_is_what_follows_it(url: str) -> None:
    found = report(url)
    assert found.has_userinfo
    assert found.ascii_host == url.rpartition("@")[2]


@pytest.mark.parametrize(
    "url",
    [
        "https:example.org",  # https with no authority
        "https:///path",
        "https://?x",
        "https://EXAMPLE.org",
        "https://Example.org/x",
        "https://example.org./x",
        "https://exa%6dple.org",
        "https://%65xample.org",
        "https://example.org\\@evil.com",
        "https://example.org\\x",
        "https://example.org:0/x",
        "https://example.org:65536/x",
        "https://example.org:80a/x",
        "https://example.org:/x",
        "https://example.org:80:80/x",
        "https://[::1/x",
        "https://[::1]x/",
        "https://[not-an-address]/",
        "https://[v1.fe80]/",  # a bracketed host that is not an IPv6 address
        "https://a..b/",
        "https://exa<mple.org/",
        "https://xn--zzzzzzzzz.com/",
        "https://" + "a" * 64 + ".com/",
        "https://" + ".".join(["abcdefghi"] * 30) + "/",
    ],
)
def test_a_host_that_cant_be_read_or_isnt_canonical_is_a_host_problem(url: str) -> None:
    found = report(url)
    assert found.host_problem, url
    assert found.ascii_host is None
    assert not (found.bare_ip or found.shortener or found.punycode or found.mixed_script)


@pytest.mark.parametrize("char", sorted(IDNA_DEVIATIONS))
def test_the_four_characters_the_idna_codec_would_change_are_refused(char: str) -> None:
    assert report(f"https://fa{char}e.de/x").host_problem
    assert len(IDNA_DEVIATIONS) == 4


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/x",
        "https://10.0.0.1:8080/x",
        "https://[::1]/x",
        "https://[2001:db8::1]:443/x",
        "https://2130706433/x",  # integer form of 127.0.0.1
        "https://0x7f000001/x",  # hex form
        "https://0x7f.0.0.1/x",
        "https://0177.0.0.1/x",  # octal form
        "https://127.1/x",  # short form
        # the fullwidth digits are turned into ASCII by the IDNA conversion, which runs first
        "https://" + "".join(chr(0xFF10 + int(digit)) for digit in "2130706433") + "/x",
    ],
)
def test_a_bare_ip_address_is_found_in_every_form_a_browser_accepts(url: str) -> None:
    found = report(url)
    assert found.bare_ip, url
    assert not found.host_problem


@pytest.mark.parametrize(
    "url", ["https://example.org/x", "https://v1.2.example.org/", "https://a1.io/x"]
)
def test_a_name_is_not_a_bare_ip(url: str) -> None:
    assert not report(url).bare_ip


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://bit.ly/abc", True),
        ("https://tinyurl.com/abc", True),
        ("https://www.bit.ly/abc", True),  # a subdomain of a listed host
        ("https://a.b.tinyurl.com/abc", True),
        ("https://notbit.ly/abc", False),  # a different host that ends the same way
        ("https://bit.ly.example.org/abc", False),
        ("https://example.org/bit.ly", False),
    ],
)
def test_a_shortener_host_and_its_subdomains_are_found(url: str, expected: bool) -> None:
    assert report(url).shortener is expected


def test_the_shortener_list_is_the_one_passed_in() -> None:
    assert analyze("https://bit.ly/x", frozenset()).shortener is False


def test_a_host_written_in_unicode_is_converted_before_it_is_judged() -> None:
    unicode_host = "".join(chr(code) for code in (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440))
    found = report(f"https://{unicode_host}.com/x")
    assert found.ascii_host == "xn--e1afmkfd.com"
    assert found.punycode
    assert not found.mixed_script  # one script in the label
    assert report("https://xn--e1afmkfd.com/x") == found


def test_a_label_that_mixes_scripts_is_found_per_label() -> None:
    assert report(f"https://{CYRILLIC_A}pple.com/x").mixed_script
    assert report("https://xn--pple-43d.com/x").mixed_script  # the same host, already converted
    # a Cyrillic label under a Latin top-level domain is one script per label
    assert not report("https://xn--e1afmkfd.com/x").mixed_script
    assert not report("https://example.org/x").mixed_script


def test_an_ascii_host_with_no_xn_label_is_not_punycode() -> None:
    assert not report("https://example.org/x").punycode


def test_the_report_never_holds_the_link_or_a_userinfo_value() -> None:
    found = report("https://hunter2:secret@example.org/path?token=abc")
    assert (
        "hunter2" not in repr(found) and "secret" not in repr(found) and "token" not in repr(found)
    )


def test_a_url_core_cannot_parse_is_a_host_problem_not_an_error() -> None:
    assert report("https://[::1").host_problem
    assert report("https://[").host_problem
    assert report("http://[x").scheme_problem
