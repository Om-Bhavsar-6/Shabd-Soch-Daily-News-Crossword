"""Grounded news-to-CandidateWord extraction and strict provenance validation."""

from __future__ import annotations

import json
import re
from typing import Sequence

from pydantic import BaseModel, Field

from .llm import GeminiClient
from .models import (
    Article,
    CLUE_STYLES,
    CandidateWord,
    ClueStyle,
    CreatorPolicy,
    GRID_SIZE,
    Topic,
    answer_in_headline,
    clue_leaks_answer,
)


class _RawCandidate(BaseModel):
    article_id: str
    answer: str
    clue: str
    evidence_sentence: str
    answer_evidence: str
    clue_evidence: str
    clue_style: ClueStyle
    difficulty: float = Field(ge=0.0, le=1.0)


class _CandidateBatch(BaseModel):
    candidates: list[_RawCandidate]


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip()).lower()


def validate_candidate_provenance(
    raw: _RawCandidate,
    article: Article,
    target_date: str,
    policy: CreatorPolicy,
) -> tuple[CandidateWord | None, str | None]:
    """Validate grounding, date integrity, anti-leak, and headline policy for one candidate."""
    if article.published_date != target_date:
        return None, "article_date_mismatch"
    if not article.url.startswith("http"):
        return None, "invalid_article_url"

    answer = raw.answer.strip().upper()
    if not re.fullmatch(r"[A-Z]+", answer) or not (3 <= len(answer) <= GRID_SIZE):
        return None, "invalid_answer_shape"

    if clue_leaks_answer(answer, raw.clue):
        return None, "clue_leaks_answer"

    haystack = _normalize_ws(f"{article.title} {article.body_text}")
    ev_norm = _normalize_ws(raw.evidence_sentence)
    if len(ev_norm) < 12 or ev_norm not in haystack:
        # Allow relaxed token-overlap check when LLM slightly trims quotes
        ev_tokens = re.findall(r"[a-z0-9]+", ev_norm)
        hay_tokens = set(re.findall(r"[a-z0-9]+", haystack))
        if not ev_tokens or (sum(t in hay_tokens for t in ev_tokens) / len(ev_tokens)) < 0.85:
            return None, "evidence_sentence_ungrounded"

    ans_lower = answer.lower()
    if ans_lower not in haystack:
        return None, "answer_not_in_article"

    in_headline = answer_in_headline(answer, article.title)
    if policy.answer_in_headline_policy == "forbid" and in_headline:
        return None, "headline_answer_forbidden_by_policy"

    try:
        cand = CandidateWord(
            answer=answer,
            topic=article.topic,
            clue=raw.clue.strip(),
            article_title=article.title,
            article_url=article.url,
            published_date=article.published_date,
            evidence_sentence=raw.evidence_sentence.strip(),
            answer_evidence=raw.answer_evidence.strip(),
            clue_evidence=raw.clue_evidence.strip(),
            difficulty=round(float(raw.difficulty), 3),
            clue_style=raw.clue_style,
            answer_in_headline=in_headline,
        )
    except Exception as exc:
        return None, f"schema_error:{exc}"
    return cand, None


CANDIDATE_SYSTEM_PROMPT = """You are Shabd-Soch's news crossword candidate extractor.
Your job is to extract strictly grounded, fun, fair crossword word candidates and clues ONLY from the provided articles.

Rules:
1. Every answer MUST be a single common English word or well-known surname/term (3 to 9 letters, A-Z only, NO spaces, NO hyphens, NO digits) that literally appears in its cited article's title or body_text.
2. Every clue MUST be concise, crisp, enjoyable to solve, grounded in the article, and MUST NOT contain the answer (even stripped of spaces/punctuation, e.g., never write 'actor' inside 'factor' or 'a tor'!).
3. Copy `evidence_sentence` VERBATIM from the article so provenance can be automatically verified.
4. Provide `answer_evidence` (short excerpt containing the answer) and `clue_evidence` (fact supporting the clue).
5. Respect the CreatorPolicy difficulty targets, topic priorities, clue_style weights, headline policy, and learned guidelines.
6. Aim for vowel-rich, grid-friendly lengths (mostly 4 to 7 letters) so the grid solver can connect 8 words cleanly.
7. Keep all strings valid JSON with plain ASCII quotes/apostrophes (no curly quotes or stray backslashes)."""


