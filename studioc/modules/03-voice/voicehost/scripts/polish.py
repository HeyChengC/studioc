# -*- coding: utf-8 -*-
"""真人口播与真人录音精修：00-input/host/（视频）或 00-input/audio/（纯音频） → 03-voice/voice.wav、words.json（视频加 host.mp4）。

  python polish.py <项目> [--video 口播或音频] [--max-pause 0.6] [--keep-pause 0.3] [--no-cut] [--apply-cuts] [--norm] [--re-asr]

1. faster-whisper 逐词识别（默认开启 VAD 过滤并用音量边界吸附词起点；若 02-script/work/asr.json 已对同一原件识别过则直接复用）。模型名读环境变量 WHISPER_MODEL，默认 large-v3；有显卡用显卡。
2. 超过 max-pause 的停顿缩到 keep-pause，首尾空白只留一点；视频时直接从原件抽音出 voice.wav，--no-cut 时视频直接流复制不重编码。
3. 口头语、重复说的句子只列建议，写进 03-voice/work/cuts.json。用户确认后把那一条的 apply 改成 true，再加 --apply-cuts 才剪，删口头语后自动二次收拢相邻静音。
4. 剪完按分段窗口把识别出的字逐字对到 02-script/script.json。字幕用稿子的写法，同音字识别错了不影响时刻。

只处理用户本人的声音，或者拿到本人授权的声音。
"""
import argparse, difflib, glob, json, math, os, re, subprocess, sys

SR = 48000
PUN = set('，。？！、；：,.?!;:“”"‘’「」『』（）()《》【】[]/~～…—- 　%‰$¥€£+％＄￥＋')
FILLER = set('嗯呃啊额哦唔')
VID_EXT = ('.mp4', '.mov', '.mkv', '.m4v', '.webm')
AUD_EXT = ('.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg')
VAD_PARAMS = {'min_silence_duration_ms': 400, 'speech_pad_ms': 200}


# ── 加速（2026-12-12）：视频优先用显卡压，用不了自动退回 CPU（libx264），画质一样 ──
# 环境变量 RENDER_ENC=libx264（或 h264_nvenc / h264_amf / h264_qsv / h264_videotoolbox）指定编码器，不自动试
def enc_args(enc, crf, preset="medium", cap=None):
    """同一个画质档（crf）在各编码器上的参数。实测（1080×1920，SSIM/PSNR）：nvenc -cq N 画质 ≥ libx264 -crf N；amf 要 qp = N-2 才追平。
    cap = 码率上限（比如 "16M"），不给就不限"""
    q = int(crf); buf = f"{2 * int(cap[:-1])}M" if cap else None
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(q), "-b:v", "0", "-maxrate", cap or "200M", "-bufsize", buf or "400M", "-bf", "3", "-profile:v", "high"]
    if enc == "h264_amf": return ["-c:v", enc, "-quality", "quality", "-rc", "cqp", "-qp_i", str(q - 2), "-qp_p", str(q - 2), "-qp_b", str(q - 2)]
    if enc == "h264_qsv": return ["-c:v", enc, "-preset", "veryslow", "-global_quality", str(q - 2)]
    if enc == "h264_videotoolbox": return ["-c:v", enc, "-q:v", str(round(100 - 2 * q)), "-allow_sw", "0"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(q)] + (["-maxrate", cap, "-bufsize", buf] if cap else [])


def pick_encoder(ff="ffmpeg"):
    """按 N卡 → A卡 → Intel核显 → Mac → CPU 的顺序，真的拿每个编码器压 8 帧试，压得出来才用（只看 ffmpeg -encoders 不可靠）。
    结果写进环境变量，子进程继承：每段编码器一样，才能无损拼接"""
    if os.environ.get("RENDER_ENC"): return os.environ["RENDER_ENC"]
    order = ["h264_nvenc", "h264_amf", "h264_qsv"] + (["h264_videotoolbox"] if sys.platform == "darwin" else [])
    def ok(e):
        try:
            return subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=30", "-frames:v", "8", *enc_args(e, 18),
                                   "-pix_fmt", "yuv420p", "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
        except Exception: return False
    os.environ["RENDER_ENC"] = next((e for e in order if ok(e)), "libx264")
    return os.environ["RENDER_ENC"]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit('命令失败：%s\n%s' % (' '.join(cmd[:3]), r.stderr[-800:]))
    return r.stdout


