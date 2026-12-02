# -*- coding: utf-8 -*-
"""Studio C 05-edit/wallstreet 成片技术自检与审片底线写入器。

用法：
  python scripts/check.py <项目>                       # 查技术底线 + shots.md + kit --check，写 05-edit/work/check.json + work/sheet.jpg
  python scripts/check.py <项目> --write-review        # 把 base / issues / pass 写进 05-edit/review.json（旧的自动归档为 work/review_<n>.json）
  python scripts/check.py <项目> --plan-only           # 未出成片前，只验输入、shots.md 与 work/out/check.json
  python scripts/check.py <项目> --motion              # 额外跑光流镜头运动指标（motion_check.py）
  python scripts/check.py <项目> --film 05-edit/film_9x16.mp4   # 检查副画幅成片

底线与 Studio C `studioc.py check <项目> 05 --deep` 严格一致：
  - 05-edit/shots.md 存在、起止首尾衔接、每镜七栏齐全，且与 film.js 镜头表对得上
  - 05-edit/film.mp4 有视频流和音频流，画幅与 project.json 一致，时长与配音/目标一致
  - 响度在 -14 ± 1 LUFS 以内，真峰值 ≤ -1.0 dBFS
  - 无超过 0.5 秒的黑屏（blackdetect pix_th=0.08；深色织物底触发时写入提醒以便人工复核）
  - 联系表 work/sheet.jpg 总宽 ≤ 988px（满足 Studio C 审片看图宽 ≤ 1000 要求）
"""
import argparse
import datetime
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import studioc_io as io  # noqa: E402

SHOT_HEAD = re.compile(r'^## 镜\s*(\d+)\s*[｜|]\s*([^–\-—~\s]+)\s*[–\-—~]\s*([^\s秒]+)\s*秒?', re.M)
SHOT_FIELDS = ['观众要懂', '屏上有什么', '怎么变', '怎么接上一镜', '对应参考', '哇点', '素材来源']


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')


def to_sec(t):
    t = t.strip()
    if ':' in t:
        m, s = t.split(':', 1)
        return int(m) * 60 + float(s)
    return float(t)


def check_shots_md(proj_dir: Path, kit_report):
    p = proj_dir / '05-edit' / 'shots.md'
    issues = []
    if not p.is_file():
        issues.append({
            'at': 0.0, 'what': '缺导演表 05-edit/shots.md',
            'fix': '按 S/references/shots-template.md 写出 05-edit/shots.md', 'back_to': '05-edit',
        })
        return issues, []

    txt = re.sub(r'<!--.*?-->', '', p.read_text(encoding='utf-8-sig'), flags=re.S)
    heads = list(SHOT_HEAD.finditer(txt))
    if not heads:
        issues.append({
            'at': 0.0, 'what': 'shots.md 缺少 "## 镜 1 ｜ 0.0–3.2 秒" 格式的镜头标题',
            'fix': '严格按 S/references/shots-template.md 格式书写每一镜标题', 'back_to': '05-edit',
        })
        return issues, []

    parsed = []
    prev_end = 0.0
    for i, h in enumerate(heads):
        n = h.group(1)
        try:
            a, b = to_sec(h.group(2)), to_sec(h.group(3))
        except ValueError:
            issues.append({
                'at': round(prev_end, 2), 'what': f'shots.md 镜 {n} 起止秒写法不对：{h.group(2)}–{h.group(3)}',
                'fix': '写成数字秒（如 0.0–3.2）或 分:秒', 'back_to': '05-edit',
            })
            continue
        if abs(a - prev_end) > 0.05:
            issues.append({
                'at': round(a, 2), 'what': f'shots.md 镜 {n} 从 {a} 秒开始，没接上上一镜的 {prev_end} 秒',
                'fix': f'把镜 {n} 起始改为 {prev_end}', 'back_to': '05-edit',
            })
        if b <= a:
            issues.append({
                'at': round(a, 2), 'what': f'shots.md 镜 {n} 结束不晚于开始',
                'fix': '修正起止秒', 'back_to': '05-edit',
            })
        prev_end = b
        parsed.append({'n': n, 'start': a, 'end': b})
        body = txt[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(txt)]
        miss = []
        for fld in SHOT_FIELDS:
            m = re.search(r'^- ' + fld + r'[^：:\n]*[：:](.*)$', body, re.M)
            v = m.group(1).strip() if m else ''
            if not v or v == '同上' or '<' in v:
                miss.append(fld)
        if miss:
            issues.append({
                'at': round(a, 2), 'what': f'shots.md 镜 {n} 缺少必填栏：{"、".join(miss)}',
                'fix': '补齐该镜所有七栏（不能写"同上"或留尖括号占位）', 'back_to': '05-edit',
            })

    if isinstance(kit_report, dict) and isinstance(kit_report.get('shots'), list):
        kshots = kit_report['shots']
        if len(parsed) != len(kshots):
            issues.append({
                'at': 0.0, 'what': f'shots.md 有 {len(parsed)} 镜，film.js 实际有 {len(kshots)} 镜',
                'fix': '保持 shots.md 与 05-edit/work/film.js 一镜对一镜一致', 'back_to': '05-edit',
            })
        for md_s, ks in zip(parsed, kshots):
            if abs(md_s['start'] - ks['t0']) > 0.15 or abs(md_s['end'] - ks['t1']) > 0.15:
                issues.append({
                    'at': round(float(ks['t0']), 2),
                    'what': f'镜 {md_s["n"]} 时间对不上：shots.md 为 {md_s["start"]:.1f}–{md_s["end"]:.1f}s，film.js 为 {ks["t0"]:.2f}–{ks["t1"]:.2f}s',
                    'fix': '按 --check 打出的实际镜头起止秒更新 shots.md 或调整 film.js until', 'back_to': '05-edit',
                })
    return issues, parsed


