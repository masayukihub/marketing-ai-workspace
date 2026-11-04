# 日本 EDM 配信管理数据留存（2026-11-04）

按用户本轮明确指示，将[飞书 EDM 配信管理表](https://ihqz5dyhwa.feishu.cn/base/UTpYbMKJiaiDRAstY67cGIfknCc?table=tblBJUvutPGU6Hks&view=vew4u86lL1)的业务字段作一次性留存。Feishu 是 Source of Record；这里不自动刷新、不修改原表。

- 来源表：EDM配信管理；revision 2062。
- 已读记录：190 条；字段：40 个；truncated=false。
- 请求视图：vew4u86lL1；连接器返回整张所选数据表，不声称已应用该视图的筛选与排序。
- 来源更新时间未返回，因此 source_updated_at 为 null；留存日期为 2026-11-04。
- 人员字段、邮箱和个性化／认证 URL 参数已处理；业务主题、计数、收入和源 record_id 保留。
- 本次仅新增数据留存与历史分析，不更改 Product Knowledge、Skill、Manifest、Decision、正式审批或发送状态。

## 文件

| 文件 | 用途 |
|---|---|
| [edm_delivery_archive.json](edm_delivery_archive.json) | 190 条记录、字段类型、来源、完整性与解释边界 |
| [edm_delivery_archive.csv](edm_delivery_archive.csv) | 可导入表格的数据版本；空值保持空白，复杂单元格用 JSON 表示 |
| [bfcm_2025_reference.json](bfcm_2025_reference.json) | 2025 BFCM 标签的 12 条记录及可追溯计算 |
| [BFCM_2025_FINDINGS.md](BFCM_2025_FINDINGS.md) | 面向三封黑五 EDM 规划的历史发现及数据口径 |

## 重要解释

源表「click 率」不是默认的点击／送达率；待发送记录中的公式 0 不等于已实现业绩；计划日期不等于实际发送时间；缺失指标不自动补 0。详见历史发现文件。
