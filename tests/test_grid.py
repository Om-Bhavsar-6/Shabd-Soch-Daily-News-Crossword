"""Unit tests for the deterministic placement-first 9x9 crossword grid engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import check_puzzle
from shabd_soch.grid import (
    GridBuildError,
    build_grid,
    extract_runs,
    is_connected,
    render_grid,
    validate_placements,
)
from shabd_soch.models import CandidateWord, GridPrefs, Placement, WORD_COUNT


def _make_candidate(answer: str, topic: str, difficulty: float = 0.5) -> CandidateWord:
    return CandidateWord(
        answer=answer,
        topic=topic,
        clue=f"Synthetic news clue describing a key event ({len(answer)} letters)",
        article_title=f"Synthetic headline for {topic}",
        article_url=f"https://example.com/{topic}/{answer.lower()}",
        published_date="2026-12-30",
        evidence_sentence=f"The report confirmed {answer} played a decisive role.",
        answer_evidence=answer,
        clue_evidence="decisive role",
        difficulty=difficulty,
        clue_style="definition",
        answer_in_headline=False,
    )


def _synthetic_pool() -> list[CandidateWord]:
    return [
        _make_candidate("WICKET", "sports", 0.3),
        _make_candidate("STRIKER", "sports", 0.4),
        _make_candidate("MEDAL", "sports", 0.3),
        _make_candidate("DERBY", "sports", 0.6),
        _make_candidate("TRAILER", "entertainment", 0.3),
        _make_candidate("ALBUM", "entertainment", 0.3),
        _make_candidate("ACTOR", "entertainment", 0.4),
        _make_candidate("SINGER", "entertainment", 0.5),
        _make_candidate("OSCAR", "entertainment", 0.4),
        _make_candidate("BUDGET", "current_affairs", 0.5),
        _make_candidate("MERGER", "current_affairs", 0.6),
        _make_candidate("TARIFF", "current_affairs", 0.7),
        _make_candidate("SENATE", "current_affairs", 0.6),
        _make_candidate("CLIMATE", "other", 0.4),
        _make_candidate("ORBIT", "other", 0.5),
        _make_candidate("MUSEUM", "other", 0.5),
    ]


def test_sample_puzzle_passes_official_checker():
    sample_path = Path(__file__).resolve().parent.parent / "sample_puzzle.json"
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    assert check_puzzle.check(data) == []


def test_validate_placements_catches_accidental_parallel_run():
    # Two horizontal words stacked directly above each other create unintended 2-letter vertical runs
    bad = [
        Placement(answer="CAT", direction="across", row=1, col=1),
        Placement(answer="DOG", direction="across", row=2, col=1),
    ]
    errs = validate_placements(bad, expected_count=2)
    assert errs
    assert any("unintended" in e or "run count" in e for e in errs)


def test_validate_placements_catches_disconnected_words():
    bad = [
        Placement(answer="CAT", direction="across", row=1, col=1),
        Placement(answer="DOG", direction="across", row=9, col=7),
    ]
    errs = validate_placements(bad, expected_count=2)
    assert any("connected" in e for e in errs)


def test_build_grid_passes_independent_and_official_validation():
    pool = _synthetic_pool()
    targets = {"sports": 2, "entertainment": 2, "current_affairs": 2, "other": 2}
    prefs = GridPrefs(prefer_accessible_hubs=True)

    sol = build_grid(pool, targets, prefs, time_budget_seconds=5.0, seed=7)

    assert len(sol.placements) == WORD_COUNT
    assert len(sol.numbered_ids) == WORD_COUNT
    assert is_connected(sol.grid)
    assert validate_placements(sol.placements, expected_count=WORD_COUNT) == []
    assert len(extract_runs(sol.grid)) == WORD_COUNT
    assert render_grid(sol.placements) == sol.grid

    # Build a minimal valid check_puzzle dict and confirm official script returns zero errors
    puzzle_dict = {
        "puzzle_id": "test-1",
        "news_date": "2026-12-30",
        "grid": sol.grid,
        "words": [
            {
                "id": wid,
                "direction": p.direction,
                "row": p.row,
                "col": p.col,
                "answer": p.answer,
                "clue": c.clue,
                "topic": c.topic,
                "source": {
                    "title": c.article_title,
                    "url": c.article_url,
                    "published_date": c.published_date,
                },
            }
            for wid, p, c in zip(sol.numbered_ids, sol.placements, sol.candidates)
        ],
        "plays": [
            {"persona": "sports_fan", "attempts": [], "gave_up": False, "words_solved": 0},
            {"persona": "entertainment_fan", "attempts": [], "gave_up": False, "words_solved": 0},
            {"persona": "current_affairs_fan", "attempts": [], "gave_up": False, "words_solved": 0},
        ],
    }
    assert check_puzzle.check(puzzle_dict) == []


def test_build_grid_multiple_seeds_always_valid():
    pool = _synthetic_pool()
    targets = {"sports": 2, "entertainment": 3, "current_affairs": 2, "other": 1}
    for seed in (1, 13, 99):
        sol = build_grid(pool, targets, time_budget_seconds=5.0, seed=seed)
        assert validate_placements(sol.placements, expected_count=WORD_COUNT) == []


def test_build_grid_fails_explicitly_on_impossible_pool():
    impossible = [
        _make_candidate("QQQ", "sports"),
        _make_candidate("ZZZ", "sports"),
        _make_candidate("XXX", "entertainment"),
        _make_candidate("VVV", "entertainment"),
        _make_candidate("JJJ", "current_affairs"),
        _make_candidate("KKK", "current_affairs"),
        _make_candidate("WWW", "other"),
        _make_candidate("BBB", "other"),
    ]
    targets = {"sports": 2, "entertainment": 2, "current_affairs": 2, "other": 2}
    with pytest.raises(GridBuildError):
        build_grid(impossible, targets, time_budget_seconds=1.5, max_restarts=10, seed=1)
