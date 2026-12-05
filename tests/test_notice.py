import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTICE = (ROOT / "NOTICE").read_text(encoding="utf-8")
FLAT = " ".join(NOTICE.split())


def test_notice_has_the_projects_own_copyright_line_under_apache_2() -> None:
    assert "Bearing Register" in NOTICE
    assert any(line.startswith("Copyright 20") for line in NOTICE.splitlines())
    assert "Apache License, Version 2.0" in NOTICE


def test_notice_attributes_nist_csf_identifiers_and_the_government_work_note() -> None:
    assert "NIST Cybersecurity Framework (CSF) 2.0" in FLAT
    assert "category identifiers" in FLAT
    assert "National Institute of Standards and Technology (NIST)" in FLAT
    assert "work of the U.S. government" in FLAT


def test_notice_says_attack_and_owasp_ids_are_checked_by_pattern_and_no_content_ships() -> None:
    assert "by pattern only" in FLAT
    assert "No MITRE or OWASP content ships" in FLAT


def test_notice_says_a_later_release_adding_such_lists_must_add_their_notices() -> None:
    assert "A later release that adds such lists must add their notices" in FLAT


def test_the_notice_ships_with_the_package() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "NOTICE" in pyproject["project"]["license-files"]
