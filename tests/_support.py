"""Share package selection between unittest/pytest and their child processes."""
from importlib.util import find_spec
import os
from pathlib import Path
import sys


SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src"
_spec = find_spec("po_backport_desk")
if _spec is None:
    # unittest discovery does not read pytest's pythonpath configuration.
    # Prefer an already importable wheel; fall back only for a clean checkout.
    sys.path.insert(0, str(SOURCE_ROOT))
    _spec = find_spec("po_backport_desk")
PACKAGE_ROOT = Path(_spec.origin).resolve().parent.parent


def child_env():
    """Preserve the parent's package choice and existing environment paths."""
    env = os.environ.copy()
    # In source mode this is just src. In installed-wheel mode, keep the wheel
    # first so the original CI continues testing it in subprocesses as well.
    prefixes = list(dict.fromkeys((str(PACKAGE_ROOT), str(SOURCE_ROOT))))
    if env.get("PYTHONPATH"):
        prefixes.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(prefixes)
    return env
