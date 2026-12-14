---
name: jp-commerce-content-flow
description: 规划或创作日本电商商品详情页、日亚 Listing、Gallery、A+／EBC、单张商品图与正式内容评审 HTML，兼容 Amazon Japan PDP Generator、Amazon Listing Creative、JP Commerce Creative Flow。只在已明确的商品页项目中接续“下一步”。已有图仅替换预览交给 Amazon 手机预览。普通官网、Shopify 改版、邮件、无载体的日语润色不触发。
---

# 日本电商内容生成

先定位用户要改变的成品。原项目、品牌和已确认内容优先。仅“继续”时，依据正在讨论的任务判断，不把官网改版、邮件、视频项目切换为日亚 Listing。

## 按范围启动

- 只翻译或压缩现有文案，直接给可用日语。保留型号、限定、数字与已有命名，不启动整套制作。出现新主张、价格或正式素材时只核对相关来源。
- 用户给了新图只要求替换预览或检查手机效果，交给 $amazon-generic-mobile-preview 处理现有工程。要重做图里的信息、文案或构图时由本入口负责，改好后才按需交给预览。既有图位与素材 ID 分开核对，不顺带改同款其他页面。
- 只要创意方向，按要求给数量。没有指定时优先给一个推荐方案和两个真正不同的备选，说明主卖点、实拍动作或证明、构图和风险。已锁定方向直接深化，除非用户明确要发散。
- 需要完整交付时按下述阶段走。把用户已给的日版资料、来源版本、渠道、型号、套装、确认状态和未决项作为同一组依据。对照旧版时只列变化及受影响图位，证据更新才重新打开相应结论。

任务指向现有仓库项目时，先运行 `project-context-resolver`。只消费 Amazon/Design/Visual Context Package 返回的 Product Truth、Decision、Approved Claim、Visual Context/Profile/Freeze 与 Asset 指针。`project.yaml` 用于导航和审批，`project-context.yaml` 仅提供视觉输入。

按需读取[能力地图](references/capability-map.md)定位旧任务。[内部组件](references/internal-components.md)和[运行时契约](references/runtime-contract.md)用于正式项目与实际生产。进入 Planning、Visual Production 或继续既有视觉项目时读取[视觉约定](references/visual-router-integration.md)。交付与完成条件见[验收要求](references/output-contract.md)。

## 选择执行模式

- `FULL_FLOW`：从来源到完整Gallery、A+、HTML和QA。
- `MVP`：按用户指定的市场、渠道、Offer和少量资产跑通正式流程，不擅自扩展范围。
- `PLAN_ONLY`：只完成产品理解、消费者策略、故事顺序和Production Handoff。
- `CREATIVE_EXPLORE`：针对一个信息点探索不同视觉方向，不生产完整页面。
- `PRODUCE`：从已批准Handoff逐张制作正式候选。
- `LOCAL_REVISION`：只修改指定资产和元素，锁定其他内容。
- `RESUME`：从当前正式状态继续，不从头重做。
- `HARDEN`：验证最终文件、组装单文件HTML并完成PC/移动端QA。

在已确定的电商商品页项目里，用户说“继续”“下一步”“go”时，读取当前项目状态并进入下一必要阶段；不要重复上一轮理论、重新发散或重做已批准资产。

## 固定流程

```text
Source Intake
→ Product Truth
→ Commerce Insight Handoff
→ Project Visual Resolution
→ Planning
→ Human Review
→ Visual Production
→ Whole-set Review
→ Hardening / Evidence Audit
→ Standalone HTML / Delivery QA
```

### 1. Source Intake

读取用户指定的飞书、工作区、Product Knowledge、官方资料与产品素材。真实工具未返回内容时不得声称已读取。记录来源、更新时间、产品/变体/套装和适用范围。

