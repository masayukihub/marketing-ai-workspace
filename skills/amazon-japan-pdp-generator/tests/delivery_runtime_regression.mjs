import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { assertReferenceIntake, comparisonMatrix, fitCopy, safeRelative, sha256, svgCopy } from '../scripts/delivery_contract.mjs';
import { deliveryGraph, renderDesignReference } from '../scripts/delivery_runtime.mjs';
import { rasterAsset, resolveScene } from '../scripts/delivery_scene.mjs';
import { buildDeliveryPreviewHtml } from '../scripts/delivery_preview.mjs';
const require=createRequire(import.meta.url),sharp=require('sharp');

async function fixture() {
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'jp-delivery-test-'));
 await fs.mkdir(path.join(root,'assets'));
 await sharp(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="500" height="500"><rect x="130" y="80" width="240" height="350" rx="48" fill="#d1dae0" stroke="#394e5a" stroke-width="7"/><text x="250" y="230" text-anchor="middle" font-size="25">SYNTHETIC</text><text x="250" y="280" text-anchor="middle" font-size="25">TEST PRODUCT</text></svg>')).png().toFile(path.join(root,'assets/product.png'));
 await sharp({create:{width:800,height:600,channels:3,background:'#d2ddcd'}}).png().toFile(path.join(root,'assets/scene.png'));
 const item=(id,headline='検証用データ',body='実在商品の仕様ではありません。')=>({id,headline,sub_copy:body,dimensions:{width:1000,height:1000},mobile_dimensions:{width:780,height:1040},layers:{product_layer:{source:'assets/product.png',source_id:'SYNTHETIC-SOURCE',usage_approved:true},scene_layer:{source:'assets/scene.png',usage_approved:true}}});
 const spec={product:{id:'demo-device',name:'架空テスト製品',brand:'SYNTHETIC-DEMO',category:'家電テスト'},sources:[{id:'SYNTHETIC-SOURCE',title:'Synthetic fixture, not product truth'}],publish_gate:{status:'BLOCKED'},human_gates:{final_render_authorized:false},delivery:{target:'DESIGN_REFERENCE',authorization:{scope:'design_reference',source_ref:'synthetic-fixture-test'},inputs_reviewed_at:'2026-10-09T00:00:00Z',production_notes:'合成テスト専用。実商品、画像モデル生成、公開承認のテストではありません。',visual_bible:{background:'#f5f3ef'}},product_images:[{...item('G1','',''),template_id:'P-MAIN-OFFICIAL',layers:{product_layer:{source:'assets/product.png',source_id:'SYNTHETIC-SOURCE',usage_approved:true}}},item('G2','対応機種（条件要確認）','条件文を変更しないテスト。')],brand_story:{hero:item('BRAND-HERO'),cards:Array.from({length:4},(_,i)=>item(`BRAND-C${i+1}`)),expected_card_count:4},aplus_modules:[item('A-STATIC'),{id:'A-CAROUSEL',interaction:'carousel',module_headline:'検証用輪播',expected_slide_count:3,slides:[item('SLIDE-X'),item('SLIDE-Y'),item('SLIDE-Z')]},{id:'A-NATIVE',delivery_kind:'native',module_headline:'原生テキスト',native_content:{description:'長い条件も原文で保存。<script>alert(1)</script>'}}],comparison:{id:'CMP',title:'架空製品の比較（テスト）',products:[{id:'a',name:'架空製品A',brand:'SYNTHETIC-DEMO'},{id:'b',name:'架空製品B',brand:'SYNTHETIC-DEMO'}],rows:[{id:'method',criteria:'方式',values:{a:'サンプルA',b:'サンプルB'}},{id:'power',criteria:'給電方式',values:{a:'架空データ',b:'未確認'}}],dimensions:{width:1200,height:1000},mobile_dimensions:{width:1000,height:1200}}};
 return {root,spec,item};
}
async function hashes(root,ledger) { const r={};for(const entry of Object.values(ledger.assets))for(const f of Object.keys(entry.hashes||{}))r[f]=sha256(await fs.readFile(path.join(root,f)));return r; }
async function cleanup(root) { if(!process.env.KEEP_REFERENCE_TEST_OUTPUT)await fs.rm(root,{recursive:true,force:true});else console.log(`TEST_OUTPUT=${root}`); }

