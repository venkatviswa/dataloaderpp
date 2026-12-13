"""INT-001: the no-client-names scan reads its list from DLPP_DENY_LIST and never prints it."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCANNER = Path(__file__).resolve().parents[2] / "scripts" / "scan_deny_list.py"


def _scanner() -> ModuleType:
    assert SCANNER.is_file(), "scripts/scan_deny_list.py is missing"
    spec = importlib.util.spec_from_file_location("scan_deny_list", SCANNER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_skips_when_the_variable_is_unset(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DLPP_DENY_LIST", raising=False)
    assert _scanner().main([]) == 0
    assert "skipped" in capsys.readouterr().out


def test_whole_word_match_reports_place_but_not_the_term(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    scanner = _scanner()
    deny = tmp_path / "deny.txt"
    deny.write_text("# comment\nContoso Ltd\n\n", encoding="utf-8")
    hit = tmp_path / "a.md"
    hit.write_text("first line\nworking for contoso ltd today\n", encoding="utf-8")
    near = tmp_path / "b.md"
    near.write_text("contoso ltdx is a different word\n", encoding="utf-8")
    monkeypatch.setenv("DLPP_DENY_LIST", str(deny))
    assert scanner.main(["--files", str(hit), str(near)]) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    assert f"{hit}:2" in text
    assert str(near) not in text
    assert "contoso" not in text.lower()


def test_clean_files_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scanner = _scanner()
    deny = tmp_path / "deny.txt"
    deny.write_text("Contoso\n", encoding="utf-8")
    clean = tmp_path / "c.md"
    clean.write_text("Northwind Traders only\n", encoding="utf-8")
    monkeypatch.setenv("DLPP_DENY_LIST", str(deny))
    assert scanner.main(["--files", str(clean)]) == 0


def test_missing_list_file_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DLPP_DENY_LIST", str(tmp_path / "absent.txt"))
    assert _scanner().main(["--files"]) == 2
