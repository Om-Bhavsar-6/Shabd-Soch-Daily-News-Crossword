# Shabd-Soch — Improvement Log

Generated automatically after each unattended round.

| Round | Date | Policy | Sports | Entertainment | Current Affairs | Gave Up | Band Loss | Total Loss | Next Policy |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 2026-12-20 | v0 | 3/8 | 0/8 | 4/8 | 3 | 8.0 | 8.475 | v1 |
| 2 | 2026-12-21 | v1 | 4/8 | 3/8 | 5/8 | 3 | 3.0 | 3.225 | v2 |
| 3 | 2026-12-22 | v2 | 6/8 | 5/8 | 7/8 | 2 | 1.0 | 1.125 | v3 |
| 4 | 2026-12-23 | v3 | 4/8 | 4/8 | 6/8 | 3 | 2.0 | 2.175 | v4 |
| 5 | 2026-12-24 | v4 | 4/8 | 4/8 | 4/8 | 3 | 3.0 | 3.225 | v5 (rollback) |

## Round 1 (2026-12-20) — `v0 -> v1`

- **Puzzle ID**: `round-1`
- **All in target band (5–6)**: `False`
- **Stage A flags**: sports_fan_below_band:3, sports_fan_gave_up_diagnostic, entertainment_fan_below_band:0, entertainment_fan_gave_up_diagnostic, current_affairs_fan_below_band:4, current_affairs_fan_gave_up_diagnostic, all_failed_words:5D,6A,8A, hard_hub_words:3A,4D,6A,7D,8A
- **Rationale**: All three personas fell short of the 5-6 word target band in round 1, with entertainment_fan failing completely at 0 solves and multiple words completely unsolved. Decreasing difficulty across topics, weighting definition and headline_hook styles higher, and enabling accessible hub preferences will balance the puzzle difficulty for future rounds.
- **Applied changes**: `{"difficulty_by_topic": {"sports": "0.5 -> 0.4", "entertainment": "0.5 -> 0.3", "current_affairs": "0.5 -> 0.4", "other": "0.5 -> 0.4"}, "clue_style_weights": {"headline_hook": 0.3, "definition": 0.35, "deep_detail": 0.1, "paraphrase_indirect": 0.15, "wordplay_light": 0.1}, "prefer_accessible_hubs": "False -> True", "new_guidelines": ["Prioritise clearer definitions and headline hooks over obscure deep detail or paraphrase clues to improve baseline solve rates.", "Ensure entertainment and sports target words use more accessible entry points to prevent zero-solve bottlenecks."]}`

### Diagnosis
- **sports_fan**: Solved only 3 words, falling below the target band of 5 to 6 words. *(evidence: sports_fan solved 3 words out of 8 with a band loss of 2.0.)* → Lower the difficulty for sports-related entries and adjust clue styles to include more direct definitions.
- **entertainment_fan**: Solved 0 words, severely underperforming the target band. *(evidence: entertainment_fan solved 0 words with a band loss of 5.0 and gave up after 4 attempts.)* → Significantly decrease difficulty for entertainment items and increase accessible hub preference.
- **current_affairs_fan**: Solved 4 words, just below the lower threshold of the 5 to 6 target band. *(evidence: current_affairs_fan solved 4 words with a band loss of 1.0.)* → Slightly reduce current affairs difficulty to help push solve counts into the 5-6 range.
- **all**: Words 5D, 6A, and 8A failed across all personas due to overly obscure deep detail and paraphrase clues. *(evidence: 0 out of 3 personas solved words 5D, 6A, and 8A.)* → Reduce weights for deep_detail and paraphrase_indirect clue styles in favor of definition and headline_hook styles.

## Round 2 (2026-12-21) — `v1 -> v2`

