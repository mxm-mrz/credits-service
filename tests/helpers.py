import uuid

from httpx import AsyncClient


async def topup(client: AsyncClient, user_id: str, amount: int, payment_id: str | None = None):
    return await client.post(
        "/topup",
        json={"user_id": user_id, "payment_id": payment_id or str(uuid.uuid4()), "amount": amount},
    )


async def create_generation(client: AsyncClient, user_id: str):
    return await client.post("/generations", json={"user_id": user_id})


async def complete(client: AsyncClient, generation_id: str, ok: bool):
    return await client.post(f"/generations/{generation_id}/complete", json={"ok": ok})


async def balance(client: AsyncClient, user_id: str) -> dict:
    resp = await client.get("/balance", params={"user_id": user_id})
    assert resp.status_code == 200
    return resp.json()
