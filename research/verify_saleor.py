import json,hashlib,pathlib
root=pathlib.Path(__file__).parent
raw=(root/'veritasa5db8699e6e5.jsonl').read_bytes()
image,meta,*rows,end=map(json.loads,raw.splitlines())
def check(test):
    if not test: raise ValueError("unexpected evidence")
check(end=={'complete':True} and meta['target']!=meta['sibling'])
expected=dict(baseline=True,restricted=False,approval_recorded_only=False,restored=True,restricted_again=False)
check([r['stage'] for r in rows]==list(expected))
def cart(r,key):
    c=r[key]
    if c['checkout'] is None:
        check([e['code'] for e in c['errors']]==['UNAVAILABLE_VARIANT_IN_CHANNEL'])
        return False
    check(c['errors']==[] and c['checkout']['lines']==[dict(quantity=1,variant=dict(id=meta[key]))])
    return True
print('Evidence SHA256',hashlib.sha256(raw).hexdigest())
print('stage,product_available,target_listed,target_checkout,sibling_checkout')
a=b=0
for r in rows:
    p=r['product']
    check(p['id']==meta['product'])
    listed=meta['target'] in [v['id'] for v in p['variants']]
    t,s=cart(r,'target'),cart(r,'sibling')
    check(s and t==expected[r['stage']])
    a+=p['isAvailable']==t
    b+=listed==t
    print(r['stage'],p['isAvailable'],listed,t,s,sep=',')
print('Agreement with target checkout across five sequential observations: product',a,'variant membership',b)
