"""End-to-end decision tests; the target bytes are the source of truth."""
import hashlib
import json
import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk.engine import EngineError, analyze, apply, seed_from_pot
from po_backport_desk.fixtures import catalogs


HEADER = (b'msgid ""\nmsgstr ""\n"Language: fr\\n"\n'
          b'"Content-Type: text/plain; charset=UTF-8\\n"\n'
          b'"Plural-Forms: nplurals=2; plural=(n>1);\\n"\n\n')


def one(translation="ancien", msgid="Harbor", *, context=None, heading=HEADER, flag=None):
    def quote(s):
        return json.dumps(s, ensure_ascii=False).encode()
    body = b"" if not flag else ("#, " + flag + "\n").encode()
    if context is not None:
        body += b"msgctxt " + quote(context) + b"\n"
    return heading + body + b"msgid " + quote(msgid) + b"\nmsgstr " + quote(translation) + b"\n"


def plural(values, *, heading=HEADER, word="pieces", flag=None):
    return (heading + (b"" if not flag else ("#, " + flag + "\n").encode()) +
            b'msgid "piece"\nmsgid_plural "' + word.encode() + b'"\n' +
            b"".join(f'msgstr[{i}] '.encode() + json.dumps(s,ensure_ascii=False).encode() + b'\n'
                     for i, s in enumerate(values)))


