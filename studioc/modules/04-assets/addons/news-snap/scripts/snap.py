# -*- coding: utf-8 -*-
"""新闻原文截图 + 关键句的位置（画荧光笔用）。

  python snap.py <网址> --project <项目> --name <名字> [--find 关键句 关键句…] [--to 正文里的一句话] [--off 140] [--for l03]

做法：关掉弹窗和挡住正文的悬浮条 → 把标题（或 --to 那句话）滚到离顶 off 像素 → 等字体加载完 → 量关键句的框 → 截图。
先量后截，而且都在字体加载完以后做，不然荧光笔和字会对不齐。
输出 04-assets/news/<名字>.png（1600×1000 视口，2 倍像素）和 04-assets/news/news.json，并登记进 04-assets/sources.json。
依赖 Python 版 Playwright（pip install playwright；python -m playwright install chromium）。没装 Chromium 时改用本机的 Edge 或 Chrome。
"""
import argparse, datetime, json, os, re, sys, time
from urllib.parse import urlparse

STRIP = """() => {
  for (const e of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(e);
    if ((cs.position === 'fixed' || cs.position === 'sticky') && e.getBoundingClientRect().height > 40) e.remove();
  }
  document.documentElement.style.height = 'auto';
  document.documentElement.style.overflowY = 'auto';
  document.body.style.height = 'auto';
  document.body.style.maxHeight = 'none';
  document.body.style.overflowY = 'visible';
  document.body.style.filter = 'none';
}"""
SCROLL = """([o, to]) => {
  let el = document.querySelector('h1');
  let found = !to;
  if (to) {
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (n.textContent.includes(to)) { el = n.parentElement; found = true; break; }
    }
  }
  if (!el) return {found, scrolled: false, top: null};
  const y0 = el.getBoundingClientRect().top + window.scrollY;
  window.scrollTo(0, Math.max(0, y0 - o));
  let top = el.getBoundingClientRect().top;
  if (top > window.innerHeight - 80 || top < 0) {
    el.scrollIntoView({block: 'start'});
    window.scrollBy(0, -o);
    top = el.getBoundingClientRect().top;
  }
  return {found, scrolled: true, top: Math.round(top)};
}"""
MEASURE = """words => { const h = document.querySelector('h1'); const hr = h ? h.getBoundingClientRect() : null; const hits = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) for (const k of words) { const i = n.textContent.indexOf(k); if (i < 0) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + k.length); const bb = r.getBoundingClientRect();
    if (bb.width > 0 && bb.top > 0 && bb.top < innerHeight)
      hits.push({k, tag: n.parentElement.tagName, rects: [...r.getClientRects()].map(q => [q.left, q.top, q.width, q.height].map(v => Math.round(v * 10) / 10))}); }
  return {h1: hr ? [hr.left, hr.top, hr.width, hr.height].map(Math.round) : null, h1text: h ? h.innerText.trim() : '', hits}; }"""
SITES = {'news.cn': '新华网', 'xinhuanet.com': '新华网', 'xinhua.org': '新华网', 'people.com.cn': '人民网', 'cctv.com': '央视网',
         'chinanews.com.cn': '中新网', 'chinanews.com': '中新网', 'gmw.cn': '光明网', 'ce.cn': '中国经济网',
         'yicai.com': '第一财经', 'jiemian.com': '界面新闻', 'ithome.com': 'IT之家', 'thepaper.cn': '澎湃新闻',
         'caixin.com': '财新', 'cnstock.com': '上海证券报', 'stcn.com': '证券时报', 'cls.cn': '财联社', '21jingji.com': '21世纪经济报道',
         'sina.com.cn': '新浪', '163.com': '网易', 'qq.com': '腾讯网',
         'gov.cn': '中国政府网', 'pbc.gov.cn': '中国人民银行', 'csrc.gov.cn': '证监会', 'stats.gov.cn': '国家统计局',
         'mof.gov.cn': '财政部', 'ndrc.gov.cn': '国家发改委'}


def site_name(url):
    host = urlparse(url).hostname or ''
    return next((v for k, v in SITES.items() if host == k or host.endswith('.' + k)), host)


def launch(pw):
    for kw in ({}, {'channel': 'msedge'}, {'channel': 'chrome'}):
        try:
            return pw.chromium.launch(**kw)
        except Exception:
            continue
    sys.exit('没有可用的浏览器：python -m playwright install chromium，或者装 Edge / Chrome')