def extract_pcm16(src, sr=16000):
    """抽单声道 16-bit PCM，供能量边界吸附使用。"""
    return subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', str(sr), '-f', 's16le', '-'],
        capture_output=True, check=True,
    ).stdout


def snap(words, pcm, sr=SR):
    """whisper 常把词前的停顿算进这个词里；按音量把词的起点挪到真正出声的地方。
    pcm 可为 16 位单声道 PCM bytes（默认 48k，与 api_voice 一致）或 numpy 数组。"""
    if not words:
        return words
    import numpy as np
    hop = sr // 100                                   # 10 毫秒一帧
    if hop <= 0:
        return words
    if isinstance(pcm, (bytes, bytearray, memoryview)):
        n = len(pcm) // 2 // hop
        if not n:
            return words
        x = np.frombuffer(pcm[:n * hop * 2], np.int16).astype(np.float32).reshape(n, hop)
        is_int16 = True
    else:
        arr = np.asarray(pcm)
        is_int16 = np.issubdtype(arr.dtype, np.integer)
        n = len(arr) // hop
        if not n:
            return words
        x = arr[:n * hop].astype(np.float32).reshape(n, hop)
    rms = np.sqrt((x ** 2).mean(1))
    ref = max(float(np.percentile(rms, 98)), float(rms.max()) * 0.5)
    noise = min(float(np.percentile(rms, 10)), ref * 0.15)
    floor = 30.0 if is_int16 else (30.0 / 32768.0)
    voiced = rms > max(ref * 0.03, noise * 2.0, floor)
    out = []
    for w, s, e in words:
        s, e = float(s), float(e)
        i = max(0, min(int(s * 100), n))
        j = max(i, min(int(e * 100), n))
        k = i
        while k < j - 5 and not voiced[k]:
            k += 1
        if k - i >= 8:
            ns = round(max(s, k / 100.0 - 0.02), 3)
            if ns < e - 0.01:
                s = ns
        out.append([w, round(s, 3), round(e, 3)])
    return out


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
                                   condition_on_previous_text=False, initial_prompt='以下是普通话的句子。',
                                   vad_filter=True, vad_parameters=VAD_PARAMS)
            words = [[w.word.strip(), round(float(w.start), 3), round(float(w.end), 3)]
                     for s in segs for w in s.words if w.word.strip()]
            return snap(words, audio, sr=16000), dev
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
    out = [{'from': round(max(0.0, float(a) - 0.02), 3), 'to': round(float(b) + 0.02, 3),
            'text': w, 'why': '口头语', 'apply': False}
           for w, a, b in words
           if w and any(c in FILLER for c in w) and all(c in FILLER or c in PUN for c in w)]
    s = ''.join(c[0] for c in chars)
    i = 0
    while i < len(s):
        for n in range(12, 3, -1):
            if s[i:i + n] == s[i + n:i + 2 * n] and len(s[i:i + n]) == n:
                out.append({'from': round(max(0.0, float(chars[i][1])), 3), 'to': round(float(chars[i + n][1]), 3),
                            'text': s[i:i + n], 'why': '同一段说了两遍，建议留后一遍', 'apply': False})
                i += n
                break
        i += 1
    return out


