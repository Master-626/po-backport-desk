# PO Backport Desk

[简体中文](README.zh-CN.md) · [Watch a real backport](https://master-626.github.io/po-backport-desk/watch.html) · [Install v0.1.0](https://github.com/Master-626/po-backport-desk/releases/tag/v0.1.0) · [CI](https://github.com/Master-626/po-backport-desk/actions/workflows/ci.yml) · [Lint and tests](https://github.com/Master-626/po-backport-desk/actions/workflows/quality.yml)

![An actual three-way French catalog review in PO Backport Desk](docs/media/cover.png)

A development branch has a better translation. Your LTS branch also has wording the support team asked to keep. **Bring back the first change without losing the second.** This single-user desktop workbench compares three gettext snapshots, lets a reviewer decide message by message, and writes a **new** PO alongside a handoff receipt. No translator account, Git remote, translation memory or running server outside your machine is needed.

**Python 3.11+ · standard-library runtime · local browser workbench and CLI · UTF-8 GNU PO/POT files.** Each workspace stores one set of input snapshots and its explicit review choices. The browser server listens on `127.0.0.1`; the CLI also works without starting it.

## Take the first handoff

Download the application wheel and SHA256SUMS from the release, compare the wheel's SHA-256, then run in a Python 3.11+ virtual environment:

~~~sh
python -m pip install --no-index --no-deps ./po_backport_desk-0.1.0-py3-none-any.whl
po-backport -w local-desk demo
po-backport -w local-desk serve
~~~

Working from a checkout or source ZIP? Follow [Development and verification](#development-and-verification) to install the current source first, then run the same `demo` and `serve` commands. `python -m po_backport_desk` is also available wherever the `po-backport` command is shown.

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

To resume an unfinished review, add `--undecided`:

~~~sh
po-backport -w october review --undecided
po-backport -w october review --undecided --status conflict
po-backport -w october review --undecided --status candidate --query "file-menu"
~~~

An explicit `skip` is a completed decision, so both `skip` and `take_upstream` rows disappear from this view. The flag filters only `entries`: the review ID, whole-review `counts`, saved `choices` and `exports` retain their existing meanings. It does not save or change a choice. Query matching is case-insensitive over context and singular source text; omit `--undecided` to see decided rows again.

Inspect the returned review and entry IDs, then substitute them below:

~~~sh
po-backport -w october decide REVIEW_ID ENTRY_ID take_upstream
po-backport -w october export REVIEW_ID --name lts-october
po-backport -w october verify lts-october
~~~

For a batch of explicit decisions, use `po-backport -w october decisions decisions.json`, with a JSON object containing `review_id` and a `choices` map of entry IDs to `skip` or `take_upstream`. For a template-only target, `po-backport seed lts.pot upstream.po new-fr.po` creates a **new**, empty locale PO. Use it as the target in an ordinary review. This is not reconstruction of unknown LTS translations.

Use a new workspace for a different set of snapshots. Export names are immutable and case-insensitive: choose a new name for another handoff. `recover` removes abandoned staging after an interrupted write; it keeps published choices and exports.

## What can move

The exact identity is **(context, singular source, plural source)**. Absent and explicitly empty contexts are distinct. Source changes, previous-msgid comments, similar spelling and identical English text under another context are never a match.

| Status | Meaning | Available choices |
|---|---|---|
| `candidate` | Only upstream changed, or this is a verified empty template seed. | Explicitly take upstream or skip. |
| `conflict` | Both branches changed to different translations. | Explicitly take the complete upstream entry or skip. |
| `unchanged` | The target already contains the upstream translation. | Skip. |
| `target_only` | Only LTS changed, or the key exists only on LTS. | Skip; retain LTS. |
| `blocked` | Missing exact keys/base, fuzzy entries, incomplete donor forms, or incompatible format flags. | Skip; investigate outside the transfer. |
| `out_of_scope` | The exact key is absent from the supplied LTS POT. | Skip. |

Omitting a choice always preserves the target. A plural entry is one decision covering all its forms; changes to different forms on the two branches still count as a conflict. Locale/plural-rule mismatches and malformed inputs stop the session before a handoff is written.

Unchanged target spans retain their original bytes. Selected translation payloads may be re-escaped or use different wrapping; this is not preservation of the donor's typography. The example uses a CRLF target, an obsolete entry, translator comments and source homographs. See [engine, persistence and failure model](docs/architecture.md).

The parser accepts UTF-8 single-domain catalogs, including a UTF-8 BOM and LF, CRLF or CR physical line endings. Unsupported syntax or encodings fail explicitly. Each imported catalog is limited to 4 MiB. Format flags must agree, but placeholder correctness and translation quality still require independent review and validation.

## Check it independently

The [worked fixture](examples/quayside) is original synthetic material. With the QA-only dependencies installed, run:

~~~sh
python -m pip install --require-hashes -r requirements-qa.lock
python examples/verify_handoff.py
~~~

Babel reads the exported PO and writes an MO. Python's GNUTranslations opens the binary and checks ten context/plural lookups. The script independently constructs the expected target bytes and compares the **entire output**, not just message counts. Linux CI also compiles the export using the real GNU `msgfmt --check --check-format`. Babel and GNU tools are not runtime dependencies.

## Development and verification

From the repository root, create and activate a virtual environment (`python -m venv .venv`; use `.venv/bin/activate` on POSIX or `.venv\Scripts\Activate.ps1` on PowerShell). Install the locked build/QA tools and the source package, then the separate development checks:

~~~sh
python -m pip install --require-hashes -r requirements-build.lock -r requirements-qa.lock
python -m pip install --no-build-isolation --no-deps -e .
python -m pip install ruff==0.14.10 pytest==9.0.2
ruff check .
python -m pytest
python -m unittest discover -s tests
python examples/verify_handoff.py
~~~

The tests use `unittest.TestCase` and run without network access after setup. They cover parser spans and metadata, plural grammar and arithmetic, conflict choices, byte-exact handoffs, CLI filtering, store recovery, real loopback HTTP requests and release packaging. Release packaging unit tests substitute Git/wheel subprocesses; they exercise real archive writes and digests.

For tests alone, the application does not need to be installed: with Ruff and pytest **8.0 or later** available, run `ruff check .`, `pytest` and `python -m unittest discover -s tests` from a clean checkout. No manual `PYTHONPATH` is needed. The shared test helper makes source imports available to unittest and child processes. When unittest is testing an installed wheel, child processes use that same wheel. The independent handoff verifier above still needs the installed application and Babel.

The existing `ci.yml` continues to build and install the wheel using hash-locked tools, run the suite on Ubuntu/Python 3.11 and Windows/Python 3.12, and perform GNU gettext and Chromium checks. The separate `quality.yml` runs Ruff and pytest on Ubuntu/Python 3.11 and 3.13 for every push and pull request. It installs only Ruff and pytest and exercises a clean checkout without a `PYTHONPATH` override. Ruff checks all Python files; its configuration retains the existing compact statement style without disabling correctness/import checks.

## 中文简介

这是一个本地运行的 GNU gettext PO 译文三方回移工具：比较共同基线、开发分支和 LTS 目录，逐条确认后导出新 PO 与审核报告。未作决定时保留目标文件，未修改的字节保持原样；复数条目按全部形式一起审核。需要 Python 3.11+，运行时仅使用标准库。使用 `review --undecided` 可继续处理尚未明确选择的条目，也可叠加状态和文本筛选。完整说明见 [简体中文文档](README.zh-CN.md)。

[Build and install](docs/install.md) · [Why not Weblate or Pology?](docs/context.md) · [Privacy and supported use](SECURITY.md) · [Recorded walkthrough](https://master-626.github.io/po-backport-desk/watch.html). MIT. Created with AI assistance; published screenshots and video show the running application with synthetic data.
