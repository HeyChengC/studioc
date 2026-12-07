#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Freesound 真录音效检索与下载工具（Studio C 独立实现，仅依赖 Python 3.10+ 标准库）。

支持两个子命令：
  1. freesound: 按关键词、许可与时长搜索候选音效，默认抓前 --pages 页相关度结果再按下载量降序取前 -n 条。
  2. get:       下载选中音效的高清试听 MP3（fs_<id>.mp3），校验商业许可并写入 credits.json。

若环境变量 FREESOUND_API_KEY 已配置，则走 Freesound 官方 API v2（Header 鉴权）；
未配置时自动解析 freesound.org 公开网页，两边输出格式与 credits.json 结构完全一致。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

FREESOUND_BASE = "https://freesound.org"
FREESOUND_API_BASE = "https://freesound.org/apiv2"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
TIMEOUT_SEC = 60
MAX_RETRIES = 3
CACHE_TTL_SEC = 24 * 3600
PAGE_SIZE = 15

API_FIELDS = (
    "id,name,username,license,duration,num_downloads,"
    "avg_rating,num_ratings,description,previews,url"
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _api_key() -> str:
    return (os.environ.get("FREESOUND_API_KEY") or "").strip()


def get_cache_dir() -> Path:
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / "studioc" / "sfx"
    return Path.home() / ".cache" / "studioc" / "sfx"


def _cache_read(rel_name: str, ttl: int = CACHE_TTL_SEC) -> Any | None:
    path = get_cache_dir() / rel_name
    try:
        if not path.is_file():
            return None
        age = time.time() - path.stat().st_mtime
        if age > ttl:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _cache_write(rel_name: str, payload: Any) -> None:
    try:
        path = get_cache_dir() / rel_name
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def normalize_license(raw: str) -> str:
    """将 Freesound 网页文字或 CC 链接统一为规范许可名。"""
    text = html.unescape(str(raw or "")).strip()
    low = text.lower()
    if not low:
        return "unknown"
    if "zero" in low or "cc0" in low or "publicdomain" in low or "commons 0" in low:
        return "CC0"
    if "by-nc" in low or "noncommercial" in low or "non-commercial" in low:
        return "CC BY-NC"
    if "sampling" in low:
        return "Sampling+"
    if "/by/" in low or low == "by" or low == "cc by" or low == "cc-by" or "attribution" in low:
        return "CC BY"
    return text


def license_display_tag(lic: str) -> str:
    mapping = {
        "CC0": "CC0",
        "CC BY": "CC-BY",
        "CC BY-NC": "CC-BY-NC",
        "Sampling+": "Sampling+",
    }
    return mapping.get(lic, lic or "unknown")


def is_nc_license(lic: str) -> bool:
    up = (lic or "").upper()
    return "NC" in up or "NONCOMMERCIAL" in up or "NON-COMMERCIAL" in up


def needs_attribution(lic: str) -> bool:
    return lic not in ("CC0", "unknown", "")


def license_matches_filter(lic: str, lic_filter: str) -> bool:
    if lic_filter == "any":
        return True
    if lic_filter == "cc0":
        return lic == "CC0"
    if lic_filter == "by":
        return lic == "CC BY"
    return True


def parse_count_text(text: str) -> int:
    s = html.unescape(text or "").strip().replace(",", "").upper()
    if not s:
        return 0
    m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*([KM])?$", s)
    if not m:
        digits = re.sub(r"[^\d]", "", s)
        return int(digits) if digits else 0
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "K":
        val *= 1000
    elif unit == "M":
        val *= 1_000_000
    return int(round(val))


def clean_single_line(text: str) -> str:
    t = re.sub(r"<[^>]+>", " ", text or "")
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def truncate_text(text: str, limit: int = 60) -> str:
    s = clean_single_line(text)
    if len(s) <= limit:
        return s
    return s[: max(1, limit - 1)].rstrip() + "…"


def format_duration(seconds: float) -> str:
    val = max(0.0, float(seconds or 0.0))
    if 0.0 < val < 0.1:
        return f"{val:.2f}s"
    return f"{val:.1f}s"


def derive_hq_preview(url: str) -> str:
    if not url:
        return ""
    if url.endswith("-lq.mp3"):
        return url[:-7] + "-hq.mp3"
    return url


class SfxError(RuntimeError):
    """面向用户的可读中文错误。"""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _build_headers(use_api_auth: bool = False, accept: str = "*/*") -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
    }
    if use_api_auth:
        key = _api_key()
        if key:
            headers["Authorization"] = f"Token {key}"
    return headers


