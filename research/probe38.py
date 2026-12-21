"""Only for this single-shop fixture. Retain sessions, never cart or gate data."""
from phase38 import reusable
import sys


def clean38(db):
    now = clock()
    last = getattr(local13,"last38",None)
    return db.connection is not None and reusable(
        autocommit=db.get_autocommit(),atomic=db.in_atomic_block,rollback=db.needs_rollback,
        errors=db.errors_occurred,pending=bool(db.run_on_commit),
        age_ns=now-getattr(local13,"opened38",0),
        idle_ns=now-last if experiment_module.idle and last is not None else None)


class Lease:
    def __init__(self,reuse):
        self.reuse = reuse
        self.trace = dict(start=clock())

    def check(self,cid,profile,ready):
        db = connections["default"]
        trace = self.trace
        if not self.reuse or not clean38(db):
            connections.close_all()
        trace["reused"] = db.connection is not None
        if trace["reused"]:
            # Validate the existing transport before touching the cart.
            if not db.is_usable():
                connections.close_all()
                trace["reused"] = False
        if not trace["reused"]:
            local13.opened38 = clock()
            local13.last38 = local13.opened38
        pid = configure()
        trace.update(opened=local13.opened38,configured=clock())
        calls = 0
        def count(execute,sql,params,many,context):
            nonlocal calls
            calls += 1
            return execute(sql,params,many,context)
        local13.compact_reads = self.reuse
        local13.narrow_initial = self.reuse
        local13.snapshots = 0
        try:
            with db.execute_wrapper(count):
                initial = observe(cid)
                trace.update(observed=clock(),snapshot_calls=calls)
                ready.wait(120)
                trace["ready"] = clock()
                first = attempt(cid,profile)
                trace.update(returned=clock(),calls=calls,snapshots=local13.snapshots)
        finally:
            local13.narrow_initial = False
            local13.compact_reads = False
        return pid,initial,first

    def finish(self):
        failed = sys.exc_info()[0] is not None
        db = connections["default"]
        local13.last38 = self.trace["last"] = clock()
        keep = self.reuse and not failed and clean38(db)
        for connection in connections.all():
            if connection is not db or not keep:
                connection.close()
        self.trace["kept"] = keep


class Placement:
    def __init__(self,stack,policy):
        self.policy = policy
        # Isolate modes. No connection is opened until its first timed request.
        self.workers = {}
        for mode in ("cold","reuse"):
            for arm in policy.ARMS:
                pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
                self.workers[mode,arm] = pool
                stack.callback(self.close,pool)

    @staticmethod
    def close(pool):
        pool.submit(connections.close_all).result(timeout=60)

    def group(self,index):
        n = len(self.policy.ARMS)
        self.sync = Barrier(n),Barrier(n+1),Event()
        return self.sync,dict(mode=self.policy.modes[index],repeat=self.policy.repeat,idle=self.policy.idle)

    def submit(self,index,arm,cid,profile,initial,scenario,held):
        mode = self.policy.modes[index]
        return self.workers[mode,arm].submit(self.run,index,arm,cid,profile,initial,
                                             scenario,held,mode,clock())

    def run(self,index,arm,cid,profile,initial,scenario,held,mode,sent):
        lease = Lease(mode=="reuse")
        if arm in ("retry","split"):
            t = trial(arm,cid,profile,scenario,held,*self.sync,lease=lease)
        else:
            t = adaptive(cid,profile,initial,*self.sync,lease=lease,
                         **self.policy.options(arm,index))
        t.update(sent=sent,received=clock(),initial_check=lease.trace)
        return t
