import pytest

from ste100.document import count_words, parse_document, sentence_spans


@pytest.mark.parametrize(("text", "words"), [
    ("Open the panel.", 3),
    ("Check the state-of-the-art widget.", 4),
    ("Set the current to 12 mA.", 5),
    ("Set the pressure to 1,000.5 kPa.", 5),
    ("Use 20 °C.", 2),
    ('Read "A rather long synthetic quoted string".', 2),
    ("Read “A rather long synthetic quoted string”.", 2),
    ("Check the panel (the switch is ready).", 4),
    ("Check the panel (7).", 4),
    ("Check module A12B.", 3),
    ("Check the U.S. label.", 4),
    ("Do steps 12 through 15.", 5),
    ("Twenty-one panels.", 2),
    ("Use 5 %.", 2),
    ("Use 20 kilograms.", 2),
    ("Use 12 degrees Celsius.", 2),
    ("Use 8 ohms.", 2),
    ("Use 8 Ω.", 2),
    ("Check it at 9 a.m.", 4),
    ("Check No. 2 bearing.", 3),
    ("Use 3/4 inch.", 2),
    ("Check range 10-20.", 3),
    ("Check item 10-20-30.", 3),
    ("Check the non\u2011return valve.", 4),
    ("Open (left or right) panel.", 3),
])
def test_counting_units(text, words):
    assert count_words(text).words == words


def test_parenthetical_content_is_retained():
    result = count_words("Check it (the switch is ready).")
    assert result.words == 3
    assert result.inner == [(10, 29, "the switch is ready")]


def test_explicit_name_counting():
    text = "Visit New Example City."
    assert count_words(text).words == 4
    assert count_words(text, [{"start": 6, "end": 22}]).words == 2
    with pytest.raises(ValueError):
        count_words(text, [{"start": 0, "end": 99}])


@pytest.mark.parametrize("text", ["Open (the panel.", "Open the panel).", 'Read "a label.'])
def test_unbalanced_count_units_require_review(text):
    assert count_words(text).ambiguous


def test_nested_parentheses():
    result = count_words("Open it (the panel (7) is ready).")
    assert result.words == 3
    assert count_words(result.inner[0][2]).words == 5


def test_sentence_boundaries_inside_parentheses(nlp):
    text = "Open it (the state is ready. The lamp is green). Close it."
    spans = sentence_spans(text, nlp)
    assert len(spans) == 2
    assert text[spans[0][0]:spans[0][1]].endswith("green).")


def test_markdown_source_mapping():
    text = "# A heading\n\nRead **this panel**\ncarefully.\n\n- Open it.\n- Close it.\n\n```py\nx = ';'\n```\n"
    doc = parse_document(text, "procedural", "markdown")
    assert [r.kind for r in doc.regions] == ["heading", "paragraph", "item", "item"]
    paragraph = doc.regions[1]
    offset = paragraph.start + paragraph.text.index("panel")
    assert text[offset:offset + 5] == "panel"
    assert doc.position(offset)["line"] == 3
    assert doc.exclusions[0]["kind"] == "fence"
    assert not doc.unsupported


def test_table_cells_and_blockquotes():
    doc = parse_document("| A | B |\n|---|---|\n| Word | Other |\n\n> Open it.", "descriptive", "markdown")
    assert sum(r.kind == "cell" for r in doc.regions) == 4
    assert any("Open it." in r.text for r in doc.regions)


def test_inline_code_not_silently_checked():
    doc = parse_document("Run `a;b` now.", "procedural", "markdown")
    assert doc.exclusions == [{"start": 4, "end": 9, "kind": "inline-code"}]
    assert ";" not in doc.regions[0].text


def test_html_and_unmappable_entities_reported():
    assert parse_document("<div>Text</div>", "descriptive", "markdown").unsupported
    assert parse_document("Use &amp; symbols.", "descriptive", "markdown").unsupported
    assert parse_document('[Text](https://example.com "Title prose")', "descriptive", "markdown").unsupported


def test_mixed_sections_require_explicit_classification():
    text = "Open it.\n\nThe lamp is green."
    doc = parse_document(text, "mixed", sections=[{"start": 0, "end": 8, "text_type": "procedural"}])
    assert [r.text_type for r in doc.regions] == ["procedural", "unclassified"]


def test_identical_table_cells_have_distinct_offsets():
    text = "| A | A |\n|---|---|\n| Same | Same |"
    doc = parse_document(text, "descriptive", "markdown")
    assert [r.start for r in doc.regions] == [2, 6, 22, 29]
    assert [text[r.start:r.start + len(r.text)] for r in doc.regions] == ["A", "A", "Same", "Same"]


def test_inline_code_containing_backtick_has_exact_exclusion():
    text = "Read `` a`b `` now."
    doc = parse_document(text, "procedural", "markdown")
    exclusion = doc.exclusions[0]
    assert text[exclusion["start"]:exclusion["end"]] == "`` a`b ``"
    assert not doc.unsupported


def test_parenthetical_content_inside_quote_is_not_separately_counted():
    count = count_words('Read "The title (with a subtitle)".')
    assert count.words == 2 and not count.inner


def test_punctuation_only_paragraph_is_not_dropped():
    doc = parse_document("Open it.\n\n;", "descriptive", "markdown")
    assert len(doc.regions) == 2 and doc.regions[1].text == ";"


def test_unparsed_list_layout_is_disclosed():
    assert parse_document("- Open it.", "procedural", "text").unsupported
    assert parse_document("a. Open it.", "procedural", "markdown").unsupported
