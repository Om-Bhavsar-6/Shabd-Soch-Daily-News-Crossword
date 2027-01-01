"""Tests for pure target-band objective, Stage A telemetry, and Python-gated policy updates."""

from __future__ import annotations

import json
from pathlib import Path

from shabd_soch.evaluator import band_loss, compute_objective, diagnose_round
from shabd_soch.models import (
    CreatorPolicy,
    CreatorPuzzle,
    DiagnosisItem,
    PersonaPlay,
    PolicyDeltas,
    PuzzleWord,
    ReflectionUpdate,
    WordMetadata,
)
from shabd_soch.reflector import apply_reflection_update, should_rollback


def _base_policy() -> CreatorPolicy:
    return CreatorPolicy(
        version=0,
        topic_targets={"sports": 2, "entertainment": 2, "current_affairs": 2, "other": 2},
        difficulty_by_topic={"sports": 0.5, "entertainment": 0.5, "current_affairs": 0.5, "other": 0.5},
        clue_style_weights={
            "headline_hook": 0.25,
            "definition": 0.25,
            "deep_detail": 0.2,
            "paraphrase_indirect": 0.2,
            "wordplay_light": 0.1,
        },
        answer_in_headline_policy="allow",
        learned_guidelines=["Existing rule"],
    )


def test_target_band_loss_and_midpoint_tiebreaker():
    assert band_loss(4) == 1.0
    assert band_loss(5) == 0.0
    assert band_loss(6) == 0.0
    assert band_loss(7) == 1.0
    assert band_loss(8) == 2.0

    b, m, total = compute_objective([5, 6, 5], tie_break_lambda=0.05)
    assert b == 0.0
    assert m == 0.075
    assert total == 0.075

    # Out-of-band scores produce exact band penalty + tiebreaker
    b2, _, total2 = compute_objective([4, 7, 5], tie_break_lambda=0.05)
    assert b2 == 2.0
    assert total2 > b2


def test_diagnose_round_does_not_penalize_gave_up():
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
            answer_in_headline=True,
            crossings_count=2,
            evidence_sentence="Sample evidence.",
            answer_evidence=w.answer,
            clue_evidence="sample",
        )
        for w in words
    }
    puzzle = CreatorPuzzle(
        puzzle_id=raw["puzzle_id"],
        news_date=raw["news_date"],
        grid=raw["grid"],
        words=words,
        word_metadata=meta,
    )
    plays = [PersonaPlay.model_validate(p) for p in raw["plays"]]

    diag = diagnose_round(puzzle, plays)
    # In sample_puzzle.json: sports=5 (gave_up=True), ent=6, ca=5 -> ALL in target band!
    assert diag.all_in_target_band is True
    assert diag.band_loss_total == 0.0
    assert diag.gave_up_count == 1
    assert any("gave_up_diagnostic" in f for f in diag.flags)
    assert len(diag.word_metrics) == 8


def test_apply_reflection_clamps_invalid_deltas_and_preserves_sum():
    policy = _base_policy()
    reflection = ReflectionUpdate(
        diagnosis=[
            DiagnosisItem(
                persona="sports_fan",
                observation="Too hard",
                evidence="4/8 solved",
                recommendation="Lower sports difficulty",
            )
        ],
        policy_deltas=PolicyDeltas(
            difficulty_deltas={"sports": -0.9, "entertainment": 0.9},  # extreme deltas!
            topic_target_deltas={"sports": 5, "other": -5},  # extreme deltas!
            answer_in_headline_policy="avoid",
            prefer_accessible_hubs=True,
            min_intersections_delta=10,
        ),
        new_guidelines=["Rule A", "Rule B", "Rule C"],  # exceeds max 2 per round
        rationale="Clamp test",
    )

    updated, changes = apply_reflection_update(
        policy,
        reflection,
        max_difficulty_step=0.2,
        max_topic_step=1,
        max_guidelines=6,
        max_new_guidelines=2,
    )

    assert updated.version == 1
    assert updated.parent_version == 0
    assert updated.difficulty_by_topic["sports"] == 0.3
    assert updated.difficulty_by_topic["entertainment"] == 0.7
    assert sum(updated.topic_targets.values()) == 8
    assert updated.answer_in_headline_policy == "avoid"
    assert updated.grid_prefs.prefer_accessible_hubs is True
    assert updated.grid_prefs.min_intersections == 9
    assert len(updated.learned_guidelines) == 3  # 1 existing + 2 capped new
    assert "difficulty_by_topic" in changes


def test_should_rollback_triggers_only_on_sharp_regression():
    assert should_rollback(current_loss=4.0, best_loss=1.0, margin=2.0) is True
    assert should_rollback(current_loss=2.0, best_loss=1.0, margin=2.0) is False
