"""Stage A quantitative diagnosis, pure target-band objective, and v0-vs-v5 ablation summaries."""

from __future__ import annotations

from typing import Any

from .models import (
    CreatorPuzzle,
    PERSONA_MISS_LIMITS,
    PERSONA_TOPIC,
    PersonaName,
    PersonaPlay,
    PersonaTelemetry,
    RoundDiagnosis,
    WordTelemetry,
)


def band_loss(solved: int, target_min: int = 5, target_max: int = 6) -> float:
    """Pure target-band penalty: 0 when 5 <= s <= 6, linear outside the band."""
    if solved < target_min:
        return float(target_min - solved)
    if solved > target_max:
        return float(solved - target_max)
    return 0.0


def compute_objective(
    scores: list[int],
    *,
    target_min: int = 5,
    target_max: int = 6,
    tie_break_lambda: float = 0.05,
) -> tuple[float, float, float]:
    """Return (band_loss_total, midpoint_penalty, total_loss).

    NOTE: `gave_up` is intentionally NOT included in loss — it is tracked separately as a diagnostic.
    """
    midpoint = (target_min + target_max) / 2.0
    b_total = sum(band_loss(s, target_min, target_max) for s in scores)
    m_pen = tie_break_lambda * sum(abs(s - midpoint) for s in scores)
    return round(b_total, 4), round(m_pen, 4), round(b_total + m_pen, 4)


def diagnose_round(
    puzzle: CreatorPuzzle,
    plays: list[PersonaPlay],
    solved_with_crossing: dict[PersonaName, dict[str, bool]] | None = None,
    *,
    target_min: int = 5,
    target_max: int = 6,
    tie_break_lambda: float = 0.05,
) -> RoundDiagnosis:
    """Deterministically compute Stage A persona + per-word telemetry purely in Python."""
    cross_info = solved_with_crossing or {}
    words_by_id = {w.id: w for w in puzzle.words}
    solved_by_persona: dict[PersonaName, set[str]] = {}
    persona_metrics: list[PersonaTelemetry] = []
    flags: list[str] = []

    for p in plays:
        fav_topic = PERSONA_TOPIC[p.persona]
        streak = 0
        max_streak = 0
        solved: set[str] = set()
        empty = 0
        wrong = 0

        for a in p.attempts:
            if a.word not in words_by_id:
                continue
            if a.guess == words_by_id[a.word].answer:
                solved.add(a.word)
                streak = 0
            else:
                streak += 1
                max_streak = max(max_streak, streak)
                if a.guess == "":
                    empty += 1
                else:
                    wrong += 1

        solved_by_persona[p.persona] = solved
        in_topic_ids = {w.id for w in puzzle.words if w.topic == fav_topic}
        out_topic_ids = {w.id for w in puzzle.words if w.topic != fav_topic}
        in_solved = len(solved & in_topic_ids)
        out_solved = len(solved & out_topic_ids)
        b_loss = band_loss(p.words_solved, target_min, target_max)

        if p.words_solved < target_min:
            flags.append(f"{p.persona}_below_band:{p.words_solved}")
        elif p.words_solved > target_max:
            flags.append(f"{p.persona}_above_band:{p.words_solved}")
        if p.gave_up:
            flags.append(f"{p.persona}_gave_up_diagnostic")

        persona_metrics.append(
            PersonaTelemetry(
                persona=p.persona,
                words_solved=p.words_solved,
                in_topic_solved=in_solved,
                in_topic_total=len(in_topic_ids),
                out_of_topic_solved=out_solved,
                out_of_topic_total=len(out_topic_ids),
                attempts_count=len(p.attempts),
                empty_guesses=empty,
                wrong_guesses=wrong,
                max_miss_streak=max_streak,
                miss_limit=PERSONA_MISS_LIMITS[p.persona],
                gave_up=p.gave_up,
                band_loss=b_loss,
                distance_to_midpoint=round(abs(p.words_solved - ((target_min + target_max) / 2.0)), 4),
            )
        )

    word_metrics: list[WordTelemetry] = []
    all_failed: list[str] = []
    all_solved_headline: list[str] = []
    failed_hubs: list[str] = []
    all_personas: list[PersonaName] = [
        "sports_fan",
        "entertainment_fan",
        "current_affairs_fan",
    ]

    for w in puzzle.words:
        meta = puzzle.word_metadata[w.id]
        solvers = [pn for pn in all_personas if w.id in solved_by_persona.get(pn, set())]
        non_solvers = [pn for pn in all_personas if pn not in solvers]
        crossing_used = {pn: bool(cross_info.get(pn, {}).get(w.id, False)) for pn in solvers}

        if len(solvers) == 0:
            all_failed.append(w.id)
        if len(solvers) == 3 and meta.answer_in_headline:
            all_solved_headline.append(w.id)
        if len(solvers) <= 1 and meta.crossings_count >= 2:
            failed_hubs.append(w.id)

        word_metrics.append(
            WordTelemetry(
                word_id=w.id,
                topic=w.topic,
                answer_length=meta.answer_length,
                clue_style=meta.clue_style,
                answer_in_headline=meta.answer_in_headline,
                crossings_count=meta.crossings_count,
                difficulty_target=meta.difficulty,
                personas_solved=solvers,
                solved_by_count=len(solvers),
                solved_with_crossing_revealed=crossing_used,
                failed_by=non_solvers,
            )
        )

    if all_failed:
        flags.append(f"all_failed_words:{','.join(all_failed)}")
    if all_solved_headline:
        flags.append(f"all_solved_headline_words:{','.join(all_solved_headline)}")
    if failed_hubs:
        flags.append(f"hard_hub_words:{','.join(failed_hubs)}")

    b_total, m_pen, total = compute_objective(
        [p.words_solved for p in plays],
        target_min=target_min,
        target_max=target_max,
        tie_break_lambda=tie_break_lambda,
    )
    gave_up_count = sum(1 for p in plays if p.gave_up)
    all_in_band = all(target_min <= p.words_solved <= target_max for p in plays)

    return RoundDiagnosis(
        puzzle_id=puzzle.puzzle_id,
        news_date=puzzle.news_date,
        policy_version=puzzle.policy_version,
        band_loss_total=b_total,
        midpoint_penalty=m_pen,
        total_loss=total,
        gave_up_count=gave_up_count,
        all_in_target_band=all_in_band,
        persona_metrics=persona_metrics,
        word_metrics=word_metrics,
        flags=flags,
    )


