# Amazon JP 完整设计参考图片运行说明

## 本次修复的边界

新增可运行的 `DESIGN_REFERENCE` 图片交付路径，直接从有来源的 `PRODUCT_PAGE_SPEC` 完成图片合成，而不是再增加一层只写 Prompt 的 Skill。它由既有 `jp-commerce-content-flow` 使用，并接入 `generate_pdp.mjs`。正式生产的 legacy 分支与审批不变；此次没有把所有旧模板原地重写。

解决设计参考路径中：因整项目发布门槛而完全不制作、文字状态被清洗/长条件被截断、比较行名错配、所有A+合成一个轮播、品牌Hero/卡片漏交、错误产品类别/固定文件名、局部修改重写未选移动文件、模型故障/文件存在/视觉QA被混称通过等问题。

## 最小输入与调用

仍使用当前 `PRODUCT_PAGE_SPEC.json`。在私有任务副本中补充，不写 canonical Product Truth：

```json
{
  "product": {"id":"your-product","name":"来源确认的产品名","brand":"你的品牌"},
  "sources": [{"id":"SOURCE-001","title":"本次实际读取的来源"}],
  "delivery": {
    "target":"DESIGN_REFERENCE",
    "authorization":{"scope":"design_reference","source_ref":"用户本次明确指令的引用"},
    "inputs_reviewed_at":"实际核对时间（ISO8601）",
    "visual_bible":{"background":"#f5f3ef"},
    "required_asset_ids":["G02","BRAND-HERO","BRAND-C1"],
    "production_notes":"整体购买逻辑、各模块分工、选定视觉方向和待确认项"
  }
}
```

- 该授权是内部设计参考范围，不是“同意所有Claim”。AI不得替用户填写不存在的授权、来源或正式审批。
- 有效来源不等于所有文案已批准：未知功能不编写、不画成真实能力。没有内部结构证据，不使用剖面/爆炸图冒充真实结构。
- 主图只能使用准确商品素材；参考水印意味着本次导出的主图**不是可直接上传的合规主图**。
- Source/时间、SKU/套装、部件及能力归属必须沿用已有 Fact/Ownership 契约核对；自动文件检查不取代视觉/事实人工审阅。

执行：

```bash
node skills/amazon-japan-pdp-generator/scripts/generate_pdp.mjs \
  --delivery-target DESIGN_REFERENCE \
  --spec <private-project>/spec/PRODUCT_PAGE_SPEC.json \
  --output <private-project>
```

素材路径相对 `--output` 所指私有项目根；首次先将授权素材放到其 `assets/`。同一目录禁止并发运行；异常退出后，确认没有活跃进程再清理 `qa/reference-run.lock`，不能盲目删锁。

## 资产协议：不丢图、不猜位置

每张 Gallery、品牌 Hero/Card、A+静态模块/轮播页必须有全局唯一 `id`。A+容器保持 `aplus_modules`；其中 `slides[]` 是单个模块内的轮播页，不能把整个A+改成一个轮播。原生文字使用 `delivery_kind: native` 与 `native_content`。

```json
{
  "id":"G02",
  "headline":"已核对标题（条件要確認）",
  "sub_copy":"需要保留的完整说明。",
  "dimensions":{"width":2000,"height":2000},
  "mobile_dimensions":{"width":780,"height":1040},
  "visual_layout":"scene_split",
  "layers": {
    "product_layer":{"source":"assets/product.png","source_id":"SOURCE-001","usage_approved":true},
    "scene_layer":{"source":"assets/scene.png","usage_approved":true}
  },
  "outputs":{"jpeg":"design/gallery/my-hero.jpg","svg":"design/gallery/my-hero.svg"}
}
```

`visual_layout` 可用 `product_split`、`scene_split`、`scene_full`、`product_center`，但这四种排版不是九种创意解释。九方向仍在上游针对一个主卖点完成，选择后提交准确素材和构图；不把固定模板的换色冒充九方向。

优先使用Spec的明确尺寸。缺尺寸时使用标明 `INTERNAL_PREVIEW_DEFAULT_NOT_AMAZON_RULE` 的内部预览值；**不声称Amazon账户已支持该模块、该数量或尺寸**。品牌背景/卡片、Premium A+资格及每种模块尺寸仍需人工按当前Seller Central确认。自动排版不保证九种创意中的任意复杂构图都能实现；需定制构图或真实机制图时使用批准的完整场景/图层素材。

