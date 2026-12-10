"""A byte-span parser for one UTF-8, single-domain GNU PO/POT catalog.

Unsupported syntax fails closed. Obsolete and previous strings are comments,
never match candidates. Only the active directive and continuation spans are
used during output splicing; no catalog serializer touches the LTS file.
"""
from dataclasses import dataclass
import re

from ._plural import PluralError, parse_rule


class EngineError(ValueError):
    def __init__(self, code, message, *, source=None, line=None):
        self.code = code
        self.source = source
        self.line = line
        super().__init__(message)

    def to_dict(self):
        return {k: v for k, v in {"code":self.code, "message":str(self), "source":self.source,
                                  "line":self.line}.items() if v is not None}


@dataclass
class Field:
    name: str
    value: bytearray
    start: int
    end: int
    line_start: int
    line: int
    newline: bytes


@dataclass
class Entry:
    context: str | None
    msgid: str
    plural: str | None
    values: tuple
    forms: list
    flags: set
    flag_rows: list


@dataclass
class Catalog:
    raw: bytes
    header: Entry
    metadata: dict
    entries: dict
    locale: str | None
    rule: tuple | None
    obsolete_sections: int = 0


_DIRECTIVE = re.compile(rb'(msgctxt|msgid_plural|msgid|msgstr(?:\[(?:0|[1-9][0-9]{0,2})\])?)[ \t]+')
_LINES = re.compile(rb'([^\r\n]*)(\r\n|\n|\r|$)')
_ESC = {ord(k): v for k, v in {'a':7, 'b':8, 't':9, 'n':10, 'v':11, 'f':12, 'r':13,
                                '"':34, "'":39, '?':63, '\\':92}.items()}


def _literal(s, error):
    if len(s) < 2 or not s.startswith(b'"') or not s.endswith(b'"'):
        error("invalid_literal", "Expected one double-quoted PO string.")
    i, end, parts = 1, len(s) - 1, bytearray()
    while i < end:
        ch = s[i]
        i += 1
        if ch == 34 or ch == 0:
            error("invalid_literal", "Unescaped quote or NUL in PO string.")
        if ch != 92:
            parts.append(ch)
            continue
        if i == end:
            error("invalid_escape", "Unterminated escape in PO string.")
        ch = s[i]
        i += 1
        if ch in _ESC:
            parts.append(_ESC[ch])
        elif 48 <= ch <= 55:
            start = i - 1
            while i < min(end, start + 3) and 48 <= s[i] <= 55:
                i += 1
            value = int(s[start:i], 8)
            if not 0 < value < 256:
                error("invalid_escape", "Octal escape does not encode a nonzero byte.")
            parts.append(value)
        elif ch == ord('x'):
            start = i
            while i < end and chr(s[i]) in "0123456789abcdefABCDEF":
                i += 1
            digits = s[start:i].lstrip(b'0')
            if not 0 < len(digits) <= 2:
                error("invalid_escape", "Hexadecimal escape does not encode a nonzero byte.")
            parts.append(int(digits, 16))
        else:
            error("invalid_escape", "Unsupported escape in PO string.")
    return parts


def _header_map(value, error):
    result = {}
    # Preserve support for ASCII line endings without treating other control
    # characters or Unicode separators inside a value as metadata boundaries.
    for line in re.split(r"\r\n|\r|\n", value):
        if not line.strip():
            continue
        if ":" not in line:
            error("invalid_header", "Malformed catalog metadata line.")
        name, data = line.split(":", 1)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) or name.lower() in result:
            error("invalid_header", "Invalid or duplicate catalog metadata field.")
        result[name.lower()] = data.strip()
    return result


