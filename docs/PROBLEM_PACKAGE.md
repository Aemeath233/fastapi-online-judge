# 整题 ZIP 规范 V1

在「管理 → 题目管理 → 导入整题 ZIP」拖入文件，或点击上传区从本机多选。每个 ZIP 校验通过后立即发布一道题，默认出现在公开题库。需要私有时，在 `problem.json` 中写 `"visibility": "private"`。结果逐包展示，点击「编辑题目」可查看并修改题面、样例、语言和测试点。

已有草稿可在题目列表中勾选后批量发布。表头可全选本页，切换页码保留已勾选题目，每批最多 100 道。已发布题目的修订继续从详情页发布。

## ZIP 结构

可选 `attachments/` 放题面图片和可下载文件。支持 PNG、JPEG、GIF、WebP、PDF、TXT、CSV、ZIP，文件名仅含 ASCII 字母、数字、点、下划线及连字符（最长 80 字符）。目录下直接放文件，最多 10 个，单文件不超过 5 MiB，合计不超过 15 MiB。在 `statement.md` 中使用 `![示意图](attachment:diagram.png)` 或 `[下载说明](attachment:notes.pdf)`。

需要导入后自动加入精选题单时，先在「管理 → 精选题单」创建题单并复制其编号，再在 `problem.json` 中写 `"featured_list_ids": ["12", "34"]`。最多填 30 个不同编号，按字符串填写实际编号。省略该字段则不加入题单。不存在的编号会导致该题导入失败。个人收藏和私人题单不能通过题包指定。编号只在生成这些编号的站点有效。

```text
problem.json
statement.md
README.md           # 可选，供出题者和 AI 阅读
attachments/        # 可选，放供做题者查看的题面附件
  note.txt
tests/
  001.in
  001.out
  002.in
  002.out
```

- ZIP 根目录直接放置上述条目，避免再套一层目录。使用存储或 Deflate 压缩方式，保持未加密。
- `statement.md` 为 UTF-8 完整题面。用相邻的 `oj-sample-input` 和 `oj-sample-output` 围栏代码块定义一组样例，可再加 `oj-sample-note` 说明。可在不同位置写多组。使用正文样例时省略 `problem.json` 中的 `samples`。旧包仍可在 `problem.json` 放置样例，再用 `[[samples]]` 指定位置，或默认在文末显示。

- 数学公式支持 `$...$`（行内）和 `$$...$$`（单独一段）。例如 `可供$15$头牛吃$20$天` 与 `$a \le 10^9$`。需要显示美元符号时可写 `\$`，代码块照常显示原文。
- `tests/` 只放成对的 `.in` 和 `.out`。相同编号表示同一个测试点，使用 `001` 到 `999` 三位数字。按编号升序评测，可以跳号。每包至少一对，默认上限 500 对。空输入和空答案允许用零字节文件表达。
- `README.md` 用 UTF-8 编码，可从示例包原样保留或省略。它只作参考。服务端按测试文件名生成内部清单。题面附件里的 ZIP 只供下载，服务端不会解开它。整题包拒绝符号链接、目录别名、重复路径及规范外的文件。
- `problem.json`、`statement.md` 和 `README.md` 各不超过 256 KiB。默认 ZIP 上限 100 MiB、全部解压上限 512 MiB、单个测试文件上限 16 MiB、最多 2,000 个 ZIP 条目。单文件解压大小超过 1 MiB 时，另有 200 倍压缩倍率上限。

## problem.json 示例

```json
{
  "format_version": 1,
  "slug": "sum-two-integers-demo",
  "title": "两个整数的和",
  "difficulty": "easy",
  "tags": ["入门"],
  "featured_list_ids": [],
  "checker": "tokens",
  "allowed_languages": ["cpp17", "python3"],
  "limits": {
    "cpu_ms": 1000,
    "wall_ms": 3000,
    "memory_bytes": 268435456,
    "output_bytes": 4194304
  }
}
```

| 字段 | 规则 |
| --- | --- |
| `format_version` | 必填，整数 `1` |
| `slug` | 必填，匹配 `^[a-z0-9][a-z0-9-]{0,63}$`。编号占用时自动顺延。例如 `ssoier-3011` 会从 `ssoier-3012` 开始找空位，`sum-demo` 会尝试 `sum-demo-2`、`sum-demo-3`。导入结果显示实际编号，已有题目保留 |
| `title` | 必填，1–120 字符 |
| `input_spec_md`、`output_spec_md` | 可选的旧版分栏字段。完整题面已写在 `statement.md` 时省略 |
| `samples` | 正文未定义样例时必填，1–20 个对象。每项提供字符串 `input` 与 `output`，`explanation` 可选 |
| `hint_md` | 可选的旧版提示字段，可直接将提示写在 `statement.md` 的相应位置 |
| `difficulty` | 可选，`easy`、`medium` 或 `hard`，默认 `easy` |
| `tags` | 可选，最多 8 个标签，默认空 |
| `featured_list_ids` | 可选，最多 30 个不同的站内精选题单编号，例如 `["12", "34"]`。示例包留空以便在任何新站导入 |
| `checker` | 可选，`tokens` 按空白分隔比较，`exact` 按原始字节比较；默认 `tokens` |
| `allowed_languages` | 可选，支持 `cpp17`、`python3` 和 Linux 判题的 `java21`，至少选择一种且不得重复。省略时默认前两种 |
| `limits` | 可选，使用示例中的四个正整数字段，单位为毫秒和字节。省略的字段采用示例值，发布时按系统预算复核 |
| `visibility` | 可选，`public` 或 `private`，默认公开 |

