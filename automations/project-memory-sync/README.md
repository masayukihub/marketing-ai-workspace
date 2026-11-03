# Project Memory Sync

Status: `PARTIAL`。可复用 `project-memory-manager`；同步只能生成 review proposal，不能静默覆盖重大 Current Truth。

职责边界：Feishu/Source 发现与 Durable Context 更新属于 `project-memory-manager`；`project-context-resolver` 只消费已存在的 Project Memory 与 Manifest，不承担扫描。Review proposal 被接受后，才允许单独更新对应 `project.yaml` 的 Gate、Blocker 或 Next Action。

已增加 [GTM 三源差异与报告 runtime](../gtm-sync/README.md)，支持私有规范化输入、增量审核报告与脱敏运行 manifest。它不会自动修改 Project Memory 或推进正式项目状态。当前接入健康见 [ChatGPT 同步入口](../../chatgpt/gtm-sync-status.md)。
