"""Rebuild signed-off source bytes and wheel from Git HEAD. Use pinned build tooling."""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ALLOWED={"src","tests","examples","scripts","docs",".github"}
TOP={".gitignore",".gitattributes","pyproject.toml","README.md","README.zh-CN.md","LICENSE","SECURITY.md","requirements-build.lock","requirements-qa.lock","CHANGELOG.md","CHANGES.md","CONTRIBUTING.md"}

def build(out):
    out=Path(out).absolute()
    out.mkdir(parents=True,exist_ok=True)
    if list(out.iterdir()):raise ValueError("Choose an empty output folder.")
    def git(*args):return subprocess.check_output(["git","-C",str(ROOT),*args])
    meta=tomllib.loads(git("show","HEAD:pyproject.toml").decode())["project"]
    slug=meta["name"]+"-"+meta["version"]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)/slug;root.mkdir()
        tar=out/(slug+"-source.zip")
        with zipfile.ZipFile(tar,"x") as arch:
            for record in git("ls-tree","-rz","HEAD").split(b"\0"):
                if not record:continue
                spec,raw=record.split(b"\t",1);mode,kind,h=spec.decode().split();name=raw.decode()
                parts=name.split("/")
                if (mode not in {"100644","100755"} or kind!="blob" or not (parts[0] in ALLOWED or name in TOP)
                        or any(part in ("..","",".git","__pycache__","node_modules",".env") for part in parts)):
                    raise ValueError("Unexpected tracked member "+name)
                data=git("cat-file","blob",h); dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
                zi=zipfile.ZipInfo(slug+"/"+name,(2025,1,1,0,0,0));zi.create_system=3;zi.external_attr=int(mode,8)<<16
                arch.writestr(zi,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        subprocess.run([sys.executable,"-m","build","--wheel","--no-isolation","--outdir",str(out),str(root)],
                   check=True,env={**os.environ,"SOURCE_DATE_EPOCH":"1735689600","PYTHONHASHSEED":"0"})
    sums="".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n" for p in sorted(out.iterdir()))
    (out/"SHA256SUMS").write_text(sums,encoding="ascii",newline="\n")
    print(sums)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",required=True);build(p.parse_args().out)
