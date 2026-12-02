# -*- coding: utf-8 -*-
"""真人口播与真人录音精修：00-input/host/（视频）或 00-input/audio/（纯音频） → 03-voice/voice.wav、words.json（视频加 host.mp4）。

  python polish.py <项目> [--video 口播或音频] [--max-pause 0.6] [--keep-pause 0.3] [--no-cut] [--apply-cuts] [--re-asr]

1. faster-whisper 逐词识别（若 02-script/work/asr.json 已对同一原件识别过则直接复用）。模型名读环境变量 WHISPER_MODEL，默认 large-v3；有显卡用显卡。
2. 超过 max-pause 的停顿缩到 keep-pause，首尾空白只留一点；视频时画面和声音一起剪，纯音频时只剪声音。
3. 口头语、重复说的句子只列建议，写进 03-voice/work/cuts.json。用户确认后把那一条的 apply 改成 true，再加 --apply-cuts 才剪。
4. 剪完把识别出的字逐字对到 02-script/script.json。字幕用稿子的写法，同音字识别错了不影响时刻。

只处理用户本人的声音，或者拿到本人授权的声音。
"""
import argparse, difflib, glob, json, os, subprocess, sys

PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】…—- 　')
FILLER = set('嗯呃啊额哦唔')
VID_EXT = ('.mp4', '.mov', '.mkv', '.m4v', '.webm')
AUD_EXT = ('.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg')


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit('命令失败：%s\n%s' % (' '.join(cmd[:3]), r.stderr[-800:]))
    return r.stdout


def recognize(src):
    import numpy as np
    from faster_whisper import WhisperModel
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    audio, name = np.frombuffer(pcm, np.float32), os.environ.get('WHISPER_MODEL', 'large-v3')
    for dev, ct in (('cuda', 'float16'), ('cpu', 'int8')):
        try:
            m = WhisperModel(name, device=dev, compute_type=ct)
            # 不能把稿子当 initial_prompt：whisper 会以为那些话已经说过，整段跳过
            segs, _ = m.transcribe(audio, language='zh', word_timestamps=True, beam_size=5,
                                   condition_on_previous_text=False, initial_prompt='以下是普通话的句子。')
            return [[w.word.strip(), w.start, w.end] for s in segs for w in s.words if w.word.strip()], dev
        except Exception as e:
            if dev == 'cpu':
                raise
            print('显卡跑不了（%s），改用 CPU' % str(e).splitlines()[0][:100])


def chars_of(words):
    out = []
    for w, a, b in words:
        cs = [c for c in w if c not in PUN]
        d = (b - a) / len(cs) if cs else 0
        out += [[c, a + i * d, a + (i + 1) * d] for i, c in enumerate(cs)]
    return out


def suggest(words, chars):
    """口头语和紧挨着重复的一段，只给建议"""
    out = [{'from': round(a - 0.02, 3), 'to': round(b + 0.02, 3), 'text': w, 'why': '口头语', 'apply': False}
           for w, a, b in words if w and all(c in FILLER or c in PUN for c in w)]
    s = ''.join(c[0] for c in chars)
    i = 0
    while i < len(s):
        for n in range(12, 3, -1):
            if s[i:i + n] == s[i + n:i + 2 * n] and len(s[i:i + n]) == n:
                out.append({'from': round(chars[i][1], 3), 'to': round(chars[i + n][1], 3), 'text': s[i:i + n],
                            'why': '同一段说了两遍，建议留后一遍', 'apply': False})
                i += n
                break
        i += 1
    return out


def spans_of(words, dur, max_pause, keep, cuts):
    if not words:
        return [(0.0, dur)]
    spans, a = [], max(0.0, words[0][1] - 0.15)
    for (_, _, e1), (_, s2, _) in zip(words, words[1:]):
        if s2 - e1 > max_pause:
            spans.append((a, e1 + keep / 2))
            a = s2 - keep / 2
    spans.append((a, min(dur, words[-1][2] + 0.5)))
    for c0, c1 in cuts:
        new = []
        for x, y in spans:
            if c1 <= x or c0 >= y:
                new.append((x, y))
                continue
            if c0 > x:
                new.append((x, c0))
            if c1 < y:
                new.append((c1, y))
        spans = new
    return [(round(x, 3), round(y, 3)) for x, y in spans if y - x > 0.05]