test('copy markers and exact conditions are never stripped',()=>{
 const copy='対応機種（条件要確認）';assert.equal(fitCopy(copy,1000,300).input,copy);assert.equal(fitCopy(copy,1000,300).lines.join(''),copy);assert(svgCopy(copy,{x:0,y:0,width:1000,height:300}).includes('条件要確認'));
});
test('overflow is an explicit failure, not ellipsis truncation',()=>assert.throws(()=>fitCopy('適用条件'.repeat(300),80,40,{maxSize:24,minSize:24}),/COPY_OVERFLOW/));
test('comparison rows use declared semantic keys',()=>{
 const record={products:[{id:'a',name:'A',brand:'demo'}],rows:[{id:'wet',criteria:'水拭き方式',values:{a:'sample'}},{id:'power',criteria:'給電方式',values:{a:'sample'}}]};
 assert.equal(comparisonMatrix(record,{product:{brand:'demo'}}).rows[0].criteria,'水拭き方式');
 assert.throws(()=>comparisonMatrix({proof_items:['x']},{product:{brand:'demo'}}),/COMPARISON_MATRIX_MISSING/);
});
test('cross-brand comparison cannot enter the page by default',()=>assert.throws(()=>comparisonMatrix({products:[{id:'a',brand:'other'}],rows:[{id:'a',criteria:'x',values:{a:'x'}}]},{product:{brand:'demo'}}),/SAME_BRAND/));
test('reference mode requires explicit user scope and traceable inputs',()=>assert.throws(()=>assertReferenceIntake({delivery:{target:'DESIGN_REFERENCE'}}),/AUTHORIZATION_REQUIRED/));
test('local paths reject traversal, external URL and platform specific escape',()=>{for(const x of ['../x.png','/tmp/x','https://a/a.png','a\\b','a/../b','a?b','a\n.png'])assert.throws(()=>safeRelative(x),/UNSAFE_PATH/);});

test('real complete rasters, native text and distinct module composition',async()=>{
 const {root,spec}=await fixture();
 try{
  const before=JSON.stringify(spec);const r=await renderDesignReference(spec,root);
  assert.equal(r.status,'READY_FOR_DESIGN_REFERENCE_REVIEW',JSON.stringify(r.issues));assert.equal(r.ready_assets,12);assert.equal(r.expected_assets,12);
  const all=await hashes(root,r);assert(Object.keys(all).length>40);
  for(const a of Object.values(r.assets))for(const v of a.views){const m=await sharp(path.join(root,v.path)).metadata();assert.equal(m.width,v.width);assert.equal(m.height,v.height);}
  assert.equal(JSON.stringify(spec),before);assert.equal(spec.publish_gate.status,'BLOCKED');assert.equal(spec.human_gates.final_render_authorized,false);
  const svg=await fs.readFile(path.join(root,r.assets.G2.views[0].svg),'utf8');assert(svg.includes('条件要確認'));assert(svg.includes('DESIGN REFERENCE'));
  const html=await fs.readFile(path.join(root,'preview/amazon_pdp_preview.html'),'utf8');assert.equal((html.match(/data-kind="carousel"/g)||[]).length,1);assert.equal((html.match(/data-slide="/g)||[]).length,3);assert.equal((html.match(/data-module-id="/g)||[]).length,3);assert.equal((html.match(/data-region="brand_story"/g)||[]).length,1);assert(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));assert(!html.includes('lock-ultra-installed-reference'));assert(!html.includes('スマートロック'));assert(!html.includes('7 / 16'));
  assert.equal(r.browser_qa,'NOT_RUN');assert.equal(r.visual_qa,'NOT_RUN');assert.equal(r.publish_ready,false);
  const second=await renderDesignReference(spec,root);assert.equal(second.changed.length,0);assert.deepEqual(await hashes(root,second),all);
 }finally{await cleanup(root);}
});

test('local revision never writes unselected desktop/mobile files',async()=>{
 const {root,spec}=await fixture();try{
  const first=await renderDesignReference(spec,root),before=await hashes(root,first);
  const locked=first.assets['SLIDE-Y'];const oldStat=await fs.stat(path.join(root,locked.views[1].path));
  spec.aplus_modules[1].slides[0].headline='選択した一枚のみ変更';
  const next=await renderDesignReference(spec,root,{assetIds:['SLIDE-X']});assert.deepEqual(next.changed,['SLIDE-X']);assert.equal(next.unexpected_drift.length,0);
  const after=await hashes(root,next);
  for(const f of Object.keys(before))if(!Object.keys(first.assets['SLIDE-X'].hashes).includes(f))assert.equal(after[f],before[f],f);
  assert.equal((await fs.stat(path.join(root,locked.views[1].path))).mtimeMs,oldStat.mtimeMs);
 }finally{await cleanup(root);}
});

