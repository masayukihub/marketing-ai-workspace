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

只传递下游制作需要的目标用户与场景、购买任务与矛盾、购买驱动和障碍、关键词意图、竞品表达空位、有证据的Proof机会、素材缺口、候选信息层级和禁止升级为事实的推测。

`claim_candidates` 不是 `approved_claims`。内容生成仍必须回到Product Truth确认。

## 用户可读摘要

默认用中文先给：

1. 一句话判断；
2. 最重要的5条证据结论；
3. 目标用户与购买场景；
4. 机会/风险；
5. 建议动作；
6. 数据限制；
7. 是否可进入内容制作。

## VOC 批次字段

- 把当前 `batch_id`、`as_of` 和 `source_coverage` 传入研究范围与覆盖表。每个来源的完整核验时间单列。部分覆盖下禁止沿用历史数字充当本次结果。
- 将跟踪模块的 `evidence` 按 `evidence_id` 写入 `sources`，保留产品、渠道、店铺、review_id、case_id、source_url、excerpt、kind 及日期。仓库证据也按此方式映射，回查原文，无法定位的只作线索。
- 每条 `voc_themes` 记录主题、证据 ID 列表、独立案例、限制、行动对象和验证方式。购前问题、未使用者、作者实测和买家体验分别分析。追评或转载引用原案例，不能按评论行累加人数。背景与品牌通稿不参与自然口碑统计。
- 任何下游资产记录引用的批次、证据 ID 与结论标签。证据被修订或问题解决时仅重核引用它的结论。只给短报时不必额外交付机器文件。
