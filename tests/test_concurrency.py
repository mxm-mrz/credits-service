"""Тесты на гонки. Имеют смысл только против настоящего PostgreSQL:
каждый запрос получает своё соединение из пула, и транзакции реально
пересекаются в БД.
"""

import asyncio
from collections import Counter

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Generation
from tests.helpers import balance, complete, create_generation, topup


async def test_parallel_charges_never_overdraw(client):
    await topup(client, "alice", 50)  # хватает ровно на 5 генераций

    responses = await asyncio.gather(*(create_generation(client, "alice") for _ in range(20)))

    codes = Counter(r.status_code for r in responses)
    assert codes == {201: 5, 402: 15}

    data = await balance(client, "alice")
    assert data["balance"] == 0
    assert sum(op["amount"] for op in data["operations"]) == 0

    async with SessionLocal() as session:
        generations = await session.scalar(
            select(func.count()).select_from(Generation).where(Generation.user_id == "alice")
        )
    assert generations == 5


async def test_parallel_topups_with_same_payment_id_credit_once(client):
    responses = await asyncio.gather(
        *(topup(client, "alice", 100, payment_id="pay-1") for _ in range(10))
    )

    assert all(r.status_code == 200 for r in responses)
    assert sum(r.json()["applied"] for r in responses) == 1
    data = await balance(client, "alice")
    assert data["balance"] == 100
    assert len(data["operations"]) == 1


async def test_parallel_complete_with_conflicting_results(client):
    await topup(client, "alice", 10)
    gen_id = (await create_generation(client, "alice")).json()["id"]

    responses = await asyncio.gather(
        *(complete(client, gen_id, ok=(i % 2 == 0)) for i in range(10))
    )

    winner_status = None
    for r in responses:
        if r.status_code == 200:
            winner_status = winner_status or r.json()["status"]
            assert r.json()["status"] == winner_status
        else:
            assert r.status_code == 409
    assert winner_status in {"done", "failed"}

    data = await balance(client, "alice")
    refunds = [op for op in data["operations"] if op["kind"] == "refund"]
    if winner_status == "failed":
        assert data["balance"] == 10 and len(refunds) == 1
    else:
        assert data["balance"] == 0 and not refunds


async def test_parallel_failed_completes_refund_once(client):
    await topup(client, "alice", 10)
    gen_id = (await create_generation(client, "alice")).json()["id"]

    responses = await asyncio.gather(*(complete(client, gen_id, ok=False) for _ in range(10)))

    assert all(r.status_code == 200 for r in responses)
    data = await balance(client, "alice")
    assert data["balance"] == 10
    assert len([op for op in data["operations"] if op["kind"] == "refund"]) == 1
