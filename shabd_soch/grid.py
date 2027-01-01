"""Deterministic, placement-first 9x9 crossword CSP solver and validator."""

from __future__ import annotations

import random
import time
from collections import Counter
from dataclasses import dataclass

from .models import (
    CandidateWord,
    GRID_SIZE,
    GridPrefs,
    Placement,
    TOPICS,
    Topic,
    WORD_COUNT,
)

DIR_ACROSS = 1
DIR_DOWN = 2


class GridBuildError(RuntimeError):
    """Raised explicitly when no valid connected 8-word 9x9 grid can be constructed."""


@dataclass(frozen=True)
class GridSolution:
    """Validated output of the deterministic grid builder."""

    placements: list[Placement]
    candidates: list[CandidateWord]
    grid: list[str]
    numbered_ids: list[str]
    crossings_count: dict[str, int]
    intersections: int
    score: float
    fallback_stage: str


def _dir_step(direction: str) -> tuple[int, int, int]:
    if direction == "across":
        return 0, 1, DIR_ACROSS
    return 1, 0, DIR_DOWN


def render_grid(placements: list[Placement], size: int = GRID_SIZE) -> list[str]:
    """Render a 9x9 grid from the placement list (source of truth)."""
    board = [["#" for _ in range(size)] for _ in range(size)]
    for p in placements:
        dr, dc, _ = _dir_step(p.direction)
        r0, c0 = p.row - 1, p.col - 1
        for i, ch in enumerate(p.answer):
            r, c = r0 + i * dr, c0 + i * dc
            if not (0 <= r < size and 0 <= c < size):
                raise ValueError(f"Placement {p} out of bounds at ({r+1}, {c+1})")
            if board[r][c] not in ("#", ch):
                raise ValueError(
                    f"Letter collision at ({r+1}, {c+1}): {board[r][c]} vs {ch} in {p}"
                )
            board[r][c] = ch
    return ["".join(row) for row in board]


def extract_runs(grid: list[str], size: int = GRID_SIZE) -> dict[str, tuple[str, int, int, str]]:
    """Independently extract all maximal horizontal/vertical runs >= 2 (mirrors check_puzzle.py)."""
    at = lambda r, c: grid[r][c] if 0 <= r < size and 0 <= c < size else "#"
    runs: dict[str, tuple[str, int, int, str]] = {}
    num = 0
    for r in range(size):
        for c in range(size):
            if at(r, c) == "#":
                continue
            starts: list[tuple[str, str]] = []
            for d, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(r - dr, c - dc) == "#" and at(r + dr, c + dc) != "#":
                    word, y, x = "", r, c
                    while at(y, x) != "#":
                        word += at(y, x)
                        y += dr
                        x += dc
                    starts.append((d, word))
            if starts:
                num += 1
                for d, word in starts:
                    runs[f"{num}{d[0].upper()}"] = (d, r + 1, c + 1, word)
    return runs


def is_connected(grid: list[str], size: int = GRID_SIZE) -> bool:
    """Return True iff all non-# cells form one orthogonally connected component."""
    cells = {(r, c) for r in range(size) for c in range(size) if grid[r][c] != "#"}
    if not cells:
        return False
    seen: set[tuple[int, int]] = set()
    stack = [next(iter(cells))]
    while stack:
        r, c = stack.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c))
        stack.extend([(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)])
    return seen == cells


