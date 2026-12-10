"""Compile the on-disk exported PO using actual GNU msgfmt, and query context/plural keys."""
import gettext
import tempfile
import subprocess
from pathlib import Path
from po_backport_desk.fixtures import catalogs
from po_backport_desk.store import Desk

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); d=Desk(root/"desk"); c=catalogs()
        r=d.create(c["base"],c["upstream"],c["target"],scope=c["lts"])["report"]
        d.decide(r["review_id"],{e["id"]:"take_upstream" for e in r["entries"] if e["status"]=="candidate"})
        d.export(r["review_id"],name="candidate")
        po=root/"candidate.po";mo=root/"candidate.mo";po.write_bytes(d.file("candidate","po"))
        subprocess.run(["msgfmt","--check","--check-format","-o",str(mo),str(po)],check=True)
        with mo.open("rb") as f:tr=gettext.GNUTranslations(f)
        assert tr.pgettext("file-menu","Open")=="Ouvrir le fichier" and tr.pgettext("gate-status","Open")=="Accès ouvert"
        assert tr.npgettext("cargo","%d parcel","%d parcels",3)=="%d paquets"
        print("GNU msgfmt: syntax/header/format and runtime context/plural lookups passed")
