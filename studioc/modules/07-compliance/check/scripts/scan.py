# -*- coding: utf-8 -*-
"""从项目的文字与抽帧 OCR/二维码里找合规线索，写到 07-compliance/work/candidates.json。只是线索，不下结论。

  python scan.py <项目文件夹> --stage script|final

script 阶段扫 01-topic/topic.md、02-script/script.json、02-script/facts.md（待核项）；
final 阶段再加 03-voice/words.json（去重并比对字幕/音频差异 S1）、06-cover/meta.json（标题、标签、发布文案）、
04-assets/sources.json（授权、AI 生成，跳过 x_unused）、frames.py 读出的画面文字与二维码。只用标准库。
"""
import argparse, datetime, json, os, re, sys, unicodedata

TLD = r'(?:com|cn|net|org|io|ai|app|dev|top|xyz|vip|cc|me|tv|shop|site|link|info)'
RULES = [
    ('网址', r'(?:https?://|www\.)[^\s，。；、<>"]+|(?<![a-z0-9])[a-z0-9-]{2,}\.' + TLD + r'(?![a-z0-9])(?:/[^\s，。；]*)?', '导流 / 外链：看平台规定和有没有引导动作（清单 H1、K3）'),
    ('邮箱', r'[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}', '联系方式导流（H1）'),
    ('手机号', r'(?<!\d)1[3-9]\d[ \t-]*\d{4}[ \t-]*\d{4}(?!\d)', '联系方式导流或隐私（H1、A3）'),
    ('社交账号',
     r'(?:微信|vx|wx|v信|威信|qq|扣扣|企鹅)\s*(?:号)?\s*[:：]?\s*[a-z0-9_-]{4,}'
     r'|(?:加我?|联系|微)\s*v\s*[:：]\s*[a-z0-9_-]{3,}'
     r'|加我?\s*v(?![a-z0-9])'
     r'|(?<![a-z0-9])(?:wx|vx)\s*[:：]\s*[a-z0-9_-]*',
     '联系方式导流（H1）'),
    ('引导动作',
     r'加我|私信我|私信领(?:取|资料)?|主页领取|评论区扣|扣\s*1|进群|拉你进'
     r'|看置顶评论|置顶评论(?:有|看|领|取)|主页简介(?:有|看|领)|简介(?:里)?有(?:联系|链接|方式|微信|入口)'
     r'|搜(?:索)?公众号|关注公众号|后台回复\w{1,12}领|回复\w{1,12}领(?:取|资料)?',
     '导流引导：看后面接的是不是站外（H1）'),
    ('买卖建议',
     r'买入|卖出|加仓|减仓|满仓|重仓|清仓|抄底|建仓|分批建仓|上车|梭哈|目标价|止损位|止盈位|闭眼买'
     r'|可以买(?:点|一点)|值得(?:配置|入手|布局|买入)|逢低(?:布局|买入|吸纳|介入|建仓)'
     r'|长线持有|长期持有|回调(?:就是|都是|即)机会|建议(?:定投|配置|买入|持有|入手|布局)|推荐(?:关注|买入|配置)'
     r'|目标(?:价)?看(?:到)?\s*\d+(?:\.\d+)?|还能涨到\s*\d+',
     '可能是投资建议：有没有点名具体标的、是不是对观众说（F1）'),
    ('股票/基金代码',
     r'(?<![\d.])(?:60|68|00|30|83|87|88|43|92|51|56|58)\d{4}(?![\d.%])'
     r'|(?<![\d.])159\d{3,4}(?![\d.%])'
     r'|(?<![\d.])0\d{4}\.hk(?![a-z0-9])'
     r'|(?-i:(?<![A-Za-z0-9])\$[A-Z]{2,5}(?![A-Za-z0-9])|(?<![A-Za-z0-9])(?:NVDA|TSLA|AAPL|MSFT|GOOG|GOOGL|AMZN|NFLX|AVGO|TSM|ASML|PLTR|MSTR|BABA|PDD|BIDU|XPEV|QQQ|SPY|VOO|GLD|IBIT|TQQQ|SQQQ)(?![A-Za-z0-9]))'
     r'|(?<![a-z0-9])(?:黄金|白银|原油|沪深300|中证\d+|上证\d+|纳指|纳斯达克|标普\d*|恒生|科创\d*|创业板|红利|半导体|芯片|券商|医药|消费|军工|白酒|新能源|科技|港股|美股|国债|中概互联)\s*etf(?![a-z0-9])',
     '具体标的：和买卖建议一起出现就是荐股风险；单讲财报或行情不算（F1）'),
    ('收益承诺', r'稳赚|保本|翻倍|包赚|稳赢|躺赚|零风险|无风险|收益(?:率)?高达', '收益承诺（F2）'),
    ('虚拟货币', r'比特币|以太坊|虚拟币|币圈|带单|空投|(?<![a-z0-9])(?:usdt|rwa)(?![a-z0-9])|稳定币', '看是不是推荐交易、带单或包装金融推广（F5）'),
    ('绝对化用语（温和提示）',
     r'最好|最佳|第一(?![个次步天期批条页轮波眼手季回代类种阶段季度时间财经反应印象现场])|唯一|顶级|国家级|史上最|万能',
     '温和提示（非高危）：仅在商业推广/带货/广告合作里算问题，普通观点或有出处的客观排名不算，需结合是否商业推广判断（A6）'),
    ('医疗功效', r'治愈|根治|疗效|特效药|包治|降血压|降血糖|抗癌', '功效承诺（A5）'),
    ('AI 相关',
     r'ai\s*生成|ai\s*配音|ai\s*合成|数字人|声音克隆|语音克隆|换脸|(?<![a-z0-9])aigc(?![a-z0-9])'
     r'|豆包(?:配音|语音|生图|生成)|即梦|可灵|海螺\s*ai|剪映\s*ai|通义万相|混元生[图视]'
     r'|(?<![a-z0-9])(?:midjourney|sora|runway|suno|udio|heygen|elevenlabs)(?![a-z0-9])',
     '用了 AI 生成画面、配音或音乐就要声明（G1）'),
]
RULES = [(k, re.compile(p, re.I), h) for k, p, h in RULES]
FRAME_RULES = [
    (
        '平台水印',
        re.compile(
            r'(?<![a-z0-9])(?:bilibili|bilibil|biibili|biibii|lilibili|libili|bilbili|blibli|douyin|tiktok|kuaishou|xiaohongshu|rednote)(?![a-z0-9])'
            r'|(?<![a-z0-9])b站|哔哩哔哩|抖音(?:号)?|快手(?:号)?|小红书(?:号)?|西瓜视频|好看视频|微视|腾讯视频|爱奇艺|优酷|芒果tv',
            re.I,
        ),
        '画面 OCR 检出第三方平台名或水印变体：跨平台带他站水印可能限流；引用素材不得去水印，确认是否需换无水印源（H3）',
    ),
]
LIMITED = re.compile(r'(\bNC\b|\bND\b|\bSA\b|非商|禁止演绎|相同方式共享|仅供学习|个人学习)', re.I)
HIST_FACT = re.compile(
    r'(?:去年|前年|上[一]?年|过去|历史|曾经|已经|同比|环比|财报|年报|季报|半年报|截至|'
    r'(?:19|20)\d{2}年|营收|利润|净利润|收入|销量|出货量|订单|业绩|产能|用户数|装机量)'
)
FUTURE_BUY = re.compile(
    r'(?:即将|马上|必将|肯定|一定|保证|承诺|让你|带你|教你|轻松|预期|有望|明年|未来|'
    r'买|入场|跟|上车|定投|布局|翻倍(?:收益|赚钱|空间))'
)
MILD_KINDS = {'绝对化用语（温和提示）'}


