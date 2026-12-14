#!/usr/bin/env python3
"""Offline smoke test for local Amazon mobile previews. Needs Playwright + Chromium."""
import argparse
import json
from pathlib import Path
import re
import shutil

MEASURE = """async js => {
  const phone = document.querySelector('.phone'), root = document.documentElement;
  const gallery = [...document.querySelectorAll('img[data-gallery]')];
  const aplus = [...document.querySelectorAll('img[data-aplus]')];
  const broken = [], hidden = [], cropped = [];
  const visible = el => el && el.offsetWidth && el.offsetHeight &&
    (el.checkVisibility ? el.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})
                        : getComputedStyle(el).visibility === 'visible');
  for (const [i, img] of [...gallery, ...aplus].entries()) {
    const id = i < gallery.length ? 'gallery-' + i : 'aplus-' + (i-gallery.length);
    if (!img.complete) img.loading = 'eager';
    try { await img.decode() } catch { broken.push(id); continue }
    const r = img.getBoundingClientRect();
    if (!visible(img) || ((!js || i >= gallery.length || !i) &&
        (r.left < -1 || r.right > innerWidth+1))) hidden.push(id);
    if (i < gallery.length && !['contain','scale-down'].includes(getComputedStyle(img).objectFit)
        && Math.abs(r.width - r.height * img.naturalWidth / img.naturalHeight) > 1) cropped.push(id);
  }
  const title = document.querySelector('h1'), body = document.querySelector('.description p');
  const strip = document.querySelector('.gallery-scroll')?.getBoundingClientRect();
  const summary = title?.getBoundingClientRect();
  const purchase = document.querySelector('.purchase')?.getBoundingClientRect();
  return {phone:phone?.getBoundingClientRect().width ?? 0, pageWidth:root.scrollWidth,
          contentWidth:strip?.width ?? 0,
          desktopColumns:!!(strip && summary && purchase && strip.right <= summary.left+1 &&
              strip.right <= purchase.left+1 && strip.width >= 390 && summary.width >= 240 &&
              summary.right <= innerWidth+1 && purchase.right <= innerWidth+1),
          gallery:gallery.length, aplus:aplus.length, broken, hidden, cropped,
          decoded:gallery.length + aplus.length - broken.length,
          copy:!!(visible(title) && title.innerText.trim() && (!body || visible(body) && body.innerText.trim()))};
}"""
CENTERED = """i => {
  const r = document.querySelectorAll('img[data-gallery]')[i]?.getBoundingClientRect();
  const track = document.querySelector('.gallery-scroll').getBoundingClientRect();
  return r && Math.abs(r.x + r.width/2 - track.x - track.width/2) <= 2 &&
         document.querySelector('[data-go="' + i + '"][aria-current="true"]');
}"""
IN_VIEW = """img => {
  const r = img.getBoundingClientRect();
  const y = (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
  return img.complete && img.naturalWidth > 0 &&
         document.elementFromPoint(r.left + r.width / 2, y) === img;
}"""


def slot_targets(slots, gallery, aplus):
    """Use visible order, including reordered A+ modules, as in compare.py."""
    targets = {}
    for name in slots:
        if not re.fullmatch(r'[GA][0-9]+', name):
            raise ValueError(f'Expected --slot G02 or A02, got {name}')
        number = int(name[1:])
        slot = f'{name[0]}{number:02}'
        if not 1 <= number <= (gallery if name[0] == 'G' else aplus):
            raise ValueError(f'{slot}: slot is out of range')
        if slot in targets:
            raise ValueError(f'Duplicate slot: {slot}')
        targets[slot] = number - 1
    return targets


def interact(page, count, report, prefix, targets=None):
    checks = report['interactions']
    def capture(state, target=page):
        if prefix:
            path = f'{prefix}-{state}.png'
            image = target.screenshot()
            with open(path, 'xb') as out:
                out.write(image)
            report['screenshots'].append(path)

    capture('first')
    if count > 1:
        for index, state in [(count - 1, 'last'), (0, 'first')]:
            checks[state] = False
            page.locator(f'[data-go="{index}"]').click()
            page.wait_for_function(CENTERED, arg=index)
            checks[state] = True
            if index:
                capture('last')
    else:
        checks['switch'] = 'single image'
    dialog = page.locator('dialog[open]')
    checks['open'] = False
    page.locator('img[data-gallery]').first.click()
    dialog.wait_for(state='visible')
    checks['open'], checks['escape'] = True, False
    page.keyboard.press('Escape')
    dialog.wait_for(state='detached')
    checks['escape'] = True
    if targets:
        checks['slots'] = {}
        for slot, index in targets.items():
            checks['slots'][slot] = False
            gallery = slot.startswith('G')
            if gallery and count > 1:
                page.locator(f'[data-go="{index}"]').click()
                page.wait_for_function(CENTERED, arg=index)
            image = page.locator('img[data-gallery]' if gallery else 'img[data-aplus]').nth(index)
            image.scroll_into_view_if_needed()
            if not image.evaluate(IN_VIEW):
                raise ValueError(f'{slot}: target image is not visible')
            capture(slot, image)
            checks['slots'][slot] = True


