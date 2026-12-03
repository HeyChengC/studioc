# -*- coding: utf-8 -*-
"""国内直连就能搜的素材入口。

  python search.py "<关键词>" --type video|news|filing [-n 8]
      [--official] [--order totalrank|pubdate|click] [--max-dur 秒]
      [--source all|people|eastmoney|thepaper|cctv]

- video：搜 B站视频。权威官媒与知名科技/财经企业官号标 ★ 并自动置顶；--official 自动翻页/追加官媒词只筛官方号，--order 切排序，--max-dur 按秒数过滤长唠嗑。
- news：默认聚合人民网（含新华社原发链）+ 东方财富财经快讯 + 澎湃新闻，也可用 --source 指定单一入口（含 cctv 央视网）；自动按规范化标题与去协议 URL 去重，并将 http://*.people.com.cn / http://*.news.cn 等自动升级为 https://。
- filing：巨潮资讯的上市公司公告全文搜索，直接给 PDF 链接。

只用标准库，不走代理，单一新闻源失败自动降级不崩。拿到链接后：视频用 mediaclip 的 preview/get，网页用 medianews 截图，图片和 PDF 用 fetch.py。
"""
import argparse, datetime, http.cookiejar, html, json, math, re, sys, urllib.parse, urllib.request
from urllib.parse import urlparse, urlunparse

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'

# 权威官媒 / 主流财经与新闻媒体（不含泛子串「官方」，避免误伤粉丝团）
OFFICIAL_MEDIA = (
    '央视新闻', '央视财经', '央视网', '央视军事', '央视一套', '央视频', 'CCTV',
    '新华社', '新华网', '新华财经', '新华每日电讯', '人民日报', '人民网', '人民视觉',
    '光明日报', '光明网', '经济日报', '中国日报', '中国新闻网', '中新网', '中新经纬',
    '中国网', '中国网直播', '环球时报', '环球网', '玉渊谭天', '参考消息', '中国青年报',
    '共青团中央', '中国政府网', '国务院',
    '第一财经', '财新', '财联社', '澎湃新闻', '界面新闻', '观察者网', '新京报',
    '21世纪经济报道', '证券时报', '中国证券报', '上海证券报', '每日经济新闻',
    '经济观察报', '蓝鲸财经', '时代财经', '东方财富网', '凤凰卫视', '凤凰网',
    '看看新闻', '红星新闻', '极目新闻', '封面新闻', '九派新闻', '南方都市报', '南方周末',
    '北京日报', '上观新闻', '新民晚报', '直新闻', '深圳卫视',
)

# 知名科技 / 财经企业及监管机构官号
OFFICIAL_CORP = (
    '英伟达GeForce', 'NVIDIA英伟达', 'NVIDIA', '华为终端', '华为中国', '华为商城', '华为云', '华为开发者',
    '小米公司', '小米手机', '小米汽车', '雷军', '比亚迪汽车', '比亚迪', '宁德时代',
    '阿里云', '腾讯云', '百度', '字节跳动', '火山引擎', '京东', '美团', '大疆创新', 'DJI大疆创新',
    '苹果中国', 'Apple', '微软中国', 'Microsoft', '英特尔中国', 'AMD中国', '高通中国',
    '特斯拉', 'Tesla', '理想汽车', '蔚来', '小鹏汽车', '宇树科技', 'DeepSeek', '深度求索',
    '智谱清言', '月之暗面', '科大讯飞', '中芯国际', '上交所', '深交所', '证监会', '中国人民银行',
)

NON_OFFICIAL_HINTS = ('粉丝', '后援', '搬运', '切片', '解说', '吐槽', '讲堂', '复盘', '铁粉', '小站', '迷', '急先锋', '合集')

OFFICIAL_QUERY_SUFFIXES = ('央视新闻', '央视财经', '新华社', '观察者网', '玉渊谭天', '环球网')

HTTPS_UPGRADE_HOSTS = (
    'people.com.cn', 'people.cn', 'news.cn', 'xinhuanet.com', 'xinhua.org',
    'cctv.com', 'eastmoney.com', 'thepaper.cn',
)


def opener(referer=None):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [('User-Agent', UA), ('Accept-Language', 'zh-CN,zh;q=0.9')] + ([('Referer', referer)] if referer else [])
    return op


def clean(s):
    return html.unescape(re.sub(r'<[^>]+>', '', str(s or ''))).strip()


