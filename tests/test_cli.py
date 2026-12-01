import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path


class InstalledCLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.desk=self.base/"review"

    def call(self,*args,ok=True):
        proc=subprocess.run([sys.executable,"-m","po_backport_desk","-w",str(self.desk),*map(str,args)],capture_output=True,timeout=30)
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

if __name__=="__main__":unittest.main()
