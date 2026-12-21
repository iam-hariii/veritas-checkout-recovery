"""Compare read paths on identical saved Saleor carts with a read-only DB snapshot."""
import json
from pathlib import Path
import subprocess
import sys
from statistics import median
from audit15 import decode, load
from audit35 import audit

root = Path(__file__).resolve().parent
source = root/"saleor35-reads-verified-72e0148cdd.jsonl"


def sample():
    records = load(source)
    audit(records)
    codes = {int(decode(v,"ProductVariant")):k for k,v in records[2]["variants"].items()}
    carts = [t["after"] for g in records[3:-3] for t in g["trials"]]
    assert len(carts)==len({r["cart"] for r in carts})==56
    return codes,carts


def snippet(filename,start,end):
    raw = (root/filename).read_text()
    return raw[raw.index(start):raw.index(end,raw.index(start))]


def run():
    codes,carts = sample()
    program = """
from django.db import transaction, connections
from saleor.checkout.models import Checkout, CheckoutLine
from saleor.order.models import Order
from graphql_relay import from_global_id
from threading import local
from time import monotonic_ns
import json
local13 = local()
local13.compact_reads = True
local13.snapshots = 0
def require(ok,reason):
    if not ok:
        raise ValueError(reason)
"""
    program += f"codes={codes!r}\ncarts={carts!r}\n"
    program += snippet("probe11.py","def token(","def state(")
    program += snippet("probe15.py","def items(","def permission(")
    program += snippet("probe16.py","def observe(","def trial(")
    program += snippet("reads35.py","original_observe35 =","class Placement:")
    program += """
results = []
with transaction.atomic(), connections["default"].cursor() as cur:
    cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    for fn in (original_observe35,observe):
        require(fn(carts[0]["cart"])==carts[0],"warmup")
    for i,cart in enumerate(carts):
        row = []
        for label in ((0,1) if i%2==0 else (1,0)):
            fn = (original_observe35,observe)[label]
            start = monotonic_ns()
            result = fn(cart["cart"])
            stop = monotonic_ns()
            require(result==cart,"state mismatch")
            row.append([label,start,stop,result])
        results.append(row)
    require(local13.snapshots==len(carts)+1,"missing snapshot")
print("READS35 "+json.dumps(results))
"""
    compile(program,"bench35","exec")
    cmd = ["docker","compose","-f",str(root/".phase6.yaml"),"run","--pull","never",
           "--rm","--no-deps","-T","api","python","manage.py","shell","-c",
           "exec(__import__('sys').stdin.read())"]
    output = subprocess.check_output(cmd,input=program,text=True)
    raw, = [json.loads(line[8:]) for line in output.splitlines() if line.startswith("READS35 ")]
    report = verify(raw,carts)
    (root/"bench35.json").write_text(json.dumps(raw)+"\n")
    print(report)


def verify(raw,carts):
    if not __debug__:
        raise RuntimeError("Assertions required")
    delta,base,compact = [],[],[]
    previous = 0
    for i,(pair,cart) in enumerate(zip(raw,carts,strict=True)):
        assert [item[0] for item in pair]==([0,1] if i%2==0 else [1,0])
        for label,start,end,observed in pair:
            assert previous<=start<end and observed==cart
            previous=end
            (base,compact)[label].append((end-start)/1e6)
        delta.append(base[-1]-compact[-1])
    return dict(carts=len(delta),faster=sum(d>0 for d in delta),
                baseline_ms=median(base),compact_ms=median(compact),paired_saved_ms=median(delta))


if __name__=="__main__":
    if sys.argv[1:]==["--run"]:
        run()
    else:
        print(verify(json.loads((root/"bench35.json").read_text()),sample()[1]))
