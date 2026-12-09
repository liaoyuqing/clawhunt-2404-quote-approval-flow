# Sales Quote Approval API (ClawHunt S3-SALES-029)

报价审批流转接口：提交、同意、驳回、撤回，外加 24h/48h 超时提醒与升级。
FastAPI + SQLAlchemy 2 + Alembic，跑在 PostgreSQL 16 上；策略可热改（审批路由存在表里），
步骤表由数据库触发器强制 append-only。

| 项目 | 值 |
| --- | --- |
| 工单 | S3-SALES-029 / api / hard |
| Python | 3.11+（实测 3.11.9） |
| 数据库 | PostgreSQL 16（实测 16.16，pgvector 0.8.7 可用） |
| 迁移 | Alembic，revision `0001` |
| 依赖 | FastAPI / SQLAlchemy 2 / Alembic / psycopg 3 / Pydantic 2（无境外第三方 SDK） |
| 测试 | 80 passed（真实 PG16；其中 12 条为不依赖数据库的离线判定用例，2 条为身份来自数据的集成用例） |

## 1. 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/sales/quotes/{quote_id}/submit` | 提交报价，按 tier + 折扣路由；201 |
| GET | `/api/sales/approvals?tab=todo\|mine\|done` | 待办 / 我提交的 / 我已处理，分页 |
| GET | `/api/sales/approvals/{id}` | 审批详情（含全部步骤与报价摘要） |
| POST | `/api/sales/approvals/{id}/approve` | 同意当前步骤，comment 可选 |
| POST | `/api/sales/approvals/{id}/reject` | 驳回，comment 去空白后必须 >= 10 字 |
| POST | `/api/sales/approvals/{id}/withdraw` | 撤回，仅提交人、仅 pending |
| GET | `/healthz` | 存活探针 |

OpenAPI：`docs/openapi.json`（由 `python scripts/dump_openapi.py` 生成），运行期 `/docs` 可看。

## 2. 目录结构

```
app/
  api/deps.py              Trusted-gateway 身份解析、依赖注入
  api/sales_approvals.py   6 个 HTTP 端点
  core/config.py           环境变量配置（无内嵌密钥）
  core/clock.py            Clock 协议 + SystemClock / FrozenClock
  core/db.py               引擎与会话，schema 可切换（测试用）
  core/errors.py           统一错误信封 {detail: {code, message, ...}}
  iam/directory.py         S2-IAM 接缝：DirectoryProtocol(resolve/get_roles/get_site_manager)
                           + InMemory 桩 + Http 桩（未联调）；core/iam.py 为兼容别名
  core/notify.py           通知接缝：InMemory / Http（stdlib urllib）
  models/                  sales_quotes, approvals, steps, routes, outbox
  schemas/approval.py      请求/响应模型
  services/snapshot.py     calc_snapshot + SHA-256
  services/routing.py      按 tier + 折扣解析路由，超出权限 422
  services/approvals.py    submit / approve / reject / withdraw / tabs
  services/timeout_policy.py 24h/48h 判定纯函数（不碰 DB/时钟/网络）
  services/reminders.py    取数 + 发送 + 写 marker，幂等扫描
  services/outbox.py       quote.approved 事件（与审批同事务）
  jobs/timeout_reminders.py 定时任务入口（--once / --interval）
alembic/versions/0001_sales_quote_approvals.py
tests/                     80 个测试（66 条 PG16 + 12 条纯离线 + 2 条身份数据），按 AC 分文件
evidence/                  实测日志（pytest、迁移、PG 版本）
docs/checks/               OpenAPI 导出日志、库结构实测
```

## 3. 安装

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\\Scripts\\activate
pip install -r requirements-dev.txt
```

## 4. 配置（只从环境变量读，仓库里没有任何凭据）

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `DATABASE_URL` | 是 | — | `postgresql+psycopg://user:pass@host:5432/db` |
| `APP_ENV` | 否 | `dev` | `prod` 时启用真实 IAM 客户端 |
| `APPROVAL_VALID_DAYS` | 否 | `15` | 通过后报价有效期天数 |
| `REMIND_AFTER_HOURS` | 否 | `24` | 首次提醒阈值 |
| `ESCALATE_AFTER_HOURS` | 否 | `48` | 升级通知阈值 |
| `NOTIFY_BASE_URL` | 否 | 空 | 空则用内存通知器；非空 POST `{base}/notifications` |
| `APP_SCHEMA` | 否 | 空 | 迁移目标 schema（多项目共库时必填） |
| `TEST_DATABASE_URL` | 测试用 | — | 没有它 DB 用例在 `engine` fixture 明确失败；离线用例无需它 |
| `TEST_DB_SCHEMA` | 测试用 | `pid2404_test` | 每次会话 DROP/CREATE 后迁移 |

