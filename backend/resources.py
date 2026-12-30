"""Public v1 response types. Local extensions retain the portable core."""

from typing import Literal, Self

from pydantic import Field, model_validator

from backend.domain import Business, Lang, Review, Root, Score, Sign, Strict

Kind = Literal["unavailable", "model_uncalibrated"]


class Evidence(Strict):
    quote: str = Field(min_length=1)
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class Aspect(Strict):
    attribute_id: str
    attribute: str
    attribute_category: str
    parent_id: str | None = None
    parent_attribute: str | None = None
    mention: Literal["explicit", "implicit", "both"]
    sentiment: Sign
    sentiment_confidence: Score
    confidence_kind: Kind
    customer_feedback: str
    evidence: list[Evidence] = Field(min_length=1)
    importance: Literal["low", "medium", "high", "unknown"]
    recommended_improvement_area: str | None = None
    rationale: str


class Provenance(Strict):
    model_id: str
    prompt_version: str
    config_version: str
    trace_id: str
    origin: str = "Unknown"


class Analysis(Root):
    analysis_id: str
    brand_id: str
    store_id: str
    source: Literal["manual", "excel", "gbp", "api"]
    review_id: str
    review_digest: str = Field(pattern="^[0-9a-f]{64}$")
    taxonomy_version: str
    language: Lang
    overall_sentiment: Sign
    overall_confidence: Score
    confidence_kind: Kind
    overall_evidence: list[Evidence] = Field(min_length=1)
    customer_experience: str
    key_topics: list[str]
    positive_aspects: list[str]
    negative_aspects: list[str]
    customer_intent: str | None = None
    complaint_categories: list[str]
    ai_analysis: str
    recommended_improvement_areas: list[str]
    attributes: list[Aspect]
    unmentioned_attribute_ids: list[str]
    uncertainty_reasons: list[str]
    processed_at: str
    provenance: Provenance
    review_ref: str | None = None
    revision: int | None = None
    business: Business | None = None
    review_date: str | None = None
    star_rating: int | None = None
    review_text: str | None = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        keys = {a.attribute_id for a in self.attributes}
        if len(keys) != len(self.attributes) or keys.intersection(
            self.unmentioned_attribute_ids
        ):
            raise ValueError("ambiguous aspect")
        for score, kind in [
            (self.overall_confidence, self.confidence_kind),
            *((a.sentiment_confidence, a.confidence_kind) for a in self.attributes),
        ]:
            if (score is None) != (kind == "unavailable"):
                raise ValueError("confidence mismatch")
        if self.review_text is not None:
            self.check_evidence(self.review_text)
        return self

    def check_evidence(self, text: str):
        for span in self.overall_evidence + [
            q for a in self.attributes for q in a.evidence
        ]:
            if span.end > len(text) or text[span.start : span.end] != span.quote:
                raise ValueError("invalid evidence")

    def check_review(self, r: Review, tenant: str):
        if (
            self.brand_id,
            self.store_id,
            self.source,
            self.review_id,
            self.review_digest,
        ) != (
            r.business.brand_id,
            r.business.store_id,
            r.source,
            r.review_id,
            r.digest(tenant),
        ):
            raise ValueError("ANALYSIS_MISMATCH")
        self.check_evidence(r.review_text)


class Error(Strict):
    code: str
    message: str
    retryable: bool
    trace_id: str


class Row(Strict):
    row: int
    status: str
    result_id: str | None
    error: Error | None
    attempt: int
    next_attempt: str | None
    review_ref: str | None
    revision: int | None
    review_id: str | None = None


class Counts(Strict):
    total: int
    succeeded: int
    failed: int


class Job(Root):
    job_id: str
    trace_id: str
    status: Literal["queued", "running", "retry_wait", "succeeded", "partial", "failed"]
    counts: Counts
    rows: list[Row]
    created: str | None = None
    result_id: str | None = None
    next_cursor: int | None = None


class Uniqueness(Strict):
    embedding_model: str
    threshold: float = Field(ge=0, le=1)
    store_max: float | None = None
    other_store_max: float | None = None
    uniqueness_score: Score = None
    compared_count: int
    attempts: int
    decision: Literal["pass", "retry", "exhausted", "unavailable"]
    lexical: bool = False


class Reply(Root):
    google_available: bool = False
    review_language: str | None = None
    review_date: str | None = None
    needs_refresh: bool = False
    response_id: str
    revision: int = Field(ge=1)
    review_ref: str
    review_id: str
    brand_id: str
    store_id: str
    review_digest: str
    review_sentiment: Sign
    generated_response: str | None
    response_language: str | None
    contextual_relevance: Literal["grounded", "off_topic", "uncertain"]
    supporting_quotes: list[str]
    uniqueness: Uniqueness
    guardrail_status: Literal["Passed", "Flagged"]
    reason_codes: list[str]
    approval_required: Literal[True]
    manual_review_reason: str | None = None
    generation_status: Literal["running", "ready", "blocked", "failed", "queued"]
    approval_status: Literal["Pending", "Approved", "Rejected"]
    publishing_status: Literal["Pending", "Published", "Failed"]
    publish_mode: Literal["sandbox", "live"]
    simulation_status: Literal["succeeded", "failed"] | None = None
    published_at: str | None = None
    provenance: Provenance
    review_text: str | None = None
    source: str | None = None
    star_rating: int | None = None
    business_name: str | None = None
    timeline: list[dict] = Field(default_factory=list)
    created: str | None = None
    policy_version: str | None = None
    memory_id: int | None = None
    job_id: str | None = None
    decision_reason: str | None = None
    approved_hash: str | None = None
    decided_by: str | None = None
    edit_reason: str | None = None
    error: Error | None = None


class Replies(Root):
    items: list[Reply]
    next_cursor: int | None
