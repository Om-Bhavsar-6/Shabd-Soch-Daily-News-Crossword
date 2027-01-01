"""Companion client for APIverve Crossword Generator API (GET /v1/crossword).

NOTE: APIverve generates static themed crosswords without custom words or news provenance.
Puzzles from this module are cached under outputs/apiverve/ and kept strictly separate from
outputs/rounds/ and outputs/final/ (which must satisfy dubdub's check_puzzle.py contract).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from .grid import extract_runs
from .logging_utils import atomic_write_json
from .models import ClassicClue, ClassicPuzzle

load_dotenv()

APIVERVE_CROSSWORD_URL = "https://api.apiverve.com/v1/crossword"


class APIverveError(RuntimeError):
    """Raised when the APIverve Crossword API request fails or returns an error envelope."""


def normalize_apiverve_response(payload: dict[str, Any]) -> ClassicPuzzle:
    """Normalize APIverve's JSON envelope into a typed ClassicPuzzle model."""
    if payload.get("status") != "ok":
        raise APIverveError(f"APIverve returned status={payload.get('status')!r}: {payload.get('error')}")

    data = payload.get("data") or {}
    dims = data.get("dimensions") or {}
    raw_grid = data.get("grid") or []
    rows = int(dims.get("rows") or data.get("size") or len(raw_grid))
    cols = int(dims.get("columns") or data.get("size") or (len(raw_grid[0]) if raw_grid else 0))

    grid_lines: list[str] = []
    for row in raw_grid:
        line = "".join((ch.upper() if isinstance(ch, str) and ch.strip() else "#") for ch in row)
        grid_lines.append(line)

    # Derive (direction, row, col, answer) from the grid itself when APIverve omits row/column
    derived_by_key: dict[tuple[str, str], tuple[int, int]] = {}
    if grid_lines and rows == cols:
        for _wid, (direction, r1, c1, word) in extract_runs(grid_lines, size=rows).items():
            derived_by_key[(direction, word)] = (r1, c1)

    # Live APIverve uses top-level `data.across` / `data.down`; fallback to `data.clues.{across,down}`
    clues_obj = data.get("clues") or {}
    clues: list[ClassicClue] = []
    for direction in ("across", "down"):
        items = data.get(direction) if isinstance(data.get(direction), list) else clues_obj.get(direction, [])
        for item in items:
            ans = str(item.get("answer", "")).strip().upper()
            if "row" in item and "column" in item:
                r1 = int(item["row"]) + 1
                c1 = int(item["column"]) + 1
            else:
                r1, c1 = derived_by_key.get((direction, ans), (0, 0))
            clues.append(
                ClassicClue(
                    number=int(item["number"]),
                    direction=direction,
                    row=r1,
                    col=c1,
                    clue=str(item.get("clue", "")).strip(),
                    answer=ans,
                )
            )

    return ClassicPuzzle(
        provider="apiverve",
        size=str(data.get("size", "")),
        theme=str(data.get("theme", "")),
        difficulty=str(data.get("difficulty", "")),
        rows=rows,
        columns=cols,
        grid=grid_lines,
        clues=clues,
        image_url=data.get("image"),
        solution_image_url=data.get("solutionImage"),
    )


def fetch_apiverve_crossword(
    *,
    size: str = "medium",
    theme: str = "animals",
    difficulty: str = "medium",
    include_images: bool = False,
    api_key: str | None = None,
    timeout: float = 20.0,
    save_dir: Path | None = Path("outputs/apiverve"),
) -> ClassicPuzzle:
    """Fetch a companion themed crossword from APIverve and optionally cache it."""
    key = api_key or os.getenv("APIVERVE_API_KEY")
    if not key:
        raise APIverveError(
            "APIVERVE_API_KEY is not set. Add it to your gitignored .env file."
        )

    params: dict[str, Any] = {
        "size": size,
        "theme": theme,
        "difficulty": difficulty,
    }
    if include_images:
        params["image"] = "true"
        params["solutionImage"] = "true"

    with httpx.Client(timeout=timeout) as client:
        resp = client.get(
            APIVERVE_CROSSWORD_URL,
            params=params,
            headers={"x-api-key": key},
        )
        resp.raise_for_status()
        payload = resp.json()

    puzzle = normalize_apiverve_response(payload)
    if save_dir is not None:
        out_path = save_dir / f"{size}_{theme}_{difficulty}.json"
        atomic_write_json(out_path, puzzle.model_dump())
    return puzzle
