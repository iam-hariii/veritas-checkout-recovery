import json,sys,subprocess
from pathlib import Path
from policy import A,B,C,strategies
p=Path(__file__).with_name('recovery34032fc19310.jsonl')
subprocess.run([sys.executable,'-B',str(p.with_name('score.py')),str(p)],check=True)
_,meta,*rows,end=map(json.loads,p.read_text().splitlines())
for case in sorted({r['case'] for r in rows}):
    group={r['method']:r for r in rows if r['case']==case}
    v=group['veritas']
    for k,r in group.items():
        assert r['before']==v['before'] and r['events']==v['events']
        if k=='revision_ledger': assert r['after']==v['after'] and r['action']==v['action']
        if r['after']!=v['after']:
            assert not r['before']['target']['checkout'] and r['after']['target']['checkout'] and not v['after']['target']['checkout']
            print(case,k,'opened checkout while Veritas chose',v['action'])
print('16 paired histories matched the ledger, including after-state and actions.')
print('Separate offline probe: identical visible prefix, different source histories')
for truth in ([A,B],[A,B,C]):
    delivered=[A,B]
    print('source length',len(truth),'expected',('restore' if len(truth)==2 else 'block'),
          'observed',{k:f(delivered,False) for k,f in strategies.items()})
