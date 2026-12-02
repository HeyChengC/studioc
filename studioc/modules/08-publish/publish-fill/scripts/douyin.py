# -*- coding: utf-8 -*-
"""抖音创作者中心发布页：传视频、填标题和简介、加话题、设封面、勾 AI 声明，核对后截图。不点发布。

页面结构参考了 social-auto-upload（MIT，见 NOTICE.md）。抖音改版后选择器会失效：失效的项记进待办，留给用户自己填，不硬点。
"""
import re, time

HOST = 'douyin.com'
UPLOAD = 'https://creator.douyin.com/creator-micro/content/upload'
AI_TEXT = '内容由AI生成'


def native_click(page, loc):
    """抖音的部分自定义组件不认 Playwright 的 click，改用鼠标点它的中心"""
    try:
        loc.scroll_into_view_if_needed(timeout=5000)
        box = loc.bounding_box()
        if box:
            page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            return
    except Exception:
        pass
    loc.click(timeout=8000, force=True)


def visible(page, *texts):
    for t in texts:
        try:
            loc = page.get_by_text(t).first
            if loc.count() and loc.is_visible():
                return t
        except Exception:
            pass
    return None


def logged_in(page):
    return 'creator-micro' in page.url and not visible(page, '扫码登录', '手机号登录')


def blocked(page):
    return visible(page, '身份验证', '安全验证', '短信验证', '请输入验证码', '拖动滑块')


def wait_login(page, seconds, log):
    if logged_in(page):
        return True
    log('抖音还没登录：请在打开的浏览器窗口里扫码登录（最多等 %d 秒）' % seconds)
    end = time.time() + seconds
    while time.time() < end:
        page.wait_for_timeout(3000)
        if logged_in(page):
            if 'content/upload' not in page.url:
                page.goto(UPLOAD, wait_until='domcontentloaded', timeout=90000)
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
            area.hover(force=True)
            page.wait_for_timeout(600)
        except Exception:
            pass
        trig = None
        for txt in ('编辑封面', '选择封面', '设置封面'):
            t = page.get_by_text(txt, exact=True).first
            if t.count() and t.is_visible():
                trig = t
                break
        native_click(page, trig or area)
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
            modal.get_by_text(tab, exact=True).first.click(timeout=3000)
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
            btn.click(timeout=4000)
        except Exception:
            native_click(page, btn)
        page.wait_for_timeout(1500)
        for c in ('确定', '确认', '仍然完成', '继续'):
            cb = page.locator('.semi-modal-content').get_by_role('button', name=c, exact=True).first
            if cb.count() and cb.is_visible():
                native_click(page, cb)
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
    try:
        entry.click(timeout=6000)
    except Exception:
        native_click(page, entry)
    page.wait_for_timeout(1200)
    dlg = page.locator('.semi-modal-content').filter(has_text='请选择声明类型').first
    if not dlg.count():
        return False
    opt = dlg.locator('label.semi-radio').filter(has_text=AI_TEXT).first
    if not opt.count():
        return False
    try:
        opt.click(timeout=6000)
    except Exception:
        native_click(page, opt)
    ok = dlg.get_by_role('button', name='确定').first
    try:
        ok.click(timeout=6000)
    except Exception:
        native_click(page, ok)
    page.wait_for_timeout(1000)
    return True


def fill(page, job, wait_seconds, log):
    """返回 (状态, 待办)。状态：filled / need_login / need_verify / error"""
    todo = []
    page.goto(UPLOAD, wait_until='domcontentloaded', timeout=90000)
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
    ed.click()
    page.keyboard.press('Control+KeyA')
    page.keyboard.press('Delete')
    if job['desc']:
        page.keyboard.type(job['desc'])
    for tag in job['tags']:
        page.keyboard.type(' #' + tag)
        page.wait_for_timeout(600)
        page.keyboard.press('Space')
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
    if job['desc'] and job['desc'][:12] not in got:
        todo.append('简介没填全，核对一下')
    miss = [t for t in job['tags'] if t not in got]
    if miss:
        todo.append('这些话题没加上：' + '、'.join(miss))
    return 'filled', todo
