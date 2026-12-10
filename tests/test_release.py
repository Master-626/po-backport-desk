"""Exercise real release archives with only Git and wheel builds substituted."""

import contextlib
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SPEC = importlib.util.spec_from_file_location(
    "po_backport_release", Path(__file__).resolve().parents[1] / "scripts" / "build_release.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)

METADATA = b'[project]\nname = "po-backport-desk"\nversion = "0.1.0"\n'


def git_snapshot(files):
    blobs = {f"{index:040x}": data for index, data in enumerate(files.values(), 1)}
    tree = b"".join(
        f"100644 blob {index:040x}\t{name}\0".encode()
        for index, name in enumerate(files, 1)
    )

    def read(command):
        args = command[3:]
        if args == ["show", "HEAD:pyproject.toml"]:
            return files["pyproject.toml"]
        if args == ["ls-tree", "-rz", "HEAD"]:
            return tree
        if args[:2] == ["cat-file", "blob"]:
            return blobs[args[2]]
        raise AssertionError(f"Unexpected Git request: {args}")

    return read


class ReleaseArchiveTests(unittest.TestCase):
    def test_committed_change_log_is_archived_verbatim_and_sums_match(self):
        changes = "# Maintenance\r\n\r\nPreserve PO bytes / 保留字节。\r\n".encode()
        files = {"pyproject.toml": METADATA, "CHANGES.md": changes}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "release"

            def build_wheel(command, **kwargs):
                source = Path(command[-1])
                self.assertEqual((source / "CHANGES.md").read_bytes(), changes)
                self.assertTrue(kwargs["check"])
                (out / "po_backport_desk-0.1.0-py3-none-any.whl").write_bytes(b"wheel boundary fixture\n")

            with patch.object(release.subprocess, "check_output", side_effect=git_snapshot(files)), \
                    patch.object(release.subprocess, "run", side_effect=build_wheel) as wheel, \
                    contextlib.redirect_stdout(io.StringIO()):
                release.build(out)
            wheel.assert_called_once()
            archive = out / "po-backport-desk-0.1.0-source.zip"
            with zipfile.ZipFile(archive) as zipped:
                self.assertEqual(
                    zipped.namelist(),
                    [f"po-backport-desk-0.1.0/{name}" for name in files],
                )
                self.assertEqual(zipped.read("po-backport-desk-0.1.0/CHANGES.md"), changes)
            recorded = (out / "SHA256SUMS").read_bytes()
            # Read bytes so Windows universal-newline reads cannot hide CRLF.
            self.assertNotIn(b"\r", recorded, "SHA256SUMS must use LF on every platform")
            self.assertTrue(recorded.endswith(b"\n"), "The final checksum needs an LF")
            expected = b"".join(
                f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n".encode("ascii")
                for path in sorted(out.iterdir()) if path.name != "SHA256SUMS"
            )
            self.assertEqual(recorded, expected)
            self.assertEqual(len(recorded.splitlines()), 2)

    def test_disallowed_tracked_file_still_blocks_release(self):
        files = {"pyproject.toml": METADATA, "private.txt": b"must not ship\n"}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(release.subprocess, "check_output", side_effect=git_snapshot(files)), \
                patch.object(release.subprocess, "run") as wheel:
            with self.assertRaisesRegex(ValueError, "Unexpected tracked member private.txt"):
                release.build(Path(tmp) / "release")
            wheel.assert_not_called()


if __name__ == "__main__":
    unittest.main()
