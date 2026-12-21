# Veritas architecture

Veritas tests whether an eligible listing can return to checkout sooner
while a restricted listing remains unavailable. The evidence covers a
local Saleor 3.23 integration and separate policy simulations. A phase is
an experiment. The numbered files are not a chain of services to deploy.

## Guarded checkout path

```mermaid
flowchart TD
    E[Listing event] --> F[PostgreSQL log and listing fence]
    F --> R[Replay ordered history]
    R --> A[SQLite authority worker]
    A --> P[Private commerce preparation]
    P --> C{Same approved revision?}
    C -->|Yes| O[Publish only if the fence still matches]
    C -->|No| D[Keep closed or review]
    O --> F
    B[Existing Saleor cart] --> L[Lock cart and lines]
    L --> V[Read listing revisions]
    F --> V
    V --> M[Native Saleor mutations in outer transaction]
    M --> G{All purchased lines still approved?}
    F --> G
    G -->|Yes| T[Commit order and receipts together]
    G -->|No| X[Roll back transaction]
    S[Explicit split approval] --> L
```

### Restriction ordering

1. A listing is one variant in one channel. Each event has a sequence
   number, restriction reason, reason revision and action. In
   [policy.py](policy.py) an unmatched release or inconsistent sequence
   requires review. An uncleared reason and revision blocks restoration.
2. [phase12.py](phase12.py) serializes incoming updates on the listing
   row. It records the event and disables the listing in one durable
   transaction before acknowledging it. Exact duplicates are harmless.
   Gaps and conflicts quarantine the listing.
3. [phase10.py](phase10.py) models the authority and commerce worker as
   separate local processes with SQLite files. Preparation cannot grant
   checkout. The reconciler replays the captured history, checks both
   workers and conditionally enables only the same non-quarantined head.
   A newer event invalidates publication.
4. Correctness depends on all restrictions entering this ordering path.
   A missing final event leaves no visible sequence gap. The historical
   missing-tail test demonstrates this limit. A stale local prefix cannot
   prove source completeness.

### Order commitment

[probe13.py](probe13.py) locks the stored cart and lines and derives the
listing set from persisted variants. [phase13.py](phase13.py) reads all
required revisions, then locks the listing rows in a consistent order
and checks the same revisions again before writing receipts. The second
check and Saleor order share an outer PostgreSQL transaction. A changed
revision causes rollback even if the native mutation returned an order.
The database observer orders conflicting updates on a listing. Its
sequence numbers do not establish a global ordering across unrelated carts.

### Partial purchase and uncertain outcomes

[phase15.py](phase15.py) binds single-use consent to the buyer, cart and
terms. [probe15.py](probe15.py) validates the locked lines, selected item,
quantity, price, currency and eligibility. It creates and completes a child
checkout, removes only the selected line, verifies the remainder and
consumes the approval atomically with the receipt. Reopening a listing
never purchases the deferred line.

* For a lost response, [phase31.py](phase31.py) looks up the original
  consent, persisted order and receipt. Avoid another purchase while
  the outcome is unknown.
* For a known rollback or superseded approval, [phase39.py](phase39.py)
  can offer one newer revision after a verified release. Explicit new
  confirmation, unchanged terms and the original expiry are required.
  Rechecking the offer, retiring the old ticket and creating its
  replacement share one transaction. Ordering remains a separate guarded
  action. This is opt-in and uses a scripted buyer.
* Advice about waiting or splitting cannot authorize a purchase.
  Admission slots and database sessions convey no ownership or approval.

### Integration and evidence

[saleor25.py](saleor25.py) assembles the selected probe inside a disposable
Django shell. Requests use Saleor's middleware and native GraphQL mutations.
The harness assumes synthetic, non-shipping, zero-price merchandise with
inventory tracking disabled. Production authentication, payment and
irreversible side effects are outside the proof.

The runners save JSONL. Independent auditors compare them with expected
histories, persisted order lines, consent and receipts. [summary39.py](summary39.py)
counts orders by matched source cart and distinguishes invalid submissions
from in-flight rollbacks. [verify_rc.py](verify_rc.py) checks the packaged
files and executes offline tests in a temporary copy. See the
[release assessment](RELEASE.md) for the operational boundary.