配置拒绝未知字段与重复 JSON 键。转义换行时使用 JSON 的 `\n`。测试数据按文件字节保存，尤其注意 `exact` 下换行与空格也参与比较。示例仅在题面展示，测试集由 `tests/` 文件决定。

对应的 `statement.md` 示例

````markdown
给定两个整数 $a$ 和 $b$，求它们的和。

## 输入

一行两个用空格分隔的整数，均在 $-10^9$ 到 $10^9$ 之间。

## 输出

输出 $a+b$。

## 样例

```oj-sample-input
2 3

```

```oj-sample-output
5

```

```oj-sample-note
$2+3=5$。
```

## 提示

输入可能包含负数。

```oj-sample-input
-1000000000 1000000000

```

```oj-sample-output
0

```
````

## 评测限制和发布预算

配置中的限制按每个测试点计，单位为毫秒或字节。省略 `limits` 时采用下表默认值。

| 字段 | 默认值 | 发布允许范围 |
| --- | ---: | ---: |
| `cpu_ms`（CPU 时间） | 1000 | 100–60,000 |
| `wall_ms`（实际总耗时） | 3000 | 100–60,000 |
| `memory_bytes` | 268435456（256 MiB） | 1–1024 MiB |
| `output_bytes` | 4194304（4 MiB） | 1 KiB–64 MiB |

发布会检查整次提交的最坏运行时间。以本站当前配置计算，编译预留 **20 秒**，调度预留 **5 秒**，总预算 **180 秒**。正式测试点数取 `tests/` 下的输入输出配对数量。

```text
预计总秒数 = 20 + 测试点数 × wall_ms / 1000 + 5
预计总秒数必须 ≤ 180
即：测试点数 × wall_ms 必须 ≤ 155000
```

例如 `wall_ms=3000` 时最多 **51 个测试点**，`wall_ms=7500` 时最多 **20 个**。30 个测试点各 7500 ms 会按 250 秒计算，不能发布。若保留 30 个测试点，`wall_ms` 须至多 **5166 ms**，并用参考解实测确认够用。建议先合并重复或低价值的测试点，保留边界和能识别常见错误解的用例。

ZIP 结构最多允许 500 个测试点，发布时仍须同时符合上述时间预算。预算按最坏情况估算，参考解通常较快也不会减去这一预留。

## 可复制给 AI 的提示词

```text
请生成一道原创算法题，并交付一个可直接上传到 FastAPI OJ 的整题 ZIP。
完整遵守本页的整题 ZIP 规范 V1。ZIP 根放 problem.json、statement.md 和 tests/，可附这份 README.md。
题目主题、难度和规模按我补充的要求执行。题面使用中文，给出明确输入范围、输出要求和边界。
用一篇 Markdown 编排题面。把输入输出规则和样例都写在合适的位置，每组样例使用相邻的 oj-sample-input / oj-sample-output 围栏，说明可用 oj-sample-note。此时 problem.json 省略 samples。
用机器可读的 JSON 写配置，format_version 固定为整数 1，slug 使用小写编号。编号占用时导入器会自动顺延。
如果我给了精选题单编号，把这些编号作为十进制字符串写进 featured_list_ids 数组。未指定时留空或省略，不要编造编号。
需要图片或可下载文件时，放在 attachments/ 并用 attachment:文件名 在 Markdown 引用。正式测试数据仍只放 tests/。
在本地用参考解生成每一个 .out，复算公开样例。
测试集覆盖最小值、最大值、重复元素和能区分常见错误解的情况，按题意选择适用项。
打包前按测试点数 × wall_ms ≤ 155000 计算发布预算，并核对 ZIP 大小、测试文件大小和允许的语言环境。
保留有区分度的测试点，实测参考解满足 CPU、总耗时、内存和输出上限。
把参考解、生成器和题解单独交付给我。ZIP 内只放规定文件。
最后列出 ZIP 文件清单、测试点数量和你运行过的校验。
```

导入会核对结构、字段、文件配对、体积和发布条件。上传前应核对参考解与答案，确认公开样例和正式数据符合题意。
