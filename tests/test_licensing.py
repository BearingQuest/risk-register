"""R85: the shipped data holds no SOC 2 criteria IDs, PCI DSS, CIS or ISO text or titles.

The scan covers every file under src/bearing_register that isn't Python. It reports the
file, line and pattern name, never the matching text.
"""

import os
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src/bearing_register"

PATTERNS = {
    "SOC 2 criterion ID": re.compile(r"\b(?:CC|PI|A|C|P)[0-9]\.[0-9]{1,2}\b"),
    "SOC 2": re.compile(r"\bSOC ?2\b"),
    "PCI DSS": re.compile(r"\bPCI\b"),
    "CIS": re.compile(r"\bCIS\b"),
    "ISO": re.compile(r"\bISO\b"),
}


def data_files(root: Path) -> list[Path]:
    """Every non-Python file under root, apart from bytecode caches."""
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix not in {".py", ".pyc"} and "__pycache__" not in path.parts
    )


def scan(root: Path) -> list[tuple[str, int, str]]:
    """(relative path, line number, pattern name) for every hit."""
    hits: list[tuple[str, int, str]] = []
    for path in data_files(root):
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            hits += [
                (path.relative_to(root).as_posix(), number, name)
                for name, pattern in PATTERNS.items()
                if pattern.search(line)
            ]
    return hits


def test_the_shipped_data_names_no_soc_2_pci_cis_or_iso_content() -> None:
    assert scan(SRC) == []


def test_the_scan_covers_every_data_file_and_includes_the_taxonomy() -> None:
    walked = {
        Path(folder) / name
        for folder, folders, names in os.walk(SRC)
        for name in names
        if "__pycache__" not in folder and not name.endswith((".py", ".pyc"))
    }
    assert set(data_files(SRC)) == walked
    assert SRC / "data" / "taxonomy.yaml" in walked


@pytest.mark.parametrize(
    ("planted", "pattern"),
    [
        ("CC6.1", "SOC 2 criterion ID"),
        ("A1.2", "SOC 2 criterion ID"),
        ("PI1.4", "SOC 2 criterion ID"),
        ("P8.1", "SOC 2 criterion ID"),
        ("covers SOC 2 controls", "SOC 2"),
        ("SOC2", "SOC 2"),
        ("PCI DSS 4.0", "PCI"),
        ("CIS Controls", "CIS"),
        ("ISO/IEC 27001", "ISO"),
        ("ISO 42001", "ISO"),
    ],
)
def test_the_scan_catches_a_planted_string_in_any_file_type(
    tmp_path: Path, planted: str, pattern: str
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "clean.yaml").write_text("covers: backups\n", encoding="utf-8")
    (tmp_path / "nested" / "planted.json").write_text(f'{{"a": "x"}}\nnote: {planted}\n', "utf-8")
    hits = scan(tmp_path)
    assert [(path, line) for path, line, _ in hits] == [("nested/planted.json", 2)] * len(hits)
    assert hits
    assert any(pattern in name for _, _, name in hits)


def test_the_scan_leaves_alone_text_that_only_looks_close(tmp_path: Path) -> None:
    (tmp_path / "ok.yaml").write_text(
        "covers: vendors, DR, supply chain, CSF GV.RM, NIST AI RMF 1.0, A12, version 1.2\n",
        encoding="utf-8",
    )
    assert scan(tmp_path) == []


def test_the_scan_never_reports_the_matching_text(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("CC6.1\n", encoding="utf-8")
    assert "CC6" not in repr(scan(tmp_path))
