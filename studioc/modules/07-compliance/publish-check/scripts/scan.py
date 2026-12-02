# -*- coding: utf-8 -*-
"""从项目的文字里找合规线索，写到 07-compliance/work/candidates.json。只是线索，不下结论。

  python scan.py <项目文件夹> --stage script|final

script 阶段扫 01-topic/topic.md、02-script/script.json；final 阶段再加 03-voice/words.json（实际念的）、
06-cover/meta.json（标题、标签、发布文案）、04-assets/sources.json（授权、AI 生成）、frames.py 读出的画面文字。只用标准库。
"""
import argparse, datetime, json, os, re, sys, unicodedata

TLD = r'(?:com|cn|net|org|io|ai|app|dev|top|xyz|vip|cc|me|tv|shop|site|link|info)'
RULES = [
    ('网址', r'(?:https?://|www\.)[^\s，。；、<>"]+|\b[a-z0-9-]{2,}\.' + TLD + r'\b(?:/[^\s，。；]*)?', '导流 / 外链：看平台规定和有没有引导动作（清单 H1、K3）'),
    ('邮箱', r'[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}', '联系方式导流（H1）'),
    ('手机号', r'(?<!\d)1[3-9]\d{9}(?!\d)', '联系方式导流或隐私（H1、A3）'),
    ('社交账号', r'(?:微信|vx|wx|v信|威信|qq|扣扣|企鹅)\s*(?:号)?\s*[:：]?\s*[a-z0-9_-]{5,}', '联系方式导流（H1）'),
    ('引导动作', r'加我|私信我|私信领取|主页领取|评论区扣|扣1|进群|拉你进', '导流引导：看后面接的是不是站外（H1）'),
    ('买卖建议', r'买入|卖出|加仓|减仓|满仓|抄底|建仓|上车|梭哈|目标价|止损位|闭眼买', '可能是投资建议：有没有点名具体标的、是不是对观众说（F1）'),
    ('股票代码', r'(?<![\d.])(?:60|68|00|30)\d{4}(?![\d.%])', '和买卖建议一起出现就是荐股风险（F1）'),
    ('收益承诺', r'稳赚|保本|翻倍|包赚|稳赢|躺赚|零风险|无风险|收益(?:率)?高达', '收益承诺（F2）'),
    ('虚拟货币', r'比特币|以太坊|虚拟币|币圈|带单|空投|usdt|稳定币|\brwa\b', '看是不是推荐交易、带单或包装金融推广（F5）'),
    ('绝对化用语', r'最好|最佳|第一|唯一|顶级|国家级|史上最|万能', '只在商业推广里算问题（A6）'),
    ('医疗功效', r'治愈|根治|疗效|特效药|包治|降血压|降血糖|抗癌', '功效承诺（A5）'),
    ('AI 相关', r'ai\s*生成|ai\s*配音|数字人|声音克隆|换脸|aigc', '用了 AI 就要声明（G1）'),
]
RULES = [(k, re.compile(p, re.I), h) for k, p, h in RULES]
LIMITED = re.compile(r'(\bNC\b|\bND\b|\bSA\b|非商|禁止演绎|相同方式共享|仅供学习|个人学习)', re.I)


def norm(s):
    s = unicodedata.normalize('NFKC', str(s or ''))
    s = re.sub('[​-‏⁠﻿]', '', s)
    return re.sub(r'(?<=[a-z0-9])\s*(?:点|點|\[dot\]|\(dot\))\s*(?=[a-z])', '.', s, flags=re.I)


