"""Sensitive field detection contracts (INT-136, PRV-01, PRV-05, SPEC §8.1).

A detector looks at a column two ways: its name, matched against alias dictionaries, and
its values, matched against a pattern (RE2 syntax, run by DuckDB, so a pattern's run time
grows only with the text it reads) or a value dictionary. Every value is scanned; nothing
is sampled (PRV-05).

Some formats are ambiguous on their own: nine digits are not automatically a tax ID, and
a date is not automatically a birthdate (§8.3). Such a detector reports only when the
column's name points to it too (``needs_name``).

A result holds counts and a redacted shape of matching values (``999-99-9999``), never a
record value. Detection finds candidates; it is not proof that a column holds no personal
data, and a full scan still has false negatives (§8.1).
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Final, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.models import Count
from dataloaderpp.core.schema import ApiName

DETECTORS_VERSION: Final = "privacy-detectors/1"
#: Custom patterns are short, so a reviewer can read them.
MAX_PATTERN: Final = 200
MAX_ALIAS: Final = 64
MAX_CUSTOM_RULES: Final = 50
#: Longest redacted shape kept as evidence.
MAX_SHAPE: Final = 24
LIMITATION: Final = (
    "Detection finds likely sensitive fields from names, patterns and dictionaries. "
    "It is not proof that a field holds no personal data."
)


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class SensitiveCategory(StrEnum):
    """The supported categories of §8.1."""

    NAME = "name"
    SSN = "ssn"
    TIN_EIN = "tin_ein"
    ITIN = "itin"
    PHONE = "phone"
    EMAIL = "email"
    POSTAL_ADDRESS = "postal_address"
    BIRTHDATE = "birthdate"
    GOVERNMENT_ID = "government_id"
    MEMBER_ID = "member_id"
    FINANCIAL_ACCOUNT = "financial_account"
    USERNAME = "username"
    IP_ADDRESS = "ip_address"
    URL = "url"
    GEOGRAPHIC = "geographic"
    FINANCIAL_ATTRIBUTE = "financial_attribute"
    HEALTH = "health"
    FREE_TEXT = "free_text"


CATEGORY_LABELS: Final[dict[SensitiveCategory, str]] = {
    SensitiveCategory.NAME: "Person name",
    SensitiveCategory.SSN: "Social Security number",
    SensitiveCategory.TIN_EIN: "Tax ID or EIN",
    SensitiveCategory.ITIN: "ITIN",
    SensitiveCategory.PHONE: "Phone number",
    SensitiveCategory.EMAIL: "Email address",
    SensitiveCategory.POSTAL_ADDRESS: "Postal address",
    SensitiveCategory.BIRTHDATE: "Birthdate",
    SensitiveCategory.GOVERNMENT_ID: "Government ID",
    SensitiveCategory.MEMBER_ID: "Member, MRN or policy ID",
    SensitiveCategory.FINANCIAL_ACCOUNT: "Financial account number",
    SensitiveCategory.USERNAME: "Username",
    SensitiveCategory.IP_ADDRESS: "IP address",
    SensitiveCategory.URL: "URL",
    SensitiveCategory.GEOGRAPHIC: "Geographic data",
    SensitiveCategory.FINANCIAL_ATTRIBUTE: "Financial attribute",
    SensitiveCategory.HEALTH: "Health condition or diagnosis",
    SensitiveCategory.FREE_TEXT: "Free text",
}


class Detector(_Contract):
    """One way to recognise a category. ``pattern`` must match the whole trimmed value."""

    id: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")
    category: SensitiveCategory
    aliases: tuple[str, ...] = ()
    pattern: str | None = Field(default=None, max_length=1000)
    #: Lower-case values; a value matches when it is one of them.
    values: tuple[str, ...] = ()
    needs_name: bool = False
    custom: bool = False

    @model_validator(mode="after")
    def _something_to_match(self) -> Self:
        if not self.aliases and self.pattern is None and not self.values:
            raise ValueError("a detector needs aliases, a pattern or values")
        if self.needs_name and not self.aliases:
            raise ValueError("a detector that needs a name match needs aliases")
        return self


class CustomRuleInvalidError(DataLoaderError):
    code = "privacy_custom_rule_invalid"

    def __init__(self, reason: str) -> None:
        super().__init__(f"This custom rule can't be used: {reason}.")


class CustomRule(_Contract):
    """A user's extra aliases or pattern for a category (§8.1)."""

    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$")
    category: SensitiveCategory
    aliases: tuple[str, ...] = ()
    pattern: str | None = None
    needs_name: bool = False

    @field_validator("aliases")
    @classmethod
    def _short_aliases(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for alias in value:
            if not normalize_name(alias) or len(alias) > MAX_ALIAS:
                raise ValueError(f"each alias has 1 to {MAX_ALIAS} letters or digits")
        return value

    @field_validator("pattern")
    @classmethod
    def _short_pattern(cls, value: str | None) -> str | None:
        if value is not None and not 0 < len(value) <= MAX_PATTERN:
            raise ValueError(f"a pattern has 1 to {MAX_PATTERN} characters")
        return value

    @model_validator(mode="after")
    def _something_to_match(self) -> Self:
        if not self.aliases and self.pattern is None:
            raise ValueError("a rule needs aliases or a pattern")
        if self.needs_name and not self.aliases:
            raise ValueError("a rule that needs a name match needs aliases")
        return self

    def detector(self) -> Detector:
        return Detector(
            id=f"custom.{self.id}",
            category=self.category,
            aliases=self.aliases,
            pattern=self.pattern,
            needs_name=self.needs_name,
            custom=True,
        )


class Candidate(_Contract):
    """One detector's finding on one field (§8.1 detector result)."""

    category: SensitiveCategory
    detector_id: str
    detector_version: str
    confidence: float = Field(ge=0, le=1)
    name_match: bool
    match_count: Count
    scanned_count: Count
    #: Redacted shapes of matching values (letters as A or a, digits as 9); never a value.
    evidence: tuple[str, ...] = ()

    @property
    def level(self) -> str:
        if self.confidence >= 0.85:
            return "high"
        return "medium" if self.confidence >= 0.6 else "low"


#: Salesforce's Data Sensitivity Level values (FieldDefinition.SecurityClassification) that
#: mark a field as sensitive; Public and Internal don't (INT-137, PRV-02).
SENSITIVE_LEVELS: Final = frozenset({"Confidential", "Restricted", "MissionCritical"})
#: Most fields one object's sensitivity entry may hold.
MAX_OBJECT_FIELDS: Final = 5000
MAX_COMPLIANCE_TAGS: Final = 20
LabelText = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_ ]+$")]


