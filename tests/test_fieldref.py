"""docs/fields.md is generated from the models, and a test fails when it is out of date."""

import re
import typing
from pathlib import Path

import pytest
from pydantic import BaseModel

from bearing_register.schema import fieldref
from bearing_register.schema.common import RecordModel, Text, optional
from bearing_register.schema.fieldref import CONFIG_MODELS, RECORD_MODELS, config_rows, render, rows

ROOT = Path(__file__).resolve().parent.parent
FIELDS_MD = ROOT / "docs" / "fields.md"

# The names settled in docs/plans/m1-pr3b-fields.md. A change here is a plan change.
SETTLED_NAMES = {
    "Risk": [
        "id",
        "type",
        "status",
        "title",
        "what_could_happen",
        "owner",
        "likelihood",
        "impact",
        "horizon_months",
        "created",
        "category",
        "objective",
        "scope",
        "assumptions",
        "confidence",
        "current_control_baseline",
        "fair",
        "assessment",
        "response",
        "treatment",
        "parent",
        "related",
        "triggers",
        "evidence",
        "precedents",
        "dpia",
        "soa",
        "affected_assets",
        "vendor_dependency",
        "non_financial_impact",
        "csf_refs",
        "tags",
        "ai_system",
        "aiia",
        "lifecycle_stage",
        "last_reviewed_on",
        "superseded_by",
        "computed",
    ],
    "Issue": [
        "id",
        "status",
        "title",
        "what_happened",
        "occurred_on",
        "owner",
        "created",
        "risks",
        "no_risk_reason",
        "root_cause",
        "fix_by",
        "ticket_url",
        "superseded_by",
    ],
    "Finding": [
        "id",
        "status",
        "title",
        "what_was_found",
        "found_by",
        "found_on",
        "owner",
        "created",
        "scanner_finding_id",
        "risks",
        "no_risk_reason",
        "root_cause",
        "fix_by",
        "ticket_url",
        "superseded_by",
    ],
    "Control": [
        "id",
        "status",
        "title",
        "what_it_does",
        "owner",
        "created",
        "risks",
        "csf_refs",
        "superseded_by",
    ],
    "Acceptance": [
        "id",
        "status",
        "risk",
        "rationale",
        "decided_on",
        "expires_on",
        "created",
        "deviation_type",
        "supersedes",
        "superseded_by",
    ],
}


def test_docs_fields_md_is_up_to_date() -> None:
    assert FIELDS_MD.read_text(encoding="utf-8") == render(), "run `make fields`"


def test_a_stale_fields_md_would_be_noticed() -> None:
    stale = FIELDS_MD.read_text(encoding="utf-8").replace("`horizon_months`", "`horizon`", 1)
    assert stale != render()


def test_every_field_has_a_description() -> None:
    assert rows()
    missing = [(row.record_type, row.field) for row in rows() if not row.meaning.strip()]
    assert missing == []


def test_every_model_field_including_nested_ones_has_a_description() -> None:
    def walk(model: type[BaseModel], where: str) -> list[str]:
        problems = []
        for name, field in model.model_fields.items():
            if not (field.description or "").strip():
                problems.append(f"{where}.{name}")
        return problems

    seen: set[type[BaseModel]] = set()

    def models_in(model: type[BaseModel]) -> None:
        if model in seen:
            return
        seen.add(model)
        for field in model.model_fields.values():
            for candidate in _models_of(field.annotation):
                models_in(candidate)

    for _, model in RECORD_MODELS:
        models_in(model)
    assert len(seen) > len(RECORD_MODELS)
    undescribed = [problem for model in seen for problem in walk(model, model.__name__)]
    assert undescribed == []


def _models_of(annotation: object) -> list[type[BaseModel]]:
    found: list[type[BaseModel]] = []
    stack = [annotation]
    while stack:
        item = stack.pop()
        if isinstance(item, type) and issubclass(item, BaseModel):
            found.append(item)
        stack.extend(typing.get_args(item))
    return found


@pytest.mark.parametrize(("record_type", "names"), list(SETTLED_NAMES.items()))
def test_the_top_level_field_names_are_the_settled_ones_in_order(
    record_type: str, names: list[str]
) -> None:
    top = [row.field for row in rows() if row.record_type == record_type and "." not in row.field]
    assert top == names


def _tables() -> tuple[list[str], list[str]]:
    text = FIELDS_MD.read_text(encoding="utf-8")
    records, config = text.split("## Config files")
    return (
        [line for line in records.splitlines() if line.startswith("|")],
        [line for line in config.splitlines() if line.startswith("|")],
    )


