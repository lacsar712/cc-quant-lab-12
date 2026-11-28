"""夹具 JSON 读取与导入辅助。"""
from __future__ import annotations

import json
from pathlib import Path

from app.config import Config


def list_fixtures() -> list[dict]:
    folder = Config.fixtures_dir()
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob("*.json")):
        out.append({"name": p.name, "bytes": p.stat().st_size})
    return out


def read_fixture(name: str) -> dict:
    path = Config.fixtures_dir() / name
    if not path.is_file() or ".." in name:
        return {"ok": False, "error": "文件不存在"}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"ok": True, "name": name, "data": data}


def load_incident_fixture(db_path: str, name: str) -> dict:
    """载入半结转事故夹具，按事故态写库（仅供测试/复盘造事故）。

    事故态语义：结转票头与盈亏日结行已写并标“半结转”，但仿真仓位未同票
    结平、结转仓位快照缺失，形成“账上有仓、日结已平”的半账半仓。
    """
    from app.db import get_db

    payload = read_fixture(name)
    if not payload.get("ok"):
        return payload
    data = payload["data"]
    voucher = data["voucher"]
    daily = data["daily_pnl"]

    with get_db(db_path) as conn:
        conn.execute(
            """INSERT INTO 盈亏日结
               (交易日, 实现盈亏, 浮动盈亏, 手续费合计, 净盈亏, 收盘权益, 结转票号, 结转状态)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                daily["交易日"],
                daily["实现盈亏"],
                daily["浮动盈亏"],
                daily["手续费合计"],
                daily["净盈亏"],
                daily["收盘权益"],
                daily["结转票号"],
                daily["结转状态"],
            ),
        )
        daily_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO 结转凭证 (票号, 交易日, 结转状态, 快照数, 日结行_id, 失败原因)
               VALUES (?,?,?,?,?,?)""",
            (
                voucher["票号"],
                voucher["交易日"],
                voucher["结转状态"],
                voucher.get("仓位快照数", 0),
                daily_id,
                voucher.get("失败原因", ""),
            ),
        )
        for pos in data.get("positions", []):
            conn.execute(
                """INSERT INTO 仿真仓位 (品种_id, 方向, 手数, 开仓价, 浮盈, 状态, 开仓时间)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    pos["品种_id"],
                    pos["方向"],
                    pos["手数"],
                    pos["开仓价"],
                    pos["浮盈"],
                    pos["状态"],
                    pos["开仓时间"],
                ),
            )
        # carry_positions 故意为空：事故态没有同票仓位快照
        for snap in data.get("carry_positions", []):
            conn.execute(
                """INSERT INTO 结转仓位快照
                   (票号, 交易日, 仓位_id, 品种_id, 方向, 手数, 开仓价, 结平价, 实现盈亏, 手续费)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    snap["票号"],
                    snap["交易日"],
                    snap.get("仓位_id"),
                    snap["品种_id"],
                    snap["方向"],
                    snap["手数"],
                    snap["开仓价"],
                    snap["结平价"],
                    snap["实现盈亏"],
                    snap["手续费"],
                ),
            )
    return {"ok": True, "name": name, "scenario": data.get("scenario"), "骨签": data.get("骨签")}


def symbol_catalog_fixture() -> dict:
    path = Config.fixtures_dir() / "symbols.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "catalog": "offline-demo",
        "items": [
            {"code": "IF主连", "name": "沪深300股指期货"},
            {"code": "AU主连", "name": "黄金期货"},
        ],
    }