def register(proj, item):
    d = os.path.join(proj, '04-assets')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'sources.json')
    lk = os.path.join(d, '.sources.lock')
    end = time.time() + 30
    while True:
        try:
            with open(lk, 'x', encoding='utf-8') as f:
                f.write(str(os.getpid()))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lk) > 60:
                    os.remove(lk)
                    continue
            except OSError:
                continue
            if time.time() > end:
                sys.exit('sources.json 锁等待超时：%s' % lk)
            time.sleep(0.05)
    try:
        try:
            S = json.load(open(p, encoding='utf-8'))
        except (OSError, ValueError):
            S = {'spec': 'studio/1', 'items': []}
        if not isinstance(S, dict):
            S = {'spec': 'studio/1', 'items': []}
        S.setdefault('spec', 'studio/1')
        S['items'] = [x for x in S.setdefault('items', []) if isinstance(x, dict) and x.get('id') != item['id']] + [item]
        tmp = '%s.%d.%x.tmp' % (p, os.getpid(), int(time.time() * 1e6))
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(S, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    finally:
        try:
            os.remove(lk)
        except OSError:
            pass


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('url'); ap.add_argument('--project', required=True); ap.add_argument('--name', required=True)
    ap.add_argument('--find', nargs='*', default=[]); ap.add_argument('--to'); ap.add_argument('--off', type=int, default=140)
    ap.add_argument('--for', dest='for_', default='')
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    proj = os.path.abspath(a.project)
    out_dir = os.path.join(proj, '04-assets', 'news')
    os.makedirs(out_dir, exist_ok=True)
    name = re.sub(r'[\\/:*?"<>|\s]+', '_', a.name)
    png = os.path.join(out_dir, name + '.png')
    with sync_playwright() as pw:
        b = launch(pw)
        ctx = b.new_context(viewport={'width': 1600, 'height': 1000}, device_scale_factor=2, locale='zh-CN',
                            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36')
        p = ctx.new_page()
        try:
            p.goto(a.url, wait_until='domcontentloaded', timeout=45000)
        except Exception as e:
            print('打开慢或没打开完：%s' % str(e).splitlines()[0][:120])
        p.wait_for_timeout(4000)
        for _ in range(3):
            try:
                p.evaluate(STRIP)
            except Exception:
                pass
            p.wait_for_timeout(600)
        sc = p.evaluate(SCROLL, [a.off, a.to])
        p.evaluate('() => document.fonts.ready')
        p.wait_for_timeout(1200)
        try:
            p.evaluate(STRIP)
        except Exception:
            pass
        info = p.evaluate(MEASURE, a.find)
        p.screenshot(path=png)
        title = p.title()
        b.close()
    meta_p = os.path.join(out_dir, 'news.json')
    meta = json.load(open(meta_p, encoding='utf-8')) if os.path.exists(meta_p) else {'spec': 'studio/1'}
    meta[name] = {'file': '04-assets/news/%s.png' % name, 'url': a.url, 'title': title, 'scale': 2, 'viewport': [1600, 1000], **info}
    tmp_m = '%s.%d.%x.tmp' % (meta_p, os.getpid(), int(time.time() * 1e6))
    with open(tmp_m, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp_m, meta_p)
    register(proj, {'id': name, 'file': '04-assets/news/%s.png' % name, 'kind': 'image', 'for': [x for x in a.for_.split(',') if x],
                    'src_url': a.url, 'license': 'unknown', 'author': site_name(a.url),
                    'note': '新闻原文截图《%s》，%s 截取' % ((info.get('h1text') or title)[:40], datetime.date.today().isoformat())})
    blocked = re.search(r'验证|captcha|访问受限|access denied|404', title + info.get('h1text', ''), re.I)
    missing = [k for k in a.find if k not in {h['k'] for h in info['hits']}]
    to_note = '；页面里没找到定位句 --to' if (a.to and not (sc or {}).get('found')) else ''
    print('%s %s｜%s｜关键句命中 %d 处%s%s' % (name, '【可能被拦了，看截图】' if blocked else '', (info.get('h1text') or title)[:60],
                                       len(info['hits']), '；这屏里没找到：' + '、'.join(missing) if missing else '', to_note))
    print('截图 04-assets/news/%s.png，框坐标在 news.json（网页 CSS 像素，图是 2 倍）；已登记进 sources.json' % name)


if __name__ == '__main__':
    main()
