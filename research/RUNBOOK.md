# Veritas local validation and incident response

Use an isolated checkout fixture with synthetic identities and no payment,
email, inventory or webhook integrations. Keep .phase6.yaml private. Never
publish the test API. Treat the JSONL records as restricted test data. Only
share aggregate results. Run one validation process at a time.

## Before and after each run

1. Use the cached Saleor 3.23 fixture and Python with assertions enabled.
   Run `python -B saleor6.py setup` once. Record the new Compose project
   name. Do not reuse a project with an unknown owner.
2. Run `python -B phase33.py --capture`. This extracts booleans from the
   resolved Compose configuration. It cannot observe effective runtime UID,
   ingress, credentials rotation or policy outside Compose.
3. Run `python -B saleor25.py 30`, then 31 and 32 in separate processes.
   Replay each printed JSONL with audit30.py for 30 and 32 or audit31.py for
   31. Run `python -B phase32.py` separately for simulated service times.
   Save the four raw paths in that order.
4. Run `python -B phase33.py SMALL FAULT LARGE QUEUE` with those paths.
   Require successful exit, a fresh phase33-report.json and veritas_replay_valid
   equal to 1 in phase33.prom. Missing, stale or incomplete output means
   unknown. Evidence replay checks consistency and assumes trusted local
   inputs. It cannot authenticate their origin.
5. On success or failure verify the project name and run
   `python -B saleor6.py down` for that disposable project only.
   Verify no containers or volumes remain under its Compose project label.

## Decisions and containment

The .prom file contains offline gauges. No live collector or pager is wired.
Keep production disabled. A safety replay cannot promote a build. Any
restricted order, unauthorized disclosure, duplicate, unsafe opening,
unreconciled receipt or incomplete replay blocks rollout.

* Stop new recovery offers and call drain() on every local admission instance.
  Keep enforcing the listing fence on all retries. Leave affected listings
  closed while history is inconclusive. Allow existing transactions to settle.
* For a lost reply, authenticate the owner and reconcile the exact approval
  and source cart against the stored order and receipt. Never resubmit on
  timeout. Escalate unknown or inconsistent records for manual review.
  A ready token alone is insufficient to order. Require fresh cart, price,
  consent, expiry and listing checks. Leave deferred lines untouched.
* Revert the optional admission change only behind the same fence. Reconcile
  immutable history with the latest restriction before reopening. Check the
  persisted order, remaining lines and receipt revisions before resuming.
* Compare on-time outcomes, value sensitivity, abandonments and late orders by
  patience limit. Track busy and expired separately. A latency win among
  survivors alone cannot justify shedding customers.

## Before production consideration

Disable debug, pin images by digest, verify least privilege and secret delivery,
and validate authenticated ownership across every checkout entry point.
Exercise paid checkout, inventory, idempotent external side effects and
multiple replicas under representative traffic. Agree service targets and
test live alerts, rollback and recovery with the operator. Repeat the safety
audit against that environment. Local validation does not establish these.
