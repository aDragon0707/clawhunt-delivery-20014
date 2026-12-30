# 到货验收的日期迁移 · 验收设计与复核记录

我是本项目负责人及高级工程师。同一时刻可按不同时区显示，批次标识、数量与差异归属必须保持一致。重复迁移、并发写入和回退都不能丢失已经确认的事件。

初始工程、参考解、另一种实现与验收器由 Codex 辅助编写。Gemini 另用独立会话对照原题及契约复核代码、测试结果和反例。工程来源与客户使用许可见 [RIGHTS.md](RIGHTS.md)。

下文记录 2026-12-30 原始技术包的复核结果。交付版补充本记录，更新来源、许可、说明和校验清单。两版业务代码、测试程序与夹具逐字节一致。

## 一、依据原题与公开契约确立的独立验收判据

1. **旧版基线与兼容回归（`B0`）**
   - `GET /v1/orders/PO-410` 默认按 `Asia/Shanghai` 返回整单 `ordered=100, received=40, open=60`，事件 `['LOT-A','LOT-B','LOT-C']` 与差异 `{'LOT-A':2,'LOT-C':1}`。
   - `POST /v1/receipts` 写入 `OLD-1`（`+4, damaged=1`）返回 `201`，进程重启后读回 `received=44, open=56, issues['OLD-1']=1`。
2. **多时区日界、夏令时与零偏移精确投影（`M1`）**
   - `GET /v2/orders/{order}?zone=<IANA>&day=YYYY-MM-DD` 按目标 IANA 时区（支持 `Asia/Shanghai`、`America/Los_Angeles`、`Asia/Kathmandu`、`UTC`，拒绝 `Local` 与非法区名/非法日期 `2026-02-29`，均返回 `400`）划分自然日 `[00:00, 次日 00:00)`。
   - 过滤结果中 `events` 与 `issues` 仅包含所选范围，顶部 `ordered`/`received`/`open` 始终针对整单不变；同一天夏令时回拨出现两次 `01:30` 及相同瞬间不同批次均按入账次序逐条保留，严禁去重。
3. **V1/V2 双向无损在线迁移与旧程序互读（`M2`、`P1`）**
   - V1 使用 `events`（`at` + `day`），V2 使用 `timeline`（`unix` UTC 秒 + 有符号分钟级 `offset`）；重复同向迁移、V1→V2→增量写入→V2→V1→V1→V2 反复切换并重启后，事件身份、瞬间、数量、破损归属与确认状态完全无损。
   - 回退至 V1 后，**旧版 `workspace` 原可执行程序**可直接打开并读取全部 257 条记录并继续经 `/v1/receipts` 写入新批（`LEGACY-*`），再由新版升回 V2 完整无误（`verifier/exchange.py` 实测互读）。
4. **数量守恒、并发幂等与严格入参校验（`W1`）**
   - 6 并发提交同一批次 `DUP` 必须严格 1 个 `201`、5 个 `200`；同一瞬间不同偏移写法（`2026-11-01T08:30:00Z` vs `2026-11-01T01:30:00-07:00`）经 `/v1/receipts` 重放返回 `200`；同 ID 改瞬间/数量/破损/订单号均返回 `409`。
   - 2 并发抢占 `PO-520` 剩余最后 15 件必须严格 `[201, 409]`，重启后 `received + open == ordered`（`32 + 0 == 32`），差异精准归属胜出批次。
   - 缺失 `damaged`、`damaged=null`、负数/超量破损、`units<=0`、非法 ID/空 ID、非法日期（`2026-02-29`、带毫秒 `.111Z`、`+24:00`）均返回 `400`；未知单号返回 `404`。
5. **只读质检上游隔离、超时回收与异步确认（`A1`）**
   - 质检拒绝返回 `502` 不入账；质检阻塞时透传 `X-Trace`、`< 2 s` 返回 `504` 并取消下游连接；阻塞期间**不持全局账本锁**，允许并发 `GET`、`POST /admin/schema`、其他批次 `POST /v1/receipts` 与 `POST /acks` 正常完成。
   - 已入账批次重放不依赖质检可用性（质检拒绝下仍返回 `200`）；不存在的批次调用 `/acks` 返回 `404`；回执确认支持幂等重放与跨迁移持久化。
