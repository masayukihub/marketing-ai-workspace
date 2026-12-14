# 日本 EDM 生产方法与兼容映射

## 1. 产品角色与位置

| 角色 | 典型证据 | 推荐位置 |
|---|---|---|
| 流量主力 | 高销量、广泛认知、点击吸引力强 | 主题匹配时进入 Hero 或首张主卡 |
| 营收主力 | 销售额或客单贡献高 | Top 3 或主解决方案 |
| 战略新品 | 新品或业务优先级高 | 主推位置，配简短教育 |
| 场景搭档 | 与主品构成完整场景 | 同一方案模块，不单独堆砌 |
| 次级补充 | 相关但优先级较低 | 紧凑 2×2 网格或末段 |
| 移除 | 主题弱或信息不确定 | 不进入主邮件 |

销量与销售额冲突时，不要盲目平均排名。先说明各产品的商业角色，再以 Campaign 的唯一任务作为决胜条件。

## 2. 历史模板优先规则

历史模板只提供已经验证的结构、节奏和模块关系，不能继承旧价格、旧日期、旧产品、旧 Claim 或过期链接。

推荐匹配维度：

- Campaign 类型与阶段；
- 产品数量和角色组合；
- 是否促销、教育、UGC、场景或 Last Call；
- Hero、CTA、信息密度和期望长度；
- 可用素材类型；
- Desktop/Mobile 证据等级。

匹配后把结构表达为：

`Formula → Section → Module → Content Slot`

原则：

- 优先复用已经验证的 Formula、Module 和 Visual Rhythm。
- 只在职责或信息层级变化时调整结构，不因单次文案长度随意增加模块。
- 新结构先标记 Candidate，经人工 Review 后才允许进入正式模板库。
- Test、Duplicate、Metadata-only、Reject 和 Anti-pattern 不能作为核心视觉模板。
- Mobile 证据不足时，规则只能作为 Experimental，不得假装已验证。

## 3. 结构与密度

- 长度依内容任务而定：提醒可短，完整大促可包含十个以上商品。通过主次模块控制阅读路径，不把四到五屏或固定商品数当作硬限制。
- 模块之间留白；模块内的 Label、标题、图片、Copy、价格和 CTA 保持视觉聚合。
- 主推产品使用一张大卡或最多三张重点卡，再进入次级网格。
- 每张产品卡只保留一个主要利益点；次要参数移到图标行、对比表、LP 或省略。
- 重复同一目的或 CTA 的模块应合并。
- 不缩小字体、不盲目加列来解决密度问题。

## 4. Campaign 适配

### Teaser

- 强调期待、品类、时间和 Wishlist/Preview 行为。
- 不提前泄露尚未批准的全部优惠，也不制造虚假紧迫感。

### Sale Launch

- 首屏放最强的已确认利益和最清晰购买路径。
- 主推主题匹配、转化潜力和库存确定性高的产品。
- 先解释 Sale，再进入次级品牌故事。

### Category/Solution

- 从日本用户熟悉的问题或生活场景切入。
- 展示完整方案，不堆叠无关 SKU。
- 用场景标签加快扫描。

### Reminder

- 提供新的角度、场景、产品组合或可信证据。
- 不只替换日期后重复发送 Launch 版。

### Last Call

- 使用真实截止时间和剩余购买机会。
- 优先成熟的流量/营收主力和最强已确认 Offer。
- 缩短教育内容，并重复同一主目的地，而不是增加新的 CTA 分支。

## 5. Copy 模式

### Subject / Preheader

- 完整新邮件提供三组可选组合并推荐一组；局部文案修订不必重写全部主题。
- Subject 按任务选择生活问题、机型差异或已核实利益。只有真实临期活动才强调紧迫感。
- Preheader：补充品类、时间或 Offer 细节，不重复 Subject。

### Hero

1. 短 Campaign/利益标题；
2. 一句连接日常生活的说明；
3. 促销时写已确认期间或截止时间，常青内容聚焦用户疑问。
4. 围绕一个主动作。教育型邮件可先回答关键顾虑，再给按钮。

### 产品卡

1. `SwitchBot + 正式产品名`；
2. 一个结果导向的利益句；
3. 有优惠时列已确认的活动价。按[项目数据](project-data.md)分别核对通常价和 MSRP，只有明确比较口径、来源和适用条件后才列比较价、折扣或节省金额。未确认项只进内部批注。
4. 可选的简短 Promotion Strip；
5. 具体 CTA。

### CTA 示例

- `Amazonでセール価格を見る`
- `対象製品をチェック`
- `玄関の防犯アイテムを見る`
- `終了前にチェック`

CTA 必须说明真实下一步，不为视觉变化而增加多个目的地。

## 6. UGC 与素材