def http_get_bytes(
    url: str,
    *,
    use_api_auth: bool = False,
    accept: str = "*/*",
) -> tuple[bytes, str]:
    """发起 GET 请求，自带 60s 超时与最多 3 次瞬态重试。"""
    if use_api_auth and not url.startswith(FREESOUND_API_BASE):
        use_api_auth = False
    headers = _build_headers(use_api_auth=use_api_auth, accept=accept)
    last_err: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                ctype = resp.headers.get("Content-Type", "")
                return resp.read(), ctype
        except urllib.error.HTTPError as exc:
            code = exc.code
            if code == 401 and use_api_auth:
                raise SfxError(
                    "Freesound API 鉴权失败（HTTP 401），请检查环境变量 FREESOUND_API_KEY 是否有效；"
                    "也可以先取消该变量，改用免 Key 网页模式。",
                    status_code=code,
                ) from None
            if code == 404:
                raise SfxError("Freesound 上找不到该资源（HTTP 404）。", status_code=code) from None
            if code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                last_err = exc
                time.sleep(float(attempt))
                continue
            if code == 429:
                raise SfxError("请求太频繁，被 Freesound 临时限流（HTTP 429），请稍后再试。", status_code=code) from None
            raise SfxError(f"访问 Freesound 失败（HTTP {code}），请稍后重试。", status_code=code) from None
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            last_err = exc
            if attempt < MAX_RETRIES:
                time.sleep(float(attempt))
                continue
            reason = getattr(exc, "reason", exc)
            raise SfxError(
                f"连接 freesound.org 失败或超时（重试 {MAX_RETRIES} 次后仍不通：{reason}）。"
                "请检查网络或系统/终端代理设置（HTTPS_PROXY）。"
            ) from None

    raise SfxError(f"网络请求失败：{last_err}")


def http_get_text(url: str, *, use_api_auth: bool = False) -> str:
    data, _ = http_get_bytes(url, use_api_auth=use_api_auth, accept="text/html,application/json;q=0.9,*/*;q=0.8")
    return data.decode("utf-8", errors="replace")


def http_get_json(url: str, *, use_api_auth: bool = False) -> dict[str, Any]:
    raw = http_get_text(url, use_api_auth=use_api_auth)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SfxError(f"Freesound 返回的 JSON 无法解析：{exc}") from None


def _build_solr_filter(lic_filter: str, max_dur: float | None) -> str:
    parts: list[str] = []
    if lic_filter == "cc0":
        parts.append('license:"Creative Commons 0"')
    elif lic_filter == "by":
        parts.append('license:"Attribution"')
    if max_dur is not None and max_dur > 0:
        parts.append(f"duration:[0 TO {max_dur:g}]")
    return " ".join(parts)


