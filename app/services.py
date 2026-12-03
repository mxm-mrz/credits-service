"""Бизнес-логика. Каждая публичная функция выполняется в одной транзакции.

Ключевые гарантии:
- баланс никогда не уходит в минус, даже при параллельных списаниях
  (атомарный условный UPDATE + CHECK balance >= 0 в БД);
- один payment_id зачисляется ровно один раз (UNIQUE + ON CONFLICT DO NOTHING);
- кредиты за генерацию возвращаются не больше одного раза
  (SELECT ... FOR UPDATE + частичный UNIQUE-индекс на (generation_id, kind)).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Generation, GenerationStatus, Operation, OperationKind, User


class InsufficientCredits(Exception):
    pass


class GenerationNotFound(Exception):
    pass


class GenerationConflict(Exception):
    def __init__(self, current_status: str):
        self.current_status = current_status


class PaymentConflict(Exception):
    """Тот же payment_id пришёл с другим user_id или amount."""


@dataclass
class TopupResult:
    balance: int
    applied: bool


async def topup(session: AsyncSession, user_id: str, payment_id: str, amount: int) -> TopupResult:
    async with session.begin():
        # Пользователь создаётся неявно при первом пополнении.
        await session.execute(pg_insert(User).values(id=user_id).on_conflict_do_nothing())

        # Сначала пробуем записать операцию: уникальный индекс по payment_id решает,
        # первый это запрос или повтор. Параллельный запрос с тем же payment_id
        # подождёт на индексе, пока первый не закоммитит, и получит DO NOTHING.
        inserted_id = (
            await session.execute(
                pg_insert(Operation)
                .values(
                    user_id=user_id,
                    kind=OperationKind.topup.value,
                    amount=amount,
                    payment_id=payment_id,
                )
                .on_conflict_do_nothing(index_elements=[Operation.payment_id])
                .returning(Operation.id)
            )
        ).scalar_one_or_none()

        if inserted_id is None:
            existing = (
                await session.execute(select(Operation).where(Operation.payment_id == payment_id))
            ).scalar_one()
            if existing.user_id != user_id or existing.amount != amount:
                raise PaymentConflict()
            balance = (
                await session.execute(select(User.balance).where(User.id == user_id))
            ).scalar_one()
            return TopupResult(balance=balance, applied=False)

        balance = (
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(balance=User.balance + amount)
                .returning(User.balance)
            )
        ).scalar_one()
        return TopupResult(balance=balance, applied=True)


async def create_generation(session: AsyncSession, user_id: str) -> Generation:
    cost = settings.generation_cost
    async with session.begin():
        # Проверка и списание делаются ОДНИМ запросом. Если два запроса придут
        # одновременно, второй UPDATE дождётся блокировки строки, а потом
        # PostgreSQL заново проверит WHERE на свежих данных (READ COMMITTED).
        # Поэтому баланс не уйдёт в минус. Наивный вариант "SELECT balance ->
        # проверка в Python -> UPDATE" здесь как раз сломался бы.
        new_balance = (
            await session.execute(
                update(User)
                .where(User.id == user_id, User.balance >= cost)
                .values(balance=User.balance - cost)
                .returning(User.balance)
            )
        ).scalar_one_or_none()
        if new_balance is None:
            # Кредитов не хватает или пользователя нет (его баланс считаем равным 0).
            raise InsufficientCredits()

        generation = Generation(
            id=uuid.uuid4(),
            user_id=user_id,
            status=GenerationStatus.pending.value,
            cost=cost,
        )
        session.add(generation)
        await session.flush()
        session.add(
            Operation(
                user_id=user_id,
                kind=OperationKind.charge.value,
                amount=-cost,
                generation_id=generation.id,
            )
        )
        await session.flush()
        await session.refresh(generation)
        return generation


async def complete_generation(
    session: AsyncSession, generation_id: uuid.UUID, ok: bool
) -> Generation:
    target = GenerationStatus.done.value if ok else GenerationStatus.failed.value
    async with session.begin():
        # FOR UPDATE сериализует параллельные complete для одной задачи:
        # если одновременно придут ok=true и ok=false, один выиграет,
        # а второй увидит уже финальный статус и получит 409.
        generation = (
            await session.execute(
                select(Generation).where(Generation.id == generation_id).with_for_update()
            )
        ).scalar_one_or_none()
        if generation is None:
            raise GenerationNotFound()

        if generation.status == target:
            # Повтор с тем же результатом: идемпотентно, ничего не меняем.
            return generation
        if generation.status != GenerationStatus.pending.value:
            raise GenerationConflict(generation.status)

        generation.status = target
        if not ok:
            await session.execute(
                update(User)
                .where(User.id == generation.user_id)
                .values(balance=User.balance + generation.cost)
            )
            session.add(
                Operation(
                    user_id=generation.user_id,
                    kind=OperationKind.refund.value,
                    amount=generation.cost,
                    generation_id=generation.id,
                )
            )
        await session.flush()
        await session.refresh(generation)
        return generation


async def get_balance(
    session: AsyncSession, user_id: str, limit: int, offset: int
) -> tuple[int, list[Operation]]:
    async with session.begin():
        balance = (
            await session.execute(select(User.balance).where(User.id == user_id))
        ).scalar_one_or_none()
        operations = (
            await session.execute(
                select(Operation)
                .where(Operation.user_id == user_id)
                .order_by(Operation.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        return balance or 0, list(operations)