test('changed locked copy is reported as drift, not approved or regenerated',async()=>{
 const {root,spec}=await fixture();try{const a=await renderDesignReference(spec,root);spec.product_images[0].headline='not authorised';const b=await renderDesignReference(spec,root,{assetIds:['G2']});assert(b.unexpected_drift.includes('G1'));assert.equal(b.status,'PARTIAL_REFERENCE_DELIVERY');assert.equal(sha256(await fs.readFile(path.join(root,a.assets.G1.views[0].path))),a.assets.G1.hashes[a.assets.G1.views[0].path]);}finally{await cleanup(root);}
});
test('missing selected source preserves successful assets and resumable ledger',async()=>{
 const {root,spec}=await fixture();try{spec.product_images[1].layers.product_layer.source='assets/absent.png';const r=await renderDesignReference(spec,root);assert.equal(r.status,'PARTIAL_REFERENCE_DELIVERY');assert.equal(r.assets.G2.status,'ASSET_FILE_MISSING');assert.equal(r.ready_assets,11);assert.equal(r.assets['SLIDE-Z'].status,'FILES_READY_FOR_REFERENCE_REVIEW');assert.equal(JSON.parse(await fs.readFile(path.join(root,'qa/reference-delivery.json'),'utf8')).ready_assets,11);}finally{await cleanup(root);}
});
test('brand/card and carousel counts cannot silently pass incomplete scope',async()=>{
 const {root,spec}=await fixture();try{spec.brand_story.cards.pop();spec.aplus_modules[1].slides.pop();const graph=deliveryGraph(spec);assert(graph.issues.some(i=>i.code==='BRAND_CARD_COUNT_MISMATCH'));assert(graph.issues.some(i=>i.code==='CAROUSEL_SLIDE_COUNT_MISMATCH'));}finally{await cleanup(root);}
});
test('output paths bind exact custom names, not sequence numbers',async()=>{
 const {root,spec}=await fixture();try{spec.product_images=spec.product_images.slice(1);spec.product_images[0].outputs={jpeg:'custom/hero-final.jpg',svg:'custom/hero-source.svg'};spec.aplus_modules=[];delete spec.brand_story;delete spec.comparison;const r=await renderDesignReference(spec,root);assert.equal(r.assets.G2.views[0].path,'custom/hero-final.jpg');assert((await fs.readFile(path.join(root,'preview/amazon_pdp_preview.html'),'utf8')).includes('../custom/hero-final.jpg'));}finally{await cleanup(root);}
});
test('output cannot overwrite a source asset',async()=>{const {root,spec}=await fixture();try{spec.product_images[0].outputs={png:'assets/product.png'};await assert.rejects(renderDesignReference(spec,root),/OUTPUT_OVERWRITES_INPUT/);}finally{await cleanup(root);}});
test('missing host result is blocked, not simulated',async()=>{const {root}=await fixture();try{await assert.rejects(resolveScene(root,{required:true,generation:{provider:'host_image_tool'}}),/AWAITING_HOST_IMAGE/);}finally{await cleanup(root);}});
test('paid API execution requires both permission and credentials',async()=>{const {root}=await fixture();try{const layer={generation:{provider:'openai_images',model:'gpt-image-1',prompt:'fixture background',output:'generated/a.png'}};await assert.rejects(resolveScene(root,layer),/PAID_GENERATION_NOT_AUTHORIZED/);await assert.rejects(resolveScene(root,layer,{allowPaidGeneration:true}),/AUTH_MISSING/);}finally{await cleanup(root);}});
test('Images API adapter parses actual response shape with a mocked transport',async()=>{
 const {root}=await fixture();try{const bytes=await fs.readFile(path.join(root,'assets/scene.png'));let calls=0;const fetchImpl=async(url,options)=>{calls++;assert.equal(url,'https://api.openai.com/v1/images/generations');const body=JSON.parse(options.body);assert.equal(body.n,1);assert(body.prompt.includes('Do not draw the marketed product'));return {ok:true,headers:new Headers({'x-request-id':'SYNTHETIC-REQUEST'}),json:async()=>({data:[{b64_json:bytes.toString('base64')}]})};};const gen={provider:'openai_images',model:'gpt-image-1',prompt:'fixture background',output:'generated/bg.png'};const opts={allowPaidGeneration:true,apiKey:'EXAMPLE_NONFUNCTIONAL_CREDENTIAL',fetchImpl};const a=await resolveScene(root,{generation:gen},opts);assert.equal(a.receipt.request_id,'SYNTHETIC-REQUEST');await resolveScene(root,{generation:gen},opts);assert.equal(calls,1);}finally{await cleanup(root);}
});
test('provider error is not hidden or retried, credentials are redacted',async()=>{
 const {root}=await fixture();try{let calls=0;const apiKey='EXAMPLE_NONFUNCTIONAL_CREDENTIAL';const fetchImpl=async()=>{calls++;return {ok:false,status:503,headers:new Headers(),text:async()=>`temporary failure ${apiKey}`}};await assert.rejects(resolveScene(root,{generation:{provider:'openai_images',model:'gpt-image-1',prompt:'test',output:'generated/bg.png'}},{allowPaidGeneration:true,apiKey,fetchImpl}),/HTTP_ERROR/);assert.equal(calls,1);const log=await fs.readFile(path.join(root,'generated/bg.png.error.json'),'utf8');assert(!log.includes(apiKey));assert(log.includes('503'));}finally{await cleanup(root);}
});
test('unsupported mechanism cannot be drawn by schematic permission alone',async()=>{const {root,spec}=await fixture();try{spec.product_images[1].mechanism_visualization={level:'FUNCTIONAL_ILLUSTRATION',depicts_internal_parts:true};const r=await renderDesignReference(spec,root);assert.equal(r.assets.G2.status,'MECHANISM_EVIDENCE_REQUIRED');}finally{await cleanup(root);}});