def norm(s):
    s = unicodedata.normalize('NFKC', str(s or ''))
    s = re.sub('[​-‏⁠﻿]', '', s)
    return re.sub(r'(?<=[a-z0-9])\s*(?:点|點|\[dot\]|\(dot\))\s*(?=[a-z])', '.', s, flags=re.I)


def _norm_cmp(s):
    """比对字幕和实际念词时去掉空白和纯标点，保留数字小数点、百分号和正负号"""
    return re.sub(r'[\s，。！？、；：“”‘’"\',!?;:（）()《》【】\[\]—…·]+', '', norm(s)).lower()


def _is_hist_double(text, m):
    """历史客观陈述（如去年/历史/同比+翻倍）不误报收益承诺"""
    if m.group(0) != '翻倍':
        return False
    sent = re.split(r'[。！？；\n]', text[:m.start()])[-1] + text[m.start():min(len(text), m.end() + 12)]
    clause = re.split(r'[，,。！？；\n]', text[:m.start()])[-1] + text[m.start():min(len(text), m.end() + 8)]
    if FUTURE_BUY.search(clause):
        return False
    return bool(HIST_FACT.search(clause) or HIST_FACT.search(sent))


def rj(p):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def texts(proj, stage):
    """产出 (where, ref, x_at, 文字)"""
    P = lambda *a: os.path.join(proj, *a)
    topic = P('01-topic', 'topic.md')
    if os.path.exists(topic):
        with open(topic, encoding='utf-8-sig') as fh:
            for i, line in enumerate(fh, 1):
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
            for k in ('title', 'short_title', 'desc', 'text'):      # text 是 X 正文，short_title 是视频号短标题
                if o.get(k):
                    yield ('title' if k in ('title', 'short_title') else 'desc'), '%s.%s' % (plat, k), None, o[k]
            if o.get('tags'):
                yield 'tag', '%s.tags' % plat, None, ' '.join(map(str, o['tags']))
    for f in (rj(P('07-compliance', 'work', 'frames', 'ocr.json')) or {}).get('frames') or []:
        if isinstance(f, dict) and f.get('text'):
            yield 'frame', f.get('file'), f.get('t'), f.get('text')


