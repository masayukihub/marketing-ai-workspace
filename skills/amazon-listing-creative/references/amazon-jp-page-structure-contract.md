# Amazon.co.jp Page Structure & Rule Contract

目的：先确定真实 Amazon 内容位置和平台边界，再做创意。不得把内部 Review Site、竞品页面或历史模板当成 Amazon 官方固定版式。

## 1. Rule Classification

每条规则必须标记一种类型：

- `PLATFORM_HARD_RULE`
- `AMAZON_OFFICIAL_BEST_PRACTICE`
- `ACCOUNT_DEPENDENT`
- `CATEGORY_DEPENDENT`
- `INTERNAL_DESIGN_STANDARD`

动态规则在正式交付前重新核对 Amazon 官方 / Seller Central，记录 `checked_at / source / market`。

## 2. PDP Structure Map

至少识别：

1. Product Title
2. Main Image
3. Secondary Gallery
4. Variation
5. Bullet Points / 商品仕様
6. Price / Offer / Buy Box（平台区域，只做位置意识）
7. Product Description
8. Brand Story
9. Basic / Premium A+
10. Comparison
11. Account-dependent Video / Carousel / Hotspot / Q&A
12. Reviews / Q&A 等平台区域

并不是每个区域都由本 Skill 生产。

## 3. Main Image

主图是 Compliance-first Asset。JP 官方公开资料要求纯白背景（RGB 255/255/255）、准确展示实际售卖商品、主体充分占据画面；正式交付时重新核对类目 Style Guide。

主图禁止把营销文案、Icon、箭头、装饰 UI、场景背景、边框、水印、色块或非售卖组合配件当作创意元素。没有准确 Product Layer 时不得生成“近似正式主图”。

## 4. Secondary Gallery

JP 官方公开资料区分 1 张 Main Image 与最多 8 张 Sub-images。内部可用 G01–G09 Story Framework（主图 + 8 副图）规划，但必须标记为 `INTERNAL_DESIGN_STANDARD`，不能称为 Amazon 固定故事顺序。

Gallery 主要负责快速购买判断：Hero Benefit、Mechanism、Proof、Scenario、Fit、Installation、Compatibility、Objection、Ecosystem 等。

## 5. Title / Bullet Coordination

Title 和 Bullet 是动态平台/类目规则，正式交付前复核。图片不应机械复制 Bullet；Bullet 负责文字确认，Gallery 负责视觉证明。

## 6. A+ Capability

生产前建立：

```yaml
amazon_capability:
  basic_aplus: CONFIRMED | UNAVAILABLE | UNKNOWN
  premium_aplus: CONFIRMED | UNAVAILABLE | UNKNOWN
  brand_story: CONFIRMED | UNAVAILABLE | UNKNOWN
  video: CONFIRMED | UNAVAILABLE | UNKNOWN
  carousel: CONFIRMED | UNAVAILABLE | UNKNOWN
  hotspot: CONFIRMED | UNAVAILABLE | UNKNOWN
  qa: CONFIRMED | UNAVAILABLE | UNKNOWN
  comparison: CONFIRMED | UNAVAILABLE | UNKNOWN
```

Amazon 官方公开资料显示：Basic A+ 可使用最多 5 个模块；Premium A+ 需满足资格并可使用最多 7 个模块，支持更大图片、Video、Hotspot、Carousel、Q&A、增强 Comparison 等。账号能力为 UNKNOWN 时只能做候选结构。

## 7. Brand Story

Brand Story 是独立品牌区域，用于品牌起源、价值、使命、产品线与品牌关系；产品级技术内容主要留给 Gallery / A+。

## 8. Comparison

内部跨品牌研究与正式页面 Comparison 必须分离。正式 A+ Comparison 按当前模块能力和政策生成，优先帮助用户在同品牌产品中选择。

## 9. A+ Compliance Lint

至少检查：Price/Promotion、Free/Discount、强购买 CTA、Shipping、Warranty/Satisfaction、Unsupported Superlative/No.1、Time-sensitive wording、Unsupported third-party quote、Watermark、Poor image quality、Unreadable text、Unsupported comparison claim。

发现即 `BLOCK` 或 `NEED_REVIEW`，不得自动进入正式生产。

## 10. Fidelity Preview

Review Site 必须区分：

- `AMAZON_FIDELITY_LAYER`
- `INTERNAL_REVIEW_LAYER`

Fidelity Layer 至少模拟 Product Header、Main/Gallery、Title、Bullets、Variation/Offer 占位、Brand Story、A+、Comparison 的真实关系；内部批注和审批 UI 单独存在。
