"""Exercise child imports and environment preservation from any working path."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from _support import PACKAGE_ROOT, SOURCE_ROOT, child_env
import po_backport_desk


class TestImportEnvironment(unittest.TestCase):
    def test_existing_pythonpath_is_preserved_after_absolute_package_paths(self):
        inherited = os.pathsep.join(("existing tools", "second location"))
        with patch.dict(os.environ, {"PYTHONPATH": inherited, "PO_DESK_TEST": "keep"}, clear=True):
            before = dict(os.environ)
            env = child_env()
            self.assertEqual(dict(os.environ), before)
        self.assertEqual(env["PO_DESK_TEST"], "keep")
        self.assertTrue(env["PYTHONPATH"].endswith(os.pathsep + inherited))
        paths = env["PYTHONPATH"].split(os.pathsep)
        self.assertEqual(paths[0], str(PACKAGE_ROOT))
        self.assertLess(paths.index(str(SOURCE_ROOT)), paths.index("existing tools"))

    def test_missing_or_empty_pythonpath_does_not_add_an_empty_search_path(self):
        for initial in ({}, {"PYTHONPATH": ""}):
            with self.subTest(initial=initial), patch.dict(os.environ, initial, clear=True):
                before = dict(os.environ)
                env = child_env()
                self.assertEqual(dict(os.environ), before)
                paths = env["PYTHONPATH"].split(os.pathsep)
                self.assertNotIn("", paths)
                self.assertEqual(paths.count(str(SOURCE_ROOT)), 1)
                self.assertTrue(all(Path(path).is_absolute() for path in paths))

    def test_child_uses_the_same_package_as_parent_outside_the_checkout(self):
        with tempfile.TemporaryDirectory(prefix="po desk child ") as directory:
            result = subprocess.run(
                [sys.executable, "-c", "import json, po_backport_desk; print(json.dumps(po_backport_desk.__file__))"],
                cwd=directory, env=child_env(), capture_output=True, timeout=20,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(json.loads(result.stdout)).resolve(), Path(po_backport_desk.__file__).resolve())


if __name__ == "__main__":
    unittest.main()
