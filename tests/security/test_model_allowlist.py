"""INT-001, STD-06 to STD-08, AC-34: no model off the allowlist and no Chinese-origin model."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
CHECKER = REPO / "scripts" / "check_models.py"
ALLOWLIST = REPO / "models" / "allowlist.yaml"
MANIFEST = REPO / "models" / "manifest.yaml"


def _checker() -> ModuleType:
    assert CHECKER.is_file(), "scripts/check_models.py is missing"
    spec = importlib.util.spec_from_file_location("check_models", CHECKER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


ALLOW_ONE = """\
allowed:
  - id: example-org/demo-ner
    publisher: Example Org
    country: US
    license: Apache-2.0
    source: https://example.com/demo-ner
    sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    intended_use: synthetic test entry
denied_publishers: [Alibaba, BAAI]
denied_families: [qwen, bge, gte]
"""


def test_repo_files_pass_and_ship_no_model() -> None:
    checker = _checker()
    assert checker.main(["--allowlist", str(ALLOWLIST), "--manifest", str(MANIFEST)]) == 0
    allowlist = checker.load_allowlist(ALLOWLIST)
    assert allowlist.allowed == []
    assert {"qwen", "bge", "gte"} <= set(allowlist.denied_families)


def test_entry_not_on_the_allowlist_fails(tmp_path: Path) -> None:
    checker = _checker()
    allow = _write(tmp_path / "allow.yaml", ALLOW_ONE)
    manifest = _write(
        tmp_path / "manifest.yaml",
        "models:\n  - id: example-org/other-model\n    publisher: Example Org\n",
    )
    assert checker.main(["--allowlist", str(allow), "--manifest", str(manifest)]) == 1


def test_allowed_entry_passes(tmp_path: Path) -> None:
    checker = _checker()
    allow = _write(tmp_path / "allow.yaml", ALLOW_ONE)
    manifest = _write(
        tmp_path / "manifest.yaml",
        "models:\n  - id: example-org/demo-ner\n    publisher: Example Org\n",
    )
    assert checker.main(["--allowlist", str(allow), "--manifest", str(manifest)]) == 0


@pytest.mark.parametrize(
    ("model_id", "publisher"),
    [
        ("Qwen/Qwen3-0.6B", "Alibaba"),
        ("BAAI/bge-small-en-v1.5", "BAAI"),
        ("thenlper/gte-small", "Example Org"),
        ("someone/qwen-ner-finetune", "Someone"),
    ],
)
def test_denied_publisher_or_family_fails_even_when_allowlisted(
    tmp_path: Path, model_id: str, publisher: str
) -> None:
    checker = _checker()
    allow = _write(
        tmp_path / "allow.yaml",
        ALLOW_ONE.replace("example-org/demo-ner", model_id).replace("Example Org", publisher, 1),
    )
    manifest = _write(
        tmp_path / "manifest.yaml",
        f"models:\n  - id: {model_id}\n    publisher: {publisher}\n",
    )
    assert checker.main(["--allowlist", str(allow), "--manifest", str(manifest)]) == 1


def test_family_match_is_on_word_parts_not_substrings(tmp_path: Path) -> None:
    checker = _checker()
    allowlist = checker.load_allowlist(_write(tmp_path / "allow.yaml", ALLOW_ONE))
    assert checker.denied_reason("example-org/budgeted-ner", "Example Org", allowlist) is None
    assert checker.denied_reason("example-org/bge-ner", "Example Org", allowlist) is not None


def test_unreadable_allowlist_fails_closed(tmp_path: Path) -> None:
    checker = _checker()
    allow = _write(tmp_path / "allow.yaml", "allowed: not-a-list\n")
    manifest = _write(tmp_path / "manifest.yaml", "models: []\n")
    assert checker.main(["--allowlist", str(allow), "--manifest", str(manifest)]) == 1
