from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user, rate_limit, verify_csrf
from app.core.database import get_db
from app.models.medicine import Brand, Generic, Manufacturer
from app.models.review import MedicineReview
from app.models.user import User
from app.schemas.medicine import (
    ReviewCreateUpdateRequest,
    ReviewItemSchema,
    ReviewListResponse,
    UserReviewItemSchema,
)
from app.services.demo_sandbox import is_demo_user
from app.services.medicine_search import get_rating_summary, serialize_review_item

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get(
    "/brand/{brand_id}",
    response_model=ReviewListResponse,
    dependencies=[Depends(rate_limit("review_read", 60, 60))],
)
async def list_brand_reviews(
    brand_id: int,
    page: int = Query(default=1, ge=1, le=500),
    page_size: int = Query(default=15, ge=5, le=50),
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewListResponse:
    """List community reviews and half-star rating summary for a medicine brand."""
    exists = (await db.execute(select(Brand.id).where(Brand.id == brand_id))).scalar_one_or_none()
    if not exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")

    summary = await get_rating_summary(db, brand_id)
    total = int(
        (
            await db.execute(
                select(func.count(MedicineReview.id)).where(MedicineReview.brand_id == brand_id)
            )
        ).scalar_one()
    )

    offset = (page - 1) * page_size
    rows = (
        await db.execute(
            select(MedicineReview, User)
            .join(User, MedicineReview.user_id == User.id)
            .where(MedicineReview.brand_id == brand_id)
            .order_by(desc(MedicineReview.created_at))
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    current_uid = user.id if user else None
    items = [serialize_review_item(rev, author, current_uid) for rev, author in rows]

    my_review = None
    if current_uid:
        mine = (
            await db.execute(
                select(MedicineReview, User)
                .join(User, MedicineReview.user_id == User.id)
                .where(
                    MedicineReview.brand_id == brand_id,
                    MedicineReview.user_id == current_uid,
                )
            )
        ).first()
        if mine:
            my_review = serialize_review_item(mine[0], mine[1], current_uid)

    return ReviewListResponse(
        brand_id=brand_id,
        summary=summary,  # type: ignore[arg-type]
        my_review=my_review,  # type: ignore[arg-type]
        page=page,
        page_size=page_size,
        total=total,
        items=items,  # type: ignore[arg-type]
    )


@router.post(
    "/brand/{brand_id}",
    response_model=ReviewItemSchema,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf), Depends(rate_limit("review_write", 20, 300))],
)
async def create_brand_review(
    brand_id: int,
    payload: ReviewCreateUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewItemSchema:
    """Create a 0.5-5.0 half-star review for a medicine brand (one per user per medicine)."""
    if is_demo_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Create a free account to post public medicine reviews.",
        )
    exists = (await db.execute(select(Brand.id).where(Brand.id == brand_id))).scalar_one_or_none()
    if not exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")

    dup = (
        await db.execute(
            select(MedicineReview.id).where(
                MedicineReview.brand_id == brand_id,
                MedicineReview.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already reviewed this medicine. Edit your existing review instead.",
        )

    review = MedicineReview(
        brand_id=brand_id,
        user_id=user.id,
        rating=Decimal(f"{payload.rating:.1f}"),
        comment=payload.comment.strip(),
    )
    db.add(review)
    await db.commit()
    await db.refresh(review)
    return ReviewItemSchema(**serialize_review_item(review, user, user.id))


@router.patch(
    "/{review_id}",
    response_model=ReviewItemSchema,
    dependencies=[Depends(verify_csrf), Depends(rate_limit("review_write", 25, 300))],
)
async def update_review(
    review_id: int,
    payload: ReviewCreateUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewItemSchema:
    """Edit the authenticated user's own medicine review."""
    if is_demo_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Create a free account to edit medicine reviews.",
        )
    review = (
        await db.execute(
            select(MedicineReview).where(
                MedicineReview.id == review_id,
                MedicineReview.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")

    review.rating = Decimal(f"{payload.rating:.1f}")
    review.comment = payload.comment.strip()
    await db.commit()
    await db.refresh(review)
    return ReviewItemSchema(**serialize_review_item(review, user, user.id))


@router.delete(
    "/{review_id}",
    dependencies=[Depends(verify_csrf), Depends(rate_limit("review_write", 20, 300))],
)
async def delete_review(
    review_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete the authenticated user's own medicine review."""
    if is_demo_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Create a free account to manage medicine reviews.",
        )
    review = (
        await db.execute(
            select(MedicineReview).where(
                MedicineReview.id == review_id,
                MedicineReview.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")

    await db.delete(review)
    await db.commit()
    return {"status": "ok", "message": "Review deleted."}


@router.get("/me", response_model=list[UserReviewItemSchema])
async def list_my_reviews(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserReviewItemSchema]:
    """List all medicine reviews authored by the current user."""
    rows = (
        await db.execute(
            select(MedicineReview, Brand, Generic.name, Manufacturer.name)
            .join(Brand, MedicineReview.brand_id == Brand.id)
            .join(Generic, Brand.generic_id == Generic.id)
            .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
            .where(MedicineReview.user_id == user.id)
            .order_by(desc(MedicineReview.updated_at))
        )
    ).all()

    return [
        UserReviewItemSchema(
            id=rev.id,
            brand_id=brand.id,
            brand_name=brand.name,
            brand_strength=brand.strength,
            dosage_form=brand.dosage_form,
            generic_name=gen_name,
            manufacturer_name=mfr_name,
            rating=float(rev.rating),
            comment=rev.comment,
            created_at=rev.created_at,
            updated_at=rev.updated_at,
        )
        for rev, brand, gen_name, mfr_name in rows
    ]
