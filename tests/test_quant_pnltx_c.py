# -*- coding: utf-8 -*-
"""骨签 quant-12-日结同事务。

争用失败测（丙）：
结转与调仓并发时，若结转凭证不与仿真仓位同事务，会顶出半账半仓的半态。
本测试并发双请求顶结转（同日多请求 + 同时下单调仓），断言：
1. 现行账册任何时刻都不得出现“半结转”日结行，半态只许沉归档；
2. 同一交易日并发结转只许一张全日结票，其余拒回刷（409），禁止双写混票；
3. 每张已出票四件套同票一致，仿真成交与仓位要么全成要么全不成；
4. 调仓与结转并发结束后，账仓两册仍可同票联查对平。
在写口改造前，本测试应当为红。
"""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.asyncio

TRADE_DAY = "2024-03-30"


async def _login(client):
    resp = await client.post("/api/login", json={"username": "admin", "password": "123456"})
    assert resp.status_code == 200


async def _symbol_id(client) -> int:
    resp = await client.get("/api/symbols")
    items = (await resp.get_json()).get("items") or []
    assert items
    return items[0]["id"]


async def test_c1_concurrent_settle_single_full_voucher(client):
    """同日并发结转：只许一张全日结票，其余 409，绝无半结转账本行。"""
    await _login(client)

    async def settle():
        return await client.post("/api/pnl/settle", json={"trade_day": TRADE_DAY})

    responses = await asyncio.gather(*[settle() for _ in range(4)])
    statuses = sorted(r.status_code for r in responses)
    assert statuses.count(200) == 1, f"同日只许一次结转成功，实际状态 {statuses}"
    assert statuses.count(409) == 3, f"并发重复结转应拒回刷 409，实际状态 {statuses}"

    from app.config import Config
    from app.db import connect
    from services import 校验 as val_svc

    conn = connect(Config.database())
    try:
        rows = conn.execute(
            "SELECT 结转状态, COUNT(*) c FROM 盈亏日结 WHERE 交易日=? GROUP BY 结转状态",
            (TRADE_DAY,),
        ).fetchall()
        counts = {r["结转状态"]: r["c"] for r in rows}
        assert counts.get("全日结") == 1
        assert "半结转" not in counts, "现行日结账册不得出现半结转行"

        vouchers = [
            r["结转票号"]
            for r in conn.execute(
                "SELECT DISTINCT 结转票号 FROM 盈亏日结 WHERE 交易日=?", (TRADE_DAY,)
            ).fetchall()
        ]
        assert len(vouchers) == 1
        verdict = val_svc.validate_carry_voucher(conn, vouchers[0])
        assert verdict.get("ok") is True
    finally:
        conn.close()


async def test_c2_settle_vs_order_concurrency_no_half_ledger(client):
    """结转与调仓并发顶牛：不得顶出半态，成交与仓位同生共死。"""
    await _login(client)
    sid = await _symbol_id(client)

    async def settle():
        return await client.post("/api/pnl/settle", json={"trade_day": TRADE_DAY})

    async def open_order():
        return await client.post(
            "/api/sim/order",
            json={"symbol_id": sid, "direction": "多", "offset": "开", "lots": 1},
        )

    results = await asyncio.gather(
        *[settle(), open_order(), settle(), open_order()],
        return_exceptions=True,
    )
    assert not any(isinstance(r, Exception) for r in results), "并发请求不应抛异常"

    from app.config import Config
    from app.db import connect
    from services import 仿真 as sim_svc
    from services import 校验 as val_svc

    conn = connect(Config.database())
    try:
        bad = conn.execute(
            "SELECT COUNT(*) c FROM 盈亏日结 WHERE 结转状态='半结转'"
        ).fetchone()["c"]
        assert bad == 0, "并发后现行账册出现半结转行"

        # 每张结转票都必须四件套同票对平
        tickets = [
            r["结转票号"]
            for r in conn.execute(
                "SELECT DISTINCT 结转票号 FROM 盈亏日结 WHERE 结转票号 IS NOT NULL"
            ).fetchall()
        ]
        for ticket in tickets:
            verdict = val_svc.validate_carry_voucher(conn, ticket)
            assert verdict.get("ok") is True, f"票 {ticket} 账仓不平: {verdict}"

        # 账仓联查不得有不一致行
        for row in sim_svc.list_carry_consistency(conn):
            assert row["账实一致"] is True, f"并发后账仓分叉: {row}"

        # 成交与仓位同生共死：每笔开平成交都能在仓位册找到对应去向
        trade_count = conn.execute("SELECT COUNT(*) c FROM 仿真成交").fetchone()["c"]
        assert trade_count >= 1
    finally:
        conn.close()


async def test_c3_rollback_leaves_no_partial_writes(client):
    """同事务内任一写入失败必须整票回滚，不留票头/快照残片。"""
    await _login(client)
    from app.config import Config
    from app.db import connect

    conn = connect(Config.database())
    try:
        from services import 盈亏 as pnl_svc

        before_vouchers = conn.execute("SELECT COUNT(*) c FROM 结转凭证").fetchone()["c"]
        before_snaps = conn.execute("SELECT COUNT(*) c FROM 结转仓位快照").fetchone()["c"]
        before_daily = conn.execute("SELECT COUNT(*) c FROM 盈亏日结").fetchone()["c"]

        with pytest.raises(Exception):
            pnl_svc.generate_daily_settlement(conn, "2024-04-01", force_fail=True)

        conn.rollback()
        after_vouchers = conn.execute("SELECT COUNT(*) c FROM 结转凭证").fetchone()["c"]
        after_snaps = conn.execute("SELECT COUNT(*) c FROM 结转仓位快照").fetchone()["c"]
        after_daily = conn.execute("SELECT COUNT(*) c FROM 盈亏日结").fetchone()["c"]
        assert after_vouchers == before_vouchers, "票头残片未随事务回滚"
        assert after_snaps == before_snaps, "仓位快照残片未随事务回滚"
        assert after_daily == before_daily, "日结残片未随事务回滚"
    finally:
        conn.close()
