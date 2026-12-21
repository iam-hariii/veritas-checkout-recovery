"""Build a standalone replay from audited synthetic Saleor records."""
import argparse
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
DATA = BASE / "research"
sys.path.insert(0, str(DATA))
from verify_rc import inventory
from summary39 import RUNS, summary
from audit39 import load

SCENARIOS = {
    "during_release": ("Release during checkout", "A new block and release arrive after Saleor returns an order, but before commit. Both original attempts roll back. A verified release lets the buyer confirm a new offer."),
    "during_hold": ("Block during checkout", "Both attempts roll back. The selected item remains blocked, so there is no replacement offer. The buyer keeps both lines."),
    "double": ("Two confirmations race", "Two workers confirm the same replacement concurrently. One wins. The other sees the original approval withdrawn. Replaying the purchase cannot create a second order."),
    "renew": ("Release before checkout", "The selected item was blocked and released again. The old permission is stale. The buyer accepts the same item and price at the new revision."),
    "decline": ("Buyer declines", "The buyer refuses the replacement. Veritas retires the old approval and leaves the cart untouched."),
    "churn": ("Offer changes again", "Another restriction cycle occurs while the offer is displayed. Confirmation no longer matches the current revision, so the request stops."),
    "reblocked": ("Blocked after confirmation", "The buyer accepts a replacement, then a new block arrives. The last eligibility check rejects the purchase."),
    "stable": ("Unchanged approval", "The approved item stays eligible. Both paths complete the same purchase and retain the other line."),
    "other_release": ("Other item released", "A release affects only the other line. Neither path adds that item to the purchase without permission."),
    "blocked": ("Still restricted", "The chosen item is now blocked. Veritas checks before submitting and offers no replacement."),
    "expired": ("Approval expires", "The original approval has expired. A release cannot extend the buyer’s permission."),
    "withdrawn": ("Buyer withdraws", "The buyer has withdrawn consent. A new revision cannot revive it."),
    "cart_edit": ("Quantity changes", "The quantity on the other line changes. The stored contents differ from the original approval, so checkout stops and preserves the edit.")
}


def describe(t):
    return dict(attempts=[a["result"] for a in t["tries"]],
                items={k:v[1] for k,v in sorted(t["after"]["items"].items())},
                ordered=any(a["result"]=="committed" for a in t["tries"]))


def replay():
    inventory(DATA)
    report = summary()
    rows = []
    for run, name in enumerate(RUNS,1):
        records = load(DATA/name)
        cases = {g["case"]:g for g in records[3:-2]}
        assert cases.keys()==SCENARIOS.keys()
        for key,(title,story) in SCENARIOS.items():
            g = cases[key]
            trial = g["candidate"]
            old = next(iter(trial["terms"]["versions"].values()))
            review = trial["review"]
            offer = review.get("terms")
            selected = g["selected"]
            left,right = describe(g["control"]),describe(trial)
            state = g["final"][selected]
            assert trial["after"]==trial["reapproved"]
            assert not left["ordered"] or right["ordered"]
            rows.append(dict(run=run,key=key,title=title,story=story,
                picked=selected,held="A" if selected=="B" else "B",old=old,latest=state[0],
                eligible=state[1],review=review["state"],confirmed=trial.get("confirmed"),
                offered=next(iter(offer["versions"].values())) if offer else None,
                decision=trial.get("decision",{}).get("state"),control=left,candidate=right,
                replay=trial.get("duplicate",{}).get("result")))
    assert len(rows)==26
    for side in ("control","candidate"):
        assert sum(r[side]["ordered"] for r in rows)==report["observed"][side]["ordered"]
    return dict(rows=rows,report=report)


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="require a current generated demo")
    parser.add_argument("--case", choices=SCENARIOS, default="during_release")
    args = parser.parse_args()
    data = replay()
    template = (BASE/"demo"/"template.html").read_text(encoding="utf-8")
    assert template.count("__VERITAS_JSON__")==1
    html = template.replace("__VERITAS_JSON__",json.dumps(data, ensure_ascii=True).replace("<",r"\u003c"))
    path = BASE/"demo"/"index.html"
    if args.check:
        if path.read_text(encoding="utf-8")!=html:
            raise SystemExit("Demo drift. Run python -B demo.py and review the result.")
    else:
        path.write_text(html,encoding="utf-8",newline="\n")
    for row in data["rows"]:
        if row["key"]==args.case:
            print("Run",row["run"],row["title"],"| selected",row["picked"])
            for side in ("control","candidate"):
                result=row[side]
                print(" ",side," -> ".join(result["attempts"]) or row["decision"] or row["review"],
                      "| remaining",result["items"])
    report=data["report"]
    print("Audited pairs",len(data["rows"]),"| additional orders",report["additional_orders"],
          "| lost orders",report["lost_orders"],"| unsafe restores",report["verification"]["unsafe_restores"])


if __name__=="__main__":
    main()
