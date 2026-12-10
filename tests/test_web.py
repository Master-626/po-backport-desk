"""Actual loopback HTTP and catalog/receipt downloads; no mocked engine."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk.fixtures import catalogs
from po_backport_desk.web import make_server


class WebTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)/"review desk"
        self.srv=make_server(self.root,port=0)
        th=threading.Thread(target=self.srv.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        th.start()
        self.addCleanup(th.join,3)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.origin=f"http://127.0.0.1:{self.srv.server_port}"
        self.token=json.loads(self.req("GET","/api/state")[2])["token"]

    def req(self,verb,path,data=None,h=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.srv.server_port,timeout=8)
        try:
            conn.request(verb,path,body=data,headers=h or {})
            r=conn.getresponse()
            return r.status,dict(r.getheaders()),r.read()
        finally:
            conn.close()

    def headers(self):
        return {"Origin":self.origin,"X-Review-Token":self.token,"Content-Type":"application/json"}

    def post(self,action,data):
        return self.req("POST","/api/"+action,json.dumps(data),self.headers())

    def create(self,seed=False):
        c=catalogs()
        def catalog(key):
            return base64.b64encode(c[key]).decode()
        return self.post("create",{"base":catalog("base"),"upstream":catalog("upstream"),
                  "target":catalog("lts" if seed else "target"),"scope":None if seed else catalog("lts"),"seed":seed})

    def test_only_localhost_local_assets_and_browser_provenance(self):
        with self.assertRaises(ValueError):
            make_server(self.root/"other","0.0.0.0",0)
        for path in ("/","/proof.css","/proof.js","/proof.svg"):
            status,h,b=self.req("GET",path)
            self.assertEqual(status,200)
            self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
            self.assertEqual(h["Cache-Control"],"no-store")
            self.assertTrue(b)
        self.assertEqual(self.req("GET","/project/target.po")[0],404)
        self.assertEqual(self.req("GET","/api/state",h={"Host":"other.invalid"})[0],403)
        for k,v in [("Origin","null"),("Origin","https://other.invalid"),("X-Review-Token","not-current")]:
            self.assertEqual(self.req("POST","/api/recover","{}",{**self.headers(),k:v})[0],403)
        self.assertEqual(self.req("POST","/api/recover","{}",{**self.headers(),"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.req("POST","/api/recover","x"*270000,self.headers())[0],413)

    def test_real_upload_persist_reload_and_verified_downloads(self):
        status,_,b=self.create()
        self.assertEqual(status,200,b)
        d=json.loads(b)
        self.assertEqual(d["report"]["counts"]["conflict"],1)
        r=d["report"]["review_id"]
        e=next(x for x in d["report"]["entries"] if x["status"]=="candidate")
        payload={"review_id":r,"changes":{e["id"]:"take_upstream"},"revision":0}
        self.assertEqual(self.post("decide",payload)[0],200)
        self.assertEqual(self.post("decide",payload)[0],409)
        persisted=json.loads(self.req("GET","/api/state")[2])
        self.assertEqual(persisted["choices"],{e["id"]:"take_upstream"})
        out={"review_id":r,"name":"lts-proof","revision":1}
        self.assertEqual(self.post("export",out)[0],200)
        self.assertEqual(self.post("export",out)[0],409)
        params={"name":out["name"],"kind":"po"}
        status,h,po=self.post("download",params)
        self.assertEqual(status,200)
        self.assertEqual(h["Content-Disposition"],'attachment; filename="backport.po"')
        status,h,b=self.post("download",{**params,"kind":"receipt"})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(b)["output_sha256"],hashlib.sha256(po).hexdigest())
        self.assertEqual(self.post("download",{**params,"name":"../project"})[0],422)
        (self.root/"exports"/"lts-proof"/"backport.po").write_bytes(b"changed")
        self.assertEqual(self.post("download",{**params,"kind":"receipt"})[0],422)

    def test_seed_target_from_template(self):
        status,_,b=self.create(seed=True)
        self.assertEqual(status,200,b)
        st=json.loads(b)
        self.assertTrue(st["report"]["pristine_seed"])
        self.assertEqual(st["report"]["hashes"]["scope"],hashlib.sha256(catalogs()["lts"]).hexdigest())
        self.assertEqual(st["choices"],{})

    def test_invalid_upload_does_not_initialize_workspace(self):
        d={"base":"bad bytes","target":"","upstream":"","scope":None,"seed":False}
        self.assertEqual(self.post("create",d)[0],400)
        self.assertFalse(json.loads(self.req("GET","/api/state")[2])["initialized"])
        self.assertEqual(self.create()[0],200)
        self.assertEqual(self.create()[0],409)