沿用本轮明确授权的范围及决定。产品事实依据有效的 Product Knowledge、当前官方来源和已批准的项目记录。接收 Campaign 的已核定活动表时按 SKU / 套装、渠道、人群、有效时段及时区核对，保留记录 ID、来源、版本、审批和限制条件，无需再次录入。SwitchBot 日本有缺口时只核存疑事实及关联图位，按环境使用仓库 product-knowledge 或可用的 $jp-product-knowledge。本轮补充信息与正式记录不一致时逐项列出冲突，回交活动负责人或产品资料负责人。只暂停冲突项及依赖它的素材。聊天记忆、竞品页面、评论、旧生成物和 AI 推断都不能覆盖产品事实。

### 2. Product Truth

生成并锁定 Product Truth Packet，至少区分：

- Product / Variant / Bundle / Offer；
- Confirmed Specs；
- Approved / Unapproved Claims；
- Compatibility / Installation；
- Target User / Scenario；
- Price / Promotion；
- Available Assets / Asset Rights；
- Forbidden Claims；
- Unknown / Conflict / Need Confirmation；
- Sources。

缺少关键事实时返回 `BLOCKED` 或 `PARTIAL_BUT_ACTIONABLE`，不要用更好看的文案补齐。

### 3. Commerce Insight Handoff

优先接收 $jp-commerce-insights 的 creative_handoff。来自评价的选题按 batch_id、evidence_id、型号、覆盖和引用限制追溯。仅内部的线索可以引出待证问题，不放原句、背书或承诺。没有洞察且需要研究时只补最小范围，不重复抓取或再发起商品页制作。

研究结论和Claim Candidate不能自动升级为Approved Claim。

### 4. Project Visual Resolution

Visual Router 是共享内部能力，不是新的用户入口。进入 Planning / Visual Production 前按以下顺序执行：

```text
resolve_project
→ load_visual_freeze
→ load_accepted_project_visual_planning_decision_if_no_approved_freeze
→ load_visual_profile
→ visual_router_if_needed
→ apply_channel_adapter
→ continue_existing_flow
```

- `project-context.yaml` 只保存产品、市场、渠道、目标用户、定位、信息复杂度、素材状态与视觉原则，不写死具体 Pattern。
- 存在有效人工批准 `visual-freeze.yaml` 时默认继承，不重新问用户视觉方向。
- 没有有效 Approved Freeze 时，读取 Project Manifest 指向的 Accepted Project Visual Planning Decision。其 `reask_visual_direction=false` 只锁定项目 Visual DNA、渠道 Intent、Recipe Core 与条件模块政策；不得锁定最终 Layout、Template、文案、素材或 Claim。
- Freeze 不可用或不存在时，运行 `visual-system/routing/visual_router.py` 生成 `visual-profile.yaml`，默认采用最高匹配 Pattern。
- 只有 Top 1 / Top 2 过近、Brand Fit 不达标、必需素材不满足、Pattern 未验证、Freeze 冲突或用户明确探索时进入 Human Review。
- Channel Adapter 只把共享 Pattern 映射到 Amazon Gallery/A+ 与已注册模板原语，不能修改 Product Truth、Claim、正式产品层或已批准资产。
- 任何路由结果都不得绕过 Product Truth、Human Review、Claim Gate、Product Layer、Hardening 或 Mobile QA。

### 5. Planning

完成目标用户、JTBD、购买障碍、核心承诺、Reasons to Believe、信息层级、Gallery/A+分工、完整资产集合、Page Visual System和Evidence Mode。

坚持：

- 一张图只回答一个主要购买问题；
- Gallery负责快速判断，A+负责解释、证明、适配和异议消除；
- 同一艺术方向不等于重复构图；
- 不按Feature数量机械加图；
- 不复制竞品文案、图片、Trade Dress或完整Layout。

输出可审核的Story/Content Review并暂停。用户批准后锁定资产ID、顺序、主信息和日文文案。

### 6. Visual Production

