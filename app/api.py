import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import services
from app.db import get_session
from app.schemas import (
    BalanceOut,
    CompleteIn,
    GenerationCreateIn,
    GenerationOut,
    OperationOut,
    TopupIn,
    TopupOut,
)

router = APIRouter()

Session = Annotated[AsyncSession, Depends(get_session)]


@router.post("/topup", response_model=TopupOut)
async def topup(body: TopupIn, session: Session) -> TopupOut:
    try:
        result = await services.topup(session, body.user_id, body.payment_id, body.amount)
    except services.PaymentConflict:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "payment_id already used with a different user_id or amount",
        )
    return TopupOut(
        user_id=body.user_id,
        payment_id=body.payment_id,
        balance=result.balance,
        applied=result.applied,
    )


@router.post("/generations", response_model=GenerationOut, status_code=status.HTTP_201_CREATED)
async def create_generation(body: GenerationCreateIn, session: Session) -> GenerationOut:
    try:
        generation = await services.create_generation(session, body.user_id)
    except services.InsufficientCredits:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, "insufficient credits")
    return GenerationOut.model_validate(generation)


@router.post("/generations/{generation_id}/complete", response_model=GenerationOut)
async def complete_generation(
    generation_id: uuid.UUID, body: CompleteIn, session: Session
) -> GenerationOut:
    try:
        generation = await services.complete_generation(session, generation_id, body.ok)
    except services.GenerationNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "generation not found")
    except services.GenerationConflict as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"generation is already {exc.current_status}",
        )
    return GenerationOut.model_validate(generation)


@router.get("/balance", response_model=BalanceOut)
async def get_balance(
    session: Session,
    user_id: Annotated[str, Query(min_length=1, max_length=64)],
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BalanceOut:
    balance, operations = await services.get_balance(session, user_id, limit, offset)
    return BalanceOut(
        user_id=user_id,
        balance=balance,
        operations=[OperationOut.model_validate(op) for op in operations],
    )