def is_official(author):
    au = clean(author)
    if not au:
        return False
    if any(bad in au for bad in NON_OFFICIAL_HINTS):
        return False
    au_low = au.lower()
    for k in OFFICIAL_MEDIA:
        if k.lower() in au_low and len(au) <= len(k) + 6:
            return True
    for k in OFFICIAL_CORP:
        kl = k.lower()
        if au_low == kl or (au_low.startswith(kl) and len(au) <= len(k) + 6):
            return True
    return False


def parse_dur(d):
    """解析 B站 duration（如 '0:28'、'5:8'、'122:8'、'1:05:30'）为秒数。"""
    if isinstance(d, (int, float)):
        return int(d)
    parts = [p for p in str(d or '').strip().split(':') if p.isdigit()]
    if not parts:
        return None
    sec = 0
    for p in parts:
        sec = sec * 60 + int(p)
    return sec


def upgrade_url(url):
    u = str(url or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    p = urlparse(u)
    host = (p.hostname or '').lower()
    if p.scheme == 'http' and any(host == h or host.endswith('.' + h) for h in HTTPS_UPGRADE_HOSTS):
        u = urlunparse(p._replace(scheme='https'))
    return u


def norm_url(url):
    u = upgrade_url(url)
    p = urlparse(u)
    host = (p.hostname or '').lower()
    path = (p.path or '').rstrip('/')
    qs = urllib.parse.parse_qsl(p.query, keep_blank_values=False)
    qs = [(k, v) for k, v in qs if not k.lower().startswith(('utm_', 'spm', 'from', 'share'))]
    qstr = urllib.parse.urlencode(qs)
    return '%s%s%s' % (host, path, ('?' + qstr) if qstr else '')


def norm_title(title):
    t = clean(title)
    return re.sub(r'[\s\u3000|丨｜—–\-·•,，。、：:；;“”"\'‘’（）()【】\[\]《》<>?!？！]+', '', t).lower()


def _bili_fetch_page(op, q, page=1, order='totalrank'):
    u = ('https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=%d&order=%s&keyword=%s'
         % (page, urllib.parse.quote(order), urllib.parse.quote(q)))
    last_err = None
    for _ in range(2):
        try:
            d = json.loads(op.open(u, timeout=15).read().decode('utf-8'))
            if d.get('code') != 0:
                raise RuntimeError('B站搜索没成：%s' % d.get('message'))
            return [x for x in (d.get('data') or {}).get('result', []) if x.get('bvid')]
        except Exception as e:
            last_err = e
    raise last_err


def video(q, n, official=False, order='totalrank', max_dur=None):
    op = opener('https://search.bilibili.com/')
    for i in range(2):
        try:
            op.open('https://www.bilibili.com/', timeout=12).read()
            break
        except Exception:
            if i == 1:
                raise

    seen = set()
    items = []
    q_tokens = [t.lower() for t in re.split(r'\s+', q.strip()) if len(t) >= 2] or [q.strip().lower()]

    def absorb(rows, require_kw=False):
        for x in rows:
            bv = x.get('bvid')
            if not bv or bv in seen:
                continue
            dur_s = parse_dur(x.get('duration'))
            if max_dur is not None and dur_s is not None and dur_s > max_dur:
                continue
            off = is_official(x.get('author', ''))
            if official and not off:
                continue
            if require_kw:
                hay = (clean(x.get('title')) + ' ' + clean(x.get('description')) + ' ' + str(x.get('tag') or '')).lower()
                if not any(tok in hay for tok in q_tokens):
                    continue
            seen.add(bv)
            x['_official'] = off
            items.append(x)

    # 先查原词第 1 页；若 --official 或第 1 页未命中官方号，补查第 2 页
    absorb(_bili_fetch_page(op, q, page=1, order=order))
    if len(items) < n or (not official and not any(x['_official'] for x in items)):
        try:
            absorb(_bili_fetch_page(op, q, page=2, order=order))
        except Exception:
            pass

    # --official 模式下自动向权威官媒追加检索词（要求命中原关键词防跑题），直到凑够 n 条或遍历完
    if official and len(items) < n:
        for suf in OFFICIAL_QUERY_SUFFIXES:
            if len(items) >= n:
                break
            if suf in q:
                continue
            try:
                absorb(_bili_fetch_page(op, '%s %s' % (q, suf), page=1, order=order), require_kw=True)
            except Exception:
                continue

    # 官方号 ★ 自动置顶，组内保持接口排序
    items.sort(key=lambda x: 0 if x['_official'] else 1)
    if not items:
        hint = '（可去掉 --official / 放宽 --max-dur，或改用 --type news --source cctv）' if (official or max_dur) else ''
        print('未在 B站找到符合条件的视频%s' % hint)
        return

    for x in items[:n]:
        au = clean(x.get('author', ''))
        day = datetime.date.fromtimestamp(x['pubdate']).isoformat() if x.get('pubdate') else ''
        print('%s %s | %s | %s | %s | https://www.bilibili.com/video/%s' % (
            '★' if x['_official'] else ' ', day, x.get('duration'), au, clean(x.get('title')), x.get('bvid')))


def _news_people(q, n):
    body = json.dumps({'key': q, 'page': 1, 'limit': max(n * 2, 16), 'hasTitle': True, 'hasContent': True,
                       'isFuzzy': True, 'type': 0, 'sortType': 2, 'startTime': 0, 'endTime': 0}).encode('utf-8')
    req = urllib.request.Request('http://search.people.cn/search-platform/front/search', data=body,
                                 headers={'Content-Type': 'application/json'})
    d = json.loads(opener('http://search.people.cn/').open(req, timeout=12).read().decode('utf-8'))
    out = []
    for r in ((d.get('data') or {}).get('records') or []):
        ts = r.get('displayTime') or r.get('inputTime')
        day = datetime.date.fromtimestamp(int(ts) / 1000).isoformat() if str(ts).isdigit() else ''
        src = clean(r.get('originName') or '人民网')
        raw_url = r.get('originUrl') if str(r.get('originUrl', '')).startswith('http') else r.get('url')
        url = upgrade_url(raw_url)
        title = clean(r.get('title'))
        if title and url:
            out.append({'day': day, 'src': src, 'title': title, 'url': url, 'provider': 'people', 'prio': 0})
    return out


def _news_eastmoney(q, n):
    param = {
        'uid': '', 'keyword': q, 'type': ['cmsArticleWebOld'],
        'client': 'web', 'clientType': 'web', 'clientVersion': 'curr',
        'param': {'cmsArticleWebOld': {'searchScope': 'default', 'sort': 'default', 'pageIndex': 1,
                                       'pageSize': max(n, 10), 'preTag': '', 'postTag': ''}},
    }
    u = 'https://search-api-web.eastmoney.com/search/jsonp?cb=j&param=' + urllib.parse.quote(json.dumps(param, ensure_ascii=False))
    raw = opener('https://so.eastmoney.com/').open(u, timeout=12).read().decode('utf-8', 'ignore').strip()
    m = re.search(r'^j\((.*)\)$', raw, re.S)
    if not m:
        return []
    d = json.loads(m.group(1))
    out = []
    for it in ((d.get('result') or {}).get('cmsArticleWebOld') or []):
        day = str(it.get('date') or '')[:10]
        src = clean(it.get('mediaName') or '东方财富')
        title = clean(it.get('title'))
        url = upgrade_url(it.get('url'))
        if title and url:
            out.append({'day': day, 'src': src, 'title': title, 'url': url, 'provider': 'eastmoney', 'prio': 2})
    return out


def _news_thepaper(q, n):
    body = json.dumps({'word': q, 'orderType': 3, 'pageNum': 1, 'pageSize': max(n, 8), 'searchType': 1}).encode('utf-8')
    req = urllib.request.Request('https://api.thepaper.cn/search/web/news', data=body,
                                 headers={'Content-Type': 'application/json'})
    d = json.loads(opener('https://www.thepaper.cn/').open(req, timeout=12).read().decode('utf-8'))
    out = []
    for it in ((d.get('data') or {}).get('list') or []):
        cid = it.get('contId')
        if not cid:
            continue
        ts = it.get('pubTimeLong')
        day = datetime.date.fromtimestamp(int(ts) / 1000).isoformat() if str(ts).isdigit() else str(it.get('pubTime') or '')[:10]
        title = clean(it.get('name'))
        url = 'https://www.thepaper.cn/newsDetail_forward_%s' % cid
        if title:
            out.append({'day': day, 'src': '澎湃新闻', 'title': title, 'url': url, 'provider': 'thepaper', 'prio': 1})
    return out


def _news_cctv(q, n):
    u = ('https://search.cctv.com/ifsearch.php?page=1&qtext=%s&sort=date&pageSize=%d&type=web&vtime=-1&datepid=1&channel=&pageflag=0&qtext_str=%s'
         % (urllib.parse.quote(q), max(n, 10), urllib.parse.quote(q)))
    d = json.loads(opener('https://search.cctv.com/').open(u, timeout=12).read().decode('utf-8', 'ignore'))
    out = []
    for it in (d.get('list') or []):
        day = str(it.get('uploadtime') or '')[:10]
        src = clean(it.get('channel') or '央视网')
        title = clean(it.get('all_title') or it.get('title'))
        url = upgrade_url(it.get('urllink'))
        if title and url:
            out.append({'day': day, 'src': src, 'title': title, 'url': url, 'provider': 'cctv', 'prio': 0})
    return out


def _dedupe_news(rows):
    seen_urls, seen_titles = set(), set()
    out = []
    for r in rows:
        nu = norm_url(r['url'])
        nt = norm_title(r['title'])
        if not nu or not nt:
            continue
        if nu in seen_urls or nt in seen_titles:
            continue
        seen_urls.add(nu)
        seen_titles.add(nt)
        out.append(r)
    return out


def news(q, n, source='all'):
    fetchers = {
        'people': _news_people,
        'eastmoney': _news_eastmoney,
        'thepaper': _news_thepaper,
        'cctv': _news_cctv,
    }
    plan = ['people', 'eastmoney', 'thepaper'] if source == 'all' else [source]
    buckets = {}
    errors = []
    for name in plan:
        try:
            buckets[name] = _dedupe_news(fetchers[name](q, n))
        except Exception as e:
            errors.append('%s:%s' % (name, str(e)[:60]))
            buckets[name] = []

    if all(not buckets[k] for k in plan) and len(errors) == len(plan):
        raise RuntimeError('全部新闻入口失败（%s）' % '；'.join(errors))

    if source != 'all':
        merged = buckets[source][:n]
    else:
        # 聚合去重：优先保留人民网/新华网原发链接，同时确保高时效财经/科技快讯不被旧稿淹没
        people_rows = buckets.get('people', [])
        fresh_rows = _dedupe_news(buckets.get('eastmoney', []) + buckets.get('thepaper', []))
        fresh_rows.sort(key=lambda r: (r['day'], -r['prio']), reverse=True)
        # 人民网按日期排；聚合时保底纳入权威原发稿（最多占一半），其余补高时效快讯，再统一去重按日期降序
        p_quota = min(len(people_rows), max(2, math.ceil(n / 2))) if people_rows else 0
        f_quota = max(n - p_quota, 0)
        picked = _dedupe_news(people_rows[:p_quota] + fresh_rows[:f_quota] + people_rows[p_quota:] + fresh_rows[f_quota:])
        picked.sort(key=lambda r: (r['day'], -r['prio']), reverse=True)
        merged = picked[:n]

    if not merged:
        print('未搜到匹配「%s」的新闻' % q)
        return
    for r in merged:
        print('%s | %s | %s | %s' % (r['day'], r['src'], r['title'], r['url']))


def filing(q, n):
    u = ('http://www.cninfo.com.cn/new/fulltextSearch/full?searchkey=%s&sdate=&edate=&isfulltext=false'
         '&sortName=pubdate&sortType=desc&pageNum=1' % urllib.parse.quote(q))
    d = json.loads(opener('http://www.cninfo.com.cn/').open(u, timeout=15).read().decode('utf-8'))
    for a in (d.get('announcements') or [])[:n]:
        ts = a.get('announcementTime')
        day = datetime.date.fromtimestamp(int(ts) / 1000).isoformat() if ts else ''
        print('%s | %s %s | %s | http://static.cninfo.com.cn/%s' % (
            day, a.get('secCode'), a.get('secName'), clean(a.get('announcementTitle')), a.get('adjunctUrl')))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('query')
    ap.add_argument('--type', choices=['video', 'news', 'filing'], default='news')
    ap.add_argument('-n', type=int, default=8)
    ap.add_argument('--official', action='store_true', help='仅 video：只筛权威官媒/企业官号 ★，自动翻页并追加官媒词检索')
    ap.add_argument('--order', choices=['totalrank', 'pubdate', 'click'], default='totalrank', help='仅 video：B站排序方式')
    ap.add_argument('--max-dur', type=int, default=None, help='仅 video：时长上限（秒），过滤长唠嗑')
    ap.add_argument('--source', choices=['all', 'people', 'eastmoney', 'thepaper', 'cctv'], default='all',
                    help='仅 news：默认 all 聚合人民网+东方财富+澎湃，或指定单一入口')
    a = ap.parse_args()
    try:
        if a.type == 'video':
            video(a.query, a.n, official=a.official, order=a.order, max_dur=a.max_dur)
        elif a.type == 'news':
            news(a.query, a.n, source=a.source)
        else:
            filing(a.query, a.n)
    except Exception as e:
        sys.exit('搜索失败：%s（接口可能改了，改用浏览器到网站上搜）' % str(e)[:160])


if __name__ == '__main__':
    main()
