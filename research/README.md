# Veritas recovery

**1.0.0-rc.1 is a local research candidate through Phase 39. Production is a no-go.**

Start with the [release assessment](RELEASE.md), [architecture](ARCHITECTURE.md)
and [operations runbook](RUNBOOK.md). Run `python -B verify_rc.py` from
the extracted candidate for offline regression and evidence checks.

The [latest paired results](phase39-report.json) preserved four baseline
orders and recovered six more with explicit fresh consent. The findings
apply to scripted, zero-total Saleor scenarios. The sections below retain
the original chronology, including unsuccessful experiments and controls.

## Historical handoff

The handoff is confirmed. Phase 4 and the original checkout evidence can be replayed
with `python -B audit_recovery.py` and `python -B verify_saleor.py`. The saved seeded
Saleor trials scored latest per reason 14/16 and both the revision ledger and Veritas
16/16. A separate offline missing-tail probe fooled all three. Veritas-Readme.txt
describes the earlier fixture package. Keep the original scripts and evidence intact.

## Phase 5 - When can we safely reopen checkout?

For an initially hidden listing, prevent restores under an active restriction and
minimize eligible time spent hidden. No customer acquisition or customer data is needed.
Run `python -B test_phase5.py` here to replay and verify phase5.jsonl.
Use `python -B phase5.py` to emit fresh JSON lines to stdout.

Local SQLite experiment only. Twelve scripted schedules x three policies x three
recovery modes = 108 trials. Each policy produced the same results per mode.

| Recovery mode | Unsafe restores | Restricted intervals open | Eligible intervals hidden |
| --- | ---: | ---: | ---: |
| Delivered feed only | 6 | 12 | 4 |
| Authoritative snapshot | 3 | 6 | 3 |
| Snapshot with atomic revision check | 0 | 0 | 4 |

Each row covers 12 schedules for one policy. Count each committed hidden-to-open
transition against the hand-labelled source state at write time. Count exposure and
avoidable downtime at the end of each retry interval against an ideal always-current
writer. An unsafe opening can persist across intervals. The model only restores,
so it cannot revoke an earlier opening. Intervals are synthetic, with no conversion
to seconds, orders, revenue or production rates.

All policies have identical source access, delivery prefixes, retry opportunities and
faults within each mode. Feed ignores the available source. Snapshot reads the full
source before deciding. Checked also requires the source sequence to match within
the listing update. Offline means no source read. Disconnect removes access to the
revision check after reading while ordinary listing writes remain available.
A second connection commits scripted changes between read and write. Closing the
worker before commit models rollback. Losing the acknowledgement after commit
tests whether a fresh worker repeats the write. No process or network was killed.

The extra hidden interval versus snapshot came from a new block and release between
read and write. The checked writer deferred even though the new state was clear.
Its other three intervals came from one outage and two interrupted writes.
The benefit belongs to the write protocol. No policy demonstrated an advantage.

## Next decision

Test one bounded re-read after a stale write against the same schedules and repeated
revision churn. Require zero unsafe restores and fewer eligible intervals hidden,
and count extra source reads. Before recommending an upstream change, verify a
real integration can enforce this atomic condition. This experiment assumes a
contiguous append-only source in the same database as the listing. A separate
remote read cannot establish that guarantee. No Saleor integration or upstream
defect is established by Phase 5.

## Phase 6 - Reopen sooner after a rejected write

A rejected revision check allows one immediate fresh read. Re-evaluate all holds
and require the new revision at commit. Stop on a second mismatch, an outage or a
block. Never retry an ambiguous commit immediately. The next worker checks listing
visibility first. The retry budget is per scheduled attempt.

| Schedules | Retry budget | Unsafe restores | Eligible intervals hidden | Source read attempts |
| --- | ---: | ---: | ---: | ---: |
| Original 12 | 0 | 0 | 4 | 23 |
| Original 12 | 1 | 0 | 3 | 25 |
| Three additional stress cases | 0 | 0 | 2 | 6 |
| Three additional stress cases | 1 | 0 | 2 | 9 |

Across 15 schedules the seller regained one eligible interval at the cost of five
additional read attempts (29 to 34, including failed attempts, excluding commit
checks and listing reads). Only revision_changed_but_clear improved. The first
conditional write failed after a new block and release. Re-reading allowed checkout
immediately. Repeated changes ending clear or blocked and an unavailable retry
source gave no additional benefit. Keep the cap at one for further evaluation.
Do not infer a production percentage, elapsed time or revenue from these fixtures.

### Verification

Run from this directory with Python 3.

- `python -B audit6.py` checks all three policies offline against the Phase 5 checked
  traces and the new schedules. They tie. See phase6-offline.txt.
- `python -B audit6.py saleor6-3fc0af42af.jsonl` audits the saved seeded Saleor 3.23
  run. Veritas only, 15 paired schedules, 30 initially hidden trials, 68 follow-up
  observations. All target and sibling GraphQL checkoutCreate results matched the
  expected state, including quantity and variant identity. No payment or order.
- For a fresh run with the cached Phase 4 Docker images, run
  `python -B saleor6.py setup`, then `python -B saleor6.py run`. Audit the printed
  JSONL path. Always run `python -B saleor6.py down` after use to remove the
  disposable project and its volumes. Retain the original JSONL for comparison.

The runner reuses Phase 4 setup and checkout controls. probe6.py uses a separate
PostgreSQL connection to inject scripted appends into a test-only history row.
The recovery transaction locks that row with SELECT FOR UPDATE, checks its length
as the version of a contiguous append-only history, then conditionally updates the
Saleor listing via Django ORM. The lock holds through commit. This requires every
source writer to share the row and transaction boundary. The source, outages,
rollback and lost acknowledgement are controlled fixtures. Checkout creation,
listing updates and PostgreSQL locking ran against the actual upstream image.
The probe does not test independent remote authorities, production concurrency,
native appeals, revocation after a successful restore or a public mutation for
conditional writes. No upstream defect or deployment is claimed.

Next measure elapsed checkout unavailability and source load under competing
writers before recommending deployment. Check whether the source owner can
implement the same atomic write guarantee at the intended integration boundary.

## Phase 7 - Elapsed recovery under PostgreSQL contention

Replay with `python -B audit7.py saleor7-d367bd2ab8.jsonl`. A fresh run uses
`python -B saleor6.py setup`, `python -B saleor7.py`, then the audit with the
new filename and `python -B saleor6.py down`. Use Python 3.10+ with assertions on.

Ten pairs per outcome, alternating method order. A second PostgreSQL connection
held the test authority row until pg_blocking_pids confirmed the recovery worker
was waiting. The writer then committed a new restriction alone or with its
release. Both methods rejected the stale read. The baseline waited 250 ms before
another attempt. The retry re-read immediately. Both used 40 authority reads
across their 20 trials. All 20 blocked trials stayed closed and all 20 eligible
trials reopened. Sibling checkout passed before and after every trial.

| Eligible endpoint | Baseline median | Retry median | Median paired saving | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| Listing write returned | 261.858 ms | 11.525 ms | 249.844 ms | 10/10 |
| Successful checkout response | 396.702 ms | 200.164 ms | 184.854 ms | 8/10 |

Measure with a monotonic clock from just before the authority transaction commits.
This includes commit overhead. The second endpoint includes checkout processing.
Neither measures the exact first instant a customer could buy. Paired savings
are medians of individual differences. The configured wait explains most of
the write improvement. The result is specific to one fixture, one retry delay
and coordinated contention. No production seller losses or revenue inferred.

### Upstream test candidate

