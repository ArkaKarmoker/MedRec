import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator


class BrandCardSchema(BaseModel):
    id: int
    name: str
    strength: str = ""
    dosage_form: str = ""
    medicine_type: str = "Allopathic"
    generic_id: int
    generic_name: str
    therapeutic_class: str = ""
    manufacturer_name: str
    unit_price_bdt: float | None = None
    unit_price_raw: str = ""
    strip_price_bdt: float | None = None
    strip_price_raw: str = ""
    pack_size_info: str = ""
    pack_image_url: str = ""
    medex_url: str = ""
    alternate_count: int = 0
    average_rating: float | None = None
    review_count: int = 0


class DirectoryFiltersResponse(BaseModel):
    types: list[str]
    dosage_forms: list[str]
    manufacturers: list[str]


class BrandDirectoryResponse(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    items: list[BrandCardSchema]


class ReviewAuthorSchema(BaseModel):
    id: uuid.UUID
    display_name: str
    initial: str


class ReviewItemSchema(BaseModel):
    id: int
    brand_id: int
    rating: float
    comment: str
    author: ReviewAuthorSchema
    is_owner: bool = False
    created_at: datetime
    updated_at: datetime


class UserReviewItemSchema(BaseModel):
    id: int
    brand_id: int
    brand_name: str
    brand_strength: str = ""
    dosage_form: str = ""
    generic_name: str = ""
    manufacturer_name: str = ""
    rating: float
    comment: str
    created_at: datetime
    updated_at: datetime


class RatingSummarySchema(BaseModel):
    average_rating: float | None = None
    review_count: int = 0
    distribution: dict[str, int] = Field(
        default_factory=lambda: {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0}
    )


class ReviewListResponse(BaseModel):
    brand_id: int
    summary: RatingSummarySchema
    my_review: ReviewItemSchema | None = None
    page: int
    page_size: int
    total: int
    items: list[ReviewItemSchema]


class ReviewCreateUpdateRequest(BaseModel):
    rating: float = Field(ge=0.5, le=5.0)
    comment: str = Field(min_length=3, max_length=2000)

    @field_validator("rating")
    @classmethod
    def validate_half_star(cls, v: float) -> float:
        scaled = round(v * 2)
        if abs(v * 2 - scaled) > 1e-6 or scaled < 1 or scaled > 10:
            raise ValueError("Rating must be between 0.5 and 5.0 in 0.5-star increments.")
        return scaled / 2.0


class BrandDetailResponse(BaseModel):
    # Brand fields
    id: int
    name: str
    strength: str = ""
    dosage_form: str = ""
    medicine_type: str = "Allopathic"
    generic_id: int
    generic_name: str
    generic_slug: str
    therapeutic_class: str = ""
    manufacturer_name: str
    unit_price_bdt: float | None = None
    unit_price_raw: str = ""
    strip_price_bdt: float | None = None
    strip_price_raw: str = ""
    pack_size_info: str = ""
    pack_image_url: str = ""
    medex_url: str = ""
    alternate_count: int = 0
    # Full clinical monograph fields from generics
    description: str = ""
    indications: str = ""
    pharmacology: str = ""
    dosage_administration: str = ""
    side_effects: str = ""
    interaction: str = ""
    contraindications: str = ""
    pregnancy_lactation: str = ""
    precautions_warnings: str = ""
    special_populations: str = ""
    overdose_effects: str = ""
    storage_conditions: str = ""
    chemical_structure: str = ""
    reconstitution: str = ""
    common_questions: list[dict[str, Any]] = Field(default_factory=list)
    innovators_monograph: list[str] = Field(default_factory=list)
    # Related & Community Rating summary
    rating_summary: RatingSummarySchema
    my_review: ReviewItemSchema | None = None
    alternate_brands: list[BrandCardSchema] = Field(default_factory=list)


class GenericDetailSchema(BaseModel):
    id: int
    name: str
    slug: str
    therapeutic_class: str
    indications: str
    pharmacology: str
    dosage_administration: str
    side_effects: str
    interaction: str
    contraindications: str
    pregnancy_lactation: str
    precautions_warnings: str
    special_populations: str
    overdose_effects: str
    storage_conditions: str
    common_questions: list[dict[str, Any]] = Field(default_factory=list)
    brand_count: int = 0
    min_unit_price_bdt: Decimal | None = None
    max_unit_price_bdt: Decimal | None = None


class BrandSearchResponse(BaseModel):
    query: str
    total: int
    items: list[BrandCardSchema]


class AlternateBrandsResponse(BaseModel):
    generic_name: str
    dosage_form: str | None = None
    strength: str | None = None
    total_found: int
    items: list[BrandCardSchema]


class DrugInteractionRequest(BaseModel):
    medicines: list[str] = Field(min_length=2, max_length=6)


class DrugInteractionFinding(BaseModel):
    medicine_a: str
    generic_a: str
    medicine_b: str
    generic_b: str
    severity_hint: str
    interaction_notes: str
    medex_url: str = ""


class DrugInteractionResponse(BaseModel):
    resolved_medicines: list[dict[str, str]]
    findings: list[DrugInteractionFinding]
    general_monograph_notes: list[dict[str, str]]
