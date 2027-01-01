"""Unattended 5-round self-improvement loop, final 3-day run, and controlled v0-vs-v5 ablation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import check_puzzle

from .creator import create_puzzle_for_date
from .evaluator import (
    diagnose_round,
    format_ablation_markdown,
    summarize_ablation_group,
)
from .llm import GeminiClient
from .logging_utils import atomic_write_json, atomic_write_text, read_json, write_improvement_logs
from .models import CreatorPolicy, CreatorPuzzle, RoundDiagnosis, RoundLog
from .news import load_or_fetch_news
from .player import (
    FrozenLLMPlayer,
    compute_player_fingerprint,
    play_all_personas,
)
from .reflector import apply_reflection_update, propose_reflection, should_rollback


def load_experiment_config(path: Path = Path("configs/experiment.json")) -> dict[str, Any]:
    return read_json(path)


def load_manifest(path: Path = Path("data/experiment_manifest.json")) -> tuple[list[str], list[str]]:
    data = read_json(path)
    train_dates: list[str] = list(data["training_dates"])
    eval_dates: list[str] = list(data["evaluation_dates"])
    overlap = set(train_dates) & set(eval_dates)
    if overlap:
        raise ValueError(f"Data leakage detected: training & evaluation dates overlap: {sorted(overlap)}")
    if len(set(train_dates)) != 5:
        raise ValueError(f"Expected 5 distinct training dates, got {train_dates}")
    if len(set(eval_dates)) != 3:
        raise ValueError(f"Expected 3 distinct evaluation dates, got {eval_dates}")
    return train_dates, eval_dates


def _assert_official_valid(puzzle_dict: dict[str, Any], label: str) -> None:
    errs = check_puzzle.check(puzzle_dict)
    if errs:
        raise RuntimeError(f"Official check_puzzle.py FAILED for {label}: {errs}")


def run_self_improvement_loop(
    *,
    manifest_path: Path = Path("data/experiment_manifest.json"),
    initial_policy_path: Path = Path("configs/initial_policy.json"),
    config_path: Path = Path("configs/experiment.json"),
    outputs_dir: Path = Path("outputs"),
    resume: bool = True,
) -> list[RoundLog]:
    """Run all 5 unattended rounds with atomic checkpoints and unchanged Player fingerprint."""
    train_dates, _ = load_manifest(manifest_path)
    cfg = load_experiment_config(config_path)
    llm = GeminiClient()

    player = FrozenLLMPlayer(
        llm=llm,
        temperature=float(cfg["player_temperature"]),
        max_output_tokens=int(cfg["player_max_output_tokens"]),
    )
    fingerprint = compute_player_fingerprint(
        model=llm.model,
        temperature=float(cfg["player_temperature"]),
        max_output_tokens=int(cfg["player_max_output_tokens"]),
        digest_limit=int(cfg["news_digest_limit"]),
        body_char_limit=int(cfg["body_char_limit"]),
    )

    policies_dir = outputs_dir / "policies"
    rounds_dir = outputs_dir / "rounds"
    log_json_path = outputs_dir / "improvement_log.json"
    log_md_path = outputs_dir / "improvement_log.md"

    # Save immutable snapshot of initial v0 policy
    current_policy = CreatorPolicy.model_validate(read_json(initial_policy_path))
    atomic_write_json(policies_dir / "policy_r0.json", current_policy.model_dump())

    round_logs: list[RoundLog] = []
    previous_policy: CreatorPolicy | None = None
    best_policy = current_policy
    best_loss = float("inf")

    if resume and log_json_path.exists():
        existing = read_json(log_json_path)
        round_logs = [RoundLog.model_validate(item) for item in existing]
        for r in round_logs:
            if r.player_fingerprint != fingerprint:
                raise RuntimeError(
                    "Player fingerprint changed across resumed rounds! Refusing to mix runs."
                )
            if r.diagnosis.total_loss < best_loss:
                best_loss = r.diagnosis.total_loss
                best_path = policies_dir / f"policy_r{r.policy_version_used}.json"
                if best_path.exists():
                    best_policy = CreatorPolicy.model_validate(read_json(best_path))
        if round_logs:
            last = round_logs[-1]
            last_policy_path = policies_dir / f"policy_r{last.next_policy_version}.json"
            prev_policy_path = policies_dir / f"policy_r{last.policy_version_used}.json"
            if last_policy_path.exists():
                current_policy = CreatorPolicy.model_validate(read_json(last_policy_path))
            if prev_policy_path.exists():
                previous_policy = CreatorPolicy.model_validate(read_json(prev_policy_path))

    start_round = len(round_logs) + 1
    for round_num in range(start_round, len(train_dates) + 1):
        news_date = train_dates[round_num - 1]
        puzzle_id = f"round-{round_num}"
        print(f"[Round {round_num}/5] Date={news_date} Policy=v{current_policy.version}")

        articles = load_or_fetch_news(
            news_date,
            page_size=int(cfg["guardian_page_size"]),
        )
        puzzle, rejections = create_puzzle_for_date(
            puzzle_id=puzzle_id,
            news_date=news_date,
            articles=articles,
            policy=current_policy,
            llm=llm,
            time_budget_seconds=float(cfg["grid_time_budget_seconds"]),
            max_restarts=int(cfg["grid_max_restarts"]),
            temperature=float(cfg["creator_temperature"]),
            max_output_tokens=int(cfg["creator_max_output_tokens"]),
            seed=100 + round_num,
        )
        if rejections:
            print(f"  Candidate provenance rejections: {rejections}")

        plays, cross_meta = play_all_personas(
            puzzle,
            articles,
            player,
            digest_limit=int(cfg["news_digest_limit"]),
            body_char_limit=int(cfg["body_char_limit"]),
        )
        submission = puzzle.to_submission_dict(plays)
        _assert_official_valid(submission, puzzle_id)

        diagnosis = diagnose_round(
            puzzle,
            plays,
            solved_with_crossing=cross_meta,
            target_min=int(cfg["target_min_solved"]),
            target_max=int(cfg["target_max_solved"]),
            tie_break_lambda=float(cfg["tie_break_lambda"]),
        )

        # Update best policy tracking before reflecting
        rolled_back = False
        if diagnosis.total_loss <= best_loss:
            best_loss = diagnosis.total_loss
            best_policy = current_policy
        elif should_rollback(diagnosis.total_loss, best_loss, margin=2.0):
            rolled_back = True

        history_summary = [
            {
                "round": r.round_number,
                "date": r.news_date,
                "policy_version": r.policy_version_used,
                "scores": {m.persona: m.words_solved for m in r.diagnosis.persona_metrics},
                "total_loss": r.diagnosis.total_loss,
                "applied_changes": r.applied_changes,
            }
            for r in round_logs
        ]

        reflection = propose_reflection(
            previous_policy=previous_policy,
            current_policy=current_policy,
            diagnosis=diagnosis,
            history_summary=history_summary,
            llm=llm,
            temperature=float(cfg["reflector_temperature"]),
            max_output_tokens=int(cfg["reflector_max_output_tokens"]),
        )

        base_for_update = best_policy if rolled_back else current_policy
        next_policy, applied_changes = apply_reflection_update(
            base_for_update,
            reflection,
            max_difficulty_step=float(cfg["max_difficulty_step"]),
            max_topic_step=int(cfg["max_topic_step"]),
            max_guidelines=int(cfg["max_guidelines"]),
            max_new_guidelines=int(cfg["max_new_guidelines_per_round"]),
        )
        # Ensure sequential version numbering even after rollback
        next_policy = next_policy.model_copy(
            update={"version": round_num, "parent_version": base_for_update.version}
        )

        # Atomic checkpoint writes
        atomic_write_json(rounds_dir / f"{puzzle_id}.json", submission)
        atomic_write_json(rounds_dir / f"creator_{puzzle_id}.json", puzzle.model_dump())
        atomic_write_json(policies_dir / f"policy_r{round_num}.json", next_policy.model_dump())

        round_log = RoundLog(
            round_number=round_num,
            news_date=news_date,
            puzzle_id=puzzle_id,
            policy_version_used=current_policy.version,
            next_policy_version=next_policy.version,
            player_fingerprint=fingerprint,
            diagnosis=diagnosis,
            reflection=reflection,
            applied_changes=applied_changes,
            rolled_back_to_best=rolled_back,
        )
        round_logs.append(round_log)
        write_improvement_logs(round_logs, log_json_path, log_md_path)

        scores_str = ", ".join(f"{m.persona}={m.words_solved}/8" for m in diagnosis.persona_metrics)
        print(
            f"  Scores: {scores_str} | band_loss={diagnosis.band_loss_total:.1f} "
            f"| total_loss={diagnosis.total_loss:.3f} | gave_up={diagnosis.gave_up_count}"
            f"{' [ROLLBACK->best]' if rolled_back else ''}"
        )

        previous_policy = current_policy
        current_policy = next_policy

    return round_logs


def _run_policy_on_eval_dates(
    *,
    policy: CreatorPolicy,
    eval_dates: list[str],
    cfg: dict[str, Any],
    llm: GeminiClient,
    out_dir: Path,
    id_prefix: str,
) -> list[RoundDiagnosis]:
    player = FrozenLLMPlayer(
        llm=llm,
        temperature=float(cfg["player_temperature"]),
        max_output_tokens=int(cfg["player_max_output_tokens"]),
    )
    diagnoses: list[RoundDiagnosis] = []
    for idx, news_date in enumerate(eval_dates, start=1):
        puzzle_id = f"{id_prefix}-{idx}"
        sub_path = out_dir / f"{puzzle_id}.json"
        creator_path = out_dir / f"creator_{puzzle_id}.json"

        # Reuse completed eval checkpoints if present
        if sub_path.exists() and creator_path.exists():
            from .models import PersonaPlay

            submission = read_json(sub_path)
            _assert_official_valid(submission, puzzle_id)
            puzzle = CreatorPuzzle.model_validate(read_json(creator_path))
            plays = [PersonaPlay.model_validate(p) for p in submission["plays"]]
            diag = diagnose_round(
                puzzle,
                plays,
                target_min=int(cfg["target_min_solved"]),
                target_max=int(cfg["target_max_solved"]),
                tie_break_lambda=float(cfg["tie_break_lambda"]),
            )
            diagnoses.append(diag)
            print(f"  [Eval v{policy.version}] Reused cached {puzzle_id} ({news_date})")
            continue

        print(f"  [Eval v{policy.version}] Running {puzzle_id} ({news_date})...")
        articles = load_or_fetch_news(
            news_date,
            page_size=int(cfg["guardian_page_size"]),
        )
        puzzle, _ = create_puzzle_for_date(
            puzzle_id=puzzle_id,
            news_date=news_date,
            articles=articles,
            policy=policy,
            llm=llm,
            time_budget_seconds=float(cfg["grid_time_budget_seconds"]),
            max_restarts=int(cfg["grid_max_restarts"]),
            temperature=float(cfg["creator_temperature"]),
            max_output_tokens=int(cfg["creator_max_output_tokens"]),
            seed=500 + idx,
        )
        plays, cross_meta = play_all_personas(
            puzzle,
            articles,
            player,
            digest_limit=int(cfg["news_digest_limit"]),
            body_char_limit=int(cfg["body_char_limit"]),
        )
        submission = puzzle.to_submission_dict(plays)
        _assert_official_valid(submission, puzzle_id)
        atomic_write_json(sub_path, submission)
        atomic_write_json(creator_path, puzzle.model_dump())

        diag = diagnose_round(
            puzzle,
            plays,
            solved_with_crossing=cross_meta,
            target_min=int(cfg["target_min_solved"]),
            target_max=int(cfg["target_max_solved"]),
            tie_break_lambda=float(cfg["tie_break_lambda"]),
        )
        scores_str = ", ".join(f"{m.persona}={m.words_solved}/8" for m in diag.persona_metrics)
        print(f"    -> {scores_str} | band_loss={diag.band_loss_total:.1f}")
        diagnoses.append(diag)
    return diagnoses


def run_final_puzzles(
    *,
    manifest_path: Path = Path("data/experiment_manifest.json"),
    policy_path: Path = Path("outputs/policies/policy_r5.json"),
    config_path: Path = Path("configs/experiment.json"),
    final_dir: Path = Path("outputs/final"),
) -> list[RoundDiagnosis]:
    """Generate official final-1.json, final-2.json, final-3.json on 3 unseen dates."""
    _, eval_dates = load_manifest(manifest_path)
    cfg = load_experiment_config(config_path)
    policy = CreatorPolicy.model_validate(read_json(policy_path))
    llm = GeminiClient()
    return _run_policy_on_eval_dates(
        policy=policy,
        eval_dates=eval_dates,
        cfg=cfg,
        llm=llm,
        out_dir=final_dir,
        id_prefix="final",
    )


def run_ablation(
    *,
    manifest_path: Path = Path("data/experiment_manifest.json"),
    baseline_policy_path: Path = Path("configs/initial_policy.json"),
    final_policy_path: Path = Path("outputs/policies/policy_r5.json"),
    config_path: Path = Path("configs/experiment.json"),
    ablation_dir: Path = Path("outputs/ablation"),
) -> dict[str, Any]:
    """Run Baseline v0 vs Final v5 on the exact same cached unseen dates and frozen Player."""
    _, eval_dates = load_manifest(manifest_path)
    cfg = load_experiment_config(config_path)
    llm = GeminiClient()

    base_policy = CreatorPolicy.model_validate(read_json(baseline_policy_path))
    final_policy = CreatorPolicy.model_validate(read_json(final_policy_path))

    base_diags = _run_policy_on_eval_dates(
        policy=base_policy,
        eval_dates=eval_dates,
        cfg=cfg,
        llm=llm,
        out_dir=ablation_dir / "v0",
        id_prefix="final",
    )
    final_diags = _run_policy_on_eval_dates(
        policy=final_policy,
        eval_dates=eval_dates,
        cfg=cfg,
        llm=llm,
        out_dir=ablation_dir / "v5",
        id_prefix="final",
    )

    base_summary = summarize_ablation_group(base_diags)
    final_summary = summarize_ablation_group(final_diags)
    result = {"baseline_v0": base_summary, "final_v5": final_summary}

    atomic_write_json(ablation_dir / "summary.json", result)
    atomic_write_text(
        ablation_dir / "summary.md",
        format_ablation_markdown(base_summary, final_summary),
    )
    return result
