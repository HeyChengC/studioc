# -*- coding: utf-8 -*-
"""新闻原文截图 + 关键句的位置（画荧光笔用）。

  python snap.py <网址> --project <项目> --name <名字> [--find 关键句 关键句…] [--to 正文里的一句话] [--off 140] [--for l03] [--full] [--proxy URL] [--tz Asia/Shanghai]

做法：无头打开 → 失败页/白屏硬拦截 → 清弹窗/静态广告/侧栏热榜/分享条 → 把可见主标题（或 --to 句）滚到离顶 off 像素 → 等字体加载完 → 跨行内标签量框并校验可见性 → 裁切正文主列（默认开启，--full 关闭）→ 截图并按裁切偏移对齐坐标。
先量后截，而且都在字体加载完以后做，不然荧光笔和字会对不齐。
输出 04-assets/news/<名字>.png（2 倍像素）和 04-assets/news/news.json，并登记进 04-assets/sources.json。失败/白屏/拦截页直接返回非零退出码、删废图，绝不写入 news.json 与 sources.json。
依赖 Python 版 Playwright（pip install playwright；python -m playwright install chromium）。没装 Chromium 时改用本机的 Edge 或 Chrome。
"""
import argparse, datetime, json, os, re, sys, time
from urllib.parse import urlparse

SITES = {
    'news.cn': '新华网', 'xinhuanet.com': '新华网', 'xinhua.org': '新华网',
    'people.com.cn': '人民网', 'people.cn': '人民网', 'cctv.com': '央视网',
    'chinanews.com.cn': '中新网', 'chinanews.com': '中新网', 'gmw.cn': '光明网', 'ce.cn': '中国经济网',
    'yicai.com': '第一财经', 'jiemian.com': '界面新闻', 'ithome.com': 'IT之家', 'thepaper.cn': '澎湃新闻',
    'caixin.com': '财新', 'cnstock.com': '上海证券报', 'stcn.com': '证券时报', 'cls.cn': '财联社',
    '21jingji.com': '21世纪经济报道', 'nbd.com.cn': '每日经济新闻', 'guancha.cn': '观察者网',
    'eastmoney.com': '东方财富', '36kr.com': '36氪', 'huxiu.com': '虎嗅', 'wallstreetcn.com': '华尔街见闻',
    'sina.com.cn': '新浪', '163.com': '网易', 'qq.com': '腾讯网', 'ifeng.com': '凤凰网', 'sohu.com': '搜狐',
    'gov.cn': '中国政府网', 'pbc.gov.cn': '中国人民银行', 'csrc.gov.cn': '证监会', 'stats.gov.cn': '国家统计局',
    'mof.gov.cn': '财政部', 'ndrc.gov.cn': '国家发改委', 'cninfo.com.cn': '巨潮资讯',
}

