"""Creator agent orchestrating grounded candidate extraction and deterministic 9x9 grid assembly."""

from __future__ import annotations

from typing import Sequence

from .candidates import extract_candidates
from .grid import GridSolution, build_grid
from .llm import GeminiClient
from .models import (
    Article,
    CandidateWord,
    CreatorPolicy,
    CreatorPuzzle,
    PuzzleSource,
    PuzzleWord,
    WordMetadata,
)


def assemble_creator_puzzle(
    puzzle_id: str,
    news_date: str,
    solution: GridSolution,
    policy_version: int,
) -> CreatorPuzzle:
    """Convert a validated GridSolution into a full internal CreatorPuzzle."""
    words: list[PuzzleWord] = []
    word_meta: dict[str, WordMetadata] = {}

    for wid, placement, cand in zip(
        solution.numbered_ids, solution.placements, solution.candidates
    ):
        words.append(
            PuzzleWord(
                id=wid,
                direction=placement.direction,
                row=placement.row,
                col=placement.col,
                answer=placement.answer,
                clue=cand.clue,
                topic=cand.topic,
                source=PuzzleSource(
                    title=cand.article_title,
                    url=cand.article_url,
                    published_date=cand.published_date,
                ),
            )
        )
        word_meta[wid] = WordMetadata(
            word_id=wid,
            topic=cand.topic,
            answer_length=len(placement.answer),
            difficulty=cand.difficulty,
            clue_style=cand.clue_style,
            answer_in_headline=cand.answer_in_headline,
            crossings_count=solution.crossings_count[wid],
            evidence_sentence=cand.evidence_sentence,
            answer_evidence=cand.answer_evidence,
            clue_evidence=cand.clue_evidence,
        )

    return CreatorPuzzle(
        puzzle_id=puzzle_id,
        news_date=news_date,
        grid=solution.grid,
        words=words,
        word_metadata=word_meta,
        layout_score=solution.score,
        fallback_stage=solution.fallback_stage,
        policy_version=policy_version,
    )


def create_puzzle_for_date(
    *,
    puzzle_id: str,
    news_date: str,
    articles: Sequence[Article],
    policy: CreatorPolicy,
    llm: GeminiClient,
    time_budget_seconds: float = 6.0,
    max_restarts: int = 80,
    temperature: float = 0.3,
    max_output_tokens: int = 4096,
    seed: int = 42,
    max_pool_attempts: int = 3,
) -> tuple[CreatorPuzzle, dict[str, int]]:
    """Generate a grounded, validated 8-word 9x9 CreatorPuzzle using current CreatorPolicy.

    If a candidate batch is too small or fails to tile into a valid connected 9x9 grid,
    requests additional grounded candidates (merged & deduplicated) up to `max_pool_attempts`.
    """
    from .grid import GridBuildError

    combined_candidates: list[CandidateWord] = []
    seen_answers: set[str] = set()
    total_rejections: dict[str, int] = {}
    last_err: GridBuildError | None = None

    for attempt in range(max_pool_attempts):
        batch, rejection_counts = extract_candidates(
            articles,
            policy,
            news_date,
            llm,
            target_pool_size=36,
            temperature=min(0.8, temperature + attempt * 0.12),
            max_output_tokens=max_output_tokens,
        )
        for reason, cnt in rejection_counts.items():
            total_rejections[reason] = total_rejections.get(reason, 0) + cnt
        for cand in batch:
            if cand.answer not in seen_answers:
                seen_answers.add(cand.answer)
                combined_candidates.append(cand)

        if len(combined_candidates) < 8:
            continue

        try:
            solution = build_grid(
                combined_candidates,
                policy.topic_targets,
                policy.grid_prefs,
                time_budget_seconds=time_budget_seconds + attempt * 3.0,
                max_restarts=max_restarts + attempt * 40,
                seed=seed + attempt * 17,
            )
            puzzle = assemble_creator_puzzle(
                puzzle_id=puzzle_id,
                news_date=news_date,
                solution=solution,
                policy_version=policy.version,
            )
            return puzzle, total_rejections
        except GridBuildError as exc:
            last_err = exc

    raise GridBuildError(
        f"Failed to build valid grid for {puzzle_id} ({news_date}) after {max_pool_attempts} "
        f"candidate extraction attempts ({len(combined_candidates)} unique candidates): {last_err}"
    )
