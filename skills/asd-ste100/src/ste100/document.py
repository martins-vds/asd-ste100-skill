"""Source-mapped Markdown regions and Issue 9 counting units."""

import re
from dataclasses import dataclass, field

from markdown_it import MarkdownIt


@dataclass
class Region:
    start: int
    text: str
    kind: str = "paragraph"
    text_type: str = "descriptive"
    list_id: int | None = None


@dataclass
class Document:
    text: str
    regions: list[Region] = field(default_factory=list)
    exclusions: list[dict] = field(default_factory=list)
    unsupported: list[dict] = field(default_factory=list)

    def position(self, start, end=None):
        return {
            "start": start, "end": start if end is None else end,
            "line": self.text.count("\n", 0, start) + 1,
            "column": start - self.text.rfind("\n", 0, start),
        }


def _parse_plain_text(doc, text):
    for match in re.finditer(r"\S(?:.*?)(?=\n\s*\n|\Z)", text, re.DOTALL):
        doc.regions.append(Region(match.start(), match.group()))
    if re.search(r"(?m)^ {0,3}(?:[-*+•]|[0-9]+[.)]|[A-Za-z][.)]) +", text):
        doc.unsupported.append({"start": 0, "end": len(text),
                                "kind": "plain-text-list-layout-use-markdown"})


def _line_starts(text):
    starts = [0]
    for line in text.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    return starts


def _record_block(doc, token, starts):
    if token.type not in {"fence", "code_block", "html_block", "hr"} or not token.map:
        return
    begin, finish = (starts[n] for n in token.map)
    item = {"start": begin, "end": finish, "kind": token.type}
    if token.type == "html_block":
        doc.unsupported.append(item)
    else:
        doc.exclusions.append(item)


def _map_inline_code(doc, raw, begin, finish, cursor):
    opener = re.search(r"`+", raw[cursor:])
    if opener:
        start = cursor + opener.start()
        after_opener = cursor + opener.end()
        closer = next((match for match in re.finditer(r"`+", raw[after_opener:])
                       if len(match.group()) == len(opener.group())), None)
        if closer:
            cursor = after_opener + closer.end()
            doc.exclusions.append({"start": begin + start, "end": begin + cursor,
                                   "kind": "inline-code"})
            return cursor
    doc.unsupported.append({"start": begin, "end": finish, "kind": "unmapped-inline-code"})
    return cursor


def _map_inline_child(doc, child, raw, begin, finish, masked, cursor):
    if child.type == "link_open" and child.attrGet("title"):
        doc.unsupported.append({"start": begin, "end": finish, "kind": "link-title-prose"})
    if child.type == "code_inline":
        return _map_inline_code(doc, raw, begin, finish, cursor)
    if child.type not in {"text", "html_inline", "image"}:
        return cursor
    content = child.content
    index = raw.find(content, cursor) if content else cursor
    if index < 0:
        doc.unsupported.append({"start": begin, "end": finish,
                                "kind": "unmapped-inline-content"})
        return cursor
    cursor = index + len(content)
    if child.type == "text":
        masked[index:cursor] = content
    else:
        doc.unsupported.append({"start": begin + index, "end": begin + cursor,
                                "kind": child.type})
    return cursor


def _inline_kind(stack, lists):
    if "heading_open" in stack:
        return "heading"
    if any(kind in stack for kind in ("th_open", "td_open")):
        return "cell"
    return "item" if lists else "paragraph"


def _record_inline_region(doc, raw, begin, finish, masked, kind, lists):
    if not any(not char.isspace() for char in masked):
        return
    visible = "".join(masked)
    left = len(visible) - len(visible.lstrip())
    right = len(visible.rstrip())
    doc.regions.append(Region(begin + left, visible[left:right], kind,
                              list_id=lists[-1] if lists else None))
    if kind == "paragraph" and re.search(r"(?m)^ {0,3}(?:[A-Za-z][.)]|•) +", raw):
        doc.unsupported.append({"start": begin, "end": finish,
                                "kind": "non-Markdown-list-layout"})