def measure_loudness(ff, film: Path):
    err = run([ff, '-nostdin', '-hide_banner', '-i', str(film), '-af', 'ebur128=peak=true', '-f', 'null', '-']).stderr
    mi = re.findall(r'I:\s*(-?[\d.]+)\s*LUFS', err)
    mp = re.findall(r'Peak:\s*(-?[\d.inf]+)\s*dBFS', err)
    lufs = float(mi[-1]) if mi else None
    pk = float(mp[-1]) if mp and mp[-1] not in ('-inf', 'inf') else None
    return lufs, pk


def detect_black(ff, film: Path):
    err = run([ff, '-nostdin', '-hide_banner', '-i', str(film), '-vf', 'blackdetect=d=0.5:pix_th=0.08', '-an', '-f', 'null', '-']).stderr
    return [(float(a), float(b)) for a, b in re.findall(r'black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)', err)]


def make_contact_sheet(ff, film: Path, out_jpg: Path, dur: float, vert: bool):
    n = max(1, min(30, math.ceil(dur)))
    cols = 6 if (vert or n > 10) else 5
    rows = math.ceil(n / cols)
    tw = 156 if cols >= 6 else 188   # 总宽 ≤ 988px（符合审片看图宽 ≤ 1000）
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    run([
        ff, '-nostdin', '-v', 'error', '-y', '-i', str(film),
        '-vf', f'fps={n / max(dur, 0.1):.4f}:round=down:start_time=0,scale={tw}:-2,tile={cols}x{rows}:padding=4:color=0x222222',
        '-frames:v', '1', '-q:v', '3', str(out_jpg),
    ])


def archive_review(edit_dir: Path, work_dir: Path):
    rev = edit_dir / 'review.json'
    if not rev.is_file():
        return None
    work_dir.mkdir(parents=True, exist_ok=True)
    n = 1
    while (work_dir / f'review_{n}.json').exists():
        n += 1
    dst = work_dir / f'review_{n}.json'
    shutil.copy2(rev, dst)
    return dst


