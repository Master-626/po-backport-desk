# Focused maintenance change set, version 2

This patch is based on the supplied `po-backport-desk-src.zip`. Apply its files
at the repository root. It contains changed/new text files only, with no wrapper
directory. This is the complete replacement for the first changes ZIP, including
all earlier changes; it can be applied directly to the original source archive.
**Files to delete: none.**

## Version 2 review follow-up

1. **Explicit header-only seed lookup and regressions.** `_seed_slot()` now
   searches `target.raw[field.start:field.end]`, the header `msgstr` byte slice,
   and maps the digest offsets back to the complete catalog. Two new tests cover
   marker-shaped multiline `msgid`, `msgctxt` and `msgid_plural` continuations,
   LF/CRLF/CR, BOM/multibyte offsets, pristine reopening and a source-only marker
   that must not grant pristine status. The specific reported failure did not
   reproduce in v1: its `finditer(raw, start, end)` call was already bounded.
   This change makes that guarantee explicit and protects it with regressions.
2. **pytest 8 compatibility.** Lower `minversion` from `9.0` to `8.0`. The full
   suite is verified using pytest 8.0.0; the lightweight CI's existing simple
   pinned `ruff==0.14.10 pytest==9.0.2` installation is retained.
3. **Clean-checkout parent/child import consistency.** Reproduced v1's nine
   failures (seven CLI tests and two store crash tests) with no installed package
   and no `PYTHONPATH`. `tests/_support.py` now enables source imports for bare
   unittest discovery and supplies each CLI/store child process with an explicit
   environment. Absolute package/source prefixes precede the existing
   `PYTHONPATH`, which is retained verbatim; paths are joined using `os.pathsep`.
   A source checkout puts `src` first. Installed-wheel unittest runs keep the
   selected wheel first, followed by `src`, so child imports match their parent.
   Three tests check inherited-path retention, empty paths, environment isolation
   and package identity from a working directory outside the checkout. Remove
   the lightweight workflow's `PYTHONPATH` override so CI exercises this behavior.
4. **LF-only release checksums.** Confirmed the writer already uses
   `write_text(..., encoding="ascii", newline="\n")`; no production change was
   required. Strengthen the raw-byte release test to reject CR bytes and require
   a final LF, alongside the existing complete digest/manifest comparison.

The original installed-wheel workflow, action SHAs and hash-locked requirements
remain unchanged. No development lock file or runtime dependency is added.

## Demonstrated bugs fixed

### 1. Physical blank lines prematurely ended valid PO entries

With an ordinary valid catalog header, this entry previously raised
`invalid_entry`:

```po
msgid "Harbor"

msgstr "port"
```

A blank line between `msgstr ""` and its next quoted continuation instead raised
`orphan_literal`. The existing parser now keeps the entry open across physical
blank lines. Next-entry/comment boundaries and EOF still complete the entry,
and incomplete or conflicting directives still fail. Translation spans retain
their existing representation.

Regression coverage in `tests/test_catalog.py` exercises singular/plural fields,
header continuations, LF/CRLF/CR physical lines, fuzzy-flag boundaries, and an
exact-byte handoff with BOM, indentation, obsolete content and no final newline.

