"""Frozen 3-persona Player agent, deterministic test Player, and strict answer-isolation harness."""

from __future__ import annotations

import hashlib
import inspect
import json
import random
import re
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from .llm import GeminiClient
from .models import (
    Article,
    Attempt,
    CreatorPuzzle,
    PERSONA_MISS_LIMITS,
    PERSONA_TOPIC,
    PersonaName,
    PersonaPlay,
    PlayerPuzzle,
)

# --- Frozen Player Prompts (hashed into player_fingerprint; never mutate between rounds) ---

PLAYER_SYSTEM_PROMPT = (
    "You are playing a daily news crossword as a single fixed persona. "
    "You have NO memory of previous puzzles, NO external tools, and NO access to answers. "
    "Read the news items provided to your persona (full article text only for your favourite topic; "
    "headlines only for all other topics). "
    "Pick ONE unsolved word slot ID to attempt next — strategically picking words you are most confident about "
    "first so revealed crossing letters can help with harder clues. "
    "Return an uppercase single-word guess matching the exact required length, or empty string \"\" if unsure."
)

PLAYER_USER_TEMPLATE = (
    "PERSONA: {persona_label}\n"
    "CURRENT MISS STREAK: {miss_streak} / {miss_limit} (you give up if you hit {miss_limit} misses in a row)\n"
    "REMAINING UNSOLVED WORDS:\n{unsolved_json}\n\n"
    "CURRENT BOARD MASK:\n{board_mask}\n\n"
    "ALREADY TRIED (failed) WORD IDs IN THIS PUZZLE: {failed_ids}\n\n"
    "NEWS DIGEST VISIBLE TO YOUR PERSONA:\n{news_digest}\n\n"
    "Choose one word ID from the remaining unsolved list and provide your guess (exact length, A-Z only) or \"\"."
)

PERSONA_LABELS: dict[PersonaName, str] = {
    "sports_fan": "Sports fan (reads full articles on cricket, football, and other sports; headlines only on everything else)",
    "entertainment_fan": "Entertainment fan (reads full articles on films, music, and celebrities; headlines only on everything else)",
    "current_affairs_fan": "Current affairs fan (reads full articles on politics, business, and tech; headlines only on everything else)",
}


class _PlayerMove(BaseModel):
    word: str
    guess: str


class PlayerStrategy(Protocol):
    """Interface shared by the frozen Gemini Player and deterministic test Player."""

    def choose_move(
        self,
        *,
        persona: PersonaName,
        puzzle_view: PlayerPuzzle,
        unsolved_ids: list[str],
        failed_ids: list[str],
        miss_streak: int,
        miss_limit: int,
        news_digest: list[dict[str, str]],
    ) -> tuple[str, str]:
        ...


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def compute_player_fingerprint(
    *,
    model: str,
    temperature: float,
    max_output_tokens: int,
    digest_limit: int,
    body_char_limit: int,
) -> dict[str, str]:
    """Build an auditable fingerprint locking Player prompts, model, params, digest rules, and code."""
    source_code = inspect.getsource(FrozenLLMPlayer) + inspect.getsource(build_persona_news_digest)
    return {
        "system_prompt_hash": _sha256_text(PLAYER_SYSTEM_PROMPT),
        "user_template_hash": _sha256_text(PLAYER_USER_TEMPLATE),
        "model": model,
        "temperature": f"{temperature:.4f}",
        "max_output_tokens": str(max_output_tokens),
        "digest_limit": str(digest_limit),
        "body_char_limit": str(body_char_limit),
        "player_source_hash": _sha256_text(source_code),
        "tools_enabled": "false",
        "memory": "stateless",
    }


