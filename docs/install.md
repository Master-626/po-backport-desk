# Install, rebuild, verify

Use CPython 3.11+ and the named wheel in the v0.1.0 release. Verify the SHA-256 against SHA256SUMS with Get-FileHash (Windows), sha256sum (Linux) or shasum -a 256 (macOS). The wheel includes the offline UI and has no third-party runtime dependencies. On a disconnected machine use an existing Python runtime, create a venv, and pip install --no-index --no-deps the local wheel. Do not publish catalogs from real workspaces.

For reproducible packaging, check out the release tag. In a clean virtual environment run the following:
~~~sh
python -m pip install --require-hashes -r requirements-build.lock -r requirements-qa.lock
python scripts/build_release.py --out ../artifacts-a
python scripts/build_release.py --out ../artifacts-b
~~~
Compare both SHA256SUMS files. The packager reads only committed, allowlisted blobs, fixes archive metadata and uses pinned build tools. Byte identity was tested in the same build environment, not promised across arbitrary toolchains. From an extracted source archive without Git use python -m build --wheel --no-isolation. Install the built wheel, then run python -m unittest discover -s tests -v and python examples/verify_handoff.py. On GNU gettext systems run python scripts/oracle_gnu.py for a separate native-compiler check.