## 5. 数据库与迁移

```bash
export PGUSER=sales PGPASSWORD=...      # 仅本机 shell，勿写进仓库
export PGPORT=5432 PGDATABASE=sales_approval   # PGHOST 由部署环境给出
docker compose up -d db
export DATABASE_URL=postgresql+psycopg:///sales_approval   # 主机经 PGHOST 交给 libpq
python -m alembic upgrade head
```

连接串刻意不带用户名/口令（凭据只经 `PG*` 环境变量交给 libpq），仓库里因此没有任何内联凭据的 URL；
`DATABASE_URL` 只描述协议、主机、端口与库名。

迁移会建 5 张表、种子 6 条路由、装 1 个 append-only 触发器；可 `downgrade base` 完整回滚。
实测：`evidence/migrate-up-1.log`、`evidence/migrate-down.log`、`evidence/migrate-up-2.log`、
`docs/checks/pg16-schema.log`（服务器 PostgreSQL 16.16、表/索引/触发器/路由清单）。

## 6. 启动

```bash
export DATABASE_URL=...
uvicorn app.asgi:app --host 0.0.0.0 --port 8124
curl -s http://0.0.0.0:8124/healthz            # {"status":"ok","version":"1.0.0"}
```

超时任务（cron / 任务计划程序，每 5 分钟）：

```bash
python -m app.jobs.timeout_reminders --once    # 打印本次扫描统计后退出
python -m app.jobs.timeout_reminders --interval 300
```

## 7. 测试（真实 PostgreSQL 16）

```bash
export TEST_DATABASE_URL=postgresql+psycopg://...   # 指向 PG16 库
pytest -q                                           # 80 passed in 100.47s
```

AC5 的判定规则（24h 提醒 / 48h 升级）单独抽成纯函数，不接数据库即可复现：

```bash
python -m pytest tests/test_timeout_policy_offline.py -q   # 12 passed in 0.14s（无需 TEST_DATABASE_URL）
python evidence/offline_standalone.py                      # 12 assertions passed（单文件、无任何依赖）
```

`app/services/timeout_policy.py::due_decisions` 的入参是 `now` + 当前步骤快照（pending_since /
reminded_at / escalated_at），出参是要发的通知列表；job 只负责取数与写回 marker。
`pytest.ini` 用 `testpaths = tests` 限定收集范围。

测试不使用 SQLite：迁移、部分唯一索引、PL/pgSQL append-only 触发器本身就是被测对象。
每个会话在 `TEST_DB_SCHEMA` 指定的 schema 内 DROP/CREATE + `alembic upgrade head`，不碰其他数据。

| AC | 测试文件 | 命令 | 实测 | 证据 |
| --- | --- | --- | --- | --- |
| AC1 非当前步骤审批人 403 | `tests/test_approval_rbac.py` | `pytest tests/test_approval_rbac.py -q` | 6 passed in 12.55s | `evidence/ac1.log` |
| AC2 提交后改单 409 | `tests/test_snapshot_guard.py` | `pytest tests/test_snapshot_guard.py -q` | 6 passed in 12.88s | `evidence/ac2.log` |
| AC3 两级审批 | `tests/test_two_level.py` | `pytest tests/test_two_level.py -q` | 4 passed in 12.13s | `evidence/ac3.log` |
| AC4 驳回理由 < 10 字 422 | `tests/test_reject_reason.py` | `pytest tests/test_reject_reason.py -q` | 8 passed in 17.42s | `evidence/ac4.log` |
| AC5 48h 升级会所负责人（PG16 集成） | `tests/test_timeout_escalation.py` | `pytest tests/test_timeout_escalation.py -q` | 9 passed in 16.39s | `evidence/ac5.log` |
| AC5 判定逻辑（纯离线） | `tests/test_timeout_policy_offline.py` | `pytest tests/test_timeout_policy_offline.py -q` | 12 passed in 0.14s | `evidence/offline-timeout.log` |
| 身份来自数据（AC1/AC3） | `tests/test_identity_from_data.py` | `pytest tests/test_identity_from_data.py -q` | 2 passed in 7.78s | `evidence/identity-from-data.log` |
| 全量 | `tests/` | `pytest -q` | 80 passed in 100.47s | `evidence/pytest-full.log`（逐条清单：`pytest-full-verbose.log`，98.05s） |

AC5 的边界断言（`test_boundary_is_inclusive`）：47h59m 只有 24h 提醒、没有升级；
48h 整点产生 1 条升级通知，`target_role == "site_manager"`；再扫一次计数不变。