def _select_articles_for_prompt(articles: Sequence[Article], max_articles: int = 24) -> list[Article]:
    """Select a topic-balanced subset of articles for candidate extraction."""
    buckets: dict[Topic, list[Article]] = {
        "sports": [],
        "entertainment": [],
        "current_affairs": [],
        "other": [],
    }
    for a in articles:
        buckets[a.topic].append(a)

    selected: list[Article] = []
    idx = 0
    while len(selected) < max_articles:
        added = False
        for t in ("sports", "entertainment", "current_affairs", "other"):
            if idx < len(buckets[t]):
                selected.append(buckets[t][idx])
                added = True
                if len(selected) >= max_articles:
                    break
        if not added:
            break
        idx += 1
    return selected


def extract_candidates(
    articles: Sequence[Article],
    policy: CreatorPolicy,
    target_date: str,
    llm: GeminiClient,
    *,
    target_pool_size: int = 36,
    max_articles: int = 24,
    temperature: float = 0.3,
    max_output_tokens: int = 4096,
) -> tuple[list[CandidateWord], dict[str, int]]:
    """Extract and strictly validate a pool of grounded CandidateWords from one day's news."""
    selected = _select_articles_for_prompt(articles, max_articles=max_articles)
    if not selected:
        raise ValueError(f"No articles available for {target_date}")

    article_map = {a.id: a for a in selected}
    compact_articles = [
        {
            "article_id": a.id,
            "topic": a.topic,
            "title": a.title,
            "body_text": a.body_text[:1000],
        }
        for a in selected
    ]

    policy_summary = {
        "topic_targets": policy.topic_targets,
        "difficulty_by_topic": policy.difficulty_by_topic,
        "clue_style_weights": policy.clue_style_weights,
        "answer_in_headline_policy": policy.answer_in_headline_policy,
        "preferred_word_len": [policy.grid_prefs.min_word_len, policy.grid_prefs.max_word_len],
        "learned_guidelines": policy.learned_guidelines,
    }

    user_prompt = (
        f"NEWS DATE: {target_date}\n"
        f"REQUESTED CANDIDATE COUNT: {target_pool_size} (diverse across topics and lengths)\n"
        f"ALLOWED CLUE STYLES: {list(CLUE_STYLES)}\n"
        f"CURRENT CREATOR POLICY:\n{json.dumps(policy_summary, indent=2)}\n\n"
        f"ARTICLES:\n{json.dumps(compact_articles, ensure_ascii=False)}"
    )

    batch = llm.generate_json(
        system_prompt=CANDIDATE_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=_CandidateBatch,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )

    accepted: list[CandidateWord] = []
    seen_answers: set[str] = set()
    rejection_counts: dict[str, int] = {}

    for raw in batch.candidates:
        article = article_map.get(raw.article_id)
        if article is None:
            rejection_counts["unknown_article_id"] = rejection_counts.get("unknown_article_id", 0) + 1
            continue
        ans_key = raw.answer.strip().upper()
        if ans_key in seen_answers:
            rejection_counts["duplicate_answer"] = rejection_counts.get("duplicate_answer", 0) + 1
            continue
        cand, err = validate_candidate_provenance(raw, article, target_date, policy)
        if err is not None:
            rejection_counts[err] = rejection_counts.get(err, 0) + 1
            continue
        assert cand is not None
        seen_answers.add(cand.answer)
        accepted.append(cand)

    return accepted, rejection_counts
