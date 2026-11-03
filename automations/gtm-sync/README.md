# GTM 增量更新与审核报告

状态：`CLOUD_DEPLOYED_AUTH_PENDING`。[PR #25](https://github.com/masayukihub/marketing-ai-workspace/pull/25) 已合并至默认分支，云端定时工作流已注册；首次 main 运行在缺少飞书应用凭据的配置检查处停止，未读取来源。`gtm_sync.py` 负责规范化、差异与报告；`cloud/` 提供飞书只读采集、加密状态和脱敏草稿 PR，详见[云端配置与验收](cloud/README.md)。仍须补齐云身份、源权限、Actions 创建 PR 权限及真实采集验收。独立的 `mastergo_read.py` 保留既有接入，不阻塞飞书周更。

沿用 [Project Memory Sync](../project-memory-sync/README.md)、[GTM 周度节奏](../../docs/workflow/GTM_WEEKLY_OPERATING_RHYTHM.zh-CN.md) 和 [ChatGPT 读取契约](../../chatgpt/PROJECT_INSTRUCTIONS.md)。`project-context-resolver` 仍负责项目解析；Product Knowledge、Project Memory、Decision、Manifest 保持各自原有职责。

## Input → Process → Output

1. 只读 adapter 或人工受控采集读取已登记来源，将最小语义观察规范化为私有 JSON。
2. 本 runtime 检查范围、来源覆盖、分页、时区与时间顺序。每条观察按 `source_id + id` 增量比对；原内容保留在私有历史中。
3. 生成内部 `weekly-gtm-status.md/json/html`、私有状态与允许审查后提交 Git 的最小运行 manifest。
4. 人工业务审核后再通过原有流程形成 scoped writeback proposal。本脚本没有正式事实、Claim、价格、日期、Gate、Decision 或发布状态写回功能。

`COMPLETE` 仅代表本轮**所登记范围**全部成功读完，不代表产品资料完整、项目完成或内容获批。`FACT`、`DECISION` 只是来源声明类别，所有记录固定为 `approval_status: NOT_EVALUATED`。

每个私有状态目录的首次运行标记 `baseline: true` / `run_type: BASELINE`：新增观察数不等于本周实际产品变化。之后为 `INCREMENTAL`，只表示相较此前保存观察的差异。相同 run_id 的缓存重放保留原始运行类型；旧缓存没有此字段时，报告明确显示“运行类型未记录”，不推断为增量。

## 执行

Python 3.10+，仅标准库。先由现有 Resolver 读取最新 `main` 的项目与有效 Gate；来源刷新在 stale 状态下可执行，但不得擅自推进正式阶段。

```bash
python3 automations/gtm-sync/gtm_sync.py \
  --input /ABSOLUTE/PRIVATE/normalized-run.json \
  --state-dir /ABSOLUTE/PRIVATE/scope-state \
  --report-dir /ABSOLUTE/PRIVATE/reports \
  --manifest-output automations/gtm-sync/runs/reviewed-run.json

python3 -m unittest discover -s automations/gtm-sync/tests -v
```

`/ABSOLUTE/PRIVATE` 是本机授权私有目录占位符，运行前替换。输入、状态与完整报告必须位于仓库外，路径检查包含符号链接解析。每个正式项目或候选范围使用独立 `state-dir`。完整报告写到 `report-dir/<run_id>/`，不要提交 Git；输出文件使用私有文件权限。

safe manifest 只允许写入本模块 `runs/*.json`。它只包括已存在的正式项目 ID（候选范围为 null）、来源类型、opaque evidence ID、采集时间/原来源时间、覆盖、固定错误码和数量。不复制消息/文档正文、私人联系方式、产品值、生产/交付期限、金额、Claim、源 URL、原始 token 或输入内容 hash。仍须执行仓库 Secret QA 和人工 diff 审查后提交。不要把完整报告替换成 safe manifest 来回答具体产品问题。

## 规范化输入契约

下列示例全部为合成数据；正式项目必须已存在 `projects/<project_id>/project.yaml`。未知项目使用 `project_id: null` 加 `candidate_scope_id`，仅生成候选观察，不创建 Formal Project。

```json
{
  "schema_version": 1,
  "run_id": "synthetic-20260101-a",
  "project_id": null,
  "candidate_scope_id": "synthetic-candidate",
  "run_at": "2026-01-01T09:01:00+08:00",
  "expected_source_ids": ["source-a", "source-b"],
  "sources": [
    {
      "source_id": "source-a",
      "kind": "feishu_docx",
      "registered_scope_id": "synthetic-document-contract-v1",
      "attempted_at": "2026-01-01T09:00:00+08:00",
      "source_as_of": null,
      "status": "success",
      "coverage": {"complete": true, "truncated": false, "scope": "synthetic document"},
      "observations": [
        {
          "id": "synthetic-item-a",
          "classification": "UNVERIFIED",
          "summary": "Synthetic assertion requires source review.",
          "evidence_location": "synthetic section 1",
          "source_id": "source-a",
          "observed_at": "2026-01-01T09:00:00+08:00",
          "product_scope": "synthetic product / variant",
          "owner_role": "Product owner",
          "deadline": null,
          "priority": "P1",
          "impact": "Synthetic content needs validation.",
          "next_action": "Review the exact source and retain uncertainty."
        }
      ]
    },
    {
      "source_id": "source-b",
      "kind": "mastergo",
      "attempted_at": "2026-01-01T09:00:00+08:00",
      "source_as_of": null,
      "status": "not_configured",
      "coverage": {"complete": false, "truncated": false, "scope": "registered nodes not read"},
      "error_code": "ADAPTER_NOT_CONFIGURED",
      "observations": []
    }
  ]
}
```

支持来源：`feishu_chat / feishu_docx / feishu_sheet / feishu_bitable / mastergo`。
支持状态：`success / partial / failed / not_configured`。成功必须完整且未截断；失败不能带新增观察。`expected_source_ids` 用于发现遗漏来源，遗漏结果为 `SOURCE_MISSING`，不会报告全部成功。
同一状态目录的 expected source 集合只能增加，不能静默删减；明确缩小业务范围必须先审查，再使用独立 scope/state 目录。每个来源建议登记稳定的 `registered_scope_id`；一旦绑定，本 ID 不能变更或遗漏，变更文件/节点集合必须作为新来源审查。`coverage.scope` 只是本轮窗口说明，可以随增量窗口变化。本 runtime 无法从字符串判断正文是否实际缩窄；完整性依赖 adapter 按已登记合同诚实记录，不替代采集验收。
支持分类：`FACT / DECISION / HYPOTHESIS / RECOMMENDATION / UNVERIFIED / CONFLICT / OUTDATED / RISK / DATA_GAP`。

所有时间必须有时区；未知 `source_as_of` 必须为 null。`observed_at` 和 `attempted_at` 是读取时间，不能代替文档修改时间、消息发出时间或业务状态截至日期。生产日期等业务期限只进入私有观察，不得放进这些采集元数据时间字段。

同一个实体/话题使用稳定 observation ID。同 source/id 的 `product_scope` 不能改变；另一个产品、版本或套装需要新 ID，旧记录需撤回时提供 tombstone。只改变读取时间不产生内容差异；同一 `run_id` 原样重跑使用缓存，不重复插入；相同 `run_id` 携带不同输入直接失败。后续修订需新 `run_id`。旧 run 重放不能覆盖时间较新的 safe manifest，需要另选历史文件名。没有出现在本轮结果中的旧观察会保留，不能把增量窗口外的消息误删；确认撤回时显式传 `tombstones: ["observation-id"]`，只撤回观察，不删除正式事实。重现的已撤回观察进入 changed review。

## 可重复采集的接入约束

- 第一次采集必须登记准确文件/表/群/页面/节点与范围；持久化 source ID 与私有源引用映射。CLI/MCP 可访问、标题、300 字预览或搜索结果不能冒充完整正文。
- 飞书文档/表：先比来源 revision/modified time 或内容 hash，完整分页后才设 `success`。返回 `updated_at: null` 时保留 null，内容 hash 单独保存在私有 adapter 证据记录。
- 聊天：按上次**成功**水位读取，保留重叠窗口，以消息 ID 去重并展开相关线程；引用中的消息需定期复核编辑/撤回。水位推进在完整成功后进行，不能因部分返回推进。规范化 ID 不直接暴露消息 token；证据位置只在私有报告中保留。
- MasterGo：只读已授权节点，实际取得 DSL/文本/图像才算读取。页面链接存在或打开客户端不算抓取成功；未读范围记录 partial/not_configured。内容 hash 变化不能继承旧稿批准。
- 原始响应、命令日志与 normalize 映射放私有目录；只收集决策必需内容，避免全量聊天长期备份。采集命令本身不得内联 token；认证用受控凭据环境，错误正文不得写入 safe manifest。
- 规范化阶段可人工审阅或使用模型抽取，必须留下精确来源位置；不同语言/来源矛盾建立 `CONFLICT`，不能“最后写入获胜”。本 runtime 只比对已抽取观察，不声称自动理解全部原文冲突。
- 本次手工验证链路是“实际采集 → 规范化 → 差异 → 报告 → safe 摘要 PR”。后续 adapter 的自动采集与机器认证/续期须独立验收。

## Schedule / Credentials / Failure Handling

`gtm_sync.py` 不安装 schedule、不持有凭据、不联网。每周运行由后续 Codex 或云端任务调用；部署前必须验证实际目录、访问权限、机器可用认证、续期、网络、失败重试和连续两次端到端结果。主机休眠、缺少 adapter 或凭据不能显示为成功。

- 任一来源失败、遗漏或截断，总状态为 `PARTIAL`；其他成功来源的结果保留。失败来源的 `last_successful_sync` 不前移，旧证据保留读取时间。
- safe manifest 的错误码只允许 `PUBLIC_ERRORS` 中的固定枚举；未知短码保留在私有报告，导出统一为 `SOURCE_READ_ERROR`，避免把识别信息藏在错误码中上传。
- 输入错误退出 2，I/O 错误退出 3；正常生成 `PARTIAL` 报告退出 0（流程完成，不代表采集完整），调度器须检查 JSON 的 `collection_status`。
- 每个状态目录使用排他锁，避免并发覆盖；进程异常退出留下锁时，先确认原进程结束再人工移除 `.run.lock`，禁止无检查自动抢锁。
- 报告和 manifest 原子写入，最后提交私有 state；如 I/O 中断，本轮输入可重跑。完整私有 state 包含历史和按 run_id 缓存的报告，应依内部保留策略维护，不能当作正式事实库。
- 一份 safe manifest 的 COMPLETE/PARTIAL 不等于 GitHub main 上项目状态已经更新。ChatGPT 必须同时显示正式 `state_as_of`、最新采集覆盖及待审核提案。

## MasterGo 最小只读采集

`mastergo_read.py` 使用 Python 标准库和系统默认 TLS 验证，只允许 `https://mastergo.com/mcp/page-layers` 与 `/mcp/dsl` 的 GET 请求，所有重定向均拒绝。不安装或执行官方 npm 包，不请求导出图片、评论、历史版本、C2D 或写入端点。客户端只读不代表个人令牌本身具有只读权限。

协议核对依据：[官方 HTTP 实现](https://github.com/mastergo-design/mastergo-magic-mcp/blob/db86920ba06c4accdd6118396534e8c4c3b520cf/src/utils/api.ts)、[页面目录说明](https://github.com/mastergo-design/mastergo-magic-mcp/blob/db86920ba06c4accdd6118396534e8c4c3b520cf/src/tools/get-page-layers.ts)，固定 commit `db86920ba06c4accdd6118396534e8c4c3b520cf`。两端点参数均为 `fileId`、`layerId`；目录使用已登记页面 ID，DSL 使用显式登记节点 ID。目录的 `partial` 与数量差异保留为截断；没有公开目录分页参数，不猜游标。HTTP 404 可能表示端点未部署，不能直接认定文件不存在。

凭据优先读取 `MASTERGO_ACCESS_TOKEN` 环境变量；变量缺失或为空时，在 macOS 只读查找已存在的钥匙串通用密码条目：

- 服务 / 名称：`marketing-ai-workspace.mastergo`
- 账户：`gtm-sync`
- 密码：用户在“钥匙串访问”GUI 中手工保存的个人令牌

脚本不创建钥匙串条目，不输出令牌，不将令牌放入命令行参数或文件；查询仅捕获到内存。钥匙串不可访问或未配置时输出 `NOT_CONFIGURED`，不发网络请求。其他系统使用调度器 Secrets 注入环境变量。实际文件权限、席位与令牌可用性仍需账户实测；不自动刷新或扩大权限。

在仓库外创建权限 `600` 的私有登记文件。以下仅为合成结构，真实 file/page/node ID 不进入 Git；只能登记已授权的精确范围：

```json
{
  "schema_version": 1,
  "sources": [{
    "source_id": "synthetic-mastergo",
    "registered_scope_id": "synthetic-mastergo-v1",
    "file_id": "123",
    "page_id": "1:1",
    "node_ids": ["2:2"]
  }]
}
```

`node_ids: []` 只读取已登记页面目录，不追踪目录返回的节点、不自动发现其他页面。改变文件、页面或节点集合，应使用重新审阅的范围版本，不能静默改写旧合同。

```bash
python3 automations/gtm-sync/mastergo_read.py \
  --registry /ABSOLUTE/PRIVATE/mastergo-registry.json \
  --output-dir /ABSOLUTE/PRIVATE/new-mastergo-capture
```

输出目录必须是仓库外的新目录，权限 `700`；响应与 `collection.json` 为 `600`，包含私有来源 ID、响应 hash、截断及采集元数据，不生成 Git manifest。响应中若回显当前令牌会被替换；HTTP 错误正文不持久化。没有可靠修改时间契约，`source_as_of` 始终为 null。

`capture_success` 只表示该次请求通过支持的响应形状检查。DSL 仅保守接受 `nodes` 含请求根节点 ID 的子集；未知形状保留原响应供私有核对并报失败，不能声称已支持所有官方返回。即使目录和节点 DSL 均成功，来源总状态仍为 `partial`：本版不验证完整文案、图片与审批，也不提取语义观察。每次最多读取登记的 20 个来源、每源 100 个节点，每响应限制 20 MiB；超限不重试大容器、不扩大范围。`collection.json` 的 `sources` 可经受控编排并入 runtime 输入，语义抽取和审核仍是独立步骤。上线前还需用真实账户完成首次及后续独立采集验收。
