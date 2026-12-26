# INT-139: Masking keys and namespaces

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.4 steps 3 and 7
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none

## Why

Deterministic tokens and the same person across objects (INT-140, INT-141) need a secret
key per client project and namespace, kept where reports and bundles never reach it.

## Scope

- `core/masking_keys.py`: `MaskKeyRef` (keyring service `dataloaderpp-mask/<client>`,
  account `<key_ref>#<namespace>`), `MaskKey.digest` (HMAC-SHA256 over length-prefixed
  namespace, token domain, strategy version and value), new keys of 32 random bytes.
- `application/privacy/keys.py`: `MaskKeyService` create (never replaces), key, rotate
  (a key for a new namespace; returns the policy one version up; the old key stays),
  delete.
- `OsKeyringStore` takes masking key references too; still the only code that touches the
  keyring.
- tests/security/test_privacy_scan_keeps_no_values.py covers INT-136 to INT-139.

## Constraints

- The key never appears in a repr, a log line, an error or a pickle.
- Masking keys sit under a service apart from sign-in tokens and per client.
- No new library: `secrets`, `hmac`, `hashlib`, `base64` and the approved `keyring`.

## Out of scope

- Screens for keys (INT-144), `dlpp privacy key` commands (INT-145), exporting or
  sharing a key between computers (needs its own decision).

## Open questions

- None.