def decisions(report, outcomes=None):
    return {"review_id":report["review_id"], "choices":outcomes or {}}


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.c = catalogs()
        self.args = [self.c[name] for name in ("base","upstream","target")]
        self.scope = self.c["lts"]
        self.r = analyze(*self.args, scope=self.scope)

    def throws(self, code, fn, *args, **kwargs):
        with self.assertRaises(EngineError) as exc:
            fn(*args, **kwargs)
        self.assertEqual(exc.exception.code, code, exc.exception.to_dict())
        return exc.exception

    def test_classifications_never_choose_an_entry_by_default(self):
        self.assertEqual(self.r["counts"], {"candidate":3, "conflict":1, "blocked":2, "target_only":2,
                                            "unchanged":1, "out_of_scope":2})
        self.assertEqual(self.r["obsolete"]["target"], 1)
        self.assertNotIn("Retired terminal", [r["msgid"] for r in self.r["entries"]])
        out, proof = apply(*self.args, decisions(self.r), scope=self.scope)
        self.assertEqual(out, self.args[2])
        self.assertEqual(proof["applied"], [])
        self.assertTrue(proof["unchanged_bytes"])
        self.assertTrue(all(r["action"] == "skip" and r["decision_source"] == "default" for r in proof["results"]))

    def test_only_selected_directive_bytes_change_target_comments_eol_bom_final_newline_and_escapes_survive(self):
        target = b'\xef\xbb\xbf' + HEADER.replace(b"\n", b"\r\n") + (
            b'# translator\r\n#. public\r\n#: old.c:1\r\n#| msgid "Old"\r\n'
            b'msgctxt "button"\r\nmsgid "Har"\r\n"bor"\r\n'
            b'  msgstr   ""\r\n    "An"\r\n  "cien"  \r\n\r\n'
            b'#~ msgid "Archive"\r\n#~ msgstr "Historique"')
        b = one("Ancien", context="button")
        u = one('Port "Nord"\nà quai\\OK', context="button")
        r = analyze(b, u, target)
        selected = {r["entries"][0]["id"]:"take_upstream"}
        out, proof = apply(b, u, target, decisions(r, selected))
        new_literal = '"Port \\"Nord\\"\\nà quai\\\\OK"'.encode()
        self.assertEqual(out, target.replace(b'""\r\n    "An"\r\n  "cien"', new_literal))
        self.assertEqual(proof["output_sha256"], hashlib.sha256(out).hexdigest())
        self.assertEqual(r["entries"][0]["base"], ["Ancien"])

    def test_exact_identity_distinguishes_context_and_plural_does_not_guess_renames(self):
        base = one("x", context=None)
        incoming = one("y", context="")  # empty context is not absent context
        r = analyze(base, incoming, base)
        self.assertEqual(len(r["entries"]), 2)
        self.assertFalse(any("take_upstream" in e["actions"] for e in r["entries"]))
        z = plural(["a","b"])
        r = analyze(z, plural(["u","v"], word="different pieces"), z)
        self.assertEqual(r["counts"]["blocked"], 2)
        self.assertFalse(any("take_upstream" in e["actions"] for e in r["entries"]))

    def test_conflict_needs_opt_in_and_target_only_edits_cannot_be_overwritten(self):
        base, upstream, target = one("base"), one("port"), one("lts")
        r = analyze(base, upstream, target)
        e = r["entries"][0]
        self.assertEqual(e["status"], "conflict")
        self.assertEqual(apply(base, upstream, target, decisions(r))[0], target)
        self.assertEqual(apply(base, upstream, target, decisions(r,{e["id"]:"take_upstream"}))[0], upstream)
        r = analyze(base, base, target)
        self.assertEqual(r["entries"][0]["status"], "target_only")
        self.throws("forbidden_choice", apply, base, base, target, decisions(r,{e["id"]:"take_upstream"}))

    def test_only_changed_plural_slots_replaced_preserve_original_wrap_on_others(self):
        b = plural(["un seul", "plusieurs"])
        u = plural(["un seul", "beaucoup"])
        t = b.replace(b'msgstr[0] "un seul"', b'msgstr[0] ""\n"un "\n"seul"')
        r = analyze(b,u,t)
        out,_ = apply(b,u,t,decisions(r,{r["entries"][0]["id"]:"take_upstream"}))
        self.assertEqual(out, t.replace(b'msgstr[1] "plusieurs"', b'msgstr[1] "beaucoup"'))

    def test_all_four_inputs_including_nonsemantic_bytes_bind_choices(self):
        for i in range(4):
            raw = [*self.args, self.scope]
            raw[i] += b"# Note added during review\n"
            self.throws("stale_review", apply, *raw[:3], decisions(self.r), scope=raw[3])
        self.throws("stale_review", apply, *self.args, decisions(self.r))
        self.assertEqual(self.r, analyze(*self.args, scope=self.scope))

    def test_invalid_unknown_or_locked_choices_reject_the_entire_request(self):
        c = next(e for e in self.r["entries"] if e["status"] == "candidate")
        b = next(e for e in self.r["entries"] if e["status"] == "blocked")
        for inc, code in (({b["id"]:"take_upstream"},"forbidden_choice"),
                          ({"BAD":"skip"},"invalid_decision"),({c["id"]:"auto"},"forbidden_choice")):
            self.throws(code, apply, *self.args, decisions(self.r,inc), scope=self.scope)
        for d in ([], {"review_id":self.r["review_id"]}, {**decisions(self.r),"unexpected":0}):
            self.throws("invalid_decision", apply, *self.args, d, scope=self.scope)

    def test_receipt_is_detached_readable_and_distinguishes_default_skip_from_explicit_skip(self):
        c, d = [e for e in self.r["entries"] if e["status"] == "candidate"][:2]
        take = decisions(self.r, {c["id"]:"take_upstream", d["id"]:"skip"})
        _, proof = apply(*self.args,take,scope=self.scope)
        rows = {v["id"]: v for v in proof["results"]}
        self.assertEqual(len(rows), len(self.r["entries"]))
        self.assertEqual(rows[c["id"]]["reason"],c["reason"])
        self.assertEqual(rows[c["id"]]["context"],c["context"])
        self.assertEqual(rows[c["id"]]["msgid"], c["msgid"])
        self.assertEqual(rows[c["id"]]["decision_source"], "explicit")
        ah = hashlib.sha256(json.dumps(c["upstream"],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
        self.assertEqual(rows[c["id"]]["after_sha256"], ah)
        self.assertNotEqual(rows[c["id"]]["before_sha256"], ah)
        self.assertEqual(rows[d["id"]]["decision_source"], "explicit")
        self.assertEqual(rows[d["id"]]["action"], "skip")
        self.assertEqual(rows[d["id"]]["before_sha256"], rows[d["id"]]["after_sha256"])
        self.assertTrue(any(v["decision_source"]=="default" for v in rows.values()))
        self.assertNotIn("Imprimer le justificatif", json.dumps(proof, ensure_ascii=False))

    def test_fuzzy_in_any_side_and_incomplete_upstream_are_not_transferable(self):
        for index in range(3):
            all_inputs = [one("base"),one("changed"),one("base")]
            all_inputs[index] = all_inputs[index].replace(b'msgid "Harbor"', b'#, fuzzy\n\nmsgid "Harbor"')
            self.assertEqual(analyze(*all_inputs)["entries"][0]["status"],"blocked")
        b = plural(["a","b"])
        self.assertEqual(analyze(b,plural(["u",""]),b)["entries"][0]["status"],"blocked")

    def test_mismatched_format_flags_no_common_base_and_missing_exact_scope_are_blocked(self):
        b = one("b")
        self.assertEqual(analyze(b,one("u", flag="c-format"),b)["counts"]["blocked"],1)
        self.assertEqual(analyze(HEADER,one("u"),b)["counts"]["blocked"],1)
        self.assertEqual(analyze(b,one("u"),b,scope=one("",msgid="Other"))["counts"]["out_of_scope"],1)

    def test_seed_is_separate_empty_catalog_with_locale_arity_and_no_target_overwrite_rule(self):
        # French two-form template, four-form test locale. Include a fuzzy
        # header but a separate translator note/flag that must survive.
        base = plural(["a","b","c","d"],heading=HEADER.replace(b"nplurals=2; plural=(n>1)",
                              b"nplurals=4; plural=(n%4)").replace(b"Language: fr",b"Language: sl"))
        pot = plural(["",""]).replace(b'msgid ""', b'# translator note\n#, fuzzy, css-format\nmsgid ""',1)
        pot = pot.replace(b'charset=UTF-8',b'charset=CHARSET').replace(b'Language: fr',b'Language: ')
        before = pot[:]
        seed = seed_from_pot(pot,base)
        self.assertEqual(pot,before)
        self.assertIn(b'# translator note\n#, css-format\n',seed)
        self.assertIn(b'msgstr[3] ""',seed)
        r = analyze(base,base,seed)
        self.assertTrue(r["pristine_seed"])
        self.assertEqual(r["nplurals"],4)
        self.assertEqual(r["entries"][0]["status"],"candidate")
        out,proof = apply(base,base,seed,decisions(r,{r["entries"][0]["id"]:"take_upstream"}))
        self.assertIn(b'msgstr[3] "d"',out)
        self.assertFalse(analyze(base,base,out)["pristine_seed"])
        self.assertEqual(proof["applied_count"],1)
        changed = seed+b"# hand-edited\n"
        r = analyze(base,base,changed)
        self.assertFalse(r["pristine_seed"])
        self.assertEqual(r["entries"][0]["status"],"target_only")
        r = analyze(base,base,plural(["","","",""],heading=base.split(b'msgid "piece"')[0]))
        self.assertEqual(r["entries"][0]["status"],"target_only")

    def test_template_supports_standard_placeholder_header_and_rejects_nonempty_translations(self):
        p = plural(["",""]).replace(b'nplurals=2; plural=(n>1)',b'nplurals=INTEGER; plural=EXPRESSION')
        p = p.replace(b'charset=UTF-8',b'charset=CHARSET').replace(b'Language: fr',b'Language: ')
        seed = seed_from_pot(p,one())
        self.assertTrue(analyze(one(),one(),seed)["pristine_seed"])
        self.throws("not_a_template",seed_from_pot,one("secret"),one())
        self.throws("not_a_template",analyze,one(),one(),one(),scope=one("unexpected"))
        self.throws("missing_plural_rule",seed_from_pot,p,one(heading=HEADER.split(b'"Plural-Forms:')[0]+b"\n"))


if __name__=="__main__":
    unittest.main()
