"""Run after saleor6.py setup. Use saleor6.py down after auditing."""
import ast
import json
from pathlib import Path
import subprocess
import uuid

root = Path(__file__).resolve().parent
source = ast.parse((root / "Veritas-Recovery.py").read_text())
fixture = next(ast.literal_eval(n.value) for n in source.body
               if isinstance(n, ast.Assign) and n.targets[0].id == "probe")
fixture = fixture.split("# Synthetic policy")[0]

# Each concurrent request needs a private Django test client.
fixture = fixture.replace("response = client.post(", 'response = Client(HTTP_HOST="localhost").post(')
modules = {name:(root / name).read_text() for name in ("policy.py","phase10.py","phase12.py","phase13.py","phase15.py", *[f"phase{i}.py" for i in range(17,25)])}
program = f"""
import tempfile, sys
from pathlib import Path
tmp11 = tempfile.TemporaryDirectory()
root11 = Path(tmp11.name)
for file, code in {modules!r}.items():
    (root11/file).write_text(code)
sys.path.insert(0, str(root11))
"""
program += fixture + "\n" + (root/"probe11.py").read_text().split("def execute(")[0]
program += (root/"probe13.py").read_text().split("def checkout_worker(")[0]
program += (root/"probe15.py").read_text().split("def test(")[0]
from audit18 import extract
samples = [[(h.listing,h.seconds) for h in extract(role)] for role in ("train","validation")]
program += f"from phase24 import Advisor\nsamples24 = {samples!r}\n"
trial_code = (root/"probe16.py").read_text().split("def run16():")[0]
assert trial_code.count('deadline = first["end"]+window_ns') == 1
program += trial_code.replace(
    'deadline = first["end"]+window_ns', 'deadline = published.deadline')
program += (root/"probe24.py").read_text()
compile(program, "phase24", "exec")
image = subprocess.check_output(["docker","image","inspect","ghcr.io/saleor/saleor:3.23",
                                 "--format","{{.Id}}"],text=True).strip()
cmd = ["docker","compose","-f",str(root/".phase6.yaml"),"run","--pull","never","--rm","-T",
       "api","python","manage.py","shell","-c","exec(__import__('sys').stdin.read())"]
result = subprocess.run(cmd,input=program,text=True,stdout=subprocess.PIPE)
records = [json.loads(line[8:]) for line in result.stdout.splitlines() if line.startswith("VERITAS ")]
if result.returncode or not records or records[-1] != {"complete":True}:
    print("Last record", str(records[-1:])[:600])
    raise RuntimeError("Incomplete integration run")
output = root / ("saleor24-" + uuid.uuid4().hex[:10] + ".jsonl")
with output.open("x", encoding="utf8") as f:
    for item in [dict(image=image), *records]:
        print(json.dumps(item),file=f)
print(output)

