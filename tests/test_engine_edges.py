"""Regression coverage for exact handoffs, plural conflicts and POT seeds."""
import hashlib
import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk._catalog import parse
from po_backport_desk.engine import EngineError, analyze, apply, seed_from_pot
from test_engine import HEADER, decisions, one, plural


def with_metadata(catalog, line):
    return catalog.replace(b"\n\n", b"\n" + line + b"\n\n", 1)


def marker_source_entries():
    marker = b'"X-PO-Backport-Seed-SHA256: ' + b"0" * 64 + b'\\n"\n'
    return {
        "msgid": b'msgid ""\n' + marker + b'msgstr ""\n',
        "msgctxt": b'msgctxt ""\n' + marker + b'msgid "Item"\nmsgstr ""\n',
        "msgid_plural": (b'msgid "Item"\nmsgid_plural ""\n' + marker +
                         b'msgstr[0] ""\nmsgstr[1] ""\n'),
    }


class HandoffEdgeTests(unittest.TestCase):
    def test_plural_conflict_requires_a_choice_for_the_complete_entry(self):
        base = plural(["old singular", "old plural"])
        upstream = plural(["new singular", "old plural"])
        target = plural(["old singular", "LTS plural"])
        report = analyze(base, upstream, target)
        row = report["entries"][0]
        self.assertEqual(row["status"], "conflict")
        for choices in ({}, {row["id"]: "skip"}):
            with self.subTest(choices=choices):
                output, receipt = apply(base, upstream, target, decisions(report, choices))
                self.assertEqual(output, target)
                self.assertEqual(receipt["applied_count"], 0)
        output, receipt = apply(
            base, upstream, target, decisions(report, {row["id"]: "take_upstream"})
        )
        self.assertEqual(output, upstream)
        self.assertEqual(receipt["applied"], [row["id"]])
        self.assertEqual(receipt["results"][0]["decision_source"], "explicit")

    def test_control_characters_roundtrip_without_changing_surrounding_bytes(self):
        base = one("old", msgid="Control")
        replacement = b'"\\001234\\177\\t\\n\\r\\a\\b\\v\\f\\"\\\\' + "é".encode() + b'"'
        upstream = HEADER + b'msgid "Control"\nmsgstr ' + replacement + b"\n"
        target = (b"\xef\xbb\xbf" + HEADER.replace(b"\n", b"\r\n") +
                  b'# translator note\rmsgid "Control"\r  msgstr  ""\r"old"  \t')
        report = analyze(base, upstream, target)
        output, _ = apply(
            base, upstream, target,
            decisions(report, {report["entries"][0]["id"]: "take_upstream"}),
        )
        expected = target.replace(b'""\r"old"', replacement)
        self.assertEqual(output, expected)
        self.assertEqual(
            parse(output).entries[(None, "Control", None)].values,
            ('\x01234\x7f\t\n\r\a\b\v\f"\\é',),
        )

    def test_decision_order_does_not_change_handoff_or_receipt(self):
        base = one("old A", msgid="A") + one("old B", msgid="B", heading=b"")
        upstream = one("new A", msgid="A") + one("new B", msgid="B", heading=b"")
        report = analyze(base, upstream, base)
        ids = [entry["id"] for entry in report["entries"]]
        forwards = {entry_id: "take_upstream" for entry_id in ids}
        backwards = {entry_id: "take_upstream" for entry_id in reversed(ids)}
        first = apply(base, upstream, base, decisions(report, forwards))
        second = apply(base, upstream, base, decisions(report, backwards))
        self.assertEqual(first, second)
        self.assertEqual(first[0], upstream)
        self.assertEqual(first[1]["applied"], ids)

    def test_a_forbidden_choice_rejects_a_batch_containing_a_valid_choice(self):
        base = one("old A", msgid="A") + one("old B", msgid="B", heading=b"")
        upstream = one("new A", msgid="A") + one("old B", msgid="B", heading=b"")
        target = one("old A", msgid="A") + one("LTS B", msgid="B", heading=b"")
        report = analyze(base, upstream, target)
        self.assertEqual([row["status"] for row in report["entries"]], ["candidate", "target_only"])
        choices = {row["id"]: "take_upstream" for row in report["entries"]}
        with self.assertRaises(EngineError) as error:
            apply(base, upstream, target, decisions(report, choices))
        self.assertEqual(error.exception.code, "forbidden_choice")
        self.assertEqual(apply(base, upstream, target, decisions(report))[0], target)

    def test_absent_and_explicit_empty_context_remain_separate_during_transfer(self):
        base = one("ordinary", msgid="Open") + one("contextual", msgid="Open", context="", heading=b"")
        upstream = one("new", msgid="Open") + one("contextual", msgid="Open", context="", heading=b"")
        report = analyze(base, upstream, base)
        self.assertEqual([row["status"] for row in report["entries"]], ["candidate", "unchanged"])
        output, _ = apply(
            base, upstream, base,
            decisions(report, {report["entries"][0]["id"]: "take_upstream"}),
        )
        self.assertEqual(output, upstream)
        self.assertEqual(parse(output).entries[("", "Open", None)].values, ("contextual",))