class FieldSensitivity(_Contract):
    """What the org itself says about one field: its Data Sensitivity Level and its
    Compliance Categorization tags (such as PII or HIPAA). Admin-set labels, not values."""

    field: ApiName
    level: LabelText | None = None
    compliance: tuple[LabelText, ...] = Field(default=(), max_length=MAX_COMPLIANCE_TAGS)

    @property
    def marked(self) -> bool:
        return self.level in SENSITIVE_LEVELS or bool(self.compliance)


class ObjectSensitivity(_Contract):
    """The sensitivity labels of one object's fields, read with one query (INT-137)."""

    object_name: ApiName
    fields: tuple[FieldSensitivity, ...] = Field(default=(), max_length=MAX_OBJECT_FIELDS)

    def for_field(self, name: str) -> FieldSensitivity | None:
        wanted = name.strip().lower()
        return next((f for f in self.fields if f.field.lower() == wanted), None)

    def marked(self) -> tuple[FieldSensitivity, ...]:
        return tuple(f for f in self.fields if f.marked)


class SensitivitySource(Protocol):
    """Where an object's sensitivity labels come from (the connector, INT-137)."""

    def sensitivity(self, object_name: str) -> ObjectSensitivity: ...


class FieldDetection(_Contract):
    field_id: str = Field(min_length=1)
    scanned_count: Count
    candidates: tuple[Candidate, ...] = ()
    #: The org's own label for the column's field, when the table's object is known and
    #: the column name is a field of it (INT-137).
    org: FieldSensitivity | None = None

    @property
    def flagged(self) -> bool:
        return bool(self.candidates) or (self.org is not None and self.org.marked)

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


class DetectionReport(_Contract):
    detectors_version: str = DETECTORS_VERSION
    rows: Count
    fields: tuple[FieldDetection, ...]
    custom_rules: tuple[str, ...] = ()
    limitation: str = LIMITATION

    def flagged(self) -> tuple[FieldDetection, ...]:
        return tuple(f for f in self.fields if f.flagged)


