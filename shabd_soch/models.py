"""Pydantic schemas and format constants for Shabd-Soch."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

GRID_SIZE = 9
WORD_COUNT = 8

PERSONA_MISS_LIMITS: dict[str, int] = {
    "sports_fan": 3,
    "entertainment_fan": 4,
    "current_affairs_fan": 6,
}

PERSONA_TOPIC: dict[str, str] = {
    "sports_fan": "sports",
    "entertainment_fan": "entertainment",
    "current_affairs_fan": "current_affairs",
}

Topic = Literal["sports", "entertainment", "current_affairs", "other"]
TOPICS: tuple[Topic, ...] = ("sports", "entertainment", "current_affairs", "other")

Direction = Literal["across", "down"]
PersonaName = Literal["sports_fan", "entertainment_fan", "current_affairs_fan"]
ClueStyle = Literal[
    "headline_hook",
    "definition",
    "deep_detail",
    "paraphrase_indirect",
    "wordplay_light",
]
CLUE_STYLES: tuple[ClueStyle, ...] = (
    "headline_hook",
    "definition",
    "deep_detail",
    "paraphrase_indirect",
    "wordplay_light",
)
HeadlinePolicy = Literal["allow", "avoid", "forbid"]


def normalize_alpha(text: str) -> str:
    """Strip non-ASCII letters and lowercase (mirrors check_puzzle.py anti-leak check)."""
    return re.sub(r"[^a-z]", "", text.lower())


def clue_leaks_answer(answer: str, clue: str) -> bool:
    """Return True if answer appears inside stripped-alpha clue text."""
    return answer.lower() in normalize_alpha(clue)


def answer_in_headline(answer: str, headline: str) -> bool:
    """Return True if answer appears as a whole word (case-insensitive) in headline."""
    return bool(re.search(rf"\b{re.escape(answer)}\b", headline, flags=re.IGNORECASE))


class Article(BaseModel):
    """Normalized news article with strict date provenance."""

    id: str
    title: str
    url: str
    published_date: str
    section: str
    topic: Topic
    body_text: str
    source_provider: str = "guardian"

    @field_validator("published_date")
    @classmethod
    def validate_iso_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith("http"):
            raise ValueError("article url must start with http")
        return v


class CandidateWord(BaseModel):
    """Grounded crossword candidate extracted from a single verified news article."""

    answer: str
    topic: Topic
    clue: str

    article_title: str
    article_url: str
    published_date: str

    evidence_sentence: str
    answer_evidence: str
    clue_evidence: str

    difficulty: float = Field(ge=0.0, le=1.0)
    clue_style: ClueStyle
    answer_in_headline: bool = False

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not re.fullmatch(r"[A-Z]+", cleaned):
            raise ValueError(f"answer must be A-Z only, got {v!r}")
        if not (3 <= len(cleaned) <= GRID_SIZE):
            raise ValueError(f"answer length must be 3..{GRID_SIZE}, got {cleaned!r}")
        return cleaned

    @field_validator("article_url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith("http"):
            raise ValueError("article_url must start with http")
        return v

    @field_validator("published_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v

    @field_validator("evidence_sentence", "answer_evidence", "clue_evidence", "clue")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("field must not be empty")
        return stripped

    @model_validator(mode="after")
    def check_no_leak(self) -> "CandidateWord":
        if clue_leaks_answer(self.answer, self.clue):
            raise ValueError(f"clue leaks answer {self.answer!r}: {self.clue!r}")
        return self


class Placement(BaseModel):
    """Single source of truth for a placed word (1-indexed row/col)."""

    answer: str
    direction: Direction
    row: int = Field(ge=1, le=GRID_SIZE)
    col: int = Field(ge=1, le=GRID_SIZE)

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not re.fullmatch(r"[A-Z]+", cleaned):
            raise ValueError(f"placement answer must be A-Z only, got {v!r}")
        if len(cleaned) < 3:
            raise ValueError(f"placement answer must be >= 3 chars, got {cleaned!r}")
        return cleaned

    def cells(self) -> list[tuple[int, int, str]]:
        """Return list of 0-indexed (r, c, letter) occupied cells."""
        dr, dc = (0, 1) if self.direction == "across" else (1, 0)
        r0, c0 = self.row - 1, self.col - 1
        return [(r0 + i * dr, c0 + i * dc, ch) for i, ch in enumerate(self.answer)]


class PuzzleSource(BaseModel):
    title: str
    url: str
    published_date: str


class PuzzleWord(BaseModel):
    id: str
    direction: Direction
    row: int = Field(ge=1, le=GRID_SIZE)
    col: int = Field(ge=1, le=GRID_SIZE)
    answer: str
    clue: str
    topic: Topic
    source: PuzzleSource


class Attempt(BaseModel):
    word: str
    guess: str


class PersonaPlay(BaseModel):
    persona: PersonaName
    attempts: list[Attempt]
    gave_up: bool
    words_solved: int


class WordMetadata(BaseModel):
    """Internal creator-side metadata used for Stage A diagnosis (never sent to Player)."""

    word_id: str
    topic: Topic
    answer_length: int
    difficulty: float
    clue_style: ClueStyle
    answer_in_headline: bool
    crossings_count: int
    evidence_sentence: str
    answer_evidence: str
    clue_evidence: str


class CrossingRef(BaseModel):
    other_word_id: str
    my_index: int
    other_index: int


class PlayerWordSlot(BaseModel):
    """Strictly answer-free clue slot exposed to the Player."""

    id: str
    direction: Direction
    row: int
    col: int
    length: int
    clue: str
    pattern: str
    crossings: list[CrossingRef]


class PlayerPuzzle(BaseModel):
    """Strictly isolated view of a puzzle passed to the Player (no answers/topics/sources)."""

    puzzle_id: str
    grid_size: int = GRID_SIZE
    words: list[PlayerWordSlot]
    board_mask: list[str]


class CreatorPuzzle(BaseModel):
    """Full internal puzzle record held by Creator and harness only."""

    puzzle_id: str
    news_date: str
    grid: list[str]
    words: list[PuzzleWord]
    word_metadata: dict[str, WordMetadata]
    layout_score: float = 0.0
    fallback_stage: str = "preferred"
    policy_version: int = 0

    def to_submission_dict(self, plays: list[PersonaPlay]) -> dict[str, Any]:
        """Serialize strictly to the dubdub check_puzzle.py JSON contract."""
        return {
            "puzzle_id": self.puzzle_id,
            "news_date": self.news_date,
            "grid": self.grid,
            "words": [w.model_dump() for w in self.words],
            "plays": [p.model_dump() for p in plays],
        }

    def compute_crossings(self) -> dict[str, list[CrossingRef]]:
        """Map each word_id to its intersecting words and 0-based letter positions."""
        cell_owners: dict[tuple[int, int], list[tuple[str, int]]] = {}
        for w in self.words:
            dr, dc = (0, 1) if w.direction == "across" else (1, 0)
            r0, c0 = w.row - 1, w.col - 1
            for i in range(len(w.answer)):
                cell_owners.setdefault((r0 + i * dr, c0 + i * dc), []).append((w.id, i))
        crossings: dict[str, list[CrossingRef]] = {w.id: [] for w in self.words}
        for owners in cell_owners.values():
            if len(owners) == 2:
                (id_a, idx_a), (id_b, idx_b) = owners
                crossings[id_a].append(
                    CrossingRef(other_word_id=id_b, my_index=idx_a, other_index=idx_b)
                )
                crossings[id_b].append(
                    CrossingRef(other_word_id=id_a, my_index=idx_b, other_index=idx_a)
                )
        return crossings

    def to_player_puzzle(self, revealed_words: dict[str, str] | None = None) -> PlayerPuzzle:
        """Build an answer-free PlayerPuzzle showing only revealed letters from solved words."""
        revealed = revealed_words or {}
        crossings_map = self.compute_crossings()
        board = [
            ["#" if ch == "#" else "_" for ch in row]
            for row in self.grid
        ]
        for w in self.words:
            if w.id in revealed:
                dr, dc = (0, 1) if w.direction == "across" else (1, 0)
                r0, c0 = w.row - 1, w.col - 1
                for i, ch in enumerate(revealed[w.id]):
                    board[r0 + i * dr][c0 + i * dc] = ch

        slots: list[PlayerWordSlot] = []
        for w in self.words:
            dr, dc = (0, 1) if w.direction == "across" else (1, 0)
            r0, c0 = w.row - 1, w.col - 1
            pattern = "".join(board[r0 + i * dr][c0 + i * dc] for i in range(len(w.answer)))
            slots.append(
                PlayerWordSlot(
                    id=w.id,
                    direction=w.direction,
                    row=w.row,
                    col=w.col,
                    length=len(w.answer),
                    clue=w.clue,
                    pattern=pattern,
                    crossings=crossings_map[w.id],
                )
            )
        return PlayerPuzzle(
            puzzle_id=self.puzzle_id,
            grid_size=GRID_SIZE,
            words=slots,
            board_mask=["".join(r) for r in board],
        )


class GridPrefs(BaseModel):
    min_intersections: int = Field(default=7, ge=7, le=18)
    prefer_accessible_hubs: bool = False
    min_word_len: int = Field(default=3, ge=3, le=6)
    max_word_len: int = Field(default=8, ge=5, le=9)
    w_connectivity: float = 1.0
    w_accessibility: float = 0.5
    w_topic_balance: float = 2.0
    w_difficulty_penalty: float = 0.5


class CreatorPolicy(BaseModel):
    """Versioned, bounded policy mutated automatically by Python after Reflector stage."""

    version: int = 0
    parent_version: int | None = None
    topic_targets: dict[Topic, int]
    difficulty_by_topic: dict[Topic, float]
    clue_style_weights: dict[ClueStyle, float]
    answer_in_headline_policy: HeadlinePolicy = "allow"
    grid_prefs: GridPrefs = Field(default_factory=GridPrefs)
    learned_guidelines: list[str] = Field(default_factory=list)
    notes: str = ""

    @model_validator(mode="after")
    def validate_policy(self) -> "CreatorPolicy":
        if sum(self.topic_targets.values()) != WORD_COUNT:
            raise ValueError(f"topic_targets must sum to {WORD_COUNT}, got {self.topic_targets}")
        for t, v in self.topic_targets.items():
            if not (0 <= v <= WORD_COUNT):
                raise ValueError(f"topic_targets[{t}] out of range: {v}")
        for t, d in self.difficulty_by_topic.items():
            if not (0.0 <= d <= 1.0):
                raise ValueError(f"difficulty_by_topic[{t}] must be in [0, 1], got {d}")
        for s, w in self.clue_style_weights.items():
            if w < 0.0:
                raise ValueError(f"clue_style_weights[{s}] must be >= 0, got {w}")
        if sum(self.clue_style_weights.values()) <= 0:
            raise ValueError("clue_style_weights sum must be > 0")
        return self


class DiagnosisItem(BaseModel):
    persona: PersonaName | Literal["all"]
    observation: str
    evidence: str
    recommendation: str


class PolicyDeltas(BaseModel):
    topic_target_deltas: dict[Topic, int] = Field(default_factory=dict)
    difficulty_deltas: dict[Topic, float] = Field(default_factory=dict)
    clue_style_weight_deltas: dict[ClueStyle, float] = Field(default_factory=dict)
    answer_in_headline_policy: HeadlinePolicy | None = None
    prefer_accessible_hubs: bool | None = None
    min_intersections_delta: int = 0


class ReflectionUpdate(BaseModel):
    """Structured Stage B proposal emitted by Reflector LLM and gated by Python."""

    diagnosis: list[DiagnosisItem]
    policy_deltas: PolicyDeltas = Field(default_factory=PolicyDeltas)
    new_guidelines: list[str] = Field(default_factory=list)
    retired_guidelines: list[str] = Field(default_factory=list)
    rationale: str


class PersonaTelemetry(BaseModel):
    persona: PersonaName
    words_solved: int
    in_topic_solved: int
    in_topic_total: int
    out_of_topic_solved: int
    out_of_topic_total: int
    attempts_count: int
    empty_guesses: int
    wrong_guesses: int
    max_miss_streak: int
    miss_limit: int
    gave_up: bool
    band_loss: float
    distance_to_midpoint: float


class WordTelemetry(BaseModel):
    word_id: str
    topic: Topic
    answer_length: int
    clue_style: ClueStyle
    answer_in_headline: bool
    crossings_count: int
    difficulty_target: float
    personas_solved: list[PersonaName]
    solved_by_count: int
    solved_with_crossing_revealed: dict[PersonaName, bool]
    failed_by: list[PersonaName]


class RoundDiagnosis(BaseModel):
    """Deterministic Stage A output computed strictly in Python."""

    puzzle_id: str
    news_date: str
    policy_version: int
    band_loss_total: float
    midpoint_penalty: float
    total_loss: float
    gave_up_count: int
    all_in_target_band: bool
    persona_metrics: list[PersonaTelemetry]
    word_metrics: list[WordTelemetry]
    flags: list[str]


class RoundLog(BaseModel):
    round_number: int
    news_date: str
    puzzle_id: str
    policy_version_used: int
    next_policy_version: int
    player_fingerprint: dict[str, str]
    diagnosis: RoundDiagnosis
    reflection: ReflectionUpdate
    applied_changes: dict[str, Any]
    rolled_back_to_best: bool = False


class ClassicClue(BaseModel):
    number: int
    direction: Direction
    row: int
    col: int
    clue: str
    answer: str


class ClassicPuzzle(BaseModel):
    """Normalized companion puzzle returned by APIverve GET /v1/crossword."""

    provider: str = "apiverve"
    size: str
    theme: str
    difficulty: str
    rows: int
    columns: int
    grid: list[str]
    clues: list[ClassicClue]
    image_url: str | None = None
    solution_image_url: str | None = None
