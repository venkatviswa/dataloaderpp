"""INT-051: the delimiter guess reads the first lines and never a value out (EXP-01)."""

from pathlib import Path

import pytest

from dataloaderpp.core.imports import (
    DELIMITER_CANDIDATES,
    GUESS_SAMPLE_BYTES,
    CsvEncodingError,
    DelimiterGuess,
)
from dataloaderpp.engines.delimiter_guess import guess_delimiter

SECRETISH = "Canary Q. Personfield"


def _guess(tmp_path: Path, content: bytes, *, encoding: str = "utf-8", quote: str = '"'):  # type: ignore[no-untyped-def]
    path = tmp_path / "in.csv"
    path.write_bytes(content)
    return guess_delimiter(path, encoding=encoding, quote=quote)


def test_candidates_in_order_of_preference() -> None:
    assert DELIMITER_CANDIDATES == (",", "\t", ";", "|", "~", "^")


@pytest.mark.parametrize("delimiter", [",", "\t", ";", "|", "~", "^"])
def test_each_candidate_found(tmp_path: Path, delimiter: str) -> None:
    rows = [["Name", "Phone", "City"], ["Ann", "001", "Oslo"], ["Bo", "002", "Rome"]]
    content = "\n".join(delimiter.join(row) for row in rows).encode()
    guess = _guess(tmp_path, content)
    assert guess == DelimiterGuess(delimiter=delimiter, consistent=True, records_checked=3)


def test_comma_preferred_when_two_split_every_line(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"a,b|c\n1,2|3\n4,5|6\n")
    assert guess.delimiter == ","
    assert guess.consistent


def test_quoted_delimiters_ignored(tmp_path: Path) -> None:
    content = b'Name|Note\n"Smith, Ann"|"a, b, c"\n"Lee, Bo"|"x"\n'
    guess = _guess(tmp_path, content)
    assert guess.delimiter == "|"
    assert guess.consistent


def test_other_quote_character_used(tmp_path: Path) -> None:
    content = b"Name;Note\n'a;b';c\n'd;e;f';g\n"
    assert _guess(tmp_path, content, quote="'").delimiter == ";"


def test_decimal_commas_in_a_semicolon_file(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"Amount;Rate\n1,50;2,25\n3,10;0,5\n")
    assert guess.delimiter == ";"


def test_colons_in_times_never_chosen(tmp_path: Path) -> None:
    content = b"Start Time;End Time\n10:00:00;11:30:00\n12:00:00;13:00:00\n"
    assert _guess(tmp_path, content).delimiter == ";"


def test_one_column_file_gives_comma(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"Name\nAnn\nBo\n")
    assert guess == DelimiterGuess(delimiter=",", consistent=True, records_checked=3)


def test_disagreeing_lines_give_the_best_and_not_consistent(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"a|b|c\n1|2|3\n4|5|6\n7|8\n9|10|11\n")
    assert guess.delimiter == "|"
    assert not guess.consistent


def test_blank_lines_skipped(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"a\tb\n\n1\t2\n\n")
    assert guess == DelimiterGuess(delimiter="\t", consistent=True, records_checked=2)


def test_quoted_line_break_counts_as_one_record(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b'a~b\n"one\ntwo"~x\n3~4\n')
    assert guess == DelimiterGuess(delimiter="~", consistent=True, records_checked=3)


def test_at_most_100_records_checked(tmp_path: Path) -> None:
    content = b"a|b\n" + b"1|2\n" * 150 + b"no delimiter here\n"
    guess = _guess(tmp_path, content)
    assert guess == DelimiterGuess(delimiter="|", consistent=True, records_checked=100)


def test_record_cut_by_the_sample_dropped(tmp_path: Path) -> None:
    line = b"aaaaaaaaaa|bbbbbbbbbb|cccccccccc\n"
    content = line * (GUESS_SAMPLE_BYTES // len(line) + 50)
    assert len(content) > GUESS_SAMPLE_BYTES
    guess = _guess(tmp_path, content)
    assert guess.consistent
    assert guess.records_checked == min(100, GUESS_SAMPLE_BYTES // len(line))


def test_long_lines_cut_by_the_sample_dropped(tmp_path: Path) -> None:
    line = ("x" * 3000 + "|" + "y" * 3000 + "\n").encode()
    content = line * 20
    guess = _guess(tmp_path, content)
    assert guess.delimiter == "|"
    assert guess.consistent
    assert guess.records_checked == GUESS_SAMPLE_BYTES // len(line)


def test_multibyte_character_cut_at_the_boundary(tmp_path: Path) -> None:
    line = "é|ü\n".encode()
    prefix = b"a|\n"
    content = prefix + line * (GUESS_SAMPLE_BYTES // len(line) + 10)
    assert (GUESS_SAMPLE_BYTES - len(prefix)) % len(line) == 1  # the cut falls inside "é"
    guess = _guess(tmp_path, content)
    assert guess.delimiter == "|"
    assert guess.consistent


def test_utf16_and_latin1(tmp_path: Path) -> None:
    assert _guess(tmp_path, "a;b\nä;ö\n".encode("utf-16"), encoding="utf-16").delimiter == ";"
    assert _guess(tmp_path, "a|b\nä|ö\n".encode("latin-1"), encoding="latin-1").delimiter == "|"


def test_cp1252(tmp_path: Path) -> None:
    content = "Name;Price\n\u201cAnn\u201d;\u20ac5\n".encode("cp1252")
    guess = _guess(tmp_path, content, encoding="cp1252")
    assert guess == DelimiterGuess(delimiter=";", consistent=True, records_checked=2)


def test_cp1252_bytes_it_does_not_define_refused(tmp_path: Path) -> None:
    with pytest.raises(CsvEncodingError):
        _guess(tmp_path, b"a;b\n\x81;x\n", encoding="cp1252")


def test_byte_order_mark_ignored(tmp_path: Path) -> None:
    guess = _guess(tmp_path, b"\xef\xbb\xbfa\tb\n1\t2\n")
    assert guess == DelimiterGuess(delimiter="\t", consistent=True, records_checked=2)


def test_wrong_encoding_refused_without_values(tmp_path: Path) -> None:
    content = ("a|b\n" + SECRETISH + "|x\n").encode("utf-16")
    with pytest.raises(CsvEncodingError) as caught:
        _guess(tmp_path, content)
    assert SECRETISH not in str(caught.value)


def test_empty_file_gives_comma_with_no_records(tmp_path: Path) -> None:
    assert _guess(tmp_path, b"") == DelimiterGuess(
        delimiter=",", consistent=True, records_checked=0
    )


def test_guess_holds_no_value(tmp_path: Path) -> None:
    guess = _guess(tmp_path, f"Name|Note\n{SECRETISH}|x\n".encode())
    assert SECRETISH not in guess.model_dump_json()
    assert SECRETISH not in repr(guess)
