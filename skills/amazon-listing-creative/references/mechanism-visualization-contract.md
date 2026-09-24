# Mechanism Visualization Contract

目的：避免“看起来专业”的剖面、爆炸图、内部路径成为虚构产品结构。

## Evidence Levels

### REAL_MECHANISM
有正式 CAD、工程图、结构图或已批准高可信内部素材。允许真实剖面、爆炸图、零件/路径表达。

### EVIDENCE_BACKED_DIAGRAM
有足够官方机制说明和局部结构证据，但不具备完整 CAD。只可画已证实部分；未知区域保持抽象。

### FUNCTIONAL_ILLUSTRATION
只确认功能输入/输出或外部动作。只允许箭头、步骤、外部关系和抽象功能层，不画内部零件。

### CONCEPT_ONLY
证据不足，仅用于内部方向讨论。必须标记 Not Final Artwork，不可作为正式机制证明。

## Required Packet

```yaml
mechanism:
level:
evidence_sources: []
known_structure:
unknown_structure:
allowed_visualization:
forbidden_visualization:
manual_qa:
```

没有真实内部证据时，禁止生成电池内部线路、磁体位置、齿轮/传动、传感器内部结构、流体路径等具体结构。