def build_persona_news_digest(
    articles: list[Article],
    persona: PersonaName,
    *,
    limit: int = 24,
    body_char_limit: int = 1200,
    seed: str = "",
) -> list[dict[str, str]]:
    """Build shuffled persona-scoped news digest (full text only for persona's topic; headlines otherwise).

    Never includes URLs or topic labels so no answer-to-article mapping leaks.
    """
    fav_topic = PERSONA_TOPIC[persona]
    ordered = list(articles)
    # Shuffle deterministically per (puzzle_id/date, persona) so ordering gives zero hints
    rng = random.Random(f"{seed}:{persona}")
    rng.shuffle(ordered)

    # Keep a balanced slice up to `limit` while preserving shuffled order
    selected = ordered[:limit]
    digest: list[dict[str, str]] = []
    for a in selected:
        if a.topic == fav_topic:
            digest.append({"headline": a.title, "article_body": a.body_text[:body_char_limit]})
        else:
            digest.append({"headline": a.title})
    return digest


@dataclass
class FrozenLLMPlayer:
    """Stateless, unchanging Gemini Player that sees only PlayerPuzzle and persona news."""

    llm: GeminiClient
    temperature: float = 0.0
    max_output_tokens: int = 256

    def choose_move(
        self,
        *,
        persona: PersonaName,
        puzzle_view: PlayerPuzzle,
        unsolved_ids: list[str],
        failed_ids: list[str],
        miss_streak: int,
        miss_limit: int,
        news_digest: list[dict[str, str]],
    ) -> tuple[str, str]:
        unsolved_slots = [
            {
                "id": slot.id,
                "direction": slot.direction,
                "length": slot.length,
                "clue": slot.clue,
                "pattern": slot.pattern,
            }
            for slot in puzzle_view.words
            if slot.id in unsolved_ids
        ]
        user_prompt = PLAYER_USER_TEMPLATE.format(
            persona_label=PERSONA_LABELS[persona],
            miss_streak=miss_streak,
            miss_limit=miss_limit,
            unsolved_json=json.dumps(unsolved_slots, ensure_ascii=False),
            board_mask="\n".join(puzzle_view.board_mask),
            failed_ids=failed_ids,
            news_digest=json.dumps(news_digest, ensure_ascii=False),
        )
        move = self.llm.generate_json(
            system_prompt=PLAYER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            schema=_PlayerMove,
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
        )
        return move.word.strip().upper(), move.guess.strip().upper()


@dataclass
class DeterministicTestPlayer:
    """Rule-based debugging Player (NEVER used for final dubdub evaluation).

    Solves a slot if a matching token appears directly inside its persona-visible news digest
    and overlaps keywords from the clue; returns "" otherwise.
    """

    def choose_move(
        self,
        *,
        persona: PersonaName,
        puzzle_view: PlayerPuzzle,
        unsolved_ids: list[str],
        failed_ids: list[str],
        miss_streak: int,
        miss_limit: int,
        news_digest: list[dict[str, str]],
    ) -> tuple[str, str]:
        unsolved_slots = [s for s in puzzle_view.words if s.id in unsolved_ids]
        # Prefer slots not yet failed in this deterministic run
        candidates = [s for s in unsolved_slots if s.id not in failed_ids] or unsolved_slots

        corpus_entries: list[tuple[set[str], str]] = []
        for item in news_digest:
            text = f"{item.get('headline', '')} {item.get('article_body', '')}"
            tokens = set(re.findall(r"[A-Za-z]+", text.upper()))
            corpus_entries.append((tokens, text))

        for slot in candidates:
            clue_tokens = {
                t.upper()
                for t in re.findall(r"[A-Za-z]{4,}", slot.clue)
                if t.upper() not in {"WITH", "FROM", "THAT", "THIS", "ABOUT", "AFTER", "OVER", "INTO"}
            }
            pattern_re = "^" + slot.pattern.replace("_", "[A-Z]") + "$"
            best_word = ""
            best_overlap = 0
            for tokens, _ in corpus_entries:
                overlap = len(clue_tokens & tokens)
                if overlap <= 0:
                    continue
                for tok in sorted(tokens):
                    if len(tok) == slot.length and re.match(pattern_re, tok):
                        if overlap > best_overlap:
                            best_overlap = overlap
                            best_word = tok
            if best_word:
                return slot.id, best_word

        return candidates[0].id, ""


