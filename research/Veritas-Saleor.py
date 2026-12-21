"""Run with python Veritas-Saleor.py on Docker Desktop (Linux containers).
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
for stage,enabled in [("baseline",True),("restricted",False),("approval_recorded_only",False),("restored",True),("restricted_again",False)]:
    if stage not in ("baseline","approval_recorded_only"):
        if Listing.objects.filter(pk=row.pk).update(**{field:original if enabled else blocked})!=1: raise RuntimeError("Missing row")
    p=product()
    t=cart(target)
    s=cart(sibling)
    print("VERITAS "+json.dumps(dict(stage=stage,product=p,target=t,sibling=s)),flush=True)
    if not p or not p["isAvailable"] or not accepted(s,sibling): raise RuntimeError("Sibling control failed")
    if enabled:
        if not accepted(t,target): raise RuntimeError("Target failed positive control")
    elif t["checkout"] or not t["errors"] or not any(e["code"] == "UNAVAILABLE_VARIANT_IN_CHANNEL" for e in t["errors"]):
        raise RuntimeError("Unexpected target result. Inspect raw evidence.")
print("VERITAS_DONE",flush=True)
'''
compile(probe,"saleor-probe","exec")
name="veritas"+uuid.uuid4().hex[:12]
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
            if "VERITAS_DONE" not in lines or len(records)!=6: raise RuntimeError("Incomplete run")
            print(json.dumps(dict(complete=True)),file=out)
        print("Five checkpoint assertions passed.")
    finally:
        subprocess.run(cmd+["down","--volumes","--remove-orphans"],check=True)

