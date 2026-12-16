# Product Reality Contract

目的：正式生图先证明“画的是这个准确 SKU”，再谈高级感。

## Product Reality Packet

```yaml
exact_product:
exact_variant:
bundle:
official_reference_assets: []
silhouette:
proportion_lock:
materials:
colors:
controls: []
ports: []
camera_or_sensors: []
included_accessories: []
sold_separately: []
immutable_features: []
unknown_features: []
formal_product_layer_ready: true | false
```

## Gate

`formal_product_layer_ready=false` 时：
- 可以做 Scene Layer / Composition Mockup；
- 不得把 AI 近似产品当正式 Product Layer；
- 不得凭常识补按钮、接口、传感器、锁抓、电池、支架、附件。

正式 Product Layer 优先采用官方/批准抠图、渲染或可验证素材；AI 不得改变轮廓、比例、材质、颜色、接口、配件关系。

## QA

逐图检查：SKU、颜色、比例、按钮、接口、镜头/传感器、附件数量、同梱关系、安装接触、人物手部/产品物理关系、影子/反射和尺度。
