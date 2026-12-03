from tests.helpers import balance, create_generation, topup


async def test_generation_charges_credits_and_is_pending(client):
    await topup(client, "alice", 25)

    resp = await create_generation(client, "alice")

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "pending"
    assert body["cost"] == 10
    assert body["user_id"] == "alice"

    data = await balance(client, "alice")
    assert data["balance"] == 15
    assert [(op["kind"], op["amount"]) for op in data["operations"]] == [
        ("charge", -10),
        ("topup", 25),
    ]
    assert data["operations"][0]["generation_id"] == body["id"]


async def test_insufficient_credits_returns_402(client):
    """Сценарий из ТЗ: недостаток кредитов."""
    await topup(client, "alice", 9)

    resp = await create_generation(client, "alice")

    assert resp.status_code == 402
    data = await balance(client, "alice")
    assert data["balance"] == 9
    assert [op["kind"] for op in data["operations"]] == ["topup"]


async def test_exact_balance_is_enough_then_402(client):
    await topup(client, "alice", 10)

    assert (await create_generation(client, "alice")).status_code == 201
    assert (await create_generation(client, "alice")).status_code == 402
    assert (await balance(client, "alice"))["balance"] == 0


async def test_unknown_user_returns_402(client):
    resp = await create_generation(client, "nobody")
    assert resp.status_code == 402
