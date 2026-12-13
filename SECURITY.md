# Security policy

DataLoader++ handles Salesforce access and client data, so we treat security reports as a priority.

## Reporting a vulnerability

Please report privately through GitHub's "Report a vulnerability" (private security advisory) on this repository. Do not open a public issue, and do not include real client data, org IDs, tokens or screenshots of a real org. A synthetic reproduction is ideal.

We aim to acknowledge a report within 3 business days and to agree on a fix and disclosure timeline with you. (Response targets to be confirmed before the repository is public.)

## Supported versions

| Version | Supported |
|---|---|
| Latest MVP preview (0.x) | Yes, fixes go into the next preview |
| Older previews | No |

## What counts

In scope: anything that lets data reach the wrong org, a write happen without approval, a secret or record value reach a log or file it shouldn't, sign-in or binding checks be bypassed, or a malicious import or recipe run code. See docs/THREAT_MODEL.md.

Out of scope: a compromised endpoint, OS screen capture, and issues in Salesforce itself (report those to Salesforce).

## Our commitments

- No username-password sign-in; secrets only in the OS keyring or a CI secret store.
- No telemetry by default.
- Dependencies locked, audited per release, with an SBOM attached to each release.