def summarize_ablation_group(diagnoses: list[RoundDiagnosis]) -> dict[str, Any]:
    """Aggregate metrics across held-out evaluation dates for baseline vs final comparison."""
    n = len(diagnoses)
    if n == 0:
        return {}
    by_p: dict[str, list[int]] = {
        "sports_fan": [],
        "entertainment_fan": [],
        "current_affairs_fan": [],
    }
    in_band_hits = 0
    total_persona_plays = 0
    for d in diagnoses:
        for pm in d.persona_metrics:
            by_p[pm.persona].append(pm.words_solved)
            total_persona_plays += 1
            if 5 <= pm.words_solved <= 6:
                in_band_hits += 1

    sports_avg = sum(by_p["sports_fan"]) / n
    ent_avg = sum(by_p["entertainment_fan"]) / n
    ca_avg = sum(by_p["current_affairs_fan"]) / n
    overall_avg = (sports_avg + ent_avg + ca_avg) / 3.0

    return {
        "dates": [d.news_date for d in diagnoses],
        "n_puzzles": n,
        "sports_avg": round(sports_avg, 2),
        "entertainment_avg": round(ent_avg, 2),
        "current_affairs_avg": round(ca_avg, 2),
        "overall_avg": round(overall_avg, 2),
        "target_band_hit_rate": round(in_band_hits / total_persona_plays, 3),
        "avg_band_loss": round(sum(d.band_loss_total for d in diagnoses) / n, 3),
        "avg_total_loss": round(sum(d.total_loss for d in diagnoses) / n, 3),
        "total_gave_ups": sum(d.gave_up_count for d in diagnoses),
    }


def format_ablation_markdown(baseline: dict[str, Any], final: dict[str, Any]) -> str:
    """Format apples-to-apples baseline v0 vs final v5 held-out comparison table."""
    lines = [
        "# Shabd-Soch — Baseline (v0) vs Final (v5) Held-Out Evaluation",
        "",
        f"Evaluated on identical cached unseen dates: `{', '.join(baseline.get('dates', []))}`",
        "",
        "> Note: 3 held-out dates provide preliminary evidence of improvement, not statistical proof of generalisation.",
        "",
        "| Metric | Baseline v0 | Final v5 | Delta |",
        "| :--- | :---: | :---: | :---: |",
    ]
    rows = [
        ("Sports avg solved", "sports_avg"),
        ("Entertainment avg solved", "entertainment_avg"),
        ("Current affairs avg solved", "current_affairs_avg"),
        ("Overall avg solved", "overall_avg"),
        ("Target-band hit rate (5–6)", "target_band_hit_rate"),
        ("Avg band loss (lower better)", "avg_band_loss"),
        ("Avg total loss (lower better)", "avg_total_loss"),
        ("Total give-ups (diagnostic)", "total_gave_ups"),
    ]
    for label, key in rows:
        b = baseline.get(key, 0.0)
        f = final.get(key, 0.0)
        delta = round(float(f) - float(b), 3)
        sign = "+" if delta > 0 else ""
        lines.append(f"| {label} | {b} | {f} | {sign}{delta} |")
    lines.append("")
    return "\n".join(lines)
