"""Loopback-only HTTP adapter for the offline bilingual proof desk."""
from __future__ import annotations

import base64
import binascii
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import re
import secrets
import socket
import time

from .engine import EngineError, seed_from_pot
from .store import Desk, StoreError, MAX_FILE

_ASSETS = {"/":("index.html","text/html; charset=utf-8"),"/proof.css":("proof.css","text/css"),
           "/proof.js":("proof.js","text/javascript"),"/proof.svg":("proof.svg","image/svg+xml")}


class _Error(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def _check(test, message="Check the request fields and try again."):
    if not test:
        raise _Error(400,"invalid_request",message)


def _fields(obj, keys):
    _check(isinstance(obj,dict) and set(obj)==set(keys.split()))


def _catalog(text):
    _check(isinstance(text,str) and 0<len(text)<=4*((MAX_FILE+2)//3), "Catalog exceeds 4 MiB or is empty.")
    try:
        out=base64.b64decode(text,validate=True)
    except (ValueError,binascii.Error):
        raise _Error(400,"invalid_catalog","Use the local file picker to supply catalog bytes.") from None
    _check(0<len(out)<=MAX_FILE, "Catalog exceeds 4 MiB or is empty.")
    return out


class _Server(ThreadingHTTPServer):
    daemon_threads=True

    def get_request(self):
        sock,a=super().get_request()
        sock.settimeout(20)
        return sock,a


def make_server(workspace, host="127.0.0.1", port=8766):
    if host not in ("127.0.0.1","localhost"):
        raise ValueError("This desk only listens on IPv4 loopback.")
    desk=Desk(workspace)
    assets=files("po_backport_desk").joinpath("static")
    token=secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server_version="POBackportDesk"
        sys_version=""

        def log_message(self,*args):
            pass

        def _send(self,status,kind,data,filename=None):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
            if filename:
                self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
            self.end_headers()
            self.wfile.write(data)

        def _json(self,status,obj):
            self._send(status,"application/json; charset=utf-8",json.dumps(obj,ensure_ascii=True,allow_nan=False).encode())

        def _guard(self,post):
            port=self.server.server_port
            hosts={f"127.0.0.1:{port}",f"localhost:{port}"}
            if port==80:
                hosts.update(("localhost","127.0.0.1"))
            preferred=self.headers.get_all("Host",[])
            origin=self.headers.get_all("Origin",[])
            if len(preferred)!=1 or preferred[0] not in hosts:
                raise _Error(403,"local_host","Open the local URL printed by this desk.")
            if self.headers.get("Sec-Fetch-Site")=="cross-site" or (origin and origin!=["http://"+preferred[0]]):
                raise _Error(403,"origin","Open this workbench directly on localhost.")
            if post:
                ts=self.headers.get_all("X-Review-Token",[])
                if origin!=["http://"+preferred[0]] or len(ts)!=1 or not secrets.compare_digest(ts[0].encode(),token.encode()):
                    raise _Error(403,"session","Refresh this desk before saving.")

        def _read(self):
            lengths=self.headers.get_all("Content-Length",[])
            _check(len(lengths)==1 and re.fullmatch(r"[0-9]{1,10}",lengths[0]) and self.headers.get("Transfer-Encoding") is None)
            if self.headers.get_content_type()!="application/json":
                raise _Error(415,"media_type","Send application/json.")
            length=int(lengths[0])
            limit=23*1024*1024 if self.path=="/api/create" else 256*1024
            if length>limit:
                self._json(413,{"error":{"code":"too_large","message":"Request exceeds the local operation limit."}})
                self.close_connection=True
                try:
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_WR)
                    remaining=min(512*1024,length)
                    deadline=time.monotonic()+0.75
                    while remaining and (wait:=deadline-time.monotonic())>0:
                        self.connection.settimeout(wait)
                        block=self.rfile.read1(min(16384,remaining))
                        if not block:
                            break
                        remaining-=len(block)
                except OSError:
                    pass
                return None
            try:
                data=json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError,UnicodeError,RecursionError):
                raise _Error(400,"json","Invalid UTF-8 JSON request.") from None
            _check(isinstance(data,dict))
            return data

        def _call(self,b):
            if self.path=="/api/create":
                _fields(b,"base upstream target scope seed")
                _check(type(b["seed"]) is bool)
                a,u,t=(_catalog(b[k]) for k in ("base","upstream","target"))
                scope=None if b["scope"] is None else _catalog(b["scope"])
                if b["seed"]:
                    _check(scope is None,"The seed POT is already the target scope.")
                    scope=t
                    t=seed_from_pot(t,u)
                return desk.create(a,u,t,scope=scope)
            if self.path=="/api/decide":
                _fields(b,"review_id changes revision")
                _check(type(b["revision"]) is int and b["revision"]>=0)
                return desk.decide(b["review_id"],b["changes"],if_revision=b["revision"])
            if self.path=="/api/export":
                _fields(b,"review_id name revision")
                _check(type(b["revision"]) is int and b["revision"]>=0)
                return desk.export(b["review_id"],name=b["name"],if_revision=b["revision"])
            if self.path=="/api/download":
                _fields(b,"name kind")
                _check(b["kind"] in ("po","receipt"))
                data=desk.file(b["name"],b["kind"])
                self._send(200,"application/octet-stream",data,"backport.po" if b["kind"]=="po" else "receipt.json")
                return None
            if self.path=="/api/recover":
                _fields(b,"")
                return {"removed":len(desk.recover())}
            raise _Error(404,"not_found","No such operation.")

        def _handle(self,post):
            try:
                self._guard(post)
                if post:
                    data=self._read()
                    if data is not None:
                        out=self._call(data)
                        if out is not None:
                            self._json(200,out)
                elif self.path=="/api/state":
                    self._json(200,{"token":token,**desk.state()})
                elif self.path in _ASSETS:
                    fn,kind=_ASSETS[self.path]
                    self._send(200,kind,assets.joinpath(fn).read_bytes())
                else:
                    raise _Error(404,"not_found","No such page.")
            except (EngineError,StoreError) as e:
                self._json(409 if e.code in ("stale_review","stale_revision","export_exists","busy","already_initialized") else 422,
                           {"error":e.to_dict()})
            except _Error as e:
                self._json(e.status,{"error":{"code":e.code,"message":e.message}})
            except (BrokenPipeError,ConnectionResetError,TimeoutError):
                pass
            except Exception:
                self._json(500,{"error":{"code":"workspace_error","message":"Unable to complete the operation. Check file permissions, space and the workspace."}})

        def do_GET(self):
            self._handle(False)

        def do_POST(self):
            self._handle(True)
    return _Server(("127.0.0.1",port),Handler)


def serve(workspace,host="127.0.0.1",port=8766):
    with make_server(workspace,host,port) as server:
        print(f"PO Backport Desk: http://127.0.0.1:{server.server_port}/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
