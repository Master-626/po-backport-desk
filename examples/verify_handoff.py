"""Run a review end to end; use a second implementation to read the resulting PO/MO."""
from pathlib import Path
import gettext
import hashlib
from io import BytesIO
import json
import tempfile

from babel.messages.pofile import read_po
from babel.messages.mofile import write_mo
from po_backport_desk.fixtures import catalogs
from po_backport_desk.store import Desk


def verify():
    with tempfile.TemporaryDirectory() as tmp:
        d=Desk(Path(tmp)/"quayside")
        c=catalogs()
        s=d.create(c["base"],c["upstream"],c["target"],scope=c["lts"])
        r=s["report"]
        take={e["id"]:"take_upstream" for e in r["entries"] if e["status"]=="candidate" and "take_upstream" in e["actions"]}
        assert len(take)==3, (r["counts"],len(take))
        rev=r["review_id"]; d.decide(rev,take); d.export(rev,name="reviewed")
        raw=d.file("reviewed","po")
        fr=read_po(BytesIO(raw),locale="fr",abort_invalid=True)
        errors=list(fr.check())
        assert not errors, errors
        buf=BytesIO(); write_mo(buf,fr); buf.seek(0); mo=gettext.GNUTranslations(buf)
        assert mo.pgettext("checkout","Print receipt")=="Imprimer le justificatif"
        assert mo.pgettext("file-menu","Open")=="Ouvrir le fichier"
        assert mo.pgettext("gate-status","Open")=="Accès ouvert"
        assert mo.npgettext("cargo","%d parcel","%d parcels",0)=="%d paquet"
        assert mo.npgettext("cargo","%d parcel","%d parcels",2)=="%d paquets"
        assert mo.pgettext("dispatch","Dispatch now")=="Valider le départ"
        assert mo.pgettext("boarding","Pier number")=="Numéro de quai"
        assert mo.pgettext("boarding","Check manifest")=="Vérifier le manifeste"
        assert mo.pgettext("history","Archive ticket")=="Archiver le billet"
        assert mo.pgettext("operator","Legacy berth")=="Poste historique"
        assert b'#~ msgid "Retired terminal"\r\n' in raw
        expected=c["target"]
        for old,new in [("Imprimer le reçu","Imprimer le justificatif"),('msgstr "Ouvrir"','msgstr "Ouvrir le fichier"'),
                        ('msgstr[0] "%d colis"','msgstr[0] "%d paquet"'),('msgstr[1] "%d colis"','msgstr[1] "%d paquets"')]:
            expected=expected.replace(old.encode(),new.encode())
        assert expected==raw, "Unexpected bytes changed outside approved translations"
        receipt=json.loads(d.file("reviewed","receipt"))
        assert receipt["output_sha256"]==hashlib.sha256(raw).hexdigest()
        return {"review_id":rev,"applied":len(take),"gnu_lookups":10,"byte_exact_expected":True,"counts":r["counts"],"output_sha256":receipt["output_sha256"]}

if __name__=="__main__":print(json.dumps(verify(),indent=2))
