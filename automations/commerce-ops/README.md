# 独立站与营销效果离线检查

使用 Python 3.10+ 标准库，在本目录执行。输入限已授权、已脱敏的单品牌本地资料。输出到标准输出的 JSON 只供内部评审，不发送、不发布、不写回、不联网。勿将业务数据、生成报告和原始页面提交到仓库。退出码 0 表示已执行范围内无待审异常，1 表示 `review` 有待检查项，2 表示输入错误或范围不清。结果不能作为自动上线依据。

## 商品增量

```sh
python3 -B commerce_ops.py catalog current.csv candidate.csv --brand Demo --currency USD
```

输入采用 UTF-8 CSV，支持 BOM。每行使用下列 Shopify 传统导出列。其他表头需先映射。两个文件都要有表头，空店基线可只放表头。

- 必需列为 `Handle,Title,Variant SKU,Variant Price,Image Src`。同一商品按 Handle 分组，Title 可只填首行，变体 SKU 非空且唯一。每个商品至少有一张 HTTPS 图。纯附图行填 Handle 和 Image Src，可空置变体值。
- 选读 `Option1 Name`、`Option1 Value` 到第 3 组，以及 `Variant Compare At Price`、`Variant Image`、`Image Position`、`Source`、`Currency`。金额用无千分符十进制数，不自动换算。缺 Currency 时，以命令声明的单币种为准。
- 扩展列 `Brand` 每行都应与目标品牌一致。原始导出无此列时，先核实文件，再分别提供 `--current-brand Demo` 或 `--candidate-brand Demo`。有 Brand 列时，声明不能覆盖不符或空白记录。Vendor 不推断为品牌。
- 仅在本次规则已批准时加 `--minimum 300` 限制候选变体价格严格大于 300，或加 `--preferred-source A` 选择同 Handle、同组 SKU 的候选来源。数字和 A 均为演示。多源未指定、来源缺失或 SKU 集合不符时转人工复核。
- 候选文件中每个 Handle 提供完整的变体和图库。差异包括新增或更新、价格前后值、选项、图片地址指纹和图序。不同商品复用 SKU、同标题同图库、缺图、缺旧变体等会隔离待审。缺席的商品只计数。图库遗漏仅作提示，不自动删除。
- `candidates` 仅为变更清单，不可直接导入。未校验描述、物流、库存、使用授权、图片像素或地址可访问性。排除 `review` 中的问题后，仍须先备份、预览并复核目标店铺与实际写入范围。

## 本地站点

```sh
python3 -B commerce_ops.py pages export/ --expected variants.json
```

每次传入一个店铺的静态导出目录。`--expected` 文件示例为 `{"products/lamp/index.html":["101","102"]}`。按 HTML 路径列出期望的商品变体 ID 字符串。省略时不做变体匹配。解析 `select[name=id]` 内的选项、`input[name=id]` 和 `data-variant-id`。扫描 .html 内链接、片段和图片引用，缺失目标按页和行报告。外部链接只计数。懒加载、动态导航和 JS 变体选择需在候选站实测，静态结果不可替代浏览器验收。

## 营销效果与内部简报

```sh
python3 -B commerce_ops.py brief metrics.csv --brand Demo
```

最小演示输入如下。按已确认的相同统计来源、用户定义、转化窗口和时区整理 Definition、Attribution 字段。Start、End 使用同一时区的日期，含首尾两天。

```csv
Brand,Role,Start,End,Channel,Campaign,Creative,Audience,Definition,Attribution,Currency,Delivered,Views,Opens,Clicks,Orders,Revenue,Spend
Demo,baseline,2026-01-01,2026-01-07,EDM,Winter,A,New,unique-v1,click-7d,USD,100,,50,10,2,400,100
Demo,current,2026-02-01,2026-02-07,EDM,Winter,A,New,unique-v1,click-7d,USD,100,,52,8,1,220,100
```

EDM 以 Delivered 为分母，Opens 与 Clicks 用去重人数。KOL 以 Views 为分母，Clicks 采用同定义点击次数，留空 Delivered 与 Opens。可选指标未知时留空，零值直接填 0。外部已归因的订单、营收与支出须同一口径，不上传收件人、作者联系方式或订单明细。

只有同品牌、渠道、活动、素材、人群、统计定义、归因和币种下，每组恰有一条 baseline 和 current，且两期同长度、先后不重叠，才输出 `ratio_delta`。比率差 0.01 对应 1 个百分点，营收支出比差按倍数计算。核实漏报、时间窗和样本量后再阅读 `next_checks`，最多展示三项待验证建议。不能根据这些观测认定增量收益或因果关系。

## 验证

```sh
python3 -B -m unittest -v test_commerce_ops
```

合成用例包含 775 商品、单项价格变更和重复运行。计时只覆盖本地两次 CSV 比较，不包含图片下载、实际商品导入、线上测试或人工审查。

## 各类专项核验

- [跨商品 SKU 复用与标价](SKU_AUDIT.md) 按商品对合并复核任务。重名或价差只构成核验线索。
- [历史 EDM 比率](LEGACY_EDM.md) 识别分母、缺列和多解。切勿将总次数直接当作人数。
- [动态页面检查](DYNAMIC.md) 用脱敏页面验证桌面、手机、变体及图片。合成用例通过不能证明线上店铺已验收。

## 效率复测

对同一品牌、相同观察期的配对工作，至少覆盖 20 个同范围案例再估算趋势。以匿名 case 去重，每行填人的实际投入分钟，计入审批、返工和处理异常。不要读取私有聊天或将实际数据存进仓库。示例为虚构数据。

```csv
case,same_scope,qa_ok,old_minutes,new_minutes,old_tokens,new_tokens,old_revisions,new_revisions
demo-001,yes,yes,25,14,,,2,1
```

运行 `python3 effort.py measured.csv --maintenance-minutes 30`。同币种下可同时指定 `--hourly-value` 和 `--added-cost`，给出扣除新增服务费的等效工时价值。不可将此结果当作现金收益。未记录的词元和返工次数留空，计算器只汇总配对完整的计数差值。存在范围不匹配、工时缺失或质量退步时，保留诊断并停止宣称净节省。只处理本期实测样本，不自动外推全年。
