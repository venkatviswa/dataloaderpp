# INT-070: Final checks just before sending

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §11.2, AC-06, AC-07, AC-11, AC-24
- **ADRs touched:** none
- **Size:** none on its own
- **Status:** dropped
- **Mockup:** none

## Why

From the Dec 15 outside review (docs/delivery/review-2026-12-15-execution.md), finding 3: right before the first request, run the plan and approval checks again, hash the artifact's bytes again, and journal a hash of the serialized payload and the row identities sent.

## Why dropped

Folded into INT-066 on Dec 15 at Venkat's pick ("Yes, that order"). Its checks and tests are INT-066's: the send service runs under a per-job run lock, checks the plan and approval again inside it, checks the artifact's bytes, and binds the exact requests to the job as hashes. A mismatch refuses the send with nothing sent. See docs/intents/INT-066-plan-create-and-run/.
