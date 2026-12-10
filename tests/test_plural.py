"""Direct, dependency-free checks for the bounded plural-expression language."""

import unittest

import _support  # noqa: F401 - enable clean-checkout imports for unittest
from po_backport_desk._plural import PluralError, evaluate, parse_rule


def expression(text, count=32):
    return parse_rule(f"nplurals={count}; plural={text};")[1]


class PluralExpressionTests(unittest.TestCase):
    def test_precedence_and_left_associative_arithmetic(self):
        examples = (
            ("2 + 3 * 4", 14),
            ("(2 + 3) * 4", 20),
            ("15 / 2 % 4", 3),
            ("12 - 3 - 2", 7),
            ("16 / 4 / 2", 2),
            ("1 || 0 && 0", 1),
            ("2 < 3 == 1", 1),
            ("3 > 2 > 1", 0),
            ("!1 == 0", 1),
            ("!0 + 1", 2),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(evaluate(expression(text), 0), expected)

    def test_decimal_literals_do_not_become_octal(self):
        self.assertEqual(evaluate(expression("010"), 0), 10)
        self.assertEqual(evaluate(expression("0000000000"), 0), 0)

    def test_ternaries_associate_right_and_allow_nested_true_arms(self):
        examples = (
            ("n == 0 ? 0 : n == 1 ? 1 : n == 2 ? 2 : 3", [0, 1, 2, 3]),
            ("n ? n > 1 ? 2 : 1 : 0", [0, 1, 2, 2]),
            ("n == 0 || n == 1 ? 1 : 2", [1, 1, 2, 2]),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                tree = expression(text, 4)
                self.assertEqual([evaluate(tree, n) for n in range(4)], expected)

    def test_logical_results_are_zero_or_one_instead_of_operand_values(self):
        examples = (
            ("n && 7", [0, 1, 1]),
            ("n || 7", [1, 1, 1]),
            ("!n", [1, 0, 0]),
            ("!!n", [0, 1, 1]),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                tree = expression(text, 2)
                self.assertEqual([evaluate(tree, n) for n in (0, 1, 20)], expected)

    def test_short_circuit_and_both_ternary_arms_guard_division_by_zero(self):
        examples = (
            ("n != 0 && 10 / n > 1", [0, 1, 1, 0]),
            ("n == 0 || 10 / n > 1", [1, 1, 1, 0]),
            ("n == 0 ? 1 : 10 / n > 1", [1, 1, 1, 0]),
            ("n != 0 ? 10 / n > 1 : 1", [1, 1, 1, 0]),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                tree = expression(text, 2)
                self.assertEqual([evaluate(tree, n) for n in (0, 1, 2, 10)], expected)

    def test_unreachable_arithmetic_is_not_evaluated(self):
        for text, expected in (
            ("0 && 1 / 0", 0),
            ("1 || 1 / 0", 1),
            ("1 ? 0 : 9999999999 * 9999999999", 0),
            ("0 ? 1 / 0 : 1", 1),
        ):
            with self.subTest(text=text):
                tree = expression(text, 2)
                self.assertEqual(evaluate(tree, 0), expected)

    def test_signed_intermediate_division_truncates_toward_zero(self):
        # The evaluator deliberately uses C-style truncation rather than Python's
        # floor division; subtraction can produce these intermediate values.
        examples = (
            ("(0 - 7) / 3 + 3", 1),
            ("7 / (0 - 3) + 3", 1),
            ("(0 - 7) / (0 - 3)", 2),
            ("(0 - 7) % 3 + 3", 2),
            ("7 % (0 - 3)", 1),
            ("(0 - 7) % (0 - 3) + 3", 2),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(evaluate(expression(text), 0), expected)

    def test_arity_includes_one_and_the_supported_maximum(self):
        one = parse_rule("nplurals=1; plural=0;")
        many = parse_rule("nplurals=32; plural=n % 32;")
        self.assertEqual(one[0], 1)
        self.assertEqual(many[0], 32)
        self.assertEqual([evaluate(many[1], n) for n in (0, 31, 32, 63)], [0, 31, 0, 31])

    def test_parenthesis_depth_boundary(self):
        self.assertEqual(evaluate(expression("(" * 45 + "0" + ")" * 45), 0), 0)
        with self.assertRaises(PluralError):
            expression("(" * 46 + "0" + ")" * 46)

    def test_token_boundary_and_overlong_literals(self):
        # 250 tokens are allowed; the adjacent 251-token expression is rejected.
        self.assertEqual(evaluate(expression("!0+" + "0+" * 123 + "0"), 0), 1)
        for text in ("0+" * 125 + "0", "00000000000"):
            with self.subTest(text=text), self.assertRaises(PluralError):
                expression(text)

    def test_character_limit_applies_even_when_token_count_is_small(self):
        with self.assertRaises(PluralError):
            expression("(" + " " * 1024 + "0)")

    def test_arithmetic_bounds_are_checked_before_final_modulo(self):
        self.assertEqual(evaluate(expression("9000000000 * 1000000000 % 2", 2), 0), 0)
        for text in (
            "9999999999 * 9999999999 % 2",
            "(9000000000 * 1000000000 + 9000000000 * 1000000000) % 2",
            "(0 - 9999999999 * 9999999999) % 2",
            "1 / 0",
            "1 % 0",
        ):
            with self.subTest(text=text), self.assertRaises(PluralError):
                expression(text, 2)

    def test_malformed_grammar_reports_plural_error(self):
        for text in (
            "()", "n ? : 0", "n ? 0 :", "n ? 0", "n : 0", "(n))",
            "n(1)", "n, 1", "n = 1", "n & 1", "n | 1", "n [0]",
            "0x10", "1.0", "1e2", "\u0661", "n; plural=0", "__import__('os')",
        ):
            with self.subTest(text=text), self.assertRaises(PluralError):
                expression(text)


if __name__ == "__main__":
    unittest.main()
