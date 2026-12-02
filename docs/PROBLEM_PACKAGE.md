# 整题 ZIP 规范 V1

在「管理 → 题目管理 → 导入整题 ZIP」拖入文件，或点击上传区从本机多选，选中后自动导入。每个 ZIP 对应一道题，结果逐包展示。点击成功项的「查看草稿」可以检查题面、样例、语言和测试点。

审核完后，在题目列表筛选草稿并勾选。表头可全选本页，切换页码保留已勾选题目。也可将每页条数切到 100，整页处理。点击「批量发布」后选择保留原可见性、全部公开或全部私有。每批最多 100 道，失败项会保留草稿并显示原因。已发布题目的修订继续从详情页发布。

## ZIP 结构

```text
problem.json
statement.md
tests/
  001.in
  001.out
  002.in
  002.out
```

- 直接压缩这三个条目，ZIP 根目录必须有 `problem.json` 和 `statement.md`。使用常见的存储或 Deflate 压缩方式，保持未加密。
- `statement.md` 为 UTF-8 题面正文。输入格式、输出格式与可公开展示的样例放在 `problem.json`。
- `tests/` 只放成对的 `.in` 和 `.out`。相同编号表示同一个测试点，使用 `001` 到 `999` 三位数字。按编号升序评测，可以跳号。每包至少一对，默认上限 500 对。空输入和空答案允许用零字节文件表达。
- 包内只放配置、题面和测试输入输出。服务端按文件名生成内部测试集清单。脚本、图片、嵌套压缩包、符号链接、目录别名和重复路径会被拒绝。
- `problem.json` 和 `statement.md` 各不超过 256 KiB。默认 ZIP 上限 100 MiB、全部解压上限 512 MiB、单个测试文件上限 16 MiB。

## problem.json 示例

```json
{
  "format_version": 1,
  "slug": "sum-two-integers-demo",
  "title": "两个整数的和",
  "difficulty": "easy",
  "tags": ["入门"],
  "input_spec_md": "一行两个空格分隔的整数 a 和 b，均在 −10⁹ 到 10⁹ 之间。",
  "output_spec_md": "输出一行，包含整数 a+b。",
  "samples": [
    {
      "input": "2 3\n",
      "output": "5\n",
      "explanation": "2 加 3 等于 5。"
    }
  ],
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
| `slug` | 必填，站内唯一，匹配 `^[a-z0-9][a-z0-9-]{0,63}$`。同编号导入会拒绝，已有题目保留 |
| `title` | 必填，1–120 字符 |
| `input_spec_md`、`output_spec_md` | 必填，非空 Markdown 文本 |
| `samples` | 必填，1–20 个对象。每项提供字符串 `input` 与 `output`，`explanation` 可选 |
| `hint_md` | 可选，给参赛者看的提示 |
| `difficulty` | 可选，`easy`、`medium` 或 `hard`，默认 `easy` |
| `tags` | 可选，最多 8 个标签，默认空 |
| `checker` | 可选，`tokens` 按空白分隔比较，`exact` 按原始字节比较；默认 `tokens` |
| `allowed_languages` | 可选，支持 `cpp17`、`python3` 和 Linux 判题的 `java21`，至少选择一种且不得重复。省略时默认前两种 |
| `limits` | 可选，使用示例中的四个正整数字段，单位为毫秒和字节。省略的字段采用示例值，发布时按系统预算复核 |
| `visibility` | 可选，整题导入只接受 `private`，默认私有 |

配置拒绝未知字段与重复 JSON 键。转义换行时使用 JSON 的 `\n`。测试数据按文件字节保存，尤其注意 `exact` 下换行与空格也参与比较。示例仅在题面展示，测试集由 `tests/` 文件决定。

## 可复制给 AI 的提示词

```text
请生成一道原创算法题，并交付一个可直接上传到 FastAPI OJ 的整题 ZIP。
完整遵守本页的整题 ZIP 规范 V1。ZIP 根仅包含 problem.json、statement.md 和 tests/。
题目主题、难度和规模按我补充的要求执行。题面使用中文，给出明确输入范围、输出要求和边界。
用机器可读的 JSON 写配置，format_version 固定为整数 1，slug 使用未占用的小写编号。
在本地用参考解生成每一个 .out，复算公开样例。
测试集覆盖最小值、最大值、重复元素和能区分常见错误解的情况，按题意选择适用项。
把参考解、生成器和题解单独交付给我。ZIP 内只放规定文件。
最后列出 ZIP 文件清单、测试点数量和你运行过的校验。
```

导入会核对结构、字段、文件配对和体积。发布前还应核对参考解与答案，确认公开样例和正式数据符合题意。