def parse_search_html(page_html: str) -> tuple[list[dict[str, Any]], bool]:
    """解析 freesound.org/search/ 返回的 HTML，提取结果卡片列表与是否存在下一页。"""
    chunks = page_html.split('<div class="bw-search__result"')
    items: list[dict[str, Any]] = []
    for card in chunks[1:]:
        m_id = re.search(r'data-sound-id="(\d+)"', card)
        if not m_id:
            continue
        sid = m_id.group(1)
        m_title = re.search(r'data-title="([^"]*)"', card)
        m_user = re.search(r'data-username="([^"]*)"', card)
        if not m_user or not m_user.group(1).strip():
            m_user = re.search(r'href="/people/([^/]+)/"', card)
        m_mp3 = re.search(r'data-mp3="([^"]+)"', card)
        m_dur = re.search(r'data-duration="([0-9.]+)"', card)
        m_dl = re.search(r'data-num-downloads="(\d+)"', card)
        m_rat = re.search(r'aria-label="Average rating of ([0-9.]+)"', card)
        m_rc = re.search(r'bw-rating__count[^>]*>\s*\(([^)]+)\)\s*<', card)

        desc = ""
        m_desc = re.search(r'<div[^>]*class="[^"]*max-h-60px-md-50px[^"]*"([^>]*)>(.*?)</div>', card, re.S)
        if m_desc:
            m_dt = re.search(r'title="([^"]*)"', m_desc.group(1))
            desc = clean_single_line(m_dt.group(1)) if (m_dt and m_dt.group(1).strip()) else clean_single_line(m_desc.group(2))

        lic_raw = ""
        m_lic = re.search(r'title="License:\s*([^"]+)"', card)
        if m_lic:
            lic_raw = m_lic.group(1)
        elif "bw-icon-zero" in card:
            lic_raw = "Creative Commons 0"
        elif "bw-icon-by-nc" in card:
            lic_raw = "Attribution NonCommercial"
        elif "bw-icon-by" in card:
            lic_raw = "Attribution"

        lq_url = html.unescape(m_mp3.group(1)) if m_mp3 else ""
        items.append({
            "id": sid,
            "name": clean_single_line(m_title.group(1)) if m_title else f"sound_{sid}",
            "author": clean_single_line(m_user.group(1)) if m_user else "",
            "license": normalize_license(lic_raw),
            "duration": float(m_dur.group(1)) if m_dur else 0.0,
            "downloads": int(m_dl.group(1)) if m_dl else 0,
            "rating": float(m_rat.group(1)) if m_rat else 0.0,
            "num_ratings": parse_count_text(m_rc.group(1)) if m_rc else 0,
            "description": desc,
            "preview_hq_mp3": derive_hq_preview(lq_url),
            "preview_lq_mp3": lq_url,
            "url": f"{FREESOUND_BASE}/s/{sid}/",
        })

    has_next = 'aria-label="Next Page"' in page_html
    return items, has_next


def parse_detail_html(sid: str, page_html: str) -> dict[str, Any]:
    """解析 freesound.org/s/<id>/ 详情页 HTML。"""
    m_title = re.search(r'data-title="([^"]+)"', page_html) or re.search(
        r'<meta\s+property="og:audio:title"\s+content="([^"]+)"', page_html
    )
    m_author = (
        re.search(r'<meta\s+property="og:audio:artist"\s+content="([^"]+)"', page_html)
        or re.search(r'<meta\s+property="og:url"\s+content="https?://freesound\.org/people/([^/]+)/sounds/', page_html)
        or re.search(r'href="/people/([^/]+)/sounds/\d+/"', page_html)
    )
    m_mp3 = re.search(r'data-mp3="([^"]+)"', page_html) or re.search(
        r'<meta\s+name="twitter:player:stream"\s+content="([^"]+)"', page_html
    )
    m_dur = re.search(r'data-duration="([0-9.]+)"', page_html)
    m_dl = re.search(r'data-num-downloads="(\d+)"', page_html)
    m_rat = re.search(r'aria-label="Average rating of ([0-9.]+)"', page_html)
    m_rc = re.search(r'Overall rating\s*\(([0-9,.KMk]+)\s+ratings?\)', page_html)

    lic_raw = ""
    m_lic = re.search(r'<a[^>]*title="Go to the full license text"[^>]*href="([^"]+)"[^>]*>([^<]*)</a>', page_html)
    if m_lic:
        lic_raw = f"{m_lic.group(1)} {m_lic.group(2)}"
    else:
        m_cc = re.search(r'<a[^>]*href="(https?://creativecommons\.org/[^"]+)"[^>]*>([^<]*)</a>', page_html)
        if m_cc:
            lic_raw = f"{m_cc.group(1)} {m_cc.group(2)}"

    m_desc = re.search(r'<meta\s+name="twitter:description"\s+content="([^"]*)"', page_html)
    desc = clean_single_line(m_desc.group(1)) if m_desc else ""
    lq_url = html.unescape(m_mp3.group(1)) if m_mp3 else ""

    return {
        "id": str(sid),
        "name": clean_single_line(m_title.group(1)) if m_title else f"sound_{sid}",
        "author": clean_single_line(m_author.group(1)) if m_author else "",
        "license": normalize_license(lic_raw),
        "duration": float(m_dur.group(1)) if m_dur else 0.0,
        "downloads": int(m_dl.group(1)) if m_dl else 0,
        "rating": float(m_rat.group(1)) if m_rat else 0.0,
        "num_ratings": parse_count_text(m_rc.group(1)) if m_rc else 0,
        "description": desc,
        "preview_hq_mp3": derive_hq_preview(lq_url),
        "preview_lq_mp3": lq_url,
        "url": f"{FREESOUND_BASE}/s/{sid}/",
    }


