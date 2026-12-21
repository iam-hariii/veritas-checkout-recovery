# Synthetic policy traces. Each tuple is (source sequence, restriction, revision, operation).
# Scope is one channel and variant. A release applies to exactly one restriction revision.
A=(1,'docs',1,'block')
B=(2,'docs',1,'release')
C=(3,'docs',2,'block')
D=(4,'docs',1,'release')
E=(2,'safety',1,'block')
F=(3,'docs',1,'release')
G=(4,'safety',1,'release')
cases=[
 ('approved drift',[A,B],False,'restore'),
 ('new revision',[A,B,C],False,'block'),
 ('stale release',[A,B,C,D],False,'block'),
 ('duplicate release',[A,B,B],True,'noop'),
 ('missing original',[B],False,'review'),
 ('two restrictions',[A,E,F],False,'block'),
 ('both cleared',[A,E,F,G],False,'restore'),
 ('out of order',[B,A],False,'restore'),
 ('sequence gap',[A,F],False,'review'),
 ('conflicting sequence',[A,B,E],False,'review'),
 ('new approval',[A,B,C,(4,'docs',2,'release')],False,'restore'),
 ('already restored',[A,B],True,'noop'),
 ('orphan revision',[A,(2,'docs',2,'release')],False,'review'),
 ('duplicate block',[A,A,B],False,'restore'),
 ('still blocked',[A],False,'block'),
 ('no history',[],False,'review')]
def normalize(events):
    unique=sorted(set(events))
    if not unique or [e[0] for e in unique]!=list(range(1,len(unique)+1)):
        return None
    return unique
def outcome(open_hold,visible):
    return 'block' if open_hold else ('noop' if visible else 'restore')
def ledger(events,visible):
    rows=normalize(events)
    if not rows: return 'review'
    issued=set()
    pending=set()
    for _,key,rev,op in rows:
        pair=(key,rev)
        if op=='block':
            issued.add(pair)
            pending.add(pair)
        elif op=='release' and pair in issued:
            pending.discard(pair)
        else: return 'review'
    return outcome(bool(pending),visible)
def veritas(events,visible):
    rows=normalize(events)
    if not rows: return 'review'
    history={}
    for seq,key,rev,op in rows:
        trail=history.setdefault((key,rev),[])
        if op not in ('block','release') or (not trail and op=='release'): return 'review'
        trail.append((seq,op))
    return outcome(any(t[-1][1]=='block' for t in history.values()),visible)
def latest(events,visible):
    rows=normalize(events)
    if not rows: return 'review'
    state={}
    for _,key,rev,op in rows:
        if op=='release' and key not in state: return 'review'
        state[key]=op
    return outcome('block' in state.values(),visible)
strategies={'latest_per_reason':latest,'revision_ledger':ledger,'veritas':veritas}

