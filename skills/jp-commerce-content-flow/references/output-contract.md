# 交付与验收契约

## PLAN_ONLY

- Product Truth Packet；
- Creative Strategy Kernel；
- Gallery/A+故事与信息架构；
- 完整Asset Set；
- Page Visual System；
- Evidence Mode；
- Production Handoff；
- 中文Review摘要与待确认项。

## CREATIVE_EXPLORE

- 按所需数量交付概念上不同的方向。未指定时优先给 1 个推荐和 2 个备选，明确要求大范围发散时再给 9–10 个或指定数量。
- 说明首选理由。多方向时选出最多 3 个推荐。
- 每个方向的主信息、构图、Proof、风险；
- 用户选择后的一份可执行单张Brief。

## PRODUCE / MVP / FULL_FLOW

- 当前范围每个Asset ID的候选、选择和状态；
- 最终日文文案；
- Gallery与A+资产；
- Whole-set Contact Sheet / Content Review；
- 素材来源和授权状态；
- 未解决的Claim与证据缺口。

## HARDEN

- 精确最终文件清单与SHA-256；
- Asset-to-Slot核对；
- 页面与交付状态；
- 单文件Content Review HTML；
- Desktop与390px Mobile验证结果；
- broken image、overflow、missing content、console error结果；
- Publish/Delivery结论和限制。

## 手机预览和局部修订

- 只给现有素材做手机预览时，标明固定框实际内容宽度。375px 外框置于 390px 或桌面窗口仅能证明该外框的展示情况。
- 对通用预览模块新建双端对照项目，create 和 check_browser.py 均加 `--responsive`，保存实际内容宽度和双端交互结果。固定框验收不接受为双端通过。
- 局部换图先保留旧导出，按实际显示顺序确认图位。更新后 verify，再运行预览模块 `scripts/compare.py 旧输出 新输出 --only A02 --expect 替换文件`。复查对应替代文字和新图授权。其他工程以各自原图、模块映射、样式和顺序同样比对。
- 正式 HARDEN 必须在精确交付物上独立验证。预览检查、单图指纹比对都不可替代正式内容的授权和全套验收。

## 状态词

- `READY_FOR_REVIEW`：可供人工审阅，不代表批准。
- `USER_APPROVED`：创意被接受，不代表文件证据与发布条件已满足。
- `PARTIAL_BUT_ACTIONABLE`：可继续部分工作，正式执行仍有限制。
- `BLOCKED`：缺少关键事实、Claim、素材、权限或运行时。
- `DELIVERY_READY`：当前约定范围的事实、创意、文件和QA均完成。

## 禁止虚假完成

- 未生成真实图片，不得用占位框说“视觉稿完成”。
- 未运行浏览器，不得说“移动端QA通过”。
- 未核对官方素材与授权，不得说“可正式发布”。
- 未确认价格、促销、评价数或库存时显示 `—` / `待确认`，不得使用Fixture值。
