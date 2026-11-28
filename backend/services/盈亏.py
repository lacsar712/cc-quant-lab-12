"""盈亏日结生成（收盘结转与仿真仓位同事务，同票双轨）。"""
from __future__ import annotations

import random
from datetime import date, datetime

from app.db import rows_to_list

from services import 仿真 as sim_svc


class SettlementConflict(Exception):
    """同日已有结转票（含半结转事故票），拒绝回刷。"""


def _ticket() -> str:
    return "JZ" + datetime.now().strftime("%Y%m%d%H%M%S") + str(random.randint(10000, 99999))


def _begin_write(conn) -> bool:
    """获取写锁；若调用方已在事务中则复用，不自起嵌套事务。"""
    if conn.in_transaction:
        return False
    conn.execute("BEGIN IMMEDIATE")
    return True


def list_daily_pnl(conn, limit: int = 60) -> list[dict]:
    cur = conn.execute(
        """SELECT id, 交易日, 实现盈亏, 浮动盈亏, 手续费合计, 净盈亏, 收盘权益,
                  结转票号, 结转状态, 生成时刻,
                  CASE 结转状态 WHEN '半结转' THEN '半结转·账仓分叉' ELSE '全日结·账仓同票' END AS 状态文案
           FROM 盈亏日结 ORDER BY 交易日 DESC LIMIT ?""",
        (limit,),
    )
    return rows_to_list(cur)


def list_completed_settlements(conn) -> list[dict]:
    """现行日结读口：只读同事务结平集（全日结），半结转沉归档不混入。"""
    cur = conn.execute(
        """SELECT id, 交易日, 实现盈亏, 浮动盈亏, 手续费合计, 净盈亏, 收盘权益,
                  结转票号, 结转状态, 生成时刻
           FROM 盈亏日结 WHERE 结转状态='全日结' ORDER BY 交易日 DESC"""
    )
    return rows_to_list(cur)


def get_settlement_detail(conn, trade_day: str) -> dict | None:
    row = conn.execute(
        """SELECT d.*,
                  CASE d.结转状态 WHEN '半结转' THEN '半结转·账仓分叉' ELSE '全日结·账仓同票' END AS 状态文案
           FROM 盈亏日结 d WHERE d.交易日=?""",
        (trade_day,),
    ).fetchone()
    if row is None:
        return None
    detail = {k: row[k] for k in row.keys()}
    if row["结转票号"]:
        detail["仓位快照"] = rows_to_list(
            conn.execute(
                """SELECT 品种_id, 方向, 手数, 开仓价, 结平价, 实现盈亏, 手续费
                   FROM 结转仓位快照 WHERE 票号=? ORDER BY id""",
                (row["结转票号"],),
            )
        )
        voucher = conn.execute(
            "SELECT * FROM 结转凭证 WHERE 票号=?", (row["结转票号"],)
        ).fetchone()
        if voucher:
            detail["凭证"] = {k: voucher[k] for k in voucher.keys()}
    return detail


def generate_daily_settlement(
    conn, trade_day: str | None = None, force_fail: bool = False
) -> dict:
    """收盘结转：凭证、仓位快照、仓位结平、日结行、汇总同票单事务提交。

    - 同日已有任意结转票（含半结转）一律拒回刷，抛 SettlementConflict；
    - 任一写入失败整票回滚，不留票头/快照/日结残片；
    - 不做异步补账，半结转只由事故复盘显式造数并沉归档。
    """
    day = trade_day or date.today().isoformat()
    owns_tx = _begin_write(conn)
    try:
        existing = conn.execute(
            "SELECT 结转状态, 结转票号 FROM 盈亏日结 WHERE 交易日=?", (day,)
        ).fetchone()
        if existing:
            raise SettlementConflict(
                f"交易日 {day} 已存在{existing['结转状态']}结转票 {existing['结转票号']}，"
                "拒绝回刷，请先归档事故票"
            )

        ticket = _ticket()
        # 先立票头，仓位快照外键才有票可依；日结行 id 落库后回填
        conn.execute(
            """INSERT INTO 结转凭证 (票号, 交易日, 结转状态, 日结行_id, 汇总_id, 快照数, 失败原因)
               VALUES (?, ?, '全日结', NULL, NULL, 0, NULL)""",
            (ticket, day),
        )
        # 仓位侧：同事务结平并写快照（账仓同票）
        carry = sim_svc.close_positions_for_settlement(conn, ticket, day)
        realized = carry["实现盈亏"]

        floating = conn.execute(
            "SELECT COALESCE(SUM(浮盈),0) s FROM 仿真仓位 WHERE 状态='持仓'"
        ).fetchone()["s"]
        fees = conn.execute(
            """SELECT COALESCE(SUM(手续费),0) s FROM 仿真成交
               WHERE date(成交时间)=date(?)""",
            (day,),
        ).fetchone()["s"]
        # 结转平仓手续费一并计入当日
        fees = round(fees + carry["手续费"], 2)
        net = round(realized + floating - fees, 2)
        last_eq = conn.execute(
            """SELECT 收盘权益 FROM 盈亏日结
               WHERE 结转状态='全日结' ORDER BY 交易日 DESC LIMIT 1"""
        ).fetchone()
        base = float(last_eq["收盘权益"]) if last_eq else 1_000_000.0
        close_eq = round(base + net, 2)

        conn.execute(
            """INSERT INTO 盈亏日结
               (交易日, 实现盈亏, 浮动盈亏, 手续费合计, 净盈亏, 收盘权益, 结转票号, 结转状态)
               VALUES (?,?,?,?,?,?,?,'全日结')""",
            (day, realized, floating, fees, net, close_eq, ticket),
        )
        daily_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "UPDATE 结转凭证 SET 日结行_id=?, 汇总_id=?, 快照数=? WHERE 票号=?",
            (daily_id, daily_id, carry["平仓数"], ticket),
        )

        if force_fail:
            # 故障注入：验证整票回滚不留残片
            raise RuntimeError("force_fail 注入：模拟结转写入中途失败")

        if owns_tx:
            conn.commit()
        row = conn.execute("SELECT * FROM 盈亏日结 WHERE 交易日=?", (day,)).fetchone()
        result = {k: row[k] for k in row.keys()}
        result["ok"] = True
        result["状态文案"] = "全日结·账仓同票"
        result["平仓数"] = carry["平仓数"]
        return result
    except Exception:
        if owns_tx:
            conn.rollback()
        raise


def pnl_overview(conn) -> dict:
    latest = conn.execute(
        """SELECT * FROM 盈亏日结 WHERE 结转状态='全日结'
           ORDER BY 交易日 DESC LIMIT 1"""
    ).fetchone()
    week = conn.execute(
        """SELECT COALESCE(SUM(净盈亏),0) s FROM 盈亏日结
           WHERE 交易日 >= date('now', '-7 day') AND 结转状态='全日结'"""
    ).fetchone()["s"]
    half_count = conn.execute(
        "SELECT COUNT(*) c FROM 盈亏日结 WHERE 结转状态='半结转'"
    ).fetchone()["c"]
    if not latest:
        return {
            "today_net": 0,
            "week_net": week,
            "equity": 1_000_000,
            "结转状态": None,
            "半结转数": half_count,
        }
    return {
        "today_net": latest["净盈亏"],
        "week_net": week,
        "equity": latest["收盘权益"],
        "trade_day": latest["交易日"],
        "结转状态": latest["结转状态"],
        "结转票号": latest["结转票号"],
        "半结转数": half_count,
    }