# 公共 JS 辅助函数：找可见主标题 h1、找正文主容器、跨行内标签查文本、可见性校验
JS_HELPERS = r"""
const _isVis = el => {
  if (!el || el.nodeType !== 1) return false;
  const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0.5 && r.height > 0.5;
};

const _pickH1 = () => {
  for (const el of document.querySelectorAll('h1')) {
    if (!_isVis(el)) continue;
    const r = el.getBoundingClientRect();
    const txt = (el.innerText || '').trim();
    if (r.width > 10 && r.height > 10 && txt.length > 0) return el;
  }
  return null;
};

const _h1TextRect = h1 => {
  if (!h1) return null;
  const w = document.createTreeWalker(h1, NodeFilter.SHOW_TEXT);
  let n, x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  while ((n = w.nextNode())) {
    if (!n.textContent || !n.textContent.trim()) continue;
    const par = n.parentElement;
    if (par && !_isVis(par)) continue;
    const r = document.createRange();
    r.selectNodeContents(n);
    for (const q of r.getClientRects()) {
      if (q.width < 1 || q.height < 4) continue;
      if (q.left < x0) x0 = q.left;
      if (q.top < y0) y0 = q.top;
      if (q.right > x1) x1 = q.right;
      if (q.bottom > y1) y1 = q.bottom;
    }
  }
  if (x1 > x0 && y1 > y0) return {left: x0, top: y0, right: x1, bottom: y1, width: x1 - x0, height: y1 - y0};
  return h1.getBoundingClientRect();
};

const _findBodyContainer = () => {
  const scores = new Map();
  const addScore = (el, pts) => {
    if (!el || el === document.body || el === document.documentElement) return;
    const r = el.getBoundingClientRect();
    if (r.width < 260 || r.width > 1360 || r.height < 60) return;
    scores.set(el, (scores.get(el) || 0) + pts);
  };
  const blocks = [...document.querySelectorAll('p, li')];
  for (const b of blocks) {
    if (!_isVis(b)) continue;
    const r = b.getBoundingClientRect();
    if (r.width < 220 || r.height < 12) continue;
    const txt = (b.innerText || '').trim();
    if (txt.length < 15) continue;
    const weight = b.tagName === 'P' ? txt.length : Math.round(txt.length * 0.45);
    let cur = b.parentElement;
    for (let d = 0; d < 3 && cur && cur !== document.body; d++, cur = cur.parentElement) {
      addScore(cur, weight / (1 + d * 0.25));
    }
  }
  let best = null, bestScore = 0;
  for (const [el, sc] of scores.entries()) {
    const r = el.getBoundingClientRect();
    // 优先紧贴正文宽度的容器，避免选到包住侧边栏的大容器
    const narrowBonus = r.width <= 1050 ? 1.15 : 1.0;
    const val = sc * narrowBonus;
    if (val > bestScore) { bestScore = val; best = el; }
  }
  return best;
};

const _leafBlocks = () => {
  const BLOCK_RE = /^(P|H1|H2|H3|H4|LI|BLOCKQUOTE|DIV|TD|TH|FIGCAPTION|DD|DT)$/;
  const SKIP_PAR = /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG|TEXTAREA)$/;
  const out = [];
  for (const el of document.querySelectorAll('p,h1,h2,h3,h4,li,blockquote,div,td,th,figcaption')) {
    if (!_isVis(el)) continue;
    if (SKIP_PAR.test(el.tagName)) continue;
    if (el.tagName === 'DIV') {
      let hasChildBlock = false;
      for (const ch of el.querySelectorAll('p,h1,h2,h3,h4,li,blockquote,div,ul,ol,table,section,article')) {
        if (_isVis(ch) && (ch.innerText || '').trim().length > 0) { hasChildBlock = true; break; }
      }
      if (hasChildBlock) continue;
    } else if (el.tagName === 'LI' || el.tagName === 'BLOCKQUOTE') {
      let hasInnerP = false;
      for (const ch of el.querySelectorAll('p')) {
        if (_isVis(ch) && (ch.innerText || '').trim().length > 0) { hasInnerP = true; break; }
      }
      if (hasInnerP) continue;
    }
    const txt = (el.innerText || '').trim();
    if (txt.length > 0) out.push(el);
  }
  return out;
};

const _collectTextChars = blk => {
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG', 'TEXTAREA']);
  const w = document.createTreeWalker(blk, NodeFilter.SHOW_TEXT);
  const raw = [];
  let n;
  while ((n = w.nextNode())) {
    const s = n.textContent || '';
    if (!s) continue;
    const par = n.parentElement;
    if (!par || SKIP.has(par.tagName) || !_isVis(par)) continue;
    for (let i = 0; i < s.length; i++) raw.push({ch: s[i], node: n, off: i});
  }
  return raw;
};

const _findRangesInBlock = (blk, needle) => {
  const raw = _collectTextChars(blk);
  if (!raw.length || !needle) return [];
  const isWs = ch => /[\s\u00a0\u3000]/.test(ch);
  // 模式 1：空白折叠为单空格
  const normChars = [], normMap = [];
  let inWs = false;
  for (let i = 0; i < raw.length; i++) {
    if (isWs(raw[i].ch)) {
      if (!inWs && normChars.length) { normChars.push(' '); normMap.push([i, i]); inWs = true; }
      else if (inWs && normMap.length) { normMap[normMap.length - 1][1] = i; }
    } else {
      normChars.push(raw[i].ch);
      normMap.push([i, i]);
      inWs = false;
    }
  }
  const normStr = normChars.join('');
  const kNorm = needle.replace(/[\s\u00a0\u3000]+/g, ' ').trim();
  const spans = [];
  if (kNorm) {
    let pos = 0;
    while (true) {
      const idx = normStr.indexOf(kNorm, pos);
      if (idx < 0) break;
      const sRaw = normMap[idx][0];
      const eRaw = normMap[idx + kNorm.length - 1][1];
      spans.push([raw[sRaw], raw[eRaw]]);
      pos = idx + kNorm.length;
    }
  }
  // 模式 2：去空白 + 常见形近标点归一匹配（兜底跨行内标签间额外空格或 丨/｜/| 差异）
  if (!spans.length) {
    const fold = ch => {
      if (ch === '｜' || ch === '丨' || ch === '|') return '|';
      if (ch === '“' || ch === '”') return '"';
      if (ch === '‘' || ch === '’') return "'";
      if (ch === '—' || ch === '–' || ch === '－') return '-';
      return ch;
    };
    const kTight = [...needle.replace(/[\s\u00a0\u3000]+/g, '')].map(fold).join('');
    if (kTight.length >= 4) {
      const tightChars = [], tightMap = [];
      for (let i = 0; i < raw.length; i++) {
        if (!isWs(raw[i].ch)) { tightChars.push(fold(raw[i].ch)); tightMap.push(i); }
      }
      const tightStr = tightChars.join('');
      let pos = 0;
      while (true) {
        const idx = tightStr.indexOf(kTight, pos);
        if (idx < 0) break;
        const sRaw = tightMap[idx];
        const eRaw = tightMap[idx + kTight.length - 1];
        spans.push([raw[sRaw], raw[eRaw]]);
        pos = idx + kTight.length;
      }
    }
  }
  const ranges = [];
  for (const [st, en] of spans) {
    try {
      const r = document.createRange();
      r.setStart(st.node, st.off);
      r.setEnd(en.node, en.off + 1);
      ranges.push(r);
    } catch (e) {}
  }
  return ranges;
};

const _rectVisibleAtPoint = (blk, q) => {
  const cy = Math.min(innerHeight - 2, Math.max(1, q.top + q.height * 0.5));
  const xs = [q.left + q.width * 0.25, q.left + q.width * 0.5, q.left + q.width * 0.75]
    .map(x => Math.min(innerWidth - 2, Math.max(1, x)));
  let ok = 0;
  for (const cx of xs) {
    const topEl = document.elementFromPoint(cx, cy);
    if (!topEl) continue;
    if (topEl === blk || blk.contains(topEl) || topEl.contains(blk)) ok++;
  }
  return ok >= 1;
};

const _mergeLineRects = rects => {
  if (rects.length <= 1) return rects;
  const sorted = [...rects].sort((a, b) => (Math.abs(a[1] - b[1]) <= 6 ? a[0] - b[0] : a[1] - b[1]));
  const merged = [sorted[0].slice()];
  for (let i = 1; i < sorted.length; i++) {
    const prev = merged[merged.length - 1], cur = sorted[i];
    const sameLine = Math.abs(prev[1] - cur[1]) <= 6 && Math.abs((prev[1] + prev[3]) - (cur[1] + cur[3])) <= 8;
    const nearX = cur[0] <= prev[0] + prev[2] + 14;
    if (sameLine && nearX) {
      const x0 = Math.min(prev[0], cur[0]);
      const y0 = Math.min(prev[1], cur[1]);
      const x1 = Math.max(prev[0] + prev[2], cur[0] + cur[2]);
      const y1 = Math.max(prev[1] + prev[3], cur[1] + cur[3]);
      merged[merged.length - 1] = [x0, y0, x1 - x0, y1 - y0].map(v => Math.round(v * 10) / 10);
    } else {
      merged.push(cur.slice());
    }
  }
  return merged;
};
"""