def rj(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def texts(proj, stage):
    """产出 (where, ref, x_at, 文字)"""
    P = lambda *a: os.path.join(proj, *a)
    topic = P('01-topic', 'topic.md')
    if os.path.exists(topic):
        for i, line in enumerate(open(topic, encoding='utf-8'), 1):
            yield 'script', 'topic.md:%d' % i, None, line
    s = rj(P('02-script', 'script.json')) or {}
    for l in s.get('lines') or []:
        if isinstance(l, dict):
            yield ('subtitle' if stage == 'final' else 'script'), l.get('id'), None, l.get('text')
    if stage != 'final':
        return
    w = rj(P('03-voice', 'words.json')) or {}
    for l in w.get('lines') or []:
        if isinstance(l, dict):
            yield 'audio', l.get('id'), l.get('start'), l.get('text')
    m = rj(P('06-cover', 'meta.json')) or {}
    for i, t in enumerate(m.get('titles') or []):
        yield 'title', 'titles[%d]' % i, None, t
    if m.get('desc'):
        yield 'desc', 'desc', None, m['desc']
    if m.get('tags'):
        yield 'tag', 'tags', None, ' '.join(map(str, m.get('tags')))
    for plat, o in (m.get('per_platform') or {}).items():
        if isinstance(o, dict):
            for k in ('title', 'desc', 'text'):      # text 是 X 的帖子正文
                if o.get(k):
                    yield ('title' if k == 'title' else 'desc'), '%s.%s' % (plat, k), None, o[k]
            if o.get('tags'):
                yield 'tag', '%s.tags' % plat, None, ' '.join(map(str, o['tags']))
    for f in (rj(P('07-compliance', 'work', 'frames', 'ocr.json')) or {}).get('frames') or []:
        if f.get('text'):
            yield 'frame', f.get('file'), f.get('t'), f.get('text')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--stage', choices=['script', 'final'], required=True)
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    if not os.path.exists(os.path.join(proj, 'project.json')):
        sys.exit('不是 Studio C 项目文件夹（缺 project.json）：%s' % proj)
    items = []
    for where, ref, at, t in texts(proj, a.stage):
        n = norm(t)
        for kind, rx, hint in RULES:
            for m in rx.finditer(n):
                ctx = n[max(0, m.start() - 12): m.end() + 12].strip()
                items.append({'where': where, 'ref': ref, 'x_at': at, 'kind': kind, 'matched': m.group(0), 'context': ctx, 'hint': hint})
    if a.stage == 'final':
        w = rj(os.path.join(proj, '03-voice', 'words.json')) or {}
        if isinstance(w.get('x_tts'), dict) and w['x_tts'].get('temp'):
            items.append({'where': 'audio', 'ref': '03-voice/words.json', 'x_at': None, 'kind': '占位配音',
                          'matched': str(w['x_tts'].get('voice') or 'temp'),
                          'context': 'x_tts.temp = true', 'hint': '成片还是临时占位音色，不能交出去发布，换正式配音再审（S4、G3）'})
        credits = set()
        for it in (rj(os.path.join(proj, '04-assets', 'sources.json')) or {}).get('items') or []:
            if not isinstance(it, dict):
                continue
            if it.get('src_url') == 'generated':
                items.append({'where': 'asset', 'ref': it.get('file'), 'x_at': None, 'kind': 'AI 生成素材', 'matched': it.get('id'),
                              'context': it.get('note') or '', 'hint': '用了 AI 生成的素材，发布时要声明（G1）'})
            if str(it.get('license', 'unknown')).lower() == 'unknown':
                items.append({'where': 'asset', 'ref': it.get('file'), 'x_at': None, 'kind': '授权不明', 'matched': it.get('id'),
                              'context': it.get('src_url') or '', 'hint': '授权不明，按 warn 提醒（H2、H3、S2）'})
            elif LIMITED.search(str(it.get('license'))):
                items.append({'where': 'asset', 'ref': it.get('file'), 'x_at': None, 'kind': '授权受限', 'matched': it.get('license'),
                              'context': it.get('id') or '', 'hint': '带非商用、禁止改编、相同方式共享或仅供学习，一般不能用（S2）'})
            if it.get('x_credit') and not it.get('x_unused') and it['x_credit'] not in credits:
                credits.add(it['x_credit'])
                items.append({'where': 'desc', 'ref': it.get('file'), 'x_at': None, 'kind': '要署名', 'matched': it.get('id'),
                              'context': it['x_credit'][:80], 'hint': '发布文案里要有这段署名（S3）'})
    pj = rj(os.path.join(proj, 'project.json')) or {}
    voice = (pj.get('recipe') or {}).get('03-voice')
    out_dir = os.path.join(proj, '07-compliance', 'work')
    os.makedirs(out_dir, exist_ok=True)
    out = {'spec': 'studio/1', 'stage': a.stage, 'at': datetime.datetime.now().isoformat(timespec='seconds'),
           'voice_skill': voice, 'note': '只是线索，逐条看上下文再判断；没扫到不等于没问题', 'items': items}
    json.dump(out, open(os.path.join(out_dir, 'candidates.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    by = {}
    for it in items:
        by.setdefault(it['kind'], []).append(it)
    for kind, xs in by.items():
        print('%s：%d 条' % (kind, len(xs)))
        for it in xs[:5]:
            print('    %s %s ｜ …%s…' % (it['where'], it['ref'], it['context']))
    if voice:
        print('03 用的是 %s：是 AI 配音就要在发布时声明（G1）' % (voice if isinstance(voice, str) else voice.get('main')))
    print('共 %d 条线索，写到 07-compliance/work/candidates.json' % len(items))


if __name__ == '__main__':
    main()