6. **异常启动保护、写盘原子性与缓存纠错（`R1`）**
   - 替换目标文件失败（如将账本路径占为目录）时，入账、迁移、确认均返回 `500` 且内存与可见状态零泄漏（`(40, False, 1)` 不变），恢复路径后可正常写入 `201`。
   - 10 类损坏账本（ID 冲突、非法时刻、超量、破损超界、V2 缺失 `unix`/`offset`/`ack`/`damaged`、V1 `ack`/`damaged` 为 `null`）均在监听前非零退出且原文件逐字节不改；合法零值（`unix=0, offset=0, damaged=0, ack=false` → `1970-01-01`）与过期 `day` 缓存纠偏均正常通过。
7. **256 批性能边界与真实浏览器交互（`P1`、`UI`）**
   - 随机生成 256 批（含夏令时回拨、闰年 `2024-02-29`、`+05:45` 非整小时偏移 `Asia/Kathmandu`），25 次全量查询总耗时 `< 10 s`，逐条核对全部字段与差异映射。
   - 无头 Chromium 完整演练切单、登记破损、刷新保持、冲突显示 `409`、洛杉矶时区按日筛选、升级 V2、确认回执显示“已确认”、回退 V1 与刷新持久。

---

## 二、源码审查与本轮隔离实跑复核记录

### 1. 源码审查要点（`solution/`、`alternative/`、`verifier/`）
- **离线 IANA 时区支持**：`solution/main.go` 与 `alternative/main.go` 均内置 `_ "time/tzdata"`，确保在 Windows 离线无宿主机 tzdata 环境下稳定解析 `Asia/Shanghai`、`America/Los_Angeles`、`Asia/Kathmandu` 等区名。
- **持久化与零值区分**：`solution/internal/ledger/validate.go::checkTransfer` 使用指针结构体（`*int`、`*bool`、`*int64`）在解码前区分缺失/`null` 与合法零值（`unix=0`/`ack=false`/`damaged=0`）；`store.go::save` 通过临时文件写入 → `f.Sync()` → `f.Close()` → `os.Rename` 原子替换后才更新内存态。
- **独立等价实现验证**：`alternative/internal/ledger/calendar.go` 采用按本地日期分桶映射（`buckets := map[string][]Event{}`）替代线性扫描过滤，验证器全程纯黑盒、使用 Python `zoneinfo` 与独立手算逻辑校验，不依赖参考解源码。
- **复核发现的细微工程边界**：
  1. `TASK.md` R1 提及“一次只允许一个进程持有账本”，末段同时限定“仅需单机实验环境，不提供……多个进程共写”。经审查 `solution/main.go` 与 `verifier/recovery.py`，该约束属于单进程运行边界假设，未在服务端加装 OS 级文件锁（如 `LockFileEx`/`flock`），验证器亦未测双进程同时打开同一 `-db` 文件。
  2. `solution/internal/ledger/store.go::Add` 使用 `next.Events = append(next.Events, ...)` 而未显式复制底层切片（`Ack` 中已使用 `append([]Event(nil), ...)`）；尽管失败时原 `s.state.Events` 长度不变不会泄露给读方（`failed_publication` 实测通过），后续演进建议统一显式拷贝。

### 2. 本轮隔离目录独立实跑结果（2026-12-30）
- **包校验**：`arrival-migration-20014.zip` 57 文件，`SHA256SUMS` **56/56 逐字节一致**，静态敏感路径/凭据扫描 **0 命中**。
- **隔离复跑结果**（Go `1.27.5`、`GOPROXY=off`、`CGO_ENABLED=0`、Chromium `153.0.8010.12`，全新随机种子）：

| 测试目标 | 命令 | 退出码 | 实测关键指标与结果 |
|---|---|---:|---|
| 初始 `workspace` 冒烟 | `verifier/run.py workspace --starter-smoke` | 0 | `STARTER SMOKE ONLY`（旧接口、重启、旧 UI 冲突 409 均正常） |
| 参考解 `solution` | `verifier/run.py solution --seed 20261230` | 0 | **ALL CONTRACTS PASS**（170 行输出；`A1` 断连 `734 ms < 2000 ms`；`P1` 25 次 256 批查询 `1,828 ms < 10,000 ms`；含旧程序回退互读与 Playwright UI） |
| 等价解 `alternative` | `verifier/run.py alternative --seed 20261231` | 0 | **ALL CONTRACTS PASS**（170 行输出；`A1` 断连 `703 ms < 2000 ms`；`P1` 25 次 256 批查询 `1,860 ms < 10,000 ms`） |
| 6 类负控反例 | `reports/negative.py` | 0 | **ALL NEGATIVE CONTROLS REJECTED**（`empty`、`unchanged`、`UI only`、`sample-only`、`lost-ack`、`flag-only` 全部退出 1 并命中预期断言） |
