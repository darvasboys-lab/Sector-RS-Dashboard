# Unified release wiring — 16 December 2026

Candidate only, not a deployment approval.

The release generator now starts the exact manifest-pinned Telegram overlay using its existing --run entry point, preserving the existing state paths, environment, and two-user separation. The legacy pinned Telegram patch installer is historical and should not be executed for this release. No Telegram message formatting, signal rules, portfolio logic, frontend, scanner, or Executor code was changed.

Added offline tests for both single- and two-user generated service commands and the exact overlay against the isolated checkout. Added the existing mobile sort/live-pulse test to the normal offline suite. Updated manifest and bootstrap checksum references.

Local validation on a copy of the captured source: both new Python tests passed; overlay compact/design4/holdings checks passed, V2 feed self-test passed, mobile sort/live-pulse assertions passed. The tested release-generator and new test-file bytes were matched by SHA-256 before committing. Full repository offline suite, remaining feature parity checks, deployment and refresh lifecycle, and authenticated browser/Telegram verification are still outstanding. Do not promote or deploy until reviewed.
