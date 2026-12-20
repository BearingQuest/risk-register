"""The link rules E400-E404, E405, W405, W406 and W407 end to end (R65, R68)."""

import shutil
from pathlib import Path

import pytest
from _golden import write_linted_register, write_register
from _records import CANARY, FIXTURES
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.lint.examples import BEARING, ISSUE, ISSUE_PATH, RISK_PATH, risk_with
from bearing_register.lint.registry import RULES
from bearing_register.lint.report import Finding
from bearing_register.lint.rules_links import (
    EVIDENCE_URL,
    LIMIT,
    LINK_FIELDS,
    _shorteners,
    field_path,
)
from bearing_register.lint.runner import lint
from bearing_register.schema import fieldref

LINK_CODES = [
    "BRG-E400",
    "BRG-E401",
    "BRG-E402",
    "BRG-E403",
    "BRG-E404",
    "BRG-E405",
    "BRG-W405",
    "BRG-W406",
    "BRG-W407",
]
runner = CliRunner()


def linking(url: str) -> dict[str, str]:
    return {RISK_PATH: risk_with(f"evidence:\n  - url: {url}\n    collected_on: 2026-12-01\n")}


def codes(files: dict[str, str], tmp_path: Path) -> list[str]:
    return [finding.code for finding in lint(write_register(tmp_path, files)).findings]


def with_domains(action: str, url: str, allow: str = "example.org") -> dict[str, str]:
    config = f"{BEARING}evidence_domains:\n  allow:\n    - {allow}\n  action: {action}\n"
    return {"bearing.yaml": config, **linking(url)}


# -- the fields ------------------------------------------------------------------------------


def test_link_fields_are_exactly_the_link_typed_fields_of_the_schema() -> None:
    typed = {row.field for row in fieldref.rows() if row.type_name == "link"}
    assert typed == LINK_FIELDS
    assert not {row.field for row in fieldref.config_rows() if row.type_name == "link"}


def test_a_field_path_is_written_as_docs_fields_writes_it() -> None:
    assert field_path(("evidence", 3, "url")) == EVIDENCE_URL
    assert field_path(("aiia", "url")) == "aiia.url"
    assert field_path(("ticket_url",)) == "ticket_url"


def test_every_link_field_of_the_full_fixture_is_checked(tmp_path: Path) -> None:
    root = tmp_path / "register"
    shutil.copytree(FIXTURES / "full", root)
    for path in root.rglob("*.yaml"):
        path.write_text(path.read_text().replace("https://", "http://"), encoding="utf-8")
    # the set's references to records it doesn't hold also give E111; only the links matter here
    links = [finding for finding in lint(root).findings if finding.code == "BRG-E400"]
    assert {finding.field.replace("[0]", "[]") for finding in links} == LINK_FIELDS
    assert len(links) == 6  # ticket_url is in two records


# -- each rule -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://example.org/x", "BRG-E400"),
        ("javascript:alert(1)", "BRG-E400"),
        ("data:text/html,hello", "BRG-E400"),
        ("file:///etc/passwd", "BRG-E400"),
        ("example.org/x", "BRG-E400"),
        ("https://127.0.0.1/x", "BRG-E401"),
        ("https://[::1]/x", "BRG-E401"),
        ("https://2130706433/x", "BRG-E401"),
        ("https://0x7f000001/x", "BRG-E401"),
        ("https://bit.ly/x", "BRG-E402"),
        ("https://aka.ms/x", "BRG-E402"),
        ("https://1drv.ms/x", "BRG-E402"),
        ("https://user:pw@example.org/x", "BRG-E403"),
        ("https://Example.org/x", "BRG-E404"),
        ("https://example.org./x", "BRG-E404"),
        ("https://exa%6dple.org/x", "BRG-E404"),
        ("https://example.org:99999/x", "BRG-E404"),
        (f"https://{chr(0x430)}pple.com/x", "BRG-W406"),
        ("https://xn--e1afmkfd.com/x", "BRG-W407"),
    ],
)
def test_a_link_gives_exactly_its_code(url: str, code: str, tmp_path: Path) -> None:
    assert codes(linking(url), tmp_path) == [code], url


