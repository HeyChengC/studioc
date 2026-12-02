# -*- coding: utf-8 -*-
"""国内直连就能搜的素材入口。

  python search.py "<关键词>" --type video|news|filing [-n 8]

- video：搜 B站视频。上传者是官方媒体或机构的标 ★，优先用这些，转载号要追到原发方。
- news：人民网的全站搜索，里面也收了新华社等转发的稿件。有原发链接的给原发链接。
- filing：巨潮资讯的上市公司公告全文搜索，直接给 PDF 链接。

只用标准库，不走代理。拿到链接后：视频用 footage 的 get 下一段，网页用 news-snap 截图，图片和 PDF 用 fetch.py。
"""
import argparse, datetime, http.cookiejar, html, json, re, sys, urllib.parse, urllib.request

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
OFFICIAL = ('央视新闻', '央视财经', '央视网', 'CCTV', '新华社', '新华网', '人民日报', '人民网', '中国新闻网', '中新网', '中国日报',
            '环球时报', '第一财经', '财新', '澎湃新闻', '界面新闻', '新京报', '21世纪经济报道', '经济日报', '证券时报', '中国证券报',
            '上海证券报', '每日经济新闻', '国务院', '中国政府网', '官方')


def opener(referer=None):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [('User-Agent', UA), ('Accept-Language', 'zh-CN,zh;q=0.9')] + ([('Referer', referer)] if referer else [])
    return op


def clean(s):
    return html.unescape(re.sub(r'<[^>]+>', '', str(s or ''))).strip()


def video(q, n):
    op = opener('https://search.bilibili.com/')
    op.open('https://www.bilibili.com/', timeout=15).read()
    d = json.loads(op.open('https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=1&keyword='
                           + urllib.parse.quote(q), timeout=15).read().decode('utf-8'))
    if d.get('code') != 0:
        sys.exit('B站搜索没成：%s' % d.get('message'))
    for x in [x for x in (d.get('data') or {}).get('result', []) if x.get('bvid')][:n]:
        au = x.get('author', '')
        day = datetime.date.fromtimestamp(x['pubdate']).isoformat() if x.get('pubdate') else ''
        print('%s %s | %s | %s | %s | https://www.bilibili.com/video/%s' % (
            '★' if any(k in au for k in OFFICIAL) else ' ', day, x.get('duration'), au, clean(x.get('title')), x.get('bvid')))


def news(q, n):
    body = json.dumps({'key': q, 'page': 1, 'limit': n, 'hasTitle': True, 'hasContent': True, 'isFuzzy': True,
                       'type': 0, 'sortType': 2, 'startTime': 0, 'endTime': 0}).encode('utf-8')
    req = urllib.request.Request('http://search.people.cn/search-platform/front/search', data=body,
                                 headers={'Content-Type': 'application/json'})
    d = json.loads(opener('http://search.people.cn/').open(req, timeout=15).read().decode('utf-8'))
    for r in ((d.get('data') or {}).get('records') or [])[:n]:
        ts = r.get('displayTime') or r.get('inputTime')
        day = datetime.date.fromtimestamp(int(ts) / 1000).isoformat() if str(ts).isdigit() else ''
        src = r.get('originName') or '人民网'
        url = r.get('originUrl') if str(r.get('originUrl', '')).startswith('http') else r.get('url')
        print('%s | %s | %s | %s' % (day, src, clean(r.get('title')), url))


def filing(q, n):
    u = ('http://www.cninfo.com.cn/new/fulltextSearch/full?searchkey=%s&sdate=&edate=&isfulltext=false'
         '&sortName=pubdate&sortType=desc&pageNum=1' % urllib.parse.quote(q))
    d = json.loads(opener('http://www.cninfo.com.cn/').open(u, timeout=15).read().decode('utf-8'))
    for a in (d.get('announcements') or [])[:n]:
        ts = a.get('announcementTime')
        day = datetime.date.fromtimestamp(int(ts) / 1000).isoformat() if ts else ''
        print('%s | %s %s | %s | http://static.cninfo.com.cn/%s' % (day, a.get('secCode'), a.get('secName'),
                                                                    clean(a.get('announcementTitle')), a.get('adjunctUrl')))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('query'); ap.add_argument('--type', choices=['video', 'news', 'filing'], default='news')
    ap.add_argument('-n', type=int, default=8)
    a = ap.parse_args()
    try:
        {'video': video, 'news': news, 'filing': filing}[a.type](a.query, a.n)
    except Exception as e:
        sys.exit('搜索失败：%s（接口可能改了，改用浏览器到网站上搜）' % str(e)[:120])


if __name__ == '__main__':
    main()
