# Windows 判题兼容补修方案与执行 Prompt

代码基线为 `6f63166`，父提交为 `03d7c14`。本轮集中修平台配置、Linux 语言版本和 Windows 输出字节三个问题，按 [A8.7](ACCEPTANCE_CHECKLIST.md#a87-windows-判题兼容补修) 定向验收。

## 1. 独立复核证据

后端纯逻辑 45 项、Ruff、格式检查和 mypy 通过。原交付的 Windows Python/C++ AC、CE、TLE 和 Linux 冒烟记录见 [交付报告 §13](DELIVERY_REPORT.md#13-windows-原生判题适配2026-11-22)。

| 项目 | 复核结果 |
| --- | --- |
| 平台配置 | Windows Worker 连接 WSL2 的 Linux 判题地址时默认选 Windows。临时 `.env` 设置 `OJ_JUDGE_PLATFORM=linux` 后仍选 Windows，现有逻辑直接读进程环境。 |
| Linux 历史配置 | 用一条带自定义源码名、编译路径和运行参数的 C++17 语言配置验证，`language_spec` 按语言名替换了三个字段。重判按契约使用提交绑定的语言版本。 |
| Windows 原始输出 | 用现有 Linux go-judge 的同一 REST 收集接口，输出字节 `ff` 经过 `files.stdout` JSON 字符串变成 `efbfbd`，逐字节比较得到 WA；缓存文件经 `/file/{id}` 下载保留 `ff`。独立复核时执行策略拦截了 Windows 原生 go-judge 启动，缓存收集的 Windows 行为待实测。 |

## 2. 平台选择与工具链配置

- 统一由现有 `Settings` 读取 `OJ_JUDGE_PLATFORM`、`OJ_WINDOWS_GPP`、`OJ_WINDOWS_PYTHON`，同时支持 `backend/.env` 与进程环境，按项目已有优先级处理。默认 Linux，Windows 原生判题通过 `OJ_JUDGE_PLATFORM=windows` 启用。平台由连接的沙箱配置选定。
- 保留未设置平台时的 Windows Worker → WSL2 Linux go-judge 开发链路。README 和 `backend/.env.example` 同步默认值与两种启动示例。
- 回归覆盖默认值、仅 `.env` 生效、进程环境覆盖 `.env`、两个 Windows 工具路径生效。用 Windows Worker 连接真实 WSL2 Linux 沙箱跑一条默认配置提交，确认最终 AC。

## 3. Linux 按已绑定语言配置执行

- Linux 读取提交关联的 `language_profile_id` 对应配置，复用原 `source_filename`、`artifact_name`、`compile_argv`、`run_argv`。编译的产物名、缓存取回和运行阶段的落位与该配置相符。Linux 执行配置负责沙箱环境和输出收集。
- Windows 开发配置保留 C++17/Python 的平台专用命令。历史提交的版本绑定、资源限制与正式重判规则沿用契约。 [实现方案中的重判规则](IMPLEMENTATION_PLAN.md)
- 定向回归使用两条 `language_key` 相同、执行命令不同的版本。旧提交重判时断言仍用原 profile；用可区分的编译参数或运行参数验证，避免只测默认两套命令碰巧相同。至少核对实际 Worker 请求的源文件名、编译、运行及产物，真实 Linux 冒烟要求得到预期结果。

## 4. Windows 按原始字节判题

- 优先验证 Windows go-judge v1.14.0 的收集器配合 `copyOutCached`，通过已有 `GoJudgeClient.download_file` 读取原始 bytes，再交给比较器。若该路径不返回有效缓存文件，选该版本可验证的无损通道。保存有限的诊断日志时可解码文本。
- 保留收集器输出上限和 OLE 映射。按原始字节检查上限，区分合法的零字节输出、输出超限与收集失败。输入、编译产物和输出缓存由本次任务在成功和失败后清理。 [go-judge REST API](https://docs.goj.ac/api#rest-api-interface)
- 在真实 Windows 节点走 Worker，验证 `exact` 的非 UTF-8 输出匹配为 AC、不同字节为 WA、空输出对空答案为 AC、输出超限为 OLE。可用单字节 `ff` 覆盖恰好等于输出上限时仍为 AC 的边界。查看本次任务的缓存清理结果。

## 5. 执行与交付

复用现有单元测试、判题/Worker 定向用例和隔离的两平台验收资源。跑相关 pytest、Ruff、格式检查和 mypy，加 Windows 原生与 Linux 各一组针对性真实闭环。测试只使用已有授权的隔离沙箱。Windows 原生启动受阻时，完成配置与 Worker 的替身回归并保留实际缺失的 Windows 证据与原因。

更新 README、`backend/.env.example`、A8.7、交付报告和实施状态，保留一个可回退提交。完整 E2E、压测和故障演练按发版计划集中执行。

## 6. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 基于 6f63166 补修 Windows/Linux 判题兼容问题。先读 AGENTS.md、实施状态、docs/WINDOWS_JUDGE_REMEDIATION_PLAN.md 第 1–5 节及 A8.7。保留已有方案和验收记录。

1. 统一平台配置。让现有 Settings 接收 OJ_JUDGE_PLATFORM、OJ_WINDOWS_GPP、OJ_WINDOWS_PYTHON，支持 backend/.env 和进程环境优先级。默认 Linux，Windows 原生显式启用。验证 Windows Worker 默认连接 WSL2 Linux 沙箱仍能 AC，并覆盖 .env 独立配置和两个 Windows 工具路径。

2. 修复 Linux 历史语言配置。Linux 编译、运行使用提交实际绑定的 language_profile，按原源码名、产物名、编译和运行参数执行。用同语言键的两份不同版本做旧提交重判回归，核对 Worker 发送的实际请求。跑一个真实 Linux 冒烟。

3. 修复 Windows 原始字节输出。优先验证 copyOutCached + 文件下载，交给比较器原始 bytes。保留 files.max 和 OLE，正确区分零字节输出与收集失败，清理本次任务的缓存。用真实 Windows go-judge 验非 UTF-8 exact AC/WA、空输出 AC 和输出超限 OLE。Windows 环境受阻时，先完成可执行的回归，把缺失的真实验证标为待验。

三项一起跑相关判题/Worker 回归和 Ruff、格式、mypy。更新 README、backend/.env.example、A8.7、DELIVERY_REPORT.md 与 IMPLEMENTATION_STATUS.md，保留一个可回退提交并汇报实际命令和结果。完整 E2E、压测与故障演练留到发版候选提交集中执行。
```