HEALTH_CHECK = "() => {\n" + JS_HELPERS + r"""
  const h1 = _pickH1();
  const h1text = h1 ? (h1.innerText || '').trim() : '';
  const bodyText = (document.body && document.body.innerText || '').trim();
  // 检测屏幕中心与遮罩层是否出现错误/验证页（防底层 DOM 仍在、表面被白屏错误遮罩盖住）
  const overlayParts = new Set();
  for (const [px, py] of [[800, 500], [500, 400], [500, 620], [1100, 450], [800, 300]]) {
    const el = document.elementFromPoint(px, py);
    if (!el) continue;
    let cur = el;
    for (let i = 0; i < 4 && cur && cur !== document.body && cur !== document.documentElement; i++) {
      const txt = (cur.innerText || '').trim();
      if (txt.length > 0 && txt.length <= 400) { overlayParts.add(txt); break; }
      cur = cur.parentElement;
    }
  }
  for (const el of document.querySelectorAll('div,section,main')) {
    if (!_isVis(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.position !== 'fixed' && cs.position !== 'absolute') continue;
    const r = el.getBoundingClientRect();
    if (r.width * r.height >= innerWidth * innerHeight * 0.4) {
      const txt = (el.innerText || '').trim();
      if (txt.length > 0 && txt.length <= 500) overlayParts.add(txt);
    }
  }
  // 统计未被遮罩覆盖的可见正文字符数
  let articleChars = 0, viewportChars = 0;
  for (const blk of _leafBlocks()) {
    const r = blk.getBoundingClientRect();
    if (r.width < 80 || r.height < 10) continue;
    const t = (blk.innerText || '').replace(/\s+/g, '');
    if (!t) continue;
    if (r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth) {
      if (_rectVisibleAtPoint(blk, r)) {
        viewportChars += t.length;
        if (/^(P|H1|H2|H3|H4|LI|BLOCKQUOTE|DIV)$/.test(blk.tagName) && r.width >= 200) articleChars += t.length;
      }
    } else if (blk.tagName === 'P' && r.width >= 200) {
      articleChars += t.length;
    }
  }
  return {
    url: location.href,
    title: document.title || '',
    h1text,
    bodyLen: bodyText.replace(/\s+/g, '').length,
    bodyHead: bodyText.slice(0, 1500),
    overlayText: [...overlayParts].join('\n').slice(0, 1000),
    articleChars,
    viewportChars
  };
}"""