品牌：`brand_story.hero`＋`brand_story.cards[]`，可配置 `expected_card_count` 防漏。品牌卡缺一张必须报告不完整。

比较：`comparison.products[{id,name,brand}]`＋`comparison.rows[{id,criteria,values:{product_id:value}}]`。按字段绑定、不按位置猜行名。默认仅同品牌；内部跨品牌分析不进入这个发布形态预览。

## 真正图像来源：两条路径

### 默认：宿主图像工具／已有授权图片

宿主使用真实图像生成工具生成背景，不画产品本体、Logo、精确UI、日文或结构。将实际文件落到私有项目，绑定 scene layer：

```json
{"source":"assets/scene.png","usage_approved":true,"provider":"host_image_tool","receipt":{"tool":"实际工具名","request_id":"实际调用标识"}}
```

脚本核验文件、格式及可选 `sha256`，但 receipt 只是可追溯记录，不是独立证明模型服务成功的第三方认证。缺宿主文件时返回 `AWAITING_HOST_IMAGE`；不能生成空白背景假装模型成功。

### 可选：OpenAI Images API

`scene_layer.generation` 提供 `provider: openai_images`、明确 `model`、`prompt`、`output`、可选 `size`。另由用户授权 `--allow-paid-generation` 并在本机配置 `OPENAI_API_KEY`。不要把Key写入Spec、仓库或聊天。

此后端真实调用 `POST https://api.openai.com/v1/images/generations`，只接受返回的PNG图像内容；记录请求ID与文件哈希。默认不联网。缓存命中不重复付费生成。超时、网络中断和HTTP错误不自动重试，以免重复计费；脱敏错误留在私有输出目录。

官方接口参考（实现核对日期：2026-10-09）：
- https://developers.openai.com/api/reference/resources/images
- https://developers.openai.com/api/docs/guides/image-generation

这些是接口依据，不是本次已完成真实模型调用的证据。本次环境无API凭据，远程图像生成端到端验收仍需在有权限的宿主完成。

## 输出与验收

- 每个资产：独立JPG/PNG/WebP、可编辑SVG、layout JSON（精确文案、素材绑定、尺寸）。SVG嵌入图像图层；这不是PSD分层承诺。
- `design/reference/native-content.json`：模块、轮播页及原生文字。
- `preview/amazon_pdp_preview.html`：实际文件装配、品牌区、独立轮播、原生文字和内审区。
- `reports/reference-production-notes.md`：整体思路与真实风险。
- `qa/reference-delivery.json`：逐资产状态、Hash、Changed/Unchanged/Unexpected Drift。

一项失败不吞掉之前成功的图片。只重做已授权范围：

```bash
node skills/amazon-japan-pdp-generator/scripts/generate_pdp.mjs \
  --delivery-target DESIGN_REFERENCE \
  --spec <private-project>/spec/PRODUCT_PAGE_SPEC.json \
  --output <private-project> --asset-ids A02-S1
```

未选图片连同桌面/移动/SVG都不写。未选文案、原生文字、页面顺序或Visual Bible改变时报告冲突。缺失的未选图片也不会自动补画。

文字完整性不意味着自动保证排版：放不下报 `COPY_OVERFLOW`，由设计调整位置/尺寸或用户批准短版，不自动删条件。图片文件齐全仅报告 `READY_FOR_DESIGN_REFERENCE_REVIEW`；Browser QA、Product Accuracy、Copy-Visual Fidelity默认 `NOT_RUN`。不能硬编码 PASS，更不能移除水印直接宣称可发布。

## 测试

```bash
node --test skills/amazon-japan-pdp-generator/tests/delivery_runtime_regression.mjs
```

测试真实生成本地PNG/JPEG/SVG，验证交付图谱、CLI、文案、比较字段、局部修改、恢复、路径/Secret与图像接口协议。合成Fixture不是正式产品图；模拟HTTP响应不是付费模型生成；本地浏览器检查不是Seller Central验收。
