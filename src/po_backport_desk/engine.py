"""Review and byte-preserving, opt-in transfer for gettext LTS backports.

Public functions are pure: inputs are immutable bytes, never file paths.
A trusted base is supplied by the operator; SHA-256 binds a review to bytes
but does not authenticate their author or provide cryptographic signatures.
"""
import hashlib
import json
import re

from ._catalog import EngineError, parse


STATUSES = ("candidate", "conflict", "unchanged", "target_only", "blocked", "out_of_scope")
_PROTOCOL = "po-backport-desk/1"
_SEED_FIELD = "X-PO-Backport-Seed-SHA256"
_SEED_RE = re.compile(
    rb'(?:\A|[\r\n])[ \t]*"X-PO-Backport-Seed-SHA256: ([0-9a-f]{64})\\n"'
    rb'[ \t]*(?=[\r\n]|\Z)'
)
_ZERO = b"0" * 64


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _locale(value):
    return value.replace("-", "_").lower()


def _quote(value):
    # No universal escapes: GNU PO uses UTF-8 bytes and C string escapes.
    chars = {'\\':'\\\\', '"':'\\"', '\t':'\\t', '\r':'\\r', '\n':'\\n',
             '\a':'\\a', '\b':'\\b', '\v':'\\v', '\f':'\\f'}
    return ('"' + "".join(chars.get(c, c if ord(c) >= 32 and ord(c) != 127 else
                                   "\\" + format(ord(c), "03o")) for c in value) + '"').encode("utf-8")


def _splice(data, edits):
    chunks, at = [], 0
    for start, end, replacement in sorted(edits):
        if not at <= start <= end <= len(data):
            raise EngineError("invalid_span", "Translation edit spans overlap or fall outside the catalog.")
        chunks += [data[at:start], replacement]
        at = end
    chunks.append(data[at:])
    return b"".join(chunks)


def _seed_slot(target):
    field = target.header.forms[0]
    # Marker-shaped source strings must never participate in seed recognition.
    header_bytes = target.raw[field.start:field.end]
    matches = list(_SEED_RE.finditer(header_bytes))
    if len(matches) != 1:
        return None
    start, end = matches[0].span(1)
    return field.start + start, field.start + end


def _pristine_seed(target):
    slot = _seed_slot(target)
    if slot is None:
        return False
    i, j = slot
    return (not any(any(e.values) for e in target.entries.values())
            and target.raw[i:j].decode() == _sha(target.raw[:i] + _ZERO + target.raw[j:]))


def _classify(key, b, u, t, scope, pristine):
    if scope is not None and key not in scope.entries:
        return "out_of_scope", "No exact key in the supplied LTS template."
    if t is None:
        return "blocked", "No exact LTS entry. Entries are never inserted by transfer."
    if u is None:
        if b is None:
            return "target_only", "This entry exists only on the LTS branch."
        return "blocked", "No exact approved-upstream key. Renames are not guessed."
    if any(e is not None and "fuzzy" in e.flags for e in (b, u, t)):
        return "blocked", "A matching active entry is marked fuzzy."
    if u.values == t.values:
        return "unchanged", "The target already has this translation."
    if not all(u.values):
        return "blocked", "The upstream translation is empty or only partially translated."
    if {f for f in t.flags if f.endswith("-format")} != {f for f in u.flags if f.endswith("-format")}:
        return "blocked", "Source-format flags differ. Review compatibility outside this transfer."
    if pristine:
        return "candidate", "New, empty PO seeded from the LTS template; confirm this exact upstream translation."
    if b is None:
        return "blocked", "There is no common approved base for this exact key."
    if u.values == b.values:
        return "target_only", "Only the target translation changed; preserve the LTS edit."
    if t.values == b.values:
        return "candidate", "Only upstream changed since the common base."
    return "conflict", "Both branches changed. Keep the LTS text or explicitly take the upstream version."


