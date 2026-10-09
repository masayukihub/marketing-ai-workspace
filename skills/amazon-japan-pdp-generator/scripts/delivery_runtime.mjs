import fs from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
import { atomicWrite, assertReferenceIntake, comparisonMatrix, DeliveryError, dimensions, esc, exactCopy, safePath, safeRelative, sha256, svgCopy } from './delivery_contract.mjs';
import { rasterAsset, resolveScene } from './delivery_scene.mjs';
import { writeDeliveryPreview } from './delivery_preview.mjs';
import { composeDirected } from './delivery_composition.mjs';
const require = createRequire(import.meta.url);
const sharp = require('sharp');
const READY = 'FILES_READY_FOR_REFERENCE_REVIEW';
const LEDGER = 'qa/reference-delivery.json';

export function deliveryGraph(spec) {
  const assets = [], modules = [], issues = [], ids = new Set();
  function identify(record) {
    if (!record?.id || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$/u.test(record.id) || ids.has(record.id)) throw new DeliveryError('ASSET_ID_INVALID_OR_DUPLICATE',record?.id || 'missing');
    ids.add(record.id);
  }
  function add(record,family,parent=null) { identify(record); assets.push({ id:record.id,family,parent,record }); }
  for (const record of spec.product_images || []) add(record,'gallery');
  const brand = spec.brand_story;
  if (brand) {
    if (brand.hero) add(brand.hero,'brand_hero'); else issues.push({code:'BRAND_HERO_MISSING'});
    for (const card of brand.cards || []) add(card,'brand_card');
    if (Number.isInteger(brand.expected_card_count) && brand.expected_card_count !== (brand.cards || []).length) issues.push({code:'BRAND_CARD_COUNT_MISMATCH',expected:brand.expected_card_count,actual:(brand.cards || []).length});
  }
  for (const module of spec.aplus_modules || []) {
    if (module.slides || /carousel/i.test(`${module.interaction || ''} ${module.module_type || ''}`)) {
      identify(module);
      const slides = module.slides || [];
      if (!slides.length) issues.push({id:module.id,code:'CAROUSEL_SLIDES_MISSING'});
      const declared = module.expected_slide_count;
      if (Number.isInteger(declared) && slides.length !== declared) issues.push({id:module.id,code:'CAROUSEL_SLIDE_COUNT_MISMATCH'});
      for (const slide of slides) add(slide,'aplus_slide',module.id);
      modules.push({id:module.id,kind:'carousel',record:module,asset_ids:slides.map(s=>s.id)});
    } else if (module.delivery_kind === 'native') {
      identify(module);
      if (!module.native_content || !['string','object'].includes(typeof module.native_content)) issues.push({id:module.id,code:'NATIVE_CONTENT_MISSING'});
      modules.push({id:module.id,kind:'native',record:module,asset_ids:[]});
    } else {
      add(module,'aplus');
      modules.push({id:module.id,kind:'static',record:module,asset_ids:[module.id]});
    }
  }
  if (spec.comparison) {
    const record = {...spec.comparison,id:spec.comparison.id || 'SERIES-COMPARISON'};
    add(record,'comparison');
  }
  for (const expected of spec.delivery?.required_asset_ids || []) if (!ids.has(expected)) issues.push({id:expected,code:'REQUIRED_ASSET_MISSING'});
  if (!assets.length) issues.push({code:'EMPTY_DELIVERY'});
  return {assets,modules,issues};
}

