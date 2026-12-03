# -*- coding: utf-8 -*-
"""Studio C 06 封面代码渲染引擎：4 套母版 × 6 种画幅独立重构 + DOM 像素自检 + 手机缩略图联系表。

用法：
  python render.py render --spec <spec.json> --out <输出png或目录> [--aspects 3:4,16:9,4:3] [--prefix cover_1] [--strict]
  python render.py sheet --images <图1> <图2> ... --out <sheet.jpg> [--labels A B C]
  python render.py sheet --specs <s1.json> <s2.json> ... --out <sheet.jpg> [--labels A B C]
"""
from __future__ import annotations

import argparse
import colorsys
import functools
import html
import http.server
import json
import math
import mimetypes
import os
import re
import socketserver
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ASPECTS: dict[str, tuple[int, int]] = {
    "3:4": (1080, 1440),
    "9:16": (1080, 1920),
    "4:3": (1440, 1080),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}

# 各画幅安全区比例 {l, r, t, b}（相对画布宽高）
SAFE_ZONES: dict[str, dict[str, float]] = {
    "3:4": {"l": 0.06, "r": 0.94, "t": 0.15, "b": 0.82},
    "9:16": {"l": 0.06, "r": 0.86, "t": 0.125, "b": 0.78},
    "4:3": {"l": 0.08, "r": 0.92, "t": 0.08, "b": 0.86},
    "16:9": {"l": 0.125, "r": 0.875, "t": 0.08, "b": 0.88},
    "1:1": {"l": 0.08, "r": 0.92, "t": 0.08, "b": 0.88},
    "4:5": {"l": 0.06, "r": 0.94, "t": 0.10, "b": 0.90},
}

# 平台禁区角标（例如 B站 16:9 右下角时长条）
FORBIDDEN_ZONES: dict[str, list[dict[str, Any]]] = {
    "16:9": [{"name": "bilibili_duration", "l": 0.84, "r": 1.0, "t": 0.86, "b": 1.0}],
    "3:4": [{"name": "xhs_top_right", "l": 0.88, "r": 1.0, "t": 0.0, "b": 0.12}],
}

VALID_TEMPLATES = ("action", "editorial", "wallstreet", "clean")
DEFAULT_ACCENTS = {
    "action": "#FFD43B",
    "editorial": "#B83227",
    "wallstreet": "#FFE066",
    "clean": "#F4D35E",
}
_RESAMPLE = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)


def _find_studioc_root() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "config.json").is_file() and (p / "modules").is_dir():
            return p
    return here.parents[4] if len(here.parents) > 4 else here.parent


def _find_project_root(spec_path: Path | None) -> Path | None:
    if not spec_path:
        return None
    cur = spec_path.resolve().parent
    for p in [cur, *cur.parents]:
        if (p / "project.json").is_file():
            return p
        if p.name == "06-cover" and p.parent.is_dir():
            return p.parent
    return cur


def resolve_asset_path(raw: str | None, spec_path: Path | None = None) -> Path | None:
    if not raw or not str(raw).strip():
        return None
    cand = Path(str(raw).strip())
    if cand.is_absolute():
        return cand
    bases: list[Path] = []
    if spec_path:
        bases.append(spec_path.resolve().parent)
        proj = _find_project_root(spec_path)
        if proj and proj not in bases:
            bases.append(proj)
    bases.append(Path.cwd())
    for base in bases:
        p = (base / cand).resolve()
        if p.is_file():
            return p
    return (bases[0] / cand).resolve()