正式制作一次只生产一个 Asset ID，按已批准的 Handoff 和当前 Asset Packet 独立验收。批量替换现有图仅属于预览。已接入 $brand-visual-director 时向其提交当前获准图位、锁定元素、素材、批准参考与文案，不传整份研究或内部审批记录。收回同一图位版本后检查与相邻图的连续性。需要手机预览时将已确认的版本、Asset ID、G/A 图位、文件及替代文字交给 $amazon-generic-mobile-preview，取回具体图位差异和实测结果，原项目统一交付。

三层素材规则：

```text
Official Product Asset = Product Layer
AI / Stock / Lifestyle = Scene Layer
HTML / CSS / SVG = Graphic Layer
```

禁止AI生成、重画或改变正式SwitchBot产品本体、Logo、精确UI、日文文字、参数表和技术标注。AI只可生成不含产品、Logo、文字和UI的场景层；最终文字使用程序化排版或真实素材。

用户选择某一候选后，锁定精确候选和文件。除非用户明确说“重做”“修改这张”或“换版本”，不得静默替换。

### 7. Whole-set Review

完成当前范围后生成Contact Sheet或整页Review，检查：

- 故事和购买决策顺序；
- 场景/构图/明暗/产品比例节奏；
- 产品外观一致性；
- 日文自然度与手机端可读性；
- Claim与证据；
- Gallery/A+重复；
- 当前资产集合是否完整。

局部问题只重开最小必要资产，不默认整套重做。

### 8. Hardening 与交付

对精确最终文件重新计算物理信息和SHA-256，核对来源、批准对象、Asset-to-Slot、尺寸、格式、嵌图、移动端、交互和页面完整性。文件名或旧状态不能替代真实验证。

默认Demo交付为一个可独立打开的单文件HTML：图片内嵌、CSS/JS内联、PC和390px移动端可阅读。未实际完成浏览器验证时，不得声称Carousel、移动端或交互QA已通过。

## 用户沟通方式

默认用中文，避免把用户淹没在技术状态中。优先给本轮成品或修改后的稿件，补充必要的待核项和下一步。只改一处时无需输出项目报告。

只有 `BLOCKED`、`PARTIAL` 或用户要求审计时，才展开Gate、Hash、Provenance和详细状态。

面向日本市场的消费者文案使用自然、简洁的日语；关键文案同时给中文含义。公司名统一写 `SWITCHBOT株式会社`，产品名采用 `SwitchBot + 产品名`，日语中的hub写「ハブ」。

## 运行时与GitHub边界

先核验营销工作区正式版本及兼容模块，再按 [运行时契约](references/runtime-contract.md) 解析已登记的 `masayukihub/jp-commerce-creative-flow` 与 SwitchBot JP Overlay。`amazon-japan-pdp-generator` 可作为旧模板/渲染兼容层，`amazon-listing-creative` 可作为单张创意探索方法，但两者不得绕过主Flow的Product Truth、人工Review、Evidence和Hardening边界。

如果运行时、模板或验证脚本不在当前工作区：

1. 仍可完成来源整理、Product Truth、策略和可审核Brief；
2. 明确标记实际渲染或自动QA为 `BLOCKED_RUNTIME_MISSING`；
3. 不用通用HTML或AI图片假装正式Flow已经跑完。

公开GitHub只保存通用规则、Schema、脚本、空模板和合成Fixture。未发布产品事实、价格、审批、飞书快照和正式产品素材不得提交到公开仓库。

## 完成条件

按 [output-contract.md](references/output-contract.md) 验收。Creative Approval不等于Publish Ready；只有事实、Claim、素材授权、日文、文件、页面和移动端验证均满足当前交付范围时，才可标记完成。

## 本轮验收

按批准的 Asset ID 与实际展示图位复核日文、素材版本及证据。仅替换预览时只核变动位置与其余部分是否保持原样。未经实测的视口单列。

正式项目的上下文缺失、过期或状态不明时，仅做只读核对、来源刷新和待审材料。只说明实际执行的检查和未决项。内部核验不授予正式写入、发送或发布权限。
