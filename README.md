# 东港仓 · 到货验收

[工程验收与复核](ACCEPTANCE_REVIEW.md) · [来源和客户使用许可](RIGHTS.md) · [材料清单](SOURCES.csv)

一道 Go 微服务全栈迁移题。先读 [任务](TASK.md)、[交互及数据契约](CONTRACT.md) 和 [操作轨迹](TRAJECTORY.md)。工程来源和使用许可见 [权利记录](RIGHTS.md)。

|路径|用途|
|---|---|
|workspace/|可运行的 V1 初始工程，保留原件供回退互读|
|fixtures/legacy.json|两张到货单、四批跨日记录，所有重置从此文件复制|
|lab.py|构建、隔离启动、质检服务替身、重置|
|solution/、alternative/|参考工程和第二种实现，各自可单独构建|
|verifier/|公共接口、浏览器、文件交换和故障测试|
|reports/|验收记录、反例复跑、实现与回退说明|
|environment.lock、requirements.lock、licenses/|环境清单、Python 版本锁和依赖声明|

## 从空目录启动

解压后在含此文件的目录操作。核验环境为 Windows x64、Go 1.27.5、Python 3.12.10。Go 仅依赖标准库，使用本地 SDK，无外部 Go 模块，因此没有 go.sum。演示只需 Python 标准库和 Go。脚本在两个动态环回端口启动 Go 服务和质检替身，终端打印访问地址。每次只开一个同目标演示，Ctrl+C 退出。

```powershell
go version
python --version
python -B -X utf8 lab.py workspace --reset
```

停止后用同一命令去掉 --reset 检查保留状态。将 workspace 换为 solution 或 alternative 可体验解答。--reset 仅覆盖所选演示副本 .state/<目标>/dock.json，保留原夹具。演示副本不要存入作品。直接重置并重放测试无需先开演示。

## 重放验收

已有锁定依赖和对应 Chromium 时直接运行下方验收命令。新环境可在隔离虚拟环境中按 requirements.lock 安装，再用同一环境的 Playwright 安装匹配的 Chromium。首次获取外部工具需网络或预置缓存，压缩包未附运行时或浏览器。仅在隔离且无凭据的环境执行已审查的提交，本验收器不提供安全沙箱。

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock
.venv/Scripts/python -m playwright install chromium
```

以下 python 指向已准备好的解释器。如使用上方虚拟环境，替换为 .venv/Scripts/python。每次都在新临时目录构建、重置、开服务及回收本次子进程。冷构建需预留时间，单次构建超时为 240 秒。

```powershell
python -B -X utf8 verifier/run.py workspace --seed 20014 --starter-smoke
python -B -X utf8 verifier/run.py solution --seed 20014
python -B -X utf8 verifier/run.py solution --seed 20014
python -B -X utf8 verifier/run.py alternative --seed 20014
python -B -X utf8 reports/negative.py
```

首行只验起点，不能作为答题通过。中间三行须输出 ALL CONTRACTS PASS 且退出 0。末行须确认六项反例均以非零退出。完整评分可传任意待测模块目录，例如 `python -B -X utf8 verifier/run.py candidate`。省略 --seed 会生成并打印随机种子，可传同一数字复现。失败时查看首个 FAIL、异常和测试编号。reports/negative.py 只负责造反例，不属于评分入口。将解答和 reports 移出后，保留 workspace、fixtures、lab.py、verifier 和待测模块仍可评分。

给答题者发放时仅需任务与契约、旧工程、启动脚本、夹具和工具说明。参考工程、轨迹实测结果和评分器应隔离保管。