def spans_of(words, dur, max_pause, keep, cuts):
    if not words:
        return [(0.0, round(dur, 3))]
    # 孤立纯标点不作为有声锚点，避免干扰停顿切分
    speech = [[w, float(s), float(e)] for w, s, e in words if any(c not in PUN for c in str(w))]
    if not speech:
        speech = [[w, float(s), float(e)] for w, s, e in words]
    spans, a = [], max(0.0, speech[0][1] - 0.15)
    for (_, _, e1), (_, s2, _) in zip(speech, speech[1:]):
        if s2 - e1 > max_pause:
            spans.append((a, e1 + keep / 2.0))
            a = s2 - keep / 2.0
    spans.append((a, min(dur, speech[-1][2] + 0.5)))

    norm_cuts = sorted((max(0.0, float(c0)), min(dur, float(c1))) for c0, c1 in (cuts or []) if float(c1) > float(c0))
    for c0, c1 in norm_cuts:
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

    # 二次收拢：删掉口头语/重复段后，清除空段并将相邻保留段间新产生的长静音收拢到 keep 上限
    kept = []
    for x, y in spans:
        if y - x <= 0.05:
            continue
        in_span = [(max(s, x), min(e, y)) for _, s, e in speech if e > x + 0.01 and s < y - 0.01]
        if in_span:
            kept.append([x, y, min(p[0] for p in in_span), max(p[1] for p in in_span)])
    if not kept:
        return [(round(x, 3), round(y, 3)) for x, y in spans if y - x > 0.05]

    # 若开头或结尾的口头语被删，顺带收紧新暴露出的首尾空白
    kept[0][0] = max(kept[0][0], kept[0][2] - 0.15)
    kept[-1][1] = min(kept[-1][1], kept[-1][3] + 0.5)

    for i in range(len(kept) - 1):
        x1, y1, _, last_e1 = kept[i]
        x2, y2, first_s2, _ = kept[i + 1]
        tail_sil = max(0.0, y1 - last_e1)
        head_sil = max(0.0, first_s2 - x2)
        if tail_sil + head_sil > keep + 1e-6:
            half = keep / 2.0
            if tail_sil >= half and head_sil >= half:
                new_tail, new_head = half, half
            elif tail_sil < half:
                new_tail, new_head = tail_sil, max(0.0, keep - tail_sil)
            else:
                new_tail, new_head = max(0.0, keep - head_sil), head_sil
            kept[i][1] = min(y1, last_e1 + new_tail)
            kept[i + 1][0] = max(x2, first_s2 - new_head)

    return [(round(x, 3), round(y, 3)) for x, y, _, _ in kept if y - x > 0.05]


def _run_fc(cmd_prefix, fc, cmd_suffix, fc_path):
    with open(fc_path, 'w', encoding='utf-8') as f:
        f.write(fc)
    try:
        run(cmd_prefix + ['-filter_complex_script', fc_path] + cmd_suffix)
    finally:
        try:
            os.remove(fc_path)
        except OSError:
            pass


def render_video(src, spans, out):
    fc = ''.join('[0:v]trim=%.3f:%.3f,setpts=PTS-STARTPTS[v%d];[0:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,'
                 'afade=t=in:d=0.01,afade=t=out:st=%.3f:d=0.01[a%d];' % (x, y, i, x, y, max(0, y - x - 0.01), i)
                 for i, (x, y) in enumerate(spans))
    fc += ''.join('[v%d][a%d]' % (i, i) for i in range(len(spans))) + 'concat=n=%d:v=1:a=1[v][a]' % len(spans)
    _run_fc(['ffmpeg', '-v', 'error', '-y', '-i', src], fc,
            ['-map', '[v]', '-map', '[a]', *enc_args(pick_encoder('ffmpeg'), 18), *([] if pick_encoder('ffmpeg') == 'libx264' else ['-pix_fmt', 'yuv420p']),
             '-c:a', 'aac', '-b:a', '192k', out], out + '.fc.txt')


def copy_video(src, out):
    """--no-cut 时优先无损流复制；若原容器编解码与 mp4 不兼容再退回重编码。"""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-c', 'copy', '-movflags', '+faststart', out],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode == 0


