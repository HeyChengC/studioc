# -*- coding: utf-8 -*-
"""B站创作中心投稿页：传视频、填标题和简介、换标签、选创作声明、选分区、传封面，核对后截图。不点投稿，不存草稿。

页面是 Vue 写的，没有 shadow DOM。点击都用页面里的 click()，标签页在后台、窗口被挡住也能填，不用切到前台。
B站改版后选择器会失效：失效的项记进待办，留给用户自己填，不硬点。
"""
import re, time
from urllib.parse import urlsplit

HOST = 'bilibili.com'
UPLOAD = 'https://member.bilibili.com/platform/upload/video/frame'
AI_TEXT = '含AI生成内容'
REPOST = '内容为转载'
TAG_MAX = 10


def js_click(loc, timeout=8000):
    loc.wait_for(state='attached', timeout=timeout)
    loc.evaluate("e => typeof e.click === 'function' ? e.click() : "      # svg 图标没有 click()
                 "e.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, view: window}))")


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
    if urlsplit(page.url).hostname != 'member.bilibili.com':
        return False
    if visible(page, '扫码登录', '手机号登录', '请使用微信扫描二维码'):
        return False
    return bool(page.locator('.bcc-upload-wrapper input[type=file], #tag-container, .cover-editor').count()) or bool(visible(page, '作品管理', '投稿管理', '发表动态', '创作首页'))


def blocked(page):
    return visible(page, '安全验证', '请完成验证', '短信验证', '请输入验证码', '实名认证', '绑定手机')


def wait_login(page, seconds, log):
    end = time.monotonic() + seconds
    prompted = False
    while True:
        if blocked(page):
            return False
        if logged_in(page):
            if 'upload/video' not in page.url:
                page.goto(UPLOAD, wait_until='domcontentloaded', timeout=90000)
                page.wait_for_timeout(2500)
            return True
        needs_login = 'login' in urlsplit(page.url).path or visible(page, '扫码登录', '手机号登录', '请使用微信扫描二维码', '登录后')
        if needs_login and not prompted:
            log('B站还没登录：请在专用浏览器窗口里扫码登录（最多等 %d 秒）' % seconds)
            prompted = True
        if time.monotonic() >= end:
            if not needs_login:
                raise RuntimeError('投稿页未加载完成，暂时无法判断登录状态')
            return False
        page.wait_for_timeout(1500)


def pick_statement(page, text):
    """创作声明是单选下拉：内容无需标注 / 含AI生成内容 / 含虚构演绎内容 / 内容含营销信息 / 个人观点，仅供参考 / 内容为转载"""
    sel = page.locator('.creation-statement-container .bcc-select').first
    inp = sel.locator('input.bcc-select-input-inner').first
    js_click(inp)
    page.wait_for_timeout(800)
    opt = sel.locator('li.bcc-option').filter(has_text=text).first
    if not opt.count():
        return None
    js_click(opt)
    page.wait_for_timeout(1000)
    lst = sel.locator('.bcc-select-list-wrap').first
    if lst.count() and lst.is_visible():           # 下拉没收起来会挡住下面的分区
        js_click(page.locator('.creation-statement-container h3.section-title-content-main').first)
        page.wait_for_timeout(500)
    return inp.input_value()


def set_tags(page, tags):
    box = page.locator('#tag-container').first
    items = box.locator('.label-item-v2-container')
    for _ in range(20):                             # 先清掉 B站自动推荐的标签
        if not items.count():
            break
        js_click(items.first.locator('.close').first)
        page.wait_for_timeout(400)
    inp = box.locator('input.input-val').first
    for t in tags[:TAG_MAX]:
        inp.fill(t)
        inp.press('Enter')
        page.wait_for_timeout(700)
        added = [value.strip().casefold() for value in items.locator('.label-item-v2-content').all_inner_texts()]
        if t.casefold() not in added:
            inp.fill('')
            suggestion = box.get_by_text(re.compile('^' + re.escape(t) + '$', re.I)).filter(visible=True)
            if suggestion.count() == 1:
                suggestion.click(timeout=3000)
                page.wait_for_timeout(400)
    return [x.strip() for x in items.locator('.label-item-v2-content').all_inner_texts()]


def set_cover(page, images):
    """关闭同步，分别为首页推荐和个人空间上传独立构图。"""
    empty = page.locator('.cover .cover-empty').first
    if empty.is_visible():
        js_click(empty)
    else:
        page.locator('.cover .cover-main').first.hover(timeout=8000)
        page.get_by_text('封面设置', exact=True).filter(visible=True).click(timeout=8000)
    dlg = page.locator('.cover-editor:visible').first
    dlg.wait_for(state='visible', timeout=10000)
    sync = dlg.locator('input[type=checkbox]')
    if sync.count() > 1:
        sync = dlg.locator('label').filter(has_text='同步').locator('input[type=checkbox]')
    if sync.count() and sync.is_checked():
        js_click(sync)
        if sync.is_checked():
            raise RuntimeError('双比例同步仍然开启')
    for ratio, image in images.items():
        panel = dlg.locator('.cover-editor-panel-canvas > div').filter(has_text=ratio)
        js_click(panel.locator('.cover-editor-panel-canvas-title .text').first)
        page.wait_for_timeout(600)
        if 'inactive' in (panel.get_attribute('class') or '').split():
            raise RuntimeError('没有切换到 ' + ratio)
        upload = dlg.locator('.cover-upload input[type=file]').first
        upload.set_input_files(image)
        page.wait_for_timeout(3500)
        if visible(dlg, '上传失败', '图片不符合'):
            raise RuntimeError(ratio + ' 上传失败')
    dlg.locator('.cover-editor-button .submit').filter(has_text='完成').click(timeout=15000)
    dlg.wait_for(state='hidden', timeout=15000)
    return page.locator('.cover .cover-main .cover-img').count() > 0