_CAMEL: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_SPLIT: Final = re.compile(r"[^0-9a-z]+")
_SUFFIX: Final = re.compile(r"(__c|__pc|__s)$", re.IGNORECASE)


def normalize_name(name: str) -> tuple[str, ...]:
    """Words of a field name: ``MailingPostalCode`` and ``Mailing_Postal_Code__c`` both
    give ``("mailing", "postal", "code")``."""
    stripped = _SUFFIX.sub("", name.strip())
    return tuple(w for w in _SPLIT.split(_CAMEL.sub(" ", stripped).lower()) if w)


def name_matches(name: str, aliases: tuple[str, ...]) -> bool:
    """True when the words of one alias appear in order, side by side, in the name."""
    words = normalize_name(name)
    for alias in aliases:
        want = normalize_name(alias)
        if want and any(
            words[i : i + len(want)] == want for i in range(len(words) - len(want) + 1)
        ):
            return True
    return False


def confidence(*, name_match: bool, has_values: bool, share: float | None) -> float:
    """How sure a finding is. ``share`` is the matching share of non-blank values, or None
    when the detector has no value test."""
    if share is None:
        return 0.75 if name_match else 0.0
    if name_match:
        if share >= 0.5:
            return 0.95
        if share > 0:
            return 0.8
        return 0.6 if not has_values else 0.5
    if share >= 0.8:
        return 0.8
    if share >= 0.3:
        return 0.6
    return 0.4 if share > 0 else 0.0


def shape(text: str) -> str:
    """A redacted shape: upper-case letters become A, others a, digits 9; the rest stays."""
    out = []
    for char in text[:MAX_SHAPE]:
        if char.isdigit():
            out.append("9")
        elif char.isalpha():
            out.append("A" if char.isupper() else "a")
        else:
            out.append(char)
    return "".join(out) + ("…" if len(text) > MAX_SHAPE else "")


_DATE: Final = (
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9:.]+Z?)?|[0-9]{1,2}/[0-9]{1,2}/([0-9]{2}|[0-9]{4}))"
)
#: ICD-10 diagnosis code shapes (INT-152). Any code in a column named for health, such as
#: E11, E119 or E11.9; in a column whose name says nothing, only the dotted form (E11.9),
#: because three-character codes look like everyday values such as B2B.
_ICD10: Final = "[A-TV-Za-tv-z][0-9][0-9A-Za-z](\\.?[0-9A-Za-z]{1,4})?"
_ICD10_DOTTED: Final = "[A-TV-Z][0-9][0-9A-Z]\\.[0-9A-Z]{1,4}"
#: Column names that mean a health condition or diagnosis (INT-152). A bare "condition"
#: is left out, because it also names a product's state or terms and conditions.
_HEALTH_NAMES: Final = (
    "diagnosis",
    "diagnoses",
    "dx",
    "icd",
    "icd9",
    "icd10",
    "icd code",
    "medical condition",
    "medical conditions",
    "health condition",
    "health conditions",
    "chronic condition",
    "chronic conditions",
    "primary condition",
    "secondary condition",
    "pre existing condition",
    "pre existing conditions",
    "preexisting condition",
    "preexisting conditions",
    "disease",
    "illness",
    "comorbidity",
    "comorbidities",
    "allergy",
    "allergies",
)
_OCTET: Final = r"(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
_MBI_LETTER: Final = "[AC-HJKMNP-RT-Yac-hjkmnp-rt-y]"
#: Common US given names (public frequency lists), lower case, to spot name columns
#: whose header says nothing.
_GIVEN_NAMES: Final = (
    "james", "mary", "robert", "patricia", "john", "jennifer", "michael", "linda", "david",
    "elizabeth", "william", "barbara", "richard", "susan", "joseph", "jessica", "thomas",
    "sarah", "christopher", "karen", "charles", "lisa", "daniel", "nancy", "matthew",
    "betty", "anthony", "sandra", "mark", "margaret", "donald", "ashley", "steven",
    "kimberly", "andrew", "emily", "paul", "donna", "joshua", "michelle", "kenneth",
    "carol", "kevin", "amanda", "brian", "melissa", "george", "deborah", "timothy",
    "stephanie", "ronald", "dorothy", "jason", "rebecca", "edward", "sharon", "jeffrey",
    "laura", "ryan", "cynthia", "jacob", "amy", "gary", "kathleen", "nicholas", "angela",
    "eric", "shirley", "jonathan", "brenda", "stephen", "emma", "larry", "anna", "justin",
    "pamela", "scott", "nicole", "brandon", "samantha", "benjamin", "katherine", "samuel",
    "christine", "gregory", "debra", "alexander", "rachel", "patrick", "carolyn", "frank",
    "janet", "raymond", "maria", "jack", "olivia", "dennis", "heather", "jerry", "helen",
)  # fmt: skip