UGC 最低要求：

- 原始 Quote 和来源；
- 使用许可；
- 产品映射；
- 日期；
- 归属方式；
- 使用评分或互动指标时有可验证数据。

只能在不改变意义的前提下缩短 Quote。缺少可信 UGC 时，输出素材缺口清单。

正式产品素材规则：

- 官方产品图、UI、包装、配件和安装关系保持原样；
- AI 场景层不能覆盖或改变产品形态；
- 不从竞品或历史邮件复制未授权图片；
- 外部参考只作为 `CREATIVE_REFERENCE`；媒体 Logo、用户头像和二维码也须有真实来源，不能用生成图替代。

## 7. Fact Status

工作表和 Brief 使用：

- `確認済み`：当前来源支持；
- `要確認`：缺失、冲突、不稳定或超出 Runtime 已验证范围；
- `不使用`：风险过高或与本 EDM 无关。

消费者最终稿不能保留会误导用户的占位信息；未确认事实应阻断该模块的正式发布，而不是用猜测替换。

## 8. Runtime 合同

GitHub `skills/edm-generator` 是内部确定性 Runtime，负责：

- 冻结的 Design Standard、Template/Module System 和 Visual Rhythm；
- Input Schema、Campaign Classifier、Template Selector、Module Composer；
- Product/Campaign/Pricing/Claim/Asset Truth Gate；
- Copy、Renderer、600px HTML、Desktop/Mobile 输出和 QA；
- Readiness、人工审批和状态机。

运行前必须检查：

1. Runtime 和依赖真实存在；
2. 不依赖失效的本机绝对路径；
3. 当前产品、活动类型、价格场景和人工审批脚本受支持；
4. 输入事实、素材和授权达到所选输出的 Gate；
5. 没有修改冻结规则、Manifest 或 Fixture 来掩盖单次失败。

当前只验证过的产品/案例不能自动代表所有促销、新品或价格组合。超出覆盖范围时使用 `BLOCKED_RUNTIME_SCOPE`。

## 9. 发布状态与人工责任

| 状态 | 含义 | 不能代表 |
|---|---|---|
| `INTERNAL_DRAFT` | 内部结构/文案/视觉草稿 | 设计完成或可发送 |
| `DESIGN_READY` | Brief 和必要事实足以进入制作 | HTML/视觉已验证 |
| `VISUAL_DELIVERABLE_CANDIDATE` | 视觉候选可供 Final Review | Content Approved 或 Production Ready |
| `CONTENT_APPROVED` | 具名人工完成内容批准 | ESP 已就绪 |
| `ESP_READY` | Token、Footer、URL、客户端和发送环境通过 | 已实际发送 |
| `PRODUCTION_READY` | 内容和 ESP Gate 均满足 | 自动发送授权 |

Codex 可以自动校验和生成 Review 材料，但不能代替人工批准人，也不能自动发送。

## 10. 旧入口兼容映射

| 旧入口/模块 | 合并后的职责 |
|---|---|
| `optimize-japan-edm` | `CRITIQUE`、`COPY`、`DESIGN_BRIEF`、`LOCAL_REVISION` 方法层 |
| `edm-generator` | `HTML_VISUAL`、`RESUME` 的内部 Runtime |
| `switchbot-japan-edm-generator-v1-1-internal` | 待源码核验的 Runtime 适配器；不能仅凭截图宣称已合并源码 |
| `switchbot-japan-edm-visual-template-skill` | 待源码核验的历史模板/视觉适配器；只由视觉模式调用 |
| Candidate、旧版、备份、Harness | 测试或归档，不注册为用户入口 |

当前无法读取的模块只保留清晰的接口映射。取得原始目录、Manifest 和测试后，先验证再接入；不能用同名空目录冒充已完成迁移。

## 11. 最终 QA

1. 一封邮件只有一个主任务，CTA 层级清晰；用户要求官网与乐天合并时，用同一封邮件明确区分对应渠道与购买条件。
2. 产品排序基于角色，不是单字段排序。
3. Hero、主推和次级产品有清晰权重。
4. 日语简短、自然、结果导向。
5. 模块间宽松、模块内紧凑。
6. UGC 真实、有来源和许可。
7. 价格、折扣、日期、链接和免责声明一致。
8. 产品图、UI 和配件关系未经 AI 改写。
9. Desktop/Mobile/Browser QA 状态与实际执行一致。
10. Final Human、ESP 和发送 Gate 没有被绕过。

系列差异化与历史读取证据见 [系列与历史继承](series-and-history.md)；跨渠道价格/券与局部依赖检查见 [项目数据](project-data.md)；整篇 AI 视觉见 [全篇视觉](full-email-visuals.md)；网站协作与批准边界见 [评审与发布](review-and-release.md)。
