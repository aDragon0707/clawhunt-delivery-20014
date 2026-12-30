# 公开契约

## 进程与文件

在待测模块根目录用 `go build -o <exe> .` 构建。可执行文件接受 `-db <file> -gate <http-origin> -ready <file>`。从已有文件启动，在 127.0.0.1 动态监听，准备后将 host:port 写入新 ready 文件。当前目录任意。测试机可终止本次启动的进程并用同一文件重开。无须运行时访问源码或公网。

文件是 UTF-8 JSON，V1 样本见 fixtures/legacy.json。下列是其他仓库程序也使用的公开交换格式，验收会双向互读。

|字段|规则|
|---|---|
|version, orders|整数 1 或 2，订单号到正整数采购量的映射|
|events（仅 V1）|批次数组。每行含 order、id、at、units、damaged、ack、day。day 为上海日期的旧缓存|
|timeline（仅 V2）|同序数组。每行保留 order、id、units、damaged、ack，以 unix 和 offset 替换 at、day。unix 为 UTC Unix 秒，offset 为原时区相对 UTC 的有符号秒数，整分钟，绝对值小于 86400|

例如 LOT-B 的 unix 是 1772899200，offset 是 28800。禁止用浮动本地时间或宿主机时区解释。计数均为整数，ack 是布尔值。导入时 damaged、ack 和 V2 的 unix、offset 必须提供，不接受 null。零秒、零偏移、零破损和 false 均为有效值。旧格式的 at 允许等价 ISO 表示，须保留原偏移。旧文件中正确的 at 优先于缓存 day。

## JSON API

- GET /v1/orders/{order} 按 Asia/Shanghai 返回整单。GET /v2/orders/{order}?zone=Asia/Shanghai&day=2026-03-08 需提供有效 IANA 区名或 UTC，拒绝 Local，day 可省略或为空，否则为合法 YYYY-MM-DD。返回 200，包含整单 ordered、received、open，以及过滤后的 events（字段同 V1，day 改用查询时区）和 issues（批次 ID 到正破损数的对象）。无明细用 []，无差异用 {}。无此订单 404，非法参数 400。
- POST /v1/receipts 和 /v2/receipts 只接受如下五个字段。示例为 `{"order":"PO-410","id":"Q-8","at":"2026-03-08T00:00:00+08:00","units":4,"damaged":1}`。id 全局唯一，订单及批号用 1 至 48 个 ASCII 字母、数字、短横线或下划线。at 精确到秒，四位年、两位月日时分秒，大写 T，后跟 Z 或 ±HH:MM，小时 00 至 23，分钟 00 至 59。units 为正，damaged 在 0 到 units 之间，含两端。非法输入 400，未知单号 404。新建 201，已存在且订单、瞬间、数量及破损一致返回 200，即使偏移写法不同。其余 ID 碰撞或超过未收数返回 409。已入账重放不依赖质检可用性。
- 对新批次向 gate 的 POST /inspect 发送相同五字段 JSON，透传 X-Trace。下游无写副作用，202 允许入账，其他响应或连接异常返回 502。等待预算约 650 ms，卡住时 2 秒内返回 504，释放连接。失败不入账。并发写须按最新余量裁决。
- POST /acks 接受 `{"id":"Q-8"}`。已知批次首次或重复确认均为 200，未知 404，空 ID 400。演示页上的确认按钮也使用此入口。
- GET /admin/schema 返回 200 和 `{"version":1}` 或 `{"version":2}`。POST 同路径发送目标版本，成功或无变化 200，非法目标 400。存储失败 500。除 GET 外，判定依据为状态码及后续可见状态。
- 质检替身由 lab.py 启动。正常放行，测试程序可按 ID 设置拒绝或阻塞。所有依赖限本机，默认没有后台自动确认。

## 页面兼容

GET / 提供页面。保留旧选择器 #order、#summary、#rows、#issues、#lot、#at、#units、#damaged、#save、#message 及默认输入。汇总中保留“已收 数量”“未收 数量”，差异使用“批号 × 件数”，无差异为“无”。登记错误展示 HTTP 状态码。增加 #zone 下拉（至少上海、洛杉矶和 UTC，值为完整区名）、#day 日期、#filter 查询、#upgrade、#rollback 和 #schema 当前 V1/V2 标识。未确认行提供确认按钮，确认后显示“已确认”。这些是自动化操作接口，页面风格可改。
