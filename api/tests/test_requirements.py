import base64

import httpx
import pytest

from app.main import app

_TINY_PNG_B64 = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
    )
).decode("ascii")


@pytest.mark.asyncio
async def test_requirement_intake_full_lifecycle() -> None:
    created_id: str | None = None
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            meta_resp = await client.get("/api/requirements/meta")
            assert meta_resp.status_code == 200
            meta_body = meta_resp.json()
            assert len(meta_body["categories"]) == 8
            assert len(meta_body["delivery_channels"]) >= 8

            upload_resp = await client.post(
                "/api/requirements/upload-image",
                json={
                    "filename": "bom_error.png",
                    "content_type": "image/png",
                    "data_base64": f"data:image/png;base64,{_TINY_PNG_B64}",
                },
            )
            assert upload_resp.status_code == 200
            uploaded = upload_resp.json()
            assert uploaded["url"].startswith("/api/requirements/uploads/")

            img_get = await client.get(uploaded["url"])
            assert img_get.status_code == 200

            create_resp = await client.post(
                "/api/requirements",
                json={
                    "title": "[自测] 储能消防 BOM 物料变更自动提醒采购",
                    "category": "bom_design",
                    "business_scenario": "工程变更后采购仍按旧 BOM 下单导致呆滞料",
                    "expected_outcome": "BOM 变更后 5 分钟内推送钉钉预警并在门禁看板标红",
                    "frequency": "weekly",
                    "priority": "P1",
                    "department_name": "工程技术中心",
                    "source_route": "/purchase/bom-gate",
                    "attachments": [uploaded],
                },
            )
            assert create_resp.status_code == 200
            item = create_resp.json()["data"]
            created_id = item["id"]
            assert item["is_read"] is False
            assert item["is_completed"] is False
            assert item["department_name"] == "工程技术中心"
            assert item["source_route"] == "/purchase/bom-gate"
            assert len(item["attachments"]) == 1

            read_resp = await client.post(
                f"/api/requirements/{created_id}/read",
                json={"is_read": True},
            )
            assert read_resp.status_code == 200
            assert read_resp.json()["data"]["is_read"] is True

            triage_resp = await client.patch(
                f"/api/requirements/{created_id}/triage",
                json={
                    "status": "completed",
                    "is_completed": True,
                    "refined_title": "ECN 变更联动 BOM 门禁与采购钉钉预警",
                    "refined_plan": "在 BOM 校验门禁增加版本比对，变更时自动推送采购负责人",
                    "owner_name": "赵银宏",
                    "delivery_channel": "bom_gate",
                    "delivery_route": "/purchase/bom-gate",
                    "target_release": "2026-W52",
                    "completion_note": "已在采购域 BOM 门禁上线，可直接点击入口使用",
                },
            )
            assert triage_resp.status_code == 200
            triaged = triage_resp.json()["data"]
            assert triaged["is_completed"] is True
            assert triaged["delivery_channel"] == "bom_gate"
            assert triaged["delivery_route"] == "/purchase/bom-gate"

            list_resp = await client.get(
                "/api/requirements",
                params={"department_name": "工程技术中心", "is_completed": "true"},
            )
            assert list_resp.status_code == 200
            list_body = list_resp.json()
            assert any(r["id"] == created_id for r in list_body["data"])
    finally:
        if created_id:
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                await client.delete(f"/api/requirements/{created_id}")
