"""Read a website for a new project: scrape it, and fall back to the browser-rendered page when it is thin."""
import os
import traceback

from pipeline.scrape import apply_rendered_colors, normalize, scrape, thin, word_count
from pipeline.screenshot import visit


def read_site(url, pdir):
    """Scrape the plain HTML; if it is thin (JS-built site, redirect stub) or blocked, use the page as the browser
    rendered it. The browser visit also takes the screenshot for the site_tour scene."""
    site_dir = os.path.join(pdir, 'site')
    site, err = None, None
    try:
        site = scrape(url, site_dir)
    except Exception as e:
        err = e
    v = visit(normalize(url), os.path.join(site_dir, 'shot.png'))
    if v and v.get('html') and (site is None or thin(site)):
        try:
            rendered = scrape(url, site_dir, html=v['html'], final=v['url'])
            if site is None or word_count(rendered) > word_count(site):
                if site and site.get('logo') and not rendered.get('logo'):
                    rendered['logo'] = site['logo']
                site = rendered
        except Exception:
            traceback.print_exc()
    if site is None:
        raise err
    if v and v.get('colors'):
        site['colors'] = apply_rendered_colors(site['colors'], v['colors'])
    site['shot'] = v['shot'] if v else None
    return site
