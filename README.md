# Veritas · Safe checkout recovery for Saleor

[![Offline evidence replay](https://github.com/iam-hariii/veritas-checkout-recovery/actions/workflows/replay.yml/badge.svg?branch=main)](https://github.com/iam-hariii/veritas-checkout-recovery/actions/workflows/replay.yml) · [Apache 2.0](LICENSE)

**Can a marketplace save a purchase when a listing changes during checkout, without selling a restricted item?**

Veritas tests that question with real Saleor GraphQL mutations in a local fixture. It checks current restrictions before commit, protects the remaining cart and lets a buyer confirm a fresh offer after a verified release.

**[Try the interactive demo](https://iam-hariii.github.io/veritas-checkout-recovery/) · [Walkthrough](docs/DEMO.md) · [Architecture](#how-checkout-stays-safe) · [Evidence](research/phase39-report.json) · [Releases](https://github.com/iam-hariii/veritas-checkout-recovery/releases)**

## Six additional purchases, no baseline orders lost

Two runs tested 13 scripted scenarios each. Every scenario used two separate existing carts, one for each path. The second run reversed the case order and swapped the selected listing.

| Outcome across 26 pairs | Original approval | Fresh confirmation |
| --- | ---: | ---: |
| Orders completed | 4 | **10** |
| Submissions rejected for an already changed revision | 12 | **2** |
| Required rollbacks after a change in flight | 4 | **4** |
| Carts unchanged without an order | 22 | **16** |

The candidate preserved **all four** baseline purchases. Across both paths, the audit reconciled 14 orders, 14 retained lines and 56 listing openings. It observed **zero unsafe restores, restricted purchases or duplicate orders**.

These were deliberately selected, zero-total cases with scripted buyers. The experiment shows which orders recovery can preserve. Live conversion, customer acceptance and revenue remain unknown.

## Try the replay

Open the [hosted replay](https://iam-hariii.github.io/veritas-checkout-recovery/) or download this repository and open [demo/index.html](demo/index.html) offline. Start with **Release during checkout**, then switch to **Block during checkout** and **Buyer declines**. Only the first should recover an order.

[![Side-by-side checkout replay showing a rollback followed by a fresh purchase of item B while item A remains in the cart](docs/replay.png)](docs/DEMO.md)

Prefer a terminal? From the repository root, use the Python standard library. The candidate was verified on CPython 3.15.2.

```bash
python -B demo.py --check
python -B demo.py --check --case during_hold
python -B research/verify_rc.py
```

The first two commands verify the saved evidence and print outcomes for both runs. The third checks the candidate inventory and runs 221 phase tests plus nine additional offline checks in a temporary copy. Docker is only needed to collect new integration records.

## How checkout stays safe

![Architecture diagram tracing restriction history, the transaction boundary and recovery rules](docs/architecture.svg)

1. **Close on change.** PostgreSQL records each restriction event and disables the listing together. The reconciler can publish only the exact revision approved by the authority.
2. **Check again before commit.** Derive the listing set from locked cart lines. After the native Saleor mutations, recheck every purchased revision under lock. Commit the order and receipts together or roll back.
3. **Recover with permission.** After a known rollback and verified release, offer one replacement at the original expiry. Confirm unchanged terms with the buyer. If a response was lost, reconcile the stored outcome before any retry.

See the [transaction and failure model](research/ARCHITECTURE.md) and [incident runbook](research/RUNBOOK.md).

## A faster check can still lose orders

In [Phase 38](research/README.md#phase-38---faster-first-cart-checks-and-abandonment), initial cart checks improved in 83 of 96 pairs. Both paths completed 73 orders. Reuse reduced abandonments from 17 to 15, but on-time deliveries fell from 22 to 21 and three individual trials lost orders. Reuse stayed experimental. Those losses prompted the next question. When should a changed approval lead to a fresh offer?

## Review the implementation

| Question | Start here |
| --- | --- |
| What makes a listing eligible? | [Revision policy](research/policy.py) and [publication fence](research/phase12.py) |
| How is a mixed cart protected? | [Receipt check](research/phase13.py) and [partial purchase](research/probe15.py) |
| What if the reply disappears? | [Outcome reconciliation](research/phase31.py) |
| Can two confirmations win? | [Renewal logic](research/phase39.py), [concurrent Saleor probe](research/probe39.py) and [tests](research/test_phase39.py) |
| How were outcomes counted? | [Independent auditor](research/audit39.py), [matched comparison](research/summary39.py) and [experiment history](research/README.md) |

**Status** · Local research candidate 1.0.0-rc.1. Production remains **no-go**. Important gaps include authoritative feed completeness, real buyer identity, payment and inventory side effects, and multi-replica operation. The [release assessment](research/RELEASE.md) details the evidence required before deployment.

## License and attribution

The original Veritas code and documentation are available under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution and the [Saleor BSD 3-Clause notice](third-party-saleor.txt) for upstream terms. Third-party materials retain their own licenses. The Apache grant covers the tooling and documentation only. Raw experiment records and standalone media are outside its scope.
