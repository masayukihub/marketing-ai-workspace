# 飞书云端周更

本目录提供 GitHub Actions 云 runner 的采集、差分、加密状态和草稿 PR。运行不依赖个人 Mac、Codex 常驻、本机 lark-cli 或桌面用户令牌。**代码可用不代表生产授权已经接通**：是否真正读到来源，必须以每次云运行的配置、来源健康和 checkpoint 为准。

## 先检查运行环境

公开仓库仅运行离线测试。工作流在传递任何配置、申请采集任务写权限之前检查私有可见性，应用内还会复查。不要在公开仓库配置真实来源、私钥或凭据。不要为了启用工作流而直接改动仓库可见性。

在独立私有环境内可用 [配置清点](../../../.github/workflows/gtm-connection-check.yml) 仅查看四项配置是否存在。它没有仓库读写权限，也不访问飞书。跳过表示未检查，不能据此推断哪项缺失。普通读取和接收编辑事件是两种能力。需要编辑事件时请看 [独立只读监测](EVENT_WATCH.md)，这条路径不依赖 GitHub Actions。

## 范围与结果

- 已登记的飞书 Docx 正文、Sheet 工作表的指定范围、Base 明确允许字段。当前云端仅限文档与表格。包含聊天的登记清单会在读取前停止，保留原清单和旧历史，另建经授权的独立范围。
- 2026-11-03 用户将本阶段限定为飞书。MasterGo 延后，独立标注，不再阻塞飞书；既有手工试点包含 MasterGo 的状态目录不迁移、不伪造 COMPLETE。云端使用新范围 `feishu-cloud-v1`，第一次为独立 BASELINE。
- 每周一北京时间 09:15 / 日本时间 10:15；GitHub 调度可能延迟，不承诺准点。工作流只有进入默认分支后才具备正式 schedule 入口。
- 每轮读取当前来源，生成与持久基线的差异。全部新观察固定 `UNVERIFIED / NOT_EVALUATED`，不自动批准产品规格、卖点、价格、日期或上线。
- 完整中文 Markdown/HTML/JSON 报告、原始证据和历史状态加密保存；Git 草稿 PR 只含允许的采集健康 manifest。无 Feishu 写操作、无外部消息、无自动合并。

这是确定性的来源变化检测，尚无模型对冲突、影响、Owner 或营销建议进行自动语义审核。原文含“已确定”也不意味着正式产品事实已批准。ChatGPT 回答产品问题仍须同时读取正式 Product Knowledge / 项目状态与待审核证据，不能把抓取时间当作 `state_as_of`。

## 云端身份与一次配置

生产模式只接受明确登记的 `auth_mode: tenant`，每轮通过飞书官方接口用应用凭据换取短期 `tenant_access_token`。无需跨周保存用户 refresh token。不会继承或转移本机的个人访问权限。

在私有仓库 Settings → Secrets and variables → Actions 设置：

| Secret | 用途 | 取得方式 |
|---|---|---|
| `FEISHU_APP_ID` | 指定现有飞书自建应用 | 飞书开放平台应用凭证页 |
| `FEISHU_APP_SECRET` | 该应用的认证凭据 | 由应用管理员安全录入；不要发到聊天、Git、issue 或日志 |
| `GTM_SOURCE_REGISTRY` | 精确资料/表/群范围 | 私有登记 JSON；不可把示例当成生产来源 |
| `GTM_STATE_KEY` | AES-256-GCM 状态加密 | 独立生成的 32 随机字节标准 base64；离线安全备份，不能随意替换 |

最小飞书读取能力应由管理员核对现有应用是否已具备，再补缺项：Docx `docx:document:readonly`、Sheet `sheets:spreadsheet:readonly`、Base `base:record:retrieve`（若读取字段元数据另需 `base:field:read`，已具备 `bitable:app:readonly` 时按平台实际权限判定）。文档、表格及 Base 须对该身份可读，无需消息权限。

本采集器直接读取已解析的 Docx/Sheet ID，不调用 Wiki 枚举，不为此申请额外 Wiki 权限。Base 开启高级权限时，HTTP 200 或空列表不能证明应用看到了全部记录；需要表 Owner 确认允许的记录范围。不能通过静默提权修复。

