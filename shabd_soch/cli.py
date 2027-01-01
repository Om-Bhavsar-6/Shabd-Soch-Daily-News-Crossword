"""Unified CLI for Shabd-Soch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import check_puzzle

from .apiverve import fetch_apiverve_crossword
from .loop import load_manifest, run_ablation, run_final_puzzles, run_self_improvement_loop
from .news import load_or_fetch_news, summarize_news_coverage


def _cmd_probe_news(args: argparse.Namespace) -> int:
    if args.dates:
        dates = args.dates
    else:
        train_dates, eval_dates = load_manifest(Path(args.manifest))
        dates = train_dates + eval_dates

    for d in dates:
        try:
            articles = load_or_fetch_news(d, force_refresh=args.refresh)
            summary = summarize_news_coverage(articles, d)
            print(json.dumps(summary))
        except Exception as exc:
            print(json.dumps({"date": d, "error": str(exc)}))
    return 0


def _cmd_fetch_news(args: argparse.Namespace) -> int:
    articles = load_or_fetch_news(args.date, force_refresh=args.refresh)
    print(json.dumps(summarize_news_coverage(articles, args.date), indent=2))
    return 0


def _cmd_fetch_apiverve(args: argparse.Namespace) -> int:
    puzzle = fetch_apiverve_crossword(
        size=args.size,
        theme=args.theme,
        difficulty=args.difficulty,
        include_images=args.images,
    )
    print(
        json.dumps(
            {
                "provider": puzzle.provider,
                "size": puzzle.size,
                "theme": puzzle.theme,
                "difficulty": puzzle.difficulty,
                "dimensions": f"{puzzle.rows}x{puzzle.columns}",
                "clue_count": len(puzzle.clues),
                "saved_to": f"outputs/apiverve/{args.size}_{args.theme}_{args.difficulty}.json",
            },
            indent=2,
        )
    )
    return 0


def _cmd_run_loop(args: argparse.Namespace) -> int:
    logs = run_self_improvement_loop(resume=not args.fresh)
    print(f"Completed {len(logs)} round(s). Logs written to outputs/improvement_log.md")
    return 0


def _cmd_run_final(_: argparse.Namespace) -> int:
    diags = run_final_puzzles()
    for d in diags:
        scores = ", ".join(f"{m.persona}={m.words_solved}/8" for m in d.persona_metrics)
        print(f"{d.puzzle_id} ({d.news_date}): {scores} | band_loss={d.band_loss_total:.1f}")
    return 0


def _cmd_evaluate(_: argparse.Namespace) -> int:
    res = run_ablation()
    print(json.dumps(res, indent=2))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    targets = [Path(p) for p in args.files]
    if not targets:
        targets = sorted(Path("outputs/final").glob("final-*.json"))
    if not targets:
        print("No puzzle JSON files found to validate.")
        return 1
    bad = False
    for path in targets:
        errs = check_puzzle.check(json.loads(path.read_text(encoding="utf-8")))
        bad |= bool(errs)
        print(f"{'FAIL' if errs else 'PASS'} {path}")
        for e in errs:
            print(f"  - {e}")
    return 1 if bad else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shabd_soch", description="Shabd-Soch crossword engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_probe = sub.add_parser("probe-news", help="Verify Guardian date coverage for manifest/custom dates")
    p_probe.add_argument("--manifest", default="data/experiment_manifest.json")
    p_probe.add_argument("--dates", nargs="*")
    p_probe.add_argument("--refresh", action="store_true")
    p_probe.set_defaults(func=_cmd_probe_news)

    p_fetch = sub.add_parser("fetch-news", help="Fetch and cache Guardian news for one exact date")
    p_fetch.add_argument("date")
    p_fetch.add_argument("--refresh", action="store_true")
    p_fetch.set_defaults(func=_cmd_fetch_news)

    p_apv = sub.add_parser("fetch-apiverve", help="Fetch companion crossword from APIverve")
    p_apv.add_argument("--size", default="medium")
    p_apv.add_argument("--theme", default="animals")
    p_apv.add_argument("--difficulty", default="medium")
    p_apv.add_argument("--images", action="store_true")
    p_apv.set_defaults(func=_cmd_fetch_apiverve)

    p_loop = sub.add_parser("run-loop", help="Run all 5 unattended self-improvement rounds")
    p_loop.add_argument("--fresh", action="store_true", help="Ignore existing checkpoints and start from round 1")
    p_loop.set_defaults(func=_cmd_run_loop)

    p_final = sub.add_parser("run-final", help="Generate final-1..3.json on 3 unseen dates")
    p_final.set_defaults(func=_cmd_run_final)

    p_eval = sub.add_parser("evaluate", help="Run controlled v0 vs v5 ablation on 3 unseen dates")
    p_eval.set_defaults(func=_cmd_evaluate)

    p_val = sub.add_parser("validate", help="Run official check_puzzle.py against puzzle JSON files")
    p_val.add_argument("files", nargs="*")
    p_val.set_defaults(func=_cmd_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
