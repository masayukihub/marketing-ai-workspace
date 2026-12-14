# 项目数据、依赖与局部修改检查

目录：最小数据格式 → 实际命令 → 整篇视觉清单与核查 → 评审意见与局部修改计划。

`scripts/edm_project.py` 是可独立运行的辅助工具，不替代内部 EDM Generator，不更改其冻结 Runtime。Python 3.10+；数据和依赖检查只用标准库。图片字节检查使用可选 Pillow；没有 Pillow 时明确输出 `not_checked`，不会当作通过。

所有命令只读输入并把 JSON 报告写到 stdout，不联网、不写线上数据库、不创建批准、不发送 EDM。

## 最小数据格式

完整可运行示例：[project-input.example.json](../assets/project-input.example.json)。其中四封邮件、品牌、金额、日期与券码全部合成，不能直接发送。真实项目资料保存在项目目录；不要把客户资料、历史 Gmail 原文或真实优惠码添加到公共 skill 仓库。

顶层固定 `schema_version: 1`、稳定 `project_id`、非负整数 `revision`，以及以下六个列表。每项需要不重复的字符串 `id`：

| 列表 | 核心字段 | 用途 |
| --- | --- | --- |
| `products` | `name`, `model`, `color`, `bundle`, `source_ids` | 颜色与套装独立产品 ID；不适用可明确写 `none`。不靠产品名猜 SKU。 |
| `offers` | `product_id`, `channel`, `currency: JPY`, `msrp`, `price`, `tax`, `status`, `period`, `source_ids` | 同商品同价但渠道不同，也保留独立 offer ID。比较价另记 `regular_price`、`discount_basis` 与 `discount_source_id`。 |
| `coupons` | `code`, `amount_jpy`, `channel_scope`, `all_products`, `product_ids`, `audience`, `stacking`, `status`, `period`, `source_ids` | 记录适用对象、范围、时间和叠加规则，不推算未知券后价。 |
| `footers` | `copy`, `source_ids` | 多封邮件引用同一个 footer；修改可准确识别所有引用者。 |
| `issues` | `channel_scope`, `period`, `subject_options`, `modules` | 标题选项由 `subject` 和 `preheader` 组成；完整制作通常三组。 |
| `sources` | `url` 或 `file`, `status`, 可选 `approval_ref` | 记录可追溯来源；URL 不会被脚本自动抓取或认证。 |

`status` 为 `draft / tentative / confirmed / approved`。这是输入记录状态，不是程序签署。即使写入 `approved`，工具仍返回 `production_ready: false`；批准证据必须由人工核查，不能靠把字符串改成 approved 通过门禁。

`period` 格式：

```json
{"start":"2030-10-10T00:00:00+09:00","end":"2030-10-20T23:59:59+09:00","status":"tentative"}
```

暂定日期只能做内部设计。邮件 `period` 表示对外宣传的活动窗口，时区必填，起止时刻包含在内。活动与引用的优惠或券完全错期时拒绝，部分错期进入 `pending`，在对应位置标明适用时段并复核。程序不读取实际投递平台。

- 每封邮件填写如 `"send_at":"2030-10-10T08:30:00+09:00"` 的计划发送时刻。默认 `timing` 为 `live`，发送时活动、引用的对应优惠与券都须生效。缺发送时刻列待确认，跨时区按同一绝对时刻比较。
- 预告用 `"timing":"advance"`，发送须早于所预告的优惠起点，并保留人工核对项。若仅某张券尚未开始，只在该模块标记 `advance`，其他报价按即时使用检查。预告不得掩盖过期优惠。标题引用的价格、优惠也须检查。
- 受众分群用 `"audience_ids":["owners"]`，只登记群组名，无个人资料。邮件群组必须在券或受限报价的适用群组内。仅有文字资格描述时保留复核项。确定全体可用才填 `["*"]`。同一封含多家店时，模块可以用 `channel_scope` 缩窄渠道。若券只覆盖部分报价渠道，明确区分，优先拆分模块。
- 活动时间、发送时刻、渠道或分群变化后重新核验对应邮件的模块和标题。首次从旧版升级时，旧快照没有完整范围指纹，需要用原始旧项目重建并人工核对旧单；不可直接用新稿摘要覆盖。


每篇 `modules` 是有顺序的列表。模块 `id` 在该篇稳定且唯一，不用位置编号替代永久 ID；需要 `type`，可含 `product_ids / offer_ids / coupon_ids / source_ids` 与 `copy` 对象。产品卡显式引用价格 offer，而不是在文案里自行复制价格：

```json
{
  "id":"product-lock",
  "type":"product",
  "product_ids":["lock"],
  "offer_ids":["lock-market"],
  "coupon_ids":[],
  "copy":{"headline":"玄関から、毎日を心地よく。"}
}
```