STRIP = "() => {\n" + JS_HELPERS + r"""
  const ERR_KEEP = /无法访问|网络出现异常|安全验证|滑动验证|人机验证|验证码|ERR_|Access Denied|404 Not Found/i;
  const h1 = _pickH1();
  const bodyEl = _findBodyContainer();
  const isProtected = el => {
    if (!el || el === document.body || el === document.documentElement) return true;
    if (h1 && (el === h1 || el.contains(h1) || h1.contains(el))) return true;
    if (bodyEl && (el === bodyEl || el.contains(bodyEl))) return true;
    return false;
  };
  const bodyChars = el => {
    let c = 0;
    for (const p of el.querySelectorAll('p')) c += (p.innerText || '').trim().length;
    return c;
  };
  const safeRemove = el => {
    if (!el || !el.parentNode || isProtected(el)) return;
    if (ERR_KEEP.test((el.innerText || '').slice(0, 300))) return;
    el.remove();
  };

  // 1. 悬浮条 / 固定弹窗 / 侧边浮窗
  for (const e of [...document.querySelectorAll('body *')]) {
    if (!e.isConnected || isProtected(e)) continue;
    const cs = getComputedStyle(e);
    if (cs.position === 'fixed' || cs.position === 'sticky') {
      const r = e.getBoundingClientRect();
      if (r.height > 36 || (r.width > 36 && r.height > 36)) safeRemove(e);
    }
  }

  // 2. 常见广告 / 侧栏热榜 / 分享条 / 工具栏显式选择器
  const BAD_SELS = [
    'ins.adsbygoogle', '.topAd', '.top-ad', '.top_ad', '.ad-box', '.ad_box', '.adbox',
    '.ad-wrap', '.ad_wrap', '.ad-banner', '.ad_banner', '.right-ad', '.right_ad',
    '.side-ad', '.side_ad', '.gg', '.guanggao', '.tuiguang', '.banner-ad', '.banner_ad',
    '.main-right', '.col-2', '.rm_ranking', '.rm_right', '.rm_txt_share', '.rm_txt_tool',
    '.pageShare', '.share', '.share-box', '.share-bar', '.share_box', '.bdshare', '.bshare', '.jiathis',
    '#rank', '.rank', '.tab-list', '#side_func', '.hot-list', '.hotlist', '.hot-news', '.hot_news',
    '.ranking', '.recommend', '.related-news', '.related_news', '.sidebar', '.side-bar',
    '.right-side', '.right_side', '.right-col', '.news-rank', '.top-list', '.depth-observe',
    '.font-size', '.fontsize', '.set-font', '.article-share', '.share-wrap', '.collect-btn',
    '.audio-play', '.voice-play', '.tts-btn', 'aside'
  ];
  for (const sel of BAD_SELS) {
    for (const e of [...document.querySelectorAll(sel)]) {
      if (!e.isConnected || isProtected(e)) continue;
      if (bodyChars(e) > 220) continue;
      safeRemove(e);
    }
  }

  // 3. 按 id/class 安全词边界匹配广告容器 & 外部广告 iframe
  const AD_TOK = /^(ad|ads|adv|advert|advertisement|adbox|adwrap|adbar|adslot|adunit|adbanner|topad|sidead|rightad|leftad|bottomad|bannerad|gg|guanggao|tuiguang|sponsor|promoted|adimg|adframe|adzone)$/i;
  const AD_CAMEL = /(?:^|[^a-z])(?:top|left|right|side|bottom|head|foot|banner|float|pop|news|page|main)Ad(?:s|Box|Wrap|Div|Cont|Bar|Slot|Img|Zone)?(?=$|[^a-z])|(?:^|[^a-z])ad(?:Box|Wrap|Banner|Slot|Unit|Zone|Cont|Container|Wrapper|Top|Right|Left|Side|Bar|Img|Frame|Sense|List|Block|Area)(?=$|[^a-z])/;
  for (const e of [...document.querySelectorAll('iframe, ins, div, section, a, ul')]) {
    if (!e.isConnected || isProtected(e)) continue;
    if (e.tagName === 'IFRAME') {
      if (!bodyEl || !bodyEl.contains(e)) safeRemove(e);
      continue;
    }
    const idStr = String(e.id || '');
    const clsStr = typeof e.className === 'string' ? e.className : '';
    const combo = idStr + ' ' + clsStr;
    if (!combo.trim()) continue;
    const tokens = combo.split(/[\s_-]+/).filter(Boolean);
    const hitTok = tokens.some(t => AD_TOK.test(t)) || AD_CAMEL.test(combo);
    if (hitTok && bodyChars(e) < 120) {
      safeRemove(e);
      continue;
    }
    // 分享条 / 字体调节条（高度 <= 80 且文本短）
    if (/(?:^|[\s_-])(share|fontsize|setfont|collect|favorite)(?:[\s_-]|$)/i.test(combo)) {
      const r = e.getBoundingClientRect();
      if (r.height <= 90 && (e.innerText || '').trim().length <= 45 && bodyChars(e) < 30) safeRemove(e);
    }
  }

  // 4. 带「广告」「推广」「AD」角标的模块：向上找整块广告卡片一并清除
  const BADGE_RE = /^(广告|推广|商业推广|广告推广|赞助|AD|Advertisement)$/i;
  for (const e of [...document.querySelectorAll('span, div, a, i, em, b, p, label')]) {
    if (!e.isConnected || isProtected(e)) continue;
    const txt = (e.innerText || '').trim();
    if (!txt || txt.length > 14) continue;
    const r = e.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || r.width > 160 || r.height > 60) continue;
    if (!BADGE_RE.test(txt)) continue;
    let target = e, cur = e.parentElement;
    for (let d = 0; d < 5 && cur && !isProtected(cur); d++, cur = cur.parentElement) {
      const cr = cur.getBoundingClientRect();
      if (cr.width > 1350 || cr.height > 620) break;
      if (bodyChars(cur) > 120) break;
      if ((cur.innerText || '').trim().length > 260) break;
      target = cur;
      if (cr.width >= 200 && cr.height >= 60 && cur.querySelector('img, iframe, canvas, a')) {
        // 继续看直接父节点是否仍是紧贴的同尺寸广告壳
        const p2 = cur.parentElement;
        if (!p2 || isProtected(p2) || p2.getBoundingClientRect().height > cr.height + 60) break;
      }
    }
    safeRemove(target);
  }

  // 5. 结构化右侧栏清理（位于正文主列右侧的侧栏广告/热榜/推荐）
  const br = bodyEl ? bodyEl.getBoundingClientRect() : null;
  if (br && br.width >= 420 && br.right <= 1260) {
    for (const e of [...document.querySelectorAll('div, section, aside, ul')]) {
      if (!e.isConnected || isProtected(e)) continue;
      const r = e.getBoundingClientRect();
      if (r.left >= br.right - 12 && r.width >= 100 && r.width <= 560 && r.height >= 40) {
        if (bodyChars(e) < 160) safeRemove(e);
      }
    }
  }

  // 6. 标题上方的宽幅纯图横幅广告（如银行横幅 1200x90 等）
  const hr = h1 ? h1.getBoundingClientRect() : null;
  if (hr && hr.top > 40) {
    for (const e of [...document.querySelectorAll('div, section, a, p')]) {
      if (!e.isConnected || isProtected(e)) continue;
      const r = e.getBoundingClientRect();
      if (r.bottom <= hr.top + 8 && r.width >= 550 && r.height >= 45 && r.height <= 220) {
        const aspect = r.width / Math.max(1, r.height);
        const hasMedia = !!e.querySelector('img, iframe, embed, object, canvas') || /url\(/i.test(getComputedStyle(e).backgroundImage || '');
        const txtLen = (e.innerText || '').replace(/\s+/g, '').length;
        if (hasMedia && aspect >= 4.0 && txtLen <= 20) safeRemove(e);
      }
    }
  }

  // 7. 清理正文元信息行上的小按钮（收藏/小字号/听新闻图标等，保留来源和日期）
  for (const e of [...document.querySelectorAll('button, a, span, div')]) {
    if (!e.isConnected || isProtected(e)) continue;
    const t = (e.innerText || '').trim();
    if (!/^(收藏|小字号|大字号|中字号|分享到：?|字体：?|打印|朗读|听新闻)$/.test(t)) continue;
    const r = e.getBoundingClientRect();
    if (r.width <= 140 && r.height <= 48) safeRemove(e);
  }

  document.documentElement.style.height = 'auto';
  document.documentElement.style.overflowY = 'auto';
  document.body.style.height = 'auto';
  document.body.style.maxHeight = 'none';
  document.body.style.overflowY = 'visible';
  document.body.style.filter = 'none';
}"""

