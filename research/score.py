import json,sys
from pathlib import Path
from policy import cases,strategies
live=len(sys.argv)>1
if live:
    image,meta,*rows,end=map(json.loads,Path(sys.argv[1]).read_text().splitlines())
    if end!={'complete':True} or len(rows)!=48: raise ValueError('Incomplete evidence')
    def checkout(state,key):
        r=state[key]
        if r['checkout'] is None and [e['code'] for e in r['errors']]==['UNAVAILABLE_VARIANT_IN_CHANNEL']: return False
        if r['errors'] or r['checkout']['lines']!=[{'quantity':1,'variant':{'id':meta[key]}}]: raise ValueError('Invalid checkout')
        return True
else:
    rows=[dict(case=c,method=m,action=f(e,v)) for c,e,v,_ in cases for m,f in strategies.items()]
print('Saleor fixture replay' if live else 'Synthetic decision replay only')
for method in strategies:
    correct=unsafe=missed=0
    for c,e,v,label in cases:
        r,=[x for x in rows if x['case']==c and x['method']==method]
        a=r['action']
        if live:
            if r['events']!=list(map(list,e)) or checkout(r['before'],'target')!=v: raise ValueError(c)
            if not all(checkout(r[i],'sibling') for i in ('before','after')): raise ValueError(c)
            restored=not v and checkout(r['after'],'target')
            if checkout(r['after'],'target')!=(label in ('restore','noop')): print('checkout mismatch',method,c)
        else: restored=a=='restore'
        correct+=a==label
        unsafe+=restored and label in ('review','block')
        missed+=label=='restore' and not restored
        if a!=label: print(c,'expected',label,'got',a)
    print(method,correct,'/ 16 correct,',unsafe,'unsupported restores,',missed,'missed restores')

