"""Tests for news normalization, provenance grounding, and APIverve response parsing."""

from __future__ import annotations

import pytest

from shabd_soch.apiverve import APIverveError, normalize_apiverve_response
from shabd_soch.candidates import _RawCandidate, validate_candidate_provenance
from shabd_soch.models import Article, CreatorPolicy
from shabd_soch.news import map_section_to_topic, normalize_guardian_results


def _sample_article(pub_date: str = "2026-12-30") -> Article:
    return Article(
        id="sport/2026/dec/30/cricket-thriller",
        title="Last-ball wicket seals dramatic one-run win for hosts",
        url="https://www.theguardian.com/sport/2026/dec/30/cricket-thriller",
        published_date=pub_date,
        section="Sport",
        topic="sports",
        body_text=(
            "A tense final over ended when the bowler captured a decisive wicket on the very last delivery. "
            "Crowds celebrated inside the stadium as the hosts claimed a rare one-run victory in front of 50,000 fans."
        ),
    )


def _policy(headline_policy: str = "allow") -> CreatorPolicy:
    return CreatorPolicy(
        version=0,
        topic_targets={"sports": 2, "entertainment": 2, "current_affairs": 2, "other": 2},
        difficulty_by_topic={"sports": 0.5, "entertainment": 0.5, "current_affairs": 0.5, "other": 0.5},
        clue_style_weights={"headline_hook": 0.25, "definition": 0.25, "deep_detail": 0.2, "paraphrase_indirect": 0.2, "wordplay_light": 0.1},
        answer_in_headline_policy=headline_policy,
    )


def test_section_mapping():
    assert map_section_to_topic("football", "Football") == "sports"
    assert map_section_to_topic("film", "Film") == "entertainment"
    assert map_section_to_topic("business", "Business") == "current_affairs"
    assert map_section_to_topic("lifeandstyle", "Life and style") == "other"


def test_guardian_normalization_rejects_wrong_date():
    payload = {
        "response": {
            "results": [
                {
                    "id": "good",
                    "webPublicationDate": "2026-12-30T10:00:00Z",
                    "webUrl": "https://www.theguardian.com/sport/good",
                    "webTitle": "Good article from target date",
                    "sectionId": "sport",
                    "sectionName": "Sport",
                    "fields": {"bodyText": "A" * 120},
                },
                {
                    "id": "old",
                    "webPublicationDate": "2026-12-29T23:59:00Z",
                    "webUrl": "https://www.theguardian.com/sport/old",
                    "webTitle": "Stale article from previous day",
                    "sectionId": "sport",
                    "sectionName": "Sport",
                    "fields": {"bodyText": "B" * 120},
                },
            ]
        }
    }
    articles = normalize_guardian_results(payload, "2026-12-30")
    assert len(articles) == 1
    assert articles[0].id == "good"


def test_validate_candidate_provenance_accepts_grounded():
    article = _sample_article()
    raw = _RawCandidate(
        article_id=article.id,
        answer="WICKET",
        clue="What fell on the final delivery to clinch a one-run victory",
        evidence_sentence="A tense final over ended when the bowler captured a decisive wicket on the very last delivery.",
        answer_evidence="captured a decisive wicket",
        clue_evidence="final delivery",
        clue_style="headline_hook",
        difficulty=0.4,
    )
    cand, err = validate_candidate_provenance(raw, article, "2026-12-30", _policy())
    assert err is None
    assert cand is not None
    assert cand.answer_in_headline is True


def test_validate_candidate_rejects_clue_leak_and_ungrounded_evidence():
    article = _sample_article()
    leaking = _RawCandidate(
        article_id=article.id,
        answer="WICKET",
        clue="Decisive wic-ket taken on the final ball",
        evidence_sentence="A tense final over ended when the bowler captured a decisive wicket on the very last delivery.",
        answer_evidence="wicket",
        clue_evidence="final ball",
        clue_style="definition",
        difficulty=0.3,
    )
    _, err = validate_candidate_provenance(leaking, article, "2026-12-30", _policy())
    assert err == "clue_leaks_answer"

    ungrounded = _RawCandidate(
        article_id=article.id,
        answer="WICKET",
        clue="Dismissal on the last ball",
        evidence_sentence="Completely fabricated sentence that never appeared anywhere in the news piece.",
        answer_evidence="wicket",
        clue_evidence="last ball",
        clue_style="definition",
        difficulty=0.3,
    )
    _, err2 = validate_candidate_provenance(ungrounded, article, "2026-12-30", _policy())
    assert err2 == "evidence_sentence_ungrounded"


def test_validate_candidate_respects_forbid_headline_policy():
    article = _sample_article()
    raw = _RawCandidate(
        article_id=article.id,
        answer="WICKET",
        clue="Dismissal on the final delivery",
        evidence_sentence="A tense final over ended when the bowler captured a decisive wicket on the very last delivery.",
        answer_evidence="wicket",
        clue_evidence="final delivery",
        clue_style="definition",
        difficulty=0.4,
    )
    _, err = validate_candidate_provenance(raw, article, "2026-12-30", _policy("forbid"))
    assert err == "headline_answer_forbidden_by_policy"


def test_apiverve_normalization():
    # Live production APIverve shape: top-level across/down, null grid cells, no row/column
    live_payload = {
        "status": "ok",
        "error": None,
        "data": {
            "size": 5,
            "theme": "animals",
            "difficulty": "medium",
            "grid": [
                ["W", "H", "A", "L", "E"],
                [None, None, None, "I", None],
                [None, None, "D", "O", "G"],
                [None, None, None, "N", None],
                [None, None, None, None, None],
            ],
            "across": [
                {"number": 1, "clue": "Large marine mammal", "answer": "WHALE", "length": 5},
                {"number": 3, "clue": "Loyal pet", "answer": "DOG", "length": 3},
            ],
            "down": [
                {"number": 2, "clue": "Big cat", "answer": "LION", "length": 4},
            ],
        },
    }
    puzzle = normalize_apiverve_response(live_payload)
    assert puzzle.rows == 5 and puzzle.columns == 5
    assert puzzle.grid[0] == "WHALE"
    assert puzzle.grid[1] == "###I#"
    assert len(puzzle.clues) == 3
    by_ans = {c.answer: c for c in puzzle.clues}
    assert (by_ans["WHALE"].row, by_ans["WHALE"].col) == (1, 1)
    assert (by_ans["LION"].row, by_ans["LION"].col) == (1, 4)

    with pytest.raises(APIverveError):
        normalize_apiverve_response({"status": "error", "error": "invalid key"})
