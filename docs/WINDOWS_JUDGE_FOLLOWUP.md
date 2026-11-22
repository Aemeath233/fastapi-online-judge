# Windows 判题执行边界补修

代码基线为 `0d1853c`。本轮修复 Windows 运行阶段的解释器路径和 stderr 缓存处理，按 [A8.8](ACCEPTANCE_CHECKLIST.md#a88-windows-执行边界补修) 定向验收。A8.7 的平台选择、Linux 语言版本绑定与 Windows 原始字节行为已有定向验证记录。

## 1. 独立复核发现

| 边界 | 基线表现 | 证据 |
| --- | --- | --- |
| 解释器路径含空格 | Windows 运行请求把解释器、参数和重定向符分别放在 `cmd /d /s /c` 之后。解释器路径含空格时，当前调用形式可能使 shell 把路径拆开。 | Windows 本机直接执行 `C:\Program Files\Git\cmd\git.exe --version` 成功。改用与当前请求相同的参数形态并加 stdout/stderr 重定向后退出 1，stderr 报 `'C:\Program' is not recognized`。证据范围是 shell 层。 |
| stderr 下载失败 | stdout 已成功获取时，Worker 仍会下载用不到的运行 stderr。下载异常中断对正确 stdout 的比较。 | 测试替身返回 `Accepted` 和正确的 stdout，stderr 下载抛出 `JudgeProtocolError`。基线路径未返回判定结果，`finally` 仍尝试删除输入和两个输出缓存。 |

复核基线时，`tests_unit` 48 passed，判题/Worker 定向 37 passed、1 skipped，Ruff、格式检查和 mypy 通过。真实 Windows Worker 的含空格路径待本轮验证。

## 2. 实施与验收

1. 从 [Windows 运行请求](../backend/app/judge/runner.py) 与 [执行配置](../backend/app/judge/execution.py) 入手。可先验证锁定的 go-judge v1.14.0 能否直接缓存 Windows 的 stdout 原始字节。若当前收集方式仍需 `cmd` 重定向，按真实 Windows 节点接收的命令行修正引号和参数边界。使用服务端配置的解释器路径与固定参数，提交源码继续通过文件传入。
2. Windows 运行阶段按需下载 stdout。stderr 有缓存 ID 时由现有 `finally` 尝试删除，编译日志继续沿用原路径。加一条定向回归，令测试替身在下载 stderr 时抛错，断言正确 stdout 仍得到 AC、stderr 下载未调用，输入和两个输出缓存 ID 均被尝试删除。
3. 复用 `backend/tests/test_judge_windows.py`，在 Worker 启动前把 `OJ_WINDOWS_PYTHON` 指向本机临时目录下含空格的有效 Python 可执行文件。通过真实 Windows go-judge 走一条 Python 提交，核对该配置实际被使用并得到 `FINISHED/AC`。同批执行已有 Windows Python/C++、原始字节、空输出和 OLE 用例，核对本批缓存的清理结果。

跑相关 pytest、Ruff、格式检查和 mypy。若共用的 Linux 执行代码有改动，加一条现有真实 Linux AC 冒烟。若原生 Windows 环境不可用，将 shell 复现、Worker 替身回归与真实 Windows 验收分别记录。真实用例按实际状态填入 A8.8。

更新 A8.8、交付报告和实施状态，记录实际命令、结果、未验项与可回退提交。启动方式有变化时同步 README。完整 E2E、压测与故障演练在发版候选提交集中执行。

## 3. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 基于 0d1853c 完成 A8.8。先读 AGENTS.md、实施状态、基线文档和 docs/WINDOWS_JUDGE_FOLLOWUP.md 第 1–2 节，核对 git 状态。保留 A8.7 的证据。

1. 修复 Windows go-judge 运行阶段的解释器路径含空格问题。核对 runner.py 构造的实际请求。可先验证 v1.14.0 是否能直接缓存 Windows 的原始 stdout；若继续使用 cmd 重定向，用真实 Windows 节点验证命令行引用。保留原始 bytes 比较、stdout 上限、OLE、空输出与缺失输出的区分，以及资源限制。解释器路径和参数来自服务端配置，提交源码通过文件传入。

2. 移除 Windows 运行阶段无用途的 stderr 下载，沿用 finally 删除输入、stdout 和 stderr 缓存。保留编译诊断。新增一条替身回归，提供正确 stdout 和 stderr 文件 ID，令尝试下载 stderr 时抛错。修复后应得到 AC，只下载 stdout，三个缓存 ID 均触发删除。

3. 启动已配置的隔离 Windows go-judge v1.14.0。在含空格的临时目录准备可运行的 Python；在 Worker 子进程启动前设置 OJ_WINDOWS_PYTHON，并核对实际使用该解释器。使用 OJ_JUDGE_PLATFORM=windows、OJ_WINDOWS_JUDGE=1 和该节点的 JUDGE_URL 跑 backend/tests/test_judge_windows.py。新增用例须走真实 Worker 到 FINISHED/AC。已有 Python/C++、exact 非 UTF-8、空输出与 OLE 用例和缓存清理一起定向验证。环境受阻时完成可执行的回归，写明原生 Windows 待验的具体原因。

运行相关 pytest、Ruff、格式检查与 mypy。若共用的 Linux 执行代码有改动，补跑现有真实 Linux AC 冒烟。更新 A8.8、DELIVERY_REPORT.md 与 IMPLEMENTATION_STATUS.md，记录实跑结果和剩余待验。留一个可回退提交，回复提交号、含空格路径的 Worker 判定、stderr 回归结果与跳过原因。完整 E2E、压测和故障演练留到发版候选。
```