- **Puzzle ID**: `round-2`
- **All in target band (5–6)**: `False`
- **Stage A flags**: sports_fan_below_band:4, sports_fan_gave_up_diagnostic, entertainment_fan_below_band:3, entertainment_fan_gave_up_diagnostic, current_affairs_fan_gave_up_diagnostic, all_failed_words:2D,4D, hard_hub_words:5A,6A
- **Rationale**: Persona solve counts improved overall compared to previous rounds, but entertainment and sports fans still sit slightly below the 5-6 target band. Words 2D and 4D suffered 100% failure rates due to misleading headline hooks and indirect paraphrasing. Decreasing difficulty for sports and entertainment, increasing definition weight, avoiding answer-in-headline traps, and tightening grid intersections will stabilize solve rates.
- **Applied changes**: `{"difficulty_by_topic": {"sports": "0.4 -> 0.35", "entertainment": "0.3 -> 0.25", "other": "0.4 -> 0.35"}, "clue_style_weights": {"headline_hook": 0.25, "definition": 0.4, "deep_detail": 0.1, "paraphrase_indirect": 0.15, "wordplay_light": 0.1}, "answer_in_headline_policy": "allow -> avoid", "min_intersections": "7 -> 8", "new_guidelines": ["Avoid answer_in_headline traps that lead to complete failure across all personas.", "Increase grid intersection minimums to provide more crossing letter assists for difficult clues."]}`

### Diagnosis
- **sports_fan**: Sports fan solved 4 words, falling just below the target band of 5 to 6 words. *(evidence: sports_fan words_solved = 4, band_loss = 1.0)* → Lower sports difficulty slightly and increase intersection requirements to boost solve counts.
- **entertainment_fan**: Entertainment fan solved only 3 words, falling short of the target band. *(evidence: entertainment_fan words_solved = 3, band_loss = 2.0)* → Reduce entertainment difficulty further and emphasize definition clue styles.
- **current_affairs_fan**: Current affairs fan achieved 5 solves, successfully hitting the target band. *(evidence: current_affairs_fan words_solved = 5, band_loss = 0.0)* → Maintain current affairs settings while optimizing grid connectivity.
- **all**: Words 2D (paraphrase_indirect) and 4D (headline_hook) were completely failed by all personas. *(evidence: solved_by_count for 2D = 0, 4D = 0)* → Avoid complex paraphrase clues and ensure headline hooks do not obscure the answer.

## Round 3 (2026-12-22) — `v2 -> v3`

- **Puzzle ID**: `round-3`
- **All in target band (5–6)**: `False`
- **Stage A flags**: sports_fan_gave_up_diagnostic, entertainment_fan_gave_up_diagnostic, current_affairs_fan_above_band:7, all_failed_words:6A, all_solved_headline_words:1D,5D, hard_hub_words:6A
- **Rationale**: Sports fan (6) and entertainment fan (5) reached the target band, while current affairs fan slightly exceeded it at 7 words solved. Word 6A failed universally due to an obscure deep detail clue style. Raising current affairs difficulty slightly and shifting weight away from deep_detail toward headline_hook will balance all personas into the 5-6 solve band.
- **Applied changes**: `{"difficulty_by_topic": {"current_affairs": "0.4 -> 0.45"}, "clue_style_weights": {"headline_hook": 0.3, "definition": 0.4, "deep_detail": 0.05, "paraphrase_indirect": 0.15, "wordplay_light": 0.1}, "new_guidelines": ["Eliminate deep detail clue styles for low-difficulty targets to prevent zero-solve universal bottlenecks like word 6A."]}`

### Diagnosis
- **sports_fan**: Sports fan solved 6 words, landing precisely on the target band upper limit. *(evidence: sports_fan solved 6 out of 8 words with 10 attempts and gave_up_count diagnostic triggered.)* → Maintain current sports difficulty and topic targets.
- **entertainment_fan**: Entertainment fan solved 5 words, landing within the target band [5, 6]. *(evidence: entertainment_fan solved 5 out of 8 words with 12 attempts and gave_up_count diagnostic triggered.)* → Keep entertainment difficulty level stable as performance is now inside the target range.
- **current_affairs_fan**: Current affairs fan solved 7 words, which is above the target band of 5 to 6 words. *(evidence: current_affairs_fan solved 7 words, generating a band_loss of 1.0.)* → Slightly increase current affairs difficulty to bring solve count down to the target band.
- **all**: Word 6A (entertainment, deep_detail) completely failed with 0 solves across all personas. *(evidence: Word 6A failed_by: sports_fan, entertainment_fan, current_affairs_fan with 0 solved_by_count.)* → De-emphasize deep_detail clue styles and replace them with clearer definitions or headline hooks.

## Round 4 (2026-12-23) — `v3 -> v4`

