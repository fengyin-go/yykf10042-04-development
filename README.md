# 航标巡检调度中心

接收巡检任务请求，分配可过期的航道巡检租约并核对完成回执与设备状态上报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 航标登记 | `beacon` | 航标 | 航标编号、航标类型、安装位置 |
| 航段划分 | `waterway` | 航段 | 航段名称、起点坐标、终点坐标 |
| 巡检路线 | `route` | 巡检路线 | 路线名称、包含航段、巡检周期 |
| 巡检排期 | `schedule` | 巡检排期 | 计划日期、巡检路线、船员班组 |
| 船员档案 | `crew` | 船员 | 船员姓名、技术等级、证书编号 |
| 巡检报告 | `inspection` | 巡检报告 | 报告日期、巡检路线、巡检结果 |
| 维修记录 | `maintenance` | 维修记录 | 维修日期、维修内容、更换部件 |
| 故障上报 | `fault` | 故障上报 | 故障时间、故障现象、影响范围 |
| 备件管理 | `sparepart` | 备件 | 备件名称、规格型号、现有数量 |
| 气象记录 | `weather` | 气象记录 | 记录日期、风速风向、浪高等级 |
| 船舶轨迹 | `vessel` | 船舶轨迹 | 船舶名称、轨迹时间、途经航段 |
| 航行通告 | `notice` | 航行通告 | 通告编号、发布单位、发布时间 |
| 灯光检测 | `light` | 灯光检测 | 检测日期、光强读数、闪烁频率 |
| 电源状态 | `power` | 电源状态 | 航标编号、电池电压、太阳能板功率 |
| 信号测试 | `signal` | 信号测试 | 测试时间、信号频率、信号强度 |
| 浮标定位 | `position` | 浮标定位 | 浮标编号、当前经度、当前纬度 |
| 塔台巡检 | `tower` | 塔台巡检 | 塔台编号、结构评估、防腐状态 |
| 电池日志 | `battery` | 电池日志 | 电池编号、安装日期、预期寿命 |
| 太阳能板 | `panel` | 太阳能板 | 板体编号、额定功率、清洁日期 |
| 通信检查 | `commcheck` | 通信检查 | 检查时间、通信设备、信号质量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 出航天气核验（巡检排期专项）

巡检排期页（`/schedule`，专用 `frontend/src/views/schedule/ScheduleConsole.vue`）在通用工作台之外，
增加了「能见度门槛 → 出航天气核验 → 排期待办同步 → 放行/暂缓」闭环，以及未出航班组的船位预留与同船位竞争。
领域逻辑集中在 `backend/app/services/departure.py`，由 `ScheduleService` / `WeatherService` 联动调用。

### 判定规则

1. 值班员为某张排期填入**能见度门槛**（米，如 `800`）。
2. 核验只采用 `status=已确认` 且**覆盖排期计划日期与出航时刻**的气象记录；日期严格相等，
   带 `覆盖起/覆盖止`（或 `观测时刻` ±3 小时）的窗口才覆盖该时刻。隔日记录（如次日 500 米）不影响当天排期。
3. 同一排期有多条已确认记录时，采用更正序号最大（即最新更正）的一条；每次重办追加一条核验历史，
   保留 `previous_reading_m`（上一次判断读数）并写明 `adopted_weather_code` / `adopted_correction_no`（本次采用哪条更正）。
4. 读数 **低于门槛** → 结论 `暂缓出航`，尚未出航的排期不得出航；不低于门槛 → `放行` 并签发新的出航回执。
5. 存在覆盖出航时刻的 `草稿/待确认` 更正时 → 结论 `等待气象确认`，并立即把该排期此前所有有效回执置为 `已作废`，
   不允许旧回执仍然有效；更正确认后自动联动重判。
6. 船位预留与天气核验相互独立：先预留船位只表示船位保留、可继续准备；天气暂缓时即使已保留船位也不得出航。
   同一船位已有有效预留时，后申请班登记为 `等待船位` 排队，释放后按队列递补。

### 预置场景（2026-12-02）

| 对象 | 编号 | 关键数据 |
| --- | --- | --- |
| 巡检排期 A07 | `A07`（id=4，待确认） | 2026-12-02 `06:30` 出航，门槛场景值 800 米，船位 `泊位-03` |
| 巡检排期 B02（另一班） | `B02`（id=5，已确认） | 2026-12-02 `09:00` 出航，门槛 800 米，已核验 1400 米放行，同样申请 `泊位-03` |
| 气象原值 | `WEAT-A07-01`（id=4，已确认） | 当日 06:00 观测、窗口 05:00–08:00，能见度 `1200米`，适用 A07 |
| 隔日记录 | `WEAT-A07-02`（id=5，已确认） | 2026-12-03，`500米`，不覆盖 A07 当日 06:30 |
| B02 气象 | `WEAT-B02-01`（id=6，已确认） | 窗口 08:00–10:00，`1400米`，适用 B02 |

场景推进：填 800 门槛核验（1200 放行、回执 `HC-A07-001`）→ 以 600 米更正与排期确认同时提交
（生成 `WEAT-A07-C01` 待确认，结论等待，旧回执作废）→ A07 预留 `泊位-03`（`CW-A07-01`）→
B02 申请同一船位进入排队（`CW-B02-W01`）→ 确认 `WEAT-A07-C01`（600<800，A07 暂缓出航）→
补正 `WEAT-A07-C02`=1000 米并确认（A07 按原排期放行，新回执签发；核验历史保留 600 米暂缓结论可查回）。

### 专用接口

- `GET /api/departure/console`：一次性返回排期（含 `checks/receipts/reservations`）、气象记录与船位看板。
- `GET /api/schedule/{id}/departure`：单排期核验bundle。
- `POST /api/schedule/{id}/threshold`：`{ "threshold": 800 }` 填门槛并核验。
- `POST /api/schedule/{id}/recheck`：重办核验（保留上次读数、追加历史）。
- `POST /api/schedule/{id}/corrections`：`{ "visibility": 600, "confirm": false }` 登记更正；
  `confirm:true` 时直接确认并判定（用于 1000 米补正）。
- `POST /api/schedule/{id}/confirm-with-correction`：`{ "visibility": 600 }` 气象更正与排期确认同时提交。
- `POST /api/schedule/{id}/reservations`：`{ "slot_code": "泊位-03" }` 预留/申请船位（冲突时后申请者排队）。
- `POST /api/reservations/release`：`{ "reservation_id": 1 }` 释放预留并递补排队班。
- `POST /api/departure/rejudge-all`：放行范围（门槛）变更后重判所有已设门槛且未出航的排期。
- 通用动作接口同样支持扩展参数：`POST /api/schedule/{id}/actions` 的 `params` 可传
  `{"action":"设置能见度门槛","params":{"threshold":800}}`、`预留船位`（`params.slot_code`）、`登记出航` 等；
  气象记录执行 `确认气象` 后会自动联动重判受影响排期。

前端 API 封装见 `frontend/src/api/departure.ts`，页面上的关键控件带有稳定 `data-testid`
（如 `threshold-input`、`save-threshold`、`verdict-text`、`confirm-with-correction`、
`reserve-slot-A07`、`reserve-slot-B02`、`confirm-weather-{weatherId}`、`view-600-conclusion`、
`check-item-{n}`、`boat-slots`、`weather-coverage`、`rejudge-all`）。

