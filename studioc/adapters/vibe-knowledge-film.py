# -*- coding: utf-8 -*-
"""vibe-knowledge-film 的 Studio C 格式转换脚本（只用 Python 标准库 + ffmpeg/ffprobe）。

将 Studio C（spec studio/1）标准文件与 vibe-knowledge-film 引擎工程（05-edit/work/）互转，
不修改原 skill 仓库中的任何文件。

用法：
  python adapters/vibe-knowledge-film.py prepare <项目目录> [--skill <skill目录>] [--world C|B] [--fonts-dir <字体目录>] [--force]
  python adapters/vibe-knowledge-film.py finish  <项目目录> [--input <mp4>] [--voice <wav> | --no-voice] [--bgm <音频>] [--score-db -12] [--bgm-db -18] [--out <mp4>]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SPEC = "studio/1"
PUN_RE = re.compile(r"[\s\u3000，。？！：；、“”‘’（）《》【】…—\-,.?!:;\"'()\[\]{}<>#*`~|/\\]")

# (CSS family, engine/fonts filename, font-weight, font-style, font-feature-settings, local fallbacks)
FONT_SPECS = [
    ("VK Serif", "NotoSerifSC-VF.ttf", "200 900", None, None, ['"Noto Serif SC"', '"Songti SC"', '"SimSun"']),
    ("VK Sans", "NotoSansSC-VF.ttf", "100 900", None, None, ['"Noto Sans SC"', '"PingFang SC"', '"Microsoft YaHei"']),
    ("VK Latin", "CormorantGaramond.ttf", "300 700", "normal", '"lnum" 1', ['"Cormorant Garamond"', '"Georgia"', '"Times New Roman"']),
    ("VK Latin", "CormorantGaramond-Italic.ttf", "300 700", "italic", '"lnum" 1', ['"Cormorant Garamond Italic"', '"Georgia Italic"', '"Times New Roman Italic"']),
    ("VK Lora", "Lora.ttf", "400 700", "normal", None, ['"Lora"', '"Georgia"', '"Times New Roman"']),
    ("VK Lora", "Lora-Italic.ttf", "400 700", "italic", None, ['"Lora Italic"', '"Georgia Italic"', '"Times New Roman Italic"']),
    ("VK Mono", "JetBrainsMono.ttf", "100 800", None, None, ['"JetBrains Mono"', '"Consolas"', '"Menlo"', '"DejaVu Sans Mono"']),
    ("VK Type", "CourierPrime-Regular.ttf", None, None, None, ['"Courier Prime"', '"Courier New"', '"Courier"']),
]

WORLD_META = {
    "B": ("B 寓言", "flat", "flat", "flat", "仪表 K.gauge、片名卡 K.titleGilt；场景画进 fr.look.under"),
    "C": ("C 夜曲", "night", "night", "night", "章节标 K.chapterMark、片名卡 K.titleNight；字幕带一行英文（en）"),
}

SKELETON_JS = """/* ★ {title} · {world_name}
 * 由 Studio C 转换层生成的工程骨架；字幕与时长来自 studio_subs.js（window.STUDIO_SUBS / window.STUDIO_DUR）。
 * 请照 05-edit/shots.md 现写每一镜的 Canvas 画面——文案不同，屏上的东西就不同。
 * 这套外观的常驻元素：{standing}。 */
