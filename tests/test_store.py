"""Store integration: real bytes, revision conflicts and real process-death recovery."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from _support import child_env
from po_backport_desk.fixtures import catalogs
from po_backport_desk.store import Desk, StoreError


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"Local proof"
        self.d=Desk(self.root)
        self.inputs=catalogs()

    def create(self):
        c=self.inputs
        state=self.d.create(c["base"],c["upstream"],c["target"],scope=c["lts"])
        self.report=state["report"]
        self.rid=self.report["review_id"]
        self.ids={r["status"]:r["id"] for r in self.report["entries"]}
        return state

    def code(self,expected,fn,*args,**kwargs):
        with self.assertRaises(StoreError) as cm:
            fn(*args,**kwargs)
        self.assertEqual(cm.exception.code,expected)

    def child(self,s):
        p=subprocess.run([sys.executable,"-c",s,str(self.root)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,env=child_env())
        return p

    def test_create_is_immutable_and_files_are_byte_exact(self):
        self.assertFalse(self.d.state()["initialized"])
        st=self.create()
        self.assertTrue(st["initialized"])
        self.assertEqual(st["revision"],0)
        self.assertEqual(st["choices"],{})
        for key,name in [("base","base.po"),("upstream","upstream.po"),("target","target.po"),("lts","scope.pot")]:
            self.assertEqual((self.d.project/name).read_bytes(),self.inputs[key])
        self.code("already_initialized", self.d.create,self.inputs["base"],self.inputs["upstream"],self.inputs["target"])

    def test_revision_and_all_or_nothing_decisions(self):
        self.create()
        candidate,blocked=self.ids["candidate"],self.ids["blocked"]
        self.code("invalid_choice",self.d.decide,self.rid,{candidate:"take_upstream",blocked:"take_upstream"})
        self.assertEqual(self.d.state()["choices"],{})
        self.code("stale_review",self.d.decide,"old",{candidate:"take_upstream"})
        other=Desk(self.root)
        self.assertEqual(self.d.decide(self.rid,{candidate:"take_upstream"},if_revision=0)["revision"],1)
        self.code("stale_revision",other.decide,self.rid,{candidate:"skip"},if_revision=0)
        self.assertEqual(other.decide(self.rid,{candidate:"take_upstream"},if_revision=1)["revision"],1)
        self.assertEqual(other.decide(self.rid,{candidate:"skip"},if_revision=1)["revision"],2)
        self.assertEqual(self.d.state()["choices"],{candidate:"skip"})

    def test_export_digests_immutability_and_pair_corruption(self):
        self.create()
        self.d.decide(self.rid,{self.ids["candidate"]:"take_upstream"})
        meta=self.d.export(self.rid,name="lts-01",if_revision=1)
        data=self.d.file("lts-01","po")
        receipt=json.loads(self.d.file("lts-01","receipt"))
        self.assertEqual(receipt["output_sha256"],hashlib.sha256(data).hexdigest())
        self.assertEqual(meta["hashes"]["backport.po"],receipt["output_sha256"])
        self.assertEqual(receipt["applied"],[self.ids["candidate"]])
        self.assertNotEqual(data,self.inputs["target"])
        self.code("export_exists",self.d.export,self.rid,name="LTS-01")
        self.code("invalid_name",self.d.export,self.rid,name="../folder")
        self.code("invalid_artifact",self.d.file,"lts-01","choices.json")
        (self.root/meta["receipt"]).write_bytes(b"changed")
        self.code("damaged_export",self.d.file,"lts-01","po")
        self.code("damaged_export",self.d.file,"lts-01","receipt")

    def test_changed_catalog_refuses_old_decisions_and_exports(self):
        self.create()
        self.d.export(self.rid,name="preserve")
        self.assertEqual(self.d.file("preserve","po"),self.inputs["target"])
        (self.d.project/"upstream.po").write_bytes(self.inputs["upstream"]+b"# changed\n")
        self.code("stale_inputs",self.d.state)
        self.code("stale_inputs",self.d.decide,self.rid,{})
        self.code("stale_inputs",self.d.export,self.rid,name="another")
        self.code("stale_inputs",self.d.file,"preserve","po")
        self.assertFalse((self.d.exports/"another").exists())

    def test_crash_before_replacing_choices_preserves_old_revision(self):
        self.create()
        p=self.child("""
import os,sys
from po_backport_desk.store import Desk
d=Desk(sys.argv[1]); r=d.state()["report"]
row=next(e for e in r["entries"] if e["status"]=="candidate")
os.replace=lambda *a:os._exit(71)
d.decide(r["review_id"],{row["id"]:"take_upstream"})
""")
        self.assertEqual(p.returncode,71,p.stderr)
        self.assertEqual(self.d.state()["revision"],0)
        self.assertEqual(self.d.state()["choices"],{})
        self.assertEqual(len(self.d.recover()),1)
        self.assertEqual(self.d.recover(),[])
        self.assertFalse(list(self.d.staging.iterdir()))

    def test_crash_after_publish_recovers_without_duplicate_export(self):
        self.create()
        p=self.child("""
import os,sys
import po_backport_desk.store as store
d=store.Desk(sys.argv[1]);r=d.state()["report"]
sync=store._sync_dir
def stop(path):
    if path==d.exports: os._exit(72)
    sync(path)
store._sync_dir=stop
d.export(r["review_id"],name="archive")
""")
        self.assertEqual(p.returncode,72,p.stderr)
        self.assertEqual(Desk(self.root).file("archive","po"),self.inputs["target"])
        self.assertEqual(len(self.d.recover()),1)
        self.code("export_exists",self.d.export,self.rid,name="archive")

    def test_recovery_refuses_a_live_writer_and_preserves_unknown_paths(self):
        self.create()
        sentinel=self.d.staging/"operator-notes"
        sentinel.write_text("keep")
        with self.d._writer():
            self.code("busy",Desk(self.root).recover)
        self.assertEqual(self.d.recover(),[])
        self.assertEqual(sentinel.read_text(),"keep")
        self.assertTrue(self.d.state()["initialized"])

    def test_linked_workspace_directory_not_read(self):
        self.create()
        dest=self.root/"original-project"
        self.d.project.rename(dest)
        if os.name=="nt":
            import _winapi
            _winapi.CreateJunction(str(dest),str(self.d.project))
        else:
            self.d.project.symlink_to(dest,target_is_directory=True)
        self.code("unsafe_path",self.d.state)
