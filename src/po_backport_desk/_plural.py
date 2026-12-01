"""Bounded parser for the GNU plural expression language; no eval or compilation."""
import re


class PluralError(ValueError):
    pass


_TOKEN = re.compile(r"[0-9]+|n|\|\||&&|==|!=|<=|>=|[!<>+*/%?:()\-]")
_PREC = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4,
         "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}


def parse_rule(rule):
    m = re.fullmatch(r"\s*nplurals\s*=\s*([1-9][0-9]?)\s*;\s*plural\s*=\s*([^;]+?)\s*;?\s*", rule)
    if not m or int(m[1]) > 32 or len(m[2]) > 1024:
        raise PluralError()
    expr = m[2]
    tokens = []
    pos = 0
    while pos < len(expr):
        if expr[pos].isspace():
            pos += 1
            continue
        t = _TOKEN.match(expr, pos)
        if not t or len(t[0]) > 10:
            raise PluralError()
        tokens.append(t[0])
        pos = t.end()
    if not tokens or len(tokens) > 250:
        raise PluralError()
    tokens.append("$")
    i = 0

    def expr_at(level=0, depth=0):
        nonlocal i
        if depth > 45:
            raise PluralError()
        t = tokens[i]
        i += 1
        if t == "(":
            lhs = expr_at(0, depth + 1)
            if tokens[i] != ")":
                raise PluralError()
            i += 1
        elif t in ("!", "+", "-"):
            lhs = ("unary" + t, expr_at(7, depth + 1))
        elif t == "n" or t.isdigit():
            lhs = t if t == "n" else int(t)
        else:
            raise PluralError()
        while _PREC.get(tokens[i], -1) >= level:
            op = tokens[i]
            i += 1
            lhs = (op, lhs, expr_at(_PREC[op] + 1, depth + 1))
        if level == 0 and tokens[i] == "?":
            i += 1
            yes = expr_at(0, depth + 1)
            if tokens[i] != ":":
                raise PluralError()
            i += 1
            lhs = ("?", lhs, yes, expr_at(0, depth + 1))
        return lhs

    tree = expr_at()
    if tokens[i] != "$":
        raise PluralError()
    count = int(m[1])
    # A bounded sanity probe, not a proof about all integers. Equality between
    # catalogs compares the complete parsed expression, not probe results.
    for n in (*range(201), 1000, 10000, 1000000):
        if not 0 <= evaluate(tree, n) < count:
            raise PluralError()
    return count, tree


def evaluate(t, n):
    if type(t) is int:
        return t
    if t == "n":
        return n
    op = t[0]
    a = evaluate(t[1], n)
    if op == "?":
        return evaluate(t[2] if a else t[3], n)
    if op == "unary!":
        return int(not a)
    if op == "unary+":
        return a
    if op == "unary-":
        return -a
    if op == "||" and a:
        return 1
    if op == "&&" and not a:
        return 0
    b = evaluate(t[2], n)
    if op in ("||", "&&"):
        return int(bool(b))
    if op in ("/", "%"):
        if not b:
            raise PluralError()
        q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
        return q if op == "/" else a - q * b
    if op == "*":
        x = a * b
    elif op == "+":
        x = a + b
    elif op == "-":
        x = a - b
    else:
        return int({"==":a == b, "!=":a != b, "<":a < b, ">":a > b,
                    "<=":a <= b, ">=":a >= b}[op])
    if x.bit_length() > 63:
        raise PluralError()
    return x
