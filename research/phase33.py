"""Replay local validation evidence. Never authorize a deployment or a restore."""
import json
from pathlib import Path
import subprocess
import sys

import audit30
import audit31
import phase32

ROOT = Path(__file__).resolve().parent
ENV = ROOT / "phase33-environment.json"
REPORT = ROOT / "phase33-report.json"
METRICS = ROOT / "phase33.prom"


def inspect_config(config):
    services = config["services"]
    api = services["api"]
    env = api["environment"]
    return {
        "debug_disabled": str(env.get("DEBUG")).lower() in {"false","0"},
        "no_host_exposure": all(not s.get("ports") and s.get("network_mode") != "host"
                                for s in services.values()),
        "no_privileged_containers": all(not s.get("privileged") for s in services.values()),
        "api_secret_not_in_environment": "SECRET_KEY" not in env,
        "images_pinned_by_digest": all("@sha256:" in s.get("image","") for s in services.values()),
        "api_explicit_nonroot": api.get("user","").split(":")[0] not in {"","root","0"},
    }


def capture():
    config = subprocess.check_output(
        ["docker","compose","-f",str(ROOT/".phase6.yaml"),"config","--format","json"],
        stderr=subprocess.DEVNULL)
    flags = inspect_config(json.loads(config))
    ENV.write_text(json.dumps(flags,indent=2)+"\n",encoding="utf8")
    print(flags)


def evaluate(small, fault, large, pressure, flags):
    if not __debug__:
        raise RuntimeError("Evidence replay requires assertions")
    keys = inspect_config({"services":{"api":{"environment":{}}}})
    assert flags.keys()==keys.keys() and all(type(x) is bool for x in flags.values())
    assert small[0]==fault[0]==large[0]
    recovery = audit31.audit(fault)
    stress = phase32.audit(pressure)
    report = dict(scope="local zero-total Saleor fixture", environment=flags,
                  recovery=recovery, queue=stress, workloads={},
                  production_ready=False, blockers=[
        "No authenticated storefront or proof all order paths enforce the fence",
        "Paid checkout and external side effects untested",
        "No cross-replica admission bound or production capacity evidence",
        "No live alert delivery or deployment rollback rehearsal",
    ] + [name for name,passed in flags.items() if not passed])
    for phase, raw in [(30,small),(32,large)]:
        result = audit30.audit(raw,scale=phase==32)
        assert result["unsafe_restores"]==result["restricted_commits"]==0
        fields = ("orders","existing_carts","retained","receipts","openings",
                  "unsafe_restores","restricted_commits","concurrent_groups")
        summary = {key:result[key] for key in fields}
        for mode in ("control","limited"):
            cohort = result["comparison"][mode]
            summary[mode] = {k:cohort[k] for k in ("carts","orders","peak","abandoned",
                "on_time","in_flight_at_limit","queue_timeouts","median_execution_s")}
            summary[mode]["on_time_half_value"] = cohort["on_time_value"]["5000"]
        report["workloads"][str(phase)] = summary
    report["local_safety_replay_passed"] = True
    return report


def metrics(report):
    lines = ["veritas_replay_valid 1","veritas_production_ready 0"]
    for phase in ("30","32"):
        group = report["workloads"][phase]
        for key in ("orders","retained","unsafe_restores","restricted_commits","openings"):
            lines.append(f'veritas_fixture_{key}{{phase="{phase}"}} {int(group[key])}')
        for mode in ("control","limited"):
            for key in ("carts","on_time","abandoned","in_flight_at_limit","peak","queue_timeouts"):
                value = group[mode][key]
                lines.append(f'veritas_timed_{key}{{phase="{phase}",mode="{mode}"}} {int(value)}')
    for key in ("duplicate_orders","unauthorized_lookups_denied","invalid_lookups_denied",
                "recovered_orders","unsafe_restores","restricted_commits"):
        lines.append(f'veritas_recovery_{key} {int(report["recovery"][key])}')
    for workers,run in zip((16,64),report["queue"],strict=True):
        for state in ("admitted","expired","busy"):
            lines.append(f'veritas_simulated_{state}{{workers="{workers}"}} {int(run["outcomes"][state])}')
    return "\n".join(lines)+"\n"


def publish(paths):
    METRICS.write_text("veritas_replay_valid 0\nveritas_production_ready 0\n",encoding="ascii")
    REPORT.write_text('{"local_safety_replay_passed":false,"production_ready":false}\n',encoding="ascii")
    a,b,c,q = paths
    report = evaluate(*(audit30.load(Path(p)) for p in (a,b,c)),
                      json.loads(Path(q).read_text()),json.loads(ENV.read_text()))
    text = metrics(report)
    REPORT.write_text(json.dumps(report,indent=2)+"\n",encoding="ascii")
    METRICS.write_text(text,encoding="ascii")


if __name__=="__main__":
    if sys.argv[1:]==["--capture"]:
        capture()
    else:
        publish(sys.argv[1:])
