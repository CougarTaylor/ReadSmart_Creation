"""Split a document's text into short reading sections.

Rules (requirements FR-SE-1 and FR-SE-2):
- Each section aims for about `target_words` words (150 by default), a
  comfortable amount for a student in grades 4-8 to read and then explain.
  Sections may run a little short rather than long.
- Sections break between paragraphs whenever possible, and a heading starts
  a new section once the current one is at least half full, so each section
  tends to cover one topic.
- A paragraph that is too long on its own is split between sentences.
- A section never ends in the middle of a sentence.
"""

import re
from dataclasses import dataclass

_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "etc", "e.g", "i.e", "mt",
    "prof", "gen", "gov", "sen", "rep", "inc", "co", "no", "u.s", "a.m", "p.m", "ft",
}
# Text ends a sentence: . ! ? or … plus any closing quotes or brackets.
_ENDS_SENTENCE = re.compile(r"[.!?…][\"'”’)\]]*$")
# A sentence boundary inside a paragraph: sentence-ending punctuation, then
# whitespace, then something that can start a new sentence.
_BOUNDARY = re.compile(r"[.!?…]+[\"'”’)\]]*(\s+)(?=[\"'“‘(\[]?[A-Z0-9])")


GRADES = (4, 5, 6, 7, 8)
DEFAULT_GRADE = 6
# Section length at each grade, compared with grade 6. Grade 6 uses the
# READSMART_SECTION_WORDS setting (150 words by default), so the defaults are
# about 100, 125, 150, 175, and 200 words for grades 4 to 8.
_GRADE_SCALE = {4: 2 / 3, 5: 5 / 6, 6: 1.0, 7: 7 / 6, 8: 4 / 3}


def target_words_for_grade(grade: int, grade6_words: int = 150) -> int:
    """How many words a section aims for at this grade. Older students get longer sections."""
    return round(grade6_words * _GRADE_SCALE[grade])


@dataclass
class Section:
    number: int
    text: str

    @property
    def word_count(self) -> int:
        return count_words(self.text)


def count_words(text: str) -> int:
    return len(text.split())


def ends_sentence(text: str) -> bool:
    return bool(_ENDS_SENTENCE.search(text))


def split_into_sections(text: str, target_words: int = 150) -> list[Section]:
    max_words = round(target_words * 1.6)
    units: list[str] = []
    for paragraph in split_paragraphs(text):
        if count_words(paragraph) > max_words:
            chunks = _pack(split_sentences(paragraph), target_words, max_words)
            units.extend(" ".join(chunk) for chunk in chunks)
        else:
            units.append(paragraph)
    units, heading_starts = _attach_headings(units)
    groups = _pack(units, target_words, max_words, break_before=heading_starts)
    # Fold a very short final section into the one before it.
    if len(groups) >= 2:
        last_words = sum(count_words(u) for u in groups[-1])
        prev_words = sum(count_words(u) for u in groups[-2])
        if last_words < target_words * 0.35 and last_words + prev_words <= max_words:
            groups[-2].extend(groups.pop())
    return [Section(number=i, text="\n\n".join(group)) for i, group in enumerate(groups, start=1)]


def split_paragraphs(text: str) -> list[str]:
    """Find paragraphs: blocks separated by blank lines.

    Inside a block, a single line break starts a new paragraph only after a
    finished sentence or a heading. Otherwise the line was just wrapped (common
    when text is copied from a PDF) and is joined to the next with a space.
    """
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        current: list[str] = []
        for i, line in enumerate(lines):
            next_line = lines[i + 1] if i + 1 < len(lines) else None
            # A short title line followed by a much longer line is a heading.
            if not current and next_line and is_heading(line) and len(next_line) >= 2 * len(line):
                paragraphs.append(line)
                continue
            current.append(line)
            if ends_sentence(line):
                paragraphs.append(" ".join(current))
                current = []
        if current:
            paragraphs.append(" ".join(current))
    # A paragraph cut off mid-sentence (for example by a PDF page break) continues
    # in the next paragraph when that one starts with a lowercase letter.
    merged: list[str] = []
    for paragraph in paragraphs:
        previous = merged[-1] if merged else None
        if previous and not ends_sentence(previous) and paragraph[:1].islower():
            merged[-1] = f"{previous} {paragraph}"
        else:
            merged.append(paragraph)
    return merged


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    start = 0
    for match in _BOUNDARY.finditer(text):
        candidate = text[start:match.start(1)]
        last_word = candidate.split()[-1] if candidate.split() else ""
        if last_word.endswith("."):
            bare = last_word.rstrip(".").lower()
            if bare in _ABBREVIATIONS or (len(bare) == 1 and bare.isalpha()):
                continue  # "Dr. Smith" or an initial like "J. Smith"
        sentences.append(candidate.strip())
        start = match.end()
    rest = text[start:].strip()
    if rest:
        sentences.append(rest)
    return sentences


def is_heading(text: str) -> bool:
    """Short text with no sentence punctuation, like "Chapter 2" or "How Bees Talk"."""
    return (
        count_words(text) <= 10
        and not ends_sentence(text)
        and not text.endswith((",", ";", ":"))
        and not text[:1].islower()
    )


def _attach_headings(units: list[str]) -> tuple[list[str], set[int]]:
    """Keep a heading together with the paragraph that follows it.

    Returns the units and the positions of units that begin with a heading.
    """
    result: list[str] = []
    heading_starts: set[int] = set()
    pending: list[str] = []
    for unit in units:
        if is_heading(unit):
            pending.append(unit)
            continue
        if pending:
            heading_starts.add(len(result))
        result.append("\n\n".join(pending + [unit]))
        pending = []
    if pending:  # headings at the very end stay with the last paragraph
        if result:
            result[-1] = "\n\n".join([result[-1]] + pending)
        else:
            result.append("\n\n".join(pending))
    return result, heading_starts


def _pack(units: list[str], target_words: int, max_words: int, break_before: set[int] = frozenset()) -> list[list[str]]:
    """Group units in order so each group's length is as close to the target as possible.

    Going over the target counts 1.5 times as much as falling short, so
    sections lean slightly shorter. A unit in `break_before` (one that starts
    with a heading) begins a new group once the current group is half full.
    """

    def distance(words: int) -> float:
        return (words - target_words) * 1.5 if words > target_words else target_words - words

    groups: list[list[str]] = []
    current: list[str] = []
    current_words = 0
    for i, unit in enumerate(units):
        words = count_words(unit)
        if current:
            heading_break = i in break_before and current_words >= target_words / 2
            gets_closer = distance(current_words + words) < distance(current_words)
            if heading_break or not gets_closer or current_words + words > max_words:
                groups.append(current)
                current, current_words = [], 0
        current.append(unit)
        current_words += words
    if current:
        groups.append(current)
    return groups
