# -*- coding: utf-8 -*-
"""口播稿自查：表达毛病、缺念法、长句、时长、id。列的是线索，改不改看上下文。

  python lint.py <script.json | 稿子.txt | 稿子.md> [--project <项目文件夹>] [--allow 炸裂,王炸]

--allow：账号档案里确认过的习惯用词，不报。退出码：0 只有提醒，1 文件格式不对。只用标准库。
"""
import argparse, json, os, re, sys

CPS = 4.5            # 每秒约 4.5 字，和 studioc.py 一样
LONG = 28            # 一句超过这么多字，念着要换气
PUN = re.compile(r'[\s，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】\[\]/~～…—\-]')
QUOTE = re.compile(r'「[^」]*」|“[^”]*”|"[^"]*"|『[^』]*』|《[^》]*》')

RULES = [
    ('公文连接词', r'然而|因此|与此同时|综上所述|综上|由此可见|进而|从而|鉴于此', '换成嘴上会说的：但、所以、同时'),
    ('套话开场', r'在这个.{0,10}的时代|在当今|随着.{1,12}的(?:发展|普及|到来)|让我们一起|接下来让我们', '删掉，直接说事'),
    ('空评价', r'意义重大|非常重要|至关重要|不容小觑|举足轻重|影响深远|值得深思', '说出具体在哪：数字、对比、后果'),
    ('夸张词', r'史诗级|封神|王炸|颠覆|炸裂|震撼|天花板|杀疯了', '用数字和对比说程度；账号习惯就加 --allow'),
    ('黑话', r'赋能|抓手|闭环|底层逻辑|颗粒度|心智|降本增效|组合拳', '说具体做了什么'),
    ('先否后立', r'不是[^，。？！,?!]{1,15}[，,]\s*(?:而)?是|不在于[^。？！]{1,15}而在于', '直接正着说；反驳真实误解时一篇最多一次'),
    ('给判断加分量', r'真正的问题在于|关键在于|本质上|说白了|换句话说|归根结底|值得注意的是|需要指出的是|不可否认', '删掉前缀，直接说判断'),
    ('替观众下结论', r'你必须|你一定要|你应该(?!也|会)', '给信息，让观众自己判断'),
    ('动作写成名词', r'进行了?(?:调整|优化|分析|讨论|升级|改革)|实现了?.{0,4}(?:增长|提升|突破)|做出了?(?:调整|优化|改变)', '直接用动词：调了、涨了'),
    ('没主语的被动', r'被(?:广泛|普遍|大量|一致)', '说清是谁这么做、这么看'),
    ('念不出的标点', r'——|—|；|（|）|\(|\)|【|】|\[|\]|/|~|～', '换成逗号、拆成两句，或移到 x_note'),
]
# 年份、常见日期、中文上下文里的 1-2 位小整数配音通常能念对，不强求写 say
EXEMPT_NUM = re.compile(
    r'\d{4}\s*年'
    r'|\d{1,2}\s*月(?:\s*\d{1,2}\s*[日号])?'
    r'|(?<![0-9A-Za-z.%‰$¥€£+\-~/～—:：])(?<![+\-~/～—]\s)\d{1,2}(?!\s*[+\-~/～—])(?![0-9A-Za-z.%‰$¥€£+\-~/～—:：])(?=\s*[\u4e00-\u9fff])'
    r'|(?<=第)\s*\d{1,2}(?!\s*[+\-~/～—])(?![0-9A-Za-z.%‰$¥€£+\-~/～—:：])'
)
NEED_SAY = re.compile(
    r'[0-9%‰$¥€£]'
    r'|[A-Za-z]{2,}'
    r'|[A-Za-z](?:[+\-][0-9A-Za-z]+|(?=[\u4e00-\u9fff]))'
    r'|(?<=[\u4e00-\u9fff])[A-Za-z]'
)
BAD_SAY = re.compile(
    r'[+\-]?\d+(?:\.\d+)?[%‰]'
    r'|[$¥€£]\d*(?:\.\d+)?[A-Za-z]*'
    r'|\d+(?:\.\d+)?[A-Za-z]+'
    r'|[A-Za-z]+\d+(?:\.\d+)?'
    r'|[A-Za-z][+\-][0-9A-Za-z]+'
    r'|[%‰$¥€£+]'
    r'|\d+\.\d+'
    r'|(?<![A-Za-z])[A-Z]{2,}(?![A-Za-z])'
)