def _review(base, upstream, target, scope):
    a, b, c = [parse(raw, name) for raw, name in ((base, "base"), (upstream, "upstream"), (target, "target"))]
    sc = None if scope is None else parse(scope, "scope", template=True)
    if len({_locale(x.locale) for x in (a, b, c)}) != 1:
        raise EngineError("incompatible_locale", "All three translated catalogs must have matching Language headers.")
    if a.rule != b.rule or b.rule != c.rule:
        raise EngineError("incompatible_plural_rule", "All translated catalogs must declare matching plural rules.")
    hashes = {name: _sha(raw) if raw is not None else None for name, raw in
              (("base", base), ("upstream", upstream), ("target", target), ("scope", scope))}
    token = _sha(_canonical([_PROTOCOL, hashes]))
    keys = dict.fromkeys((*c.entries, *b.entries, *a.entries))
    entries = []
    counts = dict.fromkeys(STATUSES, 0)
    pristine = _pristine_seed(c)
    for key in keys:
        x, y, z = a.entries.get(key), b.entries.get(key), c.entries.get(key)
        status, reason = _classify(key, x, y, z, sc, pristine)
        counts[status] += 1
        row = {"id": _sha(_canonical(key)), "context": key[0], "msgid": key[1], "plural": key[2],
               "status": status, "reason": reason,
               "actions": ["skip", "take_upstream"] if status in ("candidate", "conflict") else ["skip"],
               "flags": {name: sorted(entry.flags) if entry else [] for name,entry in
                         (("base",x),("upstream",y),("target",z))}}
        row.update({name: list(entry.values) if entry else None for name,entry in
                   (("base",x),("upstream",y),("target",z))})
        entries.append(row)
    report = {"protocol": _PROTOCOL, "review_id": token, "hashes": hashes, "locale": c.locale,
              "nplurals": c.rule[0] if c.rule else None, "pristine_seed": pristine, "entries": entries,
              "counts": counts, "obsolete": {name: cat.obsolete_sections for name, cat in
                                           (("base",a),("upstream",b),("target",c))}}
    return report, c


def analyze(base, upstream, target, *, scope=None):
    """Profile a three-way review without selecting any entry for transfer."""
    return _review(base, upstream, target, scope)[0]


def apply(base, upstream, target, decision, *, scope=None):
    """Return (output_bytes, receipt). Omitted choices always preserve target.

    The decision is {"review_id": report["review_id"], "choices":
    {entry_id: "take_upstream" | "skip"}}. An unknown ID/action, blocked
    transfer, or any change in input bytes (including comments) fails closed.
    """
    report, cat = _review(base, upstream, target, scope)
    if not isinstance(decision, dict) or set(decision) != {"review_id", "choices"}:
        raise EngineError("invalid_decision", "Expected a review ID and an explicit choices object.")
    if decision["review_id"] != report["review_id"]:
        raise EngineError("stale_review", "Catalog bytes or scope changed. Inspect again before applying choices.")
    choices = decision["choices"]
    records = {entry["id"]: entry for entry in report["entries"]}
    if not isinstance(choices, dict) or any(not isinstance(k, str) or k not in records for k in choices):
        raise EngineError("invalid_decision", "Decision contains an unknown entry or invalid choices object.")
    for key, choice in choices.items():
        if choice not in records[key]["actions"]:
            raise EngineError("forbidden_choice", "This decision is not allowed for that entry.")
    edits, applied, expectations = [], [], {}
    for row in report["entries"]:
        if choices.get(row["id"]) != "take_upstream":
            continue
        key = (row["context"], row["msgid"], row["plural"])
        dest = cat.entries[key]
        applied.append(row["id"])
        expectations[key] = tuple(row["upstream"])
        for field, before, after in zip(dest.forms, dest.values, row["upstream"], strict=True):
            if before != after:
                edits.append((field.start, field.end, _quote(after)))
    out = _splice(target, edits)
    # Parse the exact bytes we hand off and verify every active translation.
    check = parse(out, "output")
    if (tuple(check.entries) != tuple(cat.entries) or check.header.values != cat.header.values or
            any(v.values != expectations.get(k, cat.entries[k].values) for k, v in check.entries.items())):
        raise EngineError("roundtrip_failed", "Generated catalog failed the translation round trip.")
    # Detached reviewer-readable outcomes. Original-source keys are deliberate;
    # translation values and private local paths are not included. A null
    # before/after hash denotes an absent entry, not an empty translation.
    results = []
    for row in report["entries"]:
        identifier = row["id"]
        choice = choices.get(identifier, "skip")
        before = row["target"]
        after = row["upstream"] if choice == "take_upstream" else before
        outcome = {k: row[k] for k in ("id", "context", "msgid", "plural", "status", "reason")}
        outcome.update(action=choice, decision_source="explicit" if identifier in choices else "default",
                       before_sha256=_sha(_canonical(before)) if before is not None else None,
                       after_sha256=_sha(_canonical(after)) if after is not None else None)
        results.append(outcome)
    receipt = {"protocol": _PROTOCOL, "results": results, "counts": report["counts"], "locale":report["locale"], "review_id": report["review_id"], "hashes": report["hashes"],
               "decision_sha256": _sha(_canonical(decision)), "output_sha256": _sha(out),
               "applied": applied, "applied_count": len(applied), "skipped_count": len(records)-len(applied),
               "unchanged_bytes": out == target}
    return out, receipt


