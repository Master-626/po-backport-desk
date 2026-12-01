"""Original synthetic French handoff: ferry dispatch and print-desk controls."""
from pathlib import Path
import json


def quoted(value):
    return json.dumps(value, ensure_ascii=False)


def _entry(key, value, *, context=None, plural=None, flags="", comment=""):
    lines = []
    if comment: lines.append("#. " + comment)
    if flags: lines.append("#, " + flags)
    if context is not None: lines.append("msgctxt " + quoted(context))
    lines.append("msgid " + quoted(key))
    if plural:
        lines.append("msgid_plural " + quoted(plural))
        lines.extend(f"msgstr[{i}] " + quoted(v) for i, v in enumerate(value))
    else: lines.append("msgstr " + quoted(value))
    return "\n".join(lines)


def catalogs():
    header = ('# Quayside • demonstration catalog\nmsgid ""\nmsgstr ""\n'
              '"Project-Id-Version: Quayside 2.4\\n"\n'
              '"Report-Msgid-Bugs-To: \\n"\n'
              '"PO-Revision-Date: 2026-01-07 12:00+0000\\n"\n'
              '"Last-Translator: Demo reviewer <demo@example.invalid>\\n"\n'
              '"Language-Team: French\\n"\n"Language: fr\\n"\n"MIME-Version: 1.0\\n"\n'
              '"Content-Type: text/plain; charset=UTF-8\\n"\n'
              '"Content-Transfer-Encoding: 8bit\\n"\n'
              '"Plural-Forms: nplurals=2; plural=(n > 1);\\n"')
    # Each row: source, context, plural, signed, incoming, current LTS.
    rows = [
        ("Print receipt","checkout",None,"Imprimer le reçu","Imprimer le justificatif","Imprimer le reçu"),
        ("Open","file-menu",None,"Ouvrir","Ouvrir le fichier","Ouvrir"),
        ("Open","gate-status",None,"Ouvert","Ouvert","Accès ouvert"),
        ("%d parcel","cargo","%d parcels",["%d colis","%d colis"],["%d paquet","%d paquets"],["%d colis","%d colis"]),
        ("Dispatch now","dispatch",None,"Expédier","Envoyer maintenant","Valider le départ"),
        ("Pier number","boarding",None,"Numéro de quai","Quai","Numéro de quai"),
        ("Check manifest","boarding",None,"Vérifier le manifeste","Contrôler le manifeste","Vérifier le manifeste"),
        ("Last sailing","timetable",None,"Dernier départ","Dernier départ","Dernier départ"),
        ("Archive ticket","history",None,"Archiver le billet","Classer le billet","Archiver le billet"),
    ]
    tables={}
    for role,idx in [("base",3),("upstream",4),("target",5),("lts",5)]:
        parts=[header]
        for key,ctx,plural,*_ in rows:
            record=next(r for r in rows if r[:3]==(key,ctx,plural))
            if role=="lts" and key=="Archive ticket": continue
            if role=="upstream" and key=="Check manifest": key="Check passenger manifest"
            value=record[idx] if role!="lts" else (["",""] if plural else "")
            flags="c-format" if plural else ("fuzzy" if key=="Pier number" and role=="upstream" else "")
            parts.append(_entry(key,value,context=ctx,plural=plural,flags=flags,comment="Keep the LTS wording here." if ctx=="gate-status" else ""))
        if role in ("lts","target"):
            parts.append(_entry("Legacy berth","" if role=="lts" else "Poste historique",context="operator"))
        if role=="target":
            parts.append('#~ msgid "Retired terminal"\n#~ msgstr "Ancien terminal"')
        text="\n\n".join(parts)+"\n"
        tables[role]=(text.replace("\n","\r\n") if role=="target" else text).encode("utf-8")
    return tables


def write_demo(directory):
    """Create a new folder; never overwrite or modify a supplier catalog."""
    folder=Path(directory)
    folder.mkdir(parents=True,exist_ok=False)
    for key,data in catalogs().items():
        (folder/(key+(".pot" if key=="lts" else ".po"))).write_bytes(data)
    return folder

