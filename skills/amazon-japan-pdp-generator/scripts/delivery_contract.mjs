import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';

export class DeliveryError extends Error {
  constructor(code, detail = '') { super(`${code}${detail ? `: ${detail}` : ''}`); this.code = code; }
}
export const sha256 = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
export const esc = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
export const jsonForHtml = value => JSON.stringify(value).replaceAll('<','\\u003c').replaceAll('>','\\u003e').replaceAll('&','\\u0026');
export function safeRelative(value) {
  if (typeof value !== 'string' || !value || /[\\\0\r\n:?#]/u.test(value) || path.posix.isAbsolute(value) || value.split('/').some(x => x === '..' || x === '.' || !x)) throw new DeliveryError('UNSAFE_PATH');
  return value;
}
export async function safePath(root, relative) {
  safeRelative(relative);
  const realRoot = await fs.realpath(root);
  const target = path.resolve(realRoot, relative);
  let cursor = target;
  while (cursor !== realRoot) {
    try {
      const stat = await fs.lstat(cursor);
      if (stat.isSymbolicLink()) throw new DeliveryError('SYMLINK_PATH_BLOCKED');
    } catch (err) { if (err.code !== 'ENOENT') throw err; }
    cursor = path.dirname(cursor);
  }
  return target;
}
export async function atomicWrite(root, relative, bytes) {
  const file = await safePath(root, relative);
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${file}.${crypto.randomUUID()}.tmp`;
  try { await fs.writeFile(tmp, bytes, { flag: 'wx' }); await fs.rename(tmp, file); }
  finally { await fs.rm(tmp, { force: true }); }
}
export async function readJson(file) { return JSON.parse(await fs.readFile(file, 'utf8')); }
export function exactCopy(record) {
  const lead = record.units?.[0] || record;
  const strings = [record.headline ?? record.module_headline ?? lead.headline ?? record.key_message ?? '', record.sub_copy ?? record.copy ?? lead.copy ?? ''];
  const conditions = [...(record.claim_sources || []), ...(record.units || []).flatMap(u => u.claim_sources || [])].map(c => c.conditions).filter(c => typeof c === 'string' && c.length);
  return { headline: String(strings[0]), body: String(strings[1]), conditions: [...new Set(conditions)] };
}
// Lossless wrapping. Length and layout limits never authorise changing approved copy.
export function fitCopy(value, width, height, { maxSize = 64, minSize = 24, lineHeight = 1.35 } = {}) {
  const input = String(value ?? '');
  if (![width,height,maxSize,minSize,lineHeight].every(Number.isFinite) || width<=0 || height<=0 || minSize<=0 || maxSize<minSize || lineHeight<=0) throw new DeliveryError('TYPOGRAPHY_RANGE_INVALID');
  if (!input) return { lines: [], size: maxSize, input };
  for (let size = maxSize; size >= minSize; size--) {
    const lines = []; let line = ''; let used = 0;
    for (const c of Array.from(input)) {
      if (c === '\n') { lines.push(line); line = ''; used = 0; continue; }
      const units = /[\u0020-\u007e]/u.test(c) ? 0.62 : 1;
      if (used + units * size > width && line) { lines.push(line); line = ''; used = 0; }
      line += c; used += units * size;
    }
    lines.push(line);
    if (lines.length * size * lineHeight <= height) return { lines, size, input };
  }
  throw new DeliveryError('COPY_OVERFLOW', 'Reflow layout or obtain an explicitly approved shorter copy; nothing was truncated.');
}
export function svgCopy(value, box, opts = {}) {
  const fitted = fitCopy(value, box.width, box.height, opts);
  const lh = opts.lineHeight || 1.35;
  return `<g data-copy-exact="${esc(fitted.input)}" fill="${esc(opts.fill || '#17212b')}" font-family="Noto Sans CJK JP,Noto Sans JP,Yu Gothic,sans-serif" font-size="${fitted.size}" font-weight="${opts.weight || 500}">${fitted.lines.map((s,i) => `<text xml:space="preserve" x="${box.x}" y="${box.y + fitted.size + i*fitted.size*lh}">${esc(s)}</text>`).join('')}</g>`;
}
export function dimensions(record, family, mobile = false) {
  const supplied = mobile ? record.mobile_dimensions : record.dimensions;
  const fallback = mobile ? [780, 1040] : family === 'gallery' || family === 'comparison' ? [2000, 2000] : family === 'brand_card' ? [800, 1000] : [1464, 620];
  const width = supplied?.width ?? fallback[0], height = supplied?.height ?? fallback[1];
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 200 || height < 200 || width > 10000 || height > 10000 || width*height > 40000000) throw new DeliveryError('INVALID_DIMENSIONS');
  return { width, height, source: supplied ? 'SPEC' : 'INTERNAL_PREVIEW_DEFAULT_NOT_AMAZON_RULE' };
}
export function comparisonMatrix(record, spec) {
  const matrix = record.comparison || (record.products && record.rows ? record : null) || spec.comparison;
  if (!matrix || !Array.isArray(matrix.products) || !matrix.products.length || !Array.isArray(matrix.rows) || !matrix.rows.length) throw new DeliveryError('COMPARISON_MATRIX_MISSING');
  const ids = matrix.products.map(p => p.id);
  if (ids.some(x => !x) || new Set(ids).size !== ids.length) throw new DeliveryError('COMPARISON_PRODUCT_ID_INVALID');
  const brand = spec.product?.brand;
  if (!brand || matrix.products.some(p => p.brand !== brand)) throw new DeliveryError('COMPARISON_NOT_CONFIRMED_SAME_BRAND');
  const seen = new Set();
  for (const row of matrix.rows) {
    if (!row.id || seen.has(row.id) || !row.criteria || !row.values || typeof row.values !== 'object') throw new DeliveryError('COMPARISON_ROW_INVALID');
    if (Object.keys(row.values).some(key => !ids.includes(key))) throw new DeliveryError('COMPARISON_VALUE_OWNER_INVALID');
    seen.add(row.id);
  }
  return matrix;
}
export function assertReferenceIntake(spec) {
  if (spec.delivery?.target !== 'DESIGN_REFERENCE') throw new DeliveryError('DESIGN_REFERENCE_TARGET_REQUIRED');
  if (spec.delivery?.authorization?.scope !== 'design_reference' || !spec.delivery.authorization.source_ref) throw new DeliveryError('REFERENCE_AUTHORIZATION_REQUIRED');
  if (!spec.product?.id || !spec.product?.name || !spec.product?.brand) throw new DeliveryError('PRODUCT_IDENTITY_REQUIRED');
  if (!Array.isArray(spec.sources) || !spec.sources.length || spec.sources.some(s => !s.id)) throw new DeliveryError('SOURCE_REGISTER_REQUIRED');
  if (!spec.delivery.inputs_reviewed_at || !Number.isFinite(Date.parse(spec.delivery.inputs_reviewed_at))) throw new DeliveryError('CURRENT_INPUT_REVIEW_REQUIRED');
  // Deliberately do not approve claims, update freshness, or unblock a canonical project.
}