BUILT_IN: Final[tuple[Detector, ...]] = (
    Detector(
        id="email",
        category=SensitiveCategory.EMAIL,
        aliases=("email", "e mail", "mail address"),
        pattern=r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
    ),
    Detector(
        id="phone.us",
        category=SensitiveCategory.PHONE,
        aliases=("phone", "mobile", "cell", "fax", "telephone", "tel"),
        pattern=r"(\+?1[ .-]?)?(\([0-9]{3}\)|[0-9]{3})[ .-]?[0-9]{3}[ .-]?[0-9]{4}",
    ),
    Detector(
        id="phone.intl",
        category=SensitiveCategory.PHONE,
        aliases=("phone", "mobile", "telephone"),
        pattern=r"\+[0-9][0-9 ().-]{6,18}[0-9]",
    ),
    Detector(
        id="ssn.dashed",
        category=SensitiveCategory.SSN,
        aliases=("ssn", "social security", "soc sec"),
        pattern=r"[0-9]{3}-[0-9]{2}-[0-9]{4}",
    ),
    Detector(
        id="ssn.digits",
        category=SensitiveCategory.SSN,
        aliases=("ssn", "social security", "soc sec"),
        pattern=r"[0-9]{9}",
        needs_name=True,
    ),
    Detector(
        id="tin_ein",
        category=SensitiveCategory.TIN_EIN,
        aliases=("tin", "tax id", "taxpayer id", "ein", "employer id", "fein", "tax number"),
        pattern=r"[0-9]{2}-?[0-9]{7}|[0-9]{3}-?[0-9]{2}-?[0-9]{4}",
        needs_name=True,
    ),
    Detector(
        id="itin",
        category=SensitiveCategory.ITIN,
        aliases=("itin",),
        pattern=r"9[0-9]{2}-?(5[0-9]|6[0-5]|7[0-9]|8[0-8]|9[0-2]|9[4-9])-?[0-9]{4}",
        needs_name=True,
    ),
    Detector(
        id="birthdate",
        category=SensitiveCategory.BIRTHDATE,
        aliases=("birthdate", "birth date", "date of birth", "dob", "birthday"),
        pattern=_DATE,
        needs_name=True,
    ),
    Detector(
        id="address.street",
        category=SensitiveCategory.POSTAL_ADDRESS,
        aliases=("street", "address", "address line", "addr"),
    ),
    Detector(
        id="address.zip",
        category=SensitiveCategory.POSTAL_ADDRESS,
        aliases=("zip", "postal code", "postcode", "zip code"),
        pattern=r"[0-9]{5}(-[0-9]{4})?|[A-Za-z][0-9][A-Za-z] ?[0-9][A-Za-z][0-9]",
        needs_name=True,
    ),
    Detector(
        id="geo.place",
        category=SensitiveCategory.GEOGRAPHIC,
        aliases=("city", "county", "state", "province", "country", "region", "town"),
    ),
    Detector(
        id="geo.coordinates",
        category=SensitiveCategory.GEOGRAPHIC,
        aliases=("latitude", "longitude", "lat", "lng", "lon", "geolocation"),
        pattern=r"[+-]?[0-9]{1,3}\.[0-9]{3,}",
        needs_name=True,
    ),
    Detector(
        id="name.person",
        category=SensitiveCategory.NAME,
        aliases=(
            "first name",
            "last name",
            "middle name",
            "full name",
            "given name",
            "surname",
            "family name",
            "maiden name",
            "firstname",
            "lastname",
            "contact name",
            "patient name",
            "member name",
        ),
    ),
    Detector(
        id="name.given_values",
        category=SensitiveCategory.NAME,
        values=_GIVEN_NAMES,
    ),
    Detector(
        id="government.id",
        category=SensitiveCategory.GOVERNMENT_ID,
        aliases=(
            "passport",
            "driver license",
            "drivers license",
            "driving licence",
            "license number",
            "national id",
            "state id",
            "medicare",
            "medicaid",
            "mbi",
        ),
    ),
    Detector(
        id="government.mbi",
        category=SensitiveCategory.GOVERNMENT_ID,
        aliases=("medicare", "mbi", "beneficiary id"),
        pattern=(
            f"[1-9]{_MBI_LETTER}({_MBI_LETTER}|[0-9])[0-9]-?{_MBI_LETTER}({_MBI_LETTER}|[0-9])"
            f"[0-9]-?{_MBI_LETTER}{{2}}[0-9]{{2}}"
        ),
        needs_name=True,
    ),
    Detector(
        id="member.id",
        category=SensitiveCategory.MEMBER_ID,
        aliases=(
            "member id",
            "member number",
            "mrn",
            "medical record",
            "patient id",
            "policy number",
            "policy id",
            "subscriber id",
            "claim number",
            "member key",
            "health plan id",
        ),
    ),
    Detector(
        id="financial.card",
        category=SensitiveCategory.FINANCIAL_ACCOUNT,
        aliases=("card number", "credit card", "card no", "pan", "cc number"),
        pattern=r"[0-9]{4}([ -]?[0-9]{4}){2}[ -]?[0-9]{1,7}",
    ),
    Detector(
        id="financial.account",
        category=SensitiveCategory.FINANCIAL_ACCOUNT,
        aliases=(
            "account number",
            "bank account",
            "routing number",
            "routing",
            "iban",
            "aba",
            "acct number",
        ),
    ),
    Detector(
        id="financial.iban",
        category=SensitiveCategory.FINANCIAL_ACCOUNT,
        aliases=("iban", "bank account"),
        pattern=r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}",
        needs_name=True,
    ),
    Detector(
        id="username",
        category=SensitiveCategory.USERNAME,
        aliases=("username", "user name", "login", "user id", "handle", "screen name"),
    ),
    Detector(
        id="ip.v4",
        category=SensitiveCategory.IP_ADDRESS,
        aliases=("ip", "ip address", "ipv4", "client ip"),
        pattern=f"({_OCTET}\\.){{3}}{_OCTET}",
    ),
    Detector(
        id="ip.v6",
        category=SensitiveCategory.IP_ADDRESS,
        aliases=("ip", "ipv6", "ip address"),
        pattern=r"[0-9A-Fa-f]{0,4}(:[0-9A-Fa-f]{0,4}){2,7}",
        needs_name=True,
    ),
    Detector(
        id="url",
        category=SensitiveCategory.URL,
        aliases=("url", "website", "web site", "link", "homepage"),
        pattern=r"((https?|ftp)://|www\.)[^ ]+",
    ),
    Detector(
        id="financial.attribute",
        category=SensitiveCategory.FINANCIAL_ATTRIBUTE,
        aliases=(
            "income",
            "salary",
            "wage",
            "credit score",
            "net worth",
            "balance",
            "household income",
            "debt",
        ),
    ),
    Detector(
        id="health.condition",
        category=SensitiveCategory.HEALTH,
        aliases=_HEALTH_NAMES,
    ),
    Detector(
        id="health.icd10",
        category=SensitiveCategory.HEALTH,
        aliases=_HEALTH_NAMES,
        pattern=_ICD10,
        needs_name=True,
    ),
    Detector(
        id="health.icd10_dotted",
        category=SensitiveCategory.HEALTH,
        pattern=_ICD10_DOTTED,
    ),
    Detector(
        id="free_text",
        category=SensitiveCategory.FREE_TEXT,
        aliases=(
            "description",
            "notes",
            "note",
            "comments",
            "comment",
            "narrative",
            "details",
            "body",
            "message",
            "remarks",
        ),
    ),
)

#: Free text without a telling name: at least this share of values is long and has spaces.
FREE_TEXT_LENGTH: Final = 80
FREE_TEXT_SHARE: Final = 0.3


def detectors(custom: tuple[CustomRule, ...] = ()) -> tuple[Detector, ...]:
    if len(custom) > MAX_CUSTOM_RULES:
        raise CustomRuleInvalidError(f"at most {MAX_CUSTOM_RULES} custom rules")
    ids = [rule.id for rule in custom]
    if len(set(ids)) != len(ids):
        raise CustomRuleInvalidError("two rules have the same ID")
    return BUILT_IN + tuple(rule.detector() for rule in custom)
