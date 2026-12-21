"""Run with python Veritas-Recovery.py on Docker Desktop (Linux containers).
Only ephemeral fixtures. No host ports, live credentials, orders or payments.
Use --check to validate Compose without starting containers.
"""
import pathlib, subprocess, sys, tempfile, uuid, json
compose = """
services:
  db:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: saleor
      POSTGRES_PASSWORD: saleor
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U saleor"]
      interval: 2s
      retries: 40
      timeout: 5s
  cache:
    image: valkey/valkey:8.1-alpine
  api:
    image: ghcr.io/saleor/saleor:3.23
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
    environment:
      SECRET_KEY: replace_me
      DEBUG: "True"
      ALLOWED_HOSTS: localhost,testserver
      DATABASE_URL: postgres://saleor:saleor@db/saleor
      CACHE_URL: redis://cache:6379/0
      CELERY_BROKER_URL: redis://cache:6379/1
      DEFAULT_CHANNEL_SLUG: default-channel
      DEFAULT_FROM_EMAIL: noreply@example.com
      OTEL_SDK_DISABLED: "true"
networks:
  default:
    internal: true
"""
probe = r'''
import json, graphene
from django.test import Client
from django.db.models import Count
from saleor.product.models import ProductVariantChannelListing as Listing
client = Client(HTTP_HOST="localhost")
def query(q, **v):
    response = client.post("/graphql/", data=json.dumps(dict(query=q, variables=v)), content_type="application/json")
    if response.status_code != 200:
        raise RuntimeError((response.status_code, response.content[:350]))
    body = response.json()
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]
def product():
    return query("query($p:ID!,$c:String!){product(id:$p,channel:$c){id isAvailable variants{id}}}",p=pid,c=slug)["product"]
def cart(vid):
    return query("mutation($v:ID!,$c:String!){checkoutCreate(input:{channel:$c,lines:[{variantId:$v,quantity:1}]}){checkout{lines{quantity variant{id}}} errors{code field message}}}",v=vid,c=slug)["checkoutCreate"]
def accepted(result, vid):
    return not result["errors"] and result["checkout"] and result["checkout"]["lines"]==[{"quantity":1,"variant":{"id":vid}}]
rows=Listing.objects.filter(price_amount__isnull=False,channel__is_active=True)
groups=rows.values("channel_id","variant__product_id").annotate(n=Count("pk")).filter(n__gte=2).order_by("channel_id","variant__product_id")
for group in groups[:100]:
    candidates=rows.filter(channel_id=group["channel_id"], variant__product_id=group["variant__product_id"]).order_by("pk")
    slug=candidates.first().channel.slug
    pid=graphene.Node.to_global_id("Product",group["variant__product_id"])
    p=product()
    if not p or not p["isAvailable"]: continue
    valid=[]
    for row in candidates:
        vid=graphene.Node.to_global_id("ProductVariant",row.variant_id)
        if accepted(cart(vid),vid): valid.append((row,vid))
        if len(valid)==2: break
    if len(valid)==2: break
else: raise RuntimeError("No two checkout-ready variants found")
row,target=valid[0]
sibling=valid[1][1]
field="is_available_for_purchase" if any(f.name=="is_available_for_purchase" for f in Listing._meta.fields) else "price_amount"
original=getattr(row,field)
blocked=False if field=="is_available_for_purchase" else None
print("VERITAS "+json.dumps(dict(channel=slug,product=pid,target=target,sibling=sibling,fixture_field=field)),flush=True)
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


if field!='is_available_for_purchase': raise RuntimeError('Unexpected Saleor schema')
def set_flag(value):
    if Listing.objects.filter(pk=row.pk).update(is_available_for_purchase=value)!=1: raise RuntimeError('fixture update failed')
def inspect_state(expected):
    p=product()
    t,s=cart(target),cart(sibling)
    if not p or not accepted(s,sibling): raise RuntimeError('control failed')
    listed=target in [v['id'] for v in p['variants']]
    if listed!=expected: raise RuntimeError('unexpected variant visibility')
    if expected:
        if not accepted(t,target): raise RuntimeError('positive control failed')
    elif t['checkout'] or [e['code'] for e in t['errors']]!=['UNAVAILABLE_VARIANT_IN_CHANNEL']:
        raise RuntimeError('negative control failed')
    return dict(listed=listed,target=t,sibling=s)
for case,events,initial,_ in cases:
    for method,decide in strategies.items():
        set_flag(initial)
        before=inspect_state(initial)
        action=decide(events,before['listed'])
        if action=='restore': set_flag(True)
        after=inspect_state(initial or action=='restore')
        print('VERITAS '+json.dumps(dict(case=case,method=method,events=events,before=before,action=action,after=after)),flush=True)
print("VERITAS_DONE",flush=True)
'''
compile(probe,"saleor-probe","exec")
name="recovery"+uuid.uuid4().hex[:12]
with tempfile.TemporaryDirectory() as d:
    path=pathlib.Path(d)/"compose.yaml"
    path.write_text(compose.replace("replace_me",uuid.uuid4().hex*2))
    cmd=["docker","compose","-p",name,"-f",str(path)]
    subprocess.run(cmd+["config","--quiet"],check=True)
    if "--check" in sys.argv: sys.exit(0)
    subprocess.run(["docker","info","--format","{{.ServerVersion}}"],check=True)
    def manage(*args,**kwargs):
        return subprocess.run(cmd+["run","--rm","-T","api","python","manage.py",*args],check=True,**kwargs)
    try:
        manage("migrate","--noinput")
        manage("populatedb","--withoutimages")
        image=subprocess.check_output(["docker","image","inspect","ghcr.io/saleor/saleor:3.23","--format","{{.Id}}"],text=True).strip()
        evidence=pathlib.Path(name+".jsonl")
        print("Evidence",evidence.resolve(),flush=True)
        with evidence.open("x",encoding="utf8") as out:
            print(json.dumps(dict(image=image,scope="seeded Saleor checkout creation only")),file=out)
            result=subprocess.run(cmd+["run","--rm","-T","api","python","manage.py","shell","-c",probe],stdout=subprocess.PIPE,text=True,encoding="utf8",errors="replace")
            lines=result.stdout.splitlines()
            records=[json.loads(line[8:]) for line in lines if line.startswith("VERITAS ")]
            for item in records: print(json.dumps(item),file=out)
            result.check_returncode()
            if "VERITAS_DONE" not in lines or len(records)!=49: raise RuntimeError("Incomplete run")
            print(json.dumps(dict(complete=True)),file=out)
        print("48 controlled trials complete. Run score.py on the JSONL file.")
    finally:
        subprocess.run(cmd+["down","--volumes","--remove-orphans"],check=True)