def _normalize_api_sound(row: dict[str, Any]) -> dict[str, Any]:
    sid = str(row.get("id", "")).strip()
    previews = row.get("previews") or {}
    hq = str(previews.get("preview-hq-mp3") or "")
    lq = str(previews.get("preview-lq-mp3") or "")
    if not hq and lq:
        hq = derive_hq_preview(lq)
    return {
        "id": sid,
        "name": clean_single_line(str(row.get("name") or f"sound_{sid}")),
        "author": clean_single_line(str(row.get("username") or "")),
        "license": normalize_license(str(row.get("license") or "")),
        "duration": float(row.get("duration") or 0.0),
        "downloads": int(row.get("num_downloads") or 0),
        "rating": float(row.get("avg_rating") or 0.0),
        "num_ratings": int(row.get("num_ratings") or 0),
        "description": clean_single_line(str(row.get("description") or "")),
        "preview_hq_mp3": hq,
        "preview_lq_mp3": lq,
        "url": f"{FREESOUND_BASE}/s/{sid}/",
    }


def _api_search_page(query: str, lic: str, sort: str, max_dur: float | None, page: int) -> tuple[list[dict[str, Any]], bool]:
    sort_map = {
        "relevance": "score",
        "downloads": "downloads_desc",
        "rating": "rating_desc",
        "newest": "created_desc",
    }
    params: dict[str, Any] = {
        "query": query,
        "sort": sort_map.get(sort, "score"),
        "fields": API_FIELDS,
        "page_size": PAGE_SIZE,
        "page": page,
    }
    flt = _build_solr_filter(lic, max_dur)
    if flt:
        params["filter"] = flt
    url = f"{FREESOUND_API_BASE}/search/text/?{urllib.parse.urlencode(params)}"
    data = http_get_json(url, use_api_auth=True)
    results = [_normalize_api_sound(r) for r in (data.get("results") or []) if r.get("id")]
    has_next = bool(data.get("next"))
    return results, has_next


def _web_search_page(query: str, lic: str, sort: str, max_dur: float | None, page: int) -> tuple[list[dict[str, Any]], bool]:
    sort_map = {
        "relevance": "Automatic by relevance",
        "downloads": "Downloads (most first)",
        "rating": "Rating (highest first)",
        "newest": "Date added (newest first)",
    }
    params: dict[str, Any] = {"q": query, "page": page}
    if sort != "relevance":
        params["s"] = sort_map.get(sort, "Automatic by relevance")
    flt = _build_solr_filter(lic, max_dur)
    if flt:
        params["f"] = flt
    url = f"{FREESOUND_BASE}/search/?{urllib.parse.urlencode(params)}"
    page_html = http_get_text(url, use_api_auth=False)
    return parse_search_html(page_html)


def _fetch_search_page_cached(
    query: str, lic: str, sort: str, max_dur: float | None, page: int
) -> tuple[list[dict[str, Any]], bool]:
    mode = "api" if _api_key() else "web"
    key_raw = json.dumps([mode, query, lic, sort, max_dur, page], ensure_ascii=False)
    digest = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:24]
    rel = f"search/{digest}.json"
    cached = _cache_read(rel)
    if isinstance(cached, dict) and isinstance(cached.get("items"), list):
        return cached["items"], bool(cached.get("has_next"))

    if mode == "api":
        items, has_next = _api_search_page(query, lic, sort, max_dur, page)
    else:
        items, has_next = _web_search_page(query, lic, sort, max_dur, page)

    _cache_write(rel, {"items": items, "has_next": has_next})
    for it in items:
        if it.get("id"):
            _cache_write(f"sounds/fs_{it['id']}.json", it)
    return items, has_next


