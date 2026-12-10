"""File-first interface for CI handoffs. All review operations also work offline."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__

MAX_CATALOG = 4 * 1024 * 1024


def read(path):
    with Path(path).open("rb") as f:
        data=f.read(MAX_CATALOG+1)
    if len(data)>MAX_CATALOG:
        raise ValueError("Catalog exceeds the 4 MiB limit.")
    return data


def main(argv=None):
    from .engine import EngineError
    from .store import Desk, StoreError
    p=argparse.ArgumentParser(prog="po-backport",description="Review an exact three-way translation backport.")
    p.add_argument("--version",action="version",version=__version__)
    p.add_argument("-w","--workspace",type=Path,default=Path("local-desk"))
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("demo",help="Open a new workspace with original synthetic French catalogs.")
    s=sub.add_parser("init",help="Initialize from three PO snapshots. No source file is modified.")
    for v in ("base","upstream","target"): s.add_argument(v,type=Path)
    s.add_argument("--scope",type=Path,help="Optional exact-key LTS POT scope.")
    s=sub.add_parser("seed",help="Create a NEW empty localized PO from a POT and a locale reference PO.")
    for v in ("pot","language_po","new_po"): s.add_argument(v,type=Path)
    s=sub.add_parser("review",help="Get the review fingerprint and searchable entry IDs.")
    s.add_argument("--status",choices=["candidate","conflict","unchanged","target_only","blocked","out_of_scope"])
    s.add_argument("--query",default="")
    s.add_argument("--undecided",action="store_true",help="Show entries with no explicit saved choice; combines with status/query filters.")
    s=sub.add_parser("decide",help="Record one explicit decision against the reviewed snapshot.")
    for v in ("review_id","entry_id"):s.add_argument(v)
    s.add_argument("action",choices=["skip","take_upstream"])
    s=sub.add_parser("decisions",help="Load a decision JSON document with review_id and choices.")
    s.add_argument("file",type=Path)
    s=sub.add_parser("export",help="Create a new immutable, named PO + report handoff.")
    s.add_argument("review_id");s.add_argument("--name",default="handoff")
    s=sub.add_parser("verify",help="Independently reread a desk export against its recorded digest.")
    s.add_argument("name")
    sub.add_parser("recover",help="Remove abandoned transactional staging without replaying a decision.")
    s=sub.add_parser("serve",help="Start the local browser workbench.")
    s.add_argument("--port",type=int,default=8766)
    a=p.parse_args(argv)
    try:
        if a.cmd=="serve":
            from .web import serve
            if not 1<=a.port<=65535:raise ValueError("Port must be 1–65535.")
            serve(a.workspace,host="127.0.0.1",port=a.port)
            return 0
        if a.cmd=="seed":
            from .engine import seed_from_pot
            data=seed_from_pot(read(a.pot),read(a.language_po))
            with a.new_po.open("xb") as f:f.write(data)
            out={"created":str(a.new_po),"bytes":len(data)}
        else:
            d=Desk(a.workspace)
            if a.cmd=="demo":
                from .fixtures import catalogs
                c=catalogs(); state=d.create(c["base"],c["upstream"],c["target"],scope=c["lts"])
                out={"review_id":state["report"]["review_id"],"counts":state["report"]["counts"]}
            elif a.cmd=="init":
                state=d.create(read(a.base),read(a.upstream),read(a.target),scope=read(a.scope) if a.scope else None)
                out={"review_id":state["report"]["review_id"],"counts":state["report"]["counts"]}
            elif a.cmd=="recover":out=d.recover()
            elif a.cmd=="review":
                state=d.state()
                if not state["initialized"]:raise ValueError("Initialize a workspace first.")
                r=state["report"]
                out={**r,"choices":state["choices"],"exports":state["exports"],
                     "entries":[e for e in r["entries"] if (not a.status or e["status"]==a.status) and
                                (not a.undecided or e["id"] not in state["choices"]) and
                                a.query.casefold() in (str(e["context"] or "")+" "+e["msgid"]).casefold()]}
            elif a.cmd in ("decide","decisions"):
                doc={"review_id":a.review_id,"choices":{a.entry_id:a.action}} if a.cmd=="decide" else json.loads(read(a.file))
                if not isinstance(doc,dict) or set(doc)!={"review_id","choices"}:raise ValueError("Expected review_id and choices.")
                state=d.decide(doc["review_id"],doc["choices"]);out={"review_id":state["report"]["review_id"],"choices":state["choices"]}
            elif a.cmd=="export":out=d.export(a.review_id,name=a.name)
            else:
                import hashlib
                po=d.file(a.name,"po"); receipt=d.file(a.name,"receipt")
                out={"name":a.name,"po_sha256":hashlib.sha256(po).hexdigest(),"report_sha256":hashlib.sha256(receipt).hexdigest()}
        print(json.dumps(out,indent=2,ensure_ascii=True,default=str))
        return 0
    except KeyboardInterrupt:return 130
    except (EngineError,StoreError,ValueError,OSError,KeyError,TypeError) as exc:
        if hasattr(exc,"to_dict"):msg=exc.to_dict()
        elif isinstance(exc,(EngineError,StoreError)):msg={"error":str(exc)}
        else: msg={"error":type(exc).__name__,"hint":"Check input files, decision JSON, immutable output name and workspace."}
        print(json.dumps(msg,ensure_ascii=True),file=sys.stderr)
        return 2

