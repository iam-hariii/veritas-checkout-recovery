"""Offline checks for the fixed Veritas research candidate. No Docker or network."""
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

VERSION = "1.0.0-rc.1"
ROOT = Path(__file__).resolve().parent
MANIFEST = "RELEASE-MANIFEST.json"
CHECKS = (
    ("audit_recovery.py",), ("verify_saleor.py",), ("audit6.py",),
    ("audit6.py","saleor6-3fc0af42af.jsonl"),
    ("audit7.py","saleor7-d367bd2ab8.jsonl"),
    ("audit8.py","saleor8-287712b268.jsonl"),
    ("audit11.py","saleor11-aaa76c4cb5.jsonl"),
    ("audit11.py","saleor11-3bd8c6a039.jsonl"),
    ("summary39.py",),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    manifest=json.loads((root/MANIFEST).read_text(encoding="utf-8"))
    require(manifest["version"]==VERSION,"Unexpected candidate")
    files=manifest["sha256"]
    require(set(files)==set((root/"rc-files.txt").read_text().splitlines()),"Inventory mismatch")
    for name,expected in files.items():
        p=root/name
        require(p.parent==root and p.name==name and not p.is_symlink() and p.is_file(),
                f"Missing or invalid entry {name}")
        require(digest(p)==expected,f"Content changed in {name}")
    return files


def run(root,*args):
    result=subprocess.run([sys.executable,"-E","-s","-B",*args],cwd=root,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          text=True,errors="replace",timeout=600)
    if result.returncode:
        print(result.stdout[-4000:],file=sys.stderr)
        raise RuntimeError(f"Failed check {args}")
    return result.stdout


def verify(root=ROOT):
    require(__debug__,"Use Python with assertions enabled")
    files=inventory(root)
    # Some historical auditors write reports. Keep the candidate inputs intact.
    with tempfile.TemporaryDirectory(prefix="replay-",dir=root) as tmp:
        work=Path(tmp)
        for name in files:
            shutil.copyfile(root/name,work/name)
        for args in CHECKS:
            run(work,*args)
        outcomes=json.loads((work/"phase39-report.json").read_text())
        require(outcomes==json.loads((root/"phase39-report.json").read_text()),"Outcome drift")
        require(outcomes["lost_orders"]==0 and outcomes["additional_orders"]==6,"Order regression")
        for field in ("unsafe_restores","restricted_commits","duplicate_orders"):
            require(outcomes["verification"][field]==0,field)
        readiness=json.loads((work/"phase33-report.json").read_text())
        require(readiness["local_safety_replay_passed"] is True and
                readiness["production_ready"] is False,"Readiness mismatch")
        output=run(work,"-m","unittest","discover","-p","test_phase*.py")
        match=re.search(r"^Ran (\d+) tests? in ",output,re.M)
        require(match and int(match[1])==221 and re.search(r"^OK$",output,re.M),
                "Unexpected test count or skipped checks")
    inventory(root)
    return dict(version=VERSION,scope="offline research replay",python=platform.python_version(),
                files_checked=len(files),phase_tests=int(match[1]),additional_checks=len(CHECKS),
                phase39=outcomes["verification"],additional_orders=outcomes["additional_orders"],
                lost_orders=outcomes["lost_orders"],production_ready=False)


if __name__=="__main__":
    print(json.dumps(verify(),indent=2))
