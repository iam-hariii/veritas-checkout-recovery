import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import phase33 as release


class ReadinessTests(unittest.TestCase):
    def test_redaction(self):
        config={"services":{"api":{"environment":{"DEBUG":"true","SECRET_KEY":"sensitive"},
                                   "ports":[{"published":8000}], "privileged":True}}}
        flags=release.inspect_config(config)
        self.assertFalse(any(flags.values()))
        self.assertNotIn("sensitive",json.dumps(flags))

    def test_invalid_run_clears_previous_green(self):
        with tempfile.TemporaryDirectory() as temp:
            status=Path(temp)/"status"
            prom=Path(temp)/"metrics"
            status.write_text("old_success")
            prom.write_text("old_success")
            with patch.multiple(release,REPORT=status,METRICS=prom):
                with self.assertRaises(FileNotFoundError):
                    release.publish([Path(temp)/"missing"]*4)
            self.assertFalse(json.loads(status.read_text())["local_safety_replay_passed"])
            self.assertIn("veritas_replay_valid 0",prom.read_text())

    def test_evidence(self):
        root=release.ROOT
        small,fault,large=[release.audit30.load(next(root.glob(f"saleor{p}-verified-*.jsonl")))
                           for p in (30,31,32)]
        stress=json.loads(next(root.glob("queue32-??????????.json")).read_text())
        flags=json.loads(release.ENV.read_text())
        report=release.evaluate(small,fault,large,stress,flags)
        self.assertTrue(report["local_safety_replay_passed"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report,json.loads(release.REPORT.read_text()))
        report["buyer"]="sensitive"
        text=release.metrics(report)
        self.assertNotIn("sensitive",text)
        self.assertEqual(text,release.METRICS.read_text())
        for raw,scale in [(small,False),(large,True)]:
            raw[5]["trials"][0]["detail"]["slot"]["left"]=0
            with self.assertRaises(AssertionError):
                release.audit30.audit(raw,scale=scale)