SCROLL = "([o, to]) => {\n" + JS_HELPERS + r"""
  let el = _pickH1();
  let found = !to;
  if (to) {
    for (const blk of _leafBlocks()) {
      const rs = _findRangesInBlock(blk, to);
      if (rs.length) { el = blk; found = true; break; }
    }
  }
  if (!el) return {found, scrolled: false, top: null};
  const y0 = el.getBoundingClientRect().top + window.scrollY;
  window.scrollTo(0, Math.max(0, y0 - o));
  let top = el.getBoundingClientRect().top;
  if (top > window.innerHeight - 80 || top < 0) {
    el.scrollIntoView({block: 'start'});
    window.scrollBy(0, -o);
    top = el.getBoundingClientRect().top;
  }
  return {found, scrolled: true, top: Math.round(top)};
}"""

MEASURE = "([words, doCrop]) => {\n" + JS_HELPERS + r"""
  const h = _pickH1();
  const hr = h ? h.getBoundingClientRect() : null;
  const htr = _h1TextRect(h);
  const bodyEl = _findBodyContainer();
  const hits = [];
  const seen = new Set();

  if (words && words.length) {
    const blocks = _leafBlocks();
    for (const blk of blocks) {
      const br = blk.getBoundingClientRect();
      if (br.bottom <= 0 || br.top >= innerHeight || br.width <= 0 || br.height <= 0) continue;
      for (const k of words) {
        if (!k) continue;
        const ranges = _findRangesInBlock(blk, k);
        for (const r of ranges) {
          const rawRects = [];
          for (const q of r.getClientRects()) {
            if (q.width < 1 || q.height < 4) continue;
            if (q.bottom <= 0 || q.top >= innerHeight || q.right <= 0 || q.left >= innerWidth) continue;
            if (!_rectVisibleAtPoint(blk, q)) continue;
            rawRects.push([q.left, q.top, q.width, q.height].map(v => Math.round(v * 10) / 10));
          }
          if (!rawRects.length) continue;
          const rects = _mergeLineRects(rawRects);
          const sig = k + '|' + JSON.stringify(rects);
          if (seen.has(sig)) continue;
          seen.add(sig);
          hits.push({k, tag: blk.tagName, rects});
        }
      }
    }
  }

  // 计算正文主列裁切框（CSS 像素整数 [cx, cy, cw, ch]）
  let crop = null;
  if (doCrop) {
    let x0 = 1e9, x1 = -1e9;
    const addX = (l, r) => {
      const cl = Math.max(0, l), cr = Math.min(innerWidth, r);
      if (cr > cl + 10) { if (cl < x0) x0 = cl; if (cr > x1) x1 = cr; }
    };
    let addedContent = false;
    const refLeft = bodyEl ? bodyEl.getBoundingClientRect().left : (hr ? hr.left : 0);
    const refRight = bodyEl ? bodyEl.getBoundingClientRect().right : (hr ? hr.right : innerWidth);
    if (bodyEl) {
      for (const p of bodyEl.querySelectorAll('p, li, blockquote, img')) {
        if (!_isVis(p)) continue;
        const pr = p.getBoundingClientRect();
        if (pr.bottom > 0 && pr.top < innerHeight && pr.width >= 180 && pr.width <= 1200) {
          addX(pr.left, pr.right);
          addedContent = true;
        }
      }
      if (!addedContent) {
        const br = bodyEl.getBoundingClientRect();
        if (br.width >= 260 && br.width <= 1160) addX(br.left, br.right);
      }
    }
    // 同步纳入与正文列水平重叠的可见正文段落/编者按（避免 .bza 等兄弟导语块右边被裁）
    for (const p of document.querySelectorAll('p, blockquote')) {
      if (!_isVis(p)) continue;
      const pr = p.getBoundingClientRect();
      const txt = (p.innerText || '').trim();
      if (pr.bottom > 0 && pr.top < innerHeight && pr.width >= 220 && pr.width <= 1080 && txt.length >= 16) {
        if (pr.left <= refRight + 80 && pr.right >= refLeft - 80 && pr.right <= 1320) addX(pr.left, pr.right);
      }
    }
    if (htr && htr.bottom > 0 && htr.top < innerHeight && htr.width > 10) {
      addX(htr.left, htr.right);
    }
    // 包含标题附近的来源/日期元信息（如新华网左侧日期栏，不把宽导航栏纳入）
    if (hr && hr.top >= -40 && hr.top < 500 && x1 > x0) {
      for (const el of document.querySelectorAll('div, span, p, time')) {
        if (!_isVis(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.top >= hr.top - 55 && r.bottom <= hr.bottom + 85 && r.height >= 12 && r.height <= 120 && r.width <= 960) {
          const txt = (el.innerText || '').trim();
          const links = el.querySelectorAll('a').length;
          if (txt.length >= 2 && txt.length <= 100 && links <= 3 && r.left >= x0 - 180 && r.right <= x1 + 60) {
            addX(r.left, r.right);
          }
        }
      }
    }
    // 必须完整包住所有高亮命中框
    let minHitTop = 1e9, maxHitBot = -1e9;
    for (const hItem of hits) {
      for (const [rx, ry, rw, rh] of hItem.rects) {
        addX(rx, rx + rw);
        if (ry < minHitTop) minHitTop = ry;
        if (ry + rh > maxHitBot) maxHitBot = ry + rh;
      }
    }

    if (x1 > x0 + 200) {
      const padX = 48;
      let cx0 = Math.max(0, Math.floor(x0 - padX));
      let cx1 = Math.min(innerWidth, Math.ceil(x1 + padX));
      if (cx1 - cx0 < 720) {
        const mid = (cx0 + cx1) / 2;
        cx0 = Math.max(0, Math.floor(mid - 360));
        cx1 = Math.min(innerWidth, cx0 + 720);
      }
      // 上边界：保留标题上方紧邻的短面包屑/栏目名，切掉顶部站点导航与横幅
      let cy0 = 0;
      if (hr && hr.top >= 0 && hr.top < 460) {
        let topAnchor = hr.top, foundBc = false;
        for (const el of document.querySelectorAll('div, nav, p, span')) {
          if (!_isVis(el)) continue;
          const r = el.getBoundingClientRect();
          if (r.top >= Math.max(0, hr.top - 72) && r.bottom <= hr.top + 4 && r.height >= 12 && r.height <= 40 && r.width <= 600) {
            if (r.left >= cx0 - 10 && r.right <= cx1 + 10) {
              const txt = (el.innerText || '').trim();
              const links = el.querySelectorAll('a').length;
              if (txt.length >= 2 && txt.length <= 45 && links <= 4 && !/首页.*党政|要闻.*观点|登录|股票代码|学习进行时/.test(txt)) {
                if (r.top < topAnchor) { topAnchor = r.top; foundBc = true; }
              }
            }
          }
        }
        cy0 = Math.max(0, Math.floor(topAnchor - (foundBc ? 18 : 28)));
      }
      if (minHitTop < 1e8) cy0 = Math.min(cy0, Math.max(0, Math.floor(minHitTop - 24)));

      // 下边界：停在视口内最后一个完整可见文本行下方，绝不把被底边切开的半行字留在图里
      let lastCleanBot = 0, firstSlicedTop = innerHeight;
      for (const blk of _leafBlocks()) {
        const r = blk.getBoundingClientRect();
        if (r.right <= cx0 || r.left >= cx1 || r.bottom <= cy0 || r.top >= innerHeight) continue;
        if (r.bottom <= innerHeight - 6) {
          if (r.bottom > lastCleanBot) lastCleanBot = r.bottom;
        } else {
          const w = document.createTreeWalker(blk, NodeFilter.SHOW_TEXT);
          let tn;
          while ((tn = w.nextNode())) {
            if (!tn.textContent || !tn.textContent.trim()) continue;
            const rng = document.createRange();
            rng.selectNodeContents(tn);
            for (const q of rng.getClientRects()) {
              if (q.height < 8) continue;
              if (q.bottom <= innerHeight - 6) {
                if (q.bottom > lastCleanBot) lastCleanBot = q.bottom;
              } else if (q.top < innerHeight && q.top < firstSlicedTop) {
                firstSlicedTop = q.top;
              }
            }
          }
        }
      }
      let cy1 = innerHeight;
      if (lastCleanBot > cy0 + 480) {
        const maxSafe = firstSlicedTop < innerHeight ? Math.floor(firstSlicedTop - 4) : innerHeight;
        cy1 = Math.min(innerHeight, maxSafe, Math.ceil(lastCleanBot + 24));
      }
      if (maxHitBot > 0) cy1 = Math.max(cy1, Math.min(innerHeight, Math.ceil(maxHitBot + 24)));
      if (cy1 - cy0 < 520) cy1 = innerHeight;

      const cw = cx1 - cx0, ch = cy1 - cy0;
      if (cw >= 400 && ch >= 300) crop = [cx0, cy0, cw, ch];
    }
  }

  return {
    h1: hr ? [hr.left, hr.top, hr.width, hr.height].map(Math.round) : null,
    h1text: h ? (h.innerText || '').trim() : '',
    hits,
    crop
  };
}"""