def parse(data, source="catalog", template=False):
    number = 0

    def error(code, message):
        raise EngineError(code, message, source=source, line=number or None)

    if not isinstance(data, bytes):
        error("invalid_input", "Pass a UTF-8 catalog as bytes.")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        error("invalid_utf8", "Catalog must be encoded in UTF-8.")
    if b"\0" in data:
        error("invalid_literal", "NUL bytes are not accepted in a PO file.")
    start = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    fields, flags, flag_rows, entries, prefixes = [], set(), [], {}, set()
    header = None
    fingerprints = 0

    def finish():
        nonlocal fields, flags, flag_rows, header
        if not fields:
            return
        names = [f.name for f in fields]
        values = []
        for f in fields:
            try:
                values.append(f.value.decode("utf-8"))
            except UnicodeDecodeError:
                error("invalid_utf8", "Escaped bytes did not form a UTF-8 string.")
        idx = 0
        context = None
        if names[idx] == "msgctxt":
            context = values[idx]
            idx += 1
        if idx == len(names) or names[idx] != "msgid":
            error("invalid_entry", "Active entry is missing its msgid.")
        msgid = values[idx]
        idx += 1
        plural = None
        if idx < len(names) and names[idx] == "msgid_plural":
            plural = values[idx]
            idx += 1
            if not plural or not msgid:
                error("invalid_plural", "A plural entry must have two nonempty source strings.")
        forms = fields[idx:]
        wanted = ["msgstr"] if plural is None else [f"msgstr[{i}]" for i in range(len(forms))]
        if not forms or names[idx:] != wanted:
            error("invalid_entry", "Missing, unordered, duplicate or incompatible translation forms.")
        if not msgid and (context is not None or plural is not None):
            error("invalid_header", "An empty msgid is reserved for the catalog header.")
        if any(v is not None and "\x04" in v for v in (context, msgid, plural)):
            error("invalid_identity", "Entry identity contains the reserved gettext context separator.")
        prefix = (context, msgid)
        if prefix in prefixes:
            error("duplicate_entry", "Duplicate active context/msgid identity in this catalog.")
        prefixes.add(prefix)
        item = Entry(context, msgid, plural, tuple(values[idx:]), forms, flags, flag_rows)
        if not msgid:
            if entries:
                error("invalid_header", "The active header must precede other entries.")
            header = item
        else:
            entries[(context, msgid, plural)] = item
        fields, flags, flag_rows = [], set(), []

    for number, m in enumerate(_LINES.finditer(data, start), 1):
        raw, newline = m.group(1), m.group(2)
        if not raw and not newline and m.start() == len(data):
            break
        s = raw.strip(b" \t")
        offset = m.start() + len(raw) - len(raw.lstrip(b" \t"))
        if not s:
            # PO whitespace may separate directives or continuation strings.
            # The next entry/comment or EOF, rather than a blank, ends an entry.
            # Pending fuzzy flags also stay conservative across blank lines.
            continue
        if s.startswith(b"#"):
            finish()
            if s.startswith(b"#~"):
                flags, flag_rows = set(), []
                if re.match(rb"#~\s+msgid\s", s):
                    fingerprints += 1
            elif s.startswith((b"#,", b"#=")):
                flags.update(name.strip() for name in s[2:].decode("utf-8").split(",") if name.strip())
                flag_rows.append((m.start(), m.end(), raw, newline))
            continue
        if s.startswith(b'"'):
            if not fields:
                error("orphan_literal", "Continuation string has no active directive.")
            fields[-1].value.extend(_literal(s, error))
            fields[-1].end = offset + len(s)
            continue
        token = _DIRECTIVE.match(s)
        if not token:
            error("unsupported_syntax", "Expected a supported single-domain PO directive.")
        name = token[1].decode()
        if fields and name in ("msgid", "msgctxt") and any(f.name.startswith("msgstr") for f in fields):
            finish()
        fragment = s[token.end():]
        fields.append(Field(name, _literal(fragment, error), offset + token.end(),
                            offset + len(s), m.start(), number, newline))
    finish()
    if header is None:
        error("missing_header", "A catalog header entry is required.")
    number = header.forms[0].line
    meta = _header_map(header.values[0], error)
    if "content-type" in meta:
        charset = re.search(r'(?:^|;)\s*charset\s*=\s*"?([^;"\s]+)', meta["content-type"], re.I)
        permitted = ("utf-8", "utf8", "charset") if template else ("utf-8", "utf8")
        if re.search(r"(?:^|;)\s*charset\b", meta["content-type"], re.I) and charset is None:
            error("unsupported_charset", "The declared catalog charset is malformed.")
        if charset is not None and charset[1].lower() not in permitted:
            error("unsupported_charset", "Only UTF-8 PO files are accepted.")
    locale = meta.get("language", "")
    if not template and (not re.fullmatch(r"[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,8})*(?:@[A-Za-z0-9_-]+)?", locale)
                         or locale.upper() == "LANGUAGE"):
        error("missing_locale", "Set an explicit valid Language header in each translated catalog.")
    rule = None
    if not template and "plural-forms" in meta:
        try:
            rule = parse_rule(meta["plural-forms"])
        except (PluralError, RecursionError):
            error("invalid_plural_rule", "Malformed or unsupported Plural-Forms expression.")
    for item in entries.values():
        number = item.forms[0].line
        if template:
            if any(item.values):
                error("not_a_template", "POT scope/seed must have empty active translations.")
        elif item.plural is not None and (rule is None or len(item.values) != rule[0]):
            error("invalid_plural_arity", "Plural form indexes do not match the declared nplurals.")
    return Catalog(data, header, meta, entries, locale or None, rule, fingerprints)