[Saleor issue 19790](https://github.com/saleor/saleor/issues/19790) describes
variant availability. The [mutation](https://github.com/saleor/saleor/blob/32422bc0e03eb6f099eaa327feba817a6a549190/saleor/graphql/product/mutations/channels.py#L710-L795)
locks listings. The [existing test](https://github.com/saleor/saleor/blob/32422bc0e03eb6f099eaa327feba817a6a549190/saleor/graphql/product/tests/mutations/test_variant_channel_listing_availability_update.py)
checks SQL ordering. The proposed test_variant_availability_contention.py.txt
checks the resulting decision under a real lock wait. The waiting helper should
propose reopening after a committed disable and skip a redundant disable.
Both cases passed in the seeded image. The runner also executed the draft body
with seeded objects in place of upstream pytest fixtures. The full upstream
pytest environment remains unverified. No defect reproduced or submission made.

The timed trials use the Phase 6 custom authority and ORM update. The separate
native checks exercise Saleor's decision helper, not a revision-aware GraphQL
mutation. All checkout observations use checkoutCreate. Next validate the draft
in the upstream test suite and measure retry load with realistic polling delays.

## Phase 8 - When does an immediate retry help?

Use one immediate retry after a stale commit when the next scheduled attempt
would be delayed. An immediate scheduler already provides similar recovery in
this experiment. Keep the one-retry cap. Phase 6 showed that repeated changes
can consume extra reads without reopening sooner.

Saleor 3.23.56, revision db84d73a152c7e6f6a38af9ca80217ed0d3b63a4.
Run `python -B audit8.py saleor8-287712b268.jsonl` to audit the 144 seeded trials.
The 72 blocked trials stayed closed, all 72 eligible trials opened, and sibling
controls passed throughout. Each arm used 120 authority read attempts. This
excludes listing reads, lock queries and benchmark instrumentation.

| Competing writers | Baseline wait (ms) | Baseline checkout (ms) | Retry checkout (ms) | Paired checkout saving (ms) | Retry faster | Paired write saving (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 241.50 | 198.02 | 19.37 | 3/4 | 1.33 |
| 0 | 50 | 245.65 | 213.73 | 35.00 | 2/4 | -2.58 |
| 0 | 250 | 166.92 | 220.77 | -38.11 | 1/4 | -0.57 |
| 1 | 0 | 195.00 | 219.79 | -1.64 | 2/4 | 2.29 |
| 1 | 50 | 305.53 | 215.71 | 96.49 | 4/4 | 49.62 |
| 1 | 250 | 463.43 | 190.61 | 272.30 | 4/4 | 249.61 |
| 3 | 0 | 189.89 | 219.39 | -18.41 | 2/4 | -1.45 |
| 3 | 50 | 264.10 | 181.51 | 79.66 | 4/4 | 50.17 |
| 3 | 250 | 485.23 | 213.79 | 292.70 | 4/4 | 268.39 |

Times are medians. Savings are medians of within-pair baseline minus retry.
Four pairs per outcome per cell alternate which arm runs first. With zero
writers neither arm waits or retries. Differences there illustrate timing noise.
With contention, one or three PostgreSQL writers queue on the same test authority
row. Each assigns its revision while holding the row lock. The last writer leaves
the listing blocked or clears it. PostgreSQL blocker observations and final source
history are saved. The baseline waits only after a stale decision. With a zero
delay it starts another recovery cycle immediately. The retry checks again in
the same cycle. No additional changes are scheduled during that second read.

Timing starts immediately before the last writer commits, or at recovery start
for controls. Endpoints are the return of the listing transaction and the first
successful checkoutCreate response. This excludes earlier queue time and includes
checkout processing. The configured delay explains the main write improvement.
Four pairs cannot establish production latency, safety rates or financial impact.
A preliminary run failed a revision-order assertion and was excluded. The final
harness allocates revisions under lock and audits order from committed lengths.

### Upstream test validation

The original Saleor variant availability mutation module passed all 28 cases.
Both new tests passed under the real pytest fixtures. See phase8-pytest.log
for the 30 results and one assertion-rewriting warning. Scope is this module
plus the proposed tests. No full-repository run, bug claim or external submission.
saleor-availability-contention.patch adds only the test file. It was checked
with git apply --check --whitespace=error and applied in a temporary repository.
The patch normalizes line endings and trims a trailing blank line from the draft.

For a fresh run use the cached images and Python 3.10+ with assertions enabled.
Run these in sequence and always clean up the disposable project with the last
command, even on failure. The pytest run uses a separate test database and one
worker. The timed run reuses the Phase 6 authority and listing transaction.

    python -B saleor6.py setup
    python -B upstream8.py
    python -B saleor6.py run8
    python -B audit8.py <new-evidence-file>
    python -B saleor6.py down

## Phase 9 - When should a worker skip the retry?

Keep the Phase 6 single retry for a delayed scheduler when seller availability
takes priority. When the next scheduled attempt is immediate, let that attempt
do the work. Do not enable the feedback policies by default. A prior failure
cannot tell us that the next approval will also arrive during contention.

phase9.py wraps the existing checked recovery function. Use one controller per
listing and channel in a serial worker. After a retry encounters another stale
revision or an unavailable source, skip1 and skip2 suppress the next one or two
stale retry opportunities. Guarded waits for two consecutive such failed retry
outcomes before skipping one. A different second outcome resets that streak.
Ordinary first attempts do not consume the cooldown. State is in memory.
The controller sees scheduler delay and returned actions only. It does not see
the scenario name, future changes or eligibility label. Every restore still
requires the same authoritative revision check.

Run `python -B audit9.py` to regenerate phase9-simulated.jsonl and
`python -B test_phase9.py` to test the controller. Each episode starts hidden
with a fresh simulated history. Only feedback carries between episodes. The
original 15 histories run in fixture order, so their aggregate depends on that
order. Stress streams repeat 12 episodes on a single logical key.

Cells show eligible hidden intervals / authority read attempts.

| Offline stream | Scheduled | Fixed retry | Skip 1 | Skip 2 | Guarded |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 6/29 | 5/34 | 5/33 | 5/32 | 5/33 |
| Clear after first race | 12/24 | 0/24 | 0/24 | 0/24 | 0/24 |
| Repeated revision churn | 12/24 | 12/36 | 12/30 | 12/28 | 12/32 |
| Retry unavailable | 12/24 | 12/36 | 12/30 | 12/28 | 12/32 |
| Churn then clear, alternating | 12/24 | 6/30 | 12/30 | 9/27 | 6/30 |
| Six churn then six clear | 12/24 | 6/30 | 6/27 | 6/26 | 6/28 |
| Two churn then clear, repeated | 12/24 | 8/32 | 8/28 | 12/28 | 12/32 |
| Blocked | 0/24 | 0/36 | 0/30 | 0/30 | 0/36 |

All streams had zero observed unsafe openings. This is an offline model only.
Reads include failed attempts and exclude lock and listing queries. The 250 ms
input selects the delayed branch. The same decisions occur at 50 ms. No wall
clock time, database throughput or revenue was measured in Phase 9. The zero
delay check verifies delegation to the scheduler, without modeling elapsed time.
Phase 8 remains the last timed Saleor experiment.

### Local contribution review

Use saleor-phase9.patch for review. It retains the Python syntax tree of the
two tests exercised in Phase 8. Ruff 0.12.12 in the Saleor image formatted and
linted the source. The resulting patch passed git apply --check --whitespace=error
and application in a temporary Git repository. The formatted version has not
had a separate pytest run. The earlier 30-test log is phase8-pytest.log.
No production bug was reproduced. The incremental coverage is the outcome
of an actual lock wait, beyond checking the generated SQL. The reviewer should
consider whether PostgreSQL polling, timing sensitivity and transaction test
overhead justify that coverage.

[Saleor contribution rules](https://github.com/saleor/saleor/blob/main/CONTRIBUTING.md)
require active use, deployment or maintenance, personal review and validation,
and prior discussion with maintainers. Seeded trials alone do not establish
eligibility. The local prototype preceded any confirmed discussion. The
[PR template](https://github.com/saleor/saleor/blob/main/.github/PULL_REQUEST_TEMPLATE.md)
requires a corresponding issue for external contributions. The historical spec
does not establish approval for this test. Maintainer communications must be
personally written by the contributor. No issue, message or PR was submitted.

## Phase 10 - Recovery with separate database owners

**Decision.** Require a current authority decision at admission. Treat a prepared
listing as private. Stop checkout when the authority is unreachable. One immediate
retry after a confirmed stale version recovered one additional eligible interval
at a cost of 13 additional recovery requests in these fixtures. The test provides
no evidence for a larger retry budget.

| Local comparison | Scheduled only | One immediate retry |
| --- | ---: | ---: |
| Scenarios | 17 | 17 |
| Committed activations | 16 | 16 |
| Unsafe activations | 0 | 0 |
| Restricted or quarantined intervals admitted | 0/12 | 0/12 |
| Eligible intervals denied | 8/23 | 7/23 |
| Recovery request attempts | 96 | 109 |

The gain came from a block and release arriving between preparation and activation.
Two consecutive changes still cost one interval. Four other denials came from
unavailable services and two from authority crashes around commit. Both crash
cases eventually opened exactly once. A committed activation can coexist with
denied checkout during an outage. Count successful admissions separately.
The denominator is a scripted mix of faults. These are interval counts, not
elapsed time, production failure rates, traffic forecasts or revenue. Request
counts include attempted recovery calls to unavailable peers and exclude fault
injection, evidence inspection and checkout itself. Every checkout with a
prepared version requires an authority call.

### Safety boundary

phase10.py uses two spawned processes with independent SQLite files and local
request/reply pipes. Each fixture owns one listing in one channel. Commerce can
prepare a revision but cannot independently open access. The authority atomically
checks the full history and exact prepared revision, then records activation.
Any new event invalidates the activation in the same transaction. Duplicates are
idempotent. Sequence gaps and conflicts persistently quarantine the listing for
review. There is no automated quarantine reset. Lost replies never justify a
blind retry. A later scheduled attempt reconciles the committed state.

The admission transaction checks the exact prepared revision, current authority
revision, active grant and all restrictions together. This transaction defines
the admission instant. A later block stops subsequent checkouts. It cannot
cancel an already admitted transaction. The protocol assumes a trusted worker,
a complete authority log, durable databases and no path bypassing the gate.
An upstream block that has not reached the authority is outside this guarantee.

This is a local split-service prototype. It changes the integration contract.
It does not make a remote Saleor flag update atomic. The checkout is a test
admission record, with no Saleor mutation, payment, order or real traffic.
A production integration would need an enforceable admission boundary for every
purchase path. A standalone preflight request would leave a race before checkout.

### Reproduction and checks

Run from this folder with Python 3.10+ and assertions enabled.

- `python -B audit10.py` runs both arms of all 17 schedules. It stops processes,
  kills authority workers before or after commit, restarts them with the same
  database files, and regenerates phase10-local.jsonl after the checks pass.
- `python -B test_phase10.py` checks paired histories, activation prefixes against
  the independent revision ledger, admission counts and totals. It also injects
  a block between the commerce read and admission, restarts both services and
  verifies that quarantine survives a further restart.

Next test the enforcement point against actual checkout paths, including an
already-created cart. Measure the added authority latency and outage cost
before recommending a deployment.

## Phase 11 - New and existing Saleor carts

**Result.** In the extended run, all seven activations matched a cleared revision.
No blocked target sale committed. Both an existing single-item cart and an
existing mixed cart completed after reapproval. In a separate mixed cart the
customer could remove the restricted line and complete the remaining eligible
item while the restriction stayed active. Preserve that removal path. Never
silently discard items or make the customer rebuild a cart.

The extended run is saleor11-3bd8c6a039.jsonl. The first run,
saleor11-aaa76c4cb5.jsonl, covers the same core checks before adding removal.
Both used the same disposable seeded Saleor project with a fresh restriction
authority for each run. They are repeated fixtures, not independent samples.

### Business outcomes in the extended run

- 25 core functional requests. Nine succeeded, including three sibling controls.
  Seven denials were due to an existing block, four to a block injected after
  the native mutation, and five to authority unavailability. All 16 denials
  preserved cart count, tested cart lines and order count. Five exercised
  rollback after native processing. The five outage denials are an availability
  cost for eligible customers.
- The two original cart IDs persisted across blocks and outages. A request to add
  an unrestricted item to a restricted cart was also denied. After recovery,
  the existing target quantity changed to two and both carts produced the
  expected zero-total orders.
- Five extra removal-path operations created a sibling cart, added the target,
  denied completion, deleted exactly that target line with checkoutLinesDelete,
  then completed the sibling-only order. The authority state stayed blocked
  throughout denial, deletion and completion. This adds one denial and one
  zero-total order to the core results.
- Separate native controls hid the variant in Saleor itself. Creation, add,
  update and completion each returned UNAVAILABLE_VARIANT_IN_CHANNEL. Saleor
  already enforces its own listing flag here. The experiment covers a separate
  restriction authority when the local listing still permits purchase.

### Local timing

Six paired observations per path per run, alternating order and rolling back
both arms around the same carts. Milliseconds below. The paired delta is the
median of guarded minus native response times. Gate time includes local calls
to read preparation, read authority state and decide admission. It excludes
cart locking. Measurements exclude final outer commit and post-commit work.

| GraphQL operation | Extended native median | Extended guarded median | Extended paired delta | Extended gate median | First run paired delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| checkoutCreate | 221.930 | 284.541 | +13.707 | 19.082 | +27.442 |
| checkoutLinesAdd | 261.937 | 263.169 | +20.162 | 26.454 | -13.957 |
| checkoutLinesUpdate | 321.204 | 302.272 | -6.771 | 27.578 | +89.773 |
| checkoutComplete | 446.636 | 429.174 | -10.349 | 15.711 | -121.186 |

The sign changes and small sample prevent a reliable end-to-end latency claim.
The authority counter also includes decisions in rolled-back timing pairs.
It is not a measure of completed orders or money saved.

### Enforcement boundary

The probe invokes real Saleor 3.23 GraphQL mutations through Django's test
client. It uses zero-priced, non-shipping, untracked inventory fixtures in one
channel. No customer traffic or external payment provider was involved.
The adapter locks the stored checkout and its lines in a PostgreSQL transaction
and checks existing membership plus incoming variant IDs. Target requests need
the Phase 10 worker processes and current active revision. After native execution
the authority must admit that same revision before the adapter permits commit.
Raw native payloads for rejected writes are internal audit evidence only.

This is a test adapter for fixed GraphQL documents. It is not installed across
Saleor. Direct requests, other mutations, payments, external effects, and
concurrent cart writers remain outside this validation. Authority admission
and PostgreSQL commit are separate transactions. A block after admission but
before commit remains a gap for a strict commit-time guarantee. Do not treat
zero observed unsafe restores as proof of production safety.

### Reproduction

Run with Python 3.10+ with assertions enabled in this folder. The first two
commands below audit stored evidence without Docker. To repeat the extended
run, use the cached Phase 4 images and run the remaining commands in order.
Always run the final cleanup even on failure.

    python -B audit11.py saleor11-aaa76c4cb5.jsonl
    python -B audit11.py saleor11-3bd8c6a039.jsonl
    python -B saleor6.py setup
    python -B saleor11.py
    python -B audit11.py <printed-file>
    python -B saleor6.py down

## Phase 12 - Order commitment and restriction ordering

**Decision.** A previously approved listing can continue through an authority
outage only if the commerce database is the mandatory first stop for every
restriction. Keep Phase 11's fail-closed behavior wherever that prerequisite
cannot be enforced. Do not use a cached permission with an independent feed.

The local experiment in saleor12-ad3331e0a6.jsonl used real Saleor GraphQL
mutations and PostgreSQL with the Phase 10 authority in a separate process.
The previous reference is saleor11-3bd8c6a039.jsonl on the same image.

| Outcome | Phase 12 observation |
| --- | --- |
| Local restores | 8 approved, zero unsupported |
| Restriction committed first | 3/3 tentative orders rolled back, carts preserved |
| After reapproval | 3/3 of those original cart IDs completed |
| Checkout obtained the final lock first | 3/3 orders committed before the restriction |
| Eligible outage operations | 5/5 accepted vs 0/5 in Phase 11 |
| Protected order commits | 9 unique cart receipts |
| Unrestricted sibling | 1 additional order while the target was blocked offline |

The five outage probes were creation, addition, quantity update and two
completions. They included a disconnect after native checkout processing.
The ten orders were free, non-shipping fixtures. This experiment gives no
estimate of revenue, production availability or average conversion.

### Ordering contract

1. Store the next contiguous event and disable the listing's local permission
   in one durable PostgreSQL transaction before delivering that event remotely.
   A block takes effect at this local commit. A failed write cannot be acknowledged.
   An exact duplicate is harmless. Conflicting duplicates and gaps quarantine
   the key. A release alone never enables access.
2. Replay the local log to the authority, confirm preparation and activation
   at the same revision, then conditionally publish only if the local revision
   is unchanged and outside quarantine. A newer block prevented publication
   of revision 16 even though the remote authority had already approved it.
   The mixed cart waited through the outage and stale approval until revision 18.
3. For protected mutations, recheck the exact enabled revision under a shared
   row lock held through the Saleor transaction. Commit a unique cart receipt
   with the order. A competing restriction takes an exclusive row lock. Its
   worker observed the committed receipt and order count in each checkout-first
   race. PostgreSQL blocker IDs prove actual overlap. The opposite ordering
   leaves neither an order nor a receipt.

This defines safety by commit order. A restriction request arriving after
checkout takes the lock may wait. The observed competing enqueue durations
were 46.87, 248.99 and 885.44 ms including database work. They are not pure
lock wait times or a latency guarantee. A requirement to cancel on request
arrival would need different semantics. Measure this delay under load before
considering deployment.

The fixture covers one listing and channel, four fixed mutations and controlled
writers. It changes the authority ingestion contract. No production enforcement
prevents direct Saleor requests or independent authority writes. Missed events
before ingestion, payments, external side effects, multi-listing locking and
database outages remain outside the evidence. The full log replay and serialized
reconciliation are prototype choices. A production deployment needs durable
routing, retry and monitoring of unpublished changes.

### Verification

Replay the saved audit and its five altered-evidence checks with
`python -B test_phase12.py`. For a new disposable run use the cached images
and Python 3.10+ with assertions enabled. Always run cleanup after testing.

    python -B saleor6.py setup
    python -B saleor12.py
    python -B audit12.py <printed-file>
    python -B saleor6.py down

## Phase 13 - Multi-listing checkout under concurrent restrictions

**Decision.** Keep the all-lines commit check. The tested implementation did
not meet the business goal of keeping mixed carts moving under sustained changes.
In the slower run no mixed cart completed during the changing-restriction window.
Preserving the cart made a later retry possible. It does not establish that a
customer would wait or return.

| Observed outcome | First run | Per-thread handler run |
| --- | ---: | ---: |
| Baseline completions with no changes | 16/16 | 16/16 |
| Changing-restriction window | 71.83 s | 133.86 s |
| Four checkout streams overlapping | 54.62 s | 115.09 s |
| First-pass mixed orders | 14/48 | 0/48 |
| First-pass single-item orders | 32/48 | 11/48 |
| Initially closed carts | 35 | 54 |
| Rolled back at final revision check | 15 | 31 |
| Same carts completed in recovery | 50/50 | 85/85 |
| Recovery batch duration | 40.22 s | 436.70 s |
| Single-item commits with other gate observed closed | 15 | 6 |
| Of those, other listing had an active hold | 14 | 4 |
| Median successful checkout during changes | 1.79 s | 9.24 s |
| Block writes | 10 | 18 |
| Block enqueue median / maximum | 59.72 / 236.94 ms | 187.62 / 1006.63 ms |
| Release to published median / maximum | 274.49 / 885.42 ms | 561.13 / 2801.28 ms |
| Verified openings including initial approval | 12 | 20 |
| Unsafe restores / restricted commits observed | 0 / 0 | 0 / 0 |

The two complete runs contain 224 distinct zero-value orders within their
respective fixture runs and 336 committed listing receipts. Each run has
16 baseline carts plus 96 traffic carts, followed by exactly one retry for
each unsuccessful cart after all releases. These are scripted orders, not
revenue. Of 192 traffic carts, 57 completed immediately and 135 required the
recovery batch. Recovery was intentionally deferred. Its duration is neither
a measured customer wait nor an estimate of production downtime.

### Design and evidence

Each run used two separately governed Saleor variants in one channel. Each
had its own Phase 10 authority and commerce process, Phase 12 log and local
permission. Four concurrent workers each processed four baseline carts and
24 traffic carts. Two requested both variants in opposite input orders. The
other two requested one variant each. Two independent writers alternated
restrictions and releases. The clients were closed-loop with denial pacing
based on baseline latency capped at three seconds, reached in both runs.
The writers used different duty cycles. Nine of 20 event commits in the first
run and 25 of 36 in the second fell inside a checkout attempt touching that
listing. No production throughput or latency target was assumed.

phase13.py reads the complete set of keys derived from stored checkout lines.
It takes shared locks in PostgreSQL key order after native checkout processing,
then requires an exact match to the initial approved revisions. A closed,
missing, quarantined or changed key rejects the entire cart. The order and
all receipts commit together or roll back. probe13.py verifies the resulting
Saleor order by checkout token, or verifies that the same cart retains its
original lines and quantities with no order. A test-only trigger records
local permission transitions and receipt inserts under the corresponding locks.
audit13.py replays each listing against the independent revision ledger and
checks transaction IDs, receipt completeness and order IDs. Sequence numbers
are used for conflicting actions on each key, not for ordering unrelated
transactions. The other listing's state for single-item orders is sampled
inside the transaction before commit.

The first run used a Django test client per request. An intervening repeat
aborted during the baseline with a Django transaction error and produced no
complete evidence. The final runner uses a Django middleware handler per
worker to avoid shared test-client request signal changes. That change and
the variable machine timings prevent attributing differences to one cause.
Both successful runs used the same isolated Saleor image and seeded project
with fresh carts and independent listing keys. The Phase 12 mandatory-routing
assumption remains. Cart creation was fixture setup. The test covers the
checkoutComplete adapter, not payments, arbitrary direct mutations, inventory
reservation, multiple channels, or other writers editing the same cart.

### Reproduce

Run from this folder with Python 3.10+ and assertions enabled.

    python -B audit13.py saleor13-64020f22c0.jsonl
    python -B audit13.py saleor13-dae3e35d9a.jsonl
    python -B test_phase13.py

To rerun with the current handler use the cached images and always perform
the final cleanup, even after a failed benchmark.

    python -B saleor6.py setup
    python -B saleor13.py
    python -B audit13.py <printed-file>
    python -B saleor6.py down

Next compare a bounded retry triggered when every required listing is approved
again against the current one-shot attempt. Measure time to the first safe
completion, repeat attempts and restriction delay. Preserve the final revision
check and require customer authorization before any purchase retry.

## Phase 14 - One approval-aware retry during changing restrictions

Keep the final transaction check. Treat one authorized retry as a candidate
for further testing. Mixed-cart availability remains poor. In the retry arm
only 6 of 24 mixed carts finished before the traffic cutoff. Three completed
on the first attempt and three more on retry. The other 18 waited until the
test restrictions settled. The three successful mixed retries took 11.74,
14.51 and 17.54 seconds from first attempt to committed order.

| Carts | Assigned | First attempt | Extra before cutoff | Total before cutoff | Late retry | Final recovery batch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single, one attempt | 24 | 6 | 0 | 6 | 0 | 18 |
| Mixed, one attempt | 24 | 1 | 0 | 1 | 0 | 23 |
| Single, retry enabled | 24 | 8 | 10 | 18 | 1 | 5 |
| Mixed, retry enabled | 24 | 3 | 3 | 6 | 0 | 18 |

The retry arm finished 24/48 before cutoff vs 7/48 in the one-shot arm.
First attempts already differed 11 vs 7. Count 13 observed in-window retry
completions. Do not attribute the full 17-order difference to the policy.
Median elapsed time for those 13 was 11.744 seconds from first start.
A further retry finished after dispatch closed. The remaining 64 original
carts all succeeded in the final scripted recovery batch. A long system
slowdown affected that batch. Its timing is unsuitable for a customer SLA.

### Design and cost

The 16 warm-up carts were separate. The main workload used 96 zero-value
Saleor carts, four checkout streams and two independent restriction writers.
Within each cart profile, a seeded coin flip assigned one of each consecutive
pair to each arm. They shared the same machine and restriction windows.
First attempts spanned 148.08 seconds. All streams overlapped for 132.39
seconds. Different checkout times affect which restrictions each cart sees.

Two queue workers checked readiness after submission and on approval signals.
Only an explicitly authorized fixture with a known denial or rolled-back
transaction can enter. Never retry an ambiguous outcome. Suppress duplicate
tickets. Stop dispatch after ten seconds from first denial or when the traffic
window closes. This is a dispatch deadline. A running checkout can finish
later. The readiness snapshot never authorizes commitment. Phase 13 rechecks
every stored line and locks all current revisions in a single order transaction.

Of 37 tickets, 27 dispatched, eight expired and two reached the cutoff.
There were 71 readiness probes. Fourteen retries committed, eleven rolled
back on revision changes and two encountered closed gates. Across 16 blocks,
median enqueue time was 180.44 ms and maximum 1955.23 ms. Release to publication
was 735.75 ms median and 4747.53 ms maximum. The shared writers prevent
isolating the added restriction delay caused by retries. These are local
observations on one workload. Neither production safety nor revenue is inferred.

### Evidence and boundaries

The replay verified 112 orders, 168 listing receipts, 18 safe openings
including two initial approvals, zero unsafe restores and zero restricted
commits. The shared Phase 13 audit groups all successful post-first attempts
for receipt verification. Use the Phase 14 cutoff counts for business outcomes.

    python -B audit14.py saleor14-ab149bf68f.jsonl
    python -B test_phase14.py
    python -B test_phase13.py

For a fresh run, use the Phase 13 prerequisites and run saleor6.py setup,
saleor14.py, audit14.py with the printed filename, then saleor6.py down.
The queue is in memory. Authorization is simulated for fixed, immutable test
carts. It is not a production consent, cancellation or payment system.
The mandatory routing and single-channel limitations of Phase 13 still apply.

## Phase 15 - Customer-authorized partial checkout

**Decision.** Offer a customer the choice to purchase the eligible line now
and keep the restricted line in the same cart. Require a separate decision
after release. Neither release nor a previous purchase authorizes a later order.

In saleor15-c1a9cff3bc.jsonl, both mixed carts failed the full-cart eligibility
check. One had A restricted and the other B restricted. Each line held two units.
Both authorized partial orders committed while the other listing was blocked.
The two deferred lines retained their original IDs and quantities. Neither
release created an order. Both original carts completed only after a fresh
simulated approval. Four distinct zero-total orders had matching receipts.
The audit found six supported openings and zero unsafe restores.

The 30 fixture attempts include 26 non-commits. These covered opting out,
customer or cart mismatch, withdrawal, expiry, quantity changes, reused
permission, missing consent and a superseded approval revision. A separate
writer blocked the selected listing after tentative order creation and line
removal in both directions. Both transactions rolled back. Other tests
interrupted the transaction after line removal and after approval consumption.
Non-commits left original items, cart count, orders, receipts and ticket state
unchanged. The two partial attempts took 2.76 and 1.01 seconds locally.
Two scripted examples cannot establish conversion, adoption or revenue impact.

### Implementation and limits

The Phase 15 fixture binds a single-use database record to a synthetic buyer,
cart, channel, complete line snapshot, selected variant, zero amount, currency,
revision and expiry. The transaction locks consent and cart rows, creates a
separate checkout for the selected quantity, checks the tentative order and
removes exactly that line from the original. The Phase 13 commit guard,
receipt and consent consumption share the Saleor PostgreSQL transaction.
A later purchase uses the retained cart directly.

The first setup attempt used an incorrect channel currency attribute and
stopped before purchasing. The verified run used fresh carts and currency_code.
This is a test adapter with simulated confirmation and identity. It is not a
customer UI or authentication implementation. No paid orders, external payment
effects, shipping, discount allocation, inventory reservations, simultaneous
customer edits or sustained-load partial purchases were tested. Phase 12's
mandatory restriction routing still applies. Do not extrapolate these results
to the Phase 14 traffic mix.

### Verification

    python -B audit15.py saleor15-c1a9cff3bc.jsonl
    python -B test_phase15.py

For fresh evidence use the cached Docker fixtures, Python 3.10+ and assertions
enabled. Always clean up the disposable project after use.

    python -B saleor6.py setup
    python -B saleor15.py
    python -B audit15.py <printed-file>
    python -B saleor6.py down

## Phase 16 - Which option preserves the most purchase value?

**Decision.** Preserve both choices. Offer a customer an explicit choice
between waiting for the full cart and purchasing only eligible items now.
No evidence here establishes that one policy maximizes revenue.

| Strategy | Carts with a purchase | Full carts purchased | Units purchased of 28 | Median seconds to successful purchase |
| --- | ---: | ---: | ---: | ---: |
| Full cart once | 2/14 | 2 | 4 | 9.66 |
| One approval-aware retry | 6/14 | 6 | 12 | 9.63 |
| Authorized partial checkout | 10/14 | 2 | 12 | 17.71 |

Four persistent single holds favored splitting by four units. Four quick
releases favored waiting by four units because retry purchased both lines.
The split strategy honored the selected subset even when the other item
became available. All eight deferred lines kept their IDs and quantities
through reapproval. They were not counted as sales. Two blocks during a
split rolled back both tentative purchases. Two all-clear groups succeeded
for every strategy. Two fully restricted groups admitted no purchase.

### Experiment

The 14 matched groups each contained three different two-unit Saleor carts
with the same starting restrictions. The seven scenarios ran in both line
orders. The three workers synchronized before initial checkout and before
recovery. Retry waited for an approval signal with a ten-second dispatch
limit. The quick-release scenarios scheduled publication after a one-second
wait. A separate writer introduced the second restriction in the split
race. Each split used a synthetic affirmative approval. The fixture assumes
every offered split is accepted. It does not measure real customer choices.

Two concurrent single-listing streams overlapped for 334.23 seconds. Their
194 attempts produced 28 orders, 159 closed decisions and seven rollbacks.
They are excluded from the table. The audit verified 46 orders overall,
56 listing receipts and 18 approved openings. Zero unsafe restores or
restricted commits were observed. The Phase 12 routing assumption and the
Phase 15 zero-price, non-shipping and simulated consent limits still apply.

Timing is from first attempt start to success and includes synchronization.
Samples differ by successful scenario. One quick-release pair took 97.27
seconds for retry and 101.71 seconds for split. The deadline limits dispatch,
not completion. These timings are unsuitable for a production latency target.
This was one scripted workload with no customer behavior or revenue data.

### Replay

    python -B audit16.py saleor16-f3f92dba64.jsonl
    python -B test_phase16.py

For a fresh run use the same cached Docker fixtures as Phase 15 and Python
3.10+ with assertions enabled. Clean up the disposable project even on failure.

    python -B saleor6.py setup
    python -B saleor16.py
    python -B audit16.py <printed-file>
    python -B saleor6.py down

## Phase 17 - Advising customers whether to wait or split

**Decision.** Keep the recommendation advisory. When the customer has not
expressed a preference or a credible estimate is missing, show both options
without ranking. Refresh stale data. No recommendation grants consent, submits
an order, reopens a listing or replaces the final revision checks.

For flexible preferences, compare the probability of every hold clearing
within the customer's wait window times full cart value against eligible
value less the extra cost of a split. Favor keeping the cart together on a
tie. Amounts use a single currency in integer minor units. Probability is
supplied in basis points. The calculation assumes the same independent risk
of a newly blocked eligible item for both choices. A request to keep items
together or avoid waiting takes priority. No eligible items means hold.
The quote must be refreshed when cart contents, restrictions or estimates
change. No live forecast model or customer interface is installed.

### Phase 16 replay with hypothetical amounts

The saved audit passed. Ten of fourteen matched groups began with one eligible
item. They had no recorded advance forecast. All ten received an unranked
choice. For sensitivity only, assume a 50% chance of clearing inside ten seconds,
no split cost and a cart value of 100. Reuse the measured outcomes, changing
only the hypothetical value of the eligible line.

| Eligible value | Wait total | Split total | Recommendation total |
| ---: | ---: | ---: | ---: |
| 20 | 400 | 160 | 400 |
| 50 | 400 | 400 | 400 |
| 80 | 400 | 640 | 640 |

These are the same ten carts reweighted three ways. Saleor orders had zero
monetary value. The totals cannot establish realized revenue or adoption.

### Separate simulation

Each row uses 2,700 equally weighted flexible-preference cases. The metric
is average purchased value less assumed incremental split cost, per 100 of
cart value. Deferred lines receive no future credit. This is not profit.

| Strategy | Purchases | Mean adjusted value |
| --- | ---: | ---: |
| Always wait | 1,296 | 48.00 |
| Always split | 2,160 | 36.00 |
| Value only, fixed 50% estimate | 1,584 | 52.00 |
| Window-specific pooled estimate | 1,752 | 55.56 |
| Correct class and window | 1,804 | 57.04 |
| Short and long forecasts reversed | 1,648 | 51.26 |

The correct class estimate is an optimistic reference computed from the same
synthetic distributions used to simulate durations. It is optimal by construction
for this score. Pooled estimates come close. Reversing the forecasts loses to
the simpler value-only rule. Validate predictions on independent observations
before offering a ranked recommendation. Always splitting maximizes purchases
here but yields the lowest adjusted merchandise value.

The grid crosses 5, 10 and 30 second wait limits, eligible values of 20, 50
and 80, split costs of 0 and 10 and three duration distributions over 2, 8
and 25 seconds. The respective frequencies are 6/2/2, 2/3/5 and 1/1/8.
One in five simulated cases vetoes both options due to a new restriction.
That veto is a model assumption. Phase 17 issued no new checkout requests or
restores. Hard preferences are tested separately and bind all strategies.
The duration estimate is supplied before scoring and cannot see individual outcomes.

### Verification

    python -B audit17.py
    python -B test_phase17.py
    python -B test_phase16.py

The first command validates the stored Phase 16 evidence and regenerates
phase17-replay.jsonl and phase17-synthetic.jsonl. The tests cover missing
forecasts, stale quotes, value thresholds, preference constraints, invalid
inputs and comparison totals.

## Phase 18 - When to trust a clearance forecast

**Decision.** Keep unranked options for real customers pending validation on
independent operational data. The two-listing prototype learns the timing of
scripted writers. It cannot establish how long a real restriction will last.

Reproduce with Python 3.10+ and assertions enabled.

    python -B audit18.py
    python -B -m unittest test_phase18 test_phase17 test_phase16

The audit rechecks the original evidence before regenerating phase18-report.json.
A hold runs from local block commit through publication of the next release.
The final cycle per writer in Phases 13 and 14 is excluded because teardown
can shorten it. Train on eight holds from the first Phase 13 run. Choose the
lowest Brier score per horizon on 16 holds from the second run, then refit on
all 24. Phase 14 contributes 14 held-out observations. The ten initially
single-held Phase 16 groups provide a different schedule for stress testing.
These are separate saved runs with known prior summaries, not a prospective
blind trial. Repeated cycles within each run are related.

| Horizon | Selected method | Phase 14 cleared | Brier | Phase 16 cleared | Brier if forced |
| --- | --- | ---: | ---: | ---: | ---: |
| 5 s | Per listing | 7/14 | 0.190 | 3/10 | 0.427 |
| 10 s | Pooled | 14/14 | 0.0015 | 4/10 | 0.555 |
| 30 s | Pooled | 14/14 | 0.0015 | 9/10 | 0.094 |

Brier is mean squared probability error. Lower is better and a 50/50 forecast
scores 0.25. All Phase 14 holds cleared inside ten seconds, leaving no long
failure examples at those horizons. Per-listing median duration forecasts
had 0.98 s mean absolute error on Phase 14 and 8.09 s on Phase 16.

Probabilities use add-one smoothing. Phase 17 ranks only when the same action
wins at both ends of a nominal 95% Wilson interval, with at least five samples.
The band is a sensitivity check, not a coverage guarantee for correlated runs.
Only one newly blocked listing in the known two-writer, three-second pacing
regime qualifies. The caller supplies this label. Silent drift is unresolved.
Unknown listings, unsupported times and multiple holds receive no forecast.
Freshness and explicit customer constraints retain priority.

At five seconds, 22 of 42 Phase 14 value scenarios received rankings. The 14
holds were each reweighted with eligible shares of 20%, 50% and 80%. Across
the ranked subset alone, modeled value per 100 was 76.36 versus 59.09 waiting
and 47.27 splitting. There is no assumed customer action for abstentions.
The illustration assumes a successful split and full purchase on timely release,
no second restriction, no fees and no deferred credit. It measures neither
actual orders nor revenue. All Phase 16 rankings were withheld based on the
known schedule change. No new authorization, checkout or restoration occurred.

## Phase 19 - Detecting an unannounced change in hold durations

**Decision.** Keep the automatic warning as a secondary reason to stop ranking.
Continue to abstain for unknown deployments. Never use a quiet monitor as proof
that an unfamiliar workload is safe. This module is advisory only. It cannot
open a listing, authorize a purchase or bypass the commit check.

The replay joined the 14 Phase 14 holds and 10 Phase 16 holds from Phase 18.
Each run retained relative start and release times. The second began one second
after the last release of the first. The source runs and their outcomes were
already known. This is a retrospective stress test, not a blind evaluation.
The monitor received the same trusted scope throughout and no change label.
The boundary was used only for scheduling and reporting. Each hold contributes
one observation per horizon, independent of how many price scenarios are scored.
Releases at the deadline count as timely. A clock tick just after each deadline
scores an outstanding hold without waiting for eventual release.

The 10-second detector flagged slower clearance on the fifth changed hold,
186.19 seconds into the replayed second workload, including gaps between holds.
No alert occurred during the first 14 holds. Across the second workload's
three horizons and three hypothetical value shares per hold, Phase 18 would
have ranked 76 of 90 scenarios without an explicit workload change signal.
Phase 19 suppressed 38, including 16 lower-value recommendations and 22 that
were correct or tied under the Phase 18 payoff assumptions. Fourteen lower-value
recommendations remained before detection. These are related model scenarios,
not customers. There is no assumed financial benefit from abstention.

### Mechanism and sensitivity

For each horizon and direction a cumulative log likelihood ratio compares the
frozen Phase 18 forecast with clearance odds multiplied or divided by 20.
Negative cumulative scores reset to zero. Any score reaching log(100) latches
the warning across horizons. This is a heuristic, not a significance test.
The 5, 10 and 30 second outcomes are correlated. No automatic restart occurs.

| Threshold | Alarms in 500 unchanged streams | Median holds at 1.5x duration | Median holds at 3x duration |
| ---: | ---: | ---: | ---: |
| 20 | 44 | 4 | 2 |
| 100 | 4 | 4 | 2 |
| 500 | 1 | 6 | 3 |

Synthetic streams resampled Phase 13 durations by listing with equal listing
probabilities, up to 24 sequential holds each. All 500 streams at each slowdown
were flagged for each threshold. The unchanged alarm rate is specific to this
resampling experiment. Threshold 100 is an experimental tradeoff.

The caller must supply a reliable, ordered stream and advance time only after
ingesting timely releases. The single-process monitor is in memory. Persist its
state and validate event completeness before operational use. Do not reset on
restart or re-enable a model without independent revalidation.

    python -B audit19.py
    python -B -m unittest test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates phase19-report.json from saved evidence and simulations.
No production traffic, new checkout requests or restores were involved.

## Phase 20 - Recovering checkout advice after a drift alarm

Can customers regain useful wait-or-split advice without silently reusing a
forecast that failed? On the saved Phase 14 and 16 replay, only five holds
started after the alarm. Rankings remained paused. Explicit preferences,
freshness checks and customer authorization remain unchanged.

Recovery in phase20.py uses only new starts after the alarm. It drains open
holds at each batch boundary and orders completed episodes by start time.
The first 64 or more episodes develop a Phase 18 challenger using chronological
halves for fitting and method selection. The next 64 or more validate that
frozen model without refitting. Each half needs at least 12 holds per listing.
During validation the challenger also runs its own Phase 19 monitor.

For both listings in both validation halves, require all of the following.

- No worse Brier loss at any horizon than either the incumbent or a 50%
  forecast. Mean loss must improve by at least 0.01 against both.
- Rank at least half the Phase 19 grid and at least as many cases as before.
  Total modeled regret on ranked cases cannot increase. Regret is the gap to
  the better action with hindsight, in minor units. Abstentions are excluded
  and coverage is reported separately.
- No challenger alarm. Carry its monitoring scores forward on promotion.
  Discard failed batches and require fresh development and validation.

### Synthetic continuations of the five saved holds

In 100 seeded trials with alternating listings and independent durations
(3% at 1-4s, 95% at 12-27s, 2% at 31-36s), 8 challengers passed on the first
attempt. Only 7 remained active through 64 further holds. The conservative
gate often leaves customers without rankings even under a stable distribution.

A separate illustrative success used 59 development and 64 validation holds
at 12-27s. On 64 additional holds including two fast and one late clearance,
the replacement ranked 576/576 cart scenarios with 75,000 modeled regret
versus 480/576 and 1,164,000 for the incumbent. These are repeated scenarios
per hold, not independent purchases or measured revenue. A subsequent speedup
triggered a pause on its second hold. Continuing only 12-27s durations instead
also paused on hold 41 as small forecast errors accumulated.

Changing the last 12 validation holds to fast releases blocked promotion.
Including the mixed durations during validation also blocked promotion due
to a small 30-second regression. These experimental thresholds need more
independent evidence before operational use.

    python -B audit20.py
    python -B -m unittest test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit writes phase20-report.json. This offline prototype assumes complete
ordered input, unique hold IDs and one trusted deployment. State is in memory.
Continuous overlap can defer recovery indefinitely. No new Saleor requests,
checkout changes or restores were executed.

## Phase 21 - Reducing unnecessary pauses in checkout advice

Phase 20 could reject a replacement for a small increase in Brier loss even
when both forecasts led to the same customer decision. ActionRecovery in
phase21.py permits an increase of at most 0.01 per horizon only when the
actions match at all three tested value ratios. The tolerance is experimental.
For each affected listing and horizon, advise also compares the actual cart
with the previous model and returns choice on disagreement. Always use the
monitor's advise method for this guard.

All other Phase 20 checks remain, including independent 64-hold validation,
listing and time splits, mean forecast improvement, coverage, regret and the
shadow alarm. The first possible promotion is unchanged. The saved Saleor
replay alone still leaves both policies paused with five fresh holds.

### Paired synthetic evidence

Each pair starts from that replay and shares 187 generated holds alternating
between listings. The first 59 finish development, 64 validate, and 64 measure
subsequent advice. Stable durations use Phase 20's mixture. Variable durations
use 6% fast, 4% late and 90% intermediate holds. Seeds are in phase21-report.json.
Paused seconds average the time under alarm during holds, excluding idle gaps.
Sustained means active through the last hold. Regret is modeled loss per ranked
cart in minor units. Each hold offers nine scenarios at its start.

| Workload | Policy | Promoted | Sustained | Paused seconds | Ranked | Wrong | Regret per rank |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stable, 100 streams | 20 | 9 | 4 | 3501.47 | 3968 | 139 | 173.64 |
| Stable, 100 streams | 21 | 68 | 31 | 2996.89 | 27774 | 819 | 147.12 |
| Variable, 50 streams | 20 | 2 | 1 | 3527.67 | 768 | 43 | 272.14 |
| Variable, 50 streams | 21 | 23 | 15 | 3093.10 | 10710 | 543 | 247.62 |

Paused time fell 14.4% and 12.3% respectively. More rankings also meant
more total mistakes. The variable workload's wrong fraction fell from 5.6%
to 5.1%. Abstentions have unknown
customer outcomes, so the experiment cannot establish net revenue impact.

A speedup on A or slowdown on both listings during the final 12 validation
holds produced zero promotions across 60 trials for either policy. When both
listings sped up immediately after validation, Phase 21 promoted 17 of 30
streams and paused all 17 again. Before detection, 252 of 378 rankings were
suboptimal. Phase 20 promoted none on that sample. This exposure and frequent
repeat pauses limit operational use. These scenarios test advisory decisions
only. No new Saleor checkouts, approvals or restores occurred.

    python -B audit21.py
    python -B -m unittest test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

## Phase 22 - Graduated recovery of checkout recommendations

Can we limit the cost of poor advice immediately after promotion without
losing the availability gains over Phase 20? GraduatedRecovery retains Phase
21 promotion and alarm rules. It limits the worst modeled loss of a ranked
decision to 20% of cart value for the first two completed holds per listing,
then 50% until four. After that the ordinary Phase 21 rules apply. A request
above the limit returns customer choice. Explicit preferences still take
priority. The cap is per scenario, with no limit on the number of customers.

Waiting risks missing the positive net split value. Splitting risks losing
the difference between full cart value and net split value. These rely on
the Phase 17 payoff assumptions. While gathering evidence, a clearance or
miss with forecast probability below 10% resets that listing's progress.
An open observation limits expansion to its starting stage. These thresholds
are experimental. Only fresh releases count. Requests cannot advance rollout.

### Paired offline results

The five saved post-alarm holds still leave rankings paused. The audit adds
280 fresh synthetic continuations using the Phase 21 grid and timeline. Each
policy sees identical holds. The table compares Phase 21 with Phase 22.
Wrong means suboptimal with hindsight. Loss is total modeled regret in minor
units across ranked scenarios. Cases are hypothetical and correlated.

| Scenario | Streams | Wrong | Correct | Loss |
| --- | ---: | ---: | ---: | ---: |
| Stable | 100 | 820 to 714 | 32451 to 29300 | 4094000 to 3357000 |
| Variable | 50 | 616 to 549 | 9931 to 8751 | 3038000 to 2580000 |
| Immediate speedup | 50 | 579 to 196 | 294 to 98 | 2868000 to 392000 |
| Immediate slowdown | 50 | 222 to 74 | 443 to 148 | 1110000 to 148000 |
| Speedup after 12 holds | 30 | 257 to 242 | 1941 to 1252 | 1282000 to 1180000 |

For the two immediate shifts, total loss fell 86.4% but most withheld
rankings came from limiting exposure. The remaining wrong fraction was
similar. When the speedup came later, loss per ranking increased from
583.26 to 789.83 across the follow-up. The rollout offers little protection
once a listing graduates.

Alarm time and promotion counts were unchanged from Phase 21. To include
partial availability, the audit also weights each hold's duration by the
fraction of nine starting scenarios without advice, including development
and validation. This proxy excludes idle gaps and actual customer behavior.

| Mean unranked seconds per stream | Phase 20 | Phase 21 | Phase 22 |
| --- | ---: | ---: | ---: |
| Stable | 3501.78 | 2876.44 | 2944.92 |
| Variable | 3540.95 | 3118.70 | 3172.68 |

No net revenue conclusion follows without outcomes for customers offered
a choice. The in-memory, ordered-stream assumptions still apply. No Saleor
writes, authorizations or restores were exercised in this advisory experiment.

    python -B audit22.py
    python -B -m unittest test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates phase22-report.json including the seed ranges.

## Phase 23 - Limiting incorrect advice after a delayed shift

ContinuousRecovery keeps monitoring after graduation. Following promotion,
a scored outcome with forecast probability at most 15% temporarily suppresses
the affected action at that horizon. Unexpected early clearance challenges
split advice. Missing a likely deadline challenges wait advice. Customers
retain their choice. The original drift alarm and Phase 22 caps still apply.

For a pooled forecast the first surprise also warns the other listing. Each
listing clears its warning with an unsurprising outcome from a hold opened
after the warning. Repeated local surprises cannot keep silencing a peer that
has recovered. A first design with a shared reset lost 242 correct rankings
to prevent 21 errors in exploratory single-listing trials. The revised rule
was evaluated on fresh seeds. The probability threshold is experimental.

### Paired synthetic results

Each stream starts from the same saved replay, which alone still leaves
rankings paused. Both policies see the same 187 additional holds. The audit
freezes nine cart decisions per hold before release. It scores only the
post-shift segment for delayed shifts and all 64 follow-up holds for unchanged
workloads. A case counts as correct when the recommendation maximizes modeled
value with hindsight. Choice counts as neither correct nor wrong. The audit
checks identical alarm behavior and that every new ranking matches Phase 22.

| Workload | Streams | Active at boundary | Wrong, 22 to 23 | Correct, 22 to 23 |
| --- | ---: | ---: | ---: | ---: |
| 3s after 12 holds | 40 | 31 | 396 to 166 | 199 to 193 |
| 35s after 18 holds | 40 | 27 | 180 to 81 | 358 to 358 |
| 8s after 24 holds | 40 | 22 | 177 to 62 | 359 to 353 |
| A alone at 3s after 12 holds | 40 | 22 | 317 to 111 | 603 to 497 |
| Stable | 60 | 43 | 391 to 373 | 14468 to 13783 |
| Variable | 60 | 32 | 666 to 586 | 12416 to 11378 |

Across 160 delayed-shift streams, 102 were active at the shift. Errors fell
60.7% and modeled regret fell from 5,224,000 to 2,046,000 minor units while
retaining 1,401 of 1,519 correct rankings. Across unchanged workloads the
rule retained 25,161 of 26,884 correct rankings. These ratios measure retained
advice relative to Phase 22. Absolute coverage is low because many streams
stay paused or trigger another alarm. A separate replay of the 30 Phase 22
delayed-speedup seeds reduced post-shift errors from 223 to 92 and retained
all 112 correct rankings. It is excluded from the fresh comparisons.

The first unexpected event still exposes customers to mistakes. An isolated
surprise can withhold useful advice, especially if the next hold is delayed.
The regression bounds in test_phase23.py describe observed performance on
these fixtures. They are not production guarantees. No new Saleor requests,
restores or checkout writes occurred. Customer behavior after abstention
and actual revenue remain unmeasured.

    python -B audit23.py
    python -B -m unittest test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates phase23-report.json with seeds and scenario counts.

## Phase 24 - Which recommendations work on existing Saleor carts?

**Decision. Keep rankings in shadow mode.** In one local Saleor 3.23 run,
waiting preserved both items when clearance came quickly. Splitting preserved
one sale during sustained restrictions. The advisor did not reliably identify
which situation customers faced.

### Checkout evidence

The harness created 42 two-line checkouts before the experiment, verified the
stored lines before each restriction and recorded recommendations before
dispatching three matched customers per group. Two more workers continuously
attempted single-item purchases. Each group used five distinct PostgreSQL
sessions. Background streams overlapped for 162.09s and both attempted checkout
during all ten single-restriction groups. They generated 206 attempts, including
35 commits, 162 closed decisions and nine stale rollbacks.

| Starting condition | Groups | Immediate full orders | Full orders with retry | Orders in split arm |
| --- | ---: | ---: | ---: | ---: |
| Both open | 2 | 2 | 2 | 2 full |
| Sustained single restriction | 4 | 0 | 0 | 4 partial |
| Quick clearance | 4 | 0 | 4 | 4 partial |
| Both restricted | 2 | 0 | 0 | 0 |
| Second restriction during split | 2 | 0 | 0 | 0 |

All eight partial orders retained the original held line and quantity after
reapproval. Both races rolled back the child purchase and preserved the
original cart and unused consent. The audit reconciled 53 orders, 63 listing
receipts and 18 approved openings against authority history. It observed
zero unsafe restores and zero restricted commits. The earlier guarded routing
assumption applies. Other routes to checkoutComplete were outside this test.

For the ten single restrictions, retry and split each sold eight units.
Retry completed four whole orders and split completed eight partial orders.
Median time from restriction commit to successful checkout was 7.21s for
retry and 6.59s for split, with different successful samples. Across all ten
attempts median time to a result was 10.05s and 6.59s respectively. The 10s
limit governed retry dispatch. Three of four retries and six of eight splits
finished within 10s. One successful retry finished after 15.08s.

### Recommendation evidence

The fresh monitor used only verified Phase 13 development samples. Two separate
stress monitors started from the same model and received identical synthetic
15s holds to exercise alarm, independent replacement validation and graduation
before the live test. No prior operational alarm was cleared. The experiment
fed each monitor the ten initially single-held episodes. Both-held groups and
competing writes exercised the checkout gate separately.

Advice was frozen at the start of each episode using the committed restriction
as time origin. Matched arms ran independently of advice. Each hold produced
three hypothetical eligible shares (20%, 50%, 80%) of 10,000 minor units.
A completed full order earned the whole amount, a completed split earned its
eligible share and failure earned zero. These amounts are evaluation inputs.
Native Saleor orders were free, non-shipping and used simulated affirmative
consent. The experiment did not observe actual customers or revenue.

| Initial condition | Ranked of 30 | Correct | Wrong | Ranked ties | Choice |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh Phase 23 | 15 | 6 | 6 | 3 | 15 |
| Synthetic history Phase 22 | 12 | 6 | 6 | 0 | 18 |
| Synthetic history Phase 23 | 6 | 3 | 3 | 0 | 24 |

Every monitor achieved 50% accuracy among ranked scenarios with unequal
outcomes. Both race groups were ties because neither option succeeded.
Phase 23's warning withheld three correct and three incorrect split rankings
relative to Phase 22. All monitors eventually paused on drift. The 30 cases
reuse ten observed pairs. This small scripted run gives no evidence of an
accuracy gain or a production conversion rate.

### Verification

    python -B audit24.py saleor24-3c0f104742.jsonl
    python -B -m unittest test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates saleor24-3c0f104742.report.json and replays decisions
from the original training evidence. The raw file interleaves predictions
and observed outcomes. For a fresh disposable project with cached images,
run saleor6.py setup, saleor24.py and audit24.py with the printed file, then
run saleor6.py down even if the experiment fails. Use Python with assertions
enabled. Completion times depend on local load.

## Phase 25 - Does a short recheck preserve more purchases?

**Keep the four-second rule experimental.** It matched the order count of
always splitting and sold four additional units, but did not beat always
waiting on accuracy. The best strategy by modeled purchase value depended
on which item was restricted.

### Decision and safeguards

Phase 25 tests a separate advisory rule for flexible customers with two
existing lines and one new restriction. It leaves the Phase 23 drift latch
and production routing unchanged. Starting at the block commit, recheck at
four seconds or on earlier notification. Read both listing revisions under
shared locks and compare the stored lines. Offer full checkout for a newly
approved release, or an authorized split if the original block remains.
Request a refresh on stale input, quarantine, a changed eligible listing,
an unexpected revision or an expired ten-second decision window. The advisor
cannot authorize a purchase or restore a listing.

The cutoff was chosen before this run to leave time for split checkout.
It was not optimized. Only the driver sees the schedule. Each arm has a
separate existing cart. The local test buyer accepts valid offers, including
a separate single-use approval for every split. Normal transaction checks
still apply. The experiment includes a second restriction during purchase.
This is a shadow evaluation against real local Saleor 3.23 checkout paths,
with simulated buyers, zero prices, no shipping and no production traffic.

### Fresh matched comparison

The 18 groups used 54 pre-existing carts with both line orders, two open
groups, two fully restricted groups and 14 single restrictions. Two concurrent
background streams made 302 attempts with 229.80s of common activity. Both
overlapped all 14 single restrictions. The table uses only those 14 groups.
Times run from restriction commit. Result time includes unsuccessful attempts.

| Strategy | Full | Partial | Orders | Units | Orders within 10s | Median result | Median success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Recheck | 4 | 8 | 12 | 16 | 11 | 6.52s | 6.17s |
| Always wait | 8 | 0 | 8 | 16 | 8 | 9.84s | 7.68s |
| Always split | 0 | 12 | 12 | 12 | 12 | 3.76s | 3.26s |

The recheck offered four full purchases and ten splits. The two competing
restrictions caused both split strategies to roll back. Neither control
succeeded in those groups. Across the other 12 pairs, rechecking and always
waiting each chose the higher-value option 8 times. Always splitting did so
4 times. The recheck caught all four quick releases and all four sustained
holds. It split too early on all four later releases scheduled 5.5 or 7
seconds after the workers synchronized. This comparison uses more elapsed
information than Phase 24 and different cases. It cannot establish a gain
in initial forecast accuracy.

| Modeled value for 14 carts | 20% eligible | 50% eligible | 80% eligible |
| --- | ---: | ---: | ---: |
| Recheck | 56,000 | 80,000 | 104,000 |
| Always wait | 80,000 | 80,000 | 80,000 |
| Always split | 24,000 | 60,000 | 96,000 |

Each hypothetical full cart is worth 10,000 minor units. A partial order
counts only the eligible share. No later purchase, waiting cost, split cost
or actual revenue is assumed. These scenarios reuse the same observed orders.
The equal-value crossover at 50% depends on this workload.

### Verified evidence

The audit reconciled 95 orders including background traffic, 113 receipts,
113 persisted zero-price lines and 22 authority-approved openings. All 20
partial purchases retained the original deferred line and quantity through
reapproval. No unsafe restores or restricted commits were observed. The
assumption that protected writes use the guarded checkout route still applies.

The initial run saleor25-fb96cf360e.jsonl is excluded. A seeded discount left
negative line prices despite zero order totals. The rerun used fresh carts,
a separate listing scope and variants without cached promotion rules. The
fixture zeros regular and discounted prices. The audit checks net and gross
unit and total prices and unit discounts against every committed receipt.

    python -B audit25.py saleor25-verified-e11ceb45ed.jsonl
    python -B -m unittest test_phase25 test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates saleor25-verified-e11ceb45ed.report.json. For a fresh
run with cached images, use saleor6.py setup, saleor25.py, then audit25.py
with the printed evidence filename. Run saleor6.py down even after failure.
Keep assertions enabled. Only the audited file is evidence of a passing run.

## Phase 26 - Does varying the wait by cart value help?

**Keep the rule experimental.** On this fresh local Saleor 3.23 workload,
value-aware waiting improved modeled value over Phase 25's four-second
checkpoint. A uniform eight-second recheck did better on the same workload.
The shorter wait improved speed at the expense of some full orders.

### Rule and comparison

For a flexible buyer, recheck at eight seconds when the eligible share is at
most one third, two seconds when it is at least two thirds, and four seconds
otherwise. An earlier release wakes the worker. A zero-value basket gets a
choice. The rule retains Phase 25's explicit preferences, freshness, listing
revision and quarantine checks, plus the ten-second dispatch limit. It has
no purchase or restoration authority. These are experimental cutoffs chosen
before the run. The integration uses synthetic values for the advisor and
a simulated buyer who accepts valid offers with separate split consent.

Each of 20 groups had five pre-existing carts. Three rechecked at 2, 4 and
8 seconds. The other two always waited or always split. Two concurrent
background streams made 377 attempts and overlapped all 16 initially
single-held groups. The other four groups tested open and fully blocked
carts. Both cart orders were exercised. The reported comparisons below
use only the 16 initially single-held groups, including two second-block
races. The balanced-value case uses the identical four-second baseline cart.
The audit replays that decision with the original Phase 25 rule.

| Strategy | Full | Partial | Orders by 10s | Median time to result | Correct out of 14 decisive pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two seconds | 2 | 12 | 14 | 3.59s | 6 |
| Four seconds | 4 | 10 | 14 | 5.50s | 8 |
| Eight seconds | 8 | 6 | 12 | 8.20s | 12 |
| Always wait | 10 | 0 | 8 | 9.21s | 10 |
| Always split | 0 | 14 | 14 | 1.85s | 4 |

Time starts at block commit and includes unsuccessful results. A correct
decision matches the higher-value control. Neither control completed the
two races. The workers paused for updated availability or rolled back stale
purchases in those cases. The 10s limit governs dispatch, so some accepted
orders finished later.

### Modeled value

A full order is worth 10,000 hypothetical minor units. A split earns the
eligible share and no credit for a later purchase. The table rescores the
observed orders under each share. The last column sums three equally weighted
scenarios counting only orders finished within 10s. These repeat observations,
not independent purchases. No actual prices, abandonment, split costs or
customer willingness to wait were measured.

| Strategy | 20% eligible | 50% eligible | 80% eligible | Sum | Sum by 10s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two seconds | 44000 | 80000 | 116000 | 240000 | 240000 |
| Four seconds | 60000 | 90000 | 120000 | 270000 | 270000 |
| Eight seconds | 92000 | 110000 | 128000 | 330000 | 300000 |
| Value-aware | 92000 | 90000 | 116000 | 298000 | 294000 |
| Always wait | 100000 | 100000 | 100000 | 300000 | 240000 |
| Always split | 28000 | 70000 | 112000 | 210000 | 210000 |

At 20% eligible the longer wait improved four matched outcomes and tied
twelve. At 80% eligible the shorter wait lost two full-order opportunities
and tied fourteen. Eight seconds merits a fresh test under different release
schedules and customer deadlines before any rollout. The Phase 23 production
safeguards and prior drift state were not modified.

### Safety and replay

The audit verified 157 orders overall, 191 listing receipts, 191 zero-price
order lines with no discounts, and 24 approved openings. All 42 partial
orders preserved the deferred line and quantity after reapproval. Zero unsafe
restores and zero restricted commits were observed on the guarded route.
The disposable project was removed.

    python -B audit26.py saleor26-verified-8cd02f0964.jsonl
    python -B -m unittest test_phase26 test_phase25 test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates saleor26-verified-8cd02f0964.report.json. To run fresh
with cached Docker fixtures, use saleor6.py setup, saleor25.py 26, then
audit26.py with the printed file. Run saleor6.py down even after failure.
Keep Python assertions enabled.

## Phase 27 - Customer patience and checkout abandonment

**Keep the recommendation experimental.** A shorter wait for customers
with a tight deadline recovered more eventual purchase value than Phase
26's eight-second checkpoint. Submitting before the deadline was often
insufficient to finish on time. For equal-value items, four seconds produced
the most value by the deadline. Immediate rechecking produced the most
on-time orders.

### Fresh Saleor comparison

The disposable Saleor 3.23 run used 161 pre-existing carts in 23 groups.
Twenty-one single restrictions contributed 105 timed carts. Each group
ran the five strategies together with two separate ten-second controls
for retry and split. Those controls and two additional open or fully
restricted groups are excluded from the strategy comparison. Two background
workers made 419 attempts with 198.19 seconds of common activity. Both
overlapped all 21 single-restriction groups.

Each simulated patience limit (3, 6 or 10 seconds from block commit) had
seven matched groups. Four scheduled release after 0.3, 2.5, 4.5 or 7
seconds from worker synchronization, two held the restriction and one
introduced a second restriction during checkout. The order was seeded.
Immediate rechecking starts after the initial blocked checkout and worker
synchronization. Earlier approval wakes waiting workers. The deadline-aware
rule checks at 2, 5 or 8 seconds respectively. It assumes a known customer
limit and leaves at least one second for dispatch on the planned schedule.

At or beyond the deadline the worker cannot start a purchase. An unused
split approval must be withdrawn if dispatch expires after consent.
An already submitted checkout can finish, and a late order counts only
toward eventual value. Refreshes and stale rollbacks count separately from
abandonments. The advisor cannot authorize a purchase or open a listing.

### Results per 21 timed carts

| Recheck | Abandoned | Orders | On time | Late | Units | Eventual value | On-time value |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Immediate | 0 | 19 | 15 | 4 | 19 | 95000 | 75000 |
| 2 seconds | 1 | 17 | 12 | 5 | 20 | 100000 | 70000 |
| 4 seconds | 6 | 13 | 12 | 1 | 18 | 90000 | 85000 |
| 8 seconds | 10 | 10 | 7 | 3 | 18 | 90000 | 60000 |
| Deadline-aware | 1 | 17 | 8 | 9 | 25 | 125000 | 65000 |

The table assumes 10,000 modeled minor units per full order and 5,000 per
partial order. The report also scores eligible shares of 20% and 80%.
For those shares the deadline-aware rule recovered 98,000 and 152,000
eventually, versus 84,000 and 96,000 for eight seconds. At 80% immediate
rechecking tied the deadline-aware rule on eventual value and recovered
120,000 by the deadline versus 74,000.

| Patience | Eight-second abandonments | Deadline-aware abandonments | Deadline-aware orders | Of those, on time |
| --- | ---: | ---: | ---: | ---: |
| 3 seconds | 6 | 1 | 5 | 0 |
| 6 seconds | 4 | 0 | 6 | 3 |
| 10 seconds | 0 | 0 | 6 | 5 |

Each row has only seven groups. These are scripted departures and simulated
consents on free, non-shipping checkouts. Actual customer patience, revenue,
and willingness to accept late completion remain unknown. Timing includes
local concurrency and synchronization. The next experiment should allow for
observed checkout completion latency and test on a separate workload.

### Safety and replay

The audit verified 213 orders overall, 256 listing receipts and matching
zero-price lines, 28 authorized openings and all 70 retained deferred items.
All 18 abandoned carts were unchanged with no order or usable consent.
All departed before approval, so the live run did not exercise withdrawal
after approval. The five unused ready tickets belonged to restriction races.
Zero unsafe restores and zero restricted commits were observed on the guarded
route. The disposable project was removed.

    python -B audit27.py saleor27-verified-ac4b1f3dee.jsonl
    python -B -m unittest test_phase27 test_phase26 test_phase25 test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audit regenerates saleor27-verified-ac4b1f3dee.report.json. For a fresh
run with cached fixtures use saleor6.py setup, saleor25.py 27, and audit27.py
with the printed filename. Run saleor6.py down even on failure. Keep Python
assertions enabled.

## Phase 28 - Can reserving checkout time improve on-time purchase value?

**Keep both new rules experimental.** Neither increased on-time value for
equal-value items over Phase 27 on fresh Saleor 3.23 carts. In the larger run
every completed timed order exceeded even the longest patience limit in
dispatch-to-result time alone. The smaller run recovered some on-time orders.

### Frozen inputs and decisions

calibrate28.py replays saleor27-verified-ac4b1f3dee.jsonl. Excluding the
second-block races leaves 18 single restrictions, 24 full completions and
51 partial completions. The reserve rule subtracts the nearest-rank 80th
percentile of successful split latency (2.79s) from the known patience
limit, floored at zero. Latency starts at the earlier of scheduled recheck
or release notification and includes wakeup, approval and processing.

The value rule scores half-second recheck times up to eight seconds and
strictly before the deadline. It combines historical clearance times with
completion delays independently. A release by the checkpoint uses a full
order and a later release uses a split. Only completions by the deadline
earn modeled value, with a full purchase worth twice a split. Earlier times
win ties. This assumes successful historical durations transfer to the new
workload and ignores dependencies between clearance, load and checkout
speed. The audit verifies the frozen inputs, training checksum and targets.

| Customer deadline | Phase 27 | Latency reserve | Value rule |
| --- | ---: | ---: | ---: |
| 3s | 2s | 0.21s | Immediate |
| 6s | 5s | 3.21s | 1s |
| 10s | 8s | 7.21s | 5s |

### Results on fresh carts

Each strategy had 21 timed carts, seven per deadline. Each deadline included
four releases, two sustained holds and a second restriction during checkout.
Additional open and fully blocked groups, retry and split controls, and two
background workers exercised checkout safety. The primary outcome values
a full order at 10,000 hypothetical minor units and a partial order at 5,000.
Abandoned carts never submitted a purchase. Late orders were submitted
before the deadline and completed after it.

| Timed workers | Strategy | Abandoned | Orders | On time | On-time value | Eventual value |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 5 | Immediate | 1 | 20 | 0 | 0 | 100000 |
| 5 | Four seconds | 8 | 12 | 0 | 0 | 70000 |
| 5 | Phase 27 | 2 | 18 | 0 | 0 | 110000 |
| 5 | Latency reserve | 2 | 18 | 0 | 0 | 110000 |
| 5 | Value rule | 1 | 18 | 0 | 0 | 95000 |
| 2 | Phase 27 | 2 | 16 | 2 | 20000 | 105000 |
| 2 | Value rule | 0 | 19 | 3 | 20000 | 110000 |

The fastest completed timed purchase in the first run took 10.50s after
dispatch. Median split time was 19.12s. The follow-up used separate carts
and a new listing scope on the same disposable project, repeating the
schedule with two timed workers. Its median split time was 8.25s. These
sequential runs cannot isolate the effect of concurrency from host load.

In the follow-up the value rule won two pairs on time, lost one and tied 18.
Excluding races left the same total on-time value. At a 20% eligible share
it recovered 14,000 versus 20,000 for Phase 27. At 80% it recovered 26,000
versus 20,000. These are sensitivity calculations on the same orders.
Customers, patience and consent were simulated. Native orders were free
and non-shipping. No production revenue or customer behavior was observed.

### Safety and reproduction

Across both runs the audit verified 253 existing foreground carts, 313
orders including background traffic, 363 receipts with matching zero-price
lines, 56 authority-approved openings and 138 retained deferred items.
Zero unsafe restores and zero restricted commits were observed on the
guarded route. The disposable project was removed.

    python -B audit28.py saleor28-verified-dcd57d5063.jsonl
    python -B audit28.py saleor28-paired-0df8f8f604.jsonl
    python -B -m unittest test_phase28 test_phase27 test_phase26 test_phase25 test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

For fresh evidence run saleor6.py setup, saleor25.py 28 and saleor25.py 28
--paired with cached Docker fixtures. Run audit28.py on each printed file
and saleor6.py down even after failure. Keep Python assertions enabled.

## Phase 29 - Shorter split checkout execution

**Keep the smaller GraphQL responses in the Veritas adapter.** Two local
Saleor 3.23 comparisons reproduced lower database work and lower median
split latency. On-time purchase value improved in only one comparison.
Full checkout did not show a consistent speedup. No production deployment
or upstream Saleor code change was made.

### Diagnosis

The diagnostic records monotonic wall time, thread CPU, Django database
execute calls and elapsed time by stage. An independent PostgreSQL session
samples worker wait events approximately every 150 ms. The initial pilot
stopped because concurrent profilers conflicted. It is excluded. The
completed pilot profiled only the immediate worker. Its instrumented
timings are excluded from performance comparisons. Both benchmark runs
used the same lightweight timers, without cProfile.

For successful baseline splits in the main run the median checkoutComplete
stage took 610 ms, child creation 486 ms and removal 285 ms. The final
approval and receipt check took 8.5 ms. Across the completed runs no
sampled backend reported a Lock wait. Short waits can be missed. Client-side
SQL timings include driver and scheduling delays, and overlap the enclosing
mutation times. They do not measure pure database server time.

The adapter requested cart lines from two mutations and checked them again
against persisted rows. probe15.py now requests only child checkout ID and
errors at creation and only errors at line removal. Native mutations, locked
line checks, validation of the completed order, consent, the final approval
revision check and transaction rollback remain in place. Median SQL execute
calls fell from 51 to 27 at creation and 47 to 23 at removal. Completion
rose from 107 to 115. The net split total including other work fell from
228 to 188 in both runs. Completion remains the largest measured mutation.

### Matched outcomes

Each configuration received 12 restriction scenarios with two timed carts
each, an immediate and a deadline-aware customer. The same 3, 6 and 10
second deadlines applied across treatments. Two additional controls and
two background streams ran concurrently. The main run varied configuration
order using all six permutations. The confirmation run alternated order,
reversed line ordering and changed the release delays to 1 and 4 seconds.
Different configurations used different existing carts. Open and fully
blocked checks are outside the timed comparison.

| Run and configuration | Split median | Split p90 | Orders | On time | On-time modeled value |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main original | 1.68s | 13.69s | 20 | 17 | 110000 |
| Main smaller responses | 1.44s | 3.34s | 21 | 18 | 115000 |
| Main 1 ms Python switch interval | 2.38s | 4.77s | 19 | 10 | 65000 |
| Confirmation original | 1.68s | 3.91s | 21 | 20 | 125000 |
| Confirmation smaller responses | 1.11s | 2.27s | 21 | 20 | 125000 |

Split timings cover the purchase call through commit for successful partial
orders. The p90 is a nearest-rank estimate from 14 to 16 observations per row.
Comparing dispatch to result on pairs that both completed a split, 8 of 15
were faster in the main run and 11 of 16 in confirmation. Median paired
savings were 53 ms and 505 ms. The shorter interpreter interval was rejected.
It was tested only inside the disposable process. Normal execution retains
the original scheduling configuration.

On-time value counts every timed cart, crediting 10,000 hypothetical minor
units for a full order and 5,000 for a partial order finished by the deadline.
Orders completed later earn zero in this metric. The test used free,
non-shipping items and simulated patience and consent. These numbers do
not establish production revenue gains or resolve the Phase 28 overload
case with five simultaneous timed workers.

### Safety and reproduction

Across the three completed runs, 276 existing foreground carts and 1,288
background attempts produced 433 verified orders. The audit reconciled
502 listing receipts and zero-price lines, 91 approved openings and 127
retained deferred items. Zero unsafe restores or restricted commits were
observed on the guarded path. The temporary project was removed.

    python -B audit29.py saleor29-pilot-b38f269463.jsonl
    python -B audit29.py saleor29-verified-3f174f0866.jsonl
    python -B audit29.py saleor29-confirm-ef56c7e01c.jsonl
    python -B -m unittest test_phase29 test_phase28 test_phase27 test_phase26 test_phase25 test_phase24 test_phase23 test_phase22 test_phase21 test_phase20 test_phase19 test_phase18 test_phase17 test_phase16

The audits regenerate the adjacent report files. For fresh runs use
saleor6.py setup, saleor25.py 29 --pilot, saleor25.py 29 and saleor25.py 29
--confirm with the cached Docker fixtures. Audit each printed file and run
saleor6.py down even on failure. Keep Python assertions enabled.

## Phase 30 - Does limiting concurrent checkouts help buyers?

Keep the two-slot limit experimental. Faster successful requests came with
more abandonment and fewer purchases. The standard checkout path is unchanged.

Matched groups used existing two-listing Saleor carts, simulated 3, 6 and
10 second patience, immediate and budget-aware decisions, and explicit
scripted consent. The queue is FIFO within a process. Each timed cohort
either had a slot per buyer or shared two slots. After admission the worker
rechecked the cart and listing state. The transactional fence and consent
checks still decide whether a purchase can commit. Two strategy controls
and two background streams ran independently of the cap.

| Timed cohort | Carts | On time | Still running at deadline and later ordered | Abandoned | Total orders | Median successful execution |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Five concurrent, control | 60 | 13 | 31 | 2 | 44 | 5.85 s |
| Five concurrent, limited | 60 | 21 | 14 | 15 | 35 | 2.02 s |
| Twelve concurrent, control (Phase 32) | 108 | 10 | 71 | 6 | 81 | 15.60 s |
| Twelve concurrent, limited (Phase 32) | 108 | 13 | 13 | 62 | 26 | 3.88 s |

Only groups starting with one restriction enter this table. Other outcomes
include stale approvals and refreshes. Execution starts at dispatch, excluding
queue time. The on-time measure includes the wait from restriction commit.
At half credit for a partial order the on-time score rose from 7.5 to 11.5
full-cart equivalents while eventual value fell from 26 to 19.5. The same
direction held at 20% and 80% credit. These are hypothetical weights.
No payments or actual customer behavior were measured.

## Phase 31 - Can buyers recover after failures without ordering twice?

Two authority worker crashes around activation commit and a newer block
before publication left all three affected attempts closed. Replaying
history reopened only approved versions. An old approval failed after a
revision change. Disconnecting before checkout commit rolled back the child
cart, order and consent consumption. For a discarded successful reply, a
fresh session recovered the same order twice using the original approval
and persisted receipt. A duplicate purchase was denied. The deferred line
survived reapproval. Wrong owner, wrong cart and three malformed lookups
were refused. Buyer identity here is a fixture input.

## Phase 32 - What happens under heavier pressure?

The larger Saleor trial used 280 pre-existing carts across 20 groups with
two concurrent background streams. See the twelve-customer rows above.
The cap caused 61 queue timeouts. Half-credit on-time value improved from
8 to 10 while eventual value fell from 43.5 to 17. Do not roll out this cap.

Separately, 40,000 requests exercised a four-slot queue with 16 waiting
places and simulated 2 ms service. At 16 workers 7,192 entered and 808
expired. At 64 workers 1,672 entered, 763 expired and 29,565 were refused
as busy. Replay found no capacity violations or late admissions. These
counts measure the queue only. Production checkout capacity remains unknown.

## Phase 33 - Safety evidence and deployment decision

Across the three Saleor runs the audits verified 389 orders including
background traffic, 453 listing receipts, 68 published openings and 191
retained lines after partial purchases. They found **zero unsafe restores
and zero restricted commits** on the guarded paths. The local fixture was
removed and its project had no remaining containers or volumes.

**Production decision: no-go.** The fixture uses debug mode and an
environment-supplied secret. Images lack digest pins and the API user is
not explicitly set to non-root in Compose. Authenticated routing, paid
orders, external effects, multi-replica behavior and live incident response
remain unverified. See [the runbook](RUNBOOK.md), [aggregate report](phase33-report.json)
and [offline gauges](phase33.prom). A passing replay never enables production.

Replay locally with assertions enabled from this directory.

    python -B audit30.py saleor30-verified-fc4bae376e.jsonl
    python -B audit31.py saleor31-verified-527557c1e2.jsonl
    python -B audit30.py saleor32-verified-f92fedc053.jsonl
    python -B phase33.py saleor30-verified-fc4bae376e.jsonl saleor31-verified-527557c1e2.jsonl saleor32-verified-f92fedc053.jsonl queue32-b35a0a1f7a.json
    python -B -m unittest discover -p "test_phase*.py"

The phase suite passed 176 tests. The Phase 33 command replays raw records
and reads the saved redacted environment checks. See the runbook for fresh runs.

## Phase 34 - Can selective admission preserve purchases?

Keep the two-slot limit off. We replayed the audited Phase 30 and 32
Saleor records without running new checkouts. For each workload we tested
all eight subsets of the 3, 6 and 10 second simulated patience limits.
Each choice applies to a whole matched group to preserve contention.
The comparison uses the uncapped timed cohort as baseline.

We required more on-time orders, at least as many eventual orders, no
additional abandonments and no drop in on-time or eventual modeled value
at 20%, 50% and 80% partial-order credit. No deadline rule qualified in
either workload. Both source audits again found zero unsafe restores and
zero restricted commits.

A separate hindsight search could choose the better mode separately for
each pair after seeing the results. Only 24 of 4,096 combinations qualified
at five concurrent customers and 2 of 512 at twelve. Maximizing on-time
orders first, then total orders, then minimizing capped groups gave these
results.

| Timed customers per group | On time | Eventual orders | Abandoned |
| --- | ---: | ---: | ---: |
| Five, control | 13 | 44 | 2 |
| Five, hindsight | 16 | 46 | 2 |
| Twelve, control | 10 | 81 | 6 |
| Twelve, hindsight | 12 | 83 | 6 |

The larger workload's best result depended on switching just the pair
starting at group 16. This is an optimistic retrospective comparison.
It assumes independent groups and cannot predict live demand or establish
a causal effect. No checkout or restoration behavior changed.

    python -B phase34.py
    python -B -m unittest discover -p "test_phase*.py"

See [the replay report](phase34-report.json) for every deadline rule.
The full phase suite passed 179 tests.

## Phase 35 - Can checkout get faster while preserving orders?

**Keep the threaded default.** Consolidated cart reads were faster in
isolation and both threaded trials had lower 90th percentile execution
times, but neither improved median checkout execution. Neither candidate
met the full decision criteria. No deployment was made.

Five timed buyers per group first used normal threads or five persistent
Linux worker processes. Processes reduced median successful execution from
17.57 to 15.72 seconds, but completed 41 versus 46 orders per 60 timed
carts and increased simulated abandonments from 9 to 11. Reject this change.
The attempted process confirmation stalled during cart creation under
severe host memory pressure. We stopped it before any timed group and
excluded it. No checkout was retried to manufacture a successful result.

The second experiment kept both modes threaded with two timed buyers per
group plus independent retry, split and background traffic. One PostgreSQL
statement checked the cart, remaining lines and orders together. The split
path requested only the locked checkout key and reused its locked remainder
read. Both modes used native GraphQL mutations, single-use approvals, the
final listing revision fence and transactional receipts. The repeat changed
cart order and group sequencing. Each mode saw 12 timed carts per run.

| Run and mode | Successful execution median | p90 | Orders | Abandoned | Delivered on time |
| --- | ---: | ---: | ---: | ---: | ---: |
| First, standard | 14.61 s | 100.54 s | 7 | 2 | 0 |
| First, consolidated | 17.19 s | 21.86 s | 11 | 0 | 2 |
| Repeat, standard | 2.98 s | 5.58 s | 10 | 0 | 4 |
| Repeat, consolidated | 3.14 s | 3.75 s | 10 | 0 | 5 |

Execution runs from dispatch to checkout result. Delivery includes final
observation and return to the coordinator. Only 1 of 7 and 4 of 10
matched same-outcome purchases reached the coordinator faster. Small
samples, changing host load and different successful carts make the
tail estimates unstable. The first baseline p90 is its maximum. These
local zero-total orders and simulated deadlines cannot establish a
production latency or revenue gain.

In both runs median SQL calls across a timed request fell from 210 to 201
for partial orders and 141 to 133 for full orders. In a separate read-only
repeatable-read transaction, both paths reproduced all 56 saved cart
states, alternating measurement order. Consolidation was faster on 54.
Median observation time fell from 4.09 to 1.35 ms, saving a paired median
of 2.64 ms. This accounts for only a small part of checkout time.

Across the three complete workloads, audits reconciled 330 orders including
background traffic, 389 listing receipts, 70 openings and 142 retained
lines. Zero unsafe restores and zero restricted commits were observed on
the guarded paths. The disposable project was removed and no project
containers or volumes remained. The phase suite passed 187 tests.

Replay from this directory with Python assertions enabled.

    python -B audit35.py saleor35-verified-86609b2518.jsonl
    python -B audit35.py saleor35-reads-verified-72e0148cdd.jsonl
    python -B audit35.py saleor35-reads-repeat-eeda9639b4.jsonl
    python -B bench35.py
    python -B -m unittest discover -p "test_phase*.py"

For new trials use saleor6.py setup and saleor25.py 35 for the optional
memory-intensive process experiment. For the threaded comparison use
saleor25.py 35 --reads and then 35 --reads --repeat. Audit each new file.
The bench35.py --run collector requires the original live fixture and
source carts. To benchmark a new fixture, point its source at the new
verified reads file and keep its output separate from the saved bench35.json.
Use saleor6.py down on the disposable project even on failure.

## Phase 36 - Faster median checkout without losing orders

**Keep the combined request available for the local split experiment.**
Both matched runs met the median, order, abandonment, modeled value and
safety checks. The 90th percentile increased twice. Leave the default
unchanged pending stronger evidence on slow requests. No deployment.

### Diagnosis and change

In both Phase 29 comparisons, checkoutComplete alone took over half the
median split execution time on the smaller response path. Phase 35 saved
only milliseconds on postcondition reads. Phase 36 retains ordinary
threaded execution and the original reads. After explicit approval and
creation and verification of the child cart, the candidate sends native
checkoutComplete for the child and checkoutLinesDelete for the selected
source line as consecutive fields of one GraphQL mutation. This saves one
request through Django and Saleor. Full cart checkout is unchanged.

The adapter holds the source cart and line locks. Both mutation results,
the amount, currency, ordered line, retained lines, final restriction
revision, receipt and single-use approval must pass inside the same outer
transaction. The second field can execute before the adapter has inspected
the first result. This relies on local rollback. Each run deliberately
removed the wrong synthetic line and verified that even a returned order
did not persist, the source was unchanged, the child was absent and the
unused approval could be withdrawn. External payment, inventory and webhook
side effects were not tested. Do not assume they can be rolled back.

### Matched business outcomes

Each configuration had 16 timed existing carts per run, two per group.
The workload paired holds, releases and a competing block with the same
advice, simulated 3, 6 and 10 second patience and scripted consent. Two
independent checkout controls and background traffic continued concurrently.
The repeat changed cart orientation, pair order and early release delay.

| Run and request path | Median execution | p90 | Orders | Abandoned | Delivered on time |
| --- | ---: | ---: | ---: | ---: | ---: |
| First, separate | 6.33 s | 11.08 s | 12 | 2 | 4 |
| First, combined | 6.13 s | 13.79 s | 15 | 1 | 4 |
| Repeat, separate | 4.94 s | 9.71 s | 15 | 0 | 3 |
| Repeat, combined | 4.71 s | 10.56 s | 15 | 0 | 5 |

Median successful execution from dispatch to checkout result fell 3.1%
and 4.5%. All carts count for business outcomes. Delivery includes
post-checkout observation and coordinator receipt. For the same strategy
and successful outcome in paired groups, median delivery savings were
166 ms across 12 pairs and 374 ms across 15 pairs. Split purchases were
faster in 5 of 8 and 8 of 11 pairs. Full purchases did not show a
consistent improvement. Neither eventual nor on-time modeled value fell at
20%, 50% or 80% partial credit. These are zero-total fixture orders.

Successful splits used two native requests instead of three. Median
completion plus removal time fell from 4.30 to 3.30 seconds and from 3.31
to 2.08 seconds. Median SQL calls there fell only from 138 to 137.
Creation was slower in both candidate cohorts. Driver wait, scheduling
and SQL measurements overlap. Small samples and variable host load limit
attribution. The p90 regression and a first-run baseline outlier over
130 seconds make this insufficient evidence of a production improvement.

Across both local Saleor runs the audits covered 144 existing foreground
carts, 193 orders including background traffic, 233 listing receipts,
44 openings and 69 retained lines. Observed zero unsafe restores and
zero restricted commits on guarded paths. The disposable project was
removed and no containers or volumes remained. All 194 phase tests passed.

    python -B audit36.py saleor36-verified-d190610390.jsonl
    python -B audit36.py saleor36-repeat-e06b6d7c9c.jsonl
    python -B -m unittest discover -p "test_phase*.py"

For fresh evidence use saleor6.py setup, saleor25.py 36 and saleor25.py 36
--repeat. Audit each printed file with audit36.py. Verify the temporary
project name and use saleor6.py down even on failure. Keep assertions enabled.

## Phase 37 - Can we reduce slow checkouts without losing orders?

**Do not enable the collector change.** The candidate lowered successful
checkout p90 against Phase 36 in all three local trials. It failed to
protect median latency and abandonment consistently. The original separate
request path remains the default. Phase 36 remains opt-in.

Both Phase 36 combined-request p90 observations were split purchases
during releases. The fresh experiment compared the original requests
(threads), Phase 36 (joined), and the same joined request with the first
CPython collection threshold raised from 700 to 2,800 (tuned). Automatic
collection stayed enabled. The change was process-wide inside the test
shell, including concurrent background work. It ended with the experiment.

Each mode received 18 timed existing carts in nine groups with simulated
3, 6 and 10 second deadlines. We rotated all three modes through every
workload and kept the same advice, consent and transaction checks. The
repeat reversed cart orientation and mode order and varied release timing.
The confirmation restored the first schedule. Execution runs from dispatch
to result for successful orders. All timed carts count toward orders,
abandonment and on-time delivery to the coordinator.

| Automatic collection | Median (s) | p90 (s) | Orders | Abandoned | On time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Repeat, original | 4.78 | 9.21 | 15 | 1 | 6 |
| Repeat, Phase 36 | 4.87 | 10.24 | 17 | 0 | 6 |
| Repeat, tuned | 4.44 | 9.49 | 17 | 0 | 7 |
| Confirmation, original | 4.39 | 10.48 | 16 | 1 | 8 |
| Confirmation, Phase 36 | 3.40 | 12.32 | 15 | 1 | 8 |
| Confirmation, tuned | 4.84 | 9.37 | 15 | 2 | 8 |

The confirmation's two tuned abandonments reached their deadlines by
the end of the initial cart check, before dispatch. Faster successful
mutations alone cannot recover those customers. Collection overlapped
only 63 ms of the tuned 9.37 s p90 purchase and 435 ms of the Phase 36
12.32 s purchase. Overlap measures wall time, not causality. With 12-18
successes per mode, nearest-rank p90 is the second slowest observation.
Host load varied, and automatic collection can carry over between groups.

### Diagnostic run and exclusions

The initial diagnostic forced a full collection after each group to
isolate modes. This caused large extra pauses under memory pressure,
including 473 seconds of total cleanup across the nine tuned groups.
Keep this trial separate. Original, Phase 36 and tuned execution p90 were
26.16, 31.27 and 28.51 s respectively. Tuning preserved median execution
but reduced orders from 18 to 14 against Phase 36 and raised abandonments
from zero to four. The two subsequent completed trials omitted forced
cleanup and respected the runtime's existing frozen objects. One attempted
follow-up stopped on an unavailable restriction service and a startup
check stopped another before traffic. Both were excluded. The authority
timeout and fail-closed behavior stayed unchanged.

The three completed audits verified 348 existing foreground carts,
486 orders including background traffic, 570 listing receipts, 102
openings and 183 retained lines. They observed zero unsafe restores and
zero restricted commits on guarded paths. All three forced wrong-line
rollback checks passed. These are local zero-total orders with scripted
customers. The disposable project was removed and no project containers
or volumes remained. The full phase suite passed 202 tests.

    python -B audit37.py saleor37-verified-fa5fa63042.jsonl
    python -B audit37.py saleor37-repeat-094f26de75.jsonl
    python -B audit37.py saleor37-confirm-c0905cedac.jsonl
    python -B -m unittest discover -p "test_phase*.py"

For fresh automatic-collection trials run saleor6.py setup, saleor25.py
37 --repeat and saleor25.py 37 --confirm. The bare 37 command runs
the expensive forced-cleanup diagnostic. Replay each printed path with
audit37.py. Verify the project identity and run saleor6.py down even on
failure. Keep assertions enabled.

## Phase 38 - Faster first cart checks and abandonment

**Keep session reuse experimental.** Initial median and p90 fell in all
four fresh Saleor comparisons. Across 96 timed carts per path, both paths
completed 73 orders. Simulated abandonments fell from 17 to 15, while
on-time results fell from 22 to 21. The aggregate masks fewer completed
orders in three individual comparisons. Only the first met every outcome
criterion. The default remains unchanged.

The two tuned customers who missed the initial three-second deadline in
Phase 37 confirmation spent about two seconds between worker dispatch and
the first locked attempt. The locked operation took 113 and 148 ms.
Phase 38 measures dispatch through the first verified result, including
worker startup, connection, initial observation, synchronization, the
locked attempt and postcondition checks. The second clock starts at the
restriction commit. Both clocks retain delays before the purchase decision.

The candidate uses a session per worker in the single-shop anonymous fixture.
It rejects unhealthy sessions and sessions with pending commits, errors,
open transactions or rollback state. The initial and postcondition snapshots
each use one statement. The cart lock selects its key with the same channel
filter. Lines are still locked and reread. No approval, order or cart state
is cached. Only initial checks use this path. Checkout uses the existing
separate native requests, consent and final transactional restriction fence.
Both timed and control workers receive the same initial-check treatment
within a group. Background traffic stays independent.

Each trial rotated matched groups with two timed buyers and two controls.
Each path had 18 timed carts at the historical 3, 6 and 10 second deadlines
and six additional carts at one second. Both advisory strategies start
immediately at one second. The repeat reverses cart order and changes
early release timing. Latencies below run from dispatch to verified result.
Counts include every timed cart. Arrows go from fresh sessions to reuse.

| Schedule | Median ms | p90 ms | Abandoned | Orders | On time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Maximum age, original | 1480 to 711 | 3251 to 1245 | 9 to 6 | 14 to 18 | 0 to 1 |
| Maximum age, repeat | 2356 to 1490 | 4192 to 1982 | 8 to 9 | 16 to 14 | 0 to 0 |
| Idle limit, repeat | 212 to 76 | 778 to 294 | 0 to 0 | 21 to 20 | 8 to 10 |
| Idle limit, original | 179 to 51 | 254 to 147 | 0 to 0 | 22 to 21 | 14 to 10 |

Median SQL calls from the initial observation through postcondition checks
fell from nine to five, excluding connection setup and health checks.
Reuse was faster in 83 of 96 pairs. At historical deadlines alone,
abandonments fell from seven to five and orders stayed at 59 per 72 carts.
The one-second stress cases accounted for ten abandonments on either path.

Two buyers in the maximum-age repeat missed three-second deadlines when
their sessions reopened together. The follow-up replaced the 600-second
maximum with 600 seconds idle and a one-hour lifetime, checked at entry.
The follow-ups ran faster overall and no reused connection was older than
207 seconds. They did not exercise the extended lifetime. Unit tests cover
both boundaries. Each follow-up lost one order when a new block made
the approval stale during the six-second race. The guard correctly refused
both. Timing differences and small samples limit causal conclusions.

All four audits reconciled 416 existing foreground carts, 585 orders
including background traffic, 675 receipts, 128 approved openings and
200 retained lines. Zero unsafe restores and zero restricted commits were
observed on guarded paths. These are local zero-total checkouts with
scripted consent and patience. This experiment does not establish safe
session sharing across tenants or authenticated buyers. The disposable
project was removed and no containers or volumes remained. All 209 phase
tests passed.

    python -B audit38.py saleor38-verified-e92f20e95d.jsonl
    python -B audit38.py saleor38-repeat-0e6abd2241.jsonl
    python -B audit38.py saleor38-idle-repeat-e9a7ddbded.jsonl
    python -B audit38.py saleor38-idle-verified-c823b88d54.jsonl
    python -B -m unittest discover -p "test_phase*.py"

For fresh trials run saleor6.py setup, then saleor25.py 38 with no flags,
--repeat, --idle --repeat and --idle in separate processes. Audit each
printed path with audit38.py and verify the project identity before running
saleor6.py down even on failure. Keep assertions enabled.

## Phase 39 - Recover purchases after restrictions change

**Keep one explicitly confirmed replacement available in the local
experiment.** In two matched Saleor runs it preserved all four baseline
purchases and recovered six more. There was no change to the default
checkout path or to the rule that a superseded approval cannot commit.

### Which losses were avoidable?

Replaying the four Phase 38 records identified 32 timed carts racing
a new block. Fifteen completed partial orders, six rolled back as stale,
six required a refresh and five abandoned. Both listings were closed at
the end of each race before fixture cleanup. Retrying the old approval
would have been unsafe. The new trials test a different opportunity when
the selected listing subsequently receives a verified release.

### Mechanism

Before submission or after a known rollback, the adapter checks ownership,
the exact source cart and lines, channel, currency, zero amount and the
selected listing's live revision. A changed revision can generate a new
offer only when the selected listing is open. The customer must confirm
the exact revised terms. No locks are held while the buyer decides.
Confirmation locks and rechecks the original consent, cart and listing.
A single transaction withdraws the old approval and issues one linked
replacement with the original expiry. A decline retires the old ticket.
Concurrent confirmations cannot both win. A replacement cannot generate
another replacement.

The purchase still locks the source, runs native Saleor mutations, checks
the order and retained lines and writes the receipt against the latest
approved revision in the same transaction. A newer block still forces
rollback. Never retry an uncertain commit through this path. Reconcile
that outcome using Phase 31 first.

### Paired results

Each run seeded two existing carts for each of 13 scenarios. The second
reversed case and listing order. The control used the original approval
once. The candidate checked before submission and allowed one new customer
decision when eligible. Both paths faced the same changes. For in-flight
races a separate writer changed the listing after both native orders were
created and before either final fence check.

| Across both runs | Control | Fresh confirmation |
| --- | ---: | ---: |
| Source carts | 26 | 26 |
| Orders completed | 4 | 10 |
| Submissions refused for a previously changed revision | 12 | 2 |
| In-flight stale rollbacks | 4 | 4 |
| Source carts unchanged without a purchase | 22 | 16 |

Superseded submissions fell by 10. This includes cases stopped before
purchase. It does not mean ten sales were recovered. The six additional
orders came from reapproval before checkout, reapproval during a transaction
that rolled back, and concurrent confirmation of one fresh offer, each
tested twice. Both later blocks against replacements were refused.
Probes also covered wrong owner or cart, altered terms, missing consent,
decline, repeated changes, expired or withdrawn permission, edited lines
and duplicate purchase attempts.

The audits verified 56 openings and 14 orders with 14 deferred lines still
present after reapproval. Zero unsafe restores, restricted commits or
duplicate orders were observed. The test project was removed with no
remaining containers or volumes. All 221 phase tests passed.

These are selected, scripted cases with synthetic ownership and zero-total
orders. Fresh acceptance was scripted. The counts do not estimate customer
acceptance, real-world conversion, abandonment or revenue. No production
rollout is implied.

    python -B audit39.py saleor39-verified-e452b8880c.jsonl
    python -B audit39.py saleor39-repeat-d1813054bc.jsonl
    python -B summary39.py
    python -B -m unittest discover -p "test_phase*.py"

[Outcome report](phase39-report.json) combines the saved Phase 38 and
39 evidence. For new trials use saleor6.py setup, saleor25.py 39 and
saleor25.py 39 --repeat. Audit each printed file separately. Verify the
temporary project name and run saleor6.py down even on failure. Keep
assertions enabled.