def chars(s):
    return len(PUN.sub('', s or ''))


def load(path):
    if path.lower().endswith('.json'):
        try:
            with open(path, encoding='utf-8-sig') as f:
                S = json.load(f)
        except ValueError as e:
            sys.exit('不是合法的 json：%s' % e)
        lines = S.get('lines') if isinstance(S, dict) else None
        if not isinstance(lines, list) or not lines:
            sys.exit('script.json 里没有 lines')
        return lines, True
    with open(path, encoding='utf-8-sig') as f:
        t = f.read()
    parts = [p.strip() for p in re.split(r'(?<=[。？！?!])|\n+', t) if p and p.strip()]
    return [{'id': 's%02d' % (i + 1), 'text': p} for i, p in enumerate(parts) if not p.startswith('#')], False


def check_line(l, allow, is_json):
    text = str(l.get('text', ''))
    say = str(l.get('say') or '').strip()
    bare = QUOTE.sub(lambda m: '□' * len(m.group(0)), text)   # 引号/书名号里的是引用或专名，不查
    out = []
    for cat, pat, hint in RULES:
        for m in re.finditer(pat, bare):
            if m.group(0) in allow:
                continue
            out.append('%s：「%s」，%s' % (cat, m.group(0), hint))
    if is_json:
        if not say:
            if NEED_SAY.search(EXEMPT_NUM.sub('', text)):
                out.append('缺念法：有数字、符号或英文，写一个 say')
        else:
            bad = list(dict.fromkeys(BAD_SAY.findall(say)))
            if bad:
                out.append('say 残留未转念法：「%s」，改成中文读法或空格拼读' % '、'.join(bad))
    n_text = chars(text)
    n_say = chars(say) if say else 0
    if max(n_text, n_say) > LONG:
        if say and n_say > n_text:
            out.append('长句：say 念出来 %d 个字（字幕 %d 字），念着要换气，考虑拆开' % (n_say, n_text))
        else:
            out.append('长句：%d 个字，念着要换气，考虑拆开' % n_text)
    return out


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('--project'); ap.add_argument('--allow', default='')
    a = ap.parse_args()
    allow = {w.strip() for w in re.split(r'[,，]', a.allow) if w.strip()}
    lines, is_json = load(a.src)
    bad, seen, total, hits = 0, set(), 0, 0
    for i, l in enumerate(lines, 1):
        if not isinstance(l, dict) or not str(l.get('text', '')).strip():
            print('✗ 第 %d 行没有 text' % i); bad += 1; continue
        lid = l.get('id')
        if is_json:
            if not lid:
                print('✗ 第 %d 行缺 id' % i); bad += 1
            elif lid in seen:
                print('✗ id 重复：%s' % lid); bad += 1
            elif not re.fullmatch(r'l\d{2,}', str(lid)):
                print('! %s：id 习惯写成 l01、l02' % lid)
            seen.add(lid)
        total += chars(l.get('say') or l.get('text'))
        found = check_line(l, allow, is_json)
        if found:
            hits += len(found)
            print('%s ｜ %s' % (lid or i, l.get('text')))
            for f in found:
                print('    · ' + f)
    sec = total / CPS
    print('\n共 %d 句、%d 字，按每秒 %.1f 字约 %.0f 秒。' % (len(lines), total, CPS, sec))
    if a.project:
        try:
            with open(os.path.join(a.project, 'project.json'), encoding='utf-8-sig') as f:
                dur = (json.load(f).get('format') or {}).get('duration')
        except (OSError, ValueError):
            dur = None
        if dur:
            diff = sec - float(dur)
            if abs(diff) > max(3, 0.15 * float(dur)):
                print('! 目标 %s 秒，%s了约 %.0f 秒' % (dur, '超' if diff > 0 else '短', abs(diff)))
    print('提醒 %d 条（都是线索，看上下文再改）' % hits + ('；格式问题 %d 处' % bad if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