def validate_placements(
    placements: list[Placement],
    expected_count: int = WORD_COUNT,
    size: int = GRID_SIZE,
) -> list[str]:
    """Validate placement list independently by rendering and extracting all runs."""
    errors: list[str] = []
    if len(placements) != expected_count:
        errors.append(f"expected {expected_count} placements, got {len(placements)}")

    answers = [p.answer for p in placements]
    if len(set(answers)) != len(answers):
        errors.append("duplicate answers in placements")

    for p in placements:
        dr, dc, _ = _dir_step(p.direction)
        r_end = (p.row - 1) + (len(p.answer) - 1) * dr
        c_end = (p.col - 1) + (len(p.answer) - 1) * dc
        if not (0 <= p.row - 1 < size and 0 <= p.col - 1 < size and 0 <= r_end < size and 0 <= c_end < size):
            errors.append(f"placement out of bounds: {p}")

    if errors:
        return errors

    try:
        grid = render_grid(placements, size=size)
    except ValueError as exc:
        return [str(exc)]

    if not is_connected(grid, size=size):
        errors.append("placed words are not all connected")

    extracted = extract_runs(grid, size=size)
    intended = {(p.direction, p.row, p.col, p.answer) for p in placements}
    found = set(extracted.values())
    if found != intended:
        extra = found - intended
        missing = intended - found
        if extra:
            errors.append(f"unintended runs extracted: {sorted(extra)}")
        if missing:
            errors.append(f"intended placements missing from extracted runs: {sorted(missing)}")
    if len(extracted) != expected_count:
        errors.append(f"extracted run count {len(extracted)} != {expected_count}")
    return errors


def _can_place(
    board: list[list[str]],
    dir_mask: list[list[int]],
    word: str,
    direction: str,
    r0: int,
    c0: int,
    require_crossing: bool,
    size: int = GRID_SIZE,
) -> tuple[bool, int]:
    """Fast legality check maintaining zero parallel runs and connected growth."""
    dr, dc, bit = _dir_step(direction)
    n = len(word)
    r_end = r0 + (n - 1) * dr
    c_end = c0 + (n - 1) * dc
    if not (0 <= r0 < size and 0 <= c0 < size and 0 <= r_end < size and 0 <= c_end < size):
        return False, 0

    # Endcaps must be empty/out-of-bounds
    before_r, before_c = r0 - dr, c0 - dc
    after_r, after_c = r_end + dr, c_end + dc
    if 0 <= before_r < size and 0 <= before_c < size and board[before_r][before_c] != "#":
        return False, 0
    if 0 <= after_r < size and 0 <= after_c < size and board[after_r][after_c] != "#":
        return False, 0

    crossings = 0
    for i, ch in enumerate(word):
        r, c = r0 + i * dr, c0 + i * dc
        existing = board[r][c]
        if existing != "#":
            if existing != ch:
                return False, 0
            if dir_mask[r][c] & bit:
                return False, 0
            crossings += 1
        else:
            # Perpendicular neighbors must be empty to prevent accidental runs
            for pr, pc in ((r - dc, c - dr), (r + dc, c + dr)):
                if 0 <= pr < size and 0 <= pc < size and board[pr][pc] != "#":
                    return False, 0

    if require_crossing and crossings == 0:
        return False, 0
    return True, crossings


def _apply_placement(
    board: list[list[str]],
    dir_mask: list[list[int]],
    word: str,
    direction: str,
    r0: int,
    c0: int,
) -> list[tuple[int, int, str, int]]:
    dr, dc, bit = _dir_step(direction)
    undo: list[tuple[int, int, str, int]] = []
    for i, ch in enumerate(word):
        r, c = r0 + i * dr, c0 + i * dc
        undo.append((r, c, board[r][c], dir_mask[r][c]))
        board[r][c] = ch
        dir_mask[r][c] |= bit
    return undo


def _revert_placement(
    board: list[list[str]],
    dir_mask: list[list[int]],
    undo: list[tuple[int, int, str, int]],
) -> None:
    for r, c, ch, mask in undo:
        board[r][c] = ch
        dir_mask[r][c] = mask


def _candidate_positions(
    board: list[list[str]],
    dir_mask: list[list[int]],
    word: str,
    letter_index: dict[str, list[tuple[int, int]]],
    size: int = GRID_SIZE,
) -> list[tuple[str, int, int, int]]:
    """Generate legal crossing placements for `word` anchored to existing board letters."""
    seen: set[tuple[str, int, int]] = set()
    options: list[tuple[str, int, int, int]] = []
    for i, ch in enumerate(word):
        for br, bc in letter_index.get(ch, ()):
            for direction in ("across", "down"):
                dr, dc, _ = _dir_step(direction)
                r0, c0 = br - i * dr, bc - i * dc
                key = (direction, r0, c0)
                if key in seen:
                    continue
                seen.add(key)
                ok, crossings = _can_place(
                    board, dir_mask, word, direction, r0, c0, require_crossing=True, size=size
                )
                if ok:
                    options.append((direction, r0, c0, crossings))
    # Sort favoring multi-crossings slightly (keeps solver compact and connected)
    options.sort(key=lambda item: -item[3])
    return options


