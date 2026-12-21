import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from audit16 import load, audit


class Evidence(unittest.TestCase):
    def setUp(self):
        self.rows=load(next(Path(__file__).parent.glob("saleor16-*.jsonl")))
        self.split=self.rows[4]["trials"][2]

    def rejected(self):
        with self.assertRaises(AssertionError):
            audit(self.rows)

    def test_original(self):
        with redirect_stdout(StringIO()):
            audit(self.rows)

    def test_lost_line(self):
        self.split["after"]["items"].clear()
        self.rejected()

    def test_changed_quantity_after_release(self):
        self.split["reapproved"]["items"]["A"][1]+=1
        self.rejected()

    def test_wrong_selection(self):
        self.split["detail"]["terms"]["selected"]="A"
        self.rejected()

    def test_receipt(self):
        self.rows[-2]["receipts"].pop()
        self.rejected()

    def test_restricted_commit(self):
        next(e for e in self.rows[-2]["events"] if e[3]=="receipt")[2]=1
        self.rejected()

    def test_late_dispatch(self):
        retry=next(g["trials"][1] for g in self.rows[3:-3] if "retry" in g["trials"][1]["detail"])
        retry["detail"]["dispatch"]=retry["first"]["end"]+10**10
        self.rejected()

    def test_reused_consent(self):
        self.rows[5]["trials"][2]["detail"]["ticket"]=self.split["detail"]["ticket"]
        self.rejected()


if __name__=="__main__":
    unittest.main()