def play_persona(
    creator_puzzle: CreatorPuzzle,
    articles: list[Article],
    persona: PersonaName,
    strategy: PlayerStrategy,
    *,
    digest_limit: int = 24,
    body_char_limit: int = 1200,
) -> tuple[PersonaPlay, dict[str, bool]]:
    """Run one isolated persona against a puzzle, returning check_puzzle-compliant PersonaPlay.

    Also returns `solved_with_crossing` mapping word_id -> whether any crossing letter was already
    revealed on that word at the moment it was solved (used strictly by Creator Stage A diagnosis).
    """
    miss_limit = PERSONA_MISS_LIMITS[persona]
    answer_key = {w.id: w.answer.upper() for w in creator_puzzle.words}
    all_word_ids = [w.id for w in creator_puzzle.words]

    news_digest = build_persona_news_digest(
        articles,
        persona,
        limit=digest_limit,
        body_char_limit=body_char_limit,
        seed=creator_puzzle.puzzle_id,
    )

    revealed_words: dict[str, str] = {}
    solved_ids: set[str] = set()
    failed_ids: list[str] = []
    attempts: list[Attempt] = []
    solved_with_crossing: dict[str, bool] = {}
    streak = 0

    # Safety bound prevents infinite retries on stubborn wrong guesses
    max_turns = len(all_word_ids) + miss_limit

    for _ in range(max_turns):
        if streak >= miss_limit or len(solved_ids) == len(all_word_ids):
            break

        unsolved_ids = [wid for wid in all_word_ids if wid not in solved_ids]
        player_view = creator_puzzle.to_player_puzzle(revealed_words=revealed_words)

        chosen_word, raw_guess = strategy.choose_move(
            persona=persona,
            puzzle_view=player_view,
            unsolved_ids=unsolved_ids,
            failed_ids=failed_ids,
            miss_streak=streak,
            miss_limit=miss_limit,
            news_digest=news_digest,
        )

        # Harness guard: keep attempt word valid & prevent re-selecting already-solved words
        if chosen_word not in answer_key or chosen_word in solved_ids:
            chosen_word = unsolved_ids[0]
            guess = ""
        else:
            guess = re.sub(r"[^A-Z]", "", raw_guess.upper()) if raw_guess.strip() else ""

        attempts.append(Attempt(word=chosen_word, guess=guess))

        if guess and guess == answer_key[chosen_word]:
            slot = next(s for s in player_view.words if s.id == chosen_word)
            had_crossing = any(ch != "_" for ch in slot.pattern)
            solved_with_crossing[chosen_word] = had_crossing
            solved_ids.add(chosen_word)
            revealed_words[chosen_word] = answer_key[chosen_word]
            streak = 0
        else:
            streak += 1
            if chosen_word not in failed_ids:
                failed_ids.append(chosen_word)

    gave_up = streak >= miss_limit
    play = PersonaPlay(
        persona=persona,
        attempts=attempts,
        gave_up=gave_up,
        words_solved=len(solved_ids),
    )
    return play, solved_with_crossing


def play_all_personas(
    creator_puzzle: CreatorPuzzle,
    articles: list[Article],
    strategy: PlayerStrategy,
    *,
    digest_limit: int = 24,
    body_char_limit: int = 1200,
) -> tuple[list[PersonaPlay], dict[PersonaName, dict[str, bool]]]:
    """Play all three personas independently against the same puzzle."""
    plays: list[PersonaPlay] = []
    cross_meta: dict[PersonaName, dict[str, bool]] = {}
    for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan"):
        play, meta = play_persona(
            creator_puzzle,
            articles,
            persona,  # type: ignore[arg-type]
            strategy,
            digest_limit=digest_limit,
            body_char_limit=body_char_limit,
        )
        plays.append(play)
        cross_meta[persona] = meta  # type: ignore[index]
    return plays, cross_meta
