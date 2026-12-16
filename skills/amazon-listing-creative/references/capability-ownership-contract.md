# Capability Ownership Contract

目的：防止把组件、App、配件或套装联动能力错误画到单一设备上。

## Matrix

| Claim / Action | Capability Owner | Required Product | Bundle Dependency | Included / Separate | Interaction Chain | Status |
|---|---|---|---|---|---|---|

每个能力至少区分：
- owner：实际执行能力的设备/软件；
- required_product：必须同时存在的设备；
- bundle_dependency：是否只有组合后才成立；
- included/separate：同梱、另售、可选；
- interaction_chain：例如 Sensor → Verification → Lock → App Notification。

## Gate

以下情况必须阻断正式视觉：
- Copy 说单品能力，实际是套装联动；
- 画面暗示配件同梱，但实际另售；
- App UI 被错误归属给硬件；
- 一个设备承担了另一个设备的识别/验证/通知能力；
- Required Product 未在画面或说明中体现。

未知归属标记 `NEED_CONFIRMATION`，不能由视觉设计自行推断。
