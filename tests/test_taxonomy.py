from importlib import resources

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from bearing_register.core.frameworks import CSF_CATEGORY_IDS
from bearing_register.data import DATA_FILES, read_data_file
from bearing_register.errors import InputError, RecordFileError
from bearing_register.schema import taxonomy as taxonomy_module
from bearing_register.schema.taxonomy import (
    Category,
    CategoryId,
    category_ids,
    load_taxonomy,
)
from bearing_register.yamlio.loader import load_mapping

AI_ID = "ai-and-automated-decision-systems"


def test_there_are_14_categories_in_the_approved_order() -> None:
    assert [category.id for category in load_taxonomy()] == [
        "governance-and-strategy",
        "third-party-and-supply-chain",
        "identity-and-access",
        "data-protection-and-privacy",
        "technology-operations-and-cloud",
        "application-and-change",
        "external-threats-and-vulnerabilities",
        "people-and-insider",
        "detection-and-response",
        "resilience-and-continuity",
        "physical-and-environmental",
        "legal-regulatory-and-compliance",
        "financial-and-fraud",
        AI_ID,
    ]


def test_ids_are_unique() -> None:
    ids = [category.id for category in load_taxonomy()]
    assert len(ids) == len(set(ids)) == 14


def test_every_anchor_is_one_of_the_22_csf_category_ids() -> None:
    for category in load_taxonomy():
        assert category.csf_anchors, category.id
        assert set(category.csf_anchors) <= CSF_CATEGORY_IDS, category.id


def test_no_anchor_repeats_inside_a_category() -> None:
    for category in load_taxonomy():
        assert len(category.csf_anchors) == len(set(category.csf_anchors)), category.id


def test_only_the_ai_category_cites_references_and_by_name_only() -> None:
    cited = {
        category.id: category.references for category in load_taxonomy() if category.references
    }
    assert cited == {AI_ID: ("NIST AI RMF 1.0", "NIST AI 600-1")}


def test_a_few_entries_match_the_approval_file() -> None:
    by_id = {category.id: category for category in load_taxonomy()}
    governance = by_id["governance-and-strategy"]
    assert governance.name == "Governance and strategy"
    assert governance.csf_anchors == ("GV.OC", "GV.RM", "GV.RR", "GV.PO", "GV.OV")
    assert by_id["identity-and-access"].covers == (
        "accounts, authentication, privilege, joiner/mover/leaver"
    )
    assert by_id[AI_ID].csf_anchors == ("GV.OC", "GV.RM", "ID.RA")


def test_the_file_loads_through_the_strict_loader() -> None:
    root = load_mapping(read_data_file("taxonomy.yaml"))
    assert list(root.entries) == ["categories"]


def test_importlib_resources_finds_the_packaged_file() -> None:
    assert resources.files("bearing_register.data").joinpath("taxonomy.yaml").is_file()


def test_the_reader_refuses_a_name_outside_its_allow_list() -> None:
    assert DATA_FILES == (
        "taxonomy.yaml",
        "shorteners.txt",
        "instruction_phrases.txt",
        "templates/bearing.yml",
        "templates/pull_request_template.md",
    )
    for name in ("../config.py", "taxonomy.yaml/", "__init__.py", ""):
        with pytest.raises(InputError, match="unknown data file"):
            read_data_file(name)


class _Holder(BaseModel):
    category: CategoryId


def test_category_id_accepts_only_the_shipped_ids() -> None:
    for shipped in category_ids():
        assert _Holder.model_validate({"category": shipped}).category == shipped
    for other in ("made-up", "Identity-and-access", "identity-and-access ", "", "R-0001"):
        with pytest.raises(ValidationError) as caught:
            _Holder.model_validate({"category": other})
        assert caught.value.errors()[0]["type"] == "bad_category"


def test_category_id_error_does_not_echo_the_value() -> None:
    with pytest.raises(ValidationError) as caught:
        _Holder.model_validate({"category": "hunter2-do-not-echo"})
    assert "hunter2" not in str(caught.value.errors()[0]["msg"])


def test_a_category_refuses_an_unknown_anchor_or_extra_field() -> None:
    adapter = TypeAdapter(Category)
    good = {"id": "x", "name": "X", "covers": "y", "csf_anchors": ("GV.RM",)}
    assert adapter.validate_python(good).references == ()
    with pytest.raises(ValidationError):
        adapter.validate_python({**good, "csf_anchors": ("GV.XX",)})
    with pytest.raises(ValidationError):
        adapter.validate_python({**good, "csf_anchors": ["GV.RM"]})
    with pytest.raises(ValidationError):
        adapter.validate_python({**good, "extra": "no"})


def test_a_category_id_must_be_a_slug() -> None:
    adapter = TypeAdapter(Category)
    good = {"id": "ok-id", "name": "X", "covers": "y", "csf_anchors": ("GV.RM",)}
    assert adapter.validate_python(good).id == "ok-id"
    for bad in ("Not A Slug", "a" * 65, "", "-x"):
        with pytest.raises(ValidationError) as caught:
            adapter.validate_python({**good, "id": bad})
        assert caught.value.errors()[0]["type"] == "bad_category_id"


def test_a_malformed_shipped_taxonomy_is_a_record_file_error_without_the_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = b'categories:\n  - id: x\n    name: "hunter2-do-not-echo"\n'
    monkeypatch.setattr(taxonomy_module, "read_data_file", lambda name: bad)
    taxonomy_module.load_taxonomy.cache_clear()
    try:
        with pytest.raises(RecordFileError) as caught:
            taxonomy_module.load_taxonomy()
    finally:
        monkeypatch.undo()
        taxonomy_module.load_taxonomy.cache_clear()
    assert caught.value.code == "BRG-E100"
    assert "hunter2" not in str(caught.value)
    assert len(load_taxonomy()) == 14
