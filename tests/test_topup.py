import pytest

from tests.helpers import balance, topup


async def test_topup_increases_balance(client):
    resp = await topup(client, "alice", 100, payment_id="pay-1")

    assert resp.status_code == 200
    assert resp.json() == {
        "user_id": "alice",
        "payment_id": "pay-1",
        "balance": 100,
        "applied": True,
    }


async def test_repeated_payment_id_is_not_credited_twice(client):
    """Сценарий из ТЗ: повторный payment_id."""
    first = await topup(client, "alice", 100, payment_id="pay-1")
    second = await topup(client, "alice", 100, payment_id="pay-1")

    assert first.status_code == 200 and first.json()["applied"] is True
    assert second.status_code == 200
    assert second.json()["applied"] is False
    assert second.json()["balance"] == 100

    data = await balance(client, "alice")
    assert data["balance"] == 100
    assert len(data["operations"]) == 1


@pytest.mark.parametrize(
    "user_id, amount",
    [("alice", 50), ("bob", 100)],
    ids=["different-amount", "different-user"],
)
async def test_same_payment_id_with_different_payload_is_conflict(client, user_id, amount):
    await topup(client, "alice", 100, payment_id="pay-1")

    resp = await topup(client, user_id, amount, payment_id="pay-1")

    assert resp.status_code == 409
    assert (await balance(client, "alice"))["balance"] == 100
    assert (await balance(client, "bob"))["balance"] == 0


@pytest.mark.parametrize("amount", [0, -10, 10.5, "10", None])
async def test_invalid_amount_returns_422(client, amount):
    resp = await client.post(
        "/topup", json={"user_id": "alice", "payment_id": "pay-1", "amount": amount}
    )

    assert resp.status_code == 422
    assert (await balance(client, "alice"))["balance"] == 0


async def test_missing_fields_return_422(client):
    resp = await client.post("/topup", json={"amount": 10})
    assert resp.status_code == 422
