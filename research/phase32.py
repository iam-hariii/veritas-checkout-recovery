"""Pressure test the real process-local queue with simulated service times."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
from pathlib import Path
from threading import Barrier
from time import sleep, monotonic_ns
from phase30 import Admission, SECOND


def pressure(workers, per_worker, capacity, backlog):
    limiter=Admission(capacity,backlog)
    barrier=Barrier(workers+1)
    def worker():
        barrier.wait(60)
        observations=[]
        for seq in range(per_worker):
            record={}
            deadline=monotonic_ns()+(2 if seq%10==0 else 30)*1_000_000
            with limiter.slot(deadline,record) as status:
                if status=="admitted":
                    sleep(.002)
            observations.append([record["requested"],deadline,record.get("entered"),
                                 record["left"],status])
            if status=="busy":
                sleep(.001)
        return observations
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs=[pool.submit(worker) for _ in range(workers)]
        barrier.wait(60)
        rows=[row for j in jobs for row in j.result()]
    limiter.drain()
    assert not limiter.active and not limiter.queue
    return dict(workers=workers,per_worker=per_worker,capacity=capacity,
                backlog=backlog,peak=limiter.peak,rows=rows)


def verify(run):
    if not __debug__:
        raise RuntimeError("Assertions required")
    counts=Counter()
    events=[]
    waits=[]
    requests=[]
    assert len(run["rows"])==run["workers"]*run["per_worker"]
    for request,limit,enter,leave,state in run["rows"]:
        counts[state]+=1
        assert leave>=request and state in ("busy","admitted","expired")
        if enter is None:
            assert state!="admitted" and (state=="busy" or leave>=limit)
        else:
            assert state=="admitted" and request<=enter<limit and enter<=leave
            events.extend([(enter,1),(leave,-1)])
            waits.append(enter-request)
            requests.append((request,enter))
    active=peak=0
    for _,change in sorted(events):
        active+=change
        assert 0<=active<=run["capacity"]
        peak=max(peak,active)
    assert peak==run["peak"] and not active and waits
    assert [e for _,e in sorted(requests)]==sorted(e for _,e in requests)
    seconds=(max(r[3] for r in run["rows"])-min(r[0] for r in run["rows"]))/SECOND
    return dict(requests=len(run["rows"]),outcomes=counts,peak=peak,
                duration_s=seconds,p95_wait_ms=sorted(waits)[(95*len(waits)-1)//100]/1e6,
                admitted_past_deadline=0,capacity_violations=0)


def audit(runs):
    assert [(r["workers"],r["per_worker"],r["capacity"],r["backlog"]) for r in runs]==[
        (16,500,4,16),(64,500,4,16)]
    return [verify(r) for r in runs]


if __name__=="__main__":
    from uuid import uuid4
    path=Path(__file__).with_name("queue32-"+uuid4().hex[:10]+".json")
    runs=[pressure(n,500,4,16) for n in (16,64)]
    report=audit(runs)
    path.write_text(json.dumps(runs,separators=(",",":"))+"\n",encoding="utf8")
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(path,report)
