"""入参校验与 API 守卫辅助。"""
from __future__ import annotations


def require_fields(body: dict, fields: list[str]) -> tuple[bool, str]:
    for f in fields:
        if f not in body or body[f] in (None, ""):
            return False, f"缺少字段 {f}"
    return True, ""


def positive_int(value, name: str = "值") -> tuple[bool, str, int]:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return False, f"{name}须为整数", 0
    if n <= 0:
        return False, f"{name}须大于零", 0
    return True, "", n


def finite_float(value, name: str = "值") -> tuple[bool, str, float]:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return False, f"{name}须为数字", 0.0
    if x != x:
        return False, f"{name}无效", 0.0
    return True, "", x


def sanitize_direction(raw: str) -> str:
    if raw in ("多", "买", "long", "BUY"):
        return "多"
    if raw in ("空", "卖", "short", "SELL"):
        return "空"
    return "多"


def sanitize_offset(raw: str) -> str:
    if raw in ("开", "open", "OPEN"):
        return "开"
    if raw in ("平", "close", "CLOSE"):
        return "平"
    return "开"


def validate_carry_voucher(conn, ticket: str) -> dict:
    """校验一张结转凭证四件套（票头/日结行/仓位快照/仓位）是否同票对平。

    半态（票头或日结行已写、快照缺失、仓位未同票结平）必须判失败并给中文原因，
    严禁把半结转误标成全日结（第二支假绿护栏）。
    """
    voucher = conn.execute(
        "SELECT * FROM 结转凭证 WHERE 票号=?", (ticket,)
    ).fetchone()
    if voucher is None:
        return {"ok": False, "结转状态": None, "原因": f"结转票 {ticket} 不存在"}

    state = voucher["结转状态"]
    reasons: list[str] = []
    if state == "半结转":
        reasons.append("半结转：票头已写但仓位未同事务结平")

    snap_count = conn.execute(
        "SELECT COUNT(*) c FROM 结转仓位快照 WHERE 票号=?", (ticket,)
    ).fetchone()["c"]
    daily_count = conn.execute(
        "SELECT COUNT(*) c FROM 盈亏日结 WHERE 结转票号=?", (ticket,)
    ).fetchone()["c"]
    pos_count = conn.execute(
        "SELECT COUNT(*) c FROM 仿真仓位 WHERE 结转票号=?", (ticket,)
    ).fetchone()["c"]
    half_pos = conn.execute(
        "SELECT COUNT(*) c FROM 仿真仓位 WHERE 结转票号=? AND 结转状态='半结转'",
        (ticket,),
    ).fetchone()["c"]

    if daily_count != 1:
        reasons.append(f"日结行数={daily_count}，应恰为1")
    if snap_count != pos_count:
        reasons.append(f"仓位快照数{snap_count}与同票仓位数{pos_count}不符")
    if snap_count != voucher["快照数"]:
        reasons.append(
            f"实际快照数{snap_count}与票头声明{voucher['快照数']}不符"
        )
    if half_pos:
        reasons.append(f"存在{half_pos}个半结转仓位未结平")

    ok = state == "全日结" and not reasons
    return {
        "ok": ok,
        "结转票号": ticket,
        "交易日": voucher["交易日"],
        "结转状态": state,
        "快照数": snap_count,
        "同票仓位数": pos_count,
        "日结行数": daily_count,
        "原因": "；".join(reasons) if reasons else "四件套同票对平",
    }