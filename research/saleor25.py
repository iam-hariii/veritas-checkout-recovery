"""Run after saleor6.py setup. Use saleor6.py down after auditing."""
import ast
import json
from pathlib import Path
import subprocess
import uuid
import sys

root = Path(__file__).resolve().parent
paired = sys.argv[1:] == ["28","--paired"]
pilot = sys.argv[1:] == ["29","--pilot"]
confirm = sys.argv[1:] in (["29","--confirm"],["37","--confirm"])
compact = sys.argv[1:] in (["35","--reads"],["35","--reads","--repeat"])
idle = sys.argv[1:] in (["38","--idle"],["38","--idle","--repeat"])
repeat = sys.argv[1:] in (["39","--repeat"],["38","--idle","--repeat"],["38","--repeat"],["37","--repeat"],["36","--repeat"],["35","--repeat"],["35","--reads","--repeat"])
phase = sys.argv[1] if len(sys.argv)==2 or paired or pilot or confirm or repeat or compact or idle else "25"
if sys.argv[1:] and phase not in ("26","27","28","29","30","31","32","35","36","37","38","39"):
    raise SystemExit("Expected 26, 27, 28 [--paired] or 29 [--pilot | --confirm], 30, 31, 32, 35 [--reads] [--repeat], 36 [--repeat] 37 [--repeat | --confirm] 38 [--idle] [--repeat] or 39 [--repeat]")
source = ast.parse((root / "Veritas-Recovery.py").read_text())
fixture = next(ast.literal_eval(n.value) for n in source.body
               if isinstance(n, ast.Assign) and n.targets[0].id == "probe")
fixture = fixture.split("# Synthetic policy")[0]

# Exclude cached fixture discounts before making the two test variants free.
fixture = fixture.replace('groups=rows.values', """
from django.db.models import F
from django.db.models.expressions import RawSQL
rows = rows.filter(price_amount__gt=0, discounted_price_amount=F("price_amount")).exclude(
    pk__in=RawSQL("SELECT variant_channel_listing_id FROM product_variantchannellistingpromotionrule", []))
groups=rows.values""")
assert "variant_channel_listing_id" in fixture
# Each concurrent request needs a private Django test client.
fixture = fixture.replace("response = client.post(", 'response = Client(HTTP_HOST="localhost").post(')
modules = {name:(root / name).read_text() for name in ("policy.py","phase10.py","phase12.py","phase13.py","phase15.py", "phase25.py")}
module = "30" if phase=="32" else phase
if module != "25":
    modules[f"phase{module}.py"] = (root/f"phase{module}.py").read_text()
if phase == "28":
    from calibrate28 import calibrate
    calibration = calibrate()
    modules["phase27.py"] = (root/"phase27.py").read_text()
if phase=="37":
    modules["phase36.py"] = (root/"phase36.py").read_text()
if phase in ("36","37","38"):
    modules["phase35.py"] = (root/"phase35.py").read_text()
if phase in ("29","30","32","35","36","37","38"):
    modules["phase27.py"] = (root/"phase27.py").read_text()
program = f"""
import tempfile, sys
from pathlib import Path
tmp11 = tempfile.TemporaryDirectory()
root11 = Path(tmp11.name)
for file, code in {modules!r}.items():
    (root11/file).write_text(code)
sys.path.insert(0, str(root11))
"""
free_cart = (root/"probe11.py").read_text().split("def execute(")[0]
free_cart = free_cart.replace('update(price_amount=Decimal("0"))',
                              'update(price_amount=Decimal("0"),discounted_price_amount=Decimal("0"))')
assert "discounted_price_amount" in free_cart
program += fixture + "\n" + free_cart
program += (root/"probe13.py").read_text().split("def checkout_worker(")[0]
program += (root/"probe15.py").read_text().split("def test(")[0]
trial_code = (root/"probe16.py").read_text().split("def run16():")[0]
assert trial_code.count('deadline = first["end"]+window_ns') == 1
program += trial_code.replace(
    'deadline = first["end"]+window_ns', 'deadline = published.deadline')
if module not in ("25","31"):
    program += f"\nimport phase{module} as experiment_module\n"
if module == "30":
    program += f"experiment_module = experiment_module.Policy(scale={phase=='32'})\n"
if phase == "28":
    cls = "PairedPolicy" if paired else "Policy"
    program += f"experiment_module = experiment_module.{cls}({calibration!r})\n"
if phase == "29":
    program += f"experiment_module = experiment_module.Policy(pilot={pilot},confirm={confirm})\n"
    program += (root/"probe29.py").read_text()+"\n"
if phase in ("36","37"):
    program += f"experiment_module = experiment_module.Policy(repeat={repeat})\n"
    program += (root/"probe36.py").read_text()+"\n"
if phase == "37":
    program += f"experiment_module.natural = {repeat or confirm}\n"
    program += (root/"probe37.py").read_text()+"\n"
if phase == "38":
    program += f"experiment_module = experiment_module.Policy(repeat={repeat})\n"
    program += f"experiment_module.idle = {idle}\n"
    program += (root/"reads35.py").read_text().split("class Placement:")[0]
    program += (root/"probe38.py").read_text()+"\n"
if phase == "35":
    cls = "ReadPolicy" if compact else "Policy"
    program += f"experiment_module = experiment_module.{cls}(repeat={repeat})\n"
    program += (root/("reads35.py" if compact else "probe35.py")).read_text()+"\n"
if phase == "39":
    program += f"repeat39={repeat}\n" + (root/"probe39.py").read_text()
else:
    program += (root/("probe31.py" if phase=="31" else "probe25.py")).read_text()
compile(program, "phase"+phase, "exec")
image = subprocess.check_output(["docker","image","inspect","ghcr.io/saleor/saleor:3.23",
                                 "--format","{{.Id}}"],text=True).strip()
cmd = ["docker","compose","-f",str(root/".phase6.yaml"),"run","--pull","never","--rm","-T",
       "api","python","manage.py","shell","-c","exec(__import__('sys').stdin.read())"]
result = subprocess.run(cmd,input=program,text=True,stdout=subprocess.PIPE)
records = [json.loads(line[8:]) for line in result.stdout.splitlines() if line.startswith("VERITAS ")]
if result.returncode or not records or records[-1] != {"complete":True}:
    print("Last record", str(records[-1:])[:600])
    raise RuntimeError("Incomplete integration run")
prefix = "repeat" if repeat else "confirm" if confirm else "pilot" if pilot else "paired" if paired else "verified"
if idle:
    prefix = "idle-" + prefix
if compact:
    prefix = "reads-" + prefix
output = root / (f"saleor{phase}-{prefix}-" + uuid.uuid4().hex[:10] + ".jsonl")
with output.open("x", encoding="utf8") as f:
    for item in [dict(image=image), *records]:
        print(json.dumps(item),file=f)
print(output)

