"""Tests proving strict Player isolation: no answers/topics/sources and persona-scoped news."""

from __future__ import annotations

import json
from pathlib import Path

from shabd_soch.models import Article, CreatorPuzzle, PuzzleWord, WordMetadata
from shabd_soch.player import build_persona_news_digest, compute_player_fingerprint, play_persona


def _sample_creator_puzzle() -> CreatorPuzzle:
    sample_path = Path(__file__).resolve().parent.parent / "sample_puzzle.json"
    raw = json.loads(sample_path.read_text(encoding="utf-8"))
    words = [PuzzleWord.model_validate(w) for w in raw["words"]]
    meta = {
        w.id: WordMetadata(
            word_id=w.id,
            topic=w.topic,
            answer_length=len(w.answer),
            difficulty=0.5,
            clue_style="headline_hook",
            answer_in_headline=False,
            crossings_count=1,
            evidence_sentence="Secret evidence text.",
            answer_evidence=w.answer,
            clue_evidence="secret",
        )
        for w in words
    }
    return CreatorPuzzle(
        puzzle_id=raw["puzzle_id"],
        news_date=raw["news_date"],
        grid=raw["grid"],
        words=words,
        word_metadata=meta,
    )


def _articles() -> list[Article]:
    return [
        Article(
            id="s1",
            title="Sports headline",
            url="https://example.com/secret-sports-url",
            published_date="2026-12-30",
            section="Sport",
            topic="sports",
            body_text="SECRET_SPORTS_BODY_TEXT",
        ),
        Article(
            id="e1",
            title="Entertainment headline",
            url="https://example.com/secret-ent-url",
            published_date="2026-12-30",
            section="Film",
            topic="entertainment",
            body_text="SECRET_ENT_BODY_TEXT",
        ),
        Article(
            id="c1",
            title="Current affairs headline",
            url="https://example.com/secret-ca-url",
            published_date="2026-12-30",
            section="Politics",
            topic="current_affairs",
            body_text="SECRET_CA_BODY_TEXT",
        ),
    ]


def test_player_puzzle_strips_answers_topics_and_sources():
    puzzle = _sample_creator_puzzle()
    view = puzzle.to_player_puzzle(revealed_words={})
    dumped = json.dumps(view.model_dump())

    for w in puzzle.words:
        assert w.answer not in dumped
        assert w.source.url not in dumped
        assert w.source.title not in dumped
    assert "topic" not in dumped
    assert "evidence" not in dumped


def test_persona_news_digest_enforces_full_text_boundary():
    arts = _articles()

    sp_digest = json.dumps(build_persona_news_digest(arts, "sports_fan", seed="p1"))
    assert "SECRET_SPORTS_BODY_TEXT" in sp_digest
    assert "SECRET_ENT_BODY_TEXT" not in sp_digest
    assert "SECRET_CA_BODY_TEXT" not in sp_digest
    assert "secret-sports-url" not in sp_digest

    en_digest = json.dumps(build_persona_news_digest(arts, "entertainment_fan", seed="p1"))
    assert "SECRET_ENT_BODY_TEXT" in en_digest
    assert "SECRET_SPORTS_BODY_TEXT" not in en_digest
    assert "SECRET_CA_BODY_TEXT" not in en_digest

    ca_digest = json.dumps(build_persona_news_digest(arts, "current_affairs_fan", seed="p1"))
    assert "SECRET_CA_BODY_TEXT" in ca_digest
    assert "SECRET_SPORTS_BODY_TEXT" not in ca_digest
    assert "SECRET_ENT_BODY_TEXT" not in ca_digest


def test_crossing_letter_revealed_only_after_word_solved():
    puzzle = _sample_creator_puzzle()
    captured_patterns: list[dict[str, str]] = []

    class _SpyPlayer:
        def __init__(self):
            self.turn = 0

        def choose_move(self, **kwargs):
            pv = kwargs["puzzle_view"]
            captured_patterns.append({s.id: s.pattern for s in pv.words})
            self.turn += 1
            if self.turn == 1:
                return "2D", "WICKET"  # solves 2D (ends with T at 7A index 2)
            return "7A", ""

    play_persona(puzzle, _articles(), "sports_fan", _SpyPlayer())
    assert captured_patterns[0]["7A"] == "_____"
    assert captured_patterns[1]["7A"] == "__T__"


def test_player_fingerprint_contains_all_required_lock_fields():
    fp = compute_player_fingerprint(
        model="gemini-2.5-flash",
        temperature=0.0,
        max_output_tokens=256,
        digest_limit=24,
        body_char_limit=1200,
    )
    required = {
        "system_prompt_hash",
        "user_template_hash",
        "model",
        "temperature",
        "max_output_tokens",
        "digest_limit",
        "body_char_limit",
        "player_source_hash",
        "tools_enabled",
        "memory",
    }
    assert required.issubset(fp.keys())
    assert fp["tools_enabled"] == "false"
    assert fp["memory"] == "stateless"