def test_the_document_lists_every_row_with_the_seven_columns() -> None:
    table, _ = _tables()
    assert table[0] == (
        "| Record type | Field | Type | Required when | Bound | Meaning | Proposal |"
    )
    assert len(table) == len(rows()) + 2
    for line in table[2:]:
        assert len(re.split(r"(?<!\\)\|", line)) == 9  # seven cells and the two outer edges


def test_the_document_has_a_config_section_with_every_config_row() -> None:
    _, table = _tables()
    assert table[0] == "| File | Field | Type | Required when | Bound | Meaning | Proposal |"
    assert len(table) == len(config_rows()) + 2
    for line in table[2:]:
        assert len(re.split(r"(?<!\\)\|", line)) == 9
    assert {row.record_type for row in config_rows()} == {name for name, _ in CONFIG_MODELS}


# The config field names, fixed in PR 4 (docs/decisions.md). A change here is a decision change.
CONFIG_SETTLED_NAMES = {
    "bearing.yaml": [
        "mode",
        "default_branch",
        "categories",
        "title_similarity",
        "evidence_domains",
        "binary_allow",
    ],
    "roles.yaml": ["roles", "approvals", "governance"],
    "appetite.yaml": ["default", "categories"],
}


@pytest.mark.parametrize(("name", "names"), list(CONFIG_SETTLED_NAMES.items()))
def test_the_top_level_config_field_names_are_the_fixed_ones_in_order(
    name: str, names: list[str]
) -> None:
    top = [row.field for row in config_rows() if row.record_type == name and "." not in row.field]
    assert top == names


def test_the_nested_config_field_names_are_the_fixed_ones() -> None:
    fields = {(row.record_type, row.field) for row in config_rows()}
    assert {
        ("bearing.yaml", "categories.rename[].id"),
        ("bearing.yaml", "categories.rename[].name"),
        ("bearing.yaml", "categories.add[].id"),
        ("bearing.yaml", "categories.add[].name"),
        ("bearing.yaml", "categories.add[].covers"),
        ("bearing.yaml", "categories.add[].csf_anchors"),
        ("bearing.yaml", "evidence_domains.allow"),
        ("bearing.yaml", "evidence_domains.action"),
        ("roles.yaml", "roles.<key>.members"),
        ("roles.yaml", "roles.<key>.team"),
        ("roles.yaml", "roles.<key>.executive"),
        ("roles.yaml", "approvals.low"),
        ("roles.yaml", "approvals.medium"),
        ("roles.yaml", "approvals.high"),
        ("roles.yaml", "approvals.critical"),
        ("appetite.yaml", "default.medium_from"),
        ("appetite.yaml", "default.high_from"),
        ("appetite.yaml", "default.critical_from"),
        ("appetite.yaml", "default.objective"),
        ("appetite.yaml", "default.tolerance"),
        ("appetite.yaml", "default.indicator"),
        ("appetite.yaml", "default.escalation"),
        ("appetite.yaml", "default.response"),
        ("appetite.yaml", "default.sample"),
        ("appetite.yaml", "categories.<key>.medium_from"),
        ("appetite.yaml", "categories.<key>.sample"),
    } <= fields


def test_every_config_field_has_a_description_and_a_type() -> None:
    assert config_rows()
    assert [row.field for row in config_rows() if not row.meaning.strip()] == []
    assert [row.field for row in config_rows() if not row.type_name] == []


def test_a_mapping_field_is_described_with_a_key_placeholder_and_its_bound() -> None:
    by_field = {(row.record_type, row.field): row for row in config_rows()}
    roles = by_field[("roles.yaml", "roles")]
    assert roles.type_name == "mapping of role to block"
    assert roles.bound.startswith("1 to 100 entries; each key a role")
    categories = by_field[("appetite.yaml", "categories")]
    assert categories.type_name == "mapping of category id to block"
    assert categories.required_when == "optional"
    assert by_field[("bearing.yaml", "mode")].required_when == "always"


def test_the_config_proposals_are_marked() -> None:
    by_field = {(row.record_type, row.field): row for row in config_rows()}
    assert by_field[("bearing.yaml", "mode")].proposal == ""
    assert by_field[("bearing.yaml", "default_branch")].proposal == "proposal: type, proposal: name"
    assert by_field[("appetite.yaml", "default.sample")].proposal == "proposal: name"
    assert by_field[("roles.yaml", "governance")].proposal == "proposal: name"


