from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_optional_user, rate_limit
from app.core.database import get_db
from app.models.user import User
from app.schemas.medicine import (
    AlternateBrandsResponse,
    BrandDetailResponse,
    BrandDirectoryResponse,
    BrandSearchResponse,
    DirectoryFiltersResponse,
    DrugInteractionRequest,
    DrugInteractionResponse,
    GenericDetailSchema,
)
from app.services.medicine_search import (
    check_drug_interactions,
    find_alternate_brands,
    get_brand_detail,
    get_directory_filters,
    get_generic_monograph,
    list_brands_directory,
    search_brands,
)

router = APIRouter(prefix="/medicines", tags=["medicines"])


@router.get(
    "/filters",
    response_model=DirectoryFiltersResponse,
    dependencies=[Depends(rate_limit("med_filters", 30, 60))],
)
async def api_directory_filters(
    db: AsyncSession = Depends(get_db),
) -> DirectoryFiltersResponse:
    """Return distinct medicine types, dosage forms, and top manufacturers for directory filters."""
    data = await get_directory_filters(db)
    return DirectoryFiltersResponse(**data)


@router.get(
    "/directory",
    response_model=BrandDirectoryResponse,
    dependencies=[Depends(rate_limit("med_public", 60, 60))],
)
async def api_medicines_directory(
    q: str = Query(default="", max_length=200),
    medicine_type: str | None = Query(default=None),
    dosage_form: str | None = Query(default=None),
    manufacturer: str | None = Query(default=None),
    sort_by: str = Query(
        default="name",
        pattern="^(name|generic_name|manufacturer|dosage_form|unit_price|average_rating|review_count)$",
    ),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1, le=5000),
    page_size: int = Query(default=20, ge=5, le=100),
    db: AsyncSession = Depends(get_db),
) -> BrandDirectoryResponse:
    """Paginated searchable, filterable directory across all 25,481 MedEx medicines with community ratings."""
    data = await list_brands_directory(
        db=db,
        q=q,
        medicine_type=medicine_type,
        dosage_form=dosage_form,
        manufacturer=manufacturer,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return BrandDirectoryResponse(**data)


@router.get(
    "/brands/{brand_id}",
    response_model=BrandDetailResponse,
    dependencies=[Depends(rate_limit("med_public", 60, 60))],
)
async def api_brand_detail(
    brand_id: int,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> BrandDetailResponse:
    """Full 29-field MedEx clinical monograph, cheapest alternatives, and community ratings for a brand."""
    detail = await get_brand_detail(db=db, brand_id=brand_id, current_user_id=user.id if user else None)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")
    return BrandDetailResponse(**detail)


@router.get(
    "/search",
    response_model=BrandSearchResponse,
    dependencies=[Depends(rate_limit("med_public", 60, 60))],
)
async def api_search_medicines(
    q: str = Query(..., min_length=1, max_length=200),
    dosage_form: str | None = Query(default=None),
    manufacturer: str | None = Query(default=None),
    sort_by: str = Query(default="relevance", pattern="^(relevance|price_asc|price_desc)$"),
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> BrandSearchResponse:
    items = await search_brands(
        db=db,
        query=q,
        dosage_form=dosage_form,
        manufacturer=manufacturer,
        sort_by=sort_by,
        limit=limit,
    )
    return BrandSearchResponse(query=q, total=len(items), items=items)  # type: ignore[arg-type]


@router.get(
    "/alternates",
    response_model=AlternateBrandsResponse,
    dependencies=[Depends(rate_limit("med_public", 60, 60))],
)
async def api_alternate_brands(
    query: str = Query(..., min_length=1, max_length=200),
    dosage_form: str | None = Query(default=None),
    strength: str | None = Query(default=None),
    sort_by: str = Query(default="price_asc", pattern="^(price_asc|price_desc|name)$"),
    limit: int = Query(default=15, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> AlternateBrandsResponse:
    res = await find_alternate_brands(
        db=db,
        medicine_or_generic=query,
        dosage_form=dosage_form,
        strength=strength,
        sort_by=sort_by,
        limit=limit,
    )
    return AlternateBrandsResponse(**res)


@router.get(
    "/generics/{name_or_slug}",
    response_model=GenericDetailSchema,
    dependencies=[Depends(rate_limit("med_public", 60, 60))],
)
async def api_generic_detail(
    name_or_slug: str,
    db: AsyncSession = Depends(get_db),
) -> GenericDetailSchema:
    monograph = await get_generic_monograph(db, name_or_slug)
    if not monograph:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generic not found.")
    return GenericDetailSchema(**monograph)


@router.post(
    "/interactions",
    response_model=DrugInteractionResponse,
    dependencies=[Depends(rate_limit("med_public", 40, 60))],
)
async def api_check_interactions(
    payload: DrugInteractionRequest,
    db: AsyncSession = Depends(get_db),
) -> DrugInteractionResponse:
    res = await check_drug_interactions(db, payload.medicines)
    return DrugInteractionResponse(**res)
