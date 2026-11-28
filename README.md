# 衡尺盘模拟研究台（cc-quant-lab）

离线量化交易研究产品线，不接真实交易所 API。

## 技术栈

- 后端：Quart + Hypercorn（ASGI）
- 前端：`frontend/` 目录 Vue 3 CDN 单页，Hash 路由，视图模块在 `frontend/js/pages/`
- 端口：**8800**
- 登录：**admin** / **123456**（Cookie：`hengchi_session`）

## 主链

1. 装载品种与 K 线样本  
2. 登记策略参数匣  
3. 跑回测批（权益点入库）  
4. 仿真开平仓  
5. 风控尺拦截超额  
6. 盈亏日结  

## 本地运行

```bash
cd backend
pip install -r requirements.txt
hypercorn app.main:app --bind 0.0.0.0:8800
```

浏览器打开 http://127.0.0.1:8800/login

## Docker

```bash
docker compose up --build
```

## 测试

```bash
cd backend
pip install -r requirements.txt
pytest ../tests -q
```

## 日结同事务约束（骨签 quant-12-日结同事务）

收盘结转凭证与仿真仓位捆在同一张票、同一个事务里提交，杜绝“账上有仓、日结已平”的半账半仓。

- **同票双轨**：一张结转凭证（`结转凭证`）为票头，`结转仓位快照`、`仿真仓位` 结平、`盈亏日结` 行、盈亏汇总挂同一 `结转票号`，单连接 `BEGIN IMMEDIATE` 一次提交；任一写入失败整票回滚，不留票头/快照/日结残片，不做异步补账。
- **半结转拒回刷**：同一交易日已有结转票（含半结转事故票）时，`POST /api/pnl/settle` 返回 **409**，禁止静默覆盖。
- **读集合单列、禁止旧新混读**：现行日结只读 `结转状态='全日结'` 的同事务结平集；半结转只作事故态沉归档，列表/详情/总览以中文“半结转·账仓分叉”显形，不计入完成集合与收盘权益。
- **账仓同票联查**：`GET /api/sim/carry-consistency` 逐票核对票头/日结行/仓位快照/仓位四件套，分叉即标“账实一致=false”。
- **事故造数**：`fixtures/half_carryover_incident.json` + `services.夹具.load_incident_fixture` 造半结转复盘数据。
- **红测守门**：`tests/test_quant_pnltx_{a,b,c}.py` 分别覆盖盈亏侧假绿、校验/仿真侧假绿、结转与调仓并发半态，先红后绿。