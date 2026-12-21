# Veritas 1.0.0-rc.1

**Local research candidate. Production decision remains NO-GO.**

This package fixes a reproducible point through Phase 39 for engineering
review. It contains the research code, test harness, synthetic records,
reports and historical patch proposals. It does not publish a release,
install a storefront, change Saleor defaults or include Docker images.

## Reproduce the review

Extract the ZIP into a writable directory. From the extracted folder use
CPython 3.15.2, the tested interpreter. Offline verification uses the
standard library and local worker processes. Docker, a running shop and
network access are unnecessary.

    python -B verify_rc.py

A successful run exits zero, reports 221 phase tests and nine additional
checks and keeps production_ready false. The additional checks cover
original recovery and checkout records, Phase 6 offline and seeded cases,
Phases 7 and 8, both Phase 11 runs and the Phase 38/39 outcome replay.
The verifier rejects missing or changed inventory entries and runs the
audits in a temporary copy. Keep assertions enabled. A replay validates
saved evidence, without repeating live Saleor traffic or measuring new
performance. Use the [runbook](RUNBOOK.md) only for isolated integration
work. Use a separate copy for new trials.

To rebuild the same local snapshot run `python -B build_rc.py` from
the candidate directory. The builder uses rc-files.txt, validates the
extracted archive, tests rejection of a changed report and writes a ZIP,
SHA-256 sidecar and validation JSON under release/. Compare the ZIP with
the supplied checksum before extracting. The checksum detects changes
relative to a trusted copy. There is no publisher signature. Rebuilding
from edited inputs creates a different artifact.

## Business decision

The [Phase 39 report](phase39-report.json) covers 26 matched source carts
per path across two deliberately selected sets of restriction changes.

| Outcome | Original consent | Explicit renewal |
| --- | ---: | ---: |
| Completed orders | 4 | 10 |
| Attempts refused because the revision had changed | 12 | 2 |
| Required in-flight rollbacks | 4 | 4 |

All four baseline purchases were preserved. Six additional purchases
completed after fresh confirmation. The audits checked 56 openings and
14 orders with retained lines. They found zero unsafe restores, restricted
commits or duplicate orders on these guarded paths. Scripted acceptance
and free products preclude a real conversion or revenue estimate.

| Component | Candidate decision |
| --- | --- |
| Revision fence, order receipts and retained cart checks | Keep as the local reference path. |
| Phase 39 renewal | Keep opt-in for controlled evaluation. Never retry an uncertain commit. |
| Advice and customer patience models | Retain as simulations. No authority to restore or buy. |
| Admission cap, worker placement, combined mutations, collection and session tuning | Experimental only. Median, tail, abandonment or order outcomes were inconsistent. |
| Earlier comparisons and excluded trials | Preserve for audit. In particular, exclude saleor25-fb96cf360e.jsonl from success claims because of a seeded discount. |

## Production readiness

The [saved environment checks](phase33-environment.json) found debug mode,
an environment-supplied API secret, images without digest pins and no
explicit non-root API user. They found no published fixture ports or
privileged containers. This is a historical Compose inspection. No
current production environment has been assessed.

| Open issue | Evidence needed before deployment |
| --- | --- |
| Restriction completeness | Establish an authoritative input boundary, missing-tail detection and reconciliation after partitions or restart. |
| Identity and enforcement | Authenticate owners and isolate tenants. Show every order entry point enforces the fence and consent scope. |
| Money and inventory | Exercise paid checkout, tax, shipping, reservations, retries, refunds and idempotent payment and webhook effects. |
| Deployment configuration | Disable debug, verify secret delivery and rotation, pin images and verify effective permissions and network protections. |
| Capacity and incident response | Agree checkout and abandonment targets, test representative multi-replica traffic, live alerts, rollback and recovery. |

Any unsafe opening, restricted order, duplicate, unauthorized disclosure
or unexplained receipt discrepancy blocks promotion. Preserve the fence
when disabling experiments. Follow [the runbook](RUNBOOK.md) for
containment. This assessment is scoped to the supplied project evidence.
