# Commerce Insight Pack

## 最小结构

```yaml
pack_version: "1.0"
scope:
  market: JP
  channels: []
  product_or_category: ""
  variants: []
  decision: ""
  cutoff: ""
source_coverage: []
product_boundary:
  confirmed: []
  unknown: []
market_opportunity: {}
target_user: []
jobs_to_be_done: []
keyword_map: []
competitor_map: []
voc_themes: []
purchase_drivers: []
purchase_barriers: []
objections: []
claim_candidates: []
asset_inventory: []
asset_gaps: []
opportunities: []
risks: []
tests: []
creative_handoff: {}
need_confirmation: []
sources: []
```

## Creative Handoff

只交本次所需的场景、购买障碍、证据、候选方向和素材缺口。涉及评价时沿用追踪端的 jp-voc-handoff/1 或已核批次。按目标位置带上 batch_id、as_of、产品与市场、渠道覆盖、evidence_id、证据类别及 reuse_limit。索引没有原文或增量，先在授权批次中按 ID 核实再下结论。仅内部使用的内容不得传递原链、原句或背书。提问可引出 FAQ，不能当作故障。

`claim_candidates` 不是 `approved_claims`。内容生成仍必须回到Product Truth确认。

## 用户可读摘要

默认用中文先给：

1. 一句话判断；
2. 按决策影响选取至多 5 条有依据的结论，不凑数量；
3. 目标用户与购买场景；
4. 机会/风险；
5. 建议动作；
6. 数据限制；
7. 是否可进入内容制作。

## VOC 批次字段

- 把当前 `batch_id`、`as_of` 和 `source_coverage` 传入研究范围与覆盖表。每个来源的完整核验时间单列。部分覆盖下禁止沿用历史数字充当本次结果。
- 在内部按 `evidence_id` 关联原批次与 `sources`，需要原文时回查同一记录，不另存副本。只收到索引且无法定位时仅作线索。
- 每条 `voc_themes` 记录主题、证据 ID 列表、独立案例、限制、行动对象和验证方式。购前问题、未使用者、作者实测和买家体验分别分析。追评或转载引用原案例，不能按评论行累加人数。背景与品牌通稿不参与自然口碑统计。
- 跟踪端提供 product_deltas 时先核对其可比范围。只有 compared 可以报告可比增量，replay 是同批重放，不能报零新增。追评、转载、迟发现的旧帖及购前提问不算新使用案例。跨平台案例数不推算人数或故障率。
- 任何下游资产记录引用的批次、证据 ID 与结论标签。证据被修订或问题解决时仅重核引用它的结论。只给短报时不必额外交付机器文件。