def check_desc(job, got, head_n=40):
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
    page.goto(UPLOAD, wait_until='domcontentloaded', timeout=90000)   # 每次从空的投稿页开始
    page.wait_for_timeout(3000)
    if not wait_login(page, wait_seconds, log):
        if blocked(page):
            return 'need_verify', ['请在专用窗口完成平台验证，再恢复投稿']
        return 'need_login', ['在专用浏览器窗口里扫码登录 B站创作中心，登好后重跑']
    if blocked(page):
        return 'need_verify', ['B站要你验证（%s）：在窗口里自己完成，再重跑' % blocked(page)]
    note = page.locator('.videoup-notification-dialog').first
    if note.count() and note.is_visible():          # "上传完成时通知你"的弹窗，关掉
        js_click(note.locator('.bcc-dialog__close').first)
    up = page.locator('.bcc-upload-wrapper input[type=file]').first
    up.wait_for(state='attached', timeout=60000)
    up.set_input_files(job['video'])
    log('视频开始上传')
    title = page.locator('.video-title input.input-val').first
    title.wait_for(state='visible', timeout=120000)

    title.fill(job['title'])
    if job.get('source'):
        got = pick_statement(page, REPOST)
        src = page.locator('.statement-source input, input[placeholder*="转载视频请注明来源"]').first
        if got == REPOST and src.count():
            src.fill(job['source'])
        else:
            todo.append('创作声明没选上「%s」：自己选，再填转载来源' % REPOST)
        if job['ai']:
            todo.append('B站的创作声明只能选一项，已选转载；用了 AI 的，在简介里说明')
    elif job['ai']:
        if pick_statement(page, AI_TEXT) != AI_TEXT:
            todo.append('创作声明没选上：在「创作声明」里选「%s」' % AI_TEXT)
    else:
        todo.append('创作声明是必填项：自己选一项（没有 AI、转载、营销内容的，选「内容无需标注」）')

    got_tags = set_tags(page, job['tags'])
    if len(job['tags']) > TAG_MAX:
        todo.append('B站最多 %d 个标签，后面 %d 个没加' % (TAG_MAX, len(job['tags']) - TAG_MAX))
    accepted = {tag.casefold() for tag in got_tags}
    miss = [t for t in job['tags'][:TAG_MAX] if t.casefold() not in accepted]
    if miss:
        todo.append('这些标签没加上：' + '、'.join(miss))

    ed = page.locator('.desc-container .ql-editor').first
    if job['desc']:
        ed.evaluate('e => e.focus()')
        page.keyboard.press('Control+KeyA')
        page.keyboard.press('Delete')
        for i, line in enumerate(job['desc'].split('\n')):
            if i:
                page.keyboard.press('Enter')
            if line:
                page.keyboard.insert_text(line)
        page.wait_for_timeout(800)

    zone = page.locator('.video-human-type .select-controller').first
    if job.get('zone'):
        js_click(zone)
        page.wait_for_timeout(800)
        item = page.locator('.video-human-type .drop-list-v2-item[title="%s"]' % job['zone']).first
        if item.count():
            js_click(item)
            page.wait_for_timeout(800)
        if zone.inner_text().strip() != job['zone']:
            todo.append('分区没选上「%s」：自己选' % job['zone'])
    elif zone.count():
        todo.append('分区是 B站自动选的「%s」，核对一下（想固定分区，在 06 的 per_platform.bilibili 写 zone）' % zone.inner_text().strip())

    end = time.time() + 900
    while time.time() < end:
        if page.locator('.task-status-success').count():
            break
        if visible(page, '上传失败'):
            return 'error', ['视频上传失败：在页面上重新上传，或者换个网络再跑']
        if blocked(page):
            return 'need_verify', ['B站要你验证（%s）：在窗口里自己完成，再重跑' % blocked(page)]
        page.wait_for_timeout(2000)
    else:
        return 'error', ['15 分钟内未确认上传完成，请在原页面检查进度']
    log('视频传完了')

    images = job.get('covers') or {}
    if not images and (job.get('cover_landscape') or job.get('cover_portrait')):
        images = {'4:3': job.get('cover_landscape') or job['cover_portrait']}
        todo.append('旧稿只有单张封面，请核对首页裁切')
    for ratio in ('4:3', '16:9'):
        if ratio not in images:
            todo.append('请补 B 站 ' + ratio + ' 封面')
    if images:
        try:
            if not set_cover(page, images):
                todo.append('请在原页面核对两张 B 站封面')
        except Exception as e:
            todo.append('封面未确认（%s），请检查首页和个人空间' % str(e).splitlines()[0][:60])

    if title.input_value().strip() != job['title']:
        todo.append('标题和要填的不一样，核对一下')
    todo.extend(check_desc(job, ed.inner_text(), 40))
    return 'filled', todo
