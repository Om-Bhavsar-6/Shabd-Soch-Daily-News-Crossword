# Shabd-Soch — One-Page Report

> **Assignment**: Build a crossword engine that learns (*AI Engineer Intern — Content Engine, dubdub*)  
> **Core stack**: Python `3.14` · `gemini-2.5-flash` (`google-genai`) · The Guardian Open Platform API · Pydantic · deterministic CSP solver · `check_puzzle.py`

## 1. Key Choices
- **Neuro-symbolic architecture**: Gemini handles semantic work (candidate extraction, clue crafting, structured reflection, persona play); a deterministic placement-first `9×9` CSP solver (`shabd_soch/grid.py`) guarantees exact `8` connected words, standard numbering, and zero unintended parallel runs. Every round (`1–5`) and final file (`final-1..3.json`) passed `check_puzzle.py`.
- **Explicit evidence provenance**: Because `check_puzzle.py` does not verify whether words actually come from the cited article, `CandidateWord` enforces exact `published_date == news_date`, valid HTTP URLs, verbatim `evidence_sentence`, `answer_evidence`, and `clue_evidence` checked against cached Guardian articles (80 exact-date articles cached per day across 8 disjoint dates).
- **Pure target-band objective**: $L_{\text{total}} = \sum L_{\text{band}}(s_p) + 0.05 \sum |s_p - 5.5|$ where $L_{\text{band}}(s)=0$ on `[5, 6]`. `gave_up` is tracked strictly as a diagnostic rather than penalized automatically.
- **Two-stage evidence-based learning**: Stage A (Python) computes persona + per-word telemetry (crossing-reveal usage, `answer_in_headline`, clue style, hub degree). Stage B (Gemini) proposes flat, bounded JSON deltas (`_GeminiReflectionUpdate`). Python validates, clamps step sizes, tracks best policy, and applies updates atomically with regression rollback.
- **Frozen, isolated Player**: Separate `PlayerPuzzle` strips answers, topics, sources, and metadata; shuffled persona news digests expose full article text only for the persona's topic; a SHA-256 fingerprint locks prompts, model, temperature, token caps, digest rules, and player source code across all rounds.

## 2. What We Rejected
- **Pure LLM grid construction**: Unreliable at 2D crossing geometry and avoiding unintended adjacent word runs.
- **Unconstrained prompt rewriting**: Noisy and un-auditable across 5 rounds; replaced with versioned, step-clamped `CreatorPolicy` + capped `learned_guidelines` (`≤ 6`).
- **APIverve `/v1/crossword` as core generator**: Live testing confirmed `size=medium&theme=animals&difficulty=medium` returns `15×15`, 20+ words, top-level `across`/`down` without custom words or daily-news provenance. Kept strictly as a companion client (`shabd_soch/apiverve.py`, cached in `outputs/apiverve/`).
- **Penalizing `gave_up` in the loss function**: A persona can solve 5/8 words and still hit 3 consecutive misses; the assignment target is words solved (`5–6`).

## 3. What the Creator Learned (Rounds 1–5)

| Round | Date | Policy | Sports | Entertainment | Current Affairs | Gave Up | Band Loss | Total Loss | Next |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 2026-12-20 | `v0` | `3/8` | `0/8` | `4/8` | 3 | `8.0` | `8.475` | `v1` |
| 2 | 2026-12-21 | `v1` | `4/8` | `3/8` | **`5/8`** | 3 | `3.0` | `3.225` | `v2` |
| 3 | 2026-12-22 | `v2` | **`6/8`** | **`5/8`** | `7/8` | 2 | **`1.0`** | **`1.125`** | `v3` |
| 4 | 2026-12-23 | `v3` | `4/8` | `4/8` | **`6/8`** | 3 | `2.0` | `2.175` | `v4` |
| 5 | 2026-12-24 | `v4` | `4/8` | `4/8` | `4/8` | 3 | `3.0` | `3.225` | `v5` *(rollback→`v2`)* |

