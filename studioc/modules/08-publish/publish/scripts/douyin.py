# -*- coding: utf-8 -*-
"""抖音创作者中心发布页：传视频、填标题和简介、加话题、设封面、勾 AI 声明，核对后截图。不点发布。

页面结构参考了 social-auto-upload（MIT，见 NOTICE.md）。点击改用页面内 js_click()、简介用逐行 insert_text()，
标签页在后台或被遮挡也能稳定填写不抢焦点。抖音改版后选择器会失效：失效的项记进待办，留给用户自己填，不硬点。
"""
import re, time

HOST = 'douyin.com'
UPLOAD = 'https://creator.douyin.com/creator-micro/content/upload'
AI_TEXT = '内容由AI生成'


def js_click(loc, timeout=8000):
    loc.wait_for(state='attached', timeout=timeout)
    loc.evaluate("e => typeof e.click === 'function' ? e.click() : "
                 "e.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, view: window}))")


def visible(page, *texts):
    for t in texts:
        try:
            loc = page.get_by_text(t)
            for i in range(min(loc.count(), 10)):
                if loc.nth(i).is_visible():
                    return t
        except Exception:
            pass
    return None


def logged_in(page):
    return 'creator-micro' in page.url and not visible(page, '扫码登录', '手机号登录')


def blocked(page):
    return visible(page, '身份验证', '安全验证', '短信验证', '请输入验证码', '拖动滑块')


def goto_clean(page):
    """离开未保存的发布页可能弹 beforeunload，先清回调并只接这一次导航弹窗"""
    try:
        page.evaluate('() => { window.onbeforeunload = null; }')
    except Exception:
        pass

    def on_dialog(dl):
        try:
            dl.accept()
        except Exception:
            pass

    page.on('dialog', on_dialog)
    try:
        page.goto(UPLOAD, wait_until='domcontentloaded', timeout=90000)
    finally:
        try:
            page.remove_listener('dialog', on_dialog)
        except Exception:
            pass


def wait_login(page, seconds, log):
    if logged_in(page):
        return True
    log('抖音还没登录：请在打开的浏览器窗口里扫码登录（最多等 %d 秒）' % seconds)
    end = time.time() + seconds
    while time.time() < end:
        page.wait_for_timeout(3000)
        if logged_in(page):
            if 'content/upload' not in page.url:
                goto_clean(page)
                page.wait_for_timeout(2500)
            return True
    return False


