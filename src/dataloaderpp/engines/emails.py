"""What makes an email address bad (INT-092, SPEC §7.2): the shapes Salesforce rejects on
an email field. Used by the Check emails step, by Validate and by the final pre-send
check, so all three agree. Nothing here looks the domain up: no network call.

An address is bad when, after trimming, it has no @ or more than one, nothing before the
@, no dot after the @ (or a dot at either end of the part after it), a space, or more
than 80 characters. A blank value is not an address and is never bad here.
"""

from __future__ import annotations

from typing import Final

import polars as pl

#: Salesforce's length for an email field.
EMAIL_MAX_LENGTH: Final = 80


def email_problem(text: pl.Expr) -> pl.Expr:
    """The reason code for a trimmed address that is bad, or null when it is fine or
    blank. Codes, in the order they are checked: ``email_no_at``, ``email_many_at``,
    ``email_no_local``, ``email_no_dot``, ``email_space``, ``email_too_long``."""
    ats = text.str.count_matches("@", literal=True)
    local = text.str.split_exact("@", 1).struct.field("field_0")
    domain = text.str.split_exact("@", 1).struct.field("field_1")
    bad_domain = (
        ~domain.str.contains(".", literal=True)
        | domain.str.starts_with(".")
        | domain.str.ends_with(".")
    )
    blank = text.is_null() | (text == "")
    return (
        pl.when(blank)
        .then(pl.lit(None, dtype=pl.String))
        .when(ats == 0)
        .then(pl.lit("email_no_at"))
        .when(ats > 1)
        .then(pl.lit("email_many_at"))
        .when(local == "")
        .then(pl.lit("email_no_local"))
        .when(bad_domain)
        .then(pl.lit("email_no_dot"))
        .when(text.str.contains(r"\s"))
        .then(pl.lit("email_space"))
        .when(text.str.len_chars() > EMAIL_MAX_LENGTH)
        .then(pl.lit("email_too_long"))
    )


def tidy_email(text: pl.Expr, *, whole: bool) -> pl.Expr:
    """A trimmed address with the part after the @ in lower case, or all of it when
    ``whole``. The part before the @ is kept as typed unless ``whole``: some mail systems
    treat it as case-sensitive."""
    if whole:
        return text.str.to_lowercase()
    parts = text.str.split_exact("@", 1)
    return pl.concat_str(
        [
            parts.struct.field("field_0"),
            pl.lit("@"),
            parts.struct.field("field_1").str.to_lowercase(),
        ]
    )