仓库默认 Actions 权限可保持 read；工作流 `sync` job 单独声明 `contents: write / pull-requests: write / actions: read`。自动创建草稿 PR 还需仓库 Settings → Actions → General → **Allow GitHub Actions to create and approve pull requests**。该平台开关同时允许创建和批准，但本程序不调用批准或合并 API。不要为绕过权限限制将仓库公开。

## 首次启用和验收

1. 审阅并合并包含 `.github/workflows/gtm-cloud-weekly.yml` 的部署 PR。分支上的 push 只验证 Ubuntu 环境、离线测试和配置字段是否存在，**不读取飞书**。
2. 完成上述 Secret 和来源 ACL，进入 Actions → GTM Cloud Weekly，手动运行默认分支，首次选择 `bootstrap=true`。
3. 验证来源逐项结果、加密 checkpoint 上传、草稿 PR 创建。检查正文确实来自云端本次读取；401/403/200 空结果都不能被桌面试点成功掩盖。
4. 再发起一次新的手动运行，`bootstrap=false`，验证恢复上次 checkpoint、差分和覆盖。不要用 GitHub 的 Re-run jobs 替代新 run；同一 run 的重试目前显式拒绝以免覆盖状态 artifact。
5. 上述成功后，后续周一自动运行。任何未授权源会保留失败/部分状态，不以成功源替代失败源。

首次读取不全、无一可读或新增来源首读失败时，不封存新基线。空白文本和空快照需人工核对。已有基线的个别来源失败可保留部分报告。`PARTIAL` 会显示在运行摘要、warning 和 manifest。工作流绿色仅表示该流程执行完毕，**不等于来源全部完整**。图片/附件未解析，Docx 正文读取只对明确的文本范围负责。

## 状态持久化与恢复

`GTM_STATE_KEY` 只在运行环境内使用。原文仅写 `$RUNNER_TEMP/gtm-private`，权限 700/600；上传之前用 AES-GCM 加密，上传对象只有 `checkpoint.enc`。文件名、来源 ID 和报告内容也在密文内。结束时清理未加密临时文件。

GitHub artifact 不是额外的独立 ACL：仓库 reader 可下载密文，能修改 workflow/Secret 的 writer 属于受信任操作人。保留期为 90 天；每次成功持久化包含完整的当前 state/history，不依赖前一周的原始 artifact 才能读取基线。若长时间不运行、artifact 被删除或密钥丢失，应明确进入恢复流程，不能偷偷从空白开始并报告“无变化”。

恢复只选默认分支 schedule/manual 运行中最近一次成功上传 checkpoint 的记录。未上传的失败运行不推进基线；最近已上传的 artifact 缺失/过期/无法认证，直接失败，不回退更旧版本。密文 sequence 必须与该可信 run_number 一致。首次 bootstrap 只有从未成功持久化 checkpoint 才允许；已存在历史时禁止覆盖。

状态库当前限制为 256 个文件、20 MiB 明文；超限失败并保留旧 artifact，需要审阅保留策略后升级，不能截断后假装成功。迁移源范围、云身份或密钥需要明确迁移方案。原有本机定时任务应保持 PAUSED，避免重复运行。

## 开发与检查

```bash
python3 -m venv /PRIVATE/gtm-cloud-venv
/PRIVATE/gtm-cloud-venv/bin/pip install -r automations/gtm-sync/cloud/requirements.txt
/PRIVATE/gtm-cloud-venv/bin/python -m unittest discover -s automations/gtm-sync/tests -v
/PRIVATE/gtm-cloud-venv/bin/python automations/gtm-sync/cloud/cloud_runner.py preflight
```

官方协议：[飞书应用 token](https://open.feishu.cn/document/server-docs/authentication-management/access-token/tenant_access_token_internal)、[消息及话题分页](https://open.feishu.cn/document/server-docs/im-v1/message/list)、[GitHub schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)、[artifact 下载权限](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)、[Secrets 安全边界](https://docs.github.com/en/actions/reference/security/secure-use)。
