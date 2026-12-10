"""Reject unsafe ambiguity; exercise actual PO strings and plural header grammar."""
import gettext
import itertools
import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk._catalog import parse
from po_backport_desk._plural import PluralError, evaluate, parse_rule
from po_backport_desk.engine import EngineError, analyze, seed_from_pot
from test_engine import HEADER, one, plural


class CatalogSyntax(unittest.TestCase):
    def assert_rejected(self, raw, code):
        with self.assertRaises(EngineError) as err:
            parse(raw, "test")
        self.assertEqual(err.exception.code, code, err.exception.to_dict())
        self.assertEqual(err.exception.to_dict()["source"],"test")

    def test_multiline_contexts_previous_obsolete_and_escaped_utf8_bytes(self):
        raw = (HEADER + b'#. keeper\n#| msgid "Old"\nmsgctxt ""\n"wid"\n"get"\nmsgid "One"\n'
               b'msgstr "\\303"\n"\\251"\n#~ msgid "Old"\n#~ msgstr "Retired"\n'
               b'msgid "Other"\nmsgstr "\\xC3\\xA9"')
        cat = parse(raw)
        self.assertEqual(cat.entries[("widget","One",None)].values,("é",))
        self.assertEqual(cat.entries[(None,"Other",None)].values,("é",))
        self.assertEqual(cat.obsolete_sections,1)
        self.assertEqual(len(cat.entries),2)

    def test_invalid_encoding_unsupported_syntax_and_malformed_strings_fail_closed(self):
        for tail, code in ((b'msgid "x"\nmsgstr "\xff"', "invalid_utf8"),
                           (b'msgid "x"\nmsgstr "\\xff"', "invalid_utf8"),
                           (b'msgid "x"\nmsgstr "\\777"',"invalid_escape"),
                           (b'msgid "x"\nmsgstr "\\0"',"invalid_escape"),
                           (b'msgid "x"\nmsgstr "\\u00e9"',"invalid_escape"),
                           (b'msgid "x"\nmsgstr "x"oops"',"invalid_literal"),
                           (b'msgid "x"\nmsgstr "unterminated',"invalid_literal"),
                           (b'msgid "x"\nmsgstr "\0"',"invalid_literal"),
                           (b'msgctxt "\\004"\nmsgid "key"\nmsgstr "x"',"invalid_identity"),
                           (b'domain "another-domain"\n',"unsupported_syntax")):
            with self.subTest(tail=tail):
                self.assert_rejected(HEADER + tail, code)
        self.assert_rejected(b'"stray"\n' + HEADER, "orphan_literal")

    def test_reject_duplicate_and_malformed_messages(self):
        for tail, code in ((b'msgid "x"\nmsgstr ""\nmsgid "x"\nmsgstr "other"', "duplicate_entry"),
                           (b'msgid "x"\nmsgstr ""\nmsgid "x"\nmsgid_plural "xx"\nmsgstr[0] ""\nmsgstr[1] ""',
                            "duplicate_entry"),
                           (b'msgid "x"\nmsgstr "1"\nmsgstr "2"',"invalid_entry"),
                           (b'msgctxt "button"\nmsgstr ""',"invalid_entry"),
                           (b'msgid "x"\nmsgstr[0] ""',"invalid_entry"),
                           (b'msgid "x"\nmsgid_plural ""\nmsgstr[0] ""',"invalid_plural"),
                           (b'msgid "x"\nmsgid_plural "y"\nmsgstr[0] ""\nmsgstr[2] ""',"invalid_entry"),
                           (b'msgid "x"\nmsgid_plural "y"\nmsgstr[0] ""',"invalid_plural_arity")):
            self.assert_rejected(HEADER + tail, code)

    def test_headers_require_translated_locale_utf8_and_consistent_metadata(self):
        self.assert_rejected(b'msgid "x"\nmsgstr "y"',"missing_header")
        self.assert_rejected(HEADER.replace(b"Language: fr",b"Language: "), "missing_locale")
        self.assert_rejected(HEADER.replace(b"Language: fr",b"Language: LANGUAGE"),"missing_locale")
        self.assert_rejected(HEADER.replace(b"Language: fr",b"bad header"),"invalid_header")
        self.assert_rejected(HEADER.replace(b"Language: fr",b"Language: fr\\nLANGUAGE: de"),"invalid_header")
        self.assert_rejected(HEADER.replace(b"charset=UTF-8",b"charset=windows-1252"),"unsupported_charset")
        self.assert_rejected(HEADER.replace(b"charset=UTF-8",b"charset="),"unsupported_charset")

    def test_locale_and_full_rule_comparison_are_conservative(self):
        for outside, code in ((HEADER.replace(b"Language: fr",b"Language: uk"),"incompatible_locale"),
                              (HEADER.replace(b"n>1",b"n!=1"),"incompatible_plural_rule"),
                              (HEADER.replace(b"n>1",b"n>1 && n!=9999997"),"incompatible_plural_rule")):
            with self.assertRaises(EngineError) as err:
                analyze(one(), one(), one(heading=outside))
            self.assertEqual(err.exception.code,code)
        a = HEADER.replace(b"Language: fr",b"Language: fr-FR")
        b = HEADER.replace(b"Language: fr",b"Language: fr_FR").replace(b"(n>1)",b"(((n > 1)))")
        self.assertEqual(analyze(one(heading=a),one(heading=b),one(heading=a))["counts"]["unchanged"],1)

    def test_no_translation_or_private_input_content_in_error_messages(self):
        raw = HEADER + b'msgid "PRIVATE_KEY"\nmsgstr "\\WRONG_PRIVATE_CELL"'
        with self.assertRaises(EngineError) as err:
            parse(raw,"input")
        self.assertNotIn("PRIVATE",str(err.exception.to_dict()))
        self.assertTrue(err.exception.line > 1)

    def test_seed_preserves_target_template_order_and_shrinks_slots_for_one_form_language(self):
        pot = (plural(["",""]) + b'#. sample preserved\r\nmsgctxt "menu"\r\nmsgid "Show"\r\nmsgstr ""\r\n'
                                 b'#~ msgid "Obsolete"\r\n#~ msgstr "Old"\r\n')
        ref = one(heading=HEADER.replace(b"nplurals=2; plural=(n>1)",b"nplurals=1; plural=0")
                                .replace(b"Language: fr",b"Language: ja"))
        po = seed_from_pot(pot, ref)
        self.assertNotIn(b'msgstr[1]',po)
        self.assertTrue(po.endswith(b'#~ msgid "Obsolete"\r\n#~ msgstr "Old"\r\n'))
        c = parse(po)
        self.assertEqual(list(c.entries),[(None,"piece","pieces"),("menu","Show",None)])
        self.assertEqual(c.locale,"ja")
        self.assertTrue(all(not s for row in c.entries.values() for s in row.values))


