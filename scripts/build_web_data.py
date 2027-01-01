"""Bundle generated Shabd-Soch puzzles and logs into static web/data/ for deployment."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "outputs"
WEB_DATA = ROOT / "web" / "data"


def build_web_data() -> dict:
    if WEB_DATA.exists():
        shutil.rmtree(WEB_DATA)
    (WEB_DATA / "puzzles").mkdir(parents=True, exist_ok=True)

    puzzles: list[dict] = []

    # 1. Final submission puzzles (shown first when present)
    for path in sorted((OUTPUTS / "final").glob("final-*.json")):
        dest = WEB_DATA / "puzzles" / path.name
        shutil.copy2(path, dest)
        data = json.loads(path.read_text(encoding="utf-8"))
        puzzles.append(
            {
                "id": data["puzzle_id"],
                "title": f"Final {data['puzzle_id'].split('-')[-1]}",
                "subtitle": data["news_date"],
                "group": "Final",
                "kind": "news",
                "file": f"data/puzzles/{path.name}",
                "size": len(data["grid"]),
                "word_count": len(data["words"]),
            }
        )

    # 2. Training round puzzles (round-1..5.json only, skip creator_*.json)
    for path in sorted((OUTPUTS / "rounds").glob("round-*.json")):
        dest = WEB_DATA / "puzzles" / path.name
        shutil.copy2(path, dest)
        data = json.loads(path.read_text(encoding="utf-8"))
        num = data["puzzle_id"].split("-")[-1]
        puzzles.append(
            {
                "id": data["puzzle_id"],
                "title": f"Round {num}",
                "subtitle": data["news_date"],
                "group": "Training Rounds",
                "kind": "news",
                "file": f"data/puzzles/{path.name}",
                "size": len(data["grid"]),
                "word_count": len(data["words"]),
            }
        )

    # 3. Companion APIverve classic themed puzzles
    apv_dir = OUTPUTS / "apiverve"
    if apv_dir.exists():
        for path in sorted(apv_dir.glob("*.json")):
            dest = WEB_DATA / "puzzles" / f"classic_{path.name}"
            shutil.copy2(path, dest)
            data = json.loads(path.read_text(encoding="utf-8"))
            theme = str(data.get("theme", "classic")).title()
            diff = str(data.get("difficulty", "")).title()
            puzzles.append(
                {
                    "id": f"classic-{path.stem}",
                    "title": f"Classic: {theme}",
                    "subtitle": f"{data.get('rows', '?')}×{data.get('columns', '?')} · {diff}",
                    "group": "Classic (APIverve)",
                    "kind": "classic",
                    "file": f"data/puzzles/classic_{path.name}",
                    "size": int(data.get("rows", 15)),
                    "word_count": len(data.get("clues", [])),
                }
            )

    # 4. Logs & optional ablation summary
    has_log = False
    log_path = OUTPUTS / "improvement_log.json"
    if log_path.exists():
        shutil.copy2(log_path, WEB_DATA / "improvement_log.json")
        has_log = True

    has_ablation = False
    ablation_path = OUTPUTS / "ablation" / "summary.json"
    if ablation_path.exists():
        shutil.copy2(ablation_path, WEB_DATA / "ablation.json")
        has_ablation = True

    manifest = {
        "puzzles": puzzles,
        "has_log": has_log,
        "has_ablation": has_ablation,
    }
    (WEB_DATA / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    m = build_web_data()
    print(f"Synced {len(m['puzzles'])} puzzle(s) to web/data/ (log={m['has_log']}, ablation={m['has_ablation']})")
