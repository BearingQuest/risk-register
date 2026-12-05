"""The shipped risk taxonomy: 14 categories anchored to NIST CSF 2.0 category IDs (R82).

`CategoryId` accepts only these ids for now; adopter categories arrive with the config
schemas. The file is read through `bearing_register.data` and the strict loader, like a record.
"""

from functools import lru_cache
from typing import Annotated

from pydantic import BeforeValidator
from pydantic_core import PydanticCustomError

from bearing_register.core.slug import SLUG_PATTERN
from bearing_register.data import read_data_file
from bearing_register.errors import RecordFileError
from bearing_register.schema.common import (
    MAX_ROLE,
    CsfId,
    Items,
    RecordModel,
    Text,
    Title,
    TypeInfo,
    plain_tree,
    require_text,
)
from bearing_register.yamlio.loader import load_mapping

TAXONOMY_FILE = "taxonomy.yaml"


def _slug_id(value: object) -> str:
    text = require_text(value)
    if len(text) > MAX_ROLE or SLUG_PATTERN.fullmatch(text) is None:
        raise PydanticCustomError("bad_category_id", "write an id as lowercase words and hyphens")
    return text


class Category(RecordModel):
    id: Annotated[str, BeforeValidator(_slug_id)]
    name: Title
    covers: Text
    csf_anchors: Items[CsfId]
    references: Items[Text] = ()


class Taxonomy(RecordModel):
    categories: Items[Category]


@lru_cache(maxsize=1)
def load_taxonomy() -> tuple[Category, ...]:
    """The shipped categories in file order. Raises RecordFileError if the file is malformed."""
    root = load_mapping(read_data_file(TAXONOMY_FILE))
    try:
        return Taxonomy.model_validate(plain_tree(root)).categories
    except ValueError:
        raise RecordFileError(
            "BRG-E100", "the shipped taxonomy does not match its schema"
        ) from None


def category_ids() -> frozenset[str]:
    return frozenset(category.id for category in load_taxonomy())


def _category_id(value: object) -> str:
    text = require_text(value)
    if text not in category_ids():
        raise PydanticCustomError("bad_category", "use one of the shipped category ids")
    return text


CategoryId = Annotated[str, BeforeValidator(_category_id), TypeInfo("category id", "shipped ids")]
