#!/usr/bin/env node
// Spec-driven preview. It never guesses filenames, products, counts or QA results.
import fs from 'node:fs/promises';
import path from 'node:path';
import { buildDeliveryPreviewHtml } from './delivery_preview.mjs';
import { atomicWrite, DeliveryError, safeRelative } from './delivery_contract.mjs';
const argv=process.argv.slice(2);
const arg=name=>{const i=argv.indexOf(name);return i<0?null:argv[i+1];};
try {
  if ((arg('--mode')||process.env.PREVIEW_MODE)!=='AMAZON_JP_FIDELITY') throw new DeliveryError('PREVIEW_MODE_REQUIRED');
  if (!arg('--spec') || !arg('--output')) throw new DeliveryError('SPEC_AND_OUTPUT_REQUIRED');
  const root=path.resolve(arg('--output')),spec=JSON.parse(await fs.readFile(path.resolve(arg('--spec')),'utf8'));
  const ledger=JSON.parse(await fs.readFile(path.join(root,'qa/reference-delivery.json'),'utf8'));
  const prefix=arg('--prefix')||'PRODUCT';
  if (!/^[A-Za-z0-9_-]+$/u.test(prefix)) throw new DeliveryError('PREFIX_INVALID');
  await fs.mkdir(root,{recursive:true});
  // The HTML uses ../paths because normal previews live under preview/.
  // Adjust only the URL prefix for this legacy top-level output filename.
  const html=buildDeliveryPreviewHtml(spec,ledger).replaceAll('src="../','src="').replaceAll('srcset="../','srcset="').replaceAll('href="../','href="');
  const desktop=`${prefix}_FIDELITY_PREVIEW_DESKTOP.html`,mobile=`${prefix}_FIDELITY_PREVIEW_MOBILE.html`,review=`${prefix}_FIDELITY_REVIEW.html`;
  for(const f of [desktop,mobile,review])await atomicWrite(root,safeRelative(f),html);
  const checks={status:'PREVIEW_WRITTEN_NOT_BROWSER_VERIFIED',mode:'AMAZON_JP_FIDELITY',product:spec.product?.name,gallery_count:(spec.product_images||[]).length,aplus_module_count:(spec.aplus_modules||[]).length,carousel_count:(spec.aplus_modules||[]).filter(m=>m.slides).length,slide_count:(spec.aplus_modules||[]).reduce((n,m)=>n+(m.slides||[]).length,0),brand_cards:(spec.brand_story?.cards||[]).length,source_delivery_status:ledger.status,browser_qa:'NOT_RUN',visual_qa:'NOT_RUN',publish_ready:false,desktop_file:desktop,mobile_file:mobile,review_file:review};
  await atomicWrite(root,'qa/fidelity-structural.json',JSON.stringify(checks,null,2));
  console.log(JSON.stringify(checks,null,2));
} catch(err) {
  console.error(JSON.stringify({status:'FIDELITY_INPUT_ERROR',code:err.code||'INPUT_ERROR',message:err.message,hint:'Run the DESIGN_REFERENCE route first; this script will not fabricate assets or QA results.'}));
  process.exitCode=2;
}
