import fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import { atomicWrite, DeliveryError, safePath, sha256 } from './delivery_contract.mjs';
const require = createRequire(import.meta.url);
const sharp = require('sharp');

export async function rasterAsset(root, relative, expectedHash = null) {
  const file = await safePath(root, relative);
  let bytes;
  try { bytes = await fs.readFile(file); } catch { throw new DeliveryError('ASSET_FILE_MISSING', relative); }
  if (!bytes.length || bytes.length > 32 * 1024 * 1024) throw new DeliveryError('ASSET_SIZE_INVALID', relative);
  const actualHash = sha256(bytes);
  if (expectedHash && expectedHash !== actualHash) throw new DeliveryError('ASSET_HASH_MISMATCH', relative);
  let meta;
  try { meta = await sharp(bytes, { limitInputPixels: 40000000 }).metadata(); }
  catch { throw new DeliveryError('ASSET_DECODE_FAILED', relative); }
  if (!['png','jpeg','webp'].includes(meta.format) || !meta.width || !meta.height || (meta.pages || 1) > 1) throw new DeliveryError('RASTER_ASSET_REQUIRED', relative);
  const mime = meta.format === 'jpeg' ? 'image/jpeg' : `image/${meta.format}`;
  return { path: relative, bytes, hash: actualHash, width: meta.width, height: meta.height, uri: `data:${mime};base64,${bytes.toString('base64')}` };
}

// Native host tools are invoked by the hosting agent, not by a fabricated local endpoint.
// This adapter ingests their real files. Optional Images API execution is explicit and paid.
export async function resolveScene(root, layer = {}, options = {}) {
  if (layer.source) {
    if (layer.usage_approved !== true) throw new DeliveryError('SCENE_USAGE_APPROVAL_REQUIRED');
    const asset = await rasterAsset(root, layer.source, layer.sha256);
    if (layer.provider === 'host_image_tool' && (!layer.receipt?.tool || !layer.receipt?.request_id)) throw new DeliveryError('HOST_IMAGE_RECEIPT_REQUIRED');
    return { ...asset, receipt: { provider: layer.provider || 'supplied_asset', request_id: layer.receipt?.request_id || null, sha256: asset.hash, generation_verified: false, meaning: 'File verified; host generation receipt is attribution, not independent provider attestation.' } };
  }
  if (!layer.required && !layer.generation) return null;
  const gen = layer.generation;
  if (!gen || gen.provider === 'host_image_tool') throw new DeliveryError('AWAITING_HOST_IMAGE', 'Generate the scene with the available host image tool, save the file and supply its receipt.');
  if (gen.provider !== 'openai_images') throw new DeliveryError('IMAGE_PROVIDER_UNSUPPORTED');
  if (!options.allowPaidGeneration) throw new DeliveryError('PAID_GENERATION_NOT_AUTHORIZED');
  if (!options.apiKey) throw new DeliveryError('IMAGE_PROVIDER_AUTH_MISSING');
  if (typeof gen.model !== 'string' || !/^gpt-image-[\w.-]+$/u.test(gen.model) || !gen.prompt || !gen.output) throw new DeliveryError('IMAGE_REQUEST_INCOMPLETE');
  const fingerprint = sha256(JSON.stringify({ model: gen.model, prompt: gen.prompt, size: gen.size || '1536x1024' }));
  const receiptPath = `${gen.output}.receipt.json`;
  try {
    const receipt = JSON.parse(await fs.readFile(await safePath(root, receiptPath),'utf8'));
    if (receipt.request_fingerprint === fingerprint && receipt.provider === 'openai_images') {
      return { ...await rasterAsset(root, gen.output, receipt.sha256), receipt };
    }
  } catch (err) { if (err.code && !['ENOENT','ASSET_FILE_MISSING','ASSET_HASH_MISMATCH'].includes(err.code)) throw err; }
  const request = {
    model: gen.model, n: 1, size: gen.size || '1536x1024', output_format: 'png',
    prompt: `Create only a photographic scene/background layer. Do not draw the marketed product, logos, text, UI, claims, numbers, cutaways or internal mechanisms. Leave room for later composition with the exact official product asset.\nScene brief:\n${gen.prompt}`,
  };
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  let response;
  try {
    response = await fetchImpl('https://api.openai.com/v1/images/generations', { method:'POST', headers:{ 'Authorization':`Bearer ${options.apiKey}`, 'Content-Type':'application/json' }, body:JSON.stringify(request), signal:AbortSignal.timeout(180000), redirect:'error' });
  } catch (err) {
    // No automatic retry: a lost response may still have incurred a paid generation.
    await atomicWrite(root, `${gen.output}.error.json`, JSON.stringify({ code:'IMAGE_PROVIDER_TRANSPORT_ERROR', cause:err.name, request_fingerprint:fingerprint, retry:'EXPLICIT_ONLY' },null,2));
    throw new DeliveryError('IMAGE_PROVIDER_TRANSPORT_ERROR', 'Receipt is unavailable; inspect the error record before an explicit retry.');
  }
  if (!response.ok) {
    const errorText = (await response.text()).slice(0,16000).replaceAll(options.apiKey,'[REDACTED]');
    await atomicWrite(root, `${gen.output}.error.json`, JSON.stringify({ code:'IMAGE_PROVIDER_HTTP_ERROR', status:response.status, request_id:response.headers.get('x-request-id'), detail:errorText, request_fingerprint:fingerprint },null,2));
    throw new DeliveryError('IMAGE_PROVIDER_HTTP_ERROR', String(response.status));
  }
  const json = await response.json();
  const encoded = json.data?.[0]?.b64_json;
  if (typeof encoded !== 'string' || encoded.length > 45000000 || !/^[A-Za-z0-9+/=\s]+$/u.test(encoded)) throw new DeliveryError('IMAGE_PROVIDER_INVALID_RESPONSE');
  const bytes = Buffer.from(encoded,'base64');
  const meta = await sharp(bytes,{limitInputPixels:40000000}).metadata();
  if (meta.format !== 'png' || !meta.width || !meta.height) throw new DeliveryError('IMAGE_PROVIDER_INVALID_RASTER');
  const receipt = { provider:'openai_images', model:gen.model, request_id:response.headers.get('x-request-id'), request_fingerprint:fingerprint, sha256:sha256(bytes), created_at:new Date().toISOString(), no_product_redraw_requested:true };
  await atomicWrite(root,gen.output,bytes);
  await atomicWrite(root,receiptPath,JSON.stringify(receipt,null,2));
  return { ...await rasterAsset(root,gen.output,receipt.sha256), receipt };
}
