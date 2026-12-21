"""Read all three cart postconditions in a single PostgreSQL snapshot."""
import os

original_observe35 = observe


def observe(cid):
    if not getattr(local13,"compact_reads",False):
        return original_observe35(cid)
    cart = token(cid)
    conn = connections["default"]
    carts,lines,orders = [conn.ops.quote_name(model._meta.db_table)
                          for model in (Checkout,CheckoutLine,Order)]
    pk = conn.ops.quote_name(Checkout._meta.pk.column)
    with conn.cursor() as cur:
        cur.execute(f"""SELECT EXISTS(SELECT 1 FROM {carts} WHERE {pk}=%s),
            ARRAY(SELECT id::text FROM {orders} WHERE checkout_token=%s ORDER BY id),
            (SELECT json_agg(json_build_array(id::text,variant_id,quantity) ORDER BY id)::text
             FROM {lines} WHERE checkout_id=%s)""",[cart,cart,cart])
        exists, persisted, raw = cur.fetchone()
    data = {}
    for lid,v,q in json.loads(raw or "[]"):
        require(v in codes and codes[v] not in data,"unknown_line")
        data[codes[v]] = [lid,q]
    local13.snapshots += 1
    return dict(cart=cid,items=data,exists=exists,orders=persisted)


class Placement:
    def __init__(self, stack, policy):
        self.policy = policy

    def group(self,index):
        n = len(self.policy.ARMS)
        self.sync = Barrier(n),Barrier(n+1),Event()
        return self.sync,dict(mode=self.policy.modes[index],coordinator=os.getpid(),
                              repeat=self.policy.repeat,reads=True)

    def request(self,index,cid,profile,initial,arm):
        sent = clock()
        calls = 0
        def count(execute,sql,params,many,context):
            nonlocal calls
            calls += 1
            return execute(sql,params,many,context)
        local13.compact_reads = self.policy.modes[index]=="compact"
        local13.snapshots = 0
        try:
            with connections["default"].execute_wrapper(count):
                result = adaptive(cid,profile,initial,*self.sync,**self.policy.options(arm,index))
            result.update(sent=sent,received=clock(),worker=os.getpid(),calls=calls,
                          snapshots=local13.snapshots)
            return result
        finally:
            local13.compact_reads = False
