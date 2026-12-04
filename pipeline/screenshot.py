"""Full-page phone-size screenshot of a website, for the site_tour scene, plus the rendered page HTML
(used when the plain download has almost no text because the site builds its content with JavaScript).

Optional: needs `pip install playwright` and `python -m playwright install chromium`. Without them, or if the
page fails to load, capture() returns None and the video simply has no screenshot scene.

Every request the page makes (redirects, images, scripts) goes through check_url, so a site can't point the
browser at private or internal addresses.
"""
import os
import urllib.parse

from .scrape import UnsafeURL, check_url

WIDTH, HEIGHT, SCALE = 390, 844, 2
MAX_HEIGHT = 4200          # css px of page kept; the video scrolls through at most about 3 screens
TIMEOUT_MS = 20000
MAX_HTML = 3_000_000

# common cookie-banner buttons, clicked so the banner doesn't cover the page
CONSENT = ['Accept all', 'Accept All', 'Accept', 'I agree', 'Agree', 'Allow all', 'Got it', 'OK']


# the colours the page actually shows: background, body text, and the most common filled button
COLORS_JS = """() => {
  const rgb = c => { const m = (c || '').match(/rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?/);
    if (!m || (m[4] !== undefined && +m[4] < 0.9)) return null;
    return '#' + [m[1], m[2], m[3]].map(x => (+x | 0).toString(16).padStart(2, '0')).join('').toUpperCase(); };
  const bs = getComputedStyle(document.body), hs = getComputedStyle(document.documentElement);
  const counts = {};
  for (const el of document.querySelectorAll('a, button')) {
    const r = el.getBoundingClientRect();
    if (r.width < 60 || r.height < 28 || r.top > 2500) continue;
    const c = rgb(getComputedStyle(el).backgroundColor);
    if (c) counts[c] = (counts[c] || 0) + r.width * r.height;
  }
  const buttons = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(x => x[0]).slice(0, 5);
  return {bg: rgb(bs.backgroundColor) || rgb(hs.backgroundColor) || '#FFFFFF', ink: rgb(bs.color), buttons};
}"""


def available():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def capture(url, out_path):
    v = visit(url, out_path)
    return v['shot'] if v else None


def visit(url, out_path):
    """Open the page in a real browser. Returns {shot, html, url} (the rendered DOM and where the page ended up),
    or None if the browser isn't installed or the page failed to load."""
    if not available():
        return None
    from playwright.sync_api import sync_playwright
    checked = {}

    def allowed(u):
        p = urllib.parse.urlparse(u)
        if p.scheme in ('data', 'blob', 'about'):
            return True
        key = (p.scheme, p.hostname, p.port)
        if key not in checked:
            try:
                check_url(u)
                checked[key] = True
            except UnsafeURL:
                checked[key] = False
        return checked[key]

    def route(r):
        if allowed(r.request.url):
            r.continue_()
        else:
            r.abort()

    try:
        check_url(url)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=['--disable-dev-shm-usage'])
            try:
                ctx = browser.new_context(viewport={'width': WIDTH, 'height': HEIGHT}, device_scale_factor=SCALE,
                                          is_mobile=True, has_touch=True, accept_downloads=False,
                                          service_workers='block',
                                          user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) '
                                                     'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 '
                                                     'Safari/604.1 PromoShorts')
                ctx.route('**/*', route)
                page = ctx.new_page()
                page.set_default_timeout(TIMEOUT_MS)
                page.goto(url, wait_until='load', timeout=TIMEOUT_MS)
                try:   # JS redirects and client-side rendering settle a moment after 'load'
                    page.wait_for_load_state('networkidle', timeout=5000)
                except Exception:
                    pass
                if not allowed(page.url):
                    return None
                for label in CONSENT:
                    try:
                        btn = page.get_by_role('button', name=label, exact=True)
                        if btn.count():
                            btn.first.click(timeout=1500)
                            break
                    except Exception:
                        continue
                # scroll through once so lazy images load, then back to the top
                page.evaluate("""async (max) => {
                    for (let y = 0; y < Math.min(document.body.scrollHeight, max); y += 600) {
                        window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120));
                    }
                    window.scrollTo(0, 0); await new Promise(r => setTimeout(r, 400));
                }""", MAX_HEIGHT)
                height = min(MAX_HEIGHT, page.evaluate('document.documentElement.scrollHeight') or HEIGHT)
                os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
                page.screenshot(path=out_path, full_page=True, clip={'x': 0, 'y': 0, 'width': WIDTH, 'height': height})
                try:
                    colors = page.evaluate(COLORS_JS)
                except Exception:
                    colors = {}
                return dict(shot=out_path, html=page.content()[:MAX_HTML], url=page.url, colors=colors)
            finally:
                browser.close()
    except Exception as e:
        print('screenshot failed for %s: %s' % (url, type(e).__name__))
        return None