def validate_geometry(view, responsive):
    width = view["viewport"]
    expected = min(1120 if responsive else 375, width)
    if abs(view['phone'] - expected) > 0.5 or view['pageWidth'] > width:
        raise ValueError('Wrong content shell width or horizontal overflow')
    if width == 1440:
        if not view['desktopColumns']:
            raise ValueError('Desktop must show gallery and purchase columns')
    elif abs(view['contentWidth'] - expected) > 0.5:
        raise ValueError('Gallery does not fill the mobile content width')


def check(browser, file, prefix, responsive=False, slots=()):
    result = dict(file=str(file), views=[], interactions={}, screenshots=[], errors=[])
    if not file.is_file() or file.suffix.lower() not in ('.html', '.htm'):
        result['errors'].append('Expected a local HTML file')
        return result
    baseline = None
    sizes = [320, 375, 390, 430, 1440] if responsive else [320, 375, 430]
    for width, js in [(size, True) for size in sizes] + [(375, False)]:
        view = dict(viewport=width, js=js)
        result['views'].append(view)
        try:
            with browser.new_context(viewport=dict(width=width, height=812), offline=True,
                                     java_script_enabled=js, service_workers='block') as context:
                context.route('**/*', lambda r: r.continue_() if r.request.url.startswith(
                    ('file:', 'data:', 'blob:')) else r.abort())
                page = context.new_page()
                page.on('pageerror', lambda exc: result['errors'].append(f'{width}px JS: {str(exc)[:160]}'))
                page.on('console', lambda m: result['errors'].append(
                    f'{width}px console: {m.text[:160]}') if m.type == 'error' else None)
                page.set_default_timeout(6000)
                page.goto(file.resolve().as_uri(), timeout=30000)
                view.update(page.evaluate(MEASURE, js))
                counts = view['gallery'], view['aplus']
                baseline = baseline or counts
                validate_geometry(view, responsive)
                if not view['copy'] or not counts[0] or counts != baseline:
                    raise ValueError('Hidden or missing copy, or missing/inconsistent images')
                if view['broken'] or view['hidden'] or view['cropped']:
                    raise ValueError('Broken, hidden or cropped images')
                if js and (width == 375 or (responsive and width in (390, 1440))):
                    view['interactions'] = {}
                    capture = {'interactions':view['interactions'], 'screenshots':result['screenshots']}
                    base = prefix if width == 375 or not prefix else f'{prefix}-{width}'
                    interact(page, counts[0], capture, base, slot_targets(slots, *counts))
                    if width == 375:
                        result['interactions'] = view['interactions']
        except Exception as exc:
            result['errors'].append(f'{width}px js={js}: {str(exc)[:400]}')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='+')
    parser.add_argument('--shots', type=Path, help='New directory for first/last and requested slot screenshots')
    parser.add_argument('--slot', action='append', default=[], help='Repeat for visible positions, e.g. G02 or A02')
    parser.add_argument('--responsive', action='store_true',
                        help='Require fluid 390px and two-column desktop measurements')
    args = parser.parse_args()
    output = dict(ok=False, files=[], scope='responsive_preview' if args.responsive else 'fixed_375_preview')
    try:
        from playwright.sync_api import sync_playwright, Error
        with sync_playwright() as pw:
            errors = []
            for exe in (None, pw.chromium.executable_path, shutil.which('chromium'),
                        shutil.which('chromium-browser'), shutil.which('google-chrome')):
                if (exe is None and errors) or (exe and not Path(exe).is_file()):
                    continue
                try:
                    browser = pw.chromium.launch(executable_path=exe)
                    break
                except Error as exc:
                    errors.append(str(exc).splitlines()[0])
            else:
                raise RuntimeError('No working Chromium. Install Playwright Chromium or system Chromium. ' +
                                   ' / '.join(errors))
            if args.shots:
                args.shots.mkdir(parents=True, exist_ok=False)
            for i, file in enumerate(args.files, start=1):
                output['files'].append(check(browser, file, args.shots and args.shots / f'{i:02d}',
                                             args.responsive, args.slot))
            browser.close()
            output['ok'] = not any(r['errors'] for r in output['files'])
    except Exception as exc:
        output['error'] = str(exc)
    print(json.dumps(output, ensure_ascii=False))
    return int(not output['ok'])


if __name__ == '__main__':
    raise SystemExit(main())
