"""Public HTTP DTOs. Storage records and runtime diagnostics never serialize directly."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Accepted(PublicModel):
    id: str
    kind: Literal["INITIAL", "MASK_RECALCULATION"]
    parent_photo_check_id: str | None
    root_photo_check_id: str
    state: str
    stage: str
    created_at: str
    status_url: str


class ModelRevision(PublicModel):
    model_key: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    dimension: int = Field(gt=0)
    manifest_digest: str


class ProcessingSnapshot(PublicModel):
    id: str = Field(min_length=1)
    fingerprint: str
    models: list[ModelRevision] = Field(min_length=3, max_length=3)
    decode_profile: dict
    localization_profile: dict
    crop_profile: dict
    matching_revision: str = Field(min_length=1)
    formula_revisions: dict[Literal["all_query_regions", "assigned_pairs"], str]
    tie_break: dict


class Region(PublicModel):
    ordinal: int = Field(gt=0)
    enabled: bool
    mask_url: str | None
    crop_url: str | None


class Query(PublicModel):
    original_url: str | None
    regions: list[Region]
    completeness: Literal["COMPLETE", "PARTIAL"]


class ErrorData(PublicModel):
    code: str
    message: str
    details: dict


class Check(PublicModel):
    id: str = Field(min_length=1)
    kind: Literal["INITIAL", "MASK_RECALCULATION"]
    parent_photo_check_id: str | None
    root_photo_check_id: str = Field(min_length=1)
    state: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "INTERRUPTED"]
    stage: Literal["WAITING", "LOCALIZATION", "EMBEDDING", "RANKING", "SAVING", "FINISHED"]
    outcome: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    elapsed_ms: int = Field(ge=0)
    duration_ms: int | None = Field(ge=0)
    cleanup_status: Literal[
        "NOT_REQUIRED", "NOT_STARTED", "IN_PROGRESS", "CONFIRMED", "UNCONFIRMED"
    ]
    history_status: Literal["SAVED", "FAILED", "PARTIAL"]
    expected_source_row_input: str | None
    corpus_version: str = Field(min_length=1)
    query_representation_id: str = Field(min_length=1)
    processing: ProcessingSnapshot
    available_combinations: list[str]
    query: Query
    error: ErrorData | None
    current_model: str | None


Combination = Literal[
    "openclip",
    "dinov2",
    "siglip2",
    "openclip_dinov2",
    "openclip_siglip2",
    "dinov2_siglip2",
    "openclip_dinov2_siglip2",
]
Formula = Literal["all_query_regions", "assigned_pairs"]


class CorpusState(PublicModel):
    version: str = Field(min_length=1)
    ready_count: int = Field(ge=0)


class Status(PublicModel):
    ready: bool
    can_start: bool
    block_reason: str | None
    active_photo_check_id: str | None
    ui_locked: bool
    corpus: CorpusState
    models_ready: bool
    cleanup_status: Literal[
        "NOT_REQUIRED", "NOT_STARTED", "IN_PROGRESS", "CONFIRMED", "UNCONFIRMED"
    ]


class Expected(PublicModel):
    input: str | None
    source_row: int | None = Field(ge=1)
    status: Literal[
        "NOT_PROVIDED", "INVALID", "UNKNOWN", "DEFERRED", "NO_NAILS", "READY", "EXCLUDED_FROM_CHECK"
    ]
    message: str | None


class RankingItem(PublicModel):
    rank: int = Field(ge=1)
    candidate_id: str = Field(min_length=1)
    source_row: int = Field(ge=1)
    score: float = Field(ge=0, le=1, allow_inf_nan=False)
    photo_url: str


class Ranking(PublicModel):
    formula: Formula
    expected_rank: int | None = Field(ge=1)
    items: list[RankingItem] = Field(max_length=10)


class MatchLink(PublicModel):
    candidate_id: str = Field(min_length=1)
    catalog_photo_id: str = Field(min_length=1)


class Results(PublicModel):
    photo_check_id: str = Field(min_length=1)
    combination: Combination
    corpus_version: str = Field(min_length=1)
    outcome: str | None
    candidate_count: int = Field(ge=0)
    expected: Expected
    history_status: Literal["SAVED", "FAILED", "PARTIAL"]
    rankings: list[Ranking] = Field(max_length=2)
    completeness: Literal["COMPLETE", "PARTIAL"]
    ranking_status: Literal["COMPLETE", "INSUFFICIENT_CANDIDATES", "PARTIAL"]
    available_matches: list[MatchLink] | None = None
    missing_parts: list[str] | None = None

    @model_validator(mode="after")
    def check_completeness(self):
        if self.completeness == "PARTIAL":
            if (
                self.available_matches is None
                or not self.missing_parts
                or self.ranking_status != "PARTIAL"
            ):
                raise ValueError("Partial result requires its explicit parts")
        elif (
            {r.formula for r in self.rankings} != {"all_query_regions", "assigned_pairs"}
            or len(self.rankings) != 2
            or self.ranking_status == "PARTIAL"
        ):
            raise ValueError("Complete result requires two different rankings")
        return self


class Pair(PublicModel):
    query_region: int = Field(ge=1)
    candidate_region: int = Field(ge=1)
    similarity: float = Field(ge=0, le=1, allow_inf_nan=False)
    per_model_similarity: dict[str, float]


class CandidateScores(PublicModel):
    all_query_regions: float | None = Field(ge=0, le=1, allow_inf_nan=False)
    assigned_pairs: float | None = Field(ge=0, le=1, allow_inf_nan=False)


class Candidate(PublicModel):
    photo_check_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    source_row: int = Field(ge=1)
    catalog_photo_id: str = Field(min_length=1)
    match_status: Literal["MATCHED", "EXCLUDED"]
    combination: Combination
    original_url: str | None
    regions: list[Region]
    pairs: list[Pair]
    excluded_query_regions: list[int]
    excluded_candidate_regions: list[int]
    unmatched_query_regions: list[int]
    unmatched_candidate_regions: list[int]
    scores: CandidateScores


class HistoryItem(PublicModel):
    id: str = Field(min_length=1)
    kind: Literal["INITIAL", "MASK_RECALCULATION"]
    parent_photo_check_id: str | None
    root_photo_check_id: str = Field(min_length=1)
    created_at: datetime
    state: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "INTERRUPTED"]
    outcome: str | None
    expected_source_row_input: str | None
    duration_ms: int | None = Field(ge=0)
    thumbnail_url: str | None


class GroupInfo(PublicModel):
    root_photo_check_id: str = Field(min_length=1)
    root_deleted: bool
    check_count: int = Field(ge=1)


class Group(GroupInfo):
    latest_created_at: datetime


class GroupPage(PublicModel):
    groups: list[Group]
    next_cursor: str | None


class GroupEntriesPage(PublicModel):
    group: GroupInfo
    items: list[HistoryItem]
    next_cursor: str | None
