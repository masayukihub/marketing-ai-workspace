import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fitCopy,sha256} from '../scripts/delivery_contract.mjs';
import {renderDesignReference} from '../scripts/delivery_runtime.mjs';
const sharp=createRequire(import.meta.url)('sharp');
async function fixture(){
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'jp-composition-test-'));await fs.mkdir(path.join(root,'assets'));
 await sharp({create:{width:300,height:400,channels:4,background:'#abbccd'}}).png().toFile(path.join(root,'assets/product.png'));
 await sharp({create:{width:800,height:800,channels:3,background:'#eeeeee'}}).png().toFile(path.join(root,'assets/scene.png'));
 const item=id=>({id,headline:'検証用データ',sub_copy:'合成テスト。実商品の仕様ではありません。',dimensions:{width:1000,height:1000},mobile_dimensions:{width:780,height:1040},layers:{product_layer:{source:'assets/product.png',source_id:'SYNTHETIC',usage_approved:true},scene_layer:{source:'assets/scene.png',usage_approved:true}}});
 const spec={product:{id:'test',name:'架空製品',brand:'TEST'},sources:[{id:'SYNTHETIC'}],human_gates:{final_render_authorized:false},delivery:{target:'DESIGN_REFERENCE',authorization:{scope:'design_reference',source_ref:'SYNTHETIC-TEST'},inputs_reviewed_at:'2026-10-09T00:00:00Z',visual_bible:{background:'#f5f3ef'}},product_images:[item('G1'),item('G2')],aplus_modules:[item('A-STATIC')],comparison:{id:'CMP',title:'比較テスト',products:[{id:'a',name:'架空製品A',brand:'TEST'},{id:'b',name:'架空製品B',brand:'TEST'}],rows:[{id:'r',criteria:'方式',values:{a:'架空値A',b:'架空値B'}}],mobile_dimensions:{width:1000,height:1200}}};
 return {root,spec};
}
async function cleanup(root){await fs.rm(root,{recursive:true,force:true});}
async function hashes(root,ledger){const r={};for(const entry of Object.values(ledger.assets))for(const f of Object.keys(entry.hashes||{}))r[f]=sha256(await fs.readFile(path.join(root,f)));return r;}

// Real-product pilot exposed an untested width: 780px made maxSize < minSize.
// Fixtures remain synthetic and never import the user's actual product assets.
test('invalid typography ranges are distinct from genuine copy overflow',()=>{
 assert.throws(()=>fitCopy('条件',300,100,{maxSize:15.6,minSize:18}),/TYPOGRAPHY_RANGE_INVALID/);
});
test('780px mobile A+ conditions and comparison render without deleting text',async()=>{
 const {root,spec}=await fixture();try{
  const condition='清水の補充・汚水の排水は手動です。';
  spec.aplus_modules[0].dimensions={width:1464,height:600};
  spec.aplus_modules[0].claim_sources=[{conditions:condition}];
  spec.comparison.mobile_dimensions={width:780,height:1300};
  const r=await renderDesignReference(spec,root);
  assert.equal(r.status,'READY_FOR_DESIGN_REFERENCE_REVIEW',JSON.stringify(r.issues));
  const mobile=r.assets['A-STATIC'].views.find(v=>v.viewport==='mobile');
  assert.equal(mobile.width,780);
  const svg=await fs.readFile(path.join(root,mobile.svg),'utf8');
  assert(svg.includes(condition));assert(!svg.includes('…'));
  assert.equal(r.assets.CMP.views.find(v=>v.viewport==='mobile').width,780);
 }finally{await cleanup(root);}
});
function directedLayout(){return {scene:{x:0,y:0,width:1,height:.95},panels:[{x:0,y:0,width:1,height:.3,fill:'#ffffff',opacity:.96}],product:{x:.55,y:.35,width:.35,height:.4},shadow:{x:.59,y:.73,width:.27,height:.03,opacity:.15},headline:{x:.05,y:.05,width:.9,height:.13,max_size:48,min_size:24},body:{x:.05,y:.2,width:.9,height:.09,max_size:24,min_size:18},conditions:{x:.05,y:.84,width:.9,height:.07,max_size:20,min_size:18}};}
test('explicit desktop and mobile composition produces actual distinct rasters',async()=>{
 const {root,spec}=await fixture();try{
  const a=spec.aplus_modules[0];a.composition={desktop:directedLayout(),mobile:directedLayout()};
  a.composition.mobile.product={x:.2,y:.34,width:.6,height:.44};
  const r=await renderDesignReference(spec,root);assert.equal(r.status,'READY_FOR_DESIGN_REFERENCE_REVIEW',JSON.stringify(r.issues));
  const [desktop,mobile]=r.assets['A-STATIC'].views;
  assert.notEqual(r.assets['A-STATIC'].hashes[desktop.path],r.assets['A-STATIC'].hashes[mobile.path]);
  const svg=await fs.readFile(path.join(root,desktop.svg),'utf8');assert(svg.includes('ground-shadow'));assert(svg.includes('data-copy-exact="検証用データ"'));
  assert.equal(spec.human_gates.final_render_authorized,false);assert.equal(r.publish_ready,false);
 }finally{await cleanup(root);}
});
test('directed layout cannot omit nonempty conditions or crop product geometry',async()=>{
 const {root,spec}=await fixture();try{
  const a=spec.product_images[1];a.claim_sources=[{conditions:'条件を削除しない'}];a.composition={desktop:directedLayout()};
  delete a.composition.desktop.conditions;
  let r=await renderDesignReference(spec,root,{assetIds:['G2']});assert.equal(r.assets.G2.status,'COMPOSITION_COPY_BOX_REQUIRED');
  a.composition.desktop=directedLayout();a.composition.desktop.product.fit='slice';
  r=await renderDesignReference(spec,root,{assetIds:['G2']});assert.equal(r.assets.G2.status,'COMPOSITION_PRODUCT_CROP_FORBIDDEN');
 }finally{await cleanup(root);}
});
test('directed layout rejects off-canvas boxes and absent mobile layouts',async()=>{
 const {root,spec}=await fixture();try{
  const a=spec.aplus_modules[0];a.composition={desktop:directedLayout(),mobile:directedLayout()};a.composition.desktop.product.x=.9;
  let r=await renderDesignReference(spec,root);assert.equal(r.assets['A-STATIC'].status,'COMPOSITION_BOX_OUTSIDE_CANVAS');
  a.composition.desktop=directedLayout();delete a.composition.mobile;
  r=await renderDesignReference(spec,root,{assetIds:['A-STATIC']});assert.equal(r.assets['A-STATIC'].status,'COMPOSITION_VIEWPORT_REQUIRED');
 }finally{await cleanup(root);}
});
test('local composition change never rewrites unselected mobile assets',async()=>{
 const {root,spec}=await fixture();try{
  const a=spec.product_images[1];a.composition={desktop:directedLayout()};
  const initial=await renderDesignReference(spec,root),before=await hashes(root,initial);
  a.composition.desktop.product.x=.50;
  const r=await renderDesignReference(spec,root,{assetIds:['G2']});assert.deepEqual(r.changed,['G2']);assert.equal(r.unexpected_drift.length,0);
  const after=await hashes(root,r);for(const f of Object.keys(before))if(!Object.hasOwn(initial.assets.G2.hashes,f))assert.equal(after[f],before[f],f);
 }finally{await cleanup(root);}
});