- **Key learned adjustments** (`v0 → v5`): lowered `difficulty_by_topic` (`0.5 → 0.20–0.35`), shifted clue style toward `definition` (`0.25 → 0.45`) and `headline_hook` (`0.25 → 0.30`), enabled `prefer_accessible_hubs: true`, and raised `min_intersections` (`7 → 9`).
- **Spurious rule caught**: In Round 4, the Reflector mistakenly flipped `answer_in_headline_policy` to `"forbid"`, starving headline-assisted clues. The regression rollback guard fired automatically in Round 5, reverting numeric state to `v2` (`"avoid"`).

## 4. Whether Improvement Was Real (Held-Out Ablation)
Evaluated on identical cached unseen dates (`2026-12-29`, `2026-12-30`, `2026-12-31`) with the exact same frozen Player. **`outputs/final/final-1..3.json` are the exact `v5` puzzles below.**

| Metric | Baseline `v0` | Final `v5` | Delta |
| :--- | :---: | :---: | :---: |
| Sports avg solved | 4.00 | **4.67** | +0.67 |
| Entertainment avg solved | 3.33 | 3.33 | 0.00 |
| Current affairs avg solved | **4.00** | 1.67 | -2.33 |
| Overall avg solved | **3.78** | 3.22 | -0.56 |
| Target-band hit rate (5–6) | **0.333** | 0.222 | -0.111 |
| Avg band loss *(lower better)* | **4.00** | 6.00 | +2.00 |
| Avg total loss *(lower better)* | **4.275** | 6.375 | +2.10 |
| Total give-ups *(diagnostic)* | 9 | **7** | -2 |

Per-puzzle scores `(sports, ent, ca)`:
- **`v0`**: `final-1`: `(6, 5, 5)` · `final-2`: `(3, 4, 4)` · `final-3`: `(3, 1, 3)`
- **`v5`**: `final-1`: `(6, 4, 1)` · `final-2`: `(6, 2, 4)` · `final-3`: `(2, 4, 0)`

**Honest conclusion**: Training-round learning was real (`v0→v2` dropped `band_loss` `8.0 → 1.0`), and `v5` **improved `sports_fan` (+0.67) and reduced give-ups (9 → 7)** on unseen days. However, **overall held-out improvement did NOT hold** (`avg_band_loss` worsened `4.0 → 6.0`, driven by `current_affairs_fan` collapsing to `1/8` and `0/8` on two unseen days).

**Why**:
1. **Unconstrained qualitative guideline drift**: Round 5 rolled back numeric fields to `v2`, *but still appended* `"Avoid answer_in_headline traps"` into `learned_guidelines`, steering the Creator away from headline-supported entries even though personas depend on headlines for out-of-topic words.
2. **Small-sample variance**: 3 unseen days (`n=3`) and 5 single-puzzle rounds introduce large topic/proper-noun noise; `v0` scored `(6, 5, 5)` on `2026-12-29` while dropping to `(3, 1, 3)` on `2026-12-31`.
3. **Next fix (`v6`)**: Enforce deterministic Python sign-checks before the Reflector may tighten `answer_in_headline_policy` or append an `"avoid"` rule when personas are *below* target, and evaluate candidate policies over a sliding window rather than a single day.

**Caveat**: 3 held-out dates provide preliminary evidence only, not statistical proof of generalisation.

## 5. Where the Player Differs From a Real Human
- **Pre-trained world knowledge**: Retains encyclopedic memory beyond the persona's daily news digest.
- **Proper-noun brittleness & early give-ups**: Picks obscure proper-noun clues (`KENVUE`, `TUGGLE`, `ALYSSON`) with overconfident guesses, triggering strict consecutive-miss give-ups (`16/18` total held-out persona plays gave up).
- **Headline leakage sensitivity**: When answers appear verbatim in headlines, an LLM copies them effortlessly without human recall dynamics.
- **No crossword intuition or fatigue**: Lacks human pattern-filling heuristics and variable frustration/time pressure beyond the fixed miss limit.