class PluralGrammar(unittest.TestCase):
    def test_real_rules_match_stdlib_oracle_for_bounded_cardinals(self):
        samples = [(1,"0"),(2,"(n != 1)"),(3,"n==1?0:n==2?1:2"),
                   (3,"n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2"),
                   (6,"n==0?0:n==1?1:n==2?2:n%100>=3&&n%100<=10?3:n%100>=11?4:5")]
        for arity, formula in samples:
            count, ast = parse_rule(f"nplurals={arity}; plural={formula};")
            # This independent comparison uses trusted, fixed formulas only.
            expected = gettext.c2py(formula)
            self.assertEqual(count,arity)
            for n in itertools.chain(range(351),[999,1000,10001,100001,1000001]):
                self.assertEqual(evaluate(ast,n),expected(n))

    def test_bad_tokens_arity_depth_empty_branches_and_range_are_rejected(self):
        for rule in ("", "nplurals=0; plural=0", "nplurals=33; plural=n", "nplurals=2; plural=2",
                     "nplurals=2; plural=n/(n-3)", "nplurals=2; plural=(n",
                     "nplurals=2; plural=n ?", "nplurals=2; plural=n ? 1 :",
                     "nplurals=2; plural=call(n)", "nplurals=2; plural=n ** n",
                     "nplurals=2; plural=n n", "nplurals=2; plural=n >>> 1",
                     "nplurals=2; plural="+"("*65+"n"+")"*65,
                     "nplurals=2; plural=12345678901234567890",
                     "nplurals=2; plural=" + "n+"*140+"0"):
            with self.subTest(rule=rule), self.assertRaises(PluralError):
                parse_rule(rule)

    def test_boolean_short_circuit_and_parentheses_are_structural(self):
        a = parse_rule("nplurals=2; plural=n!=0 && 10/n>1;")
        b = parse_rule("nplurals=2; plural=(((n != 0) && ((10 / n) > 1)));")
        self.assertEqual(a,b)
        self.assertEqual([evaluate(a[1], n) for n in (0,1,2,7)], [0,1,1,0])


if __name__=="__main__":
    unittest.main()
