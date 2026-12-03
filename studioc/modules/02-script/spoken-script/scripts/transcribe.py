# -*- coding: utf-8 -*-
"""口播转稿：把用户自己录的真人口播（00-input/host/）或音频（00-input/audio/）转成 02-script/script.json 草稿。

  python transcribe.py <项目> [--src 媒体文件] [--pause 0.65] [--max-chars 36] [--force]

1. faster-whisper 逐词识别（默认开启 VAD 过滤；模型读环境变量 WHISPER_MODEL，默认 large-v3；有显卡用显卡，否则退回 CPU）。
2. 原始逐词结果存到 02-script/work/asr.json，供 03 host-polish 复用，避免重复识别。
3. 按句末标点和长停顿切句，写出 02-script/script.json 草稿；随后只校对错别字和断句，不改原意，确认后再往下走。

只处理用户本人的声音，或者拿到本人授权的声音。
"""
import argparse, glob, json, os, subprocess, sys

VID_EXT = ('.mp4', '.mov', '.mkv', '.m4v', '.webm')
AUD_EXT = ('.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg')
END_PUN = set('。！？!?')
MID_PUN = set('，,、；;：:')
ALL_PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】[]/~～…—- 　')
VAD_PARAMS = {'min_silence_duration_ms': 400, 'speech_pad_ms': 200}


def recognize(src):
    import numpy as np
    from faster_whisper import WhisperModel
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    audio, name = np.frombuffer(pcm, np.float32), os.environ.get('WHISPER_MODEL', 'large-v3')
    for dev, ct in (('cuda', 'float16'), ('cpu', 'int8')):
        try:
            m = WhisperModel(name, device=dev, compute_type=ct)
            segs, _ = m.transcribe(audio, language='zh', word_timestamps=True, beam_size=5,
                                   condition_on_previous_text=False, initial_prompt='以下是普通话的句子。',
                                   vad_filter=True, vad_parameters=VAD_PARAMS)
            return [[w.word.strip(), round(float(w.start), 3), round(float(w.end), 3)]
                    for s in segs for w in s.words if w.word.strip()], dev
        except Exception as e:
            if dev == 'cpu':
                raise
            print('显卡跑不了（%s），改用 CPU' % str(e).splitlines()[0][:100])


def _is_alnum_ascii(c):
    return c.isascii() and c.isalnum()


def _is_pure_pun(s):
    return bool(s) and all(c in ALL_PUN for c in s)


def join_words(ws):
    """拼接词序列：相邻英文/数字词之间自动保留空格，避免 OpenAI and Microsoft 粘连。"""
    parts = []
    for w in ws:
        if not w:
            continue
        if parts:
            prev_c, cur_c = parts[-1][-1], w[0]
            if (_is_alnum_ascii(prev_c) and _is_alnum_ascii(cur_c)) or (
                prev_c in ',;:' and cur_c.isascii() and cur_c.isalpha()
            ):
                parts.append(' ')
        parts.append(w)
    return ''.join(parts).strip()


def _pick_split(buf, soft_max, hard_max):
    """超硬性字数上限时，在区间内优先按最大停顿、其次句中标点、最后贴近 soft_max 切分。"""
    prefix_lens = {}
    for cut in range(1, len(buf)):
        prefix_lens[cut] = len(join_words([x[0] for x in buf[:cut]]))
    cands = [c for c in range(1, len(buf)) if prefix_lens[c] <= hard_max]
    if not cands:
        return 1
    good = [c for c in cands if prefix_lens[c] >= 8] or cands
    gaps = {c: max(0.0, float(buf[c][1]) - float(buf[c - 1][2])) for c in good}
    max_gap = max(gaps.values())
    if max_gap >= 0.12:
        return max(good, key=lambda c: (round(gaps[c], 3), 1 if buf[c - 1][0][-1] in MID_PUN else 0,
                                        -abs(prefix_lens[c] - soft_max)))
    mid_cands = [c for c in good if buf[c - 1][0][-1] in MID_PUN]
    if mid_cands:
        return max(mid_cands, key=lambda c: prefix_lens[c])
    if max_gap > 0.02:
        return max(good, key=lambda c: (round(gaps[c], 3), -abs(prefix_lens[c] - soft_max)))
    under_soft = [c for c in good if prefix_lens[c] <= soft_max]
    if under_soft:
        return max(under_soft, key=lambda c: prefix_lens[c])
    return min(good, key=lambda c: prefix_lens[c])


