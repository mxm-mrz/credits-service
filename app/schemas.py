import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

UserId = Annotated[str, Field(min_length=1, max_length=64)]

# Верхняя граница защищает BIGINT-баланс от переполнения и явно абсурдных сумм.
MAX_TOPUP_AMOUNT = 1_000_000_000


class TopupIn(BaseModel):
    user_id: UserId
    payment_id: Annotated[str, Field(min_length=1, max_length=128)]
    # StrictInt: "10" и 10.5 -> 422, а не тихое приведение типа.
    amount: Annotated[StrictInt, Field(gt=0, le=MAX_TOPUP_AMOUNT)]


class TopupOut(BaseModel):
    user_id: str
    payment_id: str
    balance: int
    # False означает, что этот payment_id уже был обработан и кредиты повторно не зачислены.
    applied: bool


class GenerationCreateIn(BaseModel):
    user_id: UserId


class CompleteIn(BaseModel):
    ok: StrictBool


class GenerationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: str
    status: str
    cost: int
    created_at: datetime
    updated_at: datetime


class OperationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    amount: int
    payment_id: str | None
    generation_id: uuid.UUID | None
    created_at: datetime


class BalanceOut(BaseModel):
    user_id: str
    balance: int
    operations: list[OperationOut]