def normalize_focus(raw: Any) -> tuple[float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            fx, fy = float(raw[0]), float(raw[1])
            if 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0:
                fx, fy = fx * 100.0, fy * 100.0
            return max(0.0, min(100.0, fx)), max(0.0, min(100.0, fy))
        except (TypeError, ValueError):
            pass
    return 50.0, 35.0


def load_spec(spec_path: Path) -> dict[str, Any]:
    raw = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    tpl = str(raw.get("template") or "action").strip().lower()
    if tpl not in VALID_TEMPLATES:
        tpl = "action"
    hero = str(raw.get("hero") if raw.get("hero") is not None else raw.get("title") or "").strip()
    hl = raw.get("highlight")
    if hero and hl and "【" not in hero:
        terms = [hl] if isinstance(hl, str) else [str(x) for x in hl if x]
        for term in terms:
            t = term.strip()
            if t and t in hero:
                hero = hero.replace(t, f"【{t}】", 1)
    sub = str(raw.get("sub") if raw.get("sub") is not None else raw.get("subtitle") or "").strip()
    kicker = str(raw.get("kicker") or "").strip()
    badge = str(raw.get("badge") or raw.get("metric") or raw.get("anchor") or "").strip()
    no_text = bool(raw.get("noText", False))
    text_pos = str(raw.get("textPos") or "auto").strip().lower()
    if text_pos not in ("auto", "bottom", "top", "left", "right"):
        text_pos = "auto"
    fx, fy = normalize_focus(raw.get("focus"))
    g_raw = raw.get("grade") if isinstance(raw.get("grade"), dict) else {}
    is_clean = tpl == "clean"
    grade = {
        "contrast": float(g_raw.get("contrast", 1.03 if is_clean else 1.08)),
        "saturate": float(g_raw.get("saturate", 1.04 if is_clean else 1.08)),
        "brightness": float(g_raw.get("brightness", 1.0 if is_clean else 0.97)),
        "vignette": max(0.0, min(1.0, float(g_raw.get("vignette", 0.22 if is_clean else 0.42)))),
        "scrim": max(0.0, min(1.0, float(g_raw.get("scrim", 0.55 if is_clean else 0.76)))),
    }
    aspect = str(raw.get("aspect") or "3:4").strip()
    if aspect not in ASPECTS:
        aspect = "3:4"
    return {
        "template": tpl,
        "image_raw": raw.get("image"),
        "image": resolve_asset_path(raw.get("image"), spec_path),
        "cutout_raw": raw.get("cutout"),
        "cutout": resolve_asset_path(raw.get("cutout"), spec_path),
        "focus": [fx, fy],
        "grade": grade,
        "hero": hero,
        "sub": sub,
        "kicker": kicker,
        "badge": badge,
        "noText": no_text,
        "textPos": text_pos,
        "accent": str(raw.get("accent") or "auto").strip(),
        "aspect": aspect,
    }


def resolve_text_pos(spec: dict[str, Any], aspect: str) -> str:
    pos = spec["textPos"]
    if pos != "auto":
        return pos
    w, h = ASPECTS[aspect]
    fx, fy = spec["focus"]
    if w > h:
        if fx >= 54.0:
            return "left"
        if fx <= 46.0:
            return "right"
        return "top" if fy >= 58.0 else "bottom"
    return "top" if fy >= 58.0 else "bottom"


def _rel_lum(r: int, g: int, b: int) -> float:
    def _lin(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = hx.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _adjust_accent(rgb: tuple[int, int, int], light_bg: bool) -> dict[str, str]:
    h, l, s = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    s = max(0.62, min(0.96, s))
    l_main = max(0.28, min(0.42, l)) if light_bg else max(0.56, min(0.76, l))
    for _ in range(16):
        r1, g1, b1 = [int(round(c * 255)) for c in colorsys.hls_to_rgb(h, l_main, s)]
        lum = _rel_lum(r1, g1, b1)
        if light_bg:
            if lum <= 0.24 or l_main <= 0.18:
                break
            l_main = max(0.18, l_main - 0.04)
        else:
            if lum >= 0.44 or l_main >= 0.86:
                break
            l_main = min(0.86, l_main + 0.04)
    l_hl = max(0.78, min(0.88, l_main + 0.40)) if light_bg else l_main
    r2, g2, b2 = [int(round(c * 255)) for c in colorsys.hls_to_rgb(h, l_hl, min(0.95, s))]
    main_hex = f"#{r1:02X}{g1:02X}{b1:02X}"
    ink = "#10141D" if _rel_lum(r1, g1, b1) > 0.34 else "#FFFFFF"
    return {
        "main": main_hex,
        "soft": f"rgba({r2},{g2},{b2},0.34)",
        "glow": f"rgba({r1},{g1},{b1},0.34)",
        "ink": ink,
    }


def extract_accent(spec: dict[str, Any]) -> dict[str, str]:
    tpl = spec["template"]
    light_bg = tpl == "editorial"
    raw_acc = spec.get("accent") or "auto"
    if re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", raw_acc):
        r, g, b = _hex_to_rgb(raw_acc)
        ink = "#10141D" if _rel_lum(r, g, b) > 0.34 else "#FFFFFF"
        return {
            "main": f"#{r:02X}{g:02X}{b:02X}",
            "soft": f"rgba({r},{g},{b},0.28)",
            "glow": f"rgba({r},{g},{b},0.30)",
            "ink": ink,
        }
    img_path: Path | None = spec.get("image")
    if img_path and img_path.is_file():
        try:
            with Image.open(img_path) as im:
                small = im.convert("RGB").resize((96, 96), _RESAMPLE)
                bins: dict[int, list[tuple[int, int, int, float]]] = {}
                pixels = getattr(small, "get_flattened_data", small.getdata)()
                for r, g, b in pixels:
                    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                    if s < 0.28 or v < 0.26 or v > 0.99:
                        continue
                    bucket = int(h * 18) % 18
                    lum = _rel_lum(r, g, b)
                    weight = (s ** 2.2) * (v ** 2.4) * (0.3 + 2.5 * lum)
                    bins.setdefault(bucket, []).append((r, g, b, weight))
                if bins:
                    best = max(bins.values(), key=lambda pts: sum(p[3] for p in pts))
                    tw = sum(p[3] for p in best)
                    avg = (
                        int(sum(p[0] * p[3] for p in best) / tw),
                        int(sum(p[1] * p[3] for p in best) / tw),
                        int(sum(p[2] * p[3] for p in best) / tw),
                    )
                    return _adjust_accent(avg, light_bg)
        except Exception:
            pass
    return _adjust_accent(_hex_to_rgb(DEFAULT_ACCENTS.get(tpl, "#FFD43B")), light_bg)


def render_markup(text: str) -> str:
    if not text:
        return ""
    parts = re.split(r"(【[^】]+】)", text)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("【") and part.endswith("】") and len(part) > 2:
            inner = html.escape(part[1:-1]).replace("\n", "<br>")
            out.append(f'<span class="hl">{inner}</span>')
        else:
            out.append(html.escape(part).replace("\n", "<br>"))
    return "".join(out)


def discover_fonts() -> dict[str, Path | None]:
    dirs: list[Path] = []
    env_dirs = os.environ.get("STUDIOC_FONT_DIRS", "")
    for item in env_dirs.split(os.pathsep):
        if item.strip():
            dirs.append(Path(item.strip()))
    sc_root = _find_studioc_root()
    cfg_path = sc_root / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            for fd in cfg.get("font_dirs") or []:
                p = Path(fd)
                dirs.append(p if p.is_absolute() else (sc_root / p))
        except Exception:
            pass
    edit_dir = sc_root / "modules" / "05-edit"
    if edit_dir.is_dir():
        for sub in sorted(edit_dir.iterdir()):
            fdir = sub / "fonts"
            if fdir.is_dir():
                dirs.append(fdir)
    local_fonts = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    if local_fonts.is_dir():
        dirs.append(local_fonts)
    for sys_dir in (
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
        Path("/usr/share/fonts"),
        Path("/System/Library/Fonts"),
        Path.home() / "Library" / "Fonts",
    ):
        if str(sys_dir) and sys_dir.is_dir():
            dirs.append(sys_dir)

    candidates: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for p in d.rglob("*"):
                if p.is_file() and p.suffix.lower() in (".ttf", ".otf", ".woff2", ".woff"):
                    key = str(p.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        candidates.append(p)
        except Exception:
            continue

    def _pick(patterns: tuple[str, ...]) -> Path | None:
        for pat in patterns:
            rx = re.compile(pat, re.I)
            for p in candidates:
                if rx.search(p.name):
                    return p
        return None

    return {
        "sans": _pick((
            r"notosanssc.*vf", r"notosanssc.*(black|bold|heavy)", r"notosanscjk",
            r"sourcehansans.*(heavy|bold)", r"alibabapuhuiti.*(heavy|bold)",
            r"harmonyos.*(black|bold)", r"misans.*(heavy|bold)",
            r"notosanssc", r"^dengb\.ttf$", r"^simhei\.ttf$", r"^deng\.ttf$",
        )),
        "serif": _pick((
            r"notoserifsc.*vf", r"notoserifsc.*(black|bold|heavy)", r"notoserifcjk",
            r"sourcehanserif.*(heavy|bold)", r"zhuquefangsong",
            r"notoserifsc", r"^stfangso\.ttf$", r"^simfang\.ttf$",
        )),
        "mono": _pick((
            r"jetbrainsmono.*bold", r"din.*bold", r"inter.*bold",
            r"bahnschrift", r"consolab", r"arialbd",
        )),
    }


class AssetServer:
    """轻量级本地 127.0.0.1 静态资源 HTTP 服务，避免 file:// 字体与图片 CORS 问题。"""

    def __init__(self) -> None:
        self._files: dict[str, Path] = {}
        self._pages: dict[str, bytes] = {}
        self._counter = 0
        self._lock = threading.Lock()
        server_ref = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                path = urllib.parse.urlsplit(self.path).path
                if path in server_ref._pages:
                    body = server_ref._pages[path]
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                fp = server_ref._files.get(path)
                if not fp or not fp.is_file():
                    self.send_error(404)
                    return
                ctype, _ = mimetypes.guess_type(str(fp))
                if fp.suffix.lower() == ".ttf":
                    ctype = "font/ttf"
                elif fp.suffix.lower() == ".otf":
                    ctype = "font/otf"
                elif fp.suffix.lower() == ".woff2":
                    ctype = "font/woff2"
                data = fp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)

        class _Threaded(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._httpd = _Threaded(("127.0.0.1", 0), _Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def register_file(self, path: Path) -> str:
        with self._lock:
            self._counter += 1
            route = f"/asset/{self._counter}{path.suffix.lower()}"
            self._files[route] = path
        return f"http://127.0.0.1:{self.port}{route}"

    def register_html(self, content: str) -> str:
        with self._lock:
            self._counter += 1
            route = f"/page/{self._counter}.html"
            self._pages[route] = content.encode("utf-8")
        return f"http://127.0.0.1:{self.port}{route}"

    def close(self) -> None:
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:
            pass


def _build_font_css(font_urls: dict[str, str | None]) -> str:
    rules: list[str] = []
    mapping = [("sans", "CoverSans"), ("serif", "CoverSerif"), ("mono", "CoverMono")]
    for key, fam in mapping:
        url = font_urls.get(key)
        if url:
            rules.append(
                f"@font-face {{ font-family: '{fam}'; src: url('{url}'); "
                f"font-weight: 100 900; font-style: normal; font-display: block; }}"
            )
    return "\n".join(rules)


def _scrim_gradient(text_pos: str, alpha: float) -> str:
    a1 = f"{alpha:.2f}"
    a2 = f"{alpha * 0.52:.2f}"
    if text_pos == "top":
        return f"linear-gradient(180deg, rgba(6,8,14,{a1}) 0%, rgba(6,8,14,{a2}) 42%, rgba(6,8,14,0) 74%)"
    if text_pos == "left":
        return f"linear-gradient(90deg, rgba(6,8,14,{a1}) 0%, rgba(6,8,14,{a2}) 48%, rgba(6,8,14,0) 78%)"
    if text_pos == "right":
        return f"linear-gradient(270deg, rgba(6,8,14,{a1}) 0%, rgba(6,8,14,{a2}) 48%, rgba(6,8,14,0) 78%)"
    return f"linear-gradient(0deg, rgba(6,8,14,{a1}) 0%, rgba(6,8,14,{a2}) 44%, rgba(6,8,14,0) 76%)"


def _base_and_fullbleed_css(
    w: int, h: int, aspect: str, spec: dict[str, Any], acc: dict[str, str], text_pos: str, font_css: str
) -> str:
    safe = SAFE_ZONES[aspect]
    sl = int(round(w * safe["l"])) + 6
    sr = int(round(w * (1.0 - safe["r"]))) + 6
    st = int(round(h * safe["t"])) + 6
    sb_ratio = max(1.0 - safe["b"], 0.145 if aspect == "16:9" else 0.0)
    sb = int(round(h * sb_ratio)) + 6
    fx, fy = spec["focus"]
    g = spec["grade"]
    short = min(w, h)
    hero_sz = int(round(short * (0.118 if w > h else 0.128)))
    sub_sz = int(round(short * 0.036))
    kicker_sz = int(round(short * 0.028))
    badge_sz = int(round(short * 0.044))
    scrim = _scrim_gradient(text_pos, g["scrim"])
    vig = f"radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 46%, rgba(0,0,0,{g['vignette']:.2f}) 100%)"
    filt = f"contrast({g['contrast']:.2f}) saturate({g['saturate']:.2f}) brightness({g['brightness']:.2f})"
    return f"""
{font_css}
:root {{
  --accent: {acc['main']};
  --accent-soft: {acc['soft']};
  --accent-glow: {acc['glow']};
  --accent-ink: {acc['ink']};
  --sans: 'CoverSans', 'Noto Sans SC', 'Microsoft YaHei', 'PingFang SC', 'SimHei', sans-serif;
  --serif: 'CoverSerif', 'Noto Serif SC', 'Songti SC', 'SimSun', serif;
  --mono: 'CoverMono', 'Bahnschrift', 'Consolas', var(--sans);
  --hero-sz: {hero_sz}px;
  --sub-sz: {sub_sz}px;
  --kicker-sz: {kicker_sz}px;
  --badge-sz: {badge_sz}px;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: {w}px; height: {h}px; overflow: hidden; background: #0c0e14; font-family: var(--sans); }}
.canvas {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; }}
.bg-layer {{ position: absolute; inset: 0; z-index: 1; background: radial-gradient(circle at 30% 25%, #232b3e, #0c1018 78%); }}
.bg-img, .cutout-img {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: {fx:.2f}% {fy:.2f}%; display: block; }}
.bg-img {{ filter: {filt}; }}
.vignette {{ position: absolute; inset: 0; z-index: 1; pointer-events: none; background: {vig}; }}
.scrim {{ position: absolute; inset: 0; z-index: 1; pointer-events: none; background: {scrim}; }}
.cutout-layer {{ position: absolute; inset: 0; z-index: 3; pointer-events: none; }}
.cutout-img {{ filter: {filt} drop-shadow(0 16px 32px rgba(0,0,0,0.46)); }}
.safe-stage {{ position: absolute; left: {sl}px; right: {sr}px; top: {st}px; bottom: {sb}px; z-index: 4; display: flex; flex-direction: column; }}
.safe-stage.layer-back {{ z-index: 2; pointer-events: none; }}
.pos-bottom {{ justify-content: flex-end; align-items: flex-start; }}
.pos-top {{ justify-content: flex-start; align-items: flex-start; }}
.pos-left {{ justify-content: center; align-items: flex-start; }}
.pos-right {{ justify-content: center; align-items: flex-end; text-align: right; }}
.text-block {{ max-width: 100%; display: flex; flex-direction: column; gap: {int(short * 0.018)}px; }}
.pos-left .text-block, .pos-right .text-block {{ max-width: 56%; }}
.pos-right .text-block {{ align-items: flex-end; }}
.ghost {{ visibility: hidden; }}
.corner-badge {{ position: absolute; z-index: 5; top: 0; right: 0; }}
.pos-right .corner-badge {{ right: auto; left: 0; }}
/* Template: action */
.tpl-action .kicker {{ display: inline-flex; align-items: center; gap: 10px; align-self: flex-start;
  background: rgba(10,12,18,0.72); border-left: 6px solid var(--accent); color: #F8FAFC;
  font-size: var(--kicker-sz); font-weight: 700; letter-spacing: 0.08em; padding: 8px 18px;
  border-radius: 4px; backdrop-filter: blur(6px); }}
.pos-right .tpl-action .kicker {{ align-self: flex-end; border-left: none; border-right: 6px solid var(--accent); }}
.tpl-action .hero {{ font-size: var(--hero-sz); font-weight: 900; line-height: 1.12; letter-spacing: -0.02em;
  color: #FFFFFF; transform: skewX(-4deg); transform-origin: left bottom; word-break: normal; overflow-wrap: break-word; text-wrap: balance;
  -webkit-text-stroke: 8px rgba(8,10,16,0.88); paint-order: stroke fill;
  text-shadow: 0 10px 28px rgba(0,0,0,0.68), 0 3px 0 rgba(0,0,0,0.85); }}
.tpl-action .hero .hl {{ color: var(--accent); font-size: 1.08em; display: inline-block;
  text-shadow: 0 10px 30px var(--accent-glow), 0 4px 0 rgba(8,10,16,0.92); }}
.tpl-action .sub {{ font-size: var(--sub-sz); font-weight: 700; line-height: 1.32; color: rgba(255,255,255,0.95);
  background: rgba(8,10,16,0.62); padding: 10px 18px; border-radius: 8px;
  border-left: 4px solid var(--accent); max-width: 100%; box-shadow: 0 6px 18px rgba(0,0,0,0.35); }}
.tpl-action .badge {{ background: var(--accent); color: var(--accent-ink); font-family: var(--mono);
  font-size: var(--badge-sz); font-weight: 900; padding: 10px 22px; border-radius: 6px;
  transform: rotate(-2.5deg); box-shadow: 0 10px 24px rgba(0,0,0,0.45); letter-spacing: -0.02em; }}
/* Template: clean */
.tpl-clean.no-img .bg-layer {{ background: linear-gradient(145deg, #161922 0%, #0E1016 100%); }}
.tpl-clean .frame-line {{ position: absolute; left: {max(18, sl - 18)}px; right: {max(18, sr - 18)}px;
  top: {max(18, st - 18)}px; bottom: {max(18, sb - 18)}px; z-index: 3; pointer-events: none;
  border: 1.5px solid rgba(255,255,255,0.34); border-radius: 4px; }}
.tpl-clean .kicker {{ font-size: calc(var(--kicker-sz) * 0.92); font-weight: 600; letter-spacing: 0.22em;
  color: rgba(255,255,255,0.82); text-transform: uppercase; }}
.tpl-clean .hero {{ font-family: var(--serif); font-size: calc(var(--hero-sz) * 0.86); font-weight: 800;
  line-height: 1.18; letter-spacing: 0.02em; color: #FFFFFF; word-break: normal; overflow-wrap: break-word; text-wrap: balance;
  text-shadow: 0 8px 28px rgba(0,0,0,0.55); }}
.tpl-clean .hero .hl {{ color: var(--accent); }}
.tpl-clean .sub {{ font-size: calc(var(--sub-sz) * 0.92); font-weight: 500; line-height: 1.4;
  color: rgba(255,255,255,0.86); text-shadow: 0 4px 16px rgba(0,0,0,0.55); }}
.tpl-clean .badge {{ font-family: var(--mono); font-size: calc(var(--badge-sz) * 0.78); font-weight: 700;
  color: #FFFFFF; border: 1.5px solid rgba(255,255,255,0.55); padding: 6px 16px; border-radius: 999px;
  background: rgba(12,14,20,0.38); backdrop-filter: blur(6px); }}
"""


def _split_templates_css(w: int, h: int, text_pos: str) -> str:
    is_land = w > h
    short = min(w, h)
    gap = int(round(short * 0.028))
    if is_land:
        grid_tpl = "grid-template-columns: 1fr 1.06fr; grid-template-rows: 1fr;" if text_pos == "left" else "grid-template-columns: 1.06fr 1fr; grid-template-rows: 1fr;"
    else:
        grid_tpl = "grid-template-columns: 1fr; grid-template-rows: auto 1fr;" if text_pos == "top" else "grid-template-columns: 1fr; grid-template-rows: 1.08fr auto;"
    return f"""
.tpl-action .pos-right .kicker {{ align-self: flex-end; border-left: none; border-right: 6px solid var(--accent); }}
.tpl-action .pos-right .hero {{ transform-origin: right bottom; }}
.split-grid {{ width: 100%; height: 100%; display: grid; {grid_tpl} gap: {gap}px; align-items: stretch; }}
.split-grid.no-photo {{ grid-template-columns: 1fr; grid-template-rows: 1fr; }}
.media-pane {{ position: relative; width: 100%; height: 100%; min-height: 0; overflow: hidden; }}
.media-pane .bg-img, .media-pane .cutout-img {{ position: absolute; inset: 0; width: 100%; height: 100%; }}
.copy-pane {{ position: relative; min-width: 0; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: {int(short * 0.018)}px; }}
/* Template: editorial */
.tpl-editorial {{ background-color: #F5F1E8;
  background-image: linear-gradient(rgba(30,27,22,0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(30,27,22,0.055) 1px, transparent 1px);
  background-size: 28px 28px; color: #191714; }}
.tpl-editorial .media-pane {{ background: #E7E0D2; border: 1.5px solid rgba(25,23,20,0.22);
  padding: 10px; box-shadow: 0 12px 30px rgba(25,23,20,0.10); }}
.tpl-editorial .media-inner {{ position: relative; width: 100%; height: 100%; overflow: hidden; }}
.tpl-editorial .copy-pane {{ padding: {int(short * 0.012)}px {int(short * 0.006)}px; justify-content: space-between; }}
.tpl-editorial .masthead {{ display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding-bottom: 10px; border-bottom: 2px solid #191714; }}
.tpl-editorial .kicker {{ font-family: var(--sans); font-size: calc(var(--kicker-sz) * 0.92); font-weight: 700;
  letter-spacing: 0.14em; color: #191714; display: inline-flex; align-items: center; gap: 8px; }}
.tpl-editorial .kicker::before {{ content: ''; width: 10px; height: 10px; background: var(--accent); display: inline-block; }}
.tpl-editorial .badge {{ font-family: var(--mono); font-size: calc(var(--badge-sz) * 0.72); font-weight: 800;
  color: var(--accent); border: 2px solid var(--accent); padding: 3px 12px; letter-spacing: 0.02em; }}
.tpl-editorial .hero {{ font-family: var(--serif); font-size: calc(var(--hero-sz) * 0.92); font-weight: 900;
  line-height: 1.16; letter-spacing: -0.01em; color: #151310; word-break: normal; overflow-wrap: break-word; text-wrap: balance; }}
.tpl-editorial .hero .hl {{ color: var(--accent);
  background: linear-gradient(transparent 62%, var(--accent-soft) 62%); padding: 0 4px; }}
.tpl-editorial .sub {{ font-family: var(--sans); font-size: calc(var(--sub-sz) * 0.94); font-weight: 500;
  line-height: 1.42; color: #4A453D; border-top: 1px solid rgba(25,23,20,0.22); padding-top: 12px; }}
/* Template: wallstreet */
.tpl-wallstreet {{ background-color: #0B1628;
  background-image: repeating-linear-gradient(-45deg, rgba(255,255,255,0.032) 0 2px, transparent 2px 8px),
    radial-gradient(circle at 80% 18%, rgba(42,110,208,0.22), transparent 55%);
  color: #F4F7FB; }}
.tpl-wallstreet .media-pane {{ background: #10203A; border: 1.5px solid rgba(255,255,255,0.22);
  box-shadow: 0 16px 38px rgba(0,0,0,0.45); }}
.tpl-wallstreet .media-inner {{ position: relative; width: 100%; height: 100%; overflow: hidden; }}
.tpl-wallstreet .media-bar {{ position: absolute; left: 0; right: 0; top: 0; height: 5px; background: var(--accent); z-index: 4; }}
.tpl-wallstreet .copy-pane {{ background: rgba(14,28,50,0.78); border: 1px solid rgba(255,255,255,0.14);
  border-top: 4px solid var(--accent); padding: {int(short * 0.026)}px; justify-content: center; }}
.tpl-wallstreet .ws-top {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
.tpl-wallstreet .kicker {{ font-family: var(--sans); font-size: calc(var(--kicker-sz) * 0.88); font-weight: 700;
  letter-spacing: 0.14em; color: #9FB4D1; text-transform: uppercase; }}
.tpl-wallstreet .badge {{ font-family: var(--mono); font-size: calc(var(--badge-sz) * 1.15); font-weight: 900;
  color: var(--accent); line-height: 1.0; letter-spacing: -0.03em; }}
.tpl-wallstreet .hero {{ font-family: var(--sans); font-size: calc(var(--hero-sz) * 0.86); font-weight: 900;
  line-height: 1.32; color: #FFFFFF; word-break: normal; overflow-wrap: break-word; text-wrap: balance; }}
.tpl-wallstreet .hero .hl {{ background: var(--accent); color: var(--accent-ink);
  padding: 0 0.14em; border-radius: 3px; box-decoration-break: clone; -webkit-box-decoration-break: clone; }}
.tpl-wallstreet .sub {{ font-family: var(--sans); font-size: calc(var(--sub-sz) * 0.92); font-weight: 500;
  line-height: 1.38; color: #C9D7EA; border-left: 3px solid var(--accent); padding-left: 14px; }}
"""


def build_html(
    spec: dict[str, Any],
    aspect: str,
    acc: dict[str, str],
    text_pos: str,
    bg_url: str | None,
    cutout_url: str | None,
    font_urls: dict[str, str | None],
) -> str:
    w, h = ASPECTS[aspect]
    tpl = spec["template"]
    no_text = spec["noText"]
    font_css = _build_font_css(font_urls)
    css = _base_and_fullbleed_css(w, h, aspect, spec, acc, text_pos, font_css) + _split_templates_css(w, h, text_pos)
    hero_html = render_markup(spec["hero"])
    sub_html = html.escape(spec["sub"]).replace("\n", "<br>")
    kicker_html = html.escape(spec["kicker"])
    badge_html = html.escape(spec["badge"])
    bg_tag = f'<img class="bg-img" data-role="bg" src="{bg_url}" alt="">' if bg_url else ""
    cut_tag = f'<img class="cutout-img" data-role="cutout" src="{cutout_url}" alt="">' if cutout_url else ""

    if no_text:
        body = f"""
        <div class="canvas tpl-{tpl} no-text">
          <div class="bg-layer">{bg_tag}</div>
          <div class="vignette"></div>
          {f'<div class="cutout-layer">{cut_tag}</div>' if cut_tag else ''}
        </div>"""
    elif tpl in ("editorial", "wallstreet"):
        is_land = w > h
        copy_first = (is_land and text_pos == "left") or ((not is_land) and text_pos == "top")
        media = (
            f'<div class="media-pane">{"<div class=\"media-bar\"></div>" if tpl == "wallstreet" else ""}'
            f'<div class="media-inner">{bg_tag}{cut_tag}</div></div>'
            if bg_url else ""
        )
        top_row = ""
        if tpl == "editorial" and (kicker_html or badge_html):
            top_row = (
                f'<div class="masthead">'
                f'{f"<div class=\"kicker\" data-text-role=\"kicker\">{kicker_html}</div>" if kicker_html else "<div></div>"}'
                f'{f"<div class=\"badge\" data-text-role=\"badge\">{badge_html}</div>" if badge_html else ""}'
                f'</div>'
            )
        elif tpl == "wallstreet" and (kicker_html or badge_html):
            top_row = (
                f'<div class="ws-top">'
                f'{f"<div class=\"kicker\" data-text-role=\"kicker\">{kicker_html}</div>" if kicker_html else "<div></div>"}'
                f'{f"<div class=\"badge\" data-text-role=\"badge\">{badge_html}</div>" if badge_html else ""}'
                f'</div>'
            )
        copy = (
            f'<div class="copy-pane">{top_row}'
            f'{f"<div class=\"hero\" data-text-role=\"hero\">{hero_html}</div>" if hero_html else ""}'
            f'{f"<div class=\"sub\" data-text-role=\"sub\">{sub_html}</div>" if sub_html else ""}'
            f'</div>'
        )
        grid_inner = (copy + media) if copy_first else (media + copy)
        cls = "split-grid" + ("" if bg_url else " no-photo")
        body = f'<div class="canvas tpl-{tpl}"><div class="safe-stage"><div class="{cls}">{grid_inner}</div></div></div>'
    else:
        has_cut = bool(cut_tag)
        k_el = f'<div class="kicker" data-text-role="kicker">{kicker_html}</div>' if kicker_html else ""
        h_el = f'<div class="hero" data-text-role="hero">{hero_html}</div>' if hero_html else ""
        s_el = f'<div class="sub" data-text-role="sub">{sub_html}</div>' if sub_html else ""
        b_el = f'<div class="corner-badge"><div class="badge" data-text-role="badge">{badge_html}</div></div>' if badge_html else ""
        if has_cut:
            back_stage = (
                f'<div class="safe-stage layer-back pos-{text_pos}"><div class="text-block">'
                f'{f"<div class=\"kicker ghost\">{kicker_html}</div>" if kicker_html else ""}'
                f'{f"<div class=\"hero\" data-text-role=\"hero\" data-behind=\"1\">{hero_html}</div>" if hero_html else ""}'
                f'{f"<div class=\"sub ghost\">{sub_html}</div>" if sub_html else ""}'
                f'</div></div>'
            )
            front_stage = (
                f'<div class="safe-stage pos-{text_pos}">{b_el}<div class="text-block">'
                f'{k_el}{f"<div class=\"hero ghost\" data-hero-mirror=\"1\">{hero_html}</div>" if hero_html else ""}{s_el}'
                f'</div></div>'
            )
            cut_div = f'<div class="cutout-layer">{cut_tag}</div>'
        else:
            back_stage, cut_div = "", ""
            front_stage = f'<div class="safe-stage pos-{text_pos}">{b_el}<div class="text-block">{k_el}{h_el}{s_el}</div></div>'
        frame = '<div class="frame-line"></div>' if tpl == "clean" else ""
        no_img_cls = "" if bg_url else " no-img"
        body = (
            f'<div class="canvas tpl-{tpl}{no_img_cls}"><div class="bg-layer">{bg_tag}</div>'
            f'<div class="vignette"></div><div class="scrim"></div>{back_stage}{cut_div}{frame}{front_stage}</div>'
        )
    return f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>{css}</style></head><body>{body}</body></html>'


AUDIT_JS = r"""(cfg) => {
  const W = cfg.w, H = cfg.h, safe = cfg.safe, forbidden = cfg.forbidden || [];
  const errors = [], warnings = [], boxes = {};
  const imgs = Array.from(document.querySelectorAll('img[data-role]'));
  for (const im of imgs) {
    if (!im.complete || im.naturalWidth === 0) {
      errors.push({ code: 'image_load_failed', role: im.dataset.role, src: im.getAttribute('src') });
    }
  }
  const bgImg = document.querySelector('img[data-role="bg"]');
  let focusCircle = null;
  if (bgImg && bgImg.naturalWidth > 0) {
    const br = bgImg.getBoundingClientRect();
    const cx = br.left + br.width * (cfg.focus[0] / 100.0);
    const cy = br.top + br.height * (cfg.focus[1] / 100.0);
    const rad = Math.min(br.width, br.height) * 0.11;
    focusCircle = { cx, cy, r: rad };
  }
  const rectDistToCircle = (r, c) => {
    const nx = Math.max(r.left, Math.min(c.cx, r.right));
    const ny = Math.max(r.top, Math.min(c.cy, r.bottom));
    return Math.hypot(nx - c.cx, ny - c.cy);
  };
  const intersects = (a, b) => !(a.right <= b.l || a.left >= b.r || a.bottom <= b.t || a.top >= b.b);
  const hero = document.querySelector('[data-text-role="hero"]');
  const mirror = document.querySelector('[data-hero-mirror="1"]');
  const stage = document.querySelector('.safe-stage:not(.layer-back)');
  const copyPane = document.querySelector('.copy-pane') || document.querySelector('.safe-stage:not(.layer-back) .text-block');
  const setHeroSize = (px) => {
    if (hero) hero.style.fontSize = px + 'px';
    if (mirror) mirror.style.fontSize = px + 'px';
  };
  let heroFs = hero ? parseFloat(getComputedStyle(hero).fontSize) : 0;
  const mediaPane = document.querySelector('.media-pane');
  if (hero && !cfg.noText) {
    for (let i = 0; i < 24; i++) {
      const hr = hero.getBoundingClientRect();
      const pr = copyPane ? copyPane.getBoundingClientRect() : hr;
      const sr = stage ? stage.getBoundingClientRect() : { left: safe.l, right: safe.r, top: safe.t, bottom: safe.b };
      const lh = parseFloat(getComputedStyle(hero).lineHeight) || (heroFs * 1.16);
      const lines = Math.round(hr.height / Math.max(1, lh));
      const overflowX = hero.scrollWidth > hero.clientWidth + 4 || hr.left < sr.left - 2 || hr.right > sr.right + 2;
      const outSafe = pr.left < safe.l - 2 || pr.right > safe.r + 2 || pr.top < safe.t - 2 || pr.bottom > safe.b + 2;
      const outStage = hr.top < sr.top - 2 || hr.bottom > sr.bottom + 2;
      const mediaSqueezed = mediaPane && W <= H && mediaPane.getBoundingClientRect().height < (safe.b - safe.t) * 0.38;
      const hitFocus = !hero.dataset.behind && focusCircle && rectDistToCircle(hr, focusCircle) < focusCircle.r * 0.98;
      const copyKidsOverflow = Array.from(document.querySelectorAll('[data-text-role]')).some((el) => {
        const er = el.getBoundingClientRect();
        return er.left < safe.l - 2 || er.right > safe.r + 2 || er.top < safe.t - 2 || er.bottom > safe.b + 2;
      });
      if (!(overflowX || outSafe || outStage || mediaSqueezed || lines > 3 || hitFocus || copyKidsOverflow) || heroFs <= 36) break;
      heroFs = Math.max(36, Math.floor(heroFs * 0.92));
      setHeroSize(heroFs);
    }
  }
  const sub = document.querySelector('[data-text-role="sub"]');
  if (sub && !cfg.noText) {
    let sfs = parseFloat(getComputedStyle(sub).fontSize);
    for (let i = 0; i < 10; i++) {
      const sr = sub.getBoundingClientRect();
      const over = sub.scrollWidth > sub.clientWidth + 4 || sr.right > safe.r + 2 || sr.bottom > safe.b + 2;
      if (!over || sfs <= 20) break;
      sfs = Math.max(20, Math.floor(sfs * 0.92));
      sub.style.fontSize = sfs + 'px';
    }
  }
  if (!cfg.noText) {
    const els = Array.from(document.querySelectorAll('[data-text-role]'));
    for (const el of els) {
      const role = el.dataset.textRole;
      const r = el.getBoundingClientRect();
      boxes[role] = { l: Math.round(r.left), t: Math.round(r.top), r: Math.round(r.right), b: Math.round(r.bottom) };
      const ov = getComputedStyle(el).overflowY;
      const clippedY = (ov === 'hidden' || ov === 'clip') && el.scrollHeight > el.clientHeight + 6;
      if (r.left < -1 || r.top < -1 || r.right > W + 1 || r.bottom > H + 1 ||
          el.scrollWidth > el.clientWidth + 6 || clippedY) {
        errors.push({ code: 'text_out_of_bounds', role, box: boxes[role] });
      }
      if (r.left < safe.l - 4 || r.right > safe.r + 4 || r.top < safe.t - 4 || r.bottom > safe.b + 4) {
        errors.push({ code: 'safe_zone_violation', role, box: boxes[role], safe });
      }
      for (const fz of forbidden) {
        if (intersects(r, fz)) {
          errors.push({ code: 'forbidden_zone_overlap', role, zone: fz.name, box: boxes[role] });
        }
      }
      if (focusCircle && !(role === 'hero' && el.dataset.behind)) {
        const dist = rectDistToCircle(r, focusCircle);
        if (dist < focusCircle.r * 0.65) {
          errors.push({ code: 'focus_overlap', role, dist: Math.round(dist), radius: Math.round(focusCircle.r) });
        } else if (dist < focusCircle.r) {
          warnings.push({ code: 'focus_near', role, dist: Math.round(dist), radius: Math.round(focusCircle.r) });
        }
      }
    }
  }
  return {
    heroFontSize: Math.round(heroFs),
    focusCircle: focusCircle ? { cx: Math.round(focusCircle.cx), cy: Math.round(focusCircle.cy), r: Math.round(focusCircle.r) } : null,
    errors, warnings, boxes,
  };
}"""


class BrowserSession:
    """复用单个严格 headless=True 的 Playwright 浏览器上下文，支持 Chromium -> msedge -> chrome 回退。"""

    def __init__(self) -> None:
        self._pw = None
        self._browser = None
        self.channel = "chromium"

    def __enter__(self) -> "BrowserSession":
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        last_err: Exception | None = None
        for ch in (None, "msedge", "chrome"):
            try:
                kw: dict[str, Any] = {"headless": True}
                if ch:
                    kw["channel"] = ch
                self._browser = self._pw.chromium.launch(**kw)
                self.channel = ch or "chromium"
                return self
            except Exception as exc:
                last_err = exc
        self.__exit__(None, None, None)
        raise RuntimeError(f"无法启动无头浏览器（chromium/msedge/chrome 均失败）：{last_err}")

    def __exit__(self, *args: Any) -> None:
        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def capture(self, url: str, w: int, h: int, audit_cfg: dict[str, Any], out_path: Path) -> dict[str, Any]:
        assert self._browser is not None
        page = self._browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        try:
            page.goto(url, wait_until="load", timeout=30000)
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            audit = page.evaluate(AUDIT_JS, audit_cfg)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(out_path), type="png", full_page=False)
            return audit
        finally:
            page.close()


def render_one(
    spec: dict[str, Any],
    aspect: str,
    out_path: Path,
    server: AssetServer,
    browser: BrowserSession,
    font_urls: dict[str, str | None],
) -> dict[str, Any]:
    w, h = ASPECTS[aspect]
    acc = extract_accent(spec)
    text_pos = resolve_text_pos(spec, aspect)
    bg_url: str | None = None
    if spec.get("image_raw"):
        p = spec.get("image")
        bg_url = server.register_file(p) if (p and p.is_file()) else f"http://127.0.0.1:{server.port}/missing/bg.png"
    cut_url: str | None = None
    if spec.get("cutout_raw"):
        cp = spec.get("cutout")
        cut_url = server.register_file(cp) if (cp and cp.is_file()) else f"http://127.0.0.1:{server.port}/missing/cutout.png"
    page_html = build_html(spec, aspect, acc, text_pos, bg_url, cut_url, font_urls)
    page_url = server.register_html(page_html)
    sz = SAFE_ZONES[aspect]
    safe_px = {
        "l": int(round(w * sz["l"])),
        "r": int(round(w * sz["r"])),
        "t": int(round(h * sz["t"])),
        "b": int(round(h * sz["b"])),
    }
    forb_px = [
        {
            "name": f["name"],
            "l": int(round(w * f["l"])),
            "r": int(round(w * f["r"])),
            "t": int(round(h * f["t"])),
            "b": int(round(h * f["b"])),
        }
        for f in FORBIDDEN_ZONES.get(aspect, [])
    ]
    audit = browser.capture(
        page_url, w, h,
        {"w": w, "h": h, "safe": safe_px, "forbidden": forb_px, "focus": spec["focus"], "noText": spec["noText"]},
        out_path,
    )
    return {
        "out": str(out_path.resolve()),
        "aspect": aspect,
        "size": [w, h],
        "template": spec["template"],
        "accent": acc["main"],
        "textPos": text_pos,
        "noText": spec["noText"],
        "browser": browser.channel,
        "ok": len(audit["errors"]) == 0,
        **audit,
    }


def _infer_aspect_tag(w: int, h: int) -> str:
    if h <= 0:
        return f"{w}x{h}"
    ratio = w / h
    for name, (aw, ah) in ASPECTS.items():
        if abs(ratio - (aw / ah)) < 0.03:
            return name
    return f"{w}x{h}"


def _ascii_only(text: str) -> str:
    cleaned = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in text)
    return re.sub(r"\s+", " ", cleaned).strip() or "ITEM"


def _load_pil_font(size: int) -> ImageFont.ImageFont:
    for name in ("arialbd.ttf", "consolab.ttf", "DejaVuSans-Bold.ttf", "segoeui.ttf"):
        for base in (Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts", Path("/usr/share/fonts")):
            fp = base / name
            if fp.is_file():
                try:
                    return ImageFont.truetype(str(fp), size)
                except Exception:
                    pass
    return ImageFont.load_default()


def build_contact_sheet(
    image_paths: list[Path], out_path: Path, labels: list[str] | None = None
) -> dict[str, Any]:
    if not image_paths:
        raise ValueError("联系表至少需要 1 张图片")
    max_w, pad, gap, thumb_w = 988, 20, 16, 160
    imgs: list[tuple[str, Image.Image]] = []
    for idx, p in enumerate(image_paths):
        im = Image.open(p).convert("RGB")
        base_lbl = labels[idx] if (labels and idx < len(labels)) else chr(ord("A") + (idx % 26))
        tag = _ascii_only(f"{base_lbl} {_infer_aspect_tag(im.width, im.height)}")
        imgs.append((tag, im))
    cols = min(len(imgs), 3)
    card_w = (max_w - 2 * pad - (cols - 1) * gap) // cols
    lbl_h = 26
    top_rows: list[tuple[int, list[tuple[str, Image.Image]]]] = []
    for i in range(0, len(imgs), cols):
        chunk = imgs[i : i + cols]
        resized = [(t, im.resize((card_w, max(1, round(im.height * card_w / im.width))), _RESAMPLE)) for t, im in chunk]
        row_h = max(im.height for _, im in resized) + lbl_h
        top_rows.append((row_h, resized))
    thumbs_per_row = max(1, (max_w - 2 * pad + gap) // (thumb_w + gap))
    thumb_rows: list[tuple[int, list[tuple[str, Image.Image]]]] = []
    for i in range(0, len(imgs), thumbs_per_row):
        chunk = imgs[i : i + thumbs_per_row]
        resized = [(t, im.resize((thumb_w, max(1, round(im.height * thumb_w / im.width))), _RESAMPLE)) for t, im in chunk]
        row_h = max(im.height for _, im in resized) + 22
        thumb_rows.append((row_h, resized))
    header_h, div_h = 34, 42
    total_h = (
        pad + header_h + sum(rh for rh, _ in top_rows) + gap * max(0, len(top_rows) - 1)
        + div_h + sum(rh for rh, _ in thumb_rows) + gap * max(0, len(thumb_rows) - 1) + pad
    )
    sheet = Image.new("RGB", (max_w, total_h), (18, 21, 28))
    draw = ImageDraw.Draw(sheet)
    f_hdr, f_lbl = _load_pil_font(16), _load_pil_font(14)
    draw.text((pad, pad), "COVER COMPARISON SHEET (FULL PREVIEW)", fill=(235, 240, 248), font=f_hdr)
    y = pad + header_h
    for row_h, items in top_rows:
        x = pad
        for tag, im in items:
            draw.rectangle([x, y, x + card_w, y + lbl_h - 4], fill=(34, 40, 52))
            draw.text((x + 8, y + 4), tag, fill=(255, 224, 102), font=f_lbl)
            sheet.paste(im, (x, y + lbl_h))
            x += card_w + gap
        y += row_h + gap
    y += 6
    draw.line([(pad, y), (max_w - pad, y)], fill=(60, 68, 84), width=1)
    draw.text((pad, y + 10), "MOBILE THUMBNAIL PREVIEW (160px TRUE WIDTH)", fill=(168, 182, 204), font=f_hdr)
    y += div_h - 6
    for row_h, items in thumb_rows:
        x = pad
        for tag, im in items:
            sheet.paste(im, (x, y))
            draw.text((x + 2, y + im.height + 4), tag, fill=(210, 220, 236), font=f_lbl)
            x += thumb_w + gap
        y += row_h + gap
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in (".jpg", ".jpeg"):
        sheet.save(out_path, format="JPEG", quality=92, optimize=True)
    else:
        sheet.save(out_path)
    return {"out": str(out_path.resolve()), "size": [sheet.width, sheet.height], "count": len(imgs), "thumbWidth": thumb_w}


def _register_fonts(server: AssetServer) -> dict[str, str | None]:
    found = discover_fonts()
    return {k: (server.register_file(p) if (p and p.is_file()) else None) for k, p in found.items()}


def _parse_aspects(raw: str | None, fallback: str) -> list[str]:
    if not raw:
        return [fallback]
    out: list[str] = []
    for part in raw.split(","):
        a = part.strip()
        if not a:
            continue
        if a not in ASPECTS:
            raise SystemExit(f"不支持的画幅：{a}（支持：{', '.join(ASPECTS.keys())}）")
        if a not in out:
            out.append(a)
    return out or [fallback]


def cmd_render(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec).resolve()
    if not spec_path.is_file():
        raise SystemExit(f"找不到 spec 文件：{spec_path}")
    spec = load_spec(spec_path)
    aspects = _parse_aspects(args.aspects, spec["aspect"])
    out_raw = Path(args.out)
    single_file = (len(aspects) == 1) and (out_raw.suffix.lower() == ".png")
    if single_file:
        jobs = [(aspects[0], out_raw)]
    else:
        out_dir = out_raw.parent if out_raw.suffix.lower() == ".png" else out_raw
        prefix = args.prefix or (out_raw.stem if out_raw.suffix.lower() == ".png" else "cover_1")
        jobs = [(a, out_dir / f"{prefix}_{a.replace(':', 'x')}.png") for a in aspects]
    server = AssetServer()
    reports: list[dict[str, Any]] = []
    try:
        font_urls = _register_fonts(server)
        with BrowserSession() as browser:
            for aspect, out_path in jobs:
                reports.append(render_one(spec, aspect, out_path, server, browser, font_urls))
    finally:
        server.close()
    has_err = any(not r["ok"] for r in reports)
    payload: Any = reports[0] if len(reports) == 1 else {"ok": not has_err, "results": reports}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if (args.strict and has_err) else 0


def cmd_sheet(args: argparse.Namespace) -> int:
    out_path = Path(args.out)
    image_paths: list[Path] = [Path(p).resolve() for p in (args.images or [])]
    spec_paths: list[Path] = [Path(p).resolve() for p in (args.specs or [])]
    if not image_paths and not spec_paths:
        raise SystemExit("sheet 子命令必须提供 --images 或 --specs")
    render_reports: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="studioc_sheet_") as tmp:
        tmp_dir = Path(tmp)
        if spec_paths:
            server = AssetServer()
            try:
                font_urls = _register_fonts(server)
                with BrowserSession() as browser:
                    for idx, sp in enumerate(spec_paths):
                        if not sp.is_file():
                            raise SystemExit(f"找不到 spec 文件：{sp}")
                        spec = load_spec(sp)
                        aspect = args.aspect if args.aspect in ASPECTS else spec["aspect"]
                        target = tmp_dir / f"spec_{idx:02d}_{aspect.replace(':', 'x')}.png"
                        render_reports.append(render_one(spec, aspect, target, server, browser, font_urls))
                        image_paths.append(target)
            finally:
                server.close()
        for ip in image_paths:
            if not ip.is_file():
                raise SystemExit(f"找不到图片：{ip}")
        sheet_info = build_contact_sheet(image_paths, out_path, args.labels)
    has_err = any(not r["ok"] for r in render_reports)
    result = {"ok": not has_err, "sheet": sheet_info}
    if render_reports:
        result["renders"] = render_reports
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if (args.strict and has_err) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Studio C 06 封面代码渲染与联系表工具")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("render", help="按 spec.json 渲染单张或多画幅独立重构封面")
    pr.add_argument("--spec", required=True, help="spec.json 路径")
    pr.add_argument("--out", required=True, help="输出 PNG 路径或输出目录")
    pr.add_argument("--aspects", default=None, help="逗号分隔画幅，如 3:4,16:9,4:3")
    pr.add_argument("--prefix", default="cover_1", help="目录输出时的文件名前缀（默认 cover_1）")
    pr.add_argument("--strict", action="store_true", help="DOM 自检存在 error 时返回非零退出码 1")
    ps = sub.add_parser("sheet", help="拼出含 160px 手机缩略图预览行的对比联系表（宽 <= 988px）")
    ps.add_argument("--images", nargs="+", default=None, help="待对比的封面图片路径列表")
    ps.add_argument("--specs", nargs="+", default=None, help="待先渲染再拼表的 spec.json 路径列表")
    ps.add_argument("--out", required=True, help="输出联系表路径（如 sheet.jpg）")
    ps.add_argument("--labels", nargs="+", default=None, help="自定义纯 ASCII 标签（默认 A B C ...）")
    ps.add_argument("--aspect", default=None, help="与 --specs 同用时强制统一画幅")
    ps.add_argument("--strict", action="store_true", help="与 --specs 同用且自检报错时返回码 1")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "render":
        return cmd_render(args)
    if args.cmd == "sheet":
        return cmd_sheet(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
