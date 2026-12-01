# PO Backport Desk

[简体中文](README.zh-CN.md) · [Watch a real backport](https://master-626.github.io/po-backport-desk/watch.html) · [Install v0.1.0](https://github.com/Master-626/po-backport-desk/releases/tag/v0.1.0) · [CI](https://github.com/Master-626/po-backport-desk/actions/workflows/ci.yml)

![An actual three-way French catalog review in PO Backport Desk](docs/media/cover.png)

A development branch has a better translation. Your LTS branch also has wording the support team asked to keep. **Bring back the first change without losing the second.** This single-user desktop workbench compares three gettext snapshots, lets a reviewer decide message by message, and writes a **new** PO alongside a handoff receipt. No translator account, Git remote, translation memory or running server outside your machine is needed.

## Take the first handoff

Download the application wheel and SHA256SUMS from the release, compare the wheel's SHA-256, then run in a Python 3.11+ virtual environment:

~~~sh
python -m pip install --no-index --no-deps ./po_backport_desk-0.1.0-py3-none-any.whl
po-backport -w local-desk demo
po-backport -w local-desk serve
~~~

Open **http://127.0.0.1:8766**. The supplied French ferry-terminal project has three straightforward upstream changes, one genuine conflict, LTS-only terminology, a fuzzy suggestion and a changed source message. Compare the two uses of “Open”: one is a file-menu command, the other a gate status. They must never exchange translations.

Nothing is selected implicitly. Inspect the three columns, choose the upstream wording on an eligible row or explicitly keep the target. Reload: the choices survive. Export under a new name; download the PO and its JSON receipt. Omitting a decision always keeps the target.

## Bring your own snapshots

| Input | Meaning |
|---|---|
| Base PO | Last mutually approved translation snapshot. “Approved” describes your team's process; no signature is verified here. |
| Upstream PO | Current translations from the development branch, in the same locale. |
| Target PO | Current LTS catalog, including target-only edits and comments. This is the byte-preservation baseline. |
| Optional scope POT | Restricts transferable messages to exact keys available on LTS. If your LTS has **only** a POT, see the seed command below. |

~~~sh
po-backport -w october init base.po upstream.po target.po --scope lts.pot
po-backport -w october review --status conflict
po-backport -w october review --query "Print receipt"
~~~

Inspect the returned review and entry IDs, then substitute them below:

~~~sh
po-backport -w october decide REVIEW_ID ENTRY_ID take_upstream
po-backport -w october export REVIEW_ID --name lts-october
po-backport -w october verify lts-october
~~~

For a batch of explicit decisions, use `po-backport -w october decisions decisions.json`, with a JSON object containing `review_id` and a `choices` map of entry IDs to `skip` or `take_upstream`. For a template-only target, `po-backport seed lts.pot upstream.po new-fr.po` creates a **new**, empty locale PO. Use it as the target in an ordinary review. This is not reconstruction of unknown LTS translations.

## What can move

The exact identity is **(context, singular source, plural source)**. Source changes, previous-msgid comments, similar spelling and identical English text under another context are never a match. A candidate still requires action. Both branches changed differently? A conflict must be inspected; no decision keeps LTS. Only LTS changed? Keep it. Fuzzy or incomplete donor translations cannot be promoted. Locale/plural-rule mismatches and malformed inputs stop the session instead of guessing.

Unchanged target spans retain their original bytes. Selected translation payloads may be re-escaped or use different wrapping; this is not preservation of the donor's typography. The example uses a CRLF target, an obsolete entry, translator comments and source homographs. See [engine, persistence and failure model](docs/architecture.md).

## Check it independently

The [worked fixture](examples/quayside) is original synthetic material. With the QA-only dependencies installed, run:

~~~sh
python -m pip install --require-hashes -r requirements-qa.lock
python examples/verify_handoff.py
~~~

Babel reads the exported PO and writes an MO. Python's GNUTranslations opens the binary and checks ten context/plural lookups. The script independently constructs the expected target bytes and compares the **entire output**, not just message counts. Linux CI also compiles the export using the real GNU `msgfmt --check --check-format`. Babel and GNU tools are not runtime dependencies.

[Build and install](docs/install.md) · [Why not Weblate or Pology?](docs/context.md) · [Privacy and supported use](SECURITY.md) · [Recorded walkthrough](https://master-626.github.io/po-backport-desk/watch.html). MIT. Created with AI assistance; published screenshots and video show the running application with synthetic data.
