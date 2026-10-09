import { DeliveryError, esc, exactCopy, svgCopy } from './delivery_contract.mjs';

// Optional art-directed placement, in normalized canvas coordinates. Images remain
// approved raster layers; this helper never redraws geometry or invents copy.
function color(value, fallback) {
  const v=value ?? fallback;
  if (!/^#[a-fA-F0-9]{6}$/.test(v)) throw new DeliveryError('COMPOSITION_COLOR_INVALID');
  return v;
}
function number(value, min, max) {
  if (!Number.isFinite(value) || value<min || value>max) throw new DeliveryError('COMPOSITION_NUMBER_INVALID');
  return value;
}
function bounds(v,w,h,safe=1) {
  if (!v || typeof v!=='object') throw new DeliveryError('COMPOSITION_BOX_REQUIRED');
  const x=number(v.x,0,1),y=number(v.y,0,1),bw=number(v.width,0.001,1),bh=number(v.height,0.001,1);
  if (x+bw>1.000001 || y+bh>safe+0.000001) throw new DeliveryError('COMPOSITION_BOX_OUTSIDE_CANVAS');
  return {x:x*w,y:y*h,width:bw*w,height:bh*h};
}
function image(layer,b,fit='meet') {
  if (!['meet','slice'].includes(fit)) throw new DeliveryError('COMPOSITION_FIT_INVALID');
  if (!layer) throw new DeliveryError('COMPOSITION_IMAGE_MISSING');
  return `<image href="${esc(layer.uri)}" x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" preserveAspectRatio="xMidYMid ${fit}"/>`;
}
export function composeDirected(asset,prepared,dim,viewport='desktop') {
  if (prepared.length!==1) throw new DeliveryError('COMPOSITION_SINGLE_UNIT_REQUIRED');
  const layout=asset.record.composition?.[viewport];
  if (!layout) throw new DeliveryError('COMPOSITION_VIEWPORT_REQUIRED',viewport);
  const {width:w,height:h}=dim,safe=1-Math.max(30,h*.04)/h;
  const entry=prepared[0],copy=exactCopy(asset.record);
  const allowed=new Set(['scene','panels','product','shadow','headline','body','conditions']);
  if (Object.keys(layout).some(k=>!allowed.has(k))) throw new DeliveryError('COMPOSITION_FIELD_INVALID');
  let result='';
  if (layout.scene) result+=image(entry.scene,bounds(layout.scene,w,h),layout.scene.fit || 'slice');
  if ((layout.panels || []).length>4) throw new DeliveryError('COMPOSITION_PANEL_LIMIT');
  for (const p of layout.panels || []) {
    const b=bounds(p,w,h),opacity=number(p.opacity ?? 1,0,1);
    result+=`<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" fill="${color(p.fill,'#ffffff')}" fill-opacity="${opacity}"/>`;
  }
  if (layout.shadow) {
    if (!entry.product || !layout.product) throw new DeliveryError('COMPOSITION_SHADOW_WITHOUT_PRODUCT');
    const s=layout.shadow,b=bounds(s,w,h,safe),opacity=number(s.opacity ?? .16,0,.45);
    // A soft contact shadow is a compositing effect, not evidence of measured scale.
    result+=`<defs><filter id="ground-shadow"><feGaussianBlur stdDeviation="${w*.009}"/></filter></defs><ellipse cx="${b.x+b.width/2}" cy="${b.y+b.height/2}" rx="${b.width/2}" ry="${b.height/2}" fill="#17212b" opacity="${opacity}" filter="url(#ground-shadow)"/>`;
  }
  if (entry.product) {
    if (!layout.product) throw new DeliveryError('COMPOSITION_PRODUCT_BOX_REQUIRED');
    // Product is always contained, never cropped or stretched by a custom layout.
    if (layout.product.fit && layout.product.fit!=='meet') throw new DeliveryError('COMPOSITION_PRODUCT_CROP_FORBIDDEN');
    result+=image(entry.product,bounds(layout.product,w,h,safe),'meet');
  } else if (layout.product) throw new DeliveryError('COMPOSITION_IMAGE_MISSING');
  for (const [slot,value] of [['headline',copy.headline],['body',copy.body],['conditions',copy.conditions.join('\n')]]) {
    if (!value) continue;
    const style=layout[slot];
    if (!style) throw new DeliveryError('COMPOSITION_COPY_BOX_REQUIRED',slot);
    const b=bounds(style,w,h,safe),maxSize=number(style.max_size ?? (slot==='headline'?w*.055:w*.027),12,240),minSize=number(style.min_size ?? 18,12,maxSize);
    result+=svgCopy(value,b,{maxSize,minSize,lineHeight:number(style.line_height ?? 1.35,1,2),weight:number(style.weight ?? (slot==='headline'?750:500),100,900),fill:color(style.fill,'#17212b')});
  }
  return result;
}
