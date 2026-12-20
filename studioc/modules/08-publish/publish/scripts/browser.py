# -*- coding: utf-8 -*-
"""Studio C 专用浏览器：找本机的 Chrome 或 Edge，用专用的用户目录启动（开着窗口），再从调试端口连上去。

登录状态只存在这个目录里，不进项目文件夹，也不进仓库。目录按下面的顺序定：
  环境变量 STUDIOC_BROWSER_DIR/<账号>（兼容旧变量 STUDIO_BROWSER_DIR）
  Windows：%LOCALAPPDATA%/studioc/browser/<账号>（若已有旧目录 studio/browser 则继续沿用）
  macOS：~/Library/Application Support/studioc/browser/<账号>
  Linux：~/.local/share/studioc/browser/<账号>
浏览器路径可以用环境变量 STUDIOC_BROWSER（兼容 STUDIO_BROWSER）指定。
专用窗口默认跟随系统网络。如需直连，设 STUDIOC_BROWSER_PROXY=none（兼容 STUDIO_BROWSER_PROXY），也可以写成代理地址（http://127.0.0.1:端口）。调试端口用 0（系统随机分配，只在本机），端口号由浏览器写进目录里的 DevToolsActivePort。
"""
import os, shutil, subprocess, sys, time, urllib.request


def profile_dir(account='default'):
    if not account or account in ('.', '..') or any(ch in account for ch in '/\\:'):
        raise ValueError('账号请使用独立的目录名')
    base = os.environ.get('STUDIOC_BROWSER_DIR') or os.environ.get('STUDIO_BROWSER_DIR')
    if not base:
        if os.name == 'nt':
            root = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
            old, new = os.path.join(root, 'studio', 'browser'), os.path.join(root, 'studioc', 'browser')
        elif sys.platform == 'darwin':
            old = os.path.expanduser('~/Library/Application Support/studio/browser')
            new = os.path.expanduser('~/Library/Application Support/studioc/browser')
        else:
            old = os.path.expanduser('~/.local/share/studio/browser')
            new = os.path.expanduser('~/.local/share/studioc/browser')
        base = old if os.path.isdir(os.path.join(old, account)) and not os.path.isdir(os.path.join(new, account)) else new
    d = os.path.abspath(os.path.join(base, account))
    os.makedirs(d, exist_ok=True)
    return d


def find_browser():
    cands = [os.environ.get('STUDIOC_BROWSER') or os.environ.get('STUDIO_BROWSER')]
    if os.name == 'nt':
        for root in (os.environ.get('PROGRAMFILES'), os.environ.get('PROGRAMFILES(X86)'), os.environ.get('LOCALAPPDATA')):
            if root:
                cands += [os.path.join(root, 'Google', 'Chrome', 'Application', 'chrome.exe'),
                          os.path.join(root, 'Microsoft', 'Edge', 'Application', 'msedge.exe')]
    elif sys.platform == 'darwin':
        cands += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
    else:
        cands += [shutil.which(x) for x in ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'chromium', 'chromium-browser')]
    for c in cands:
        if c and os.path.exists(c):
            return c
    sys.exit('没找到 Chrome 或 Edge：装一个，或者用环境变量 STUDIOC_BROWSER 指定浏览器路径')


def _port(d):
    try:
        port = int(open(os.path.join(d, 'DevToolsActivePort'), encoding='utf-8').read().split()[0])
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:%d/json/version' % port, timeout=2).read()
        return port
    except Exception:
        return None


def ensure(account='default', url='about:blank', proxy=None):
    """返回 (调试端口, 用户目录, 是不是新开的)。专用窗口已经开着就接着用，没开就启动一个。
    proxy：none 直连，system 走系统代理，或者代理地址；不写就读 STUDIOC_BROWSER_PROXY（兼容 STUDIO_BROWSER_PROXY），默认 system。"""
    d = profile_dir(account)
    port = _port(d)
    if port:
        return port, d, False
    try:
        os.remove(os.path.join(d, 'DevToolsActivePort'))
    except OSError:
        pass
    kw = {'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}
    if os.name == 'nt':
        kw['creationflags'] = 0x00000008 | 0x00000200   # 和这个脚本脱钩：脚本结束，窗口留着
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 4                               # SW_SHOWNOACTIVATE：窗口开出来，但不抢用户手上的焦点
        kw['startupinfo'] = si
    else:
        kw['start_new_session'] = True
    args = [find_browser(), '--user-data-dir=' + d, '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check',
            '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
            '--disable-background-timer-throttling']     # 窗口在后面、被挡住时页面照常跑，不用切到前台
    proxy = proxy or os.environ.get('STUDIOC_BROWSER_PROXY') or os.environ.get('STUDIO_BROWSER_PROXY') or 'system'
    if proxy == 'none':
        args.append('--no-proxy-server')
    elif proxy != 'system':
        args.append('--proxy-server=' + proxy)
    subprocess.Popen(args + [url], **kw)
    for _ in range(60):
        time.sleep(0.5)
        port = _port(d)
        if port:
            return port, d, True
    sys.exit('浏览器开了但连不上：先关掉这个专用窗口再试（目录 %s）' % d)