**标题和预览文字中的具体价格、最大折扣、券，也必须声明依赖。** 可在 issue 顶层添加 `product_ids / offer_ids / coupon_ids / source_ids`，字段规则与模块相同；这些依赖计入 `header_hash` 与 `subject_hash`。Hero 涉及对应事实时，同样在 Hero 模块显式挂接，不因它不是产品卡就省略。程序不会扫描自然语言猜价格属于哪个商品；未挂接的事实无法自动推断影响，需人工补齐。

末尾模块必须引用共用 `footer_id`，例如 `{"id":"footer","type":"footer","footer_id":"common-footer","copy":{}}`。模块引用的 offer 必须属于其 `product_ids`，且渠道在邮件 `channel_scope` 内。单篇官网／乐天接力使用 `["official", "rakuten"]`，各卡分别引用各自渠道价格；不会自动把 Amazon 价格认定为其他渠道已确认价。借用价格占位必须设置 `reference_channel`（例如官网 offer 填 `reference_channel: amazon`）并保持 `draft / tentative`；跨渠道参考价标成 `confirmed / approved` 会报错。取得对应渠道正式证据后，更新来源与价格并移除参考标记。脚本无法从未标注的数据自动判断抄价来源。若 offer 已标 confirmed/approved、来源仍为 draft/tentative，或者 approved 事实只引用 confirmed 来源，保留 `pending`；状态标签不能抬高来源可信度。

价格缺失填 `null`，不得填 0。金额必须是正 JPY 整数，不接受浮点、字符串或布尔值。`tax` 为 `included / excluded / unknown`，非 included 列待确认。

- `msrp` 是建议零售价，`regular_price` 是同一渠道的通常价，`price` 是活动价。另记券后价，三者不得互相填补。用 `discount_basis` 指定实际标示的 `regular_price` 或 `msrp`，`discount_source_id` 指向本报价 `source_ids` 中支持该口径的已核来源。核对适用型号、渠道、税、时段与人群。以通常价比较时，建议零售价 12,000 円、通常价 10,000 円、活动价 8,000 円的折扣为 20%，节省 2,000 円。
- 三个新增字段都没有的旧数据仍可核算 MSRP 差额，`legacy_arithmetic_only: true` 下的数字仅供内部检查。补充任一新字段后，口径或来源不明时不回退到 MSRP。来源、范围或适用条件待核时，从消费者文案中去掉比较价、折扣与节省金额，可单独展示已核活动价。
- 工具用 Decimal 计算折扣，百分数四舍五入到两位。整数徽标单独向下取整，例如 19.99% 不能显示 20% OFF。`discount_percent` 高于未舍入值时报错。核算结果不证明比较价真实、符合平台要求或已获准对外使用。

优惠 `stacking` 为 `allowed / not_allowed / unknown`。缺码、缺额、未知叠加、未确认用户范围或草稿状态列待确认。`all_products: true` 表示该券在所列渠道适用全品，并不表示跨渠道全品。产品限定券填写 `product_ids`；错误映射会被拒绝。模块有报价时，券还必须至少匹配其中一个报价渠道，不能只靠邮件级渠道交集通过。一个模块含多个渠道报价时，仍需设计层明确券对应哪一渠道；工具不计算多券组合和全套活动资格。

## 实际命令

以下命令在本 skill 目录执行；也可使用脚本和 JSON 的绝对路径。重定向生成的报告应保存到实际项目目录，而不是 skill 目录。

```bash
python scripts/edm_project.py validate assets/project-input.example.json
python scripts/edm_project.py snapshot assets/project-input.example.json
python scripts/edm_project.py impact project-before.json project-after.json
python scripts/edm_project.py audit-visuals project.json visuals-manifest.json
python scripts/edm_project.py review-plan project.json review-comments.json --manifest visuals-manifest.json
python scripts/edm_project.py recheck project-before.json project-after.json review-comments.json
python -m unittest discover -s tests -p test_project_tools.py -v
```

- `validate`：`errors` 是结构/映射/数值错误；`pending` 是仍需确认的事实。`ok: true` 只代表没有结构错误，`needs_confirmation` 仍不允许正式发送。退出码 0 为结构检查完成、1 为检查不通过、2 为输入无法读取/处理。
- `snapshot`：输出每封的 `header_hash / subject_hash / module_order / modules[{id,hash}] / artifact_hash`。依赖包括模块实际引用的产品、offer、券、footer 和来源。单纯增加 revision 不制造内容变化。
- `impact`：比较两个同 `project_id` 的完整项目 JSON。区分模块新增/删除/修改、顺序变化、主题变化和邮件设置变化。修改一个 Amazon offer 只影响引用该 offer 的模块，不扩散到同价的官网 offer；共用 footer 影响全部引用者。涉及内容的邮件输出 HTML 待更新、整篇 AI 图过期。仅标题变化也会保守标记整篇视觉待复核，设计师可核查该信息是否实际入图。