def search_freesound(
    query: str,
    *,
    lic: str = "cc0",
    sort: str = "relevance",
    limit: int = 8,
    pages: int = 3,
    start_page: int = 1,
    max_dur: float | None = None,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_pages = max(1, int(pages))
    first_page = max(1, int(start_page))

    for p in range(first_page, first_page + total_pages):
        page_items, has_next = _fetch_search_page_cached(query, lic, sort, max_dur, p)
        if not page_items:
            break
        for it in page_items:
            sid = str(it.get("id") or "")
            if not sid or sid in seen:
                continue
            if not license_matches_filter(str(it.get("license") or ""), lic):
                continue
            if max_dur is not None and max_dur > 0 and float(it.get("duration") or 0.0) > max_dur:
                continue
            seen.add(sid)
            collected.append(it)
        if not has_next:
            break

    if sort in ("relevance", "downloads"):
        collected.sort(key=lambda x: (-int(x.get("downloads", 0)), -int(x.get("num_ratings", 0)), -float(x.get("rating", 0.0))))
    elif sort == "rating":
        collected.sort(key=lambda x: (-float(x.get("rating", 0.0)), -int(x.get("num_ratings", 0)), -int(x.get("downloads", 0))))

    return collected[: max(1, int(limit))]


def get_sound_meta(sid: str) -> dict[str, Any]:
    rel = f"sounds/fs_{sid}.json"
    cached = _cache_read(rel)
    if (
        isinstance(cached, dict)
        and cached.get("id") == sid
        and cached.get("author")
        and cached.get("license") not in (None, "", "unknown")
        and (cached.get("preview_hq_mp3") or cached.get("preview_lq_mp3"))
    ):
        return cached

    if _api_key():
        url = f"{FREESOUND_API_BASE}/sounds/{sid}/?{urllib.parse.urlencode({'fields': API_FIELDS})}"
        data = http_get_json(url, use_api_auth=True)
        meta = _normalize_api_sound(data)
    else:
        url = f"{FREESOUND_BASE}/s/{sid}/"
        page_html = http_get_text(url, use_api_auth=False)
        meta = parse_detail_html(sid, page_html)

    _cache_write(rel, meta)
    return meta


def parse_sound_id(raw: str) -> str | None:
    s = (raw or "").strip()
    m = re.match(r"^(?:fs:)?(\d+)$", s, re.I)
    if m:
        return m.group(1)
    m = re.search(r"freesound\.org/(?:s|people/[^/]+/sounds)/(\d+)", s, re.I)
    if m:
        return m.group(1)
    return None


def download_preview(meta: dict[str, Any], dest: Path) -> int:
    candidates: list[str] = []
    for key in ("preview_hq_mp3", "preview_lq_mp3"):
        u = str(meta.get(key) or "").strip()
        if u and u not in candidates:
            candidates.append(u)
    if not candidates:
        raise SfxError(f"音效 fs:{meta['id']} 没有可用的试听音频链接，无法下载。")

    last_err: SfxError | None = None
    data: bytes | None = None
    for idx, url in enumerate(candidates):
        try:
            payload, ctype = http_get_bytes(url, use_api_auth=False, accept="audio/mpeg,audio/*;q=0.9,*/*;q=0.8")
            if "text/html" in (ctype or "").lower() or len(payload) < 128:
                raise SfxError(f"试听音频内容异常（大小 {len(payload)} 字节），下载未成功。")
            data = payload
            break
        except SfxError as exc:
            last_err = exc
            if exc.status_code == 404 and idx + 1 < len(candidates):
                continue
            raise

    if data is None:
        raise last_err or SfxError(f"下载 fs:{meta['id']} 失败。")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return len(data)


def update_credits(out_dir: Path, entry: dict[str, Any]) -> None:
    credits_path = out_dir / "credits.json"
    items: list[dict[str, Any]] = []
    if credits_path.is_file():
        try:
            loaded = json.loads(credits_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                items = [x for x in loaded if isinstance(x, dict)]
        except Exception:
            items = []

    items = [x for x in items if x.get("id") != entry["id"]]
    items.append(entry)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = credits_path.with_suffix(credits_path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(credits_path)


def cmd_freesound(args: argparse.Namespace) -> int:
    query = " ".join(args.query).strip()
    if not query:
        print("请提供英文搜索关键词，例如：sfx.py freesound \"paper slide\"", file=sys.stderr)
        return 2

    items = search_freesound(
        query,
        lic=args.license,
        sort=args.sort,
        limit=args.limit,
        pages=args.pages,
        start_page=args.page,
        max_dur=args.max_dur,
    )
    if not items:
        lic_hint = {"cc0": "仅 CC0", "by": "仅 CC BY", "any": "不限许可"}.get(args.license, args.license)
        print(
            f'没有找到符合条件的音效（关键词："{query}"，许可：{lic_hint}）。'
            "可以换更短的英文动作词，或调整 --license / --max-dur 再试。",
            file=sys.stderr,
        )
        return 2

    for it in items:
        desc = truncate_text(it.get("description", ""), 60)
        lic_tag = license_display_tag(it.get("license", ""))
        dur_s = format_duration(it.get("duration", 0.0))
        line = (
            f"fs:{it['id']}  ↓{it['downloads']}  "
            f"★{float(it.get('rating', 0.0)):.1f}({int(it.get('num_ratings', 0))})  "
            f"{lic_tag}  {dur_s}  {it['name']}"
        )
        if desc:
            line += f" — {desc}"
        print(line)
        if args.urls:
            preview = it.get("preview_hq_mp3") or it.get("preview_lq_mp3") or ""
            print(f"    preview: {preview}  page: {it['url']}")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir).resolve()
    failures = 0

    for raw_id in args.ids:
        sid = parse_sound_id(raw_id)
        if not sid:
            print(f"无法识别的音效编号：{raw_id}（请用 fs:<数字> 或纯数字编号）。", file=sys.stderr)
            failures += 1
            continue

        try:
            meta = get_sound_meta(sid)
        except SfxError as exc:
            msg = str(exc)
            if exc.status_code == 404:
                msg = f"找不到音效 fs:{sid}（Freesound 返回 404，请检查编号是否正确）。"
            print(f"获取 fs:{sid} 信息失败：{msg}", file=sys.stderr)
            failures += 1
            continue

        lic = meta.get("license") or "unknown"
        if is_nc_license(lic) and not args.allow_nc:
            print(
                f"拒绝下载 fs:{sid}（{meta['name']}）：许可是 {lic}（非商用许可，不能用于商业视频）。"
                "如果确认只用于非商业个人用途，可加 --allow-nc 强制下载。",
                file=sys.stderr,
            )
            failures += 1
            continue

        filename = f"fs_{sid}.mp3"
        dest = out_dir / filename
        try:
            size_bytes = download_preview(meta, dest)
        except SfxError as exc:
            print(f"下载 fs:{sid} 失败：{exc}", file=sys.stderr)
            failures += 1
            continue

        record = {
            "id": f"fs:{sid}",
            "name": meta["name"],
            "author": meta.get("author") or "unknown",
            "license": lic,
            "url": f"{FREESOUND_BASE}/s/{sid}/",
            "file": filename,
        }
        update_credits(out_dir, record)
        size_kb = max(1, round(size_bytes / 1024))
        print(f"已下载 fs:{sid} -> {dest} ({lic}, {size_kb} KB)")
        if lic == "CC BY":
            print(f'"{record["name"]}" by {record["author"]} (freesound.org/s/{sid}/), CC BY')
        elif needs_attribution(lic):
            print(f'"{record["name"]}" by {record["author"]} (freesound.org/s/{sid}/), {lic}')

    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sfx.py",
        description="Freesound 真录音效检索与下载工具（默认只搜 CC0，下载自动写 credits.json）。",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fs = sub.add_parser("freesound", help="在 Freesound 搜索音效")
    p_fs.add_argument("query", nargs="+", help='英文关键词，如 "paper slide"')
    p_fs.add_argument("--license", choices=("cc0", "by", "any"), default="cc0", help="许可筛选（默认 cc0）")
    p_fs.add_argument(
        "--sort",
        choices=("relevance", "downloads", "rating", "newest"),
        default="relevance",
        help="排序方式（默认 relevance：抓多页相关度再按下载量降序）",
    )
    p_fs.add_argument("-n", "--limit", type=int, default=8, help="返回条数（默认 8）")
    p_fs.add_argument("--pages", type=int, default=3, help="最多抓取页数（默认 3）")
    p_fs.add_argument("-p", "--page", type=int, default=1, help="起始页码（默认 1）")
    p_fs.add_argument("--urls", action="store_true", help="附带输出试听 MP3 链接和 Freesound 页面链接")
    p_fs.add_argument("--max-dur", type=float, default=None, help="最长时长（秒）")
    p_fs.set_defaults(func=cmd_freesound)

    p_get = sub.add_parser("get", help="下载选中音效并登记到 credits.json")
    p_get.add_argument("out_dir", help="下载输出目录")
    p_get.add_argument("ids", nargs="+", help="音效编号，如 fs:140463（也支持纯数字）")
    p_get.add_argument("--allow-nc", action="store_true", help="允许下载非商用（NC）许可的音效")
    p_get.set_defaults(func=cmd_get)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SfxError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已取消操作。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