- **Puzzle ID**: `round-4`
- **All in target band (5–6)**: `False`
- **Stage A flags**: sports_fan_below_band:4, sports_fan_gave_up_diagnostic, entertainment_fan_below_band:4, entertainment_fan_gave_up_diagnostic, current_affairs_fan_gave_up_diagnostic, all_failed_words:6A, hard_hub_words:2D,5D,8A
- **Rationale**: Both sports and entertainment fans dropped to 4 words solved due to tough headline hooks and tight bottlenecks like word 6A. Lowering difficulties slightly across all categories, shifting weight toward clear definitions, forbidding answers in headlines, and bumping minimum intersections to 9 will help bring all personas back into the 5-6 target solve band.
- **Applied changes**: `{"difficulty_by_topic": {"sports": "0.35 -> 0.3", "entertainment": "0.25 -> 0.2", "current_affairs": "0.45 -> 0.4", "other": "0.35 -> 0.3"}, "clue_style_weights": {"headline_hook": 0.25, "definition": 0.45, "deep_detail": 0.05, "paraphrase_indirect": 0.15, "wordplay_light": 0.1}, "answer_in_headline_policy": "avoid -> forbid", "min_intersections": "8 -> 9", "new_guidelines": ["Strictly forbid answer_in_headline elements to prevent complete failure on headline-hook clues like 2D and 5D.", "Increase minimum grid intersections to 9 to provide sufficient crossing letter assists for failing personas."]}`

### Diagnosis
- **sports_fan**: Sports fan solved only 4 words, falling below the target band [5, 6]. *(evidence: sports_fan.words_solved = 4, with 8 attempts and gave_up = true.)* → Decrease difficulty for sports and ensure better crossing letter support on sports targets.
- **entertainment_fan**: Entertainment fan solved only 4 words, dropping below the target band [5, 6]. *(evidence: entertainment_fan.words_solved = 4, with 9 attempts and gave_up = true.)* → Lower entertainment difficulty further and prioritize direct definitions over headline hooks.
- **all**: Word 6A failed universally with 0 solves across all personas despite a low difficulty target. *(evidence: word_id '6A' solved_by_count = 0, failed_by sports_fan, entertainment_fan, current_affairs_fan.)* → Increase minimum intersections and enforce strict definition style on short/other category words.

## Round 5 (2026-12-24) — `v4 -> v5`

- **Puzzle ID**: `round-5`
- **All in target band (5–6)**: `False`
- **Stage A flags**: sports_fan_below_band:4, sports_fan_gave_up_diagnostic, entertainment_fan_below_band:4, entertainment_fan_gave_up_diagnostic, current_affairs_fan_below_band:4, current_affairs_fan_gave_up_diagnostic, all_failed_words:2A,2D,4D,6A, hard_hub_words:2A,2D,4D
- **Rationale**: All three personas scored 4 words solved in round 5, failing to reach the 5-6 word target band due to universal failures on words 2A, 2D, 4D, and 6A. Reducing difficulty targets across all topics, shifting weight away from indirect paraphrases toward definitions, and bumping minimum intersections to 10 will help raise completion rates.
- **Applied changes**: `{"difficulty_by_topic": {"sports": "0.35 -> 0.3", "entertainment": "0.25 -> 0.2", "current_affairs": "0.4 -> 0.35", "other": "0.35 -> 0.3"}, "clue_style_weights": {"headline_hook": 0.3, "definition": 0.45, "deep_detail": 0.1, "paraphrase_indirect": 0.05, "wordplay_light": 0.1}, "min_intersections": "8 -> 9", "new_guidelines": ["Reduce indirect paraphrase weight and favor direct definitions and accessible headline hooks to prevent universal word stalls.", "Increase minimum grid intersections to 10 to guarantee more letter assists for difficult words."]}`

### Diagnosis
- **all**: All personas solved exactly 4 words, falling below the target band of 5-6 words. *(evidence: Stage A metrics show sports_fan, entertainment_fan, and current_affairs_fan each solved 4 out of 8 words with gave_up = true.)* → Lower target difficulties further across all categories and increase the weight of clear definitions to boost overall solves.
- **all**: Words 2A, 2D, 4D, and 6A failed universally across all three personas. *(evidence: Word metrics indicate solved_by_count = 0 for 2A, 2D, 4D, and 6A.)* → Ensure words with higher difficulty targets have more accessible clue styles or better crossing supports.