def test_a_good_link_gives_nothing(tmp_path: Path) -> None:
    assert codes(linking("https://example.org/report?a=1#b"), tmp_path) == []


def test_two_problems_in_one_link_are_two_findings(tmp_path: Path) -> None:
    assert codes(linking("http://EXAMPLE.org"), tmp_path) == ["BRG-E400", "BRG-E404"]
    assert codes(linking("https://user@bit.ly/x"), tmp_path) == ["BRG-E402", "BRG-E403"]


def test_a_mixed_script_host_is_warned_once_not_as_punycode_too(tmp_path: Path) -> None:
    assert codes(linking(f"https://{chr(0x430)}pple.com/x"), tmp_path) == ["BRG-W406"]


def test_a_finding_names_the_field_and_the_line_of_the_link(tmp_path: Path) -> None:
    result = lint(write_register(tmp_path, linking("http://example.org")))
    assert result.findings == (Finding("BRG-E400", RISK_PATH, 12, "evidence[0].url"),)


def test_each_link_field_of_a_record_is_judged_on_its_own(tmp_path: Path) -> None:
    files = {
        RISK_PATH: risk_with(
            "evidence:\n  - url: https://bit.ly/a\n    collected_on: 2026-12-01\n"
            "  - url: https://example.org/b\n    collected_on: 2026-12-01\n"
            "dpia: https://bit.ly/c\n"
        ),
        ISSUE_PATH: ISSUE + "ticket_url: https://bit.ly/d\n",
    }
    result = lint(write_register(tmp_path, files))
    assert [(f.path, f.field) for f in result.findings] == [
        (RISK_PATH, "evidence[0].url"),
        (RISK_PATH, "dpia"),
        (ISSUE_PATH, "ticket_url"),
    ]


def test_a_record_that_failed_to_load_gets_its_own_error_and_no_link_finding(
    tmp_path: Path,
) -> None:
    # a space in the link breaks the shape check, so the record doesn't load and E100 reports it
    result = lint(write_register(tmp_path, linking("https://exa mple.org")))
    assert [finding.code for finding in result.findings] == ["BRG-E100"]


def test_the_shipped_shortener_list_is_lowercase_hosts_with_no_duplicates() -> None:
    hosts = _shorteners()
    assert {"bit.ly", "tinyurl.com", "t.co"} <= hosts
    for host in hosts:
        assert host == host.lower()
        assert "/" not in host
        assert "." in host


# -- the evidence-domain allow-list (R68) ----------------------------------------------------


def test_the_allow_list_is_off_when_evidence_domains_is_absent(tmp_path: Path) -> None:
    files = {"bearing.yaml": BEARING, **linking("https://anywhere.example.net/x")}
    assert codes(files, tmp_path) == []
    assert codes(linking("https://anywhere.example.net/x"), tmp_path / "no-config") == []


@pytest.mark.parametrize(("action", "code"), [("fail", "BRG-E405"), ("warn", "BRG-W405")])
def test_a_link_outside_the_list_gives_the_code_the_action_names(
    action: str, code: str, tmp_path: Path
) -> None:
    assert codes(with_domains(action, "https://other.example.net/x"), tmp_path) == [code]
    assert codes(with_domains(action, "https://example.org/x"), tmp_path / "in") == []


def test_a_host_matches_an_entry_exactly_and_a_subdomain_does_not(tmp_path: Path) -> None:
    def run(url: str, allow: str, name: str) -> list[str]:
        return codes(with_domains("fail", url, allow), tmp_path / name)

    assert run("https://example.org/x", "example.org", "same") == []
    assert run("https://docs.example.org/x", "example.org", "sub") == ["BRG-E405"]
    assert run("https://example.org/x", "docs.example.org", "parent") == ["BRG-E405"]
    assert run("https://docs.example.org/x", "docs.example.org", "listed") == []
    assert run("https://tenant.github.io/x", "github.io", "shared") == ["BRG-E405"]
    assert run("https://notexample.org/x", "example.org", "suffix") == ["BRG-E405"]