def scan_facts(proj):
    """读取 02-script/facts.md 中标为“待核”的行，输出提醒线索（A1、F3）"""
    out = []
    fp = os.path.join(proj, '02-script', 'facts.md')
    if not os.path.exists(fp):
        return out
    try:
        with open(fp, encoding='utf-8-sig') as fh:
            for i, raw in enumerate(fh, 1):
                line = raw.strip()
                if not line or line.startswith(('#', '>')) or re.fullmatch(r'\|[\s|:-]+\|', line):
                    continue
                m = re.search(r'待核[实查验]?', line)
                if not m:
                    continue
                if line.startswith('|'):
                    cells = [c.strip() for c in line.strip('|').split('|') if c.strip()]
                    ctx = ' | '.join(cells)
                else:
                    ctx = line
                out.append({
                    'where': 'script',
                    'ref': 'facts.md:%d' % i,
                    'x_at': None,
                    'kind': '待核事实',
                    'matched': m.group(0),
                    'context': ctx[:120],
                    'hint': 'facts.md 里标为待核的事实或数据，逐条核对出处和日期（A1、F3）',
                })
    except OSError:
        pass
    return out


def diff_script_words(proj):
    """比对 02-script/script.json 与 03-voice/words.json，找出文本差异或漏句（S1）"""
    out = []
    s = rj(os.path.join(proj, '02-script', 'script.json')) or {}
    w = rj(os.path.join(proj, '03-voice', 'words.json')) or {}
    s_map = {l['id']: (l.get('text') or '') for l in (s.get('lines') or []) if isinstance(l, dict) and l.get('id')}
    w_map = {l['id']: (l.get('text') or '', l.get('start')) for l in (w.get('lines') or []) if isinstance(l, dict) and l.get('id')}
    if not s_map or not w_map:
        return out
    for lid, stxt in s_map.items():
        if lid not in w_map:
            out.append({
                'where': 'audio', 'ref': lid, 'x_at': None, 'kind': '字幕与配音差异',
                'matched': 'words.json 缺失', 'context': ('字幕：%s' % stxt.strip())[:120],
                'hint': 'script.json 有这一句但 words.json 缺失，核对字幕和实际念词是否同步（S1）',
            })
        else:
            wtxt, wat = w_map[lid]
            if _norm_cmp(stxt) != _norm_cmp(wtxt):
                out.append({
                    'where': 'audio', 'ref': lid, 'x_at': wat, 'kind': '字幕与配音差异',
                    'matched': '文本不一致', 'context': ('字幕：%s ｜ 音频：%s' % (stxt.strip(), wtxt.strip()))[:140],
                    'hint': '字幕和实际念词（words.json）不一致，重点核对数字、人名、否定词，必要时回 03 重配或改字幕（S1）',
                })
    for lid, (wtxt, wat) in w_map.items():
        if lid not in s_map:
            out.append({
                'where': 'audio', 'ref': lid, 'x_at': wat, 'kind': '字幕与配音差异',
                'matched': 'script.json 缺失', 'context': ('音频：%s' % wtxt.strip())[:120],
                'hint': 'words.json 有这一句但 script.json 缺失，核对字幕和实际念词是否同步（S1）',
            })
    return out


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--stage', choices=['script', 'final'], required=True)
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    if not os.path.exists(os.path.join(proj, 'project.json')):
        sys.exit('不是 Studio C 项目文件夹（缺 project.json）：%s' % proj)
    items = []
    seen = {}
    for where, ref, at, t in texts(proj, a.stage):
        n = norm(t)
        active = RULES + FRAME_RULES if where == 'frame' else RULES
        for kind, rx, hint in active:
            for m in rx.finditer(n):
                if kind == '收益承诺' and _is_hist_double(n, m):
                    continue
                matched = m.group(0)
                key = ('line', ref, kind, matched.lower()) if (where in ('subtitle', 'audio') and ref) else (where, ref, kind, matched.lower())
                if key in seen:
                    if seen[key].get('x_at') is None and at is not None:
                        seen[key]['x_at'] = at
                    continue
                ctx = n[max(0, m.start() - 12): m.end() + 12].strip()
                item = {'where': where, 'ref': ref, 'x_at': at, 'kind': kind, 'matched': matched, 'context': ctx, 'hint': hint}
                if kind in MILD_KINDS:
                    item['severity'] = 'low'
                seen[key] = item
                items.append(item)
    items.extend(scan_facts(proj))
    if a.stage == 'final':
        items.extend(diff_script_words(proj))
        for f in (rj(os.path.join(proj, '07-compliance', 'work', 'frames', 'ocr.json')) or {}).get('frames') or []:
            if not isinstance(f, dict):
                continue
            if f.get('qr'):
                qtxt = str(f['qr']).strip()[:120]
                items.append({'where': 'frame', 'ref': f.get('file'), 'x_at': f.get('t'), 'kind': '画面二维码',
                              'matched': qtxt, 'context': qtxt,
                              'hint': '画面检出二维码，平台多按导流/站外引流严查，核对是否需删掉或打码（H1）'})
            if f.get('qr_maybe'):
                items.append({'where': 'frame', 'ref': f.get('file'), 'x_at': f.get('t'), 'kind': '疑似二维码',
                              'matched': 'qr_maybe' if f['qr_maybe'] is True else str(f['qr_maybe'])[:120],
                              'context': '画面疑似含二维码（未解出内容，看图确认）',
                              'hint': 'OpenCV 检出疑似二维码但未解出内容，看对应抽帧确认是否为二维码/小程序码（H1）'})
        w = rj(os.path.join(proj, '03-voice', 'words.json')) or {}
        if isinstance(w.get('x_tts'), dict) and w['x_tts'].get('temp'):
            items.append({'where': 'audio', 'ref': '03-voice/words.json', 'x_at': None, 'kind': '占位配音',
                          'matched': str(w['x_tts'].get('voice') or 'temp'),
                          'context': 'x_tts.temp = true', 'hint': '成片还是临时占位音色，不能交出去发布，换正式配音再审（S4、G3）'})
        credits = set()
        for it in (rj(os.path.join(proj, '04-assets', 'sources.json')) or {}).get('items') or []:
            if not isinstance(it, dict) or it.get('x_unused'):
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
            if it.get('x_credit') and it['x_credit'] not in credits:
                credits.add(it['x_credit'])
                items.append({'where': 'desc', 'ref': it.get('file'), 'x_at': None, 'kind': '要署名', 'matched': it.get('id'),
                              'context': it['x_credit'][:80], 'hint': '发布文案里要有这段署名（S3）'})
    pj = rj(os.path.join(proj, 'project.json')) or {}
    voice = (pj.get('recipe') or {}).get('03-voice')
    out_dir = os.path.join(proj, '07-compliance', 'work')
    os.makedirs(out_dir, exist_ok=True)
    out = {'spec': 'studio/1', 'stage': a.stage, 'at': datetime.datetime.now().isoformat(timespec='seconds'),
           'voice_skill': voice, 'note': '只是线索，逐条看上下文再判断；没扫到不等于没问题', 'items': items}
    with open(os.path.join(out_dir, 'candidates.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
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