def test_the_proposal_column_splits_type_from_name() -> None:
    by_field = {(row.record_type, row.field): row for row in rows()}
    reviewed = by_field[("Risk", "last_reviewed_on")]
    assert reviewed.proposal == "proposal: type, proposal: name"
    names = [row for row in rows() if "proposal: name" in row.proposal]
    assert [(row.record_type, row.field) for row in names] == [("Risk", "last_reviewed_on")]
    assert by_field[("Risk", "horizon_months")].proposal == "proposal: type"
    assert by_field[("Risk", "title")].proposal == ""
    assert "proposal: name" not in "".join(
        row.proposal for row in rows() if row.field != "last_reviewed_on"
    )


def test_required_when_says_always_optional_or_the_later_gate() -> None:
    by_field = {(row.record_type, row.field): row for row in rows()}
    assert by_field[("Risk", "title")].required_when == "always"
    assert by_field[("Risk", "objective")].required_when == "optional"
    assert by_field[("Risk", "category")].required_when == "at assessing"
    assert by_field[("Finding", "scanner_finding_id")].required_when == "when found_by is scanner"
    assert by_field[("Issue", "risks")].required_when == "risks or no_risk_reason (R25)"


def test_bounds_are_stated_for_lists_decimals_and_horizon() -> None:
    by_field = {(row.record_type, row.field): row for row in rows()}
    assert by_field[("Issue", "risks")].type_name == "list of ref"
    assert by_field[("Issue", "risks")].bound == "1 to 100 items; each R-0042"
    assert by_field[("Risk", "related")].bound == "0 to 100 items; each R-0042"
    assert by_field[("Risk", "horizon_months")].bound == "1 to 120 months"
    assert by_field[("Risk", "computed.seed")].bound == "0 to 2^63 - 1"
    assert by_field[("Risk", "computed.engine_version")].bound == "1 to 200 characters"
    assert by_field[("Risk", "affected_assets")].bound == "0 to 100 items; each 1 to 200 characters"
    assert by_field[("Risk", "evidence[].collected_by")].type_name == "role"
    assert by_field[("Risk", "evidence[].collected_by")].bound == "up to 64 characters"
    for kept in ("evidence[].collected_by", "affected_assets", "computed.engine_version"):
        assert by_field[("Risk", kept)].proposal == "proposal: type"
    assert "15 digits and 6 decimals" in by_field[("Risk", "fair.magnitude_usd.maximum")].bound
    assert by_field[("Risk", "treatment.actions[].milestones[].due_on")].type_name == "date"


def test_nested_fields_use_dots_and_brackets() -> None:
    fields = {row.field for row in rows() if row.record_type == "Risk"}
    assert "assessment.inherent.fair.magnitude_usd.maximum" in fields
    assert "treatment.actions[].milestones[].completed_on" in fields
    assert "assessment.current_residual" not in fields


def test_a_field_with_no_type_info_is_refused_rather_than_printed_blank() -> None:
    class Odd(RecordModel):
        number: int | None = optional("A bare int has no TypeInfo.")

    with pytest.raises(TypeError):
        list(fieldref._rows("Odd", Odd, ""))
    ok = type("Fine", (RecordModel,), {"__annotations__": {"x": Text | None}, "x": optional("x")})
    assert [row.field for row in fieldref._rows("Fine", ok, "")] == ["x"]


def test_main_writes_the_document_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    fieldref.main()
    assert capsys.readouterr().out == render()


def test_the_makefile_has_a_fields_target_that_regenerates_the_document() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    index = next(i for i, line in enumerate(makefile) if line.startswith("fields:"))
    assert "## " in makefile[index]
    recipe = "\tuv run python -m bearing_register.schema.fieldref > docs/fields.md"
    assert makefile[index + 1] == recipe
    assert ".PHONY: help check audit hooks fields" in makefile


def test_the_band_edges_say_more_than_zero_and_the_risk_decimals_keep_zero_or_more() -> None:
    config = {(row.record_type, row.field): row for row in config_rows()}
    for prefix in ("default", "categories.<key>"):
        for edge in ("medium_from", "high_from", "critical_from"):
            bound = config[("appetite.yaml", f"{prefix}.{edge}")].bound
            assert bound == "more than 0; up to 15 digits and 6 decimals"
    by_field = {(row.record_type, row.field): row for row in rows()}
    assert by_field[("Risk", "fair.magnitude_usd.maximum")].bound.startswith("0 or more")