def render_audio(src, spans, out):
    fc = ''.join('[0:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,'
                 'afade=t=in:d=0.01,afade=t=out:st=%.3f:d=0.01[a%d];' % (x, y, max(0, y - x - 0.01), i)
                 for i, (x, y) in enumerate(spans))
    fc += ''.join('[a%d]' % i for i in range(len(spans))) + 'concat=n=%d:v=0:a=1[a]' % len(spans)
    _run_fc(['ffmpeg', '-v', 'error', '-y', '-i', src], fc,
            ['-map', '[a]', '-ac', '1', '-ar', str(SR), '-sample_fmt', 's16', out], out + '.fc.txt')


def measure_lufs(wav_path):
    """用 ffmpeg ebur128 测积分响度（LUFS），缺 ffmpeg 或静音时返回 None。"""
    try:
        r = subprocess.run(
            ['ffmpeg', '-hide_banner', '-nostats', '-i', wav_path, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    except FileNotFoundError:
        return None
    if r.returncode != 0:
        return None
    vals = re.findall(r'I:\s+(-?[\d.]+)\s+LUFS', r.stderr)
    return round(float(vals[-1]), 1) if vals else None


def normalize_voice(wav_path, target_i=-16.0, target_tp=-1.5, do_norm=False):
    """可选两遍 loudnorm 统一到标准人声响度（-16 LUFS / -1.5 dBTP），返回实测 LUFS。"""
    if not do_norm:
        return measure_lufs(wav_path)
    try:
        p1 = subprocess.run(
            ['ffmpeg', '-hide_banner', '-i', wav_path,
             '-af', 'loudnorm=I=%.1f:TP=%.1f:LRA=11:print_format=json' % (target_i, target_tp),
             '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    except FileNotFoundError:
        return None
    if p1.returncode != 0:
        return measure_lufs(wav_path)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, re.S)
    if not m:
        return measure_lufs(wav_path)
    try:
        j = json.loads(m.group(0))
        keys = ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')
        if not all(math.isfinite(float(j[k])) for k in keys):
            return measure_lufs(wav_path)
    except (ValueError, KeyError, TypeError):
        return measure_lufs(wav_path)
    af = (
        'loudnorm=I=%.1f:TP=%.1f:LRA=11:measured_I=%s:measured_TP=%s:'
        'measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true'
        % (target_i, target_tp, j['input_i'], j['input_tp'],
           j['input_lra'], j['input_thresh'], j['target_offset'])
    )
    tmp = wav_path + '.norm.wav'
    p2 = subprocess.run(
        ['ffmpeg', '-v', 'error', '-y', '-i', wav_path, '-af', af,
         '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', tmp],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    if p2.returncode == 0 and os.path.exists(tmp):
        os.replace(tmp, wav_path)
    elif os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    return measure_lufs(wav_path)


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
            with open(p, encoding='utf-8-sig') as f:
                d = json.load(f)
            if d.get('size') == st.st_size and d.get('mtime') == int(st.st_mtime) and d.get('words'):
                return d['words'], str(d.get('device') or 'cache') + '(复用)', bool(d.get('snapped'))
        except (OSError, ValueError):
            pass
    return None, None, False


def align(text, spoken, t0, t1):
    idx = [i for i, c in enumerate(text) if c not in PUN]
    T = [None] * len(text)
    sm = difflib.SequenceMatcher(None, [text[i].lower() for i in idx], [s[0].lower() for s in spoken], autojunk=False)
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
        hi = max(lo, min(t1, hi))
        d = max(hi - lo, 0.0) / (j - k)
        for m in range(j - k):
            T[idx[k + m]] = (lo + m * d, lo + (m + 1) * d)
        k = j
    out, prev = [], t0
    for c, tt in zip(text, T):
        if tt is None:
            p = round(min(t1, max(t0, prev)), 3)
            out.append([c, p, p])
        else:
            s0 = round(min(t1, max(t0, tt[0])), 3)
            e0 = round(min(t1, max(s0, tt[1])), 3)
            out.append([c, s0, e0])
            prev = tt[1]
    return out, hit, len(idx)


def _snap_to_pause(spoken, pos, lo, hi, min_pause=0.18):
    """在 [lo, hi] 内把切分位置吸附到最近的自然停顿边界（>= min_pause）。"""
    n = len(spoken)
    lo = max(1, min(lo, n))
    hi = max(lo, min(hi, n))
    best, best_key = None, None
    for idx in range(lo, min(hi + 1, n)):
        gap = float(spoken[idx][1]) - float(spoken[idx - 1][2])
        if gap >= min_pause:
            key = (abs(idx - pos), -gap)
            if best_key is None or key < best_key:
                best_key, best = key, idx
    return best if best is not None else max(lo, min(pos, hi))


def align_lines(lines, spoken, t0, t1, chunk_chars=80):
    """按长停顿与局部时间窗分块对齐，降低长稿全篇 SequenceMatcher 跨段漂移风险。"""
    if not lines:
        return [], 0, 0
    line_lens = [sum(1 for c in l['text'] if c not in PUN) for l in lines]
    total_text_chars = sum(line_lens)
    if len(lines) <= 5 and total_text_chars <= int(chunk_chars * 1.5):
        text = ''.join(l['text'] for l in lines)
        flat, hit, total = align(text, spoken, t0, t1)
        out, k = [], 0
        for l in lines:
            cs = flat[k:k + len(l['text'])]
            k += len(l['text'])
            tt = [c for c in cs if c[0] not in PUN] or cs
            out.append({'id': l['id'], 'text': l['text'], 'start': tt[0][1], 'end': tt[-1][2], 'chars': cs})
        return out, hit, total

    # 按行切块：每块至少 2 行，累计约 chunk_chars 个非标点字
    chunks, start = [], 0
    while start < len(lines):
        acc_c, end = 0, start
        while end < len(lines) and (end - start < 2 or acc_c + line_lens[end] <= chunk_chars):
            acc_c += line_lens[end]
            end += 1
        if len(lines) - end == 1:                    # 末尾只剩 1 行时并入最后一块
            end = len(lines)
        chunks.append((start, end))
        start = end

    out, total_hit, total_cnt = [], 0, 0
    sp_cur, cur_t0 = 0, float(t0)
    n_sp = len(spoken)
    rem_text_all = total_text_chars

    for ci, (i0, i1) in enumerate(chunks):
        chunk_lines = lines[i0:i1]
        chunk_text = ''.join(l['text'] for l in chunk_lines)
        owned_n = sum(line_lens[i0:i1])

        if ci == len(chunks) - 1 or sp_cur >= n_sp:
            sp_next = n_sp
            chunk_t1 = float(t1)
        else:
            rem_sp = max(0, n_sp - sp_cur)
            ratio = rem_sp / max(1, rem_text_all)
            est_len = max(1, int(round(owned_n * ratio)))
            look_lines = lines[i1:min(len(lines), i1 + 1)]
            look_n = sum(line_lens[i1:min(len(lines), i1 + 1)])
            margin = max(25, int(round((est_len + look_n) * 0.6)))
            win_end = min(n_sp, sp_cur + est_len + max(look_n, 10) + margin)
            # 窗尾若紧邻自然停顿，略扩至停顿处防腰斩句子
            if win_end < n_sp:
                win_end = _snap_to_pause(spoken, win_end, win_end, min(n_sp, win_end + 12))

            owned_seq = [c.lower() for c in chunk_text if c not in PUN]
            look_seq = [c.lower() for l in look_lines for c in l['text'] if c not in PUN]
            sp_win = [s[0].lower() for s in spoken[sp_cur:win_end]]
            sm = difflib.SequenceMatcher(None, owned_seq + look_seq, sp_win, autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size > 0]

            last_owned_a, last_owned_b = -1, -1
            look_hits = []
            for blk in blocks:
                if blk.a < len(owned_seq):
                    in_owned = min(blk.size, len(owned_seq) - blk.a)
                    last_owned_a = blk.a + in_owned - 1
                    last_owned_b = blk.b + in_owned - 1
                    if blk.a + blk.size > len(owned_seq):
                        look_hits.append((blk.b + in_owned, blk.a + blk.size - len(owned_seq)))
                else:
                    look_hits.append((blk.b, blk.size))

            sp_next = None
            strong_look = [b for b, sz in look_hits if sz >= 2]
            if strong_look:
                sp_next = sp_cur + strong_look[0]
            elif last_owned_b >= 0:
                tail_unmatched = len(owned_seq) - 1 - last_owned_a
                est_end_rel = last_owned_b + 1 + tail_unmatched
                near_look = [b for b, _ in look_hits if abs(b - est_end_rel) <= 12]
                if near_look:
                    sp_next = sp_cur + near_look[0]
                else:
                    est_abs = min(win_end, sp_cur + est_end_rel)
                    sp_next = _snap_to_pause(spoken, est_abs, max(sp_cur + last_owned_b + 1, est_abs - 6),
                                             min(win_end, est_abs + 6))
            else:
                est_abs = min(win_end, sp_cur + est_len)
                rad = max(6, int(est_len * 0.3))
                sp_next = _snap_to_pause(spoken, est_abs, max(sp_cur, est_abs - rad), min(win_end, est_abs + rad))

            sp_next = max(sp_cur, min(n_sp, sp_next))
            if sp_next < n_sp:
                chunk_t1 = max(cur_t0, min(float(t1), float(spoken[sp_next][1])))
            else:
                chunk_t1 = float(t1)

        flat, hit, cnt = align(chunk_text, spoken[sp_cur:sp_next], cur_t0, chunk_t1)
        total_hit += hit
        total_cnt += cnt
        k = 0
        for l in chunk_lines:
            cs = flat[k:k + len(l['text'])]
            k += len(l['text'])
            tt = [c for c in cs if c[0] not in PUN] or cs
            out.append({'id': l['id'], 'text': l['text'], 'start': tt[0][1], 'end': tt[-1][2], 'chars': cs})
        sp_cur = sp_next
        cur_t0 = chunk_t1
        rem_text_all -= owned_n

    return out, total_hit, total_cnt


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('proj'); ap.add_argument('--video'); ap.add_argument('--max-pause', type=float, default=0.6)
    ap.add_argument('--keep-pause', type=float, default=0.3); ap.add_argument('--no-cut', action='store_true')
    ap.add_argument('--apply-cuts', action='store_true'); ap.add_argument('--norm', action='store_true', help='将 voice.wav 规范到 -16 LUFS')
    ap.add_argument('--re-asr', action='store_true')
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
        sys.exit('缺 02-script/script.json：先在 02 用 script/scripts/transcribe.py 转稿并确认')
    with open(sp, encoding='utf-8-sig') as f:
        lines = json.load(f)['lines']
    os.makedirs(P('03-voice', 'work'), exist_ok=True)
    dur = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src]).strip())
    is_vid = has_video_stream(src)
    words, dev, is_snapped = (None, None, False) if a.re_asr else cached_asr(proj, src)
    if words is None:
        words, dev = recognize(src)
        is_snapped = True
        st = os.stat(src)
        with open(P('03-voice', 'work', 'asr.json'), 'w', encoding='utf-8') as f:
            json.dump({'spec': 'studio/1', 'source': os.path.relpath(src, proj).replace('\\', '/'),
                       'size': st.st_size, 'mtime': int(st.st_mtime), 'device': dev, 'snapped': True, 'words': words},
                      f, ensure_ascii=False, indent=1)
    elif not is_snapped:
        words = snap(words, extract_pcm16(src, sr=16000), sr=16000)
        st = os.stat(src)
        with open(P('03-voice', 'work', 'asr.json'), 'w', encoding='utf-8') as f:
            json.dump({'spec': 'studio/1', 'source': os.path.relpath(src, proj).replace('\\', '/'),
                       'size': st.st_size, 'mtime': int(st.st_mtime), 'device': dev, 'snapped': True, 'words': words},
                      f, ensure_ascii=False, indent=1)
    chars = chars_of(words)
    cp = P('03-voice', 'work', 'cuts.json')
    old = {}
    if os.path.exists(cp):
        with open(cp, encoding='utf-8-sig') as f:
            old = json.load(f)
    sugg = old.get('items') if old.get('source') == src.replace('\\', '/') else None
    sugg = sugg if sugg is not None else suggest(words, chars)
    with open(cp, 'w', encoding='utf-8') as f:
        json.dump({'spec': 'studio/1', 'source': src.replace('\\', '/'),
                   'note': '确认要剪的把 apply 改成 true，再加 --apply-cuts 重跑', 'items': sugg},
                  f, ensure_ascii=False, indent=1)
    cuts = [(c['from'], c['to']) for c in sugg if c.get('apply')] if a.apply_cuts else []
    spans = [(0.0, dur)] if a.no_cut else spans_of(words, dur, a.max_pause, a.keep_pause, cuts)
    wav_out = P('03-voice', 'voice.wav')
    if is_vid:
        vid_out = P('03-voice', 'host.mp4')
        if a.no_cut:
            if not copy_video(src, vid_out):
                render_video(src, spans, vid_out)
            run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-ar', str(SR), '-sample_fmt', 's16', wav_out])
        else:
            render_video(src, spans, vid_out)
            render_audio(src, spans, wav_out)          # 直接从原件抽音剪出，不从二次压缩的 AAC host.mp4 解码
    else:
        if a.no_cut:
            run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-ar', str(SR), '-sample_fmt', 's16', wav_out])
        else:
            render_audio(src, spans, wav_out)
    lufs = normalize_voice(wav_out, do_norm=a.norm)
    table, acc = [], 0.0
    for x, y in spans:
        table.append((x, y, acc))
        acc += y - x
    remap = lambda t: next((o + t - x for x, y, o in table if x <= t <= y), None)
    spoken = [(c, remap(s), remap(e)) for c, s, e in chars if remap(s) is not None and remap(e) is not None]
    out, hit, total = align_lines(lines, spoken, 0.0, acc)
    rate = hit / total if total else 0
    wj_obj = {'spec': 'studio/1', 'audio': '03-voice/voice.wav', 'duration': round(acc, 3),
              'x_polish': {'max_pause': a.max_pause, 'keep_pause': a.keep_pause, 'removed': round(dur - acc, 2),
                           'cuts_applied': len(cuts), 'match': round(rate, 3), 'device': dev}, 'lines': out}
    if lufs is not None:
        wj_obj['x_lufs'] = lufs
    if is_vid:
        wj_obj['video'] = '03-voice/host.mp4'
    with open(P('03-voice', 'words.json'), 'w', encoding='utf-8') as f:
        json.dump(wj_obj, f, ensure_ascii=False, indent=1)
    for l in out:
        print('%s %6.2f–%6.2f  %s' % (l['id'], l['start'], l['end'], l['text']))
    lufs_note = '；响度 %.1f LUFS' % lufs if lufs is not None else ''
    print('原件 %.1f 秒 → 精修后 %.1f 秒（剪掉 %.1f 秒，%d 段%s）；对上 %d/%d 个字（%.0f%%）；建议剪的 %d 处，见 03-voice/work/cuts.json'
          % (dur, acc, dur - acc, len(spans), lufs_note, hit, total, rate * 100, len(sugg)))
    if rate < 0.8:
        print('！对上的不到八成：稿子和实际说的话差得多，先对照识别结果改 02-script/script.json')


if __name__ == '__main__':
    main()