def seed_from_pot(pot, language_po):
    """Create a NEW empty locale catalog. Never edits the template/reference.

    Carry template order, strings, comments and obsolete bytes; replace only
    the header value, template header fuzzy flag, and plural slots as needed.
    The content-bound seed marker stops granting fresh-seed semantics after
    any edit, so later target-only decisions remain protected.
    """
    template, locale = parse(pot, "template", template=True), parse(language_po, "locale")
    if any(e.plural is not None for e in template.entries.values()) and locale.rule is None:
        raise EngineError("missing_plural_rule", "The locale reference needs a plural rule to seed plural entries.")
    header = template.header.forms[0]
    nl = header.newline or b"\n"
    # Preserve Unicode/control characters inside values, retaining the existing
    # normalization of CR, LF and CRLF metadata separators.
    original = re.split(r"\r\n|\r|\n", template.header.values[0])
    if original[-1] == "":
        original.pop()
    replace = {"language": ("Language", locale.locale), "content-type": ("Content-Type", "text/plain; charset=UTF-8")}
    if locale.rule:
        replace["plural-forms"] = ("Plural-Forms", locale.metadata["plural-forms"])
    new_lines = []
    for line in original:
        name = line.partition(":")[0].lower()
        if name == _SEED_FIELD.lower():
            raise EngineError("already_seeded", "A generated locale catalog is not a source template.")
        if name in replace:
            label, value = replace.pop(name)
            new_lines.append(f"{label}: {value}")
        elif name != "plural-forms":
            new_lines.append(line)
    new_lines.extend(f"{label}: {value}" for label, value in replace.values())
    new_lines.append(_SEED_FIELD + ": " + _ZERO.decode())
    header_value = b'""' + nl + nl.join(_quote(s+"\n") for s in new_lines)
    edits = [(header.start, header.end, header_value)]
    for start, end, raw, row_nl in template.header.flag_rows:
        stripped = raw.lstrip(b" \t")
        flags = [f.strip() for f in stripped[2:].split(b",") if f.strip()]
        if b"fuzzy" in flags:
            keep = [f for f in flags if f != b"fuzzy"]
            prefix = raw[:len(raw)-len(stripped)] + stripped[:2]
            edits.append((start, end, prefix + b" " + b", ".join(keep) + row_nl if keep else b""))
    for entry in template.entries.values():
        if entry.plural is None or len(entry.forms) == locale.rule[0]:
            continue
        first, last = entry.forms[0], entry.forms[-1]
        row_nl = first.newline or nl
        forms = row_nl.join(f'msgstr[{i}] ""'.encode() for i in range(locale.rule[0]))
        edits.append((first.line_start, last.end, forms))
    out = _splice(pot, edits)
    cat = parse(out, "seed")
    i, j = _seed_slot(cat) or (None,None)
    if i is None:
        raise EngineError("seed_failed", "Cannot bind the newly created template seed.")
    out = out[:i] + _sha(out).encode() + out[j:]
    if not _pristine_seed(parse(out, "seed")):
        raise EngineError("seed_failed", "Seed could not be independently re-opened.")
    return out
