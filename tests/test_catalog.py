"""PO whitespace, metadata boundaries and exact byte-splicing regressions."""
import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk._catalog import EngineError, parse
from po_backport_desk.engine import analyze, apply


HEADER = (
    b'msgid ""\nmsgstr ""\n'
    b'"Language: fr\\n"\n'
    b'"Content-Type: text/plain; charset=UTF-8\\n"\n'
    b'"Plural-Forms: nplurals=2; plural=(n > 1);\\n"\n\n'
)


class CatalogBoundaries(unittest.TestCase):
    def test_blank_lines_can_separate_directives_and_continuations(self):
        body = (
            b'msgctxt "harbor"\n\n'
            b'msgid "item"\n \t\n'
            b'msgid_plural "items"\n\n'
            b'msgstr[0] ""\n\n"un "\n\n"article"\n\n'
            b'msgstr[1] "des articles"\n\n'
        )
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                raw = (HEADER + body).replace(b"\n", newline)
                catalog = parse(raw)
                self.assertEqual(catalog.raw, raw)
                self.assertEqual(
                    catalog.entries[("harbor", "item", "items")].values,
                    ("un article", "des articles"),
                )

    def test_blank_lines_can_split_header_value_without_ending_the_header(self):
        raw = HEADER.replace(
            b'"Language: fr\\n"\n', b'"Language: fr\\n"\n \t\n'
        ) + b'msgid "Harbor"\nmsgstr "port"\n'
        catalog = parse(raw)
        self.assertEqual(catalog.locale, "fr")
        self.assertEqual(catalog.metadata["content-type"], "text/plain; charset=UTF-8")
        self.assertEqual(len(catalog.entries), 1)

    def test_whitespace_around_selected_translation_keeps_unrelated_target_bytes(self):
        base = HEADER + b'msgid "Harbor"\nmsgstr "Ancien"\n'
        upstream = base.replace(b'"Ancien"', b'"Nouveau"')
        wrapped = b'""\r\n \t\r\n  "An"\r\n\r\n"cien"'
        target = (
            b"\xef\xbb\xbf" + HEADER.replace(b"\n", b"\r\n")
            + b'# translator note\r\nmsgid "Harbor"\r\n \t\r\n'
            + b"  msgstr  " + wrapped + b" \t\r\n\r\n"
            + b'#~ msgid "Archive"\r\n#~ msgstr "Historique"'
        )
        report = analyze(base, upstream, target)
        decision = {"review_id": report["review_id"], "choices": {}}
        self.assertEqual(apply(base, upstream, target, decision)[0], target)
        decision["choices"][report["entries"][0]["id"]] = "take_upstream"
        output, _ = apply(base, upstream, target, decision)
        self.assertEqual(output, target.replace(wrapped, b'"Nouveau"'))

    def test_incomplete_entries_still_fail_after_blank_lines(self):
        for body in (b'msgid "x"\n\n', b'msgctxt "x"\n\n',
                     b'msgid "x"\n\nmsgid "y"\nmsgstr "z"'):
            with self.subTest(body=body):
                with self.assertRaises(EngineError) as caught:
                    parse(HEADER + body)
                self.assertEqual(caught.exception.code, "invalid_entry")

    def test_obsolete_flags_do_not_leak_into_adjacent_active_entries(self):
        raw = (
            HEADER + b'#, fuzzy, c-format\n\n'
            b'#~ msgid "Retired"\n#~ msgstr "Ancien"\n\n'
            b'msgid "Current"\nmsgstr "Actuel"\n\n'
            b'#= fuzzy\n\nmsgid "Pending"\nmsgstr "Brouillon"\n'
        )
        catalog = parse(raw)
        self.assertEqual(catalog.obsolete_sections, 1)
        self.assertEqual(catalog.entries[(None, "Current", None)].flags, set())
        self.assertEqual(catalog.entries[(None, "Pending", None)].flags, {"fuzzy"})

    def test_fuzzy_flags_stay_with_the_intended_entry_across_comments_and_blanks(self):
        raw = (
            b"#, fuzzy\n\n# header note\n" + HEADER
            + b"#, fuzzy\n\n#. reviewer note\n\n"
            + b'msgid "First"\nmsgstr "Premier"\n\n'
            + b'# next entry\n\nmsgid "Second"\nmsgstr "Deuxieme"\n\n'
            + b"#, fuzzy\n\n# third note\n\n"
            + b'msgid "Third"\nmsgstr "Troisieme"\n'
        )
        catalog = parse(raw)
        self.assertEqual(catalog.header.flags, {"fuzzy"})
        self.assertEqual(catalog.entries[(None, "First", None)].flags, {"fuzzy"})
        self.assertEqual(catalog.entries[(None, "Second", None)].flags, set())
        self.assertEqual(catalog.entries[(None, "Third", None)].flags, {"fuzzy"})
        upstream = raw.replace(b'"Premier"', b'"Nouveau"')
        report = analyze(raw, upstream, raw)
        first = next(entry for entry in report["entries"] if entry["msgid"] == "First")
        self.assertEqual(first["status"], "blocked")
        self.assertEqual(first["actions"], ["skip"])

    def test_context_separator_is_rejected_in_each_identity_component(self):
        for body in (
            b'msgctxt "a\\004b"\nmsgid "x"\nmsgstr "value"',
            b'msgid "a\\004b"\nmsgstr "value"',
            b'msgid "x"\nmsgid_plural "a\\004b"\nmsgstr[0] "one"\nmsgstr[1] "many"',
        ):
            with self.subTest(body=body):
                with self.assertRaises(EngineError) as caught:
                    parse(HEADER + body)
                self.assertEqual(caught.exception.code, "invalid_identity")