def test_the_port_is_ignored_and_a_unicode_host_matches_its_ascii_entry(tmp_path: Path) -> None:
    assert codes(with_domains("fail", "https://example.org:8443/x"), tmp_path) == []
    unicode_url = (
        "https://" + "".join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440))) + ".com"
    )
    files = with_domains("fail", unicode_url, "xn--e1afmkfd.com")
    assert codes(files, tmp_path / "idn") == ["BRG-W407"]  # allowed, but still a punycode host


def test_only_evidence_urls_are_held_to_the_list(tmp_path: Path) -> None:
    config = f"{BEARING}evidence_domains:\n  allow:\n    - example.org\n  action: fail\n"
    files = {
        "bearing.yaml": config,
        RISK_PATH: risk_with(
            "dpia: https://other.example.net/dpia\nsoa: https://other.example.net/soa\n"
            "aiia:\n  url: https://other.example.net/aiia\n"
        ),
        ISSUE_PATH: ISSUE + "ticket_url: https://other.example.net/t\n",
    }
    assert codes(files, tmp_path) == []


def test_a_link_with_an_unreadable_host_is_not_also_outside_the_list(tmp_path: Path) -> None:
    assert codes(with_domains("fail", "https://Example.org/x"), tmp_path) == ["BRG-E404"]


def test_a_bare_ip_is_outside_the_list_as_well(tmp_path: Path) -> None:
    assert codes(with_domains("fail", "https://127.0.0.1/x"), tmp_path) == ["BRG-E401", "BRG-E405"]


# -- the warning-only path, the first shipped warnings ---------------------------------------


@pytest.mark.usefixtures("readable_default_branch")
def test_a_register_with_only_warnings_exits_0_and_counts_them(tmp_path: Path) -> None:
    write_register(tmp_path, with_domains("warn", "https://other.example.net/x"))
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert lines[0].startswith(f"warning BRG-W405 {RISK_PATH}:12: ")
    assert lines[-1] == "0 errors, 1 warning in 1 record checked"


@pytest.mark.usefixtures("readable_default_branch")
def test_a_warning_beside_an_error_still_exits_1(tmp_path: Path) -> None:
    write_linted_register(tmp_path, linking("http://xn--e1afmkfd.com/x"))
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert result.stdout.splitlines()[-1] == "1 error, 1 warning in 1 record checked"


# -- messages and explain --------------------------------------------------------------------


def test_no_link_or_host_reaches_stdout_stderr_or_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    urls = [
        f"http://{CANARY}.example.org/{CANARY}",
        f"https://{CANARY}:{CANARY}@bit.ly/{CANARY}",
        f"https://{CANARY.upper()}.example.org/{CANARY}",
        f"https://{CANARY}.example.net/{CANARY}",
    ]
    evidence = "".join(f"  - url: {u}\n    collected_on: 2026-12-01\n" for u in urls)
    files = with_domains("fail", urls[3])
    files[RISK_PATH] = risk_with(f"evidence:\n{evidence}dpia: https://{CANARY}.example.org\n")
    write_register(tmp_path, files)
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert len(result.stdout.splitlines()) >= 8  # several findings, so the silence means something
    for stream in (result.stdout, result.stderr, result.output):
        assert CANARY not in stream.lower()


@pytest.mark.parametrize("code", LINK_CODES)
def test_every_link_rules_explain_text_carries_the_limit_sentence(code: str) -> None:
    assert RULES[code].detail.endswith(LIMIT)
    result = runner.invoke(app, ["explain", code])
    assert result.exit_code == 0
    assert "A passing link is not a verified or safe destination." in " ".join(
        result.stdout.split()
    )


def test_the_link_rules_are_registered_in_the_content_group_with_the_right_severity() -> None:
    for code in LINK_CODES:
        assert RULES[code].area == "content"
        assert RULES[code].severity == ("error" if code[4] == "E" else "warning")
    assert "rough" in RULES["BRG-W406"].detail
    assert "exactly" in RULES["BRG-E405"].detail
    assert "exactly" in RULES["BRG-W405"].detail
