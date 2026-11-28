# -*- coding: utf-8 -*-
"""骨签 quant-12-日结同事务。

失败测乙（仿真服务 + 校验侧假绿）：
校验若把“票头/日结行已写、仓位快照缺失、仓位未同票结平”的半态误标成全日结，
就会出现第二支假绿。本测试断言：
1. 券一致性校验对半态票必须判失败并给出中文“半结转”原因；
2. 仿真服务联查账仓两册时，事故仓位不得报“已结平/全日结”，须显形半结转；
3. 反向护栏：同票四件套完整时必须判通过，防止校验写歪连真绿一起打红。
在写口与校验改造前，本测试应当为红。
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
    from app.config import Config
    from app.db import connect
    from services import 夹具 as fix_svc

    loaded = fix_svc.load_incident_fixture(Config.database(), "half_carryover_incident.json")
    assert loaded.get("ok") is True
    return connect(Config.database())


async def test_b1_validator_rejects_half_voucher(client):
    """半态票不得被校验误标为全日结。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 校验 as val_svc

        if not hasattr(val_svc, "validate_carry_voucher"):
            pytest.fail("校验服务缺少 validate_carry_voucher，无法识别半结转")
        verdict = val_svc.validate_carry_voucher(conn, VOUCHER)
        assert verdict.get("ok") is False, "半结转票必须判失败"
        assert verdict.get("结转状态") == "半结转"
        assert "半结转" in verdict.get("原因", "")
    finally:
        conn.close()


async def test_b2_sim_book_flags_half_position(client):
    """仿真侧联查账仓：事故仓位不得报已结平，须中文显形半结转。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 仿真 as sim_svc

        if not hasattr(sim_svc, "list_carry_consistency"):
            pytest.fail("仿真服务缺少 list_carry_consistency，账仓无法同票联查")
        rows = sim_svc.list_carry_consistency(conn)
        hit = next(r for r in rows if r.get("结转票号") == VOUCHER)
        assert hit["结转状态"] == "半结转"
        assert hit["账实一致"] is False
        assert "半结转" in hit["状态文案"]
    finally:
        conn.close()


async def test_b3_full_voucher_passes_validator(client):
    """反向护栏：同票四件套（票头/日结行/仓位快照/汇总）完整必须判通过。"""
    await _login(client)
    conn = await _seed_incident()
    try:
        from services import 盈亏 as pnl_svc
        from services import 校验 as val_svc

        result = pnl_svc.generate_daily_settlement(conn, "2024-03-30")
        assert result.get("ok") is True
        full_voucher = result["结转票号"]
        verdict = val_svc.validate_carry_voucher(conn, full_voucher)
        assert verdict.get("ok") is True, "完整同票结转不得被误判为半结转"
        assert verdict.get("结转状态") == "全日结"
    finally:
        conn.close()


async def test_b4_no_half_state_hidden_as_green_over_api(client):
    """接口层联查不得把半态藏成绿：仿真一致性接口须能看到半结转。"""
    await _login(client)
    conn = await _seed_incident()
    conn.close()

    resp = await client.get("/api/sim/carry-consistency")
    assert resp.status_code == 200
    items = (await resp.get_json()).get("items") or []
    hit = next(r for r in items if r.get("结转票号") == VOUCHER)
    assert hit["结转状态"] == "半结转"
    assert hit["账实一致"] is False
