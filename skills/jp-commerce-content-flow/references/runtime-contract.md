# 运行时契约

## 首选运行时

优先级：

1. `marketing-ai-workspace` GitHub `main` 中锁定的入口与兼容模块；
2. 已登记commit的 `masayukihub/jp-commerce-creative-flow`；
3. fork内的 SwitchBot JP Overlay；
4. fork内未修改的 `heymio/japan-listing-demo` Upstream Core；
5. 当前项目 `.agents/internal-skills/<module>/`；
6. `$CODEX_HOME/internal-skills/<module>/`；
7. 迁移期兼容位置 `.agents/skills/<module>/` 或 `$CODEX_HOME/skills/<module>/`；
8. 仅做策略/Brief，不声称实际渲染。

解析细节见 [internal-components.md](internal-components.md)。GitHub规则和旧Global副本不一致时，以已验证的GitHub Runtime为准；不得把旧Global声明当成可用功能。

## 阶段所有权

- Stage 0–7：Planning。
- Stage 7.5–8：Production。
- Stage 8.5–10：Hardening。
- 精确文件证据：Evidence Auditor。

下游发现上游缺口时返回：

```yaml
status: BLOCKED
missing_field: ""
return_to: "Product Truth | Planning | Production"
affected_asset_ids: []
```

不得在下游静默补写上游决策。

## 状态与恢复

正式状态至少保留：

- Project Brief；
- Product Truth Packet；
- Creative Strategy Kernel；
- Production Handoff；
- Asset Ledger / Production Freeze；
- Delivery State。

聊天记录不是项目数据库。用户要求继续时优先读取这些正式状态，不重新解析全部历史。

## 兼容旧项目

旧项目使用 `amazon-japan-pdp-generator` 的Spec或HTML时，先建立迁移映射，不直接覆盖。稳定的Story、Claim、Asset与用户批准保持锁定；只把缺少的Truth、Handoff和Evidence状态补齐。

## 设计参考稿：实际图片交付（2026-10-09）

用户明确接受“至少可交设计参考”“完整图片参考稿”时，使用内部 `DESIGN_REFERENCE` 路径，归类为 `human_review_preparation`，不是正式生产或发布权限。仍先解析项目，保留 stale/unknown 和全部 canonical Blocker；只使用本次实际核对过、带来源及素材使用授权的最小输入，不因为项目旧状态缺价格而阻止无价格的参考图制作。

沿用 `PRODUCT_PAGE_SPEC.json`，仅增加 `delivery` 审阅元数据、明确资产输出和独立 `brand_story`；不创建第二套 Product Truth，不将审批字段改成 true，不自动刷新 `state_as_of`。完整契约、字段与运行例子见 [设计参考运行说明](../../../docs/architecture/AMAZON_DESIGN_REFERENCE_RUNTIME.md)。

从仓库根执行：

```bash
node skills/amazon-japan-pdp-generator/scripts/generate_pdp.mjs \
  --delivery-target DESIGN_REFERENCE \
  --spec <private-project>/spec/PRODUCT_PAGE_SPEC.json \
  --output <private-project>
```

本路径实际输出独立 PNG/JPEG/WebP、可编辑 SVG、layout JSON、原生文案、逐资产 Ledger 和整页 HTML。正式产品素材、场景与精确文案分层，最后合成为完整图片，不交只有文字的占位页。所有图片带 DESIGN REFERENCE 标识，不能直接当作 Amazon 主图或已批准广告上传。

图像执行：优先使用当前宿主真实可用的图像工具生成 Scene Layer，保存文件并记录 tool/request receipt，再交给本地合成器。脚本不能直接假装调用 ChatGPT/Codex 原生工具。已有授权场景图可直接使用。可选 `openai_images` 后端有实际 Images API 调用实现，但必须由用户单独允许付费调用、配置本机凭据并指定可用模型；默认不联网、不自动重试可能已计费的失败请求。

仅允许 `--asset-ids G02,A02-S1` 范围内的局部修改；未选资产、原生文案和视觉 Bible 保持锁定。超长文案报 `COPY_OVERFLOW`，缺图或模型失败报精确状态；不能删除条件、猜比较行名或用另一产品的图片填空。

`PRODUCTION_ASSET` / `PUBLISH_READY` 仍走既有事实、布局、Claim、素材与发布审核。本补丁不声称改好了遗留 `render_v4.mjs` 的所有生产模板；新设计参考请求不得绕回其旧文字清洗、固定行名和全页轮播路径。`amazon_jp_fidelity.mjs` 现在读取真实交付 Ledger，旧项目须先建立该 Ledger，缺失时明确停止，不再生成虚假 PASS。

输出报告分别标记：实际生成/合成、文件完整性、Browser QA、产品/视觉人工检查、发布批准。单元测试中的合成素材和模拟接口不得宣称为真实商业生图成功。
