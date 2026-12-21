"""Use setup, run, down in order. Only the unique disposable compose project is removed."""
import ast
import json
import pathlib
import subprocess
import sys
import uuid

root = pathlib.Path(__file__).resolve().parent
source = ast.parse((root / "Veritas-Recovery.py").read_text())
values = {n.targets[0].id: ast.literal_eval(n.value) for n in source.body
          if isinstance(n, ast.Assign) and n.targets[0].id in ("compose", "probe")}
fixture = values["probe"].split("# Synthetic policy")[0]
fixture += "def set_flag" + values["probe"].split("def set_flag")[1].split("for case,events")[0]
state = root / ".phase6.yaml"
operation, = sys.argv[1:]
if operation == "setup":
    with state.open("x") as f:
        f.write("name: veritas6" + uuid.uuid4().hex[:12] + "\n")
        f.write(values["compose"].replace("replace_me", uuid.uuid4().hex*2))
cmd = ["docker", "compose", "-f", str(state)]
def manage(*args, **kwargs):
    return subprocess.run(cmd + ["run", "--pull", "never", "--rm", "-T", "api",
                                 "python", "manage.py", *args], check=True, **kwargs)

if operation == "setup":
    manage("migrate", "--noinput")
    manage("populatedb", "--withoutimages")
elif operation == "down":
    subprocess.run(cmd + ["down", "--volumes"], check=True)
    state.unlink()
elif operation in ("run", "run7", "run8"):
    program = fixture + "\nimport types, sys\n"
    for module in ("policy", "phase5", "phase6"):
        code = (root / (module+".py")).read_text()
        program += f"mod = sys.modules[{module!r}] = types.ModuleType({module!r})\n"
        program += f"exec({code!r}, mod.__dict__)\n"
    program += "from phase6 import schedules, recover\nfrom policy import A, B\n"
    probe = (root / "probe6.py").read_text()
    if operation == "run8":
        base, marker, _ = probe.partition("for name, schedule in schedules()")
        if not marker:
            raise RuntimeError("Missing Phase 6 store")
        program += base + (root / "probe8.py").read_text()
    elif operation == "run7":
        base, marker, _ = probe.partition("for name, schedule in schedules()")
        if not marker:
            raise RuntimeError("Missing Phase 6 store")
        program += base + (root / "native7.py").read_text() + "\n"
        # Exercise the proposed test body using the seeded variant without pytest.
        draft = ast.parse((root / "test_variant_availability_contention.py.txt").read_text())
        draft.body = [node for node in draft.body if not (
            isinstance(node, ast.Import) and node.names[0].name == "pytest")]
        draft.body[-1].decorator_list = []
        program += ast.unparse(draft) + "\n"
        program += "for flag in (True, False):\n    set_flag(True)\n    test_availability_decision_uses_committed_listing(row.variant, row.channel, flag)\n"
        program += (root / "probe7.py").read_text()
    else:
        program += probe
    compile(program, "probe6", "exec")
    image = subprocess.check_output(["docker","image","inspect","ghcr.io/saleor/saleor:3.23",
                                     "--format","{{.Id}}"],text=True).strip()
    result = manage("shell", "-c", "exec(__import__('sys').stdin.read())",
                    input=program, stdout=subprocess.PIPE, text=True)
    records = [json.loads(line[8:]) for line in result.stdout.splitlines() if line.startswith("VERITAS ")]
    if not records or records[-1] != {"complete":True}:
        raise RuntimeError("Incomplete probe")
    prefix = {"run":"saleor6-", "run7":"saleor7-", "run8":"saleor8-"}[operation]
    evidence = root / (prefix + uuid.uuid4().hex[:10] + ".jsonl")
    with evidence.open("x") as f:
        for record in [dict(image=image), *records]:
            print(json.dumps(record), file=f)
    print(evidence)
else:
    raise ValueError(operation)
