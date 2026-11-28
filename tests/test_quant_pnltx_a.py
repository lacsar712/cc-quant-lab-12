# -*- coding: utf-8 -*-
"""骨签 quant-12-日结同事务。

失败测甲（盈亏服务侧假绿）：
收盘结转若不与仿真仓位同事务，会出现“账上有仓、日结已平”的半结转事故。
本测试用事故夹具造半态，断言盈亏日结读口不得把半结转计入“全日结”集合，
日结列表/详情必须用中文显形“半结转”，且对事故交易日的重复结转必须拒回刷。
在写口改造前，本测试应当为红。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

TRADE_DAY = "2024-03-29"
VOUCHER = "JZ-HALF-20240329"


async def _login(client):
    resp = await client.post("/api/login", json={"username": "admin", "password": "123456"})
    assert resp.status_code == 200


async def _seed_incident():
    """载入半结转事故夹具，返回直连句柄供服务层断言。"""
    from app.config import Config
    from app.db import connect
    from services import 夹具 as fix_svc

    loaded = fix_svc.load_incident_fixture(Config.database(), "half_carryover_incident.json")
    assert loaded.get("ok") is True
    return connect(Config.database())


async def test_a1_half_carry_not_counted_as_complete(client):
    """半结转仍显示日结完成——这支先红（盈亏服务侧假绿）。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 盈亏 as pnl_svc

        completed = pnl_svc.list_completed_settlements(conn)
        days = {row["交易日"] for row in completed}
        assert TRADE_DAY not in days, "半结转交易日不得进入全日结集合"

        overview = pnl_svc.pnl_overview(conn)
        # 半结转日的权益不得冒充最新收盘权益
        assert overview.get("trade_day") != TRADE_DAY or overview.get("结转状态") != "全日结"
    finally:
        conn.close()


async def test_a2_daily_list_and_detail_show_half_label(client):
    """日结列表/详情须中文可见“半结转”并带同事务票号。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 盈亏 as pnl_svc

        rows = pnl_svc.list_daily_pnl(conn)
        hit = next(r for r in rows if r["交易日"] == TRADE_DAY)
        assert hit["结转状态"] == "半结转"
        assert hit["结转票号"] == VOUCHER

        detail = pnl_svc.get_settlement_detail(conn, TRADE_DAY)
        assert detail is not None
        assert detail["结转状态"] == "半结转"
        assert detail["结转票号"] == VOUCHER
    finally:
        conn.close()

    resp = await client.get("/api/pnl/daily")
    payload = await resp.get_json()
    api_hit = next(r for r in payload["items"] if r["交易日"] == TRADE_DAY)
    assert api_hit["结转状态"] == "半结转"
    assert "半结转" in api_hit["状态文案"]


async def test_a3_rejected_repost_on_incident_day(client):
    """事故交易日已有半结转票时，重复结转必须拒回刷，不得静默覆盖。"""
    await _login(client)
    conn = await _seed_incident()
    conn.close()

    resp = await client.post("/api/pnl/settle", json={"trade_day": TRADE_DAY})
    assert resp.status_code == 409, (
        f"半结转交易日重复结转应被拒（409），实际 {resp.status_code}"
    )
    body = await resp.get_json()
    assert body.get("ok") is False
    assert "半结转" in body.get("error", "")


async def test_a4_full_carry_marked_and_half_excluded(client):
    """正常全日结带票号且进完成集合，与半态严格分流，禁止旧新混读。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 盈亏 as pnl_svc

        result = pnl_svc.generate_daily_settlement(conn, "2024-03-30")
        assert result.get("ok") is True
        assert result["结转状态"] == "全日结"
        assert result["结转票号"]
        completed = {r["交易日"] for r in pnl_svc.list_completed_settlements(conn)}
        assert "2024-03-30" in completed
        assert TRADE_DAY not in completed
    finally:
        conn.close()
