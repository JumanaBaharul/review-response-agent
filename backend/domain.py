import re
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Annotated, Literal

import rfc8785
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


def valid(v: str):
    if not v.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]|[\ud800-\udfff]", v):
        raise ValueError("invalid text")
    return v


def identifier(v):
    if v != v.strip():
        raise ValueError("ID whitespace")
    return valid(v)


ID = Annotated[str, Field(max_length=128), AfterValidator(identifier)]
Text = Annotated[str, Field(max_length=1500), AfterValidator(valid)]
Lang = Annotated[str, Field(pattern=r"^[a-zA-Z]{2,3}(-[A-Za-z0-9]{2,8})*$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Root(Strict):
    schema_version: Literal["1.0"]


class Business(Strict):
    brand_id: ID
    store_id: ID
    brand_name: ID
    business_name: ID
    business_category: ID
    gbp_location_id: ID | None = None
    location: Text | None = None
    industry: ID | None = None
    services: list[ID] = Field(max_length=20)
    business_description: Text | None = None
    brand_type: ID | None = None
    config_version: Annotated[str, Field(pattern="^[1-9][0-9]{0,12}$")]


class Review(Strict):
    business: Business
    review_id: ID
    review_text: Text
    star_rating: int | None = Field(None, ge=1, le=5)
    reviewer_name: ID | None = None
    review_date: str | None = None
    language_hint: Lang | None = None
    source: Literal["excel", "api", "gbp", "manual"]

    @field_validator("review_date")
    @classmethod
    def normalize(cls, v):
        if v is None:
            return v
        if re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            return date.fromisoformat(v).isoformat()
        if not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,3})?(Z|[+-]\d\d:\d\d)", v
        ):
            raise ValueError("timestamp")
        return (
            datetime.fromisoformat(v)
            .astimezone(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )

    def digest(self, t):
        return hash_json(
            dict(
                self.model_dump(exclude={"business"}),
                tenant_id=t,
                brand_id=self.business.brand_id,
                store_id=self.business.store_id,
            )
        )


def hash_json(data):
    return sha256(rfc8785.dumps(data)).hexdigest()


class Submit(Root):
    review: Review


class Revision(Submit):
    expected_revision: int = Field(ge=1)


Sign = Literal["Positive", "Negative", "Mixed", "Neutral"]
Score = Annotated[float, Field(ge=0, le=1)] | None


class Brand(Root):
    brand_name: ID
    config_version: Annotated[str, Field(pattern="^[1-9][0-9]{0,12}$")]
    supported_languages: list[Lang] = Field(min_length=1)
    tone: Text
    guidelines: list[Text]
    templates: list[Text]
    vocabulary: list[Text]
    approved_public_facts: list[Text]
    max_similarity: float = Field(ge=0, le=1)
    max_regenerations: int = Field(ge=0, le=3)


class Store(Business, Root):
    pass


def mask(s: str):
    return re.sub(
        r"[\w.+-]+@[\w.-]+|\+?\d[\d ()-]{6,}\d|https?://\S+",
        lambda m: "█" * len(m[0]),
        s,
    )