function outputPaths(asset, mobile=false) {
  const o=asset.record.outputs || {};
  const base = `design/reference/${asset.family}/${asset.id}${mobile?'-mobile':''}`;
  const jpeg=mobile?(o.mobile_jpeg || o.mobile_png || o.mobile_webp || `${base}.jpg`):(o.jpeg || o.png || o.webp || `${base}.jpg`);
  const svg=mobile?(o.mobile_svg || jpeg.replace(/\.(jpg|jpeg|png|webp)$/i,'.svg')):(o.svg || jpeg.replace(/\.(jpg|jpeg|png|webp)$/i,'.svg'));
  for (const p of [jpeg,svg]) safeRelative(p);
  if (!/\.(jpg|jpeg|png|webp)$/i.test(jpeg) || !svg.endsWith('.svg') || svg===jpeg) throw new DeliveryError('OUTPUT_EXTENSION_INVALID',asset.id);
  return {raster:jpeg,svg};
}
const image = (asset,x,y,width,height,fit='meet') => asset?`<image href="${esc(asset.uri)}" x="${x}" y="${y}" width="${width}" height="${height}" preserveAspectRatio="xMidYMid ${fit}"/>`:'';
function box(x,y,width,height) { return {x,y,width,height}; }

async function prepareUnit(root,unit,asset,spec,options) {
  const layer=unit.layers?.product_layer;
  let product=null;
  const nonProduct=asset.record.content_role==='brand_only' && asset.family.startsWith('brand_');
  if (!nonProduct) {
    if (!layer?.source || !(layer.usage_approved===true || unit.asset_resolution?.product_layer_allowed===true) || unit.product_body_ai_generated===true) throw new DeliveryError('OFFICIAL_PRODUCT_ASSET_REQUIRED',asset.id);
    if (!(layer.source_id && spec.sources.some(s=>s.id===layer.source_id))) throw new DeliveryError('PRODUCT_ASSET_SOURCE_REQUIRED',asset.id);
    product=await rasterAsset(root,layer.source,layer.sha256);
  }
  const scene=await resolveScene(root,unit.layers?.scene_layer || {},options);
  if (nonProduct && !scene) throw new DeliveryError('BRAND_VISUAL_ASSET_REQUIRED',asset.id);
  if (unit.mechanism_visualization?.depicts_internal_parts && !['REAL_MECHANISM','EVIDENCE_BACKED_DIAGRAM'].includes(unit.mechanism_visualization.level)) throw new DeliveryError('MECHANISM_EVIDENCE_REQUIRED',asset.id);
  if (unit.mechanism_visualization?.depicts_internal_parts && !unit.mechanism_visualization.evidence_sources?.length) throw new DeliveryError('MECHANISM_EVIDENCE_REQUIRED',asset.id);
  return {unit,copy:exactCopy(unit),product,scene};
}

function composeComparison(asset,spec,dim) {
  const matrix=comparisonMatrix(asset.record,spec),{width:w,height:h}=dim;
  const margin=w*.055,top=h*.16,usable=h*.76,cellW=(w-2*margin)/(matrix.products.length+1),rowH=usable/(matrix.rows.length+1);
  if (matrix.products.length>5 || matrix.rows.length>12) throw new DeliveryError('COMPARISON_DENSITY_OVERFLOW',asset.id);
  let svg=svgCopy(matrix.title || '製品比較',box(margin,h*.035,w-2*margin,h*.1),{maxSize:Math.min(64,w*.04),minSize:24,weight:700});
  const values=[['比較項目',...matrix.products.map(p=>p.name)],...matrix.rows.map(row=>[row.criteria,...matrix.products.map(p=>row.values[p.id] ?? '—')])];
  values.forEach((row,ri)=>row.forEach((value,ci)=>{
    const x=margin+ci*cellW,y=top+ri*rowH;
    svg+=`<rect x="${x}" y="${y}" width="${cellW}" height="${rowH}" fill="${ri===0?'#edf1f4':ri%2?'#ffffff':'#f7f8fa'}" stroke="#d6dbe0"/>`;
    svg+=svgCopy(value,box(x+cellW*.07,y+rowH*.1,cellW*.86,rowH*.78),{maxSize:Math.max(18,Math.min(34,w*.023)),minSize:18,weight:ri===0?700:500});
  }));
  return svg;
}

