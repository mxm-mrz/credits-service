from tests.helpers import balance, complete, create_generation, topup


async def test_unknown_user_has_zero_balance(client):
    assert await balance(client, "nobody") == {
        "user_id": "nobody",
        "balance": 0,
        "operations": [],
    }


async def test_operations_history_newest_first(client):
    await topup(client, "alice", 30, payment_id="pay-1")
    gen_ok = (await create_generation(client, "alice")).json()["id"]
    gen_fail = (await create_generation(client, "alice")).json()["id"]
    await complete(client, gen_ok, ok=True)
    await complete(client, gen_fail, ok=False)

    data = await balance(client, "alice")

    assert data["balance"] == 20
    assert [(op["kind"], op["amount"]) for op in data["operations"]] == [
        ("refund", 10),
        ("charge", -10),
        ("charge", -10),
        ("topup", 30),
    ]
    # Баланс всегда равен сумме журнала операций.
    assert sum(op["amount"] for op in data["operations"]) == data["balance"]


async def test_balance_is_isolated_per_user(client):
    await topup(client, "alice", 50)
    await topup(client, "bob", 20)
    await create_generation(client, "alice")

    assert (await balance(client, "alice"))["balance"] == 40
    assert (await balance(client, "bob"))["balance"] == 20