## 8. 数据模型

| 表 | 关键列 |
| --- | --- |
| `sales_quote_approvals` | `quote_id`, `revision`, `tier`, `status`(pending/approved/rejected/withdrawn), `submitted_by`, `submitted_at`, `snapshot_hash`, `valid_until`；`UNIQUE(quote_id, revision)`，部分唯一索引保证同单只有 1 条 pending |
| `sales_quote_approval_steps` | `approval_id`, `step_no`, `approver_id`, `approver_role`, `action`(pending/approved/rejected/skipped), `comment`, `acted_at`, `client_ip`, `pending_since`, `reminded_at`, `escalated_at`；`UNIQUE(approval_id, step_no)` |
| `sales_approval_routes` | `tier`, `step_no`, `approver_role`, `max_discount_bps`, `auto_approve`：改流程不改代码 |
| `sales_outbox` | `event_type`, `aggregate_id`, `payload`(jsonb), `published_at`：与审批同事务写入 |
| `sales_quotes` | 本工单引用到的报价投影（金额、折扣、租期、有效期）；上游报价工单的对接点 |

业务表统一 `id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删）。金额一律以分计。

## 9. 关键规则与判定顺序

**提交**：报价 404 → 已有 pending 审批 409 `APPROVAL_IN_PROGRESS` → tier 无路由 422 `UNKNOWN_TIER`
→ 折扣超权限 422 `OUT_OF_AUTHORITY`（带 `max_discount_bps` / `actual_discount_bps`）
→ `tier=rep` 且未超 10% 则立即通过并写一条 `action=approved, comment=顾问权限内` 的步骤
→ 否则按路由建 N 条 pending 步骤。手工折扣 `manual_discount_bps` 优先于标价折扣。

**同意 / 驳回**：404 → 非 pending 409 `APPROVAL_CLOSED` → 非当前步骤审批人 403 `NOT_CURRENT_APPROVER`
（带 `current_step_no`、`expected_approver_id`）→ 快照不一致 409 `QUOTE_CHANGED_SINCE_SUBMIT`
（带 `expected` / `actual` 两个 sha256）→ 驳回理由去空白后 < 10 字 422 `REJECT_REASON_TOO_SHORT`
（带 `min_length` / `actual_length`）→ 落库。顺序是契约的一部分，测试逐条钉住。

**撤回**：仅提交人（403 `NOT_SUBMITTER`）、仅 pending（409），故意不做快照校验——提交人有权收回自己已知过期的单。

**通过**：最后一步通过时审批与报价同时置 `approved`，`valid_until = now + APPROVAL_VALID_DAYS`，
并在同一事务写一条 `quote.approved` outbox 事件（payload 含 quote_id、tier、approved_at、valid_until）。

## 10. 快照防篡改（AC2）

`calc_snapshot(quote)` 只取会改变价格的业务字段：`unit_id, seat_count, lease_months,
list_amount_cents, discount_bps, manual_discount_bps, free_rent_days, total_cents`；
`json.dumps(sort_keys=True, separators=(",", ":"))` 后 SHA-256。
**故意排除 `updated_at` / `status` / `valid_until`**：否则任何无关写入（比如别的工单刷新时间戳）都会把审批打成 409。
反向断言见 `test_unrelated_update_does_not_break_the_approval`（只改 `updated_at` 仍必须 200）。

## 11. 步骤 append-only

PL/pgSQL 触发器 `trg_sales_approval_steps_append_only`（`BEFORE UPDATE OR DELETE`）：
禁止 DELETE；禁止改 `step_no` / `approver_id` / `approver_role` / `created_at`；
已结算行（action 非 pending）禁止改 `action` / `comment` / `acted_at`；
只允许维护 pending 行的计时标记，并强制刷新 `updated_at`。
`tests/test_append_only.py` 直接发 SQL 验证这 5 种情形。

## 12. 超时提醒（AC5）

`scan_reminders` 只看 pending 审批的**当前步骤**，计时基准是 `pending_since`（不是提交时间）：
上一级批完后下一级的计时从交接时刻重新开始，第二级审批人不会替第一级背锅。

- `>= 24h`：给当前审批人发提醒，写 `reminded_at`；
- `>= 48h`：额外给 `site_manager` 发升级通知，写 `escalated_at`；
- 两个标记与通知同事务落库，重复扫描不会重复通知；若首次扫描就 >= 48h，会同时补发提醒与升级。

`Clock` 协议让测试用 `FrozenClock` 精确卡在 47h59m / 48h00m，不 sleep。

判定规则本身在 `app/services/timeout_policy.py::due_decisions`：入参 `now` + 步骤快照
（`pending_since` / `reminded_at` / `escalated_at`），出参通知列表，纯函数、不碰 DB/时钟/网络，
`tests/test_timeout_policy_offline.py` 12 条用例离线复现全部边界（含跨天、逐步骤独立计时、
重复扫描不重复通知）。`scan_reminders` 只做取数、调用该函数、发送并回写 marker。
`evidence/offline_standalone.py` 是同一策略的零依赖单文件复现：`python evidence/offline_standalone.py`
输出 `12 assertions passed`（不 import app、不需要 pytest 与数据库），供评审直接复跑。

## 13. 对外对接点

1. **S2-IAM**：`app/iam/directory.py` 的 `DirectoryProtocol`，只有三个方法：
   `resolve(org_id, site_id, role) -> user_id`（谁持有该角色）、`get_roles(user_id) -> tuple[str,...]`
   （此人可签哪些角色）、`get_site_manager(site_id) -> user_id | None`（48h 升级收件人）。
   本工单用 `InMemoryDirectory` 桩（显式绑定，身份只来自数据）；生产换成 `HttpIamDirectory`：
   `GET {IAM_BASE}/internal/users/{user_id}/roles` → `{"user_id":"...","roles":["sales_manager"]}`；
   `GET {IAM_BASE}/internal/sites/{site_id}/manager` → `{"site_id":"...","manager_user_id":"..."}`。
   `tests/test_identity_from_data.py` 从 `sales_approval_steps.approver_id` + `approver_role` 读回数据，
   证明 403 的 `expected_approver_id` 与 site_manager 二级审批都跟着库里的行走，不认 `X-User-Role`。
2. **通知网关**：`Notifier.send(Notification)`。`NOTIFY_BASE_URL` 为空时用内存实现（测试断言 `notifier.calls`）；
   设置后走 `POST {base}/notifications`，payload 见 `Notification.as_payload()`。
3. **上游报价工单**：本仓库的 `sales_quotes` 是审批所需的最小投影；真实系统里由报价服务写入，
   审批侧只读并计算快照。字段清单见 `app/models/quote.py`。
4. **下游订阅方**：`sales_outbox` 里 `quote.approved` 事件由独立发布器消费（本工单不实现发布器，只保证与审批同事务写入）。
5. **身份**：网关已鉴权，向本服务传 `X-User-Id`、`X-Org-Id`、`X-Site-Id`、`X-User-Role`；
   缺失即 401 `UNAUTHENTICATED`。本服务不自己解析 token。

## 14. 证据索引

| 文件 | 内容 |
| --- | --- |
| `evidence/pytest-full.log` | 全量 80 passed，EXIT 0 |
| `evidence/pytest-full-verbose.log` | 同上，`-v` 逐条测试名 |
| `evidence/ac1.log` … `evidence/ac5.log` | 逐条 AC 的独立测试输出（PG16） |
| `evidence/offline-timeout.log` | AC5 判定纯离线：12 passed，EXIT 0，未设 TEST_DATABASE_URL |
| `evidence/offline-standalone.log` | `python evidence/offline_standalone.py`：12 assertions passed，EXIT 0 |
| `evidence/identity-from-data.log` | 身份来自数据：403 与两级审批 2 passed，EXIT 0 |
| `evidence/migrate-up-1.log` / `migrate-down.log` / `migrate-up-2.log` | 升级、回滚、再升级 |
| `evidence/pg16-version.log` | PostgreSQL 16.16 + pgvector 0.8.7 |
| `evidence/uvicorn-smoke.log` | 真实 uvicorn 进程：/healthz、/openapi.json、无身份头 401 |
| `evidence/uvicorn-server.log` | 该进程的启动日志 |
| `evidence/job-scan.log` | 定时任务实跑：49h 待办一次扫出 2 条通知，再扫为 0（跨进程幂等） |
| `docs/checks/pg16-schema.log` | 实测表/索引/触发器/路由种子 |
| `docs/checks/openapi-dump.log` | OpenAPI 导出，7 条路径 |
| `docs/openapi.json` | 已提交的 OpenAPI 描述 |

## 15. 已知边界

- 本工单不实现 outbox 发布器、不做报价编辑接口，也不校验报价本身的合法性（属于报价服务）。
- 提醒任务是独立进程，未内置调度；部署侧用 cron / 任务计划程序每 5 分钟跑 `--once`。
- 身份完全信任网关头；若网关不设防，横向越权由网关负责（本服务只做 org 维度的数据隔离）。
- 并发审批同一单：状态判断与更新在同一事务，`UNIQUE(approval_id, step_no)` 与部分唯一索引兜底；
  高并发下后到者拿到 409 而不是写入脏数据。
