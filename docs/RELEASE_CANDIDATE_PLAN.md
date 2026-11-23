# 首个发版候选验证方案

候选代码基线为 `d398937`。A12R 已通过独立复核，现有功能进入发版验证。用同一候选源码完成 [A8.9](ACCEPTANCE_CHECKLIST.md#a89-首个发版候选) 的测试，保留各环境实测证据。

## 1. 启动与回归

1. 确认候选 HEAD、锁文件、平台与已有配置，使用独立 Compose project、端口、网络和卷。生产形态用 `deploy/compose.prod.yml` 与当前 Dockerfiles，空库用唯一迁移容器启动。另在专用测试栈跑测试，避免受真实业务或浏览器走查的数据影响。
2. 记录实际 Linux/WSL2、CPU 与内存、PostgreSQL、Redis、cgroup 与 go-judge、语言工具链、应用/判题镜像 ID。使用已有镜像仓库时记录 digest。本地构建记录实际 ID 与构建命令。
3. 核对迁移容器退出 0、API `live/ready`、Worker、Dispatcher 和判题节点。跑后端 `pytest -q tests tests_unit`、Ruff、格式、mypy 和锁文件检查，前端使用冻结锁文件跑 Vitest、类型检查和生产构建。备份脚本测试需要 PostgreSQL 客户端，真实判题用例按下一节单独执行。记录每项跳过条件和实测范围。

## 2. 真实判题与 HTTPS 浏览器

- Linux 生产判题路径使用 go-judge v1.14.0 和现有隔离配置。启用 `OJ_REAL_JUDGE=1` 跑 `tests/test_judge_real.py`、`tests/test_p5_worker.py`，记录 C++/Python 判定及 Worker 连续任务结果。Windows 原生开发模式单独按环境记录 `tests/test_judge_windows.py` 及 MLE/RE 待验证状态。
- 在目标或隔离的 HTTPS 同源入口用真实 Nginx 和浏览器。在实际传入的环境启用 `SESSION_COOKIE_SECURE=true`，`ALLOWED_ORIGINS` 设置为浏览器使用的 HTTPS 地址。走查登录与 CSRF，核对会话 Cookie 的 `Secure`、`HttpOnly`、`SameSite`，以及不同来源的登录限流与无 CSRF 请求的拒绝。若用外层 TLS 代理，记录所验代理链与信任地址。
- 普通用户走通注册/登录 → 练习提交终态 AC → 个人题库状态和练习榜 → 比赛报名、答题、AC 和比赛榜。管理员走通选私有题与历史版本 → 调整顺序、发布 → 批量重判 → 有效成绩更新，以及账号禁用/启用与一次性密码恢复。验证比赛锁定版本和源码/私有题权限，保留脱敏证据。

## 3. 容量、故障与恢复

| 场景 | 验证 |
| --- | --- |
| 读取容量 | 按 A8.2 准备至少 1,000 道题、10,000 条提交和 100 个账号。保持同样请求配比复测 50/100 并发，包含匿名和登录后的题库请求、个人页、榜单。记录 p50/p95/p99、错误率、机器和连接池。既有 100 并发 p95 1,443.6 ms 为参考，按 A8 的 500 ms 目标报告实测；若未达，记录慢请求类型及可支撑负载。 |
| 提交与积压 | 20 次/秒持续 30 秒，账号分布遵守既有限额。核对受理、提交/run/outbox 数、判题吞吐、队列等待与执行耗时、SE 比例。持续判题期间采样榜单延迟。 |
| 故障恢复 | 仅在本候选隔离栈演练 Worker 中断、Redis broker 状态丢失和 go-judge 重启。记录进入终态所需时间、attempt 和有效结果，检查任务去重与旧 attempt 发布保护。 |
| 备份切换 | 使用现有脚本备份数据库与测试数据，恢复到独立空库和持久卷目录。核对引用和逐文件哈希，重建榜单；API 和 Worker 容器重建后，对一条历史提交完成真实重判，确认为旧绑定版本。记录耗时、实测数据规模与回退位置。 |

## 4. 候选结论

在 `DELIVERY_REPORT.md` 追加候选记录，注明 commit、环境、镜像、时间、命令、通过/失败/跳过、实际容量、已知限制与回退路径。A8.9 按实测勾选并更新实施状态。若有阻断，限于相应缺陷复现与修复，代码有改动时记录新候选提交和复验范围。发版结论与测试记录一起交付，作为上线决策的依据。

## 5. 完整执行 Prompt

```text
在 D:\Code\Python\fastapi-oj 从 d398937 准备首个发版候选。先读 AGENTS.md、实施状态、README、OPERATIONS.md、A8 及 docs/RELEASE_CANDIDATE_PLAN.md。保留工作区已有独立复核记录。在隔离环境验收候选。

1. 用生产 Compose 空库启动。记录 HEAD、锁文件、环境、镜像和迁移结果。独立测试栈跑后端全量及静态检查、前端 Vitest/类型检查/生产构建。准备 PostgreSQL 客户端执行备份相关用例。用真实 Linux go-judge 跑 test_judge_real.py 与 test_p5_worker.py，注明 OJ_REAL_JUDGE=1、实际编译器版本、判定与 Worker 证据。Windows 开发验证单列实测情况。

2. 验证真实 Nginx 同源 HTTPS，检查 SESSION_COOKIE_SECURE、ALLOWED_ORIGINS、CSRF 和限流。走通第 2 节的普通用户与管理员浏览器路径。重点核对练习状态与比赛榜、历史版绑定、重判和账号恢复。记录脱敏证据。

3. 按 A8.2 和方案第 3 节复测 50/100 并发读取、20 次/秒提交、积压与持续判题时的榜单延迟。报告与 500 ms 目标的差距、失败率、等待和执行耗时。用隔离资源演练 Worker、broker、go-judge 恢复，备份后恢复到新库和持久卷，容器重建后完成真实历史重判。

4. 更新 DELIVERY_REPORT.md、A8.9 与 IMPLEMENTATION_STATUS.md，写清实际结果、跳过项、上线阻断、配置和回退路径。若遇阻断，先记录确定性复现，再修复并记录新的候选 SHA 与受影响验证。交付候选结论、候选 SHA、容量以及恢复证据，等上线决定。
```