test('actual generate_pdp CLI renders the prepared Spec without legacy dependencies',async()=>{
 const {root,spec}=await fixture();try{
  const {spawnSync}=await import('node:child_process');spec.product_images=spec.product_images.slice(1);spec.aplus_modules=[];delete spec.brand_story;delete spec.comparison;
  const input=path.join(root,'packet.json');await fs.writeFile(input,JSON.stringify(spec));const before=sha256(await fs.readFile(input));
  const entry=new URL('../scripts/generate_pdp.mjs',import.meta.url);
  const r=spawnSync(process.execPath,[fileURL(entry),'--delivery-target','DESIGN_REFERENCE','--spec',input,'--output',root],{encoding:'utf8'});
  assert.equal(r.status,0,r.stderr+r.stdout);assert.equal(JSON.parse(r.stdout).actual_ready_assets,1);assert.equal(sha256(await fs.readFile(input)),before);
 }finally{await cleanup(root);}
});
function fileURL(url) { return decodeURIComponent(url.pathname); }
test('global visual bible cannot change during a local revision',async()=>{const {root,spec}=await fixture();try{await renderDesignReference(spec,root);spec.delivery.visual_bible.background='#ffffff';await assert.rejects(renderDesignReference(spec,root,{assetIds:['G2']}),/LOCKED_VISUAL_BIBLE_CHANGED/);}finally{await cleanup(root);}});
test('symlinked input cannot escape private workspace',async()=>{const {root}=await fixture();try{await fs.symlink(path.join(root,'assets/product.png'),path.join(root,'assets/link.png'));await assert.rejects(rasterAsset(root,'assets/link.png'),/SYMLINK_PATH_BLOCKED/);}finally{await cleanup(root);}});
test('parallel run lock does not overwrite another ledger',async()=>{const {root,spec}=await fixture();try{await fs.mkdir(path.join(root,'qa'));await fs.writeFile(path.join(root,'qa/reference-run.lock'),'test');await assert.rejects(renderDesignReference(spec,root),/REFERENCE_RUN_ALREADY_ACTIVE/);}finally{await cleanup(root);}});


test('blocked cross-brand comparison is not exposed by the preview',async()=>{const {root,spec}=await fixture();try{spec.comparison.products[1].brand='OTHER-BRAND';const ledger=await renderDesignReference(spec,root);assert.equal(ledger.assets.CMP.status,'COMPARISON_NOT_CONFIRMED_SAME_BRAND');const html=buildDeliveryPreviewHtml(spec,ledger);assert(!html.includes('data-region="comparison"'));assert(!html.includes('架空製品B'));}finally{await cleanup(root);}});
