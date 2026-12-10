import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _support import child_env


class InstalledCLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.desk=self.base/"review"

    def call(self,*args,ok=True):
        proc=subprocess.run([sys.executable,"-m","po_backport_desk","-w",str(self.desk),*map(str,args)],capture_output=True,timeout=30,env=child_env())
        self.assertEqual(proc.returncode,0 if ok else 2,(proc.stdout,proc.stderr))
        return json.loads(proc.stdout if ok else proc.stderr)

    def test_review_reopen_and_export(self):
        summary=self.call("demo");rev=summary["review_id"]
        self.call("demo",ok=False)
        entry=self.call("review","--query","Print receipt")["entries"][0]
        self.call("decide",rev,entry["id"],"take_upstream")
        self.call("export",rev,"--name","fr-lts")
        self.call("export",rev,"--name","fr-lts",ok=False)
        snap=self.call("verify","fr-lts")
        po=self.desk/"exports"/"fr-lts"/"backport.po"
        self.assertEqual(snap["po_sha256"],hashlib.sha256(po.read_bytes()).hexdigest())
        self.assertIn("Imprimer le justificatif",po.read_text(encoding="utf-8"))
        self.call("recover")
        old=po.read_bytes();po.write_bytes(old+b"\n")
        self.call("verify","fr-lts",ok=False)
        po.write_bytes(old)
        self.assertEqual(self.call("verify","fr-lts"),snap)

    def test_stale_and_blocked_batch_decisions_fail_atomically(self):
        rev=self.call("demo")["review_id"]
        r=self.call("review");safe=next(e for e in r["entries"] if e["status"]=="candidate")
        block=next(e for e in r["entries"] if e["status"]=="blocked")
        f=self.base/"decision.json";doc={"review_id":rev,"choices":{safe["id"]:"take_upstream",block["id"]:"take_upstream"}}
        f.write_text(json.dumps(doc),encoding="utf-8");self.call("decisions",f,ok=False)
        self.assertEqual(self.call("review")["choices"],{})
        doc["choices"].pop(block["id"]);doc["review_id"]="0"*64
        f.write_text(json.dumps(doc),encoding="utf-8");self.call("decisions",f,ok=False)
        self.assertEqual(self.call("review")["choices"],{})

    def test_seed_and_init_preserve_original_files(self):
        from po_backport_desk.fixtures import write_demo
        work=write_demo(self.base/"incoming");target=self.base/"fresh.po"
        files={f:f.read_bytes() for f in work.iterdir()}
        self.call("seed",work/"lts.pot",work/"upstream.po",target)
        self.call("seed",work/"lts.pot",work/"upstream.po",target,ok=False)
        self.call("init",work/"base.po",work/"upstream.po",target,"--scope",work/"lts.pot")
        self.assertTrue(self.call("review")["entries"])
        self.assertEqual({f:f.read_bytes() for f in work.iterdir()}, files)

    def test_undecided_initial_review_matches_unfiltered_report(self):
        self.call("demo")
        self.assertEqual(self.call("review", "--undecided"), self.call("review"))

    def test_undecided_excludes_explicit_skip_and_take_without_writing(self):
        rev = self.call("demo")["review_id"]
        report = self.call("review")
        candidates = [row for row in report["entries"] if row["status"] == "candidate"]
        blocked = next(row for row in report["entries"] if row["status"] == "blocked")
        choices = {candidates[0]["id"]: "take_upstream", candidates[1]["id"]: "skip", blocked["id"]: "skip"}
        for identifier, action in choices.items():
            self.call("decide", rev, identifier, action)
        before = {p.relative_to(self.desk): p.read_bytes() for p in self.desk.rglob("*") if p.is_file()}
        filtered = self.call("review", "--undecided")
        self.assertEqual(filtered["entries"], [row for row in report["entries"] if row["id"] not in choices])
        self.assertEqual(filtered["choices"], choices)
        self.assertEqual(filtered["counts"], report["counts"])
        self.assertEqual(filtered["review_id"], rev)
        self.assertEqual({p.relative_to(self.desk): p.read_bytes() for p in self.desk.rglob("*") if p.is_file()}, before)
        self.assertEqual(self.call("review")["entries"], report["entries"])

    def test_undecided_combines_status_and_case_insensitive_query(self):
        rev = self.call("demo")["review_id"]
        filtered = self.call("review", "--undecided", "--status", "conflict", "--query", "DISPATCH")
        self.assertEqual(len(filtered["entries"]), 1)
        conflict = filtered["entries"][0]
        self.assertEqual(conflict["msgid"], "Dispatch now")
        self.call("decide", rev, conflict["id"], "skip")
        self.assertEqual(self.call("review", "--undecided", "--status", "conflict", "--query", "dispatch")["entries"], [])
        self.assertEqual(self.call("review", "--status", "conflict")["entries"], [conflict])

    def test_undecided_requires_an_initialized_workspace(self):
        error = self.call("review", "--undecided", ok=False)
        self.assertEqual(error["error"], "ValueError")
        self.assertFalse((self.desk / "project").exists())

if __name__=="__main__":unittest.main()
