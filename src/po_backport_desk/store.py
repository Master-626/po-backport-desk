"""Single-project, revisioned local review store. Never modifies caller inputs."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from uuid import uuid4

from .engine import analyze, apply

MAX_FILE = 4 * 1024 * 1024
_NAMES = ("base.po", "upstream.po", "target.po", "scope.pot")
_OUTPUTS = {"po": "backport.po", "receipt": "receipt.json"}


class StoreError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)

    def to_dict(self):
        return {"code": self.code, "message": str(self)}


def _fail(code, msg):
    raise StoreError(code, msg)


def _plain(p, directory=False):
    try:
        s = p.lstat()
    except OSError:
        _fail("workspace_read", "A required workspace file is missing or inaccessible.")
    if (stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            or not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))):
        _fail("unsafe_path", "Choose ordinary files and directories, not links or special files.")
    return p


def _exists(p):
    return os.path.lexists(p)


def _json(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _digest(b):
    return hashlib.sha256(b).hexdigest()


def _readj(p):
    try:
        result = json.loads(_plain(p).read_bytes())
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (ValueError, UnicodeError, RecursionError) as e:
        if isinstance(e, StoreError):
            raise
        _fail("damaged_workspace", "Workspace metadata is not valid. Restore a trusted backup.")


def _put(p, data):
    with p.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _sync_dir(p):
    if os.name != "nt":
        fd = os.open(p, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _export_name(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name)
            or name.upper() in {"CON", "AUX", "PRN", "NUL", *(f"{p}{n}" for p in ("LPT", "COM") for n in range(1, 10))}):
        _fail("invalid_name", "Use a short export name with letters, digits, hyphens or underscores.")
    return name


class Desk:
    """One base/upstream/target set per workspace. Create a new desk for a new set."""
    def __init__(self, workspace):
        self.root = Path(workspace).absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        _plain(self.root, True)
        self.project = self.root / "project"
        self.exports = self.root / "exports"
        self.staging = self.root / ".po-desk-staging"
        self.lock = self.root / ".po-desk.lock"
        for p in (self.exports, self.staging):
            p.mkdir(mode=0o700, exist_ok=True)
            _plain(p, True)

    @contextmanager
    def _writer(self):
        _plain(self.root, True)
        _plain(self.staging, True)
        _plain(self.exports, True)
        if _exists(self.lock):
            _plain(self.lock)
        with self.lock.open("a+b") as f:
            if not f.seek(0, 2):
                f.write(b"0")
                f.flush()
            f.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                _fail("busy", "Another local operation is writing this workspace. Retry after it finishes.")
            try:
                yield
            finally:
                if os.name == "nt":
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)

    def _clean(self):
        removed = []
        for p in self.staging.iterdir():
            if not re.fullmatch(r"txn-[0-9a-f]{32}", p.name):
                continue
            _plain(p, True)
            # This subdirectory and exactly these generated names are reserved
            # for private transactions; live transactions hold the writer lock.
            shutil.rmtree(p)
            removed.append(p.name)
        return removed

    def recover(self):
        """Remove uncommitted staging work only. Published state is the recovery point."""
        with self._writer():
            return self._clean()

    @contextmanager
    def _transaction(self):
        with self._writer():
            self._clean()
            tx = self.staging / ("txn-" + uuid4().hex)
            tx.mkdir(mode=0o700)
            try:
                yield tx
            finally:
                if tx.exists():
                    shutil.rmtree(tx, ignore_errors=True)

    @staticmethod
    def _inputs(values):
        if any(type(v) is not bytes or not 0 < len(v) <= MAX_FILE for v in values):
            _fail("input_size", "Each catalog must contain 1 byte to 4 MiB.")

    def create(self, base, upstream, target, *, scope=None):
        values = [base, upstream, target] + ([] if scope is None else [scope])
        self._inputs(values)
        with self._transaction() as tx:
            if _exists(self.project):
                _fail("already_initialized", "This desk already has a review. Open a new workspace for new inputs.")
            report = analyze(base, upstream, target, scope=scope)
            stage = tx / "project"
            stage.mkdir()
            for name, data in zip(_NAMES, values):
                _put(stage / name, data)
            _put(stage / "inputs.json", _json({"protocol":1, "review_id":report["review_id"],
                 "hashes":{k:_digest(v) for k,v in zip(_NAMES, values)}}))
            _put(stage / "choices.json", _json({"review_id":report["review_id"],"revision":0,"choices":{}}))
            _sync_dir(stage)
            stage.rename(self.project)
            _sync_dir(self.root)
        return self.state()

    def _load(self):
        _plain(self.root, True)
        _plain(self.project, True)
        manifest = _readj(self.project / "inputs.json")
        hashes = manifest.get("hashes")
        if manifest.get("protocol") != 1 or not isinstance(hashes, dict) or set(hashes) not in (set(_NAMES[:3]), set(_NAMES)):
            _fail("damaged_workspace", "Invalid input manifest. Restore a trusted workspace.")
        data = []
        for name in _NAMES:
            if name not in hashes:
                break
            path = _plain(self.project / name)
            if not 0 < path.stat().st_size <= MAX_FILE:
                _fail("stale_inputs", "A catalog copy has changed. Restore the reviewed inputs or create a new desk.")
            raw = path.read_bytes()
            if _digest(raw) != hashes[name]:
                _fail("stale_inputs", "A catalog copy has changed. Restore the reviewed inputs or create a new desk.")
            data.append(raw)
        scope = data[3] if len(data) == 4 else None
        report = analyze(*data[:3], scope=scope)
        choices = _readj(self.project / "choices.json")
        if (report["review_id"] != manifest.get("review_id") or choices.get("review_id") != report["review_id"]
                or type(choices.get("revision")) is not int or choices["revision"] < 0 or not isinstance(choices.get("choices"), dict)):
            _fail("stale_review", "Decisions no longer match these catalog inputs. Restore a trusted workspace.")
        self._validate(report, choices["choices"])
        return data[:3], scope, report, choices

    @staticmethod
    def _validate(report, changes):
        rows = {e["id"]:e for e in report["entries"]}
        if not isinstance(changes, dict):
            _fail("invalid_choice", "Expected a mapping from entry IDs to decisions.")
        for key, action in changes.items():
            if key not in rows or action not in ("skip","take_upstream") or action not in rows[key]["actions"]:
                _fail("invalid_choice", "That decision is not available for this entry.")

    def _meta(self, name):
        _export_name(name)
        folder = _plain(_plain(self.exports, True) / name, True)
        meta = _readj(folder / "export.json")
        if (meta.get("name") != name or not isinstance(meta.get("hashes"),dict)
                or set(meta["hashes"]) != set(_OUTPUTS.values())):
            _fail("damaged_export", "Export metadata is damaged.")
        return meta

    def _state(self, report, choices):
        exports = []
        for folder in sorted(_plain(self.exports, True).iterdir(), key=lambda p:p.name.casefold()):
            if folder.is_dir() and _exists(folder/"export.json"):
                exports.append(self._meta(folder.name))
        return {"initialized":True,"report":report,"choices":choices["choices"],"revision":choices["revision"],"exports":exports}

    def state(self):
        if not _exists(self.project):
            return {"initialized":False,"report":None,"choices":{},"revision":0,"exports":[]}
        _, _, report, choices = self._load()
        return self._state(report, choices)

    @staticmethod
    def _check(review_id, if_revision, report, choices):
        if review_id != report["review_id"]:
            _fail("stale_review", "These decisions refer to a different review. Reload the desk.")
        if if_revision is not None and (type(if_revision) is not int or if_revision != choices["revision"]):
            _fail("stale_revision", "Another tab or process changed these decisions. Reload the desk.")

    def decide(self, review_id, changes, *, if_revision=None):
        """Atomically save explicit decisions; an unchanged retry does not bump revision."""
        with self._transaction() as tx:
            _, _, report, choices = self._load()
            self._check(review_id, if_revision, report, choices)
            self._validate(report, changes)
            merged = {**choices["choices"], **changes}
            if merged != choices["choices"]:
                choices = {**choices,"revision":choices["revision"]+1,"choices":merged}
                temp = tx / "choices.json"
                _put(temp, _json(choices))
                os.replace(temp, self.project/"choices.json")
                _sync_dir(self.project)
            return self._state(report, choices)

    def export(self, review_id, *, name="backport", if_revision=None):
        name = _export_name(name)
        with self._transaction() as tx:
            raw, scope, report, choices = self._load()
            self._check(review_id, if_revision, report, choices)
            if any(p.name.casefold()==name.casefold() for p in self.exports.iterdir()):
                _fail("export_exists", "This export name already exists. Choose a new name; no files were replaced.")
            result, receipt = apply(*raw, {"review_id":review_id,"choices":choices["choices"]}, scope=scope)
            stage = tx / "handoff"
            stage.mkdir()
            payloads = {"backport.po":result,"receipt.json":_json(receipt)}
            meta = {"name":name,"review_id":review_id,"revision":choices["revision"],
                    "po":f"exports/{name}/backport.po","receipt":f"exports/{name}/receipt.json",
                    "hashes":{k:_digest(v) for k,v in payloads.items()}}
            for fn, data in payloads.items():
                _put(stage/fn,data)
            _put(stage/"export.json",_json(meta))
            _sync_dir(stage)
            stage.rename(self.exports/name)
            _sync_dir(self.exports)
            return meta

    def file(self, name, kind):
        if kind not in _OUTPUTS:
            _fail("invalid_artifact", "Choose a PO or a receipt.")
        _, _, report, _ = self._load()
        meta = self._meta(name)
        if meta["review_id"] != report["review_id"]:
            _fail("stale_export", "This handoff does not match the reviewed catalogs.")
        payloads = {}
        for fn in _OUTPUTS.values():
            f = _plain(self.exports/name/fn)
            data = f.read_bytes()
            if _digest(data) != meta["hashes"][fn]:
                _fail("damaged_export", "A handoff artifact changed. Restore the original export or use a new name.")
            payloads[fn] = data
        return payloads[_OUTPUTS[kind]]
