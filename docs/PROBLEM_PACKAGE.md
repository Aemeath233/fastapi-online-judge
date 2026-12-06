# 整题 ZIP 规范 V2（人工与 AI 出题通用）

在「管理 → 题目管理 → 导入整题 ZIP」上传 `.zip` 压缩包，校验通过后自动创建版本并发布（默认公开；如需私有，在 `problem.json` 中设置 `"visibility": "private"`）。

本规范同时作为 **AI 自动出题 / 造数据规范**：示例包内自带本文件的副本 `AI_GUIDE.md`，可直接提供给任何 AI 编程助手遵循。

---

## 一、ZIP 目录结构

所有条目必须直接放在 **ZIP 根目录**（不要再套一层父文件夹），使用普通未加密压缩（Stored 或 Deflate）：

```text
problem-package-v2.zip
├── problem.json        # [必填] 题目元数据（format_version 必须为整数 2）
├── statement.md        # [必填] 单文件自由排版题面（UTF-8 Markdown + 公式 + 样例标记）
├── tests/              # [必填] 正式评测数据，任意同名 .in / .out 即为一组
│   ├── 1.in
│   ├── 1.out
│   ├── 2.in
│   ├── 2.out
│   └── edge_large.in / edge_large.out
├── samples/            # [可选] 仅用于题面展示、不参与正式评测的独立样例文件
│   └── ...             # 同名 .in / .out 配对
├── attachments/        # [可选] 题面配图、大样例下载或说明附件（最多 10 个）
│   └── note.txt
├── AI_GUIDE.md         # [可选] 出题规范参考，导入时自动忽略
└── README.md           # [可选] 补充说明，导入时自动忽略
```

### 强约束与安全限制

- `tests/`：每组测试点为同名的 `<stem>.in` 与 `<stem>.out`，`<stem>` 匹配 `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`（例如 `1.in`/`1.out`、`001.in`/`001.out`、`edge_max.in`/`edge_max.out` 均可）。系统按**自然数字顺序**（`1, 2, ..., 10`）排序评测。
- 允许零字节空文件表达空输入或空输出。至少 1 组测试点，默认上限 500 组。
- `attachments/`：支持 `png` / `jpeg` / `gif` / `webp` / `pdf` / `txt` / `csv` / `zip`，单文件不超过 `5 MiB`，合计不超过 `15 MiB`。在 `statement.md` 中用 `![图](attachment:diagram.png)` 或 `[下载](attachment:note.txt)` 引用。
- `problem.json`、`statement.md` 单文件上限 `256 KiB`；整包 ZIP 默认上限 `100 MiB`，解压总字节上限 `512 MiB`，单个测试文件上限 `16 MiB`，最多 `2,000` 个条目。拒绝符号链接、目录别名和重名冲突。

---

## 二、题面自由排版与样例写法（`statement.md`）

整道题只有 **唯一一份纯 Markdown 正文**，描述、输入输出格式、样例、样例解释、数据范围、提示与子任务顺序完全自由，不限制位置。数学公式支持 `$...$`（行内）与 `$$...$$`（块级），如需字面美元符号可写 `\$`。

`statement.md` 支持 **两种样例语法**（可混用，前端均渲染为带复制按钮的样例卡片，并自动同步给“运行代码”试运行）：

### 方式 A：直接引用数据文件（强烈推荐 AI 出题使用！）

在正文任意想展示样例的位置写一个独立段落：

```markdown
::sample[1]
::sample[2 全负数边界]
```

- 方括号内第一项为数据名称 `<ref>`（对应 `samples/<ref>.in/.out` 或 `tests/<ref>.in/.out`），空格后可选填写**自定义样例标题**。
- **优先从 `samples/` 查找，找不到则直接引用 `tests/` 中的同名测试点**。
- **核心优势**：AI 出题时只需用标程 `std` 跑出 `tests/*.out`，然后在正文中挑 1～2 组测试点写 `::sample[1]` 公开为样例，其余 `tests/*` 自动作为隐藏评测数据。**彻底杜绝 AI 手算样例输出出错，且 100% 保证题面与评测一致！**