def set_cover(page, portrait, landscape):
    page.evaluate("() => document.querySelectorAll('.shepherd-element,.shepherd-modal-overlay-container').forEach(e => e.remove())")
    area = page.locator('[class*="cover-"]').filter(has=page.locator('img')).first
    modal = page.locator('div.dy-creator-content-modal').first
    opened = False
    for _ in range(4):
        try:
            area.evaluate("e => ['mouseenter','mouseover'].forEach(t => e.dispatchEvent(new MouseEvent(t, {bubbles: true})))")
            page.wait_for_timeout(500)
        except Exception:
            pass
        trig = None
        for txt in ('编辑封面', '选择封面', '设置封面'):
            t = page.get_by_text(txt, exact=True).first
            if t.count() and t.is_visible():
                trig = t
                break
        js_click(trig or area)
        try:
            modal.wait_for(state='visible', timeout=5000)
            opened = True
            break
        except Exception:
            continue
    if not opened:
        return False
    for tab, img in (('设置竖封面', portrait), ('设置横封面', landscape)):
        if not img:
            continue
        try:
            js_click(modal.get_by_text(tab, exact=True).first, timeout=3000)
        except Exception:
            pass
        up = modal.locator('.semi-upload:has(.semi-upload-drag-area-main-text) input.semi-upload-hidden-input').first
        if not up.count():
            up = modal.locator('input.semi-upload-hidden-input').last
        up.set_input_files(img)
        page.wait_for_timeout(2500)
    btn = modal.get_by_role('button', name='完成', exact=True).first
    for _ in range(30):
        if btn.count() and 'semi-button-disabled' not in (btn.get_attribute('class') or ''):
            break
        page.wait_for_timeout(500)
    for _ in range(3):
        try:
            js_click(btn, timeout=5000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
        for c in ('确定', '确认', '仍然完成', '继续'):
            cb = page.locator('.semi-modal-content').get_by_role('button', name=c, exact=True).first
            if cb.count() and cb.is_visible():
                js_click(cb, timeout=5000)
                page.wait_for_timeout(1200)
                break
        if not modal.count() or not modal.is_visible():
            return True
    page.keyboard.press('Escape')
    return False


def declare_ai(page):
    entry = None
    for et in ('请选择自主声明', '请选择声明类型', '添加自主声明', '自主声明', '作品声明'):
        c = page.get_by_text(et).first
        if c.count() and c.is_visible():
            entry = c
            break
    if entry is None:
        return False
    js_click(entry, timeout=6000)
    page.wait_for_timeout(1200)
    dlg = page.locator('.semi-modal-content').filter(has_text='请选择声明类型').first
    if not dlg.count():
        return False
    opt = dlg.locator('label.semi-radio').filter(has_text=AI_TEXT).first
    if not opt.count():
        return False
    js_click(opt, timeout=6000)
    ok = dlg.get_by_role('button', name='确定').first
    js_click(ok, timeout=6000)
    page.wait_for_timeout(1000)
    return True


def check_desc(job, got, head_n=12):
    """回读校验：既核对简介开头，也核对末尾 x_credit 署名及末尾片段未被平台截断"""
    todo = []
    flat = lambda s: ''.join(str(s or '').split())
    desc = job.get('desc') or ''
    f_desc, f_got = flat(desc), flat(got)
    if f_desc and f_desc[:head_n] not in f_got:
        todo.append('简介没填全，核对一下')
    credits = list(job.get('desc_credits') or [])
    xc = job.get('x_credit')
    if isinstance(xc, str) and xc.strip():
        credits.append(xc.strip())
    elif isinstance(xc, list):
        credits.extend(str(c).strip() for c in xc if str(c).strip())
    credit_warned = False
    for c in dict.fromkeys(credits):
        fc = flat(c)
        if not fc:
            continue
        k = min(20, len(fc))
        if fc[:k] not in f_got or fc[-k:] not in f_got:
            todo.append('末尾署名可能被平台截断，核对并补全：%s' % c.replace('\n', ' ')[:80])
            credit_warned = True
    if not credit_warned and len(f_desc) > head_n:
        k = min(20, len(f_desc))
        if f_desc[-k:] not in f_got:
            todo.append('简介末尾内容（含署名）可能被平台截断，核对一下')
    return todo


def fill(page, job, wait_seconds, log):
    """返回 (状态, 待办)。状态：filled / need_login / need_verify / error"""
    todo = []
    goto_clean(page)
    page.wait_for_timeout(2500)
    if not wait_login(page, wait_seconds, log):
        return 'need_login', ['在专用浏览器窗口里扫码登录抖音创作者中心，登好后重跑']
    if blocked(page):
        return 'need_verify', ['抖音要你验证身份（%s）：在窗口里自己完成，再重跑' % blocked(page)]
    up = page.locator("input.upload-btn-input, div[class^='container'] input[accept]").first
    up.wait_for(state='attached', timeout=60000)
    up.set_input_files(job['video'])
    log('视频开始上传')
    page.wait_for_url(re.compile(r'content/(publish|post/video)'), timeout=180000)
    title = page.locator('input[placeholder*="填写作品标题"]').first
    title.wait_for(state='visible', timeout=120000)
    title.fill(job['title'])
    ed = page.locator('div.zone-container[contenteditable="true"]').first
    ed.wait_for(state='visible', timeout=120000)
    ed.evaluate('e => e.focus()')
    page.keyboard.press('Control+KeyA')
    page.keyboard.press('Delete')
    if job['desc']:
        for i, line in enumerate(job['desc'].split('\n')):
            if i:
                page.keyboard.press('Enter')
            if line:
                page.keyboard.insert_text(line)
        page.wait_for_timeout(500)
    for tag in job['tags']:
        page.keyboard.type(' #' + tag)
        page.wait_for_timeout(600)
        page.keyboard.press('Space')
        page.wait_for_timeout(400)
    page.keyboard.press('Escape')
    end = time.time() + 900
    while time.time() < end:
        if page.locator('[class^="long-card"] div:has-text("重新上传")').count():
            break
        if page.locator('div.progress-div > div:has-text("上传失败")').count():
            return 'error', ['视频上传失败：在页面上点重新上传，或者换个网络再跑']
        if blocked(page):
            return 'need_verify', ['抖音要你验证身份（%s）：在窗口里自己完成，再重跑' % blocked(page)]
        page.wait_for_timeout(2000)
    else:
        todo.append('15 分钟内没传完：看一下页面上的上传进度')
    log('视频传完了')
    if job['cover_portrait'] or job['cover_landscape']:
        try:
            if not set_cover(page, job['cover_portrait'], job['cover_landscape']):
                todo.append('封面没设上：在页面上点封面，传 %s' % (job['cover_portrait'] or job['cover_landscape']))
        except Exception as e:
            todo.append('封面没设上（%s）：在页面上自己选' % str(e).splitlines()[0][:60])
    if job['ai']:
        try:
            ok = declare_ai(page)
        except Exception:
            ok = False
        if not ok or not visible(page, AI_TEXT):
            todo.append('AI 声明没勾上：在「自主声明」里选「%s」' % AI_TEXT)
    if title.input_value().strip() != job['title']:
        todo.append('标题和要填的不一样，核对一下')
    got = ed.inner_text()
    todo.extend(check_desc(job, got, 12))
    miss = [t for t in job['tags'] if t not in got]
    if miss:
        todo.append('这些话题没加上：' + '、'.join(miss))
    return 'filled', todo
