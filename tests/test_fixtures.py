"""The record fixtures: invented content, one record per type, minimal and full."""

from pathlib import Path

import pytest
from _records import FIXTURES
from pydantic import BaseModel

from bearing_register.core.ids import RecordType
from bearing_register.register import load_register

BANNED = ("lantern", "perplexity")


def banned_in(text: str) -> list[str]:
    return [word for word in BANNED if word in text.lower()]


def unset(model: BaseModel, where: str = "") -> list[str]:
    """Dotted paths of every optional field the record leaves empty, looking into blocks."""
    found: list[str] = []
    for name in type(model).model_fields:
        value = getattr(model, name)
        path = f"{where}{name}"
        if value is None:
            found.append(path)
        elif isinstance(value, BaseModel):
            found.extend(unset(value, f"{path}."))
        elif isinstance(value, tuple) and value and isinstance(value[0], BaseModel):
            found.extend(unset(value[0], f"{path}[]."))
    return found


def test_each_set_holds_one_clean_record_of_each_type() -> None:
    for kind in ("minimal", "full"):
        result = load_register(FIXTURES / kind)
        assert result.problems == (), kind
        assert [loaded.record_type for loaded in result.records] == list(RecordType)
    assert len(list(FIXTURES.rglob("*.yaml"))) == 10


# The optional fields the minimal set fills because a status gate or a condition asks for them
# (R25, and `scanner_finding_id` for a scanner finding), so the set lints clean.
GATE_FILLED = {
    RecordType.ISSUE: {"no_risk_reason"},
    RecordType.FINDING: {"no_risk_reason", "scanner_finding_id"},
}


def test_the_minimal_set_leaves_every_optional_field_empty_but_the_gated_ones() -> None:
    for loaded in load_register(FIXTURES / "minimal").records:
        fields = type(loaded.record).model_fields
        required = {name for name, field in fields.items() if field.is_required()}
        empty = {path for path in unset(loaded.record) if "." not in path}
        filled = GATE_FILLED.get(loaded.record_type, set())
        assert empty == set(fields) - required - filled


def test_the_full_set_uses_every_field_except_the_computed_block() -> None:
    for loaded in load_register(FIXTURES / "full").records:
        left = unset(loaded.record)
        expected = ["computed"] if loaded.record_type is RecordType.RISK else []
        assert left == expected, loaded.path


@pytest.mark.parametrize(
    "path", sorted(FIXTURES.rglob("*")), ids=lambda p: str(p.relative_to(FIXTURES))
)
def test_no_fixture_names_a_real_organisation_or_product(path: Path) -> None:
    content = path.read_text(encoding="utf-8") if path.is_file() else ""
    text = f"{path.relative_to(FIXTURES)}\n{content}"
    assert banned_in(text) == [], path


def test_the_fixture_check_would_catch_the_banned_words(tmp_path: Path) -> None:
    sample = tmp_path / "R-0001-lantern.yaml"
    sample.write_text("title: Perplexity audit\n", encoding="utf-8")
    assert banned_in(f"{sample.name}\n{sample.read_text(encoding='utf-8')}") == [
        "lantern",
        "perplexity",
    ]


CONFIG_FIXTURES = FIXTURES.parent / "config"


@pytest.mark.parametrize(
    "path",
    sorted(CONFIG_FIXTURES.rglob("*")),
    ids=lambda p: str(p.relative_to(CONFIG_FIXTURES)),
)
def test_no_config_fixture_names_a_real_organisation_or_product(path: Path) -> None:
    content = path.read_text(encoding="utf-8") if path.is_file() else ""
    text = f"{path.relative_to(CONFIG_FIXTURES)}\n{content}"
    assert banned_in(text) == [], path


def test_each_config_set_holds_exactly_the_three_config_files() -> None:
    for kind in ("minimal", "full"):
        names = sorted(p.name for p in (CONFIG_FIXTURES / kind).iterdir())
        assert names == ["appetite.yaml", "bearing.yaml", "roles.yaml"]