## 整篇视觉清单与核查

`audit-visuals` 要求项目中每封都有 `ai_full_email` 条目；`html_render` 可以同时提供，但不当作 AI 创意稿。用于只检查一封时，应读取真实项目已划定的本轮交付范围，不能删除其他待交付篇目来制造完成状态。

Manifest 格式：

```json
{
  "schema_version":1,
  "entries":[{
    "issue_id":"01",
    "kind":"ai_full_email",
    "input_hash":"复制该篇当前 snapshot.artifact_hash",
    "module_ids":["hero","product-lock","product-light","reader-coupon","footer"],
    "files":[{
      "path":"visuals/01-full.png",
      "sha256":"真实图片文件 SHA-256",
      "width":1200,
      "height":6000,
      "module_ids":["hero","product-lock","product-light","reader-coupon","footer"]
    }]
  }]
}
```

`path` 必须是 manifest 所在目录内的相对文件路径，不允许越界或绝对路径。长图分段时，`files` 按阅读顺序排列，各段 `module_ids` 顺序拼接必须与整篇模块一致，含 footer，不得重复或漏项。若一个模块跨两段，仅在其开始的那段记录该模块 ID，视觉人工检查负责跨段完整性。

检查会读取本地图像字节、真实 SHA-256、栅格可读性和真实尺寸，同时核对当前依赖 hash 与有序覆盖。只有首屏、旧价格版本图片、缺文件、用文本冒充 PNG，都不能通过整篇 AI 交付检查。仅登记 `html_render` 时不能满足 AI 交付覆盖；工具不从像素识别生成来源，也无法识别人为把截图改标成 `ai_full_email`，须核对真实工具产出记录。

**这仍是文件与清单核查。** 图片内容是否真的呈现所列模块、日文是否准确、产品外观是否正确，需要逐图人工/视觉工具复核。`semantic_visual_review` 和 `browser_client_qa` 都保持 `not_checked`；不能用 metadata 覆盖声明冒充已经看过图片。

## 评审意见 → 局部修改计划

`review-plan` 只生成计划，不应用建议、不解决线上评论、不改变价格或 Claim 的批准状态。输入：

```json
{
  "project_id":"项目标识", "revision":1,
  "comments":[{
    "id":"comment-001",
    "issue_id":"01",
    "module_id":"product-lock",
    "kind":"text",
    "module_hash":"该模块当前 snapshot hash",
    "field":"headline",
    "before":"玄関から、毎日を心地よく。",
    "after":"玄関の小さな手間を、ひとつ減らそう。",
    "content":"希望利益点更具体"
  }]
}
```

文本修改限定模块 `copy` 内的顶层字符串字段，检查 `before` 与现稿、模块 hash 一致。跨字段、价格、产品规格或嵌套结构修改，需要主流程核对事实后更新项目数据，不由此命令直接落地。

图片评论使用 `kind: image`，同样填写模块 hash，并填写 `image_sha256`。`--manifest` 用于核对该图片 hash 属于当前项目版本；此命令本身不会读图片字节，需另外运行 `audit-visuals`。版本过期、模块消失或找不到图片时输出 `blocked`，先重新定位。

有效意见也只到 `ready_for_human_review`；传入 `approved: true / role: owner / send: true` 等字段不获得任何权限，不会自动批准新增卖点。执行人员需审阅建议并修改项目，然后运行 `impact`、更新受影响 HTML/图片、完成真实 QA。评论关闭不等于发送批准。

所有报告均包含：**不代表浏览器/邮件客户端 QA 或人工批准**。真实网站读写、具名审核与 ESP 发送属于其他已授权流程。


## 按原编号复审

审核端交接 `project_id`、原始 `revision` 和唯一编号 `comments`。兼容未标版本的旧单须先核对实际项目、原稿和指纹。新版调用 `recheck`，有图片批注时附 `--manifest 原版清单.json`。程序只读文件，输出改动范围和每个编号的定位结果。

| 结果 | 下一步 |
|---|---|
| invalid_baseline / missing_location | 原单基准不符或原位置消失，重新定位，不能自动结案 |
| original_text_remains | 旧句仍在，核实问题是否仍成立 |
| replacement_found / alternative_text | 对照新语境和相关位置，接受不同但正确的改法 |
| inspect_new_visual | 核对新图、清单和实际画面，不能用模块摘要代替检查 |

`ok` 仅指可定位。问题是否消除、发送与批准均由实际证据和具名决定确认。