def _map_inline_children(doc, token, raw, begin, finish, masked, cursor):
    for child in token.children or []:
        cursor = _map_inline_child(doc, child, raw, begin, finish, masked, cursor)
    return cursor


def _record_inline(doc, text, token, starts, stack, lists, table_cursors):
    if token.type != "inline" or not token.map:
        return
    begin, finish = (starts[n] for n in token.map)
    raw = text[begin:finish]
    masked = ["\n" if char == "\n" else " " for char in raw]
    kind = _inline_kind(stack, lists)
    is_cell = kind == "cell"
    cursor = table_cursors.get((begin, finish), 0) if is_cell else 0
    cursor = _map_inline_children(doc, token, raw, begin, finish, masked, cursor)
    _record_inline_region(doc, raw, begin, finish, masked, kind, lists)
    if is_cell:
        table_cursors[begin, finish] = cursor


def _close_token(token, stack, lists):
    if token.nesting != -1:
        return
    if token.type in {"bullet_list_close", "ordered_list_close"}:
        lists.pop()
    if stack:
        stack.pop()


def _parse_markdown(doc, text):
    parser = MarkdownIt("commonmark").enable("table")
    starts = _line_starts(text)
    stack, lists, table_cursors = [], [], {}
    list_serial = 0
    for token in parser.parse(text):
        if token.nesting == 1:
            stack.append(token.type)
            if token.type in {"bullet_list_open", "ordered_list_open"}:
                list_serial += 1
                lists.append(list_serial)
        _record_block(doc, token, starts)
        _record_inline(doc, text, token, starts, stack, lists, table_cursors)
        _close_token(token, stack, lists)


def _assign_region_types(doc, text_type, sections):
    for region in doc.regions:
        region.text_type = text_type
        if text_type == "mixed":
            matches = [section for section in sections or []
                       if section["start"] <= region.start and
                       region.start + len(region.text.rstrip()) <= section["end"]]
            region.text_type = matches[0]["text_type"] if len(matches) == 1 else "unclassified"


def parse_document(text, text_type, fmt="text", sections=None):
    doc = Document(text)
    if fmt == "text":
        _parse_plain_text(doc, text)
    else:
        _parse_markdown(doc, text)
    _assign_region_types(doc, text_type, sections)
    return doc


@dataclass
class Count:
    words: int
    inner: list[tuple[int, int, str]]
    ambiguous: list[str]


# Count units, not NLP tokens. Named units require reviewed source annotations.
UNIT = re.compile(
    r"""[^\W_]+(?:[-\u2010\u2011'\u2019][^\W_]+)*(?:\.[^\W_]+)*\.?""", re.UNICODE
)
NUMBER_PATTERN = r"[+-]?\d+(?:[.,]\d+)*(?:\s*/\s*\d+(?:[.,]\d+)*|[-\u2010\u2011]\d+(?:[.,]\d+)*)*"
NUMBER_UNIT = re.compile(
    r"(?<!\w)" + NUMBER_PATTERN + r"\s*(?:degrees?\s+(?:Celsius|Fahrenheit)|"
    r"kilograms?|milligrams?|grams?|millimeters?|centimeters?|meters?|kilometers?|"
    r"milliliters?|liters?|seconds?|minutes?|hours?|volts?|amperes?|watts?|ohms?|"
    r"pounds?|inches|inch|feet|foot|a\.m\.|p\.m\.|°\s*[CF]|Ω|mm|cm|km|m|kg|mg|g|"
    r"ms|s|Hz|kHz|MHz|V|kV|A|mA|W|kW|N|Nm|Pa|kPa|MPa|psi|bar|"
    r"ml|mL|L|l|ft|in|lb|rpm|%)(?!\w)"
)
NUMBER = re.compile(r"(?<!\w)" + NUMBER_PATTERN + r"(?!\w)")
NUMBERED_IDENTIFIER = re.compile(r"\bNo\.\s+\d+(?:-\d+)*\b")
QUOTE = re.compile(r'"[^"\n]+"|“[^”\n]+”')