def render_video(src, spans, out):
    fc = ''.join('[0:v]trim=%.3f:%.3f,setpts=PTS-STARTPTS[v%d];[0:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,'
                 'afade=t=in:d=0.01,afade=t=out:st=%.3f:d=0.01[a%d];' % (x, y, i, x, y, max(0, y - x - 0.01), i)
                 for i, (x, y) in enumerate(spans))
    fc += ''.join('[v%d][a%d]' % (i, i) for i in range(len(spans))) + 'concat=n=%d:v=1:a=1[v][a]' % len(spans)
    run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex', fc, '-map', '[v]', '-map', '[a]',
         '-c:v', 'libx264', '-crf', '18', '-preset', 'medium', '-c:a', 'aac', '-b:a', '192k', out])


def render_audio(src, spans, out):
    fc = ''.join('[0:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,'
                 'afade=t=in:d=0.01,afade=t=out:st=%.3f:d=0.01[a%d];' % (x, y, max(0, y - x - 0.01), i)
                 for i, (x, y) in enumerate(spans))
    fc += ''.join('[a%d]' % i for i in range(len(spans))) + 'concat=n=%d:v=0:a=1[a]' % len(spans)
    run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex', fc, '-map', '[a]',
         '-ac', '1', '-ar', '48000', '-sample_fmt', 's16', out])


def has_video_stream(src):
    out = run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', src]).strip()
    return bool(out)


def cached_asr(proj, src):
    st = os.stat(src)
    for rel_p in (('03-voice', 'work', 'asr.json'), ('02-script', 'work', 'asr.json')):
        p = os.path.join(proj, *rel_p)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding='utf-8'))
            if d.get('size') == st.st_size and d.get('mtime') == int(st.st_mtime) and d.get('words'):
                return d['words'], str(d.get('device') or 'cache') + '(复用)'
        except (OSError, ValueError):
            pass
    return None, None