class HeaderBoundaries(unittest.TestCase):
    def test_control_and_unicode_separators_remain_inside_metadata_values(self):
        for literal, value in ((b"\\v", "\v"), (b"\\f", "\f"),
                               (b"\\034", "\x1c"), (b"\\035", "\x1d"),
                               (b"\\036", "\x1e"), ("\x85".encode(), "\x85"),
                               ("\u2028".encode(), "\u2028"),
                               ("\u2029".encode(), "\u2029")):
            with self.subTest(value=repr(value)):
                raw = HEADER.replace(
                    b'"Language: fr\\n"',
                    b'"Language: fr\\nX-Note: first' + literal + b'second\\n"',
                )
                catalog = parse(raw)
                self.assertEqual(catalog.metadata["x-note"], "first" + value + "second")
                self.assertEqual(catalog.locale, "fr")
                self.assertEqual(catalog.raw, raw)

    def test_unicode_separator_cannot_manufacture_a_language_header(self):
        raw = HEADER.replace(
            b'"Language: fr\\n"', '"X-Note: first\u2028Language: fr\\n"'.encode()
        )
        with self.assertRaises(EngineError) as caught:
            parse(raw)
        self.assertEqual(caught.exception.code, "missing_locale")

    def test_unicode_separator_cannot_manufacture_a_plural_header(self):
        raw = HEADER.replace(
            b'"Plural-Forms:', '"X-Note: first\u2028Plural-Forms:'.encode()
        ) + b'msgid "item"\nmsgid_plural "items"\nmsgstr[0] "un"\nmsgstr[1] "des"\n'
        with self.assertRaises(EngineError) as caught:
            parse(raw)
        self.assertEqual(caught.exception.code, "invalid_plural_arity")

    def test_decoded_ascii_line_endings_remain_compatible(self):
        for literal in (b"\\n", b"\\r\\n", b"\\r"):
            with self.subTest(literal=literal):
                raw = HEADER.replace(b"\\n", literal)
                catalog = parse(raw)
                self.assertEqual(catalog.locale, "fr")
                self.assertEqual(catalog.metadata["content-type"], "text/plain; charset=UTF-8")


if __name__ == "__main__":
    unittest.main()