def _mask_nested_sentence_punctuation(text):
    masked = list(text)
    depth = 0
    quoted = False
    for index, char in enumerate(text):
        if char in {'"', "“", "”"}:
            quoted = not quoted
        if char == "(":
            depth += 1
        if (depth or quoted) and char in ".!?":
            masked[index] = "x"
        if char == ")" and depth:
            depth -= 1
    return "".join(masked)


def sentence_spans(text, nlp=None):
    """Keep punctuation inside parentheses/quotes from ending the outer sentence."""
    value = _mask_nested_sentence_punctuation(text)
    if nlp is not None:
        return [(s.start_char, s.end_char) for s in nlp(value).sents if s.text.strip()]
    return [m.span() for m in re.finditer(r"[^.!?]+[.!?]?", value) if m.group().strip()]


def _parenthetical_spans(text):
    inner = []
    spans = []
    ambiguous = []
    depth = 0
    for index, char in enumerate(text):
        if char == "(":
            if depth == 0:
                opening = index
            depth += 1
        elif char == ")":
            if depth == 0:
                ambiguous.append("Unmatched closing parenthesis.")
                continue
            depth -= 1
            if depth == 0:
                spans.append((opening, index + 1))
                content = text[opening + 1:index]
                if len(UNIT.findall(content)) > 1:
                    inner.append((opening + 1, index, content))
    if depth:
        ambiguous.append("Unclosed parenthesis.")
    return spans, inner, ambiguous


def _quotation_ambiguities(text):
    ambiguous = []
    if text.count('"') % 2 or text.count("“") != text.count("”"):
        ambiguous.append("Unbalanced quotation marks.")
    return ambiguous


def _annotation_units(text, annotations):
    spans = []
    opaque = []
    for annotation in annotations or []:
        start, end = annotation["start"], annotation["end"]
        if not (0 <= start < end <= len(text)):
            raise ValueError("Counting annotation lies outside its sentence.")
        spans.append((start, end))
        opaque.append((start, end))
    return spans, opaque


def _without_opaque_inner(inner, opaque):
    return [(start, end, content) for start, end, content in inner
            if not any(a <= start and end <= b for a, b in opaque)]


def _number_spans(text):
    return [(match.start(), match.end()) for pattern in
            (NUMBER_UNIT, NUMBERED_IDENTIFIER, NUMBER) for match in pattern.finditer(text)]


def _accepted_spans(spans, ambiguous):
    accepted = []
    # Earlier outer units take priority; competing overlaps need review.
    for start, end in sorted(spans, key=lambda span: (span[0], -span[1])):
        overlaps = any(start < other_end and end > other_start
                       for other_start, other_end in accepted)
        if overlaps:
            contained = any(other_start <= start and end <= other_end
                            for other_start, other_end in accepted)
            if not contained:
                ambiguous.append("Overlapping counting units.")
            continue
        accepted.append((start, end))
    return accepted


def _mask_counting_spans(text, spans, ambiguous):
    accepted = _accepted_spans(spans, ambiguous)
    masked = list(text)
    for start, end in accepted:
        masked[start:end] = "X" + " " * (end - start - 1)
    return masked


def count_words(text, annotations=None):
    """Mask count units while retaining offsets; keep inner prose for its own check."""
    parenthetical, inner, ambiguous = _parenthetical_spans(text)
    ambiguous.extend(_quotation_ambiguities(text))
    annotated, opaque = _annotation_units(text, annotations)
    spans = parenthetical + annotated
    opaque.extend((match.start(), match.end()) for match in QUOTE.finditer(text))
    inner = _without_opaque_inner(inner, opaque)
    spans.extend(opaque)
    spans.extend(_number_spans(text))
    masked = _mask_counting_spans(text, spans, ambiguous)
    return Count(len(UNIT.findall("".join(masked))), inner, ambiguous)
