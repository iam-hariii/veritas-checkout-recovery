"""Inside Saleor's disposable Django shell. No cached eligibility or order data."""
from phase36 import JOINED
from time import thread_time_ns
import os

query36 = query
complete36 = complete_request


def trace36(stage, fn, *args, **kwargs):
    trace = getattr(local13,"trace36",None)
    if trace is None:
        return fn(*args,**kwargs)
    record = dict(stage=stage,start=clock(),calls=0,sql=0)
    def count(execute,sql,params,many,context):
        t = clock()
        try:
            return execute(sql,params,many,context)
        finally:
            record["sql"] += clock()-t
            record["calls"] += 1
    cpu = thread_time_ns()
    with connections["default"].execute_wrapper(count):
        result = fn(*args,**kwargs)
    record.update(cpu=thread_time_ns()-cpu,end=clock())
    trace.append(record)
    return result


def query(q,**kwargs):
    stage = {JOINED:"joined",split_q:"create",delete_q:"remove"}.get(q,"unexpected")
    return trace36(stage,query36,q,**kwargs)


def complete_request(cid):
    return trace36("complete",complete36,cid)


def finish36(child,source,line_id):
    require(connections["default"].in_atomic_block and child!=source,"invalid_split")
    data = query(JOINED,child=child,source=source,
                 line=graphene.Node.to_global_id("CheckoutLine",line_id))
    return data["checkoutComplete"],data["checkoutLinesDelete"]


class Placement:
    def __init__(self,stack,policy):
        self.policy = policy

    def preflight(self):
        # Removing the wrong fixture line must undo even a successful first field.
        cid = seed("AB")
        before = observe(cid)
        terms = dict(cart=cid,channel=slug,lines=before["items"],selected="B",amount=0,
                     currency=row.channel.currency_code,versions=read_set([guards["B"].key]))
        ticket = approve(buyer,terms,confirmed=True)
        evidence = {}
        def invalid_line(child,source,line_id):
            return finish36(child,source,before["items"]["A"][0])
        try:
            purchase(cid,ticket,buyer,None,evidence,finish_pair=invalid_line)
        except Refused as exc:
            assert str(exc)=="remainder_changed"
        else:
            raise AssertionError("Wrong remainder accepted")
        assert evidence["native"]["order"] and not evidence["remove_errors"]
        child = observe(evidence["checkout"])
        with connections["default"].cursor() as cur:
            cur.execute("SELECT status,order_id FROM veritas15_consent WHERE id=%s",[ticket])
            consent = cur.fetchone()
        assert consent==("ready",None) and withdraw(ticket)
        after = observe(cid)
        assert after==before and not child["orders"] and not child["exists"]
        return dict(rollback=dict(before=before,after=after,child=child,consent=consent,
                                  native=evidence["native"],errors=evidence["remove_errors"]))

    def group(self,index):
        n = len(self.policy.ARMS)
        self.sync = Barrier(n),Barrier(n+1),Event()
        return self.sync,dict(mode=self.policy.modes[index],coordinator=os.getpid(),
                              repeat=self.policy.repeat)

    def request(self,index,cid,profile,initial,arm):
        sent = clock()
        local13.trace36 = []
        try:
            fn = finish36 if self.policy.modes[index] in ("joined","tuned") else None
            result = adaptive(cid,profile,initial,*self.sync,finish_pair=fn,
                              **self.policy.options(arm,index))
            result.update(sent=sent,received=clock(),worker=os.getpid(),trace=local13.trace36)
            return result
        finally:
            local13.trace36 = None
