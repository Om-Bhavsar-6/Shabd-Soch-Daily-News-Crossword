# Shabd-Soch — Self-Improving Daily News Crossword Engine

A neuro-symbolic, self-improving news crossword engine and playable web game built for the **dubdub AI Engineer (Intern — Content Engine)** assignment.

- **Core engine (`shabd_soch/`)**: Gemini extracts evidence-grounded news candidates; a deterministic placement-first `9×9` CSP solver guarantees exactly 8 connected words with zero unintended parallel runs; a frozen 3-persona Player plays with strict answer isolation; a two-stage Reflector (Python Stage A diagnosis + Gemini Stage B proposal + Python clamps & regression rollback) evolves `CreatorPolicy` over 5 unattended rounds.
- **Playable Web App (`web/`)**: Zero-build editorial game with **Play** (Rounds 1–5, Final 1–3, and APIverve `15×15` Classic Animals), **AI Replay** (turn-by-turn persona traces), and **How It Learns** (self-improvement curve + held-out ablation table). Ready for 1-click Vercel deploy via `vercel.json`.
- **Architecture Diagram**: `.archify/architecture-shabd-soch-20270101-231200/shabd-soch.html`.

## Key Results

### 5-Round Self-Improvement Loop (`outputs/improvement_log.md`)

| Round | Date | Policy | Sports | Entertainment | Current Affairs | Gave Up | Band Loss | Total Loss | Next |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 2026-12-20 | `v0` | `3/8` | `0/8` | `4/8` | 3 | `8.0` | `8.475` | `v1` |
| 2 | 2026-12-21 | `v1` | `4/8` | `3/8` | **`5/8`** | 3 | `3.0` | `3.225` | `v2` |
| 3 | 2026-12-22 | `v2` | **`6/8`** | **`5/8`** | `7/8` | 2 | **`1.0`** | **`1.125`** | `v3` |
| 4 | 2026-12-23 | `v3` | `4/8` | `4/8` | **`6/8`** | 3 | `2.0` | `2.175` | `v4` |
| 5 | 2026-12-24 | `v4` | `4/8` | `4/8` | `4/8` | 3 | `3.0` | `3.225` | `v5` *(rollback→`v2`)* |

### Held-Out Ablation (`outputs/ablation/summary.md`)
Evaluated on identical cached unseen dates (`2026-12-29`, `2026-12-30`, `2026-12-31`) with the exact same frozen Player (`outputs/final/final-1..3.json` are the `v5` puzzles below).

| Metric | Baseline `v0` | Final `v5` | Delta |
| :--- | :---: | :---: | :---: |
| Sports avg solved | 4.00 | **4.67** | +0.67 |
| Entertainment avg solved | 3.33 | 3.33 | 0.00 |
| Current affairs avg solved | **4.00** | 1.67 | -2.33 |
| Overall avg solved | **3.78** | 3.22 | -0.56 |
| Target-band hit rate (5–6) | **0.333** | 0.222 | -0.111 |
| Avg band loss *(lower better)* | **4.00** | 6.00 | +2.00 |
| Total give-ups *(diagnostic)* | 9 | **7** | -2 |

See [docs/one_pager.md](docs/one_pager.md) for the full analysis — including why training improved sharply (`8.0 → 1.0`) while `current_affairs_fan` regressed on unseen days due to qualitative guideline drift (`"Avoid answer_in_headline traps"` survived the numeric rollback to `v2`).

## Official Validation

All 5 round puzzles and all 3 final submission puzzles pass `check_puzzle.py`:

```bash
python check_puzzle.py \
  outputs/final/final-1.json \
  outputs/final/final-2.json \
  outputs/final/final-3.json
```

## Setup & Commands

```bash
python -m pip install -r requirements.txt
cp .env.example .env
```

Set in `.env` (gitignored):
- `GEMINI_API_KEY` — required for live Creator / Player / Reflector runs (`GEMINI_MODEL` defaults to `gemini-2.5-flash`).
- `GUARDIAN_API_KEY` — free key from https://open-platform.theguardian.com/access/ (note: Guardian's `test` key returns `401`).
- `APIVERVE_API_KEY` — optional, for the companion `fetch-apiverve` command (`outputs/apiverve/`).

```bash
# Unit tests (no API keys required; 23 tests)
python -m pytest -v tests/

# Verify Guardian exact-date coverage
python -m shabd_soch probe-news

# Companion APIverve themed crossword fetch (kept outside assignment outputs)
python -m shabd_soch fetch-apiverve --size medium --theme animals --difficulty medium

# Run all 5 unattended self-improvement rounds (resumable checkpoints)
python -m shabd_soch run-loop

# Generate final-1..3.json on 3 unseen dates
python -m shabd_soch run-final

# Controlled v0 vs v5 ablation on identical unseen cached dates
python -m shabd_soch evaluate

# Bundle puzzles/logs into web/data/ and preview locally
python scripts/build_web_data.py
python -m http.server 8765 --directory web
```

## Repository Layout

- `shabd_soch/` — core Python engine (`models`, `llm`, `news`, `candidates`, `grid`, `apiverve`, `creator`, `player`, `reflector`, `evaluator`, `loop`, `logging_utils`, `cli`).
- `configs/` — `initial_policy.json` (`v0`) and `experiment.json`.
- `data/` — `experiment_manifest.json` (disjoint 5 train vs. 3 eval dates) + cached Guardian `raw_news/` & `processed_news/`.
- `outputs/` — `rounds/`, `final/`, `ablation/`, `policies/`, `apiverve/`, `improvement_log.json`, `improvement_log.md`.
- `web/` — deployable static game UI (`index.html`, `styles.css`, `app.js`, `data/`).
- `tests/` — unit tests for grid geometry, player mechanics, isolation boundaries, news/provenance/APIverve, and target-band learning.
- `docs/one_pager.md` — concise submission report.
- `check_puzzle.py` & `sample_puzzle.json` — unmodified assignment files.

## Role of APIverve

`shabd_soch/apiverve.py` integrates `GET https://api.apiverve.com/v1/crossword` strictly as a **companion/practice puzzle feed** for the web UI (`Classic: Animals`, `15×15`, 20 clues). It is **never** used for `rounds/` or `final-1..3.json` because live testing confirmed it has no custom word list input, no `9×9`/8-word guarantee, and no daily-news provenance.
<img width="1424" height="897" alt="image" src="https://github.com/user-attachments/assets/25bdfb0d-4df8-4824-921a-21ee7f28bb18" />

## License

MIT — see [LICENSE](LICENSE).