HARD_ERR_RE = re.compile(
    r'无法访问此页面|无法访问此网站|此网站无法提供安全连接|未连接到互联网|该网页无法正常运作|'
    r'网络出现异常|页面加载失败|请完成安全验证|滑动验证|拖动滑块|人机验证|行为验证|'
    r'访问受限|拒绝访问|Access Denied|403 Forbidden|404 Not Found|502 Bad Gateway|'
    r'503 Service Unavailable|Just a moment|Checking your browser|\bERR_[A-Z0-9_]{3,}\b',
    re.I,
)
SOFT_ERR_RE = re.compile(
    r'验证码|安全验证|captcha|页面不存在|找不到页面|文章已删除|内容已删除|内容不存在|服务器开小差|系统繁忙|\b404\b',
    re.I,
)


def site_name(url):
    host = (urlparse(url).hostname or '').lower()
    return next((v for k, v in SITES.items() if host == k or host.endswith('.' + k)), host)


def is_domestic(url):
    host = (urlparse(url).hostname or '').lower()
    if not host:
        return True
    if host in ('localhost', '127.0.0.1') or host.endswith(('.cn', '.invalid', '.local')):
        return True
    return any(host == k or host.endswith('.' + k) for k in SITES)


def launch(pw, url='', proxy=None):
    base_kw = {'headless': True}
    if proxy:
        base_kw['proxy'] = {'server': proxy}
    elif is_domestic(url):
        base_kw['args'] = ['--no-proxy-server']
    for extra in ({}, {'channel': 'msedge'}, {'channel': 'chrome'}):
        try:
            return pw.chromium.launch(**base_kw, **extra)
        except Exception:
            continue
    sys.exit('没有可用的浏览器：python -m playwright install chromium，或者装 Edge / Chrome')


