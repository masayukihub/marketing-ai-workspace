"""Optional Playwright checks for an approved, self-contained local demo."""
import argparse
import json
from pathlib import Path
import re
import sys

WIDTHS = (1440, 390)
POLICY = ("default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
          "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
          "frame-src 'none'; connect-src 'none'; worker-src 'none'")
# This test intentionally never clicks a link or a button.
RULES = """<script>
document.addEventListener('submit',e=>e.preventDefault(),true);
document.addEventListener('click',e=>e.preventDefault(),true);
</script>"""


def prepare(html, cases):
    if not isinstance(cases, dict) or len(cases) < 2:
        raise ValueError("需至少两种不同规格")
    ids = set()
    for option, row in cases.items():
        if not (option and isinstance(row, dict) and isinstance(row.get("id"), str)
                and row["id"] and isinstance(row.get("alt"), str) and row["alt"]):
            raise ValueError("规格需提供非空 id 和 alt 字符串")
        ids.add(row["id"])
    if len(ids) != len(cases):
        raise ValueError("规格 ID 重复")
    if re.search(r'<(?:link|base|iframe|object|embed|form)\b|http-equiv|\b(?:WebRTC|RTCPeerConnection|WebSocket)\b',
                 html, re.I):
        raise ValueError("请使用自包含展示页，移除网络功能、表单和嵌入内容")
    return (f'<!doctype html><meta http-equiv="Content-Security-Policy" content="{POLICY}">'
            + RULES + html)


def check_width(browser, width, source, cases):
    context = browser.new_context(viewport={"width": width, "height": 900},
                                  offline=True, service_workers="block", accept_downloads=False)
    blocked, errors = [], []

    def deny(route):
        blocked.append(True)
        route.abort()

    context.route("**/*", deny)
    page = context.new_page()
    page.set_default_timeout(2500)
    page.on("pageerror", lambda _: errors.append(True))
    try:
        page.set_content(source)
        nav = page.locator("nav a[data-qa-nav]")
        if not nav.is_visible() or not re.fullmatch("#[A-Za-z][A-Za-z0-9_-]*", nav.get_attribute("href") or ""):
            raise ValueError("缺少可见的本页导航")
        ref = nav.get_attribute("href")
        page.evaluate("ref => location.hash = ref", ref)
        page.wait_for_function("ref => location.hash === ref && document.querySelector(ref)?.getClientRects().length", arg=ref)
        selector = page.locator("select[data-qa-option]")
        if not selector.is_visible() or not selector.is_enabled():
            raise ValueError("缺少可切换的规格选择器")
        states = []
        for option, expected in cases.items():
            selector.select_option(value=option)
            page.wait_for_function("""e => {
                const id=document.querySelector('[data-qa-variant]');
                const img=document.querySelector('img[data-qa-image]');
                return id && (id.value ?? id.textContent.trim())===e.id &&
                    img && img.alt===e.alt && img.complete && img.naturalWidth>0 &&
                    img.currentSrc.startsWith('data:image/') && img.getBoundingClientRect().width>0
            }""", arg=expected)
            if not page.locator("img[data-qa-image]").is_visible():
                raise ValueError("变体图不可见")
            if not page.evaluate("w=>innerWidth===w && document.documentElement.scrollWidth<=w", width):
                raise ValueError("视口错误或页面横向溢出")
            states.append(page.locator("img[data-qa-image]").evaluate("img=>img.currentSrc"))
        if len(set(states)) < 2:
            raise ValueError("测试需要至少两种不同主图")
        if blocked or errors or len(context.pages) != 1:
            raise ValueError("检测到外部引用、页面异常或弹窗")
        return {"width": width, "checked_options": len(states), "status": "passed"}
    finally:
        context.close()


def run(html, cases):
    source = prepare(html, cases)
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        return {"status": "blocked", "reason": "缺 Playwright"}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, args=["--disable-background-networking",
                                                            "--host-resolver-rules=MAP * ~NOTFOUND"])
        except Error:
            reason = "浏览器未能启动" if Path(p.chromium.executable_path).is_file() else "缺本地 Playwright Chromium"
            return {"status": "blocked", "reason": reason}
        results = []
        try:
            for width in WIDTHS:
                try:
                    results.append(check_width(browser, width, source, cases))
                except (ValueError, Error) as exc:
                    results.append({"width": width, "status": "failed",
                                    "reason": str(exc) if isinstance(exc, ValueError) else "交互、加载或状态核对失败"})
        finally:
            browser.close()
    return {"status": "passed" if all(r["status"] == "passed" for r in results) else "failed",
            "widths": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page", type=Path)
    parser.add_argument("options", type=Path)
    args = parser.parse_args()
    try:
        report = run(args.page.read_text(encoding="utf-8"), json.loads(args.options.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False))
    sys.exit({"passed": 0, "failed": 1, "blocked": 2}[report["status"]])