def _count_crossings_by_word(placements: list[Placement]) -> tuple[list[int], int]:
    cell_owners: dict[tuple[int, int], list[int]] = {}
    for idx, p in enumerate(placements):
        for r, c, _ in p.cells():
            cell_owners.setdefault((r, c), []).append(idx)
    per_word = [0] * len(placements)
    total_intersections = 0
    for owners in cell_owners.values():
        if len(owners) == 2:
            per_word[owners[0]] += 1
            per_word[owners[1]] += 1
            total_intersections += 1
    return per_word, total_intersections


def score_layout(
    placements: list[Placement],
    candidates: list[CandidateWord],
    topic_targets: dict[Topic, int],
    prefs: GridPrefs,
) -> float:
    """Multi-objective score Q = w1*C + w2*X + w3*B - w4*D."""
    per_word_crossings, total_intersections = _count_crossings_by_word(placements)

    # C: connectivity & crossing quality (sweet spot 8..12 intersections)
    c_score = min(total_intersections, 12) - max(0, total_intersections - 13) * 0.5

    # X: accessibility of crossing hubs (reward easier words at higher crossing degree)
    if prefs.prefer_accessible_hubs:
        x_score = sum(
            deg * (1.0 - cand.difficulty)
            for deg, cand in zip(per_word_crossings, candidates)
        )
    else:
        x_score = sum(deg * 0.1 for deg in per_word_crossings)

    # B: topic balance fit (0 at exact target, negative penalty per deviation)
    counts = Counter(c.topic for c in candidates)
    b_score = -sum(abs(counts.get(t, 0) - topic_targets.get(t, 0)) for t in TOPICS)

    # D: structural/difficulty penalties
    d_penalty = 0.0
    if total_intersections < prefs.min_intersections:
        d_penalty += (prefs.min_intersections - total_intersections) * 2.0
    for c in candidates:
        if len(c.answer) < prefs.min_word_len or len(c.answer) > prefs.max_word_len:
            d_penalty += 0.5

    return (
        prefs.w_connectivity * c_score
        + prefs.w_accessibility * x_score
        + prefs.w_topic_balance * b_score
        - prefs.w_difficulty_penalty * d_penalty
    )


def _finalize_solution(
    placements: list[Placement],
    candidates: list[CandidateWord],
    topic_targets: dict[Topic, int],
    prefs: GridPrefs,
    fallback_stage: str,
) -> GridSolution:
    errors = validate_placements(placements, expected_count=WORD_COUNT, size=GRID_SIZE)
    if errors:
        raise GridBuildError(f"Final grid validation failed: {errors}")

    grid = render_grid(placements, size=GRID_SIZE)
    runs = extract_runs(grid, size=GRID_SIZE)
    by_key = {(p.direction, p.row, p.col, p.answer): (p, c) for p, c in zip(placements, candidates)}

    # Sort extracted IDs in standard row-major order (number, A before D)
    sorted_run_items = sorted(
        runs.items(),
        key=lambda kv: (int(kv[0][:-1]), 0 if kv[0][-1] == "A" else 1),
    )

    ordered_ids: list[str] = []
    ordered_placements: list[Placement] = []
    ordered_candidates: list[CandidateWord] = []
    for wid, key in sorted_run_items:
        p, c = by_key[key]
        ordered_ids.append(wid)
        ordered_placements.append(p)
        ordered_candidates.append(c)

    per_word, intersections = _count_crossings_by_word(ordered_placements)
    crossings_map = {wid: deg for wid, deg in zip(ordered_ids, per_word)}
    layout_score = score_layout(ordered_placements, ordered_candidates, topic_targets, prefs)

    return GridSolution(
        placements=ordered_placements,
        candidates=ordered_candidates,
        grid=grid,
        numbered_ids=ordered_ids,
        crossings_count=crossings_map,
        intersections=intersections,
        score=round(layout_score, 4),
        fallback_stage=fallback_stage,
    )


