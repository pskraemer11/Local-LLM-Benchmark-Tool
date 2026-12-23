"""Answer-letter extraction for the repo ARC-Challenge task copy.

The chat task asks the model to end with ``The best answer is [letter]``,
but models answer with a full sentence while ``exact_match`` compares
against the single letter. This filter extracts that letter fail-closed:

* collects the phrase match (``best answer is <letter>``) and every
  standalone A-D letter in the response;
* returns the letter only when exactly one distinct letter is present;
* otherwise returns ``[invalid]``, which scores 0 like any wrong letter.

The phrase alone does not win over other standalone letters: ``The best
answer is B or C`` stays ambiguous. A documented boundary is the article
``a`` counting as a standalone tier-2 letter (``B is a good answer`` is
therefore ambiguous, not wrong-letter B).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from lm_eval.api.filter import Filter

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

_PHRASE_RE = re.compile(r"best\s+answer\s+is\s*[:\-]?\s*\(?([A-Da-d])(?![A-Za-z0-9])", re.IGNORECASE)
_STANDALONE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Da-d])(?![A-Za-z0-9])")


def extract_answer_letter(response: str) -> str:
    """Return the single distinct answer letter, or ``[invalid]``."""
    phrase_letters = {match.group(1).upper() for match in _PHRASE_RE.finditer(response)}
    standalone_letters = {match.group(1).upper() for match in _STANDALONE_RE.finditer(response)}
    distinct = phrase_letters if len(phrase_letters) > 1 else standalone_letters
    if len(distinct) == 1 and len(phrase_letters) <= 1:
        return next(iter(distinct))
    return "[invalid]"


class ArcLetterExtractFilter(Filter):  # type: ignore[misc]  # Filter base is Any without lm_eval stubs in scope
    """Replace each response with its extracted answer letter (fail-closed)."""

    def apply(self, resps: Iterable[Sequence[str]], docs: Sequence[dict[str, Any]]) -> list[list[str]]:
        def filter_set(inst: Sequence[str]) -> list[str]:
            return [extract_answer_letter(resp) for resp in inst]

        return [filter_set(resp) for resp in resps]