The [GNU gettext PO-format manual](https://www.gnu.org/software/gettext/manual/gettext.pdf#page=33)
permits white lines outside strings.

### 2. Unicode/control characters were mistaken for metadata boundaries

A header value containing the actual UTF-8 U+2028 character, represented in
Python notation as `"X-Note: first\u2028second\n"`, previously raised
`invalid_header`. A value containing `"X-Note: first\u2028Language: fr\n"` could
even manufacture an apparently separate Language field. These examples describe
decoded strings; `\u` is not being added as a supported PO escape.

`_header_map()` and template seeding used `str.splitlines()`, which recognizes
Unicode separators and several control characters as new lines. They now split
only at ASCII CR/LF boundaries. Ordinary decoded LF, CRLF and the application's
legacy CR-only metadata behavior remain compatible. Seeding preserves the
unusual characters inside their original metadata values.

`tests/test_catalog.py` covers retained values and rejects manufactured locale
and plural fields. `tests/test_engine_edges.py` covers seed preservation and
existing ASCII metadata normalization. GNU's
[`po_header_field()` implementation](https://sources.debian.org/src/gettext/0.19.2-1/gettext-tools/libgettextpo/gettext-po.c/)
uses LF boundaries rather than Unicode line splitting; the existing broader CR
handling is retained here for compatibility.

### 3. Marker text in an unrelated header value broke template seeding

A valid POT metadata field constructed as
`"X-Note: X-PO-Backport-Seed-SHA256: " + "0" * 64 + "\n"` previously made
`seed_from_pot()` raise `seed_failed`. Its text matched the marker search as well
as the actual generated marker, leaving two apparent matches.

The marker matcher now recognizes the complete standalone marker line emitted
by the seed generator. The unrelated value stays intact, the new seed verifies
as pristine, and any later byte edit still invalidates that status. The
regression covers LF, CRLF and CR physical lines.

## One small feature: resume only undecided entries

```sh
po-backport -w local-desk review --undecided
po-backport -w local-desk review --undecided --status conflict
po-backport -w local-desk review --undecided --status candidate --query "file-menu"
```

`--undecided` excludes entries with either explicit saved choice (`skip` or
`take_upstream`). It combines with the existing status/query filters. Only the
`entries` array is filtered; whole-review counts, choices, exports, review ID,
and all default CLI output remain unchanged. Reading the view does not write a
decision. Four CLI integration tests exercise initial/default equivalence,
both decision types, combined filters, persistent choices, read-only behavior
and an uninitialized workspace.

## Test and packaging maintenance

- Add 44 unittest-compatible test methods, bringing the suite from 37 to 81.
  New coverage includes plural precedence, associativity, booleans,
  short-circuiting, signed intermediate division/remainder, grammar/resource
  bounds, overflow, complete-entry plural conflicts, context identity,
  forbidden batch choices and deterministic receipts. The plural evaluator and
  conflict policy had no demonstrated defect and remain unchanged.
- Correct the old orphan-literal fixture: a quoted string after a blank line can
  legally continue the header. The new fixture places the orphan before any
  directive. Rename the test helper that shadowed `unittest.TestCase.fail` so a
  failing assertion reports normally instead of raising a helper-signature
  `TypeError`.
- Allow the required `CHANGES.md` in the release script's existing root-file
  allowlist. Without this adjustment, committing this patch would make source
  packaging fail with `ValueError: Unexpected tracked member CHANGES.md`.
  Two offline tests exercise actual ZIP writes and digest checks while replacing
  only Git reads and the wheel-build subprocess; disallowed files remain blocked.
- Make only the import/lambda cleanups required by Ruff. Keep the existing
  compact statement style (`E701` and `E702` are the only global exemptions).
  Intentional test-bootstrap side-effect imports have local `F401` annotations.

## CI and compatibility

The original `.github/workflows/ci.yml`, its action SHAs, and both hash-locked
requirements files are byte-for-byte unchanged. Its installed-wheel,
Ubuntu/Windows, GNU gettext and Chromium checks remain in place.

The separate `.github/workflows/quality.yml` runs on every push and pull request
with Ubuntu/Python 3.11 and 3.13. It reuses the existing pinned checkout/setup
action SHAs, installs only `ruff==0.14.10` and `pytest==9.0.2`, runs `ruff check .`
and `python -m pytest`, without installing the application or exporting
`PYTHONPATH`. The tests prepare their own child environments. Neither check
suppresses failures. Ruff/pytest configuration lives
in `pyproject.toml`; no runtime or project optional dependency was added.

Workspace/store formats, web routes and schemas, protocol/version, receipt
shape and ordinary CLI defaults are unchanged. `_plural.py`, `store.py`,
`web.py`, all static assets, fixture PO/POT files and the handoff verifier remain
byte-identical to the supplied archive. No existing binary file is modified.

## Verification performed

Tests ran locally on Linux using Python 3.11.18 and 3.13.5, with `PYTHONPATH`
unset. Clean environments contained only the development check tools, with no
installed application: Python 3.11 used pytest 8.0.0, and Python 3.13 used the
workflow-pinned pytest 9.0.2. Bare pytest and unittest discovery both passed.

The wheel was also rebuilt with the unchanged hash-locked build tools and
installed with dependencies disabled into separate environments. Installed-wheel
unittest and handoff verification were repeated there. The import-identity test
checks that child processes load the same package location as their parent.

| Command | Python 3.11.18 | Python 3.13.5 |
|---|---|---|
| `ruff check .` | Passed | Passed |
| Bare `pytest`, clean checkout | 81 passed (pytest 8.0.0) | 81 passed (pytest 9.0.2) |
| `python -m unittest discover -s tests`, clean checkout | 81 passed | 81 passed |
| `python -m unittest discover -s tests`, installed wheel | 81 passed | 81 passed |
| `python examples/verify_handoff.py` | Passed | Passed |
| `po-backport --version` | `0.1.0` | `0.1.0` |

Additional checks:

- `python -m build --wheel --no-isolation` passed; every packaged source/static
  file matches the maintained tree and the wheel declares no runtime dependencies.
- The handoff verifier applied three candidates, passed all ten GNUTranslations
  context/plural lookups, and matched the complete expected output bytes. Its
  output SHA-256 is
  `5692748229b98cc7661b1f22a54ce0ada5243f86e4ab4f5e843a8b659819a002`.
- Compared the original and maintained implementations for all 81 combinations
  of omitted/skip/take choices over the demo's three candidates and one conflict:
  all PO bytes, complete receipt objects and the review report match. The normal
  seed bytes also match, including twelve physical-newline/BOM/EOF variants.
- Reproduced the parser/header/marker failures against the untouched original
  implementation before accepting the fixes.

Windows, native GNU `msgfmt` and Chromium were not executed locally. Their
existing CI gates remain intact; the new tests use portable standard-library
facilities and require no network, browser, Git or build package to run.

## Every changed or new file

| File | Why |
|---|---|
| `.github/workflows/quality.yml` | Add separate push/PR Ruff and pytest gates on Ubuntu/Python 3.11 and 3.13 using pinned action SHAs; exercise a clean checkout without a PYTHONPATH override. |
| `CHANGES.md` | Document failing cases, the feature, compatibility evidence, verification, every file and the empty deletion list. |
| `README.md` | Improve setup, review/status semantics, byte-preservation limits, development checks, feature examples and a short Chinese summary; document clean-checkout/pytest 8 support and retain existing links/image reference. |
| `README.zh-CN.md` | Keep Chinese setup, plural/conflict semantics, undecided filtering and clean-checkout verification instructions consistent. |
| `pyproject.toml` | Configure Ruff and pytest with minimum pytest 8.0, without adding runtime dependencies. |
| `scripts/build_release.py` | Allow the required root changes manifest and split imports for Ruff; preserve the existing packaging process. |
| `scripts/oracle_gnu.py` | Split the existing multi-module import for Ruff; retain oracle behavior. |
| `src/po_backport_desk/_catalog.py` | Accept physical blank lines within entries and keep Unicode/control metadata characters within their values. |
| `src/po_backport_desk/cli.py` | Add the opt-in, read-only `review --undecided` filter. |
| `src/po_backport_desk/engine.py` | Restrict generated seed-marker recognition to an explicit header slice and preserve metadata characters during seeding. |
| `tests/_support.py` | Enable clean-checkout unittest imports and build portable child environments that preserve the selected package and inherited paths. |
| `tests/test_catalog.py` | Add 11 parser, metadata, flag, identity and exact-byte regressions; load shared import setup. |
| `tests/test_cli.py` | Add four real CLI tests for undecided filtering, split imports for Ruff, and pass an explicit package-aware child environment. |
| `tests/test_engine.py` | Load the shared import setup before product imports so standalone unittest discovery works without installation. |
| `tests/test_engine_edges.py` | Add 11 handoff, plural-conflict, identity, decision and seed regressions, including marker-shaped source continuations; load shared import setup. |
| `tests/test_engine_syntax.py` | Correct the orphan fixture/helper, remove two unused imports and load shared import setup. |
| `tests/test_plural.py` | Add 13 direct tests for existing plural evaluation and parser limits and load shared import setup without changing the evaluator. |
| `tests/test_release.py` | Add two portable tests for manifest inclusion, real archive/digest output, explicit LF-only checksum bytes and retained release rejection. |
| `tests/test_store.py` | Load shared import setup and pass the package-aware environment to both real crash-test subprocesses. |
| `tests/test_test_support.py` | Add three tests for path retention, environment isolation and identical parent/child package resolution outside the checkout. |
| `tests/test_web.py` | Replace one assigned lambda with an equivalent local function for Ruff and load shared import setup; retain HTTP coverage. |

## Suggested PR metadata

**PR title:** Fix PO metadata and seed edge cases; add undecided review and CI checks

**One-line repository description:** Offline three-way GNU gettext backport review with explicit decisions, byte-preserving PO handoffs, and a local web workbench.

**Files to delete:** None.
