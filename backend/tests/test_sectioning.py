"""Sectioning: FR-SE-1 (manageable sections) and FR-SE-2 (never mid-sentence)."""

from app.services.sectioning import split_into_sections, split_paragraphs, split_sentences


def sentence(n: int) -> str:
    return f"This is sentence number {n} and it has eleven words."  # 11 words


def test_sections_stay_near_the_target_length():
    paragraphs = [" ".join(sentence(p * 10 + i) for i in range(3)) for p in range(10)]  # 10 paragraphs x 33 words
    sections = split_into_sections("\n\n".join(paragraphs), target_words=150)
    assert len(sections) >= 2
    assert [s.number for s in sections] == list(range(1, len(sections) + 1))
    for s in sections:
        assert 60 <= s.word_count <= 240, s.word_count


def test_every_section_ends_at_a_sentence_boundary():
    long_paragraph = " ".join(sentence(i) for i in range(60))  # one 660-word paragraph
    sections = split_into_sections(long_paragraph, target_words=100)
    assert len(sections) > 3
    for s in sections:
        assert s.text.endswith("words."), s.text[-40:]
    joined = " ".join(" ".join(s.text.split()) for s in sections)
    assert joined == long_paragraph  # nothing lost or reordered


def test_short_text_is_a_single_section():
    sections = split_into_sections("Bees make honey. They live in hives.")
    assert len(sections) == 1
    assert sections[0].text == "Bees make honey. They live in hives."


def test_heading_stays_with_the_paragraph_after_it():
    text = "Chapter One\n\n" + " ".join(sentence(i) for i in range(12)) + "\n\nChapter Two\n\n" + " ".join(
        sentence(i) for i in range(12, 24)
    )
    sections = split_into_sections(text, target_words=130)
    assert sections[0].text.startswith("Chapter One\n\n")
    assert sections[1].text.startswith("Chapter Two\n\n")


def test_tiny_last_section_is_merged_into_the_previous_one():
    text = " ".join(sentence(i) for i in range(14)) + "\n\n" + "The end."
    sections = split_into_sections(text, target_words=150)
    assert len(sections) == 1
    assert sections[0].text.endswith("The end.")


def test_wrapped_lines_are_joined_but_finished_sentences_start_new_paragraphs():
    text = "Bees fly from flower\nto flower all day.\nThey rest at night.\nHoney Facts\nHoney never spoils if it is kept sealed in a jar."
    assert split_paragraphs(text) == [
        "Bees fly from flower to flower all day.",
        "They rest at night.",
        "Honey Facts",
        "Honey never spoils if it is kept sealed in a jar.",
    ]


def test_paragraph_cut_by_a_page_break_is_rejoined():
    assert split_paragraphs("The bees flew over the\n\nriver to find flowers.") == [
        "The bees flew over the river to find flowers."
    ]


def test_sentence_splitter_handles_abbreviations_quotes_and_initials():
    text = 'Dr. Lee studies bees. "They dance!" she said. J. Smith agreed. Bees are amazing.'
    assert split_sentences(text) == [
        "Dr. Lee studies bees.",
        '"They dance!" she said.',
        "J. Smith agreed.",
        "Bees are amazing.",
    ]
