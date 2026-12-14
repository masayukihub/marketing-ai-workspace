// Test controller state independently of layout. Browser rendering is checked separately.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { test } from 'node:test';
const code = readFileSync(new URL('../assets/frontend-template/app.js', import.meta.url), 'utf8');

class Element {
  constructor() {
    this.events = {};
    this.classes = new Set();
    this.classList = {
      add: key => this.classes.add(key),
      contains: key => this.classes.has(key),
      toggle: (key, state) => state ? this.classes.add(key) : this.classes.delete(key)
    };
    this.dataset = {};
    this.clientWidth = 375;
    this.offsetWidth = 23;
    this.scrollWidth = 750;
    this.scrollHeight = this.clientHeight = 500;
  }
  addEventListener(key, fn) { this.events[key] = fn; }
  setAttribute(key, value) { this[key] = String(value); }
  scrollTo({left}) { this.scrollLeft = left; }
  showModal() { this.open = true; }
  close() { this.open = false; this.events.close(); }
  replaceChildren(child) { this.child = child; }
}

function setup(count) {
  const e = Object.fromEntries(['.phone','.dots','.gallery-scroll','#number','#zoom','#close','#enlarge',
                                'dialog','.viewer','[role=status]'].map(x => [x, new Element()]));
  const list = n => Array.from({length:n}, () => new Element());
  const groups = { '[data-go]':list(count > 1 ? count : 0), '[data-style]':list(2), '[data-buy]':list(2) };
  groups['[data-buy]'][0].dataset.buy = 'cart';
  const images = list(count);
  images.forEach((img,i) => { img.src = String(i); });
  e['.gallery-scroll'].querySelectorAll = () => images;
  const document = {querySelector: k => e[k], querySelectorAll: k => groups[k]};
  vm.runInNewContext(code, {document, window: new Element(), Image: Element,
                     matchMedia: () => ({matches:true}), setTimeout: fn => fn(), clearTimeout: () => {}});
  return { e, ...groups };
}
test('single image can be enlarged and closed', () => {
  const { e } = setup(1);
  e['#enlarge'].events.click();
  assert.equal(e.dialog.open, true);
  assert.equal(e['.viewer'].child.src, '0');
  e['#zoom'].events.click();
  assert.ok(e['.viewer'].classList.contains('zoomed'));
  e['#close'].events.click();
  assert.equal(e.dialog.open, false);
  assert.equal(e['.viewer'].child, undefined);
});
test('nine images, selection and scroll use the same index', () => {
  const { e, '[data-go]': dots } = setup(9);
  const strip = e['.gallery-scroll'];
  dots[8].events.click();
  assert.equal(strip.scrollLeft, 375*8);
  assert.equal(dots[8]['aria-current'], 'true');
  strip.scrollLeft = 375*3;
  strip.events.scroll();
  assert.equal(dots[8]['aria-current'], 'false');
  assert.equal(dots[3]['aria-current'], 'true');
  e['#enlarge'].events.click();
  assert.equal(e['.viewer'].child.src, '3');
});
test('style and simulated order feedback', () => {
  const { e, '[data-style]': styles, '[data-buy]': buttons } = setup(3);
  styles[1].events.click();
  assert.equal(styles[0]['aria-pressed'], 'false');
  assert.equal(styles[1]['aria-pressed'], 'true');
  buttons[0].events.click();
  assert.match(e['[role=status]'].textContent, /追加されません/);
  buttons[1].events.click();
  assert.match(e['[role=status]'].textContent, /確定していません/);
});
test('legacy WebEngine can open and close images without replaceChildren', () => {
  const { e } = setup(2);
  const viewer = e['.viewer'];
  viewer.replaceChildren = undefined;
  viewer.appendChild = child => { viewer.child = child; };
  Object.defineProperty(viewer, 'textContent', { set() { viewer.child = undefined; } });
  e['#enlarge'].events.click();
  assert.equal(viewer.child.src, '0');
  e['#close'].events.click();
  assert.equal(viewer.child, undefined);
});
