# GTM 同步状态入口

本页是脱敏的采集健康与审核入口，不是 Product Truth 或正式项目状态。读取本页时须先固定最新 `main` commit；未合并分支只能作为提案阅读。

## 当前运行

首轮人工触发验证日期：2026-11-03。首次基线的新增观察数不等于本周业务变化数量。

| 范围 | 正式身份 | 运行证据 | 采集状态 | 正式状态 |
|---|---|---|---|---|
| S30 路由 | [s30-mini](../projects/s30-mini/project.yaml)；显示名/别名更新仍待原治理流程处理 | [首轮 manifest](../automations/gtm-sync/runs/s30-pilot.json) | PARTIAL；指定飞书文本范围已读，设计来源仅部分核验 | 未修改；Manifest原有state_as_of不能被采集时间替代 |
| Ultra Max / Vision Doorbell | [lock-ultra-max](../projects/lock-ultra-max/project.yaml)；单品与套装在私有观察中分开 | [扩展 manifest](../automations/gtm-sync/runs/lock-vision-pilot.json) | PARTIAL；指定飞书文本/表范围已读，两个设计页面未自动读取 | 未修改；不能由套装观察批准单品能力 |
| 新品发布会候选范围 | 尚未Bootstrap，project_id为null | [候选 manifest](../automations/gtm-sync/runs/event-pilot.json) | PARTIAL；Base业务字段、设计需求文本与已确认重点群已读；设计页面已定位，自动读取身份待开通 | 未创建Formal Project或Active状态 |

每源的最近尝试、最近完整成功、原来源时间与覆盖结果见 manifest。`source_as_of: null` 表示未知，不得用 `generated_at` 补齐。`success` 只表示登记的读取范围成功；设计稿存在、源文档有新内容和报告生成成功均不等于产品/商业/素材获批。

## 如何回答项目状态

1. 同一 commit 下读取项目 Manifest、正式 Sources 和本页运行 manifest。
2. 分开说明：正式记录截至日期、最新采集覆盖、待确认观察、未读范围。
3. 具体规格、卖点、日期、图稿和Owner行动需补读授权来源或私有报告；Git只保存允许入库的脱敏元数据，不能从观察数推测业务事实。
4. 本次没有推进 Gate、写入 Accepted Decision 或生成 Approved Claim。未合并 PR 不得被称为 `main` 最新状态。

## 每周运行的接入状态

已验证本地“实际读取→私有规范化→增量审核报告→脱敏更新提案”。[Runtime说明](../automations/gtm-sync/README.md)包含重跑、失败、编辑/撤回、范围绑定和隐私边界。

2026-11-03 用户选择云端运行，当前阶段优先飞书产品资料与重点 GTM 群；MasterGo 沿用既有权限并延后接入，不阻塞本阶段。[PR #25](https://github.com/masayukihub/marketing-ai-workspace/pull/25) 已合并至 main；[云端工作流](../.github/workflows/gtm-cloud-weekly.yml)已注册，每周一北京时间09:15执行。流程为 GitHub 云 runner → 指定飞书应用只读采集 → 私有加密报告/状态 → 脱敏草稿 PR，详见[部署说明](../automations/gtm-sync/cloud/README.md)。

当前状态为 `CLOUD_DEPLOYED_AUTH_PENDING`。[首次 main 云运行](https://github.com/masayukihub/marketing-ai-workspace/actions/runs/41604670106)通过环境与离线测试，在配置检查处停止：`FEISHU_APP_ID` 和 `FEISHU_APP_SECRET` 尚未配置，未执行真实飞书读取、生成云端 checkpoint 或更新 PR。仍需云身份与来源 ACL、Actions 草稿 PR 权限，以及连续两次真实采集验收。

分支 CI、离线模拟、单次本机读取或缓存重放均不算真实云端采集成功。云端使用独立飞书范围与新基线，不能把旧手工 manifest 的结果移作云端成功记录。失败时保留PARTIAL，不改写成功水位或正式事实。
