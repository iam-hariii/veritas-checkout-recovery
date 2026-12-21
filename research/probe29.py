"""Loaded only inside the disposable Saleor process."""
from collections import Counter
from contextlib import contextmanager
from functools import wraps
from threading import Thread, Lock
from time import thread_time_ns
import cProfile
import sys
from phase29 import project

assert project(full_split_q,cart_fields,"create")==split_q
assert project(full_delete_q,cart_fields,"remove")==delete_q
original_interval29 = sys.getswitchinterval()
mode29 = "baseline"


def select29(mode):
    global mode29
    mode29 = mode
    sys.setswitchinterval(.001 if mode=="scheduled" else original_interval29)
    return dict(mode=mode, interval=sys.getswitchinterval(), original=original_interval29)


trace29 = local()
active29 = {}
mutex29 = Lock()


@contextmanager
def stage29(name):
    record = getattr(trace29, "record", None)
    if record is None:
        yield
        return
    previous = trace29.stage
    trace29.stage = name
    t, cpu = clock(), thread_time_ns()
    try:
        yield
    finally:
        record["wall"][name] += clock()-t
        record["cpu"][name] += thread_time_ns()-cpu
        trace29.stage = previous


def instrument29(fn, name):
    @wraps(fn)
    def measured(*args, **kwargs):
        stage = name
        if name == "query":
            stage = "create" if args[0]==split_q else "remove" if args[0]==delete_q else name
        if stage in ("create","remove"):
            if mode29=="slim" and getattr(trace29,"record",None) is not None:
                trace29.record["projected"].append(stage)
            else:
                # Preserve the original response shape for the reference carts.
                args = (full_split_q if stage=="create" else full_delete_q,*args[1:])
        with stage29(stage):
            return fn(*args,**kwargs)
    return measured


def sql29(execute, sql, params, many, context):
    record = trace29.record
    stage = trace29.stage
    t = clock()
    try:
        return execute(sql,params,many,context)
    finally:
        record["queries"][stage] += 1
        record["sql"][stage] += clock()-t


def sample29(stop):
    try:
        with connections["default"].cursor() as cur:
            while not stop.wait(.15):
                with mutex29:
                    sessions = dict(active29)
                if not sessions:
                    continue
                cur.execute("""SELECT pid, state, wait_event_type FROM pg_stat_activity
                            WHERE pid=ANY(%s)""", [list(sessions)])
                for pid, state, event in cur.fetchall():
                    sessions[pid]["samples"][event or state or "unknown"] += 1
    finally:
        connections.close_all()


@contextmanager
def measure29(pid, record, profile=False):
    profiler = cProfile.Profile() if profile else None
    record.update(mode=mode29, interval=sys.getswitchinterval(),projected=[])
    trace29.stage = "other"
    trace29.record = record
    with mutex29:
        active29[pid] = record
    try:
        with connections["default"].execute_wrapper(sql29):
            if profiler:
                profiler.enable()
            record["start"] = clock()
            cpu = thread_time_ns()
            try:
                yield
            finally:
                record["cpu_total"] = thread_time_ns()-cpu
                record["end"] = clock()
                if profiler:
                    profiler.disable()
    finally:
        with mutex29:
            del active29[pid]
        trace29.record = None
    if profiler:
        entries = [x for x in profiler.getstats() if hasattr(x.code,"co_filename")]
        record["hot"] = [(x.code.co_filename.split("/")[-1], x.code.co_name,
                          x.callcount, round(x.inlinetime,5), round(x.totaltime,5))
                         for x in sorted(entries,key=lambda e:-e.inlinetime)[:15]]


def new29():
    return {key:Counter() for key in ("wall","cpu","sql","queries","samples")}


for fn29, label29 in (("query","query"),("complete_request","complete"),
                      ("read_set","eligibility"),("admit_cart","admission"),
                      ("claim","claim"),("consume","consume"),("items","lines")):
    globals()[fn29] = instrument29(globals()[fn29],label29)