def check_page_error(health, stage=''):
    url = (health.get('url') or '').lower()
    if url.startswith(('chrome-error://', 'edge-error://', 'about:blank')):
        return '浏览器错误页或空白页（%s）' % url
    title = health.get('title') or ''
    h1text = health.get('h1text') or ''
    overlay = health.get('overlayText') or ''
    head = health.get('bodyHead') or ''
    body_len = int(health.get('bodyLen') or 0)
    art_chars = int(health.get('articleChars') or 0)
    vp_chars = int(health.get('viewportChars') or 0)

    for label, txt in (('标题', title), ('主标题', h1text), ('页面遮罩', overlay)):
        m = HARD_ERR_RE.search(txt)
        if m:
            return '%s命中失败页特征「%s」' % (label, m.group(0))
    m_soft = SOFT_ERR_RE.search(title + ' ' + h1text)
    if m_soft and art_chars < 350:
        return '标题命中错误/验证页特征「%s」' % m_soft.group(0)
    m_body = HARD_ERR_RE.search(head)
    if m_body and art_chars < 300:
        return '正文区域命中失败页特征「%s」' % m_body.group(0)
    m_bsoft = SOFT_ERR_RE.search(head[:1000])
    if m_bsoft and art_chars < 180:
        return '正文区域命中错误/验证页特征「%s」' % m_bsoft.group(0)
    if body_len < 60 and art_chars < 40:
        return '白屏或有效文本过少（可见 %d 字）' % body_len
    if stage == 'post' and vp_chars < 25 and art_chars < 50:
        return '首屏无有效可见正文（视口 %d 字）' % vp_chars
    return None


def is_blank_image(png_path):
    try:
        from PIL import Image
        im = Image.open(png_path).convert('L')
        im.thumbnail((320, 200))
        hist = im.histogram()
        total = sum(hist) or 1
        # 最多的单一亮度（含相邻 ±2 灰度）占比超过 99.4% 视为纯白/纯色废图
        peak = max(sum(hist[max(0, i - 2):min(256, i + 3)]) for i in range(256))
        return (peak / total) > 0.994
    except Exception:
        return False


def shift_info_for_crop(info, crop):
    if not crop:
        return info
    cx, cy, cw, ch = crop
    out = dict(info)
    h1 = info.get('h1')
    if h1 and len(h1) == 4:
        hx, hy, hw, hh = h1
        if hx + hw > cx and hx < cx + cw and hy + hh > cy and hy < cy + ch:
            out['h1'] = [round(hx - cx), round(hy - cy), hw, hh]
        else:
            out['h1'] = None
    new_hits = []
    for h in info.get('hits', []):
        new_rects = []
        for rx, ry, rw, rh in h.get('rects', []):
            nx, ny = round(rx - cx, 1), round(ry - cy, 1)
            if nx + rw > 0 and nx < cw and ny + rh > 0 and ny < ch:
                new_rects.append([nx, ny, rw, rh])
        if new_rects:
            new_hits.append({**h, 'rects': new_rects})
    out['hits'] = new_hits
    return out


