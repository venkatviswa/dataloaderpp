"""Planted canary values for the redaction tests (INT-005, CLI-08, AC-17).

Every value is made up for these tests. None is a real secret, person or record. Later
intents reuse this list to check that their stores, logs and outputs never hold a planted
value.
"""

# Secrets a session can hold. These are registered with the redactor, as the app will do
# when it reads a secret from the keyring. The secret scanner would flag the first two, so
# each carries the scanner's line marker; the marker covers that one line only.
REGISTERED_SECRETS: tuple[str, ...] = (
    "00D5g00000CANARY!AQ0AQCanaryAccessTokenValue.0123456789abcdef",  # nosecret: made up
    "5Aep861CanaryRefreshTokenValue0123456789ABCDEFGHIJ",  # nosecret: made up
    "CanaryClientSecret9F8E7D6C5B4A",
)

# Secrets the redactor must catch by pattern alone, without being told about them.
PATTERN_SECRETS: tuple[str, ...] = (
    "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJjYW5hcnkifQ.Q2FuYXJ5U2lnbmF0dXJl",
    "00D5g00000OTHERX!AQ4AQUnregisteredSessionCanary.zzzz",
)

# Record values: what a CSV row or a Salesforce record could hold.
RECORD_VALUES: tuple[str, ...] = (
    "Canary Q. Personfield",
    "canary.personfield@example.invalid",
    "+1-555-0100-9137",
    "1 Canary Lane, Nowhereville",
    "ACME-CANARY-ACCOUNT-7731",
)

PLANTED: tuple[str, ...] = REGISTERED_SECRETS + PATTERN_SECRETS + RECORD_VALUES