(function () {{
'use strict';
const {{ W, H, clamp, lerp, seg, smooth, ss, E, fade, hash, rng, rgba, mix }} = VK;
const K = VKit, P = K.PAL.{pal};

const SUBS = window.STUDIO_SUBS || [];
const T = {{ end: window.STUDIO_DUR || 20 }};

/* 一个场景一个函数，自己管进场和退场。 */
function scene1(fr, t) {{
  fr.text((window.STUDIO_META && window.STUDIO_META.title) || '{title}', W / 2, H * 0.44, {{
    font: '{title_font}', size: 72, track: 10, color: P.ink, a: fade(t, 0, T.end, 0.5, 0.5),
  }});
}}

VK.film({{
  dur: T.end, theme: '{theme}', meta: {{ title: (window.STUDIO_META && window.STUDIO_META.title) || '{title}', root: 0 }},
  draw(fr, t) {{
    scene1(fr, t);
    fr.sfx(0.3, 'chord', {{ root: 0, gain: 0.65 }});
    K.subs(fr, t, SUBS, '{subs}');
  }},
}});
}})();
"""


def read_json(path: Path, default=None):
    if not path.is_file():
        return default
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def detect_skill_dir(explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        return p if p.is_dir() else None
    here = Path(__file__).resolve()
    studioc_root = here.parent.parent
    candidates = [
        studioc_root / "modules" / "05-edit" / "vibe-knowledge-film",
        studioc_root.parent / "vibe-knowledge-film",
    ]
    for c in candidates:
        if (c / "engine" / "render.py").is_file():
            return c.resolve()
    return None


def system_font_dirs(extra_dir: str | None) -> list[Path]:
    dirs: list[Path] = []
    if extra_dir:
        dirs.append(Path(extra_dir).expanduser().resolve())
    if os.name == "nt":
        windir = os.environ.get("WINDIR")
        if windir:
            dirs.append(Path(windir) / "Fonts")
        localapp = os.environ.get("LOCALAPPDATA")
        if localapp:
            dirs.append(Path(localapp) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs.extend([Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path.home() / "Library" / "Fonts"])
    else:
        dirs.extend([
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".fonts",
            Path.home() / ".local" / "share" / "fonts",
        ])
    return [d for d in dirs if d.is_dir()]


def find_font_file(filename: str, dirs: list[Path]) -> Path | None:
    low = filename.lower()
    for d in dirs:
        direct = d / filename
        if direct.is_file() and direct.stat().st_size >= 1000:
            return direct
        try:
            for p in d.rglob("*"):
                if p.is_file() and p.name.lower() == low and p.stat().st_size >= 1000:
                    return p
        except OSError:
            continue
    return None


def build_font_css(skill_dir: Path | None, work_dir: Path, extra_fonts_dir: str | None) -> tuple[str, list[str]]:
    """生成 @font-face 声明。优先用 skill 自带 engine/fonts/；缺失时拷贝本地可用字体到 work/fonts/ 或降级 local()，绝不改动 skill 目录。"""
    engine_fonts = (skill_dir / "engine" / "fonts") if skill_dir else None
    work_fonts = work_dir / "fonts"
    search_dirs = system_font_dirs(extra_fonts_dir)
    lines: list[str] = []
    notes: list[str] = []

    for fam, fname, weight, style, feat, locals_list in FONT_SPECS:
        srcs: list[str] = []
        in_engine = bool(engine_fonts and (engine_fonts / fname).is_file() and (engine_fonts / fname).stat().st_size >= 1000)
        if in_engine:
            srcs.append(f'url("engine/fonts/{fname}")')
        else:
            local_copy = work_fonts / fname
            if not (local_copy.is_file() and local_copy.stat().st_size >= 1000):
                found = find_font_file(fname, search_dirs)
                if found:
                    work_fonts.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(found, local_copy)
                    notes.append(f"字体 {fname} 来自系统/指定目录 → 已缓存到 05-edit/work/fonts/{fname}")
            if local_copy.is_file() and local_copy.stat().st_size >= 1000:
                srcs.append(f'url("fonts/{fname}")')
            else:
                notes.append(f"引擎缺 {fname}，已降级到系统本地字体（建议安装后运行 engine/get_fonts.py）")
        for loc in locals_list:
            srcs.append(f"local({loc})")
        parts = [f'font-family:"{fam}"', f"src:{','.join(srcs)}"]
        if weight:
            parts.append(f"font-weight:{weight}")
        if style:
            parts.append(f"font-style:{style}")
        if feat:
            parts.append(f"font-feature-settings:{feat}")
        lines.append("@font-face{" + ";".join(parts) + "}")
    return "\n".join(lines), notes


def render_index_html(font_css: str, extra_scripts: list[str] | None = None) -> str:
    extras = "\n".join(f'<script src="{s}"></script>' for s in (extra_scripts or []))
    if extras:
        extras += "\n"
    return (
        '<!doctype html>\n'
        '<html lang="zh"><head><meta charset="utf-8"><title>vk film</title>\n'
        '<style>\n'
        '/* engine/ 由 render.py 内置服务器挂载，studio_subs.js 由 Studio C 转换层生成 */\n'
        f'{font_css}\n'
        'html,body{margin:0;background:#000;overflow:hidden}\n'
        'canvas{display:block;width:100vw;height:56.25vw;max-height:100vh;max-width:177.78vh}\n'
        '</style></head>\n'
        '<body><canvas id="stage"></canvas>\n'
        '<script src="engine/vk.js"></script>\n'
        '<script src="engine/vk-kit.js"></script>\n'
        '<script src="studio_subs.js"></script>\n'
        f'{extras}'
        '<script src="film.js"></script>\n'
        '</body></html>\n'
    )


def count_visible_chars(text: str) -> int:
    clean = re.sub(r"\{!?|\}", "", text or "")
    return len(PUN_RE.sub("", clean))


def build_subs_and_duration(script_obj: dict, words_obj: dict | None, world: str) -> tuple[list[dict], float]:
    s_lines = [l for l in (script_obj.get("lines") or []) if isinstance(l, dict)]
    if not s_lines:
        raise SystemExit("02-script/script.json 的 lines 为空")

    subs: list[dict] = []
    if isinstance(words_obj, dict) and isinstance(words_obj.get("lines"), list) and words_obj["lines"]:
        w_lines = [l for l in words_obj["lines"] if isinstance(l, dict)]
        by_id = {l.get("id"): l for l in w_lines if l.get("id")}
        for idx, sl in enumerate(s_lines):
            lid = sl.get("id") or f"l{idx + 1:02d}"
            wl = by_id.get(lid) or (w_lines[idx] if idx < len(w_lines) else None)
            if not wl:
                raise SystemExit(f"03-voice/words.json 找不到句子 {lid}")
            a = float(sl.get("x_start", wl["start"]))
            b = float(sl.get("x_end", wl["end"]))
            if subs and a < subs[-1]["b"] + 0.02:
                subs[-1]["b"] = round(max(subs[-1]["a"] + 0.1, a - 0.05), 3)
            item = {
                "id": lid,
                "a": round(a, 3),
                "b": round(max(a + 0.2, b), 3),
                "zh": str(sl.get("x_vk_zh") or sl.get("text") or ""),
            }
            if sl.get("x_en"):
                item["en"] = str(sl["x_en"])
            if sl.get("x_big") is not None:
                item["big"] = sl["x_big"]
            if sl.get("x_tone"):
                item["tone"] = str(sl["x_tone"])
            subs.append(item)
        dur = float(words_obj.get("duration") or (subs[-1]["b"] + 0.5))
        dur = max(dur, subs[-1]["b"] + 0.2)
        return subs, round(dur, 3)

    # 无旁白纯字幕模式：按世界默认阅读速度排起止时间
    cps = 4.2 if world == "B" else 3.8
    min_dur = 2.4 if world == "B" else 2.8
    t = 0.6
    for idx, sl in enumerate(s_lines):
        lid = sl.get("id") or f"l{idx + 1:02d}"
        if idx > 0:
            t += float(sl.get("x_gap", 0.35))
        a = float(sl.get("x_start", t))
        zh = str(sl.get("x_vk_zh") or sl.get("text") or "")
        n_ch = count_visible_chars(zh)
        est = max(min_dur, n_ch / cps + 0.6)
        b = float(sl.get("x_end", a + float(sl.get("x_dur", est))))
        item = {"id": lid, "a": round(a, 3), "b": round(max(a + 0.4, b), 3), "zh": zh}
        if sl.get("x_en"):
            item["en"] = str(sl["x_en"])
        if sl.get("x_big") is not None:
            item["big"] = sl["x_big"]
        if sl.get("x_tone"):
            item["tone"] = str(sl["x_tone"])
        subs.append(item)
        t = item["b"]
    dur = round(subs[-1]["b"] + 0.8, 3)
    return subs, dur


def pick_assets(sources_obj: dict | None) -> tuple[dict, str | None]:
    grouped = {"audio": [], "image": [], "video": []}
    bgm_file = None
    if not isinstance(sources_obj, dict):
        return grouped, None
    for it in sources_obj.get("items") or []:
        if not isinstance(it, dict) or it.get("x_unused"):
            continue
        kind = it.get("kind")
        if kind in grouped:
            entry = {
                "id": it.get("id"),
                "file": it.get("file"),
                "for": it.get("for") or [],
                "note": it.get("note") or "",
            }
            grouped[kind].append(entry)
    for au in grouped["audio"]:
        hint = f"{au.get('id', '')} {au.get('note', '')} {au.get('file', '')}".lower()
        if any(k in hint for k in ("bgm", "music", "配乐", "背景")):
            bgm_file = au.get("file")
            break
    if not bgm_file and grouped["audio"]:
        bgm_file = grouped["audio"][0].get("file")
    return grouped, bgm_file


def extract_extra_scripts(html_path: Path) -> list[str]:
    if not html_path.is_file():
        return []
    txt = html_path.read_text(encoding="utf-8", errors="ignore")
    found = re.findall(r'<script\s+src="([^"]+)"\s*>\s*</script>', txt)
    skip = {"engine/vk.js", "engine/vk-kit.js", "studio_subs.js", "film.js"}
    return [s for s in found if s not in skip]


def cmd_prepare(args) -> int:
    proj = Path(args.proj).resolve()
    pj = read_json(proj / "project.json")
    if not isinstance(pj, dict):
        raise SystemExit(f"不是标准 Studio C 项目（缺 project.json）：{proj}")
    script_obj = read_json(proj / "02-script" / "script.json")
    if not isinstance(script_obj, dict):
        raise SystemExit(f"缺 02-script/script.json：{proj}")

    aspect = str((pj.get("format") or {}).get("aspect") or "").strip()
    if aspect and aspect != "16:9":
        print(f"[注意] vibe-knowledge-film 仅原生支持 16:9（1920×1080），当前 project.json 画幅为 {aspect}，请先确认并调整画幅。")

    world = args.world.upper()
    if world not in WORLD_META:
        raise SystemExit("--world 只能是 C 或 B")

    skill_dir = detect_skill_dir(args.skill)
    words_obj = read_json(proj / "03-voice" / "words.json")
    sources_obj = read_json(proj / "04-assets" / "sources.json")

    subs, dur = build_subs_and_duration(script_obj, words_obj, world)
    assets, bgm_file = pick_assets(sources_obj)

    voice_rel = None
    if isinstance(words_obj, dict) and words_obj.get("audio"):
        cand = proj / words_obj["audio"]
        if cand.is_file():
            voice_rel = str(words_obj["audio"]).replace("\\", "/")
    elif (proj / "03-voice" / "voice.wav").is_file():
        voice_rel = "03-voice/voice.wav"

    work = proj / "05-edit" / "work"
    work.mkdir(parents=True, exist_ok=True)
    title = str(script_obj.get("title") or pj.get("title") or proj.name)

    manifest = {
        "spec": SPEC,
        "adapter": "vibe-knowledge-film",
        "world": world,
        "title": title,
        "aspect": "16:9",
        "resolution": [1920, 1080],
        "fps": 30,
        "duration": dur,
        "has_voice": bool(voice_rel),
        "voice_audio": voice_rel,
        "bgm": bgm_file,
        "subs_count": len(subs),
        "subs": subs,
        "assets": assets,
    }
    write_json(work / "studio_manifest.json", manifest)

    subs_js = (
        "// 自动生成自 Studio C 02-script/script.json 与 03-voice/words.json，可重新运行 prepare 刷新\n"
        f"window.STUDIO_META = {json.dumps({'title': title, 'world': world, 'hasVoice': bool(voice_rel)}, ensure_ascii=False)};\n"
        f"window.STUDIO_DUR = {dur};\n"
        f"window.STUDIO_SUBS = {json.dumps(subs, ensure_ascii=False, indent=2)};\n"
        f"window.STUDIO_ASSETS = {json.dumps(assets, ensure_ascii=False, indent=2)};\n"
    )
    (work / "studio_subs.js").write_text(subs_js, encoding="utf-8", newline="\n")

    font_css, font_notes = build_font_css(skill_dir, work, args.fonts_dir)
    index_path = work / "index.html"
    extra_scripts = [] if args.force else extract_extra_scripts(index_path)
    index_path.write_text(render_index_html(font_css, extra_scripts), encoding="utf-8", newline="\n")

    film_path = work / "film.js"
    created_film = False
    if args.force or not film_path.is_file():
        world_name, theme, subs_style, pal, standing = WORLD_META[world]
        title_font = "sansh" if world == "B" else "serifl"
        film_path.write_text(
            SKELETON_JS.format(
                title=title.replace("'", "\\'"),
                world_name=world_name,
                standing=standing,
                pal=pal,
                theme=theme,
                subs=subs_style,
                title_font=title_font,
            ),
            encoding="utf-8",
            newline="\n",
        )
        created_film = True

    print(f"prepare 完成：{work}")
    print(f"  外观：{world}（{WORLD_META[world][0]}） · 字幕：{len(subs)} 句 · 时长：{dur:.3f}s · 人声：{'有 (' + voice_rel + ')' if voice_rel else '无（纯字幕模式）'}")
    if bgm_file:
        print(f"  BGM 候选：{bgm_file}")
    if created_film:
        print("  已生成初始骨架 05-edit/work/film.js（请按 05-edit/shots.md 现写镜头画面）")
    else:
        print("  已保留现有 05-edit/work/film.js，已刷新 studio_subs.js / studio_manifest.json / index.html")
    for note in font_notes:
        print("  [字体] " + note)
    return 0


def run_cmd(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if check and proc.returncode != 0:
        raise SystemExit(f"命令失败（退出码 {proc.returncode}）：{' '.join(cmd)}\n{proc.stderr[-1000:]}")
    return proc


def probe_media(path: Path) -> dict:
    pr = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate",
        "-of", "json", str(path),
    ])
    info = json.loads(pr.stdout)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    vs = [s for s in info.get("streams") or [] if s.get("codec_type") == "video"]
    au = [s for s in info.get("streams") or [] if s.get("codec_type") == "audio"]
    return {
        "duration": dur,
        "width": vs[0].get("width") if vs else None,
        "height": vs[0].get("height") if vs else None,
        "has_audio": bool(au),
    }


def measure_audio_loudnorm(wav_path: Path, target_i: float, target_tp: float, target_lra: float) -> dict | None:
    r = run_cmd([
        "ffmpeg", "-nostdin", "-hide_banner", "-i", str(wav_path),
        "-af", f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json",
        "-f", "null", "-",
    ])
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, flags=re.S)
    if not blocks:
        return None
    try:
        return json.loads(blocks[-1])
    except ValueError:
        return None


def measure_film_metrics(film_path: Path) -> dict:
    info = probe_media(film_path)
    lufs = None
    true_peak = None
    if info["has_audio"]:
        r = run_cmd(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(film_path), "-af", "ebur128=peak=true", "-f", "null", "-"])
        m_i = re.findall(r"I:\s*(-?[\d.]+) LUFS", r.stderr)
        m_p = re.findall(r"Peak:\s*(-?[\d.]+) dBFS", r.stderr)
        if m_i:
            lufs = float(m_i[-1])
        if m_p:
            true_peak = float(m_p[-1])
    rb = run_cmd(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(film_path), "-vf", "blackdetect=d=0.5:pix_th=0.08", "-an", "-f", "null", "-"])
    blacks = len(re.findall(r"black_start", rb.stderr))
    return {
        "width": info["width"],
        "height": info["height"],
        "duration": round(info["duration"], 3),
        "lufs": lufs,
        "true_peak": true_peak,
        "black_frames": blacks,
    }


def normalize_wav_two_pass(src_wav: Path, dst_wav: Path, target_i: float, target_tp: float, target_lra: float):
    meas = measure_audio_loudnorm(src_wav, target_i, target_tp, target_lra)
    if meas and str(meas.get("input_i", "")).lower() not in ("-inf", "nan", ""):
        af = (
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
            f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
            f":measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}"
            f":offset={meas['target_offset']}:linear=true:print_format=summary"
        )
    else:
        af = f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
    run_cmd([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src_wav),
        "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst_wav),
    ])


def cmd_finish(args) -> int:
    proj = Path(args.proj).resolve()
    work = proj / "05-edit" / "work"
    manifest = read_json(work / "studio_manifest.json", {}) or {}
    words_obj = read_json(proj / "03-voice" / "words.json")

    if args.input:
        vid_path = Path(args.input).resolve()
    elif (work / "renders" / "final.mp4").is_file():
        vid_path = work / "renders" / "final.mp4"
    elif (work / "renders" / "raw.mp4").is_file():
        vid_path = work / "renders" / "raw.mp4"
    else:
        raise SystemExit(f"找不到渲染视频：请先运行 engine/render.py，检查 {work / 'renders'}")

    vid_info = probe_media(vid_path)
    vid_dur = vid_info["duration"]
    if vid_dur <= 0:
        raise SystemExit(f"视频时长异常：{vid_path}")

    # 确定人声、事件配乐、BGM 来源
    voice_path: Path | None = None
    if not args.no_voice:
        if args.voice:
            voice_path = Path(args.voice).resolve()
        elif isinstance(words_obj, dict) and words_obj.get("audio") and (proj / words_obj["audio"]).is_file():
            voice_path = (proj / words_obj["audio"]).resolve()
        elif (proj / "03-voice" / "voice.wav").is_file():
            voice_path = (proj / "03-voice" / "voice.wav").resolve()

    score_path: Path | None = None
    if args.score:
        score_path = Path(args.score).resolve()
    elif (work / "audio" / "score.wav").is_file():
        score_path = (work / "audio" / "score.wav").resolve()

    bgm_path: Path | None = None
    if args.bgm:
        bgm_path = Path(args.bgm).resolve()
    elif manifest.get("bgm") and (proj / manifest["bgm"]).is_file():
        bgm_path = (proj / manifest["bgm"]).resolve()

    audio_work = work / "audio"
    audio_work.mkdir(parents=True, exist_ok=True)
    pre_wav = audio_work / "_studio_mix_pre.wav"
    norm_wav = audio_work / "_studio_mix_norm.wav"

    fade_st = max(0.0, vid_dur - 0.15)
    if voice_path and voice_path.is_file():
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(voice_path)]
        filters = [f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{vid_dur:.3f}[v0]"]
        mix_labels = ["[v0]"]
        in_idx = 1
        if score_path and score_path.is_file():
            cmd.extend(["-i", str(score_path)])
            filters.append(
                f"[{in_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"volume={args.score_db}dB,apad,atrim=0:{vid_dur:.3f}[s{in_idx}]"
            )
            mix_labels.append(f"[s{in_idx}]")
            in_idx += 1
        if bgm_path and bgm_path.is_file():
            bgm_db = args.bgm_db if args.bgm_db is not None else -18.0
            bgm_fade_out = max(0.0, vid_dur - 1.2)
            cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
            filters.append(
                f"[{in_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"atrim=0:{vid_dur:.3f},volume={bgm_db}dB,afade=t=in:d=0.4,afade=t=out:st={bgm_fade_out:.3f}:d=1.2[b{in_idx}]"
            )
            mix_labels.append(f"[b{in_idx}]")
            in_idx += 1
        if len(mix_labels) == 1:
            filters.append(f"{mix_labels[0]}afade=t=out:st={fade_st:.3f}:d=0.15[outa]")
        else:
            filters.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0,"
                f"atrim=0:{vid_dur:.3f},afade=t=out:st={fade_st:.3f}:d=0.15[outa]"
            )
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[outa]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_wav)])
        run_cmd(cmd)
        mode_desc = "人声 + 引擎音效" + (" + BGM" if bgm_path else "") if score_path else "纯人声"
    else:
        # 无旁白模式（vibe-knowledge-film 原生形态）
        if score_path and score_path.is_file() and bgm_path and bgm_path.is_file():
            bgm_db = args.bgm_db if args.bgm_db is not None else -8.0
            bgm_fade_out = max(0.0, vid_dur - 1.5)
            fc = (
                f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{vid_dur:.3f}[s0];"
                f"[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,atrim=0:{vid_dur:.3f},"
                f"volume={bgm_db}dB,afade=t=in:d=0.4,afade=t=out:st={bgm_fade_out:.3f}:d=1.5[b1];"
                f"[s0][b1]amix=inputs=2:duration=longest:normalize=0,atrim=0:{vid_dur:.3f}[outa]"
            )
            run_cmd([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(score_path), "-stream_loop", "-1", "-i", str(bgm_path),
                "-filter_complex", fc, "-map", "[outa]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_wav),
            ])
            mode_desc = "无旁白（引擎音效 + BGM）"
        elif vid_info["has_audio"]:
            run_cmd([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(vid_path),
                "-vn", "-af", f"apad,atrim=0:{vid_dur:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_wav),
            ])
            mode_desc = "无旁白（规范化引擎合成音轨）"
        elif score_path and score_path.is_file():
            run_cmd([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(score_path),
                "-af", f"apad,atrim=0:{vid_dur:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_wav),
            ])
            mode_desc = "无旁白（引擎合成 score.wav）"
        else:
            raise SystemExit("没有任何可用音轨：请先运行 engine/audio.py，或提供 03-voice/voice.wav")

    normalize_wav_two_pass(pre_wav, norm_wav, args.target_lufs, args.target_tp, args.target_lra)

    out_path = Path(args.out).resolve() if args.out else (proj / "05-edit" / "film.mp4")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_path.with_suffix(".tmp.mp4")

    def mux(wav_in: Path):
        run_cmd([
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-i", str(vid_path), "-i", str(wav_in),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", "-movflags", "+faststart", str(tmp_out),
        ])
        os.replace(tmp_out, out_path)

    mux(norm_wav)
    metrics = measure_film_metrics(out_path)

    # 若 AAC 编码或短片段动态导致响度偏离目标超过 0.6 LUFS，或真峰值超过 -1.1 dBFS，做一次精准微调
    if metrics["lufs"] is not None and (
        abs(metrics["lufs"] - args.target_lufs) > 0.6
        or (metrics["true_peak"] is not None and metrics["true_peak"] > -1.1)
    ):
        delta = round(args.target_lufs - metrics["lufs"], 2)
        lim = 10 ** (args.target_tp / 20.0)
        trim_wav = audio_work / "_studio_mix_trim.wav"
        run_cmd([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(norm_wav),
            "-af", f"volume={delta}dB,alimiter=limit={lim:.4f}:level=disabled",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(trim_wav),
        ])
        mux(trim_wav)
        metrics = measure_film_metrics(out_path)

    print(f"finish 完成：{out_path}")
    print(f"  混音模式：{mode_desc}")
    print(f"  实测指标：{json.dumps(metrics, ensure_ascii=False)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="vibe-knowledge-film 的 Studio C 转换层")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p1 = sp.add_parser("prepare", help="把 Studio C 标准输入转为 05-edit/work/ 引擎工程")
    p1.add_argument("proj", help="Studio C 项目目录")
    p1.add_argument("--skill", help="vibe-knowledge-film skill 目录（省略时自动探测）")
    p1.add_argument("--world", default="C", choices=["C", "B", "c", "b"], help="视觉外观：C 夜曲 / B 寓言")
    p1.add_argument("--fonts-dir", help="可选：额外本地字体目录")
    p1.add_argument("--force", action="store_true", help="强制覆盖已存在的 film.js 和 index.html 扩展脚本")

    p2 = sp.add_parser("finish", help="将渲染成片混音并响度归一到 -14 LUFS，回写 05-edit/film.mp4")
    p2.add_argument("proj", help="Studio C 项目目录")
    p2.add_argument("--input", help="渲染视频路径（默认优先 05-edit/work/renders/final.mp4，其次 raw.mp4）")
    p2.add_argument("--voice", help="人声配音路径（默认读取 03-voice/words.json 或 03-voice/voice.wav）")
    p2.add_argument("--no-voice", action="store_true", help="无旁白模式：忽略 03-voice/voice.wav，仅用引擎音效/BGM")
    p2.add_argument("--score", help="引擎合成音轨路径（默认 05-edit/work/audio/score.wav）")
    p2.add_argument("--bgm", help="可选 BGM 文件路径（默认读取 04-assets/sources.json 中的音频素材）")
    p2.add_argument("--score-db", type=float, default=-12.0, help="带人声时引擎音效的铺底增益（dB，默认 -12）")
    p2.add_argument("--bgm-db", type=float, default=None, help="BGM 增益（dB，默认有人声 -18 / 无旁白 -8）")
    p2.add_argument("--target-lufs", type=float, default=-14.0, help="目标响度（默认 -14.0 LUFS）")
    p2.add_argument("--target-tp", type=float, default=-1.5, help="目标真峰值上限（默认 -1.5 dBFS）")
    p2.add_argument("--target-lra", type=float, default=11.0, help="目标响度范围 LRA（默认 11.0）")
    p2.add_argument("--out", help="输出成片路径（默认 <项目>/05-edit/film.mp4）")

    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        return cmd_prepare(a)
    if a.cmd == "finish":
        return cmd_finish(a)
    return 2


if __name__ == "__main__":
    sys.exit(main())
