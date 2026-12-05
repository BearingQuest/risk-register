import pytest

from bearing_register.core.frameworks import ATTACK_PATTERN, CSF_CATEGORY_IDS, OWASP_PATTERN


def test_there_are_22_csf_category_ids_with_the_six_function_prefixes() -> None:
    assert len(CSF_CATEGORY_IDS) == 22
    assert {csf_id.split(".")[0] for csf_id in CSF_CATEGORY_IDS} == {
        "GV",
        "ID",
        "PR",
        "DE",
        "RS",
        "RC",
    }


@pytest.mark.parametrize("text", ["T1566", "T1566.001", "T0000", "T9999.999"])
def test_attack_pattern_accepts_a_technique_with_an_optional_sub_technique(text: str) -> None:
    assert ATTACK_PATTERN.fullmatch(text)


@pytest.mark.parametrize(
    "text",
    [
        "T1234x",
        "xT1234",
        "T123",
        "T12345",
        "T1234.12",
        "T1234.1234",
        "t1234",
        "T1234\n",
        "T\u0661\u0662\u0663\u0664",
        "",
    ],
)
def test_attack_pattern_refuses_anything_else(text: str) -> None:
    assert ATTACK_PATTERN.fullmatch(text) is None


@pytest.mark.parametrize("text", ["A01:2021", "A10:2017", "A00:0000"])
def test_owasp_pattern_accepts_a_category_and_year(text: str) -> None:
    assert OWASP_PATTERN.fullmatch(text)


@pytest.mark.parametrize(
    "text",
    [
        "A1:2021",
        "A01:21",
        "A01-2021",
        "A01:2021x",
        "a01:2021",
        "A01:2021\n",
        "A\u0660\u0661:2021",
        "",
    ],
)
def test_owasp_pattern_refuses_anything_else(text: str) -> None:
    assert OWASP_PATTERN.fullmatch(text) is None
