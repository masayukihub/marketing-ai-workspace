import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {spawnSync} from 'node:child_process';
const require=createRequire(import.meta.url);
const {chromium}=require('playwright');
const testFile=fileURLToPath(new URL('./delivery_runtime_regression.mjs',import.meta.url));
const fixture=spawnSync(process.execPath,['--test','--test-name-pattern=real complete rasters',testFile],{encoding:'utf8',env:{...process.env,KEEP_REFERENCE_TEST_OUTPUT:'1'}});
assert.equal(fixture.status,0,fixture.stderr+fixture.stdout);
const root=fixture.stdout.match(/TEST_OUTPUT=(\S+)/)?.[1];
assert(root && path.dirname(root)===os.tmpdir() && path.basename(root).startsWith('jp-delivery-test-'));
let browser;
try {
 browser=await chromium.launch({headless:true});
 const reports=[];
 for(const width of [1440,390]) {
  const page=await browser.newPage({viewport:{width,height:1000}}),errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(pathToFileURL(path.join(root,'preview/amazon_pdp_preview.html')).href,{waitUntil:'networkidle'});
  await page.evaluate(async()=>{const images=[...document.images];for(const image of images)image.loading='eager';await Promise.all(images.map(image=>image.decode().catch(()=>{})))});
  const metrics=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,structure:window.__REFERENCE_STRUCTURE__,broken:[...document.images].filter(i=>!i.complete||!i.naturalWidth).map(i=>i.src)}));
  assert.equal(metrics.broken.length,0);assert(metrics.scrollWidth<=width,JSON.stringify(metrics));
  assert.deepEqual(metrics.structure,{gallery:2,modules:3,carousels:1,slides:3,brandCards:4});
  const slideStates=[];
  for(let i=0;i<3;i++){slideStates.push(await page.locator('.carousel .counter').innerText());await page.locator('.carousel [data-step="1"]').click();}
  assert.deepEqual(slideStates,['1 / 3','2 / 3','3 / 3']);
  await page.locator('[data-gallery-id="G2"]').click();
  assert.equal(await page.locator('#selected-gallery picture').getAttribute('data-asset-id'),'G2');
  assert.equal(errors.length,0);
  reports.push({...metrics,slideStates,pageErrors:errors});await page.close();
 }
 console.log(JSON.stringify({status:'PASS',scope:'SYNTHETIC_REFERENCE_BROWSER_NOT_SELLER_CENTRAL',reports},null,2));
} finally {
 if(browser)await browser.close();
 await fs.rm(root,{recursive:true,force:true});
}