### 方式 B：Hydro 风格编号围栏（适合网页手写或内联样例）

使用顶层代码块 ```` ```inputN ```` 与 ```` ```outputN ````（`N` 为 `1..20` 整数，可选在空格后加标题）：

````markdown
```input1 基础样例
2 3
```
```output1
5
```
````

- 同一编号的 `inputN` 与 `outputN` 必须成对出现；紧挨着写渲染为左右并排卡片，中间隔了文字也会按原地位置配对并正常试运行。
- 样例解释直接写在样例下方的普通 Markdown 引用或段落中即可，公式、列表、表格随意使用。
- 整题最少 1 组样例，最多 20 组样例。

---

## 三、`problem.json` 字段说明

```json
{
  "format_version": 2,
  "slug": "sum-two-integers-demo",
  "title": "两个整数的和",
  "difficulty": "easy",
  "visibility": "public",
  "tags": ["入门"],
  "featured_list_ids": [],
  "checker": "tokens",
  "limits": {
    "cpu_ms": 1000,
    "wall_ms": 3000,
    "memory_bytes": 268435456,
    "output_bytes": 4194304
  }
}
```

| 字段 | 必填 | 规则与说明 |
| --- | :---: | --- |
| `format_version` | 是 | 固定填整数 `2` |
| `slug` | 是 | 题目唯一编号，匹配 `^[a-z0-9][a-z0-9-]{0,63}$`；导入撞号时自动顺延 |
| `title` | 是 | 1–120 字符 |
| `difficulty` | 否 | `easy` / `medium` / `hard`，默认 `easy` |
| `visibility` | 否 | `public` 或 `private`，导入默认 `public` |
| `tags` | 否 | 字符串数组，最多 8 个标签 |
| `featured_list_ids` | 否 | 精选题单字符串 ID 数组，最多 30 个 |
| `checker` | 否 | 答案比对器：`"tokens"`（默认，忽略空白分隔）、`"float"`（有限浮点数绝对/相对容差 `1e-6`，其余精确比对）、`"exact"`（严格逐字节） |
| `limits` | 否 | 单点资源上限：`cpu_ms`（100–60000）、`wall_ms`（100–60000）、`memory_bytes`（1 MiB–1024 MiB）、`output_bytes`（1 KiB–64 MiB） |

> 系统拒绝未知字段与重复 JSON 键；所有启用的评测语言自动对题目开放。

---

## 四、发布时间预算

发布时校验整次提交的最坏耗时预算（编译预留 20 秒 + 调度预留 5 秒，总预算 180 秒）：

```text
测试点数 × wall_ms ≤ 155000
```

例如 `wall_ms = 3000` 时最多放 **51 组测试点**；超过预算将被拒绝发布。

---

## 五、可直接复制给 AI 的出题提示词

```text
请为 FastAPI OJ 出并打包一道原创算法题（交付可直接导入的整题 ZIP）：
1. 严格遵守规范 V2：ZIP 根目录直接放 problem.json（format_version 为整数 2）、statement.md 与 tests/，并可附带本 AI_GUIDE.md。
2. 题面使用中文与标准 Markdown（行内公式 $...$，块级公式 $$...$$），结构自由编排（通常含题目描述、输入输出格式、样例与解释、数据范围与提示）。
3. 数据与样例强制同源：
   - 务必编写参考标程 std 与数据生成器 gen，在本地实际运行生成所有 tests/<name>.in 与 tests/<name>.out；绝对不要手算输出！
   - 测试点可使用 1.in/1.out、2.in/2.out、edge_max.in/edge_max.out 等任意同名配对命名。
   - 在 statement.md 中用 `::sample[1]` 或 `::sample[1 标题]` 直接引用 tests/1（或 samples/1）作为公开样例；其余 tests/* 作为隐藏评测数据。也可用 ```inputN / ```outputN 内联编写。
4. 实数输出题请将 problem.json 中的 checker 设为 "float"（1e-6 容差）；严格格式题设为 "exact"；一般题用默认 "tokens"。
5. 计算并确认 测试点数 × limits.wall_ms ≤ 155000，用参考标程实测通过所有测试点并确认时空限制充裕后打包交付。
```
