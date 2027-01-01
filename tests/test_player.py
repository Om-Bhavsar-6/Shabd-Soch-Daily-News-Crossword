"""Tests for Player harness mechanics: uppercase normalization, streak resets, give-up limit, solved guard."""

from __future__ import annotations

import json
from pathlib import Path

import check_puzzle
from shabd_soch.models import (
    Article,
    CreatorPuzzle,
    PuzzleSource,
    PuzzleWord,
    WordMetadata,
)
from shabd_soch.player import DeterministicTestPlayer, play_all_personas, play_persona


def _build_creator_puzzle_from_sample() -> CreatorPuzzle:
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
            evidence_sentence="Sample evidence.",
            answer_evidence=w.answer,
            clue_evidence="sample",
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


def _sample_articles() -> list[Article]:
    return [
        Article(
            id="s1",
            title="Last-ball wicket seals one-run win",
            url="https://example.com/s1",
            published_date="2026-12-30",
            section="Sport",
            topic="sports",
            body_text="A dramatic wicket fell on the last ball sealing a one-run win.",
        ),
        Article(
            id="e1",
            title="Band drops surprise 11-song album at midnight",
            url="https://example.com/e1",
            published_date="2026-12-30",
            section="Music",
            topic="entertainment",
            body_text="The surprise midnight release with 11 new songs became the top album.",
        ),
    ]


class _ScriptedPlayer:
    def __init__(self, moves: list[tuple[str, str]]):
        self.moves = list(moves)
        self.seen_words: list[str] = []

    def choose_move(self, **kwargs):
        self.seen_words.append(",".join(kwargs["unsolved_ids"]))
        if self.moves:
            return self.moves.pop(0)
        return kwargs["unsolved_ids"][0], ""


def test_lowercase_guess_normalized_and_streak_resets():
    puzzle = _build_creator_puzzle_from_sample()
    # sports_fan limit is 3: wrong, wrong, correct (lowercase) -> resets streak -> 3 misses -> gave_up=True
    scripted = _ScriptedPlayer(
        [
            ("1D", "WRONGGG"),
            ("3A", "BAD"),
            ("2D", "wicket"),  # lowercase correct -> resets streak!
            ("4D", ""),
            ("5D", ""),
            ("6D", ""),
            ("7A", "ACTOR"),  # must NOT be executed because gave_up hit after 3 misses!
        ]
    )
    play, _ = play_persona(puzzle, _sample_articles(), "sports_fan", scripted)
    assert play.words_solved == 1
    assert play.gave_up is True
    assert len(play.attempts) == 6
    assert play.attempts[2].guess == "WICKET"

    # Official checker must accept this trace
    submission = puzzle.to_submission_dict([play, play.model_copy(update={"persona": "entertainment_fan", "attempts": [], "gave_up": False, "words_solved": 0}), play.model_copy(update={"persona": "current_affairs_fan", "attempts": [], "gave_up": False, "words_solved": 0})])
    assert check_puzzle.check(submission) == []


def test_already_solved_and_invalid_word_ids_handled_safely():
    puzzle = _build_creator_puzzle_from_sample()
    scripted = _ScriptedPlayer(
        [
            ("2D", "WICKET"),  # solved
            ("2D", "WICKET"),  # duplicate already-solved -> harness turns into miss on unsolved word
            ("99Z", "HELLO"),  # invalid word ID -> harness turns into miss on unsolved word
        ]
    )
    play, _ = play_persona(puzzle, _sample_articles(), "entertainment_fan", scripted)
    assert play.words_solved == 1
    assert all(a.word in {w.id for w in puzzle.words} for a in play.attempts)


def test_deterministic_test_player_runs_all_personas_validly():
    puzzle = _build_creator_puzzle_from_sample()
    plays, _ = play_all_personas(puzzle, _sample_articles(), DeterministicTestPlayer())
    assert len(plays) == 3
    submission = puzzle.to_submission_dict(plays)
    assert check_puzzle.check(submission) == []