def register(proj, item):
    d = os.path.join(proj, '04-assets')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'sources.json')
    lk = os.path.join(d, '.sources.lock')
    end = time.time() + 30
    while True:
        try:
            with open(lk, 'x', encoding='utf-8') as f:
                f.write(str(os.getpid()))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lk) > 60:
                    os.remove(lk)
                    continue
            except OSError:
                continue
            if time.time() > end:
                sys.exit('sources.json 锁等待超时：%s' % lk)
            time.sleep(0.05)
    try:
        try:
            with open(p, encoding='utf-8-sig') as f:
                S = json.load(f)
        except (OSError, ValueError):
            S = {'spec': 'studio/1', 'items': []}
        if not isinstance(S, dict):
            S = {'spec': 'studio/1', 'items': []}
        S.setdefault('spec', 'studio/1')
        S['items'] = [x for x in S.setdefault('items', []) if isinstance(x, dict) and x.get('id') != item['id']] + [item]
        tmp = '%s.%d.%x.tmp' % (p, os.getpid(), int(time.time() * 1e6))
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(S, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    finally:
        try:
            os.remove(lk)
        except OSError:
            pass


def fail_clean(png_path, msg):
    try:
        if png_path and os.path.exists(png_path):
            os.remove(png_path)
    except OSError:
        pass
    sys.exit('截图拦截（未写入 sources.json / news.json）：%s' % msg)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('url')
    ap.add_argument('--project', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--find', nargs='*', default=[])
    ap.add_argument('--to')
    ap.add_argument('--off', type=int, default=140)
    ap.add_argument('--for', dest='for_', default='')
    ap.add_argument('--crop', dest='crop', action='store_true', default=True, help='默认裁切正文主列，去掉右侧广告/热榜与顶部横幅')
    ap.add_argument('--full', '--no-crop', dest='crop', action='store_false', help='关闭正文裁切，保留 1600x1000 全视口')
    ap.add_argument('--proxy', default=None, help='可选代理地址（覆盖国内站默认直连 --no-proxy-server）')
    ap.add_argument('--tz', default='Asia/Shanghai', help='浏览器时区（默认 Asia/Shanghai，避免中文新闻相对时间偏移）')
    a = ap.parse_args()

    from playwright.sync_api import sync_playwright
    proj = os.path.abspath(a.project)
    out_dir = os.path.join(proj, '04-assets', 'news')
    os.makedirs(out_dir, exist_ok=True)
    name = re.sub(r'[\\/:*?"<>|\s]+', '_', a.name)
    png = os.path.join(out_dir, name + '.png')

    err_reason = None
    info = None
    sc = None
    title = ''
    crop = None

    with sync_playwright() as pw:
        b = launch(pw, url=a.url, proxy=a.proxy)
        try:
            ctx = b.new_context(
                viewport={'width': 1600, 'height': 1000},
                device_scale_factor=2,
                locale='zh-CN',
                timezone_id=a.tz or 'Asia/Shanghai',
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
            )
            p = ctx.new_page()
            try:
                resp = p.goto(a.url, wait_until='domcontentloaded', timeout=45000)
            except Exception as e:
                err_reason = '页面打开失败：%s' % str(e).splitlines()[0][:160]
                resp = None

            if not err_reason and resp is not None and resp.status >= 400:
                err_reason = 'HTTP %d（%s）' % (resp.status, a.url)

            if not err_reason:
                p.wait_for_timeout(3500)
                pre_health = p.evaluate(HEALTH_CHECK)
                err_reason = check_page_error(pre_health, stage='pre')

            if not err_reason:
                for _ in range(3):
                    try:
                        p.evaluate(STRIP)
                    except Exception:
                        pass
                    p.wait_for_timeout(500)
                sc = p.evaluate(SCROLL, [a.off, a.to])
                p.evaluate('() => document.fonts.ready')
                p.wait_for_timeout(1000)
                try:
                    p.evaluate(STRIP)
                except Exception:
                    pass
                post_health = p.evaluate(HEALTH_CHECK)
                err_reason = check_page_error(post_health, stage='post')

            if not err_reason:
                info = p.evaluate(MEASURE, [a.find, a.crop])
                crop = info.get('crop') if a.crop else None
                if crop:
                    cx, cy, cw, ch = crop
                    p.screenshot(path=png, clip={'x': cx, 'y': cy, 'width': cw, 'height': ch})
                else:
                    p.screenshot(path=png)
                title = p.title()
        finally:
            b.close()

    if err_reason:
        fail_clean(png, err_reason)
    if not os.path.exists(png) or os.path.getsize(png) < 4096 or is_blank_image(png):
        fail_clean(png, '生成截图为空白或纯色废图')

    aligned = shift_info_for_crop(info, crop)
    vp = [crop[2], crop[3]] if crop else [1600, 1000]
    meta_p = os.path.join(out_dir, 'news.json')
    if os.path.exists(meta_p):
        try:
            with open(meta_p, encoding='utf-8-sig') as f:
                meta = json.load(f)
        except (OSError, ValueError):
            meta = {'spec': 'studio/1'}
    else:
        meta = {'spec': 'studio/1'}
    if not isinstance(meta, dict):
        meta = {'spec': 'studio/1'}
    meta.setdefault('spec', 'studio/1')
    meta[name] = {
        'file': '04-assets/news/%s.png' % name,
        'url': a.url,
        'title': title,
        'scale': 2,
        'viewport': vp,
        'cssW': vp[0],
        'full_viewport': [1600, 1000],
        'crop': crop,
        'h1': aligned.get('h1'),
        'h1text': aligned.get('h1text', ''),
        'hits': aligned.get('hits', []),
    }
    tmp_m = '%s.%d.%x.tmp' % (meta_p, os.getpid(), int(time.time() * 1e6))
    with open(tmp_m, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp_m, meta_p)

    register(proj, {
        'id': name,
        'file': '04-assets/news/%s.png' % name,
        'kind': 'image',
        'for': [x for x in a.for_.split(',') if x],
        'src_url': a.url,
        'license': 'unknown',
        'author': site_name(a.url),
        'note': '新闻原文截图《%s》，%s 截取' % ((aligned.get('h1text') or title)[:40], datetime.date.today().isoformat()),
    })

    missing = [k for k in a.find if k not in {h['k'] for h in aligned['hits']}]
    to_note = '；页面里没找到定位句 --to' if (a.to and not (sc or {}).get('found')) else ''
    crop_note = '｜裁切 %dx%d' % (vp[0], vp[1]) if crop else '｜全视口 1600x1000'
    print('%s｜%s%s｜关键句命中 %d 处%s%s' % (
        name, (aligned.get('h1text') or title)[:60], crop_note,
        len(aligned['hits']), '；这屏里没找到：' + '、'.join(missing) if missing else '', to_note,
    ))
    print('截图 04-assets/news/%s.png，框坐标在 news.json（CSS 像素，cssW=%d，图是 2 倍像素）；已登记进 sources.json' % (name, vp[0]))


if __name__ == '__main__':
    main()