class SeedEdgeTests(unittest.TestCase):
    def test_seed_marker_text_in_another_metadata_value_is_not_a_marker(self):
        note = b'"X-Note: X-PO-Backport-Seed-SHA256: ' + b"0" * 64 + b'\\n"'
        pot = with_metadata(plural(["", ""]), note)
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                raw = pot.replace(b"\n", newline)
                output = seed_from_pot(raw, one())
                self.assertIn(note, output)
                self.assertEqual(parse(output).metadata["x-note"],
                                 "X-PO-Backport-Seed-SHA256: " + "0" * 64)
                self.assertTrue(analyze(one(), one(), output)["pristine_seed"])

    def test_seed_marker_lookup_ignores_multiline_source_fields(self):
        reference = one()
        for name, body in marker_source_entries().items():
            for newline in (b"\n", b"\r\n", b"\r"):
                with self.subTest(field=name, newline=newline):
                    # A BOM and a multibyte comment exercise byte-offset mapping
                    # from the header slice back into the complete catalog.
                    pot = b"\xef\xbb\xbf" + ("# Modèle\n".encode() + HEADER + body).replace(b"\n", newline)
                    source_bytes = body.replace(b"\n", newline)
                    output = seed_from_pot(pot, reference)
                    self.assertTrue(output.endswith(source_bytes))
                    self.assertEqual(tuple(parse(output).entries), tuple(parse(pot, template=True).entries))
                    report = analyze(reference, reference, output)
                    self.assertTrue(report["pristine_seed"])
                    handoff, receipt = apply(reference, reference, output, decisions(report))
                    self.assertEqual(handoff, output)
                    self.assertTrue(receipt["unchanged_bytes"])
                    self.assertTrue(analyze(reference, reference, handoff)["pristine_seed"])

    def test_source_marker_cannot_grant_pristine_status_without_a_header_marker(self):
        for name, body in marker_source_entries().items():
            with self.subTest(field=name):
                raw = HEADER + body
                # This marker would pass the whole-file checksum check if a
                # lookup outside header msgstr were accidentally reintroduced.
                raw = raw.replace(b"0" * 64, hashlib.sha256(raw).hexdigest().encode(), 1)
                self.assertNotIn("x-po-backport-seed-sha256", parse(raw).metadata)
                report = analyze(one(), one(), raw)
                self.assertFalse(report["pristine_seed"])
                self.assertEqual(apply(one(), one(), raw, decisions(report))[0], raw)

    def test_seed_preserves_non_ascii_newline_characters_inside_metadata_values(self):
        value = "first\u2028second\u0085third\vfourth\ffifth"
        note = ('"X-Note: first\u2028second\u0085third'.encode() +
                b'\\vfourth\\ffifth\\n"')
        pot = with_metadata(plural(["", ""]), note)
        output = seed_from_pot(pot, one())
        self.assertEqual(parse(output).metadata["x-note"], value)
        self.assertTrue(analyze(one(), one(), output)["pristine_seed"])

    def test_seed_keeps_existing_normalization_of_ascii_metadata_newlines(self):
        pot = with_metadata(plural(["", ""]), b'"X-Note: kept\\n"')
        expected = seed_from_pot(pot, one())
        for separator in (b"\\n", b"\\r\\n", b"\\r"):
            with self.subTest(separator=separator):
                metadata = pot.replace(b'\\n"', separator + b'"')
                self.assertEqual(seed_from_pot(metadata, one()), expected)

    def test_seed_marker_remains_bound_to_every_template_byte(self):
        output = seed_from_pot(plural(["", ""]), one())
        reference = plural(["one", "many"])
        pristine = analyze(reference, reference, output)
        self.assertTrue(pristine["pristine_seed"])
        self.assertEqual(pristine["entries"][0]["status"], "candidate")
        edited = output + b"# One new comment invalidates the original seed.\n"
        report = analyze(reference, reference, edited)
        self.assertFalse(report["pristine_seed"])
        self.assertEqual(report["entries"][0]["status"], "target_only")
        self.assertEqual(apply(reference, reference, edited, decisions(report))[0], edited)


if __name__ == "__main__":
    unittest.main()