def align(text, spoken, t0, t1):
    idx = [i for i, c in enumerate(text) if c not in PUN]
    T = [None] * len(text)
    sm = difflib.SequenceMatcher(None, [text[i] for i in idx], [s[0] for s in spoken], autojunk=False)
    hit = 0
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            T[idx[blk.a + k]] = spoken[blk.b + k][1:]
            hit += 1
    k = 0
    while k < len(idx):
        if T[idx[k]] is not None:
            k += 1
            continue
        j = k
        while j < len(idx) and T[idx[j]] is None:
            j += 1
        lo = T[idx[k - 1]][1] if k > 0 else t0
        hi = T[idx[j]][0] if j < len(idx) else min(t1, lo + 0.2 * (j - k))
        d = max(hi - lo, 0.0) / (j - k)
        for m in range(j - k):
            T[idx[k + m]] = (lo + m * d, lo + (m + 1) * d)
        k = j
    out, prev = [], t0
    for c, tt in zip(text, T):
        out.append([c, round(prev, 3), round(prev, 3)] if tt is None else [c, round(tt[0], 3), round(tt[1], 3)])
        prev = tt[1] if tt else prev
    return out, hit, len(idx)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--video'); ap.add_argument('--max-pause', type=float, default=0.6)
    ap.add_argument('--keep-pause', type=float, default=0.3); ap.add_argument('--no-cut', action='store_true')
    ap.add_argument('--apply-cuts', action='store_true'); ap.add_argument('--re-asr', action='store_true')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    P = lambda *x: os.path.join(proj, *x)
    if a.video:
        srcs = [a.video]
    else:
        srcs = sorted(f for f in glob.glob(P('00-input', 'host', '*')) if f.lower().endswith(VID_EXT))
        if not srcs:
            srcs = sorted(f for f in glob.glob(P('00-input', 'audio', '*')) if f.lower().endswith(AUD_EXT))
    if not srcs:
        sys.exit('00-input/host/ 和 00-input/audio/ 里都没有口播视频或录音')
    src = os.path.abspath(srcs[0])
    sp = P('02-script', 'script.json')
    if not os.path.exists(sp):
        sys.exit('缺 02-script/script.json：先在 02 用 spoken-script/scripts/transcribe.py 转稿并确认')
    lines = json.load(open(sp, encoding='utf-8'))['lines']
    os.makedirs(P('03-voice', 'work'), exist_ok=True)
    dur = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src]).strip())
    is_vid = has_video_stream(src)
    words, dev = (None, None) if a.re_asr else cached_asr(proj, src)
    if words is None:
        words, dev = recognize(src)
        st = os.stat(src)
        json.dump({'spec': 'studio/1', 'source': os.path.relpath(src, proj).replace('\\', '/'),
                   'size': st.st_size, 'mtime': int(st.st_mtime), 'device': dev, 'words': words},
                  open(P('03-voice', 'work', 'asr.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    chars = chars_of(words)
    cp = P('03-voice', 'work', 'cuts.json')
    old = json.load(open(cp, encoding='utf-8')) if os.path.exists(cp) else {}
    sugg = old.get('items') if old.get('source') == src.replace('\\', '/') else None
    sugg = sugg if sugg is not None else suggest(words, chars)
    json.dump({'spec': 'studio/1', 'source': src.replace('\\', '/'), 'note': '确认要剪的把 apply 改成 true，再加 --apply-cuts 重跑', 'items': sugg},
              open(cp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    cuts = [(c['from'], c['to']) for c in sugg if c.get('apply')] if a.apply_cuts else []
    spans = [(0.0, dur)] if a.no_cut else spans_of(words, dur, a.max_pause, a.keep_pause, cuts)
    if is_vid:
        render_video(src, spans, P('03-voice', 'host.mp4'))
        run(['ffmpeg', '-v', 'error', '-y', '-i', P('03-voice', 'host.mp4'), '-vn', '-ac', '1', '-ar', '48000', P('03-voice', 'voice.wav')])
    else:
        render_audio(src, spans, P('03-voice', 'voice.wav'))
    table, acc = [], 0.0
    for x, y in spans:
        table.append((x, y, acc))
        acc += y - x
    remap = lambda t: next((o + t - x for x, y, o in table if x <= t <= y), None)
    spoken = [(c, remap(s), remap(e)) for c, s, e in chars if remap(s) is not None and remap(e) is not None]
    text = ''.join(l['text'] for l in lines)
    flat, hit, total = align(text, spoken, 0.0, acc)
    out, k = [], 0
    for l in lines:
        cs = flat[k:k + len(l['text'])]
        k += len(l['text'])
        tt = [c for c in cs if c[0] not in PUN] or cs
        out.append({'id': l['id'], 'text': l['text'], 'start': tt[0][1], 'end': tt[-1][2], 'chars': cs})
    rate = hit / total if total else 0
    wj_obj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': round(acc, 3),
              'x_polish': {'max_pause': a.max_pause, 'keep_pause': a.keep_pause, 'removed': round(dur - acc, 2),
                           'cuts_applied': len(cuts), 'match': round(rate, 3), 'device': dev}, 'lines': out}
    if is_vid:
        wj_obj['video'] = '03-voice/host.mp4'
    json.dump(wj_obj, open(P('03-voice', 'words.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for l in out:
        print('%s %6.2f–%6.2f  %s' % (l['id'], l['start'], l['end'], l['text']))
    print('原件 %.1f 秒 → 精修后 %.1f 秒（剪掉 %.1f 秒，%d 段）；对上 %d/%d 个字（%.0f%%）；建议剪的 %d 处，见 03-voice/work/cuts.json'
          % (dur, acc, dur - acc, len(spans), hit, total, rate * 100, len(sugg)))
    if rate < 0.8:
        print('！对上的不到八成：稿子和实际说的话差得多，先对照识别结果改 02-script/script.json')


if __name__ == '__main__':
    main()
