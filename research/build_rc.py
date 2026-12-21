"""Build a local-only release from an explicit inventory, then test its extracted bytes."""
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from verify_rc import VERSION, ROOT, MANIFEST, digest, require, run, inventory


def build():
    require(__debug__, "Assertions required")
    names=(ROOT/"rc-files.txt").read_text().splitlines()
    require(names==sorted(set(names)) and MANIFEST not in names,"Invalid inventory")
    for name in names:
        path=ROOT/name
        require(path.name==name and path.parent==ROOT and not path.is_symlink()
                and path.is_file() and not name.startswith(".")
                and path.suffix in {".py",".json",".jsonl",".md",".txt",".prom",".patch"},
                f"Invalid release entry {name}")
    stem=f"veritas-{VERSION}"
    dest=ROOT/"release"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        stage=Path(tmp)
        archive=stage/(stem+".zip")
        data=dict(version=VERSION,sha256={name:digest(ROOT/name) for name in names})
        manifest=(json.dumps(data,indent=2)+"\n").encode("utf-8")
        with ZipFile(archive,"w",compression=ZIP_STORED) as z:
            for name in names+[MANIFEST]:
                info=ZipInfo(f"{stem}/{name}")
                info.create_system=3
                info.external_attr=0o100644 << 16
                z.writestr(info,manifest if name==MANIFEST else (ROOT/name).read_bytes())
        with ZipFile(archive) as z:
            require(z.testzip() is None,"Corrupt archive")
            z.extractall(stage)
        extracted=stage/stem
        inventory(extracted)
        report=json.loads(run(extracted,"verify_rc.py"))
        # A modified artifact must fail even if its JSON still parses.
        with (extracted/"phase39-report.json").open("ab") as out:
            out.write(b" ")
        try:
            inventory(extracted)
        except ValueError as exc:
            require("Content changed in phase39-report.json" in str(exc),"Wrong failure")
        else:
            raise RuntimeError("Tampered report was accepted")
        report.update(archive=archive.name,sha256=digest(archive),tamper_check="passed")
        validation=stage/(stem+".validation.json")
        validation.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        checksum=stage/(stem+".sha256")
        checksum.write_text(report["sha256"]+"  "+archive.name+"\n",encoding="ascii")
        for artifact in (archive,checksum,validation):
            os.replace(artifact,dest/artifact.name)
        (ROOT/MANIFEST).write_bytes(manifest)
        print(json.dumps(report,indent=2))


if __name__=="__main__":
    build()
