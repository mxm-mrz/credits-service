import uuid

import pytest

from tests.helpers import balance, complete, create_generation, topup


async def _pending_generation(client, user_id="alice", credits=10) -> str:
    await topup(client, user_id, credits)
    resp = await create_generation(client, user_id)
    assert resp.status_code == 201
    return resp.json()["id"]


async def test_ok_true_marks_done_without_refund(client):
    gen_id = await _pending_generation(client)

    resp = await complete(client, gen_id, ok=True)

    assert resp.status_code == 200
    assert resp.json()["status"] == "done"
    assert (await balance(client, "alice"))["balance"] == 0


async def test_ok_false_marks_failed_and_refunds(client):
    """Сценарий из ТЗ: возврат при ошибке."""
    gen_id = await _pending_generation(client)
    assert (await balance(client, "alice"))["balance"] == 0

    resp = await complete(client, gen_id, ok=False)

    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"
    data = await balance(client, "alice")
    assert data["balance"] == 10
    refund = data["operations"][0]
    assert (refund["kind"], refund["amount"], refund["generation_id"]) == ("refund", 10, gen_id)


@pytest.mark.parametrize("ok, expected_status", [(True, "done"), (False, "failed")])
async def test_repeated_complete_with_same_result_is_noop(client, ok, expected_status):
    """Сценарий из ТЗ: повторный complete, кредиты не возвращаются второй раз."""
    gen_id = await _pending_generation(client)

    first = await complete(client, gen_id, ok=ok)
    before = await balance(client, "alice")
    second = await complete(client, gen_id, ok=ok)
    third = await complete(client, gen_id, ok=ok)
    after = await balance(client, "alice")

    assert first.status_code == second.status_code == third.status_code == 200
    assert second.json()["status"] == third.json()["status"] == expected_status
    assert after == before
    refunds = [op for op in after["operations"] if op["kind"] == "refund"]
    assert len(refunds) == (0 if ok else 1)


@pytest.mark.parametrize("first_ok", [True, False])
async def test_complete_with_different_result_returns_409(client, first_ok):
    gen_id = await _pending_generation(client)
    await complete(client, gen_id, ok=first_ok)
    before = await balance(client, "alice")

    resp = await complete(client, gen_id, ok=not first_ok)

    assert resp.status_code == 409
    assert await balance(client, "alice") == before


async def test_complete_unknown_generation_returns_404(client):
    resp = await complete(client, str(uuid.uuid4()), ok=True)
    assert resp.status_code == 404


async def test_complete_requires_boolean_ok(client):
    gen_id = await _pending_generation(client)
    resp = await client.post(f"/generations/{gen_id}/complete", json={"ok": "yes"})
    assert resp.status_code == 422
