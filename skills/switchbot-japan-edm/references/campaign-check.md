# 对照日本活动清单核价

同一活动同时有活动清单和 [EDM 项目](project-data.md) 时，先在活动端运行 `python3 scripts/campaign_check.py ledger.json`，再在 EDM 端运行以下命令。两份文件保留在项目私有目录。这里只读取输入的 JSON，不打开来源，不写回，不发信。

```sh
python3 scripts/edm_project.py validate project.json
python3 scripts/check_campaign.py ledger.json project.json
```

## 两边如何对应

| 活动清单 | EDM 项目 |
| --- | --- |
| `brand`、`project`、`market` | 顶层明确填 `brand`、`project_id`、`market`，逐项相同且市场为 `JP`。样例分别标记 `synthetic: true` 和 `synthetic_example: true`。 |
| 产品 `sku`、`variant`、`bundle` | 在产品上补同一套稳定的 `sku`、`variant`，保留 `bundle`。不从商品名、型号、颜色或排序猜对应关系。 |
| `medium` 为 `EDM` 的模块引用 `offer_id` | 报价补 `campaign_offer_id` 指向活动报价 ID。标题与模块仍用本地 `offer_ids`、`product_ids`，报价各自通过 `product_id` 关联本侧产品。 |
| 报价 `audience` 为单个群组 ID | 报价 `audience_ids` 填相同 ID 的单元素列表。邮件填实际目标 `audience_ids` 和带时区的 `send_at`。仅已确认全员可用时，两侧分别用 `*` 和 `["*"]`。多群组映射需另核。 |
| `channel`、`currency`、`tax`、`msrp`、`price` | 分项匹配购买渠道、币种、税口径和正整数日元建议零售价与活动价。非含税价保留待核。 |
| `regular_price`、`discount_basis`、`discount_source_id` | 两端分别核对通常价和比较口径（`regular_price` 或 `msrp`）。任一端声明通常价时两端都要有同一金额。来源 ID 可不同，各自指向已批准证据，邮件侧须列入本报价 `source_ids`。 |

两端均无这三个字段的旧报价仍可比对 MSRP 和活动价。只要一端新增了比较信息，另一端缺口径或来源时都要待核。不能用 MSRP 填补通常价。跨表一致不代表折扣可写入消费者文案，仍须依[比较价核验](project-data.md)复核实际标示依据。

活动产品、报价及其来源需已有批准记录，来源带 `revision`、`evidence_ref`。EDM 报价及关联来源需已批准，来源有 `file` 或 `url` 及 `approval_ref`，报价时段为 confirmed 或 approved。证据不足时保留原状态，列出待核位置。不可为通过检查补造批准或修改状态。

起止和发送时刻均须写到整秒并带时区。按同一绝对时刻比起点。活动的排他终点必须恰好比 EDM 报价的包含终点晚一秒。合成示例中，活动 `2030-12-06T00:00:00+09:00` 对应 EDM `2030-12-05T23:59:59+09:00`。复制终点、只写到分钟、带小数秒都须复核。检查以计划发送时刻判断是否过期，预告仍须人工审核。

## 如何读结果

退出码 0 仅表示已声明、已引用的报价字段相符。1 表示有差异或待核，按 `findings` 中的邮件、标题或模块及报价 ID 定位，缺少任何可核报价也返回 1。2 表示输入无效。两端示例属于不同项目，不应配对。独立合成用例可用 `python3 -B -m unittest discover -s tests -p test_campaign_bridge.py` 运行。

跨表检查按报价 ID 关联，不假设活动模块与邮件模块一一对应。未引用的报价、同范围重叠冲突、声明之外的文案、折扣、券与叠加、邮件宣传窗口、真实来源和最终批准仍需按两端原流程核验。即使返回 CONSISTENT，也要处理两端的待核项，不能据此发送或发布。