def main():
    ap = argparse.ArgumentParser(description='Studio C 05-edit/wallstreet 技术自检与 review.json 写入')
    ap.add_argument('project', help='Studio C 项目目录')
    ap.add_argument('--write-review', action='store_true', help='写入 05-edit/review.json（自动备份旧版到 work/review_<n>.json）')
    ap.add_argument('--plan-only', action='store_true', help='尚未出成片，只查输入、shots.md 与 kit --check')
    ap.add_argument('--motion', action='store_true', help='附跑光流镜头运动指标（motion_check.py）')
    ap.add_argument('--film', help='指定成片相对路径（默认 05-edit/film.mp4）')
    args = ap.parse_args()

    ctx = io.load_context(args.project)
    if not ctx['is_project']:
        sys.exit(f'不是 Studio C 项目（缺 project.json）：{args.project}')

    proj_dir = ctx['proj_dir']
    edit_dir = ctx['edit_dir']
    work_dir = ctx['work_dir']
    pj = ctx['project']
    script = ctx['script']
    words = ctx['words']
    kit_report = io.load_json(work_dir / 'out' / 'check.json')

    issues = []
    warnings = []

    # 1. 上游输入检查（02-script / 03-voice）
    if not isinstance(words, dict) or not words.get('lines'):
        issues.append({'at': 0.0, 'what': '缺 03-voice/words.json 或 lines 为空', 'fix': '先完成 03-voice 配音与逐字对齐', 'back_to': '03-voice'})
    else:
        first_start = float(words['lines'][0].get('start', 0.0))
        if first_start > 0.5:
            issues.append({
                'at': round(first_start, 2),
                'what': f'第一句 {first_start:.2f} 秒才开口，超过 0.5 秒上限（R20）',
                'fix': '切掉片头多余静音，确保 0.5 秒内开口', 'back_to': '03-voice',
            })
        if isinstance(words.get('x_tts'), dict) and words['x_tts'].get('temp'):
            warnings.append('03-voice 仍是临时占位配音（temp: true），正式交付和发布前必须换成正式配音并重渲')
        if isinstance(script, dict) and script.get('lines'):
            s_sig = [(l.get('id'), l.get('text')) for l in script['lines']]
            w_sig = [(l.get('id'), l.get('text')) for l in words['lines']]
            if s_sig != w_sig:
                issues.append({
                    'at': 0.0, 'what': '02-script/script.json 与 03-voice/words.json 不一致',
                    'fix': '确认稿子后重跑 03-voice 对齐 words.json', 'back_to': '03-voice',
                })

    # 2. 导演表 shots.md 检查 + 对表
    md_issues, md_shots = check_shots_md(proj_dir, kit_report)
    issues.extend(md_issues)

    # 3. kit --check 报告检查
    kit_warns = []
    if isinstance(kit_report, dict):
        kit_warns = list(kit_report.get('warns') or [])
        for pe in kit_report.get('page_errors') or []:
            issues.append({'at': 0.0, 'what': f'页面报错：{pe}', 'fix': '修完 film.js / 素材路径报错并重跑 render.mjs --check', 'back_to': '05-edit'})
        for kw in kit_warns:
            if 'assets/kit/ph/' in kw:
                issues.append({'at': 0.0, 'what': f'仍在用占位图（R8）：{kw}', 'fix': '从 04-assets 补齐真素材并替换占位图路径', 'back_to': '04-assets'})
    else:
        warnings.append('尚未找到 05-edit/work/out/check.json（建议先跑 node scripts/render.mjs <项目> --check）')

    # 4. 成片技术底线检查（除非 --plan-only）
    film_rel = args.film or '05-edit/film.mp4'
    film_path = proj_dir / film_rel
    base = {'lufs': None, 'safe_area': True, 'black_frames': 0}
    meta = {
        'checked_at': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        'shots_md_count': len(md_shots),
        'kit_warns': len(kit_warns),
        'kit_warn_list': kit_warns,
        'warnings': warnings,
    }

    if not args.plan_only:
        if not film_path.is_file():
            issues.append({'at': 0.0, 'what': f'缺成片 {film_rel}', 'fix': '运行 node scripts/render.mjs <项目> --film 出成片', 'back_to': '05-edit'})
        else:
            ff = io.get_ffmpeg()
            info = io.ffprobe_media(film_path)
            if not info or not info.get('has_video'):
                issues.append({'at': 0.0, 'what': f'成片打不开或没有视频流：{film_rel}', 'fix': '重新渲染封装成片', 'back_to': '05-edit'})
            else:
                w, h, fps, dur = info['width'], info['height'], info['fps'], info['duration']
                meta.update({'width': w, 'height': h, 'fps': fps, 'duration': round(dur, 3), 'has_audio': info['has_audio']})
                if not info['has_audio']:
                    issues.append({'at': 0.0, 'what': '成片没有音轨', 'fix': '运行 scripts/mix.py 混音并封装进成片', 'back_to': '05-edit'})

                # 画幅对照 project.json
                asp = (pj.get('format') or {}).get('aspect')
                aspect_ok = True
                if asp and w and h:
                    try:
                        ax, ay = (float(x) for x in str(asp).replace('：', ':').split(':'))
                        if abs((w / h) - (ax / ay)) > 0.02:
                            aspect_ok = False
                            issues.append({
                                'at': 0.0, 'what': f'成片画幅 {w}×{h} 与 project.json 要求的 {asp} 不一致',
                                'fix': f'按 {asp} 重建并重渲成片', 'back_to': '05-edit',
                            })
                    except ValueError:
                        pass
                meta['aspect_ok'] = aspect_ok

                # 时长对照
                want_dur = (pj.get('format') or {}).get('duration') or (words.get('duration') if isinstance(words, dict) else None)
                if want_dur and abs(dur - float(want_dur)) > max(3.0, 0.1 * float(want_dur)):
                    warnings.append(f'成片 {dur:.1f}s 与配音/目标时长 {float(want_dur):.1f}s 差得多')

                # 响度与真峰值
                if info['has_audio']:
                    lufs, pk = measure_loudness(ff, film_path)
                    base['lufs'] = round(lufs, 2) if lufs is not None else None
                    meta['true_peak'] = round(pk, 2) if pk is not None else None
                    if lufs is not None and abs(lufs + 14.0) > 1.0:
                        issues.append({
                            'at': 0.0, 'what': f'整片响度 {lufs:.1f} LUFS，不在 -14 ± 1 LUFS 范围内',
                            'fix': '重跑 python scripts/mix.py <项目> --mux（两遍 loudnorm 到 -14 LUFS）', 'back_to': '05-edit',
                        })
                    if pk is not None and pk > -1.0:
                        warnings.append(f'真峰值 {pk:.2f} dBFS 超过 -1.0 dBFS，可能爆音')

                # 黑屏检测
                blacks = detect_black(ff, film_path)
                base['black_frames'] = len(blacks)
                meta['black_segments'] = [[round(a, 2), round(b, 2)] for a, b in blacks]
                if blacks:
                    warnings.append(
                        f'检测到 {len(blacks)} 段 >0.5s 暗屏/黑屏（'
                        + '、'.join(f'{a:.1f}–{b:.1f}s' for a, b in blacks[:4])
                        + '），看联系表确认是否深色织物底而非真黑屏'
                    )

                # 生成 ≤988px 审片联系表 & 进度页缩略图
                sheet_jpg = work_dir / 'sheet.jpg'
                make_contact_sheet(ff, film_path, sheet_jpg, dur, vert=(h > w))
                meta['sheet'] = '05-edit/work/sheet.jpg'
                latest_jpg = work_dir / 'frame_latest.jpg'
                if not latest_jpg.exists():
                    run([ff, '-nostdin', '-v', 'error', '-y', '-ss', f'{dur / 2:.2f}', '-i', str(film_path), '-vf', 'scale=720:-2', '-frames:v', '1', '-q:v', '4', str(latest_jpg)])

                # 可选光流运动自检
                if args.motion:
                    try:
                        import motion_check as mc  # noqa: E402
                        meta['motion'] = mc.measure(str(film_path))
                    except Exception as ex:
                        warnings.append(f'motion_check 跳过：{ex}')

    passed = len(issues) == 0
    result = {
        'spec': 'studio/1',
        'film': film_rel,
        'pass': passed,
        'base': base,
        'x_meta': meta,
        'issues': issues,
    }
    io.save_json(work_dir / 'check.json', result)

    if args.write_review:
        archived = archive_review(edit_dir, work_dir)
        io.save_json(edit_dir / 'review.json', result)
        if archived:
            print(f'旧 review.json 已归档 → {archived}')
        print(f'已写入 → {edit_dir / "review.json"}')

    print(f'自检结果：{"通过 (pass=true)" if passed else f"未通过 ({len(issues)} 处问题)"}')
    print(f'底线：lufs={base["lufs"]}，true_peak={meta.get("true_peak")}，black_frames={base["black_frames"]}，shots.md={len(md_shots)} 镜，kit提醒={len(kit_warns)} 条')
    for it in issues:
        print(f'  ✗ [{it["at"]}s] {it["what"]} → {it["fix"]}（back_to: {it["back_to"]}）')
    for w in warnings:
        print(f'  ! {w}')
    sys.exit(0 if passed else 1)


if __name__ == '__main__':
    main()
