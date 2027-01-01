"""Atomic file writes and machine-written improvement log formatters."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .models import RoundLog


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Write text atomically via temp file + os.replace to protect checkpoints."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_improvement_logs(
    round_logs: list[RoundLog],
    json_path: Path,
    md_path: Path,
) -> None:
    """Write both structured JSON and readable Markdown improvement logs."""
    atomic_write_json(json_path, [r.model_dump() for r in round_logs])

    lines = [
        "# Shabd-Soch — Improvement Log",
        "",
        "Generated automatically after each unattended round.",
        "",
        "| Round | Date | Policy | Sports | Entertainment | Current Affairs | Gave Up | Band Loss | Total Loss | Next Policy |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in round_logs:
        by_p = {m.persona: m for m in r.diagnosis.persona_metrics}
        sp = by_p["sports_fan"].words_solved
        en = by_p["entertainment_fan"].words_solved
        ca = by_p["current_affairs_fan"].words_solved
        lines.append(
            f"| {r.round_number} | {r.news_date} | v{r.policy_version_used} | "
            f"{sp}/8 | {en}/8 | {ca}/8 | {r.diagnosis.gave_up_count} | "
            f"{r.diagnosis.band_loss_total:.1f} | {r.diagnosis.total_loss:.3f} | "
            f"v{r.next_policy_version}{' (rollback)' if r.rolled_back_to_best else ''} |"
        )

    lines.append("")
    for r in round_logs:
        lines.extend(
            [
                f"## Round {r.round_number} ({r.news_date}) — `v{r.policy_version_used} -> v{r.next_policy_version}`",
                "",
                f"- **Puzzle ID**: `{r.puzzle_id}`",
                f"- **All in target band (5–6)**: `{r.diagnosis.all_in_target_band}`",
                f"- **Stage A flags**: {', '.join(r.diagnosis.flags) if r.diagnosis.flags else 'none'}",
                f"- **Rationale**: {r.reflection.rationale}",
                f"- **Applied changes**: `{json.dumps(r.applied_changes, ensure_ascii=False)}`",
                "",
                "### Diagnosis",
            ]
        )
        for d in r.reflection.diagnosis:
            lines.append(
                f"- **{d.persona}**: {d.observation} *(evidence: {d.evidence})* → {d.recommendation}"
            )
        lines.append("")

    atomic_write_text(md_path, "\n".join(lines).strip() + "\n")