def split_sentences(words, pause=0.65, soft_max=28, hard_max=36):
    """把逐词列表切成适合字幕和配音对位的短句。"""
    lines, buf = [], []

    def emit(items):
        txt = join_words([x[0] for x in items])
        if not txt:
            return
        if _is_pure_pun(txt):
            if lines and txt[-1] in END_PUN and lines[-1][-1] not in END_PUN:
                lines[-1] += txt[-1]
            return
        lines.append(txt)

    def flush():
        if buf:
            emit(buf)
            buf.clear()

    prev_end = None
    for item in words:
        w = str(item[0]).strip()
        if not w:
            continue
        s, e = float(item[1]), float(item[2])
        if buf and prev_end is not None and s - prev_end >= pause:
            flush()
        if not buf and _is_pure_pun(w):
            if lines and w[-1] in END_PUN and lines[-1][-1] not in END_PUN:
                lines[-1] += w[-1]
            prev_end = e
            continue
        buf.append((w, s, e))
        prev_end = e
        joined = join_words([x[0] for x in buf])
        if w[-1] in END_PUN and len(joined) <= hard_max + 1:
            flush()
            continue
        while len(join_words([x[0] for x in buf])) > hard_max:
            if len(buf) == 1:
                flush()
                break
            cut = _pick_split(buf, soft_max, hard_max)
            emit(buf[:cut])
            buf = buf[cut:]
        if not buf:
            continue
        joined = join_words([x[0] for x in buf])
        if w[-1] in END_PUN:
            flush()
        elif len(joined) >= soft_max and w[-1] in MID_PUN:
            flush()
    flush()
    return lines


def find_source(proj, explicit=None):
    if explicit:
        p = os.path.abspath(explicit if os.path.exists(explicit) else os.path.join(proj, explicit))
        if not os.path.isfile(p):
            sys.exit('找不到媒体文件：%s' % explicit)
        return p
    for sub, exts in (('host', VID_EXT), ('audio', AUD_EXT)):
        hits = sorted(f for f in glob.glob(os.path.join(proj, '00-input', sub, '*')) if f.lower().endswith(exts))
        if hits:
            return os.path.abspath(hits[0])
    sys.exit('00-input/host/ 和 00-input/audio/ 里都没有可转稿的音视频')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--src'); ap.add_argument('--pause', type=float, default=0.65)
    ap.add_argument('--max-chars', type=int, default=36); ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    P = lambda *x: os.path.join(proj, *x)
    out_script = P('02-script', 'script.json')
    if os.path.exists(out_script) and not a.force:
        sys.exit('02-script/script.json 已存在（不覆盖已有稿子；确实要重转加 --force）')
    src = find_source(proj, a.src)
    os.makedirs(P('02-script', 'work'), exist_ok=True)
    words, dev = recognize(src)
    if not words:
        sys.exit('没识别出任何说话内容：%s' % src)
    st = os.stat(src)
    rel_src = os.path.relpath(src, proj).replace('\\', '/')
    asr_path = P('02-script', 'work', 'asr.json')
    with open(asr_path, 'w', encoding='utf-8') as f:
        json.dump({'spec': 'studio/1', 'source': rel_src, 'size': st.st_size, 'mtime': int(st.st_mtime),
                   'device': dev, 'words': words}, f, ensure_ascii=False, indent=1)
    pj = {}
    if os.path.exists(P('project.json')):
        with open(P('project.json'), encoding='utf-8-sig') as f:
            pj = json.load(f)
    sents = split_sentences(words, pause=a.pause, hard_max=a.max_chars)
    lines = [{'id': 'l%02d' % i, 'text': t} for i, t in enumerate(sents, 1)]
    with open(out_script, 'w', encoding='utf-8') as f:
        json.dump({'spec': 'studio/1', 'title': pj.get('title') or os.path.splitext(os.path.basename(src))[0],
                   'x_source': rel_src, 'lines': lines}, f, ensure_ascii=False, indent=1)
    for l in lines:
        print('%s  %s' % (l['id'], l['text']))
    print('转出 %d 句（%s），原始识别在 02-script/work/asr.json。请校对错别字和断句、不改原意，确认后交给 03。' % (len(lines), dev))


if __name__ == '__main__':
    main()
