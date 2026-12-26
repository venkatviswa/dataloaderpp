"""Industry starter policies (INT-146, SPEC §8.7).

Five rules files ship with the app as proposals: general CRM, healthcare, financial
services, insurance and public sector. Each is in draft mode, where gaps are reported but
don't block, and a draft policy can't approve a masked table, so a starter is off until
someone reviews it and sets ``mode = "strict_sandbox"``. A copy keeps the file's notes and
takes its own policy ID, namespace and key reference. Every example in them is synthetic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources
from typing import Final

from dataloaderpp.application.privacy.policies import parse_policy
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.privacy_policy import MaskingPolicy, PolicyInvalidError


class StarterNotFoundError(DataLoaderError):
    code = "privacy_starter_not_found"

    def __init__(self, name: str) -> None:
        names = ", ".join(s.name for s in STARTERS)
        super().__init__(f"There is no starter policy named {name!r}. Starters: {names}.")


class StarterTargetExistsError(DataLoaderError):
    code = "privacy_starter_target_exists"

    def __init__(self) -> None:
        super().__init__("The output file already exists; nothing was written.")


@dataclass(frozen=True, slots=True)
class Starter:
    name: str
    title: str
    covers: str


STARTERS: Final = (
    Starter("general-crm", "General CRM", "Contact, Lead, Account and Case"),
    Starter("healthcare", "Healthcare", "patient or member, record numbers, claims and notes"),
    Starter("financial-services", "Financial services", "tax IDs, income and bank details"),
    Starter("insurance", "Insurance", "policyholder, policy, claim and beneficiary"),
    Starter("public-sector", "Public sector", "citizen IDs, household and eligibility data"),
)

#: The top-level lines a copy replaces. Each starter has each one once, before any table.
_SETTINGS: Final = ("policy_id", "identity_namespace", "key_ref")


def find_starter(name: str) -> Starter:
    wanted = name.strip().lower()
    found = next((s for s in STARTERS if s.name == wanted), None)
    if found is None:
        raise StarterNotFoundError(name)
    return found


def starter_text(name: str) -> str:
    """The starter's rules file as shipped, notes included."""
    starter = find_starter(name)
    package = resources.files("dataloaderpp.application.privacy") / "starters"
    return (package / f"{starter.name}.toml").read_text(encoding="utf-8")


def starter_policy(name: str) -> MaskingPolicy:
    return parse_policy(starter_text(name))


def starter_copy(
    name: str,
    *,
    policy_id: str | None = None,
    identity_namespace: str | None = None,
    key_ref: str | None = None,
) -> tuple[str, MaskingPolicy]:
    """The starter's text with its own ID, namespace and key reference, still a draft.

    The new values are checked by parsing the result, so a bad one is refused as an invalid
    policy and nothing is written."""
    text = starter_text(name)
    for setting, value in zip(_SETTINGS, (policy_id, identity_namespace, key_ref), strict=True):
        if value is None:
            continue
        if '"' in value or "\\" in value or "\n" in value:
            raise PolicyInvalidError(f"{setting} can't hold quotes, backslashes or line breaks.")
        pattern = re.compile(rf'^{setting} = "[^"\n]*"$', re.MULTILINE)
        text, count = pattern.subn(f'{setting} = "{value}"', text, count=1)
        if count != 1:  # pragma: no cover - every shipped starter has each setting
            raise PolicyInvalidError(f"the starter has no {setting} line")
    return text, parse_policy(text)