export function composeAsset(asset,prepared,spec,dim,viewport='desktop') {
  const {width:w,height:h}=dim,main=asset.record.template_id==='P-MAIN-OFFICIAL' || asset.record.role==='main_image';
  const background=spec.delivery?.visual_bible?.background || '#f5f3ef';
  if (!/^#[A-Fa-f0-9]{6}$/u.test(background)) throw new DeliveryError('INVALID_PALETTE');
  let body=`<rect width="${w}" height="${h}" fill="${main?'#ffffff':background}"/>`;
  const copy=exactCopy(asset.record),margin=w*.05, footer=Math.max(30,h*.04);
  if (asset.family==='comparison') body+=composeComparison(asset,spec,dim);
  else if (main) {
    if (copy.headline || copy.body || copy.conditions.length) throw new DeliveryError('MAIN_IMAGE_COPY_NOT_ALLOWED');
    if (prepared.length!==1 || !prepared[0].product) throw new DeliveryError('MAIN_IMAGE_PRODUCT_REQUIRED');
    body+=image(prepared[0].product,w*.055,h*.055,w*.89,h*.86);
  } else if (asset.record.composition) {
    body+=composeDirected(asset,prepared,dim,viewport);
  } else if (prepared.length>1) {
    // Each content unit remains present: no units.slice(0,3) or first-unit-only copy.
    if (prepared.length>4) throw new DeliveryError('MULTI_UNIT_LAYOUT_REQUIRES_SPLIT',asset.id);
    body+=svgCopy(asset.record.module_headline || '',box(margin,h*.035,w-2*margin,h*.14),{maxSize:Math.min(62,w*.045),minSize:24,weight:750});
    const columns=w<h?1:prepared.length,gap=w*.02,cw=(w-2*margin-gap*(columns-1))/columns;
    const rows=Math.ceil(prepared.length/columns),ch=(h*.75-footer)/rows;
    prepared.forEach((entry,i)=>{
      const x=margin+(i%columns)*(cw+gap),y=h*.2+Math.floor(i/columns)*ch;
      body+=`<rect x="${x}" y="${y}" width="${cw}" height="${ch*.96}" fill="#fff"/>`;
      body+=image(entry.scene,x,y,cw,ch*.45,'slice')+image(entry.product,x+cw*.12,y+ch*.035,cw*.76,ch*.4);
      body+=svgCopy(entry.copy.headline,box(x+cw*.05,y+ch*.48,cw*.9,ch*.18),{maxSize:Math.min(36,w*.035),minSize:20,weight:700});
      body+=svgCopy([entry.copy.body,...entry.copy.conditions].filter(Boolean).join('\n'),box(x+cw*.05,y+ch*.68,cw*.9,ch*.24),{maxSize:Math.min(25,w*.027),minSize:18});
    });
  } else {
    const entry=prepared[0],layout=asset.record.visual_layout || (entry.scene?'scene_split':'product_split');
    if (!['scene_split','scene_full','product_split','product_center'].includes(layout)) throw new DeliveryError('UNSUPPORTED_VISUAL_LAYOUT',layout);
    const compact=w<h*.95;
    if (layout==='product_center') {
      body+=svgCopy(copy.headline,box(margin,h*.035,w-2*margin,h*.16),{maxSize:Math.min(84,w*.055),minSize:26,weight:750});
      body+=image(entry.product,w*.18,h*.22,w*.64,h*.47);
      body+=svgCopy(copy.body,box(margin,h*.72,w-2*margin,h*.11),{maxSize:Math.min(40,w*.026),minSize:22});
      body+=svgCopy(copy.conditions.join('\n'),box(margin,h*.85,w-2*margin,h*.08),{maxSize:26,minSize:18});
    } else {
    if (layout==='scene_full') {
      if (!entry.scene) throw new DeliveryError('SCENE_REQUIRED',asset.id);
      body+=image(entry.scene,0,0,w,h,'slice');
      body+=`<rect x="0" y="0" width="${w*.53}" height="${h}" fill="#fff" fill-opacity=".94"/>`;
    } else if (entry.scene) body+=image(entry.scene,compact?0:w*.52,0,compact?w:w*.48,compact?h*.51:h-footer,'slice');
    const imageBox=compact?box(w*.13,h*.05,w*.74,h*.43):box(w*.55,h*.06,w*.4,h*.81);
    body+=image(entry.product,imageBox.x,imageBox.y,imageBox.width,imageBox.height);
    const tx=margin,tw=compact?w-2*margin:w*.43,ty=compact?h*.52:h*.13;
    if (compact) body+=`<rect x="0" y="${h*.5}" width="${w}" height="${h*.5}" fill="${background}"/>`;
    body+=svgCopy(copy.headline,box(tx,ty,tw,compact?h*.13:h*.25),{maxSize:Math.min(84,w*.055),minSize:Math.min(32,w*.035),weight:750});
    body+=svgCopy(copy.body,box(tx,ty+(compact?h*.15:h*.29),tw,compact?h*.17:h*.27),{maxSize:Math.min(42,w*.026),minSize:Math.min(24,w*.023)});
    const conditions=copy.conditions.join('\n');
    body+=svgCopy(conditions,box(tx,compact?h*.85:h*.77,tw,compact?h*.075:h*.14),{maxSize:Math.max(18,Math.min(28,w*.02)),minSize:18});
    }
  }
  body+=`<rect x="0" y="${h-footer}" width="${w}" height="${footer}" fill="#17212b"/><text x="${margin}" y="${h-footer*.32}" fill="#fff" font-family="sans-serif" font-size="${Math.min(22,footer*.45)}">DESIGN REFERENCE — NOT APPROVED FOR PUBLICATION · ${esc(asset.id)}</text>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${body}</svg>`;
}

async function fileHashes(root,files) {
  const hashes={};
  for (const file of files) {
    try { hashes[file]=sha256(await fs.readFile(await safePath(root,file))); }
    catch { return null; }
  }
  return hashes;
}
async function renderOne(asset,spec,root,options) {
  const prepared=[];
  if (asset.family!=='comparison') for (const unit of asset.record.units?.length?asset.record.units:[asset.record]) prepared.push(await prepareUnit(root,unit,asset,spec,options));
  const views=asset.family==='gallery'?['desktop']:['desktop','mobile'];
  const paths=views.map(view=>({view,...outputPaths(asset,view==='mobile')}));
  const fingerprint=sha256(JSON.stringify({record:asset.record,bible:spec.delivery.visual_bible,comparison:asset.family==='comparison'?spec.comparison:null,source_hashes:prepared.map(e=>[e.product?.hash,e.scene?.hash]),target:'DESIGN_REFERENCE',runtime:2}));
  const old=options.previous?.[asset.id];
  if (old?.fingerprint===fingerprint && old.status===READY) {
    const actual=await fileHashes(root,Object.keys(old.hashes||{}));
    if (actual && Object.keys(actual).length && JSON.stringify(actual)===JSON.stringify(old.hashes)) return {...old,reused:true};
  }
  const staged=[];
  for (const output of paths) {
    const dim=dimensions(asset.record,asset.family,output.view==='mobile');
    const svg=composeAsset(asset,prepared,spec,dim,output.view);
    let pipeline=sharp(Buffer.from(svg),{limitInputPixels:40000000});
    const extension=path.extname(output.raster).toLowerCase();
    pipeline=extension==='.png'?pipeline.png():extension==='.webp'?pipeline.webp({quality:95}):pipeline.jpeg({quality:95,chromaSubsampling:'4:4:4'});
    const bytes=await pipeline.toBuffer();
    const meta=await sharp(bytes).metadata();
    if (meta.width!==dim.width || meta.height!==dim.height) throw new DeliveryError('RENDER_DIMENSION_MISMATCH',asset.id);
    staged.push({output,dim,svg,bytes});
  }
  // Finish every view in memory before replacing any files for this asset.
  const files=[];
  for (const item of staged) {
    await atomicWrite(root,item.output.svg,item.svg); await atomicWrite(root,item.output.raster,item.bytes);
    files.push(item.output.svg,item.output.raster);
  }
  const layoutPath=`design/reference/layout/${asset.id}.json`;
  await atomicWrite(root,layoutPath,JSON.stringify({asset_id:asset.id,source_record:asset.record,copy:exactCopy(asset.record),unit_copy:prepared.map(e=>e.copy),views:staged.map(x=>({viewport:x.output.view,dimensions:x.dim,outputs:x.output})),product_sources:prepared.map(e=>e.product?{path:e.product.path,sha256:e.product.hash}:null),scene_receipts:prepared.map(e=>e.scene?.receipt||null)},null,2));
  files.push(layoutPath);
  return {id:asset.id,family:asset.family,parent:asset.parent,status:READY,fingerprint,record_sha256:sha256(JSON.stringify(asset.record)),hashes:await fileHashes(root,files),views:staged.map(x=>({viewport:x.output.view,path:x.output.raster,svg:x.output.svg,...x.dim})),layout:layoutPath,product_accuracy:'NOT_RUN',copy_visual_fidelity:'NOT_RUN',browser_qa:'NOT_RUN',publish_ready:false,reused:false};
}

async function renderReferenceRun(spec,root,options={}) {
  assertReferenceIntake(spec);
  const inputHash=sha256(JSON.stringify(spec));
  await fs.mkdir(root,{recursive:true});
  root=await fs.realpath(root);
  const graph=deliveryGraph(spec);
  const writable=new Set(),inputPaths=new Set();
  for (const asset of graph.assets) {
    for (const unit of asset.record.units?.length?asset.record.units:[asset.record]) for (const layer of Object.values(unit.layers||{})) if (layer?.source) inputPaths.add(safeRelative(layer.source)); else if(layer?.generation?.output) inputPaths.add(safeRelative(layer.generation.output));
    for (const mobile of asset.family==='gallery'?[false]:[false,true]) for (const file of Object.values(outputPaths(asset,mobile))) {
      if (writable.has(file)) throw new DeliveryError('OUTPUT_PATH_COLLISION',file);
      writable.add(file);
    }
  }
  if ([...writable].some(file=>inputPaths.has(file))) throw new DeliveryError('OUTPUT_OVERWRITES_INPUT');
  const selection=options.assetIds?new Set(options.assetIds):null;
  if (selection && [...selection].some(id=>!graph.assets.some(a=>a.id===id||a.parent===id))) throw new DeliveryError('SELECTION_ID_NOT_FOUND');
  let previous={}, previousLedger=null;
  try { previousLedger=JSON.parse(await fs.readFile(await safePath(root,LEDGER),'utf8')); previous=previousLedger.assets || {}; } catch (err) { if (err.code!=='ENOENT') throw new DeliveryError('LEDGER_INVALID'); }
  const bibleHash=sha256(JSON.stringify(spec.delivery.visual_bible || {}));
  const envelopeHash=sha256(JSON.stringify({product:spec.product,titles:spec.titles,bullets:spec.bullets,asset_order:graph.assets.map(a=>a.id),module_order:graph.modules.map(m=>m.id)}));
  if(selection && previousLedger && previousLedger.page_envelope_sha256!==envelopeHash) throw new DeliveryError('LOCKED_PAGE_ENVELOPE_CHANGED');
  const nativeHash=sha256(JSON.stringify(graph.modules.filter(m=>m.kind==='native').map(m=>m.record)));
  if(selection && previousLedger && previousLedger.visual_bible_sha256!==bibleHash) throw new DeliveryError('LOCKED_VISUAL_BIBLE_CHANGED');
  if(selection && previousLedger && previousLedger.native_sha256!==nativeHash) throw new DeliveryError('LOCKED_NATIVE_CONTENT_CHANGED');
  const ledger={page_envelope_sha256:envelopeHash,visual_bible_sha256:bibleHash,native_sha256:nativeHash,runtime_version:'1.1',target:'DESIGN_REFERENCE',input_sha256:inputHash,assets:{},issues:[...graph.issues],changed:[],unchanged:[],unexpected_drift:[],publish_ready:false,browser_qa:'NOT_RUN',visual_qa:'NOT_RUN'};
  const persist=()=>atomicWrite(root,LEDGER,JSON.stringify(ledger,null,2));
  for (const asset of graph.assets) {
    const selected=!selection || selection.has(asset.id) || selection.has(asset.parent);
    if (!selected) {
      const old=previous[asset.id],actual=old?await fileHashes(root,Object.keys(old.hashes || {})):null;
      if (old?.status===READY && old.record_sha256===sha256(JSON.stringify(asset.record)) && actual && JSON.stringify(actual)===JSON.stringify(old.hashes)) { ledger.assets[asset.id]={...old,reused:true}; ledger.unchanged.push(asset.id); }
      else { ledger.assets[asset.id]={id:asset.id,family:asset.family,parent:asset.parent,status:'LOCKED_OUTPUT_MISSING_OR_CHANGED',publish_ready:false}; ledger.issues.push({id:asset.id,code:'LOCKED_OUTPUT_MISSING_OR_CHANGED'}); ledger.unexpected_drift.push(asset.id); }
      continue;
    }
    try {
      const result=await renderOne(asset,spec,root,{...options,previous});
      ledger.assets[asset.id]=result; (result.reused?ledger.unchanged:ledger.changed).push(asset.id);
    } catch(err) {
      const code=err instanceof DeliveryError?err.code:'RENDER_FAILED';
      ledger.assets[asset.id]={id:asset.id,family:asset.family,parent:asset.parent,status:code,publish_ready:false};
      ledger.issues.push({id:asset.id,code,message:err instanceof DeliveryError?err.message:'Renderer error; see private runtime diagnosis.'});
    }
    await persist();
  }
  ledger.expected_assets=graph.assets.length;
  ledger.ready_assets=Object.values(ledger.assets).filter(a=>a.status===READY).length;
  ledger.status=ledger.issues.length?'PARTIAL_REFERENCE_DELIVERY':'READY_FOR_DESIGN_REFERENCE_REVIEW';
  if (sha256(JSON.stringify(spec))!==inputHash) throw new DeliveryError('INPUT_SPEC_MUTATED');
  const native={modules:graph.modules.filter(m=>m.kind==='native').map(m=>({id:m.id,content:m.record.native_content})),aplus:graph.modules.map(m=>({id:m.id,kind:m.kind,asset_ids:m.asset_ids,headline:m.record.module_headline||'',slides:(m.record.slides||[]).map(s=>({id:s.id,native_content:s.native_content||null}))})),comparison:spec.comparison||null};
  await atomicWrite(root,'design/reference/native-content.json',JSON.stringify(native,null,2));
  await writeDeliveryPreview(spec,root,ledger);
  await atomicWrite(root,'reports/reference-production-notes.md',`# 设计参考交付\n\n状态：${ledger.status}\n\n图片：${ledger.ready_assets}/${ledger.expected_assets}。每项独立 SVG、图片和 layout JSON；原生文案见 design/reference/native-content.json。\n\n## 制作思路\n${spec.delivery.production_notes || '未提供项目级制作思路；不可把模板说明冒充已审核策略。'}\n\n## 边界\n图像可解码和文字完整性不代表产品准确性、Copy-Visual Fidelity、Amazon模块资格或发布批准。以上人工/平台检查仍为 NOT_RUN。\n\n## 风险\n${ledger.issues.map(i=>`- ${i.id||'page'}: ${i.code}`).join('\n') || '程序检查未发现缺项；仍需视觉审核。'}\n`);
  await persist();
  return ledger;
}


export async function renderDesignReference(spec,root,options={}) {
  assertReferenceIntake(spec);
  await fs.mkdir(root,{recursive:true});
  const lock=await safePath(root,'qa/reference-run.lock');
  await fs.mkdir(path.dirname(lock),{recursive:true});
  let handle;
  try { handle=await fs.open(lock,'wx'); }
  catch(err) { if(err.code==='EEXIST')throw new DeliveryError('REFERENCE_RUN_ALREADY_ACTIVE','Verify that the prior process stopped before removing qa/reference-run.lock.'); throw err; }
  try { return await renderReferenceRun(spec,root,options); }
  finally { await handle.close(); await fs.rm(lock,{force:true}); }
}