def _search_once(
    pool: list[CandidateWord],
    topic_targets: dict[Topic, int],
    topic_slack: int,
    anchor_idx: int,
    rng: random.Random,
    deadline: float,
    max_nodes: int = 2500,
) -> tuple[list[Placement], list[CandidateWord]] | None:
    """Single bounded backtracking search from a chosen anchor word."""
    board = [["#" for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
    dir_mask = [[0 for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]

    anchor = pool[anchor_idx]
    direction = rng.choice(["across", "down"])
    if direction == "across":
        r0 = rng.choice([2, 3, 4, 5, 6])
        max_c = GRID_SIZE - len(anchor.answer)
        c0 = rng.randint(0, max_c)
    else:
        max_r = GRID_SIZE - len(anchor.answer)
        r0 = rng.randint(0, max_r)
        c0 = rng.choice([2, 3, 4, 5, 6])

    ok, _ = _can_place(board, dir_mask, anchor.answer, direction, r0, c0, require_crossing=False)
    if not ok:
        return None

    undo = _apply_placement(board, dir_mask, anchor.answer, direction, r0, c0)
    placements = [Placement(answer=anchor.answer, direction=direction, row=r0 + 1, col=c0 + 1)]
    chosen = [anchor]
    used_answers = {anchor.answer}
    topic_counts = Counter([anchor.topic])
    nodes = 0

    def backtrack() -> bool:
        nonlocal nodes
        if len(placements) == WORD_COUNT:
            return True
        if nodes >= max_nodes or time.monotonic() >= deadline:
            return False
        nodes += 1

        remaining_slots = WORD_COUNT - len(placements)
        letter_index: dict[str, list[tuple[int, int]]] = {}
        for r in range(GRID_SIZE):
            for c in range(GRID_SIZE):
                if board[r][c] != "#":
                    letter_index.setdefault(board[r][c], []).append((r, c))

        # Order candidates: prefer topics still below target, then slightly longer vowel-rich words
        ranked: list[tuple[float, CandidateWord]] = []
        for cand in pool:
            if cand.answer in used_answers:
                continue
            max_allowed = topic_targets.get(cand.topic, 0) + topic_slack
            if topic_counts[cand.topic] >= max_allowed:
                continue
            deficit = topic_targets.get(cand.topic, 0) - topic_counts[cand.topic]
            priority = deficit * 2.0 + len(cand.answer) * 0.15 + rng.random() * 0.8
            ranked.append((priority, cand))
        ranked.sort(key=lambda item: -item[0])

        if len(ranked) < remaining_slots:
            return False

        for _, cand in ranked:
            options = _candidate_positions(board, dir_mask, cand.answer, letter_index)
            if not options:
                continue
            # Shuffle ties slightly while keeping best crossings first
            top_options = options[: min(4, len(options))]
            for opt_dir, r0_c, c0_c, _ in top_options:
                u = _apply_placement(board, dir_mask, cand.answer, opt_dir, r0_c, c0_c)
                placements.append(
                    Placement(answer=cand.answer, direction=opt_dir, row=r0_c + 1, col=c0_c + 1)
                )
                chosen.append(cand)
                used_answers.add(cand.answer)
                topic_counts[cand.topic] += 1

                if backtrack():
                    return True

                topic_counts[cand.topic] -= 1
                used_answers.remove(cand.answer)
                chosen.pop()
                placements.pop()
                _revert_placement(board, dir_mask, u)
                if nodes >= max_nodes or time.monotonic() >= deadline:
                    return False
        return False

    try:
        if backtrack():
            return list(placements), list(chosen)
        return None
    finally:
        _revert_placement(board, dir_mask, undo)


def _dedupe_candidates(candidates: list[CandidateWord]) -> list[CandidateWord]:
    seen: set[str] = set()
    unique: list[CandidateWord] = []
    for c in candidates:
        if c.answer not in seen:
            seen.add(c.answer)
            unique.append(c)
    return unique


def build_grid(
    candidates: list[CandidateWord],
    topic_targets: dict[Topic, int],
    prefs: GridPrefs | None = None,
    *,
    time_budget_seconds: float = 6.0,
    max_restarts: int = 80,
    seed: int | None = 42,
) -> GridSolution:
    """Build and independently validate an 8-word connected 9x9 crossword.

    Follows an explicit 6-step fallback hierarchy:
      1. preferred (exact topic_targets + preferred lengths)
      2. relaxed_topics (topic_slack = 1)
      3. expanded_pool (topic_slack = 2, min_intersections = 7)
      4. alternate_anchors (all candidate anchors, topic_slack = 3)
      5. alternate_lengths (full 3..9 length range, topic_slack = WORD_COUNT)
      6. raise GridBuildError explicitly
    """
    prefs = prefs or GridPrefs()
    rng = random.Random(seed)
    all_unique = _dedupe_candidates(candidates)
    if len(all_unique) < WORD_COUNT:
        raise GridBuildError(
            f"Need at least {WORD_COUNT} unique candidates, got {len(all_unique)}"
        )

    preferred_pool = [
        c for c in all_unique if prefs.min_word_len <= len(c.answer) <= prefs.max_word_len
    ]
    start = time.monotonic()
    total_deadline = start + time_budget_seconds

    stages: list[tuple[str, list[CandidateWord], int, int, int]] = [
        ("preferred", preferred_pool, 0, max(12, max_restarts // 3), prefs.min_intersections),
        ("relaxed_topics", preferred_pool, 1, max(12, max_restarts // 4), prefs.min_intersections),
        ("expanded_pool", all_unique, 2, max(12, max_restarts // 5), 7),
        ("alternate_anchors", all_unique, 3, max(12, max_restarts // 5), 7),
        ("alternate_lengths", all_unique, WORD_COUNT, max(15, max_restarts // 4), 7),
    ]

    best_solution: GridSolution | None = None
    attempts_made = 0

    for stage_name, pool, slack, restarts, min_int in stages:
        if len(pool) < WORD_COUNT:
            continue
        stage_deadline = min(total_deadline, time.monotonic() + max(0.8, time_budget_seconds / 4))
        stage_best: GridSolution | None = None

        anchor_indices = list(range(len(pool)))
        # Favor longer words as anchors for higher crossing potential
        anchor_indices.sort(key=lambda idx: (-len(pool[idx].answer), rng.random()))

        for r in range(restarts):
            if time.monotonic() >= stage_deadline or time.monotonic() >= total_deadline:
                break
            attempts_made += 1
            anchor_idx = anchor_indices[r % len(anchor_indices)]
            found = _search_once(
                pool=pool,
                topic_targets=topic_targets,
                topic_slack=slack,
                anchor_idx=anchor_idx,
                rng=rng,
                deadline=stage_deadline,
            )
            if found is None:
                continue
            placements, chosen = found
            sol = _finalize_solution(placements, chosen, topic_targets, prefs, stage_name)
            if sol.intersections < min_int and stage_name in ("preferred", "relaxed_topics"):
                if best_solution is None or sol.score > best_solution.score:
                    best_solution = sol
                continue
            if stage_best is None or sol.score > stage_best.score:
                stage_best = sol
            # Collect a couple of good candidates in the stage before returning
            if stage_best is not None and r >= 6:
                break

        if stage_best is not None:
            return stage_best

    if best_solution is not None:
        return best_solution

    raise GridBuildError(
        f"Failed to build valid 8-word 9x9 grid after {attempts_made} attempts across "
        f"{len(all_unique)} unique candidates (time budget {time_budget_seconds}s)."
    )
