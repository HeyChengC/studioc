# -*- coding: utf-8 -*-
"""微信视频号助手发表页：传视频、填描述和话题、填短标题、选视频标注、换封面，核对后截图。不点发表，不存草稿。

发表页是无界（wujie-app）微前端，表单在 open shadow DOM 里，Playwright 选择器会自动穿透。
点击都用页面里的 click()，标签页在后台、窗口被挡住也能填，不用切到前台。
视频号改版后选择器会失效：失效的项记进待办，留给用户自己填，不硬点。
"""
import time
from urllib.parse import urlsplit

HOST = 'channels.weixin.qq.com'
UPLOAD = 'https://channels.weixin.qq.com/platform/post/create'
AI_TEXT = '含AI生成内容'


def js_click(loc, timeout=8000):
    loc.wait_for(state='attached', timeout=timeout)
    loc.evaluate("e => typeof e.click === 'function' ? e.click() : "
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
    if urlsplit(page.url).hostname != 'channels.weixin.qq.com':
        return False
    if visible(page, '扫码登录', '手机号登录', '请使用微信扫描二维码'):
        return False
    return bool(page.locator('input[type=file][accept*="video"], div.input-editor[contenteditable]').count()) or bool(visible(page, '作品管理', '投稿管理', '发表动态', '创作首页'))


def blocked(page):
    return visible(page, '安全验证', '实名验证', '管理员微信扫码', '短信验证', '请输入验证码', '身份验证')


def goto_clean(page):
    """离开未保存的发表页会弹 beforeunload，这里只接这一次导航弹窗"""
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
    end = time.monotonic() + seconds
    prompted = False
    while True:
        if blocked(page):
            return False
        if logged_in(page):
            if 'post/create' not in page.url:
                goto_clean(page)
                page.wait_for_timeout(3000)
            return True
        needs_login = 'login' in urlsplit(page.url).path or visible(page, '扫码登录', '手机号登录', '请使用微信扫描二维码', '登录后')
        if needs_login and not prompted:
            log('视频号还没登录：请在专用浏览器窗口里用微信扫码登录（最多等 %d 秒）' % seconds)
            prompted = True
        if time.monotonic() >= end:
            if not needs_login:
                raise RuntimeError('投稿页未加载完成，暂时无法判断登录状态')
            return False
        page.wait_for_timeout(1500)


def pick_mark(page, text):
    """视频标注下拉：无需标注 / 含AI生成内容 / 内容为虚构剧情，仅供娱乐 / 个人观点，仅供参考 / 内容包含营销广告 / 内容为自行拍摄 / 内容为转载"""
    box = page.locator('div.post-with-mark-tag .mark-tag-select').first
    if not box.count():
        return None
    js_click(box.locator('.select-display').first)
    page.wait_for_timeout(700)
    opt = box.locator('.mark-tag-option').filter(has=page.locator('.option-main', has_text=text)).first
    if not opt.count():
        return None
    js_click(opt)
    page.wait_for_timeout(800)
    return box.locator('.select-display').first.inner_text().strip()


def _img_src(wrap_loc):
    img = wrap_loc.locator('img:not(.blur-img):not(.blur-img-bottom)').first
    if not img.count():
        return ''
    try:
        return img.get_attribute('src') or ''
    except Exception:
        return ''


def _upload_in_cover_dialog(page, img):
    dlg = page.locator('.edit-cover-dialog .weui-desktop-dialog__wrp').first
    dlg.wait_for(state='visible', timeout=10000)
    up = page.locator('.edit-cover-dialog .single-cover-uploader-wrap input[type="file"]').first
    up.wait_for(state='attached', timeout=10000)
    up.evaluate("e => { e.value = '' }")
    up.set_input_files(img)
    end = time.time() + 18
    fin = page.locator('.edit-cover-dialog .single-cover-uploader-wrap .finish-wrap img').first
    while time.time() < end:
        crop = page.locator('.weui-desktop-dialog__wrp').filter(has_text='裁剪封面图').first
        if crop.count() and crop.is_visible():
            ok = crop.locator('button', has_text='确定').first
            if ok.count():
                js_click(ok)
                page.wait_for_timeout(800)
        if fin.count():
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(1200)
    js_click(page.locator('.edit-cover-dialog .cover-set-footer button', has_text='确认').first)
    for _ in range(40):
        page.wait_for_timeout(500)
        if not dlg.is_visible():
            break
    page.wait_for_timeout(1200)
    return not dlg.is_visible()


def set_covers(page, portrait, landscape):
    """竖屏片只有 3:4 个人主页和分享卡片一个封面位；横屏片有 3:4 个人主页卡片和 4:3 分享卡片两个封面位。"""
    notes = []
    v_wrap = page.locator('.cover-preview-wrap .vertical-img-wrap').first
    h_wrap = page.locator('.cover-preview-wrap .horizon-img-wrap').first
    has_v = v_wrap.count() > 0
    has_h = h_wrap.count() > 0 and h_wrap.is_visible()

    if has_v:
        v_img = portrait or landscape
        if v_img:
            src0 = _img_src(v_wrap)
            js_click(v_wrap)
            closed = _upload_in_cover_dialog(page, v_img)
            src1 = _img_src(v_wrap)
            if not closed or not src1 or src1 == src0:
                notes.append('3:4 封面没设上：在页面上点封面，传 %s' % v_img)
            elif not portrait:
                notes.append('个人主页 3:4 封面只有横图，传上去会被裁：看一眼封面')
        else:
            notes.append('没有封面图：视频号会用视频里的一帧，自己换一张')

    if has_h:
        h_img = landscape or portrait
        if h_img:
            src0 = _img_src(h_wrap)
            js_click(h_wrap)
            page.wait_for_timeout(800)
            pop = page.locator('.ant-popover .img-recommend-wrap').first
            if pop.count() and pop.is_visible():
                js_click(pop.locator('button', has_text='直接编辑').first)
            closed = _upload_in_cover_dialog(page, h_img)
            src1 = _img_src(h_wrap)
            if not closed or not src1 or src1 == src0:
                notes.append('4:3 分享卡片封面没设上：在页面上点分享卡片，传 %s' % h_img)
            elif not landscape:
                notes.append('分享卡片 4:3 封面只有竖图，传上去会被裁：看一眼封面')
    return notes


def check_desc(job, got, head_n=30):
    """回读校验：既核对描述开头，也核对末尾 x_credit 署名及末尾片段未被平台截断"""
    todo = []
    flat = lambda s: ''.join(str(s or '').split())
    desc = job.get('desc') or ''
    f_desc, f_got = flat(desc), flat(got)
    if f_desc and f_desc[:head_n] not in f_got:
        todo.append('描述没填全，核对一下')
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
            todo.append('描述末尾内容（含署名）可能被平台截断，核对一下')
    return todo


def fill(page, job, wait_seconds, log):
    """返回 (状态, 待办)。状态：filled / need_login / need_verify / error"""
    todo = []
    goto_clean(page)
    page.wait_for_timeout(3000)
    if not wait_login(page, wait_seconds, log):
        if blocked(page):
            return 'need_verify', ['请在专用窗口完成平台验证，再恢复投稿']
        return 'need_login', ['在专用浏览器窗口里用微信扫码登录视频号助手，登好后重跑']
    if blocked(page):
        return 'need_verify', ['视频号要你验证（%s）：在窗口里自己完成，再重跑' % blocked(page)]

    up = page.locator('input[type="file"][accept*="video"]').first
    up.wait_for(state='attached', timeout=60000)
    up.set_input_files(job['video'])
    log('视频开始上传')

    ed = page.locator('div.input-editor[contenteditable]').first
    ed.wait_for(state='visible', timeout=60000)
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

    short_title = (job.get('short_title') or job['title'] or '').strip()
    short_inp = page.locator('input[placeholder*="短标题"]').first
    if short_inp.count() and short_title:
        short_inp.fill(short_title)
        short_inp.evaluate('e => e.blur()')
        page.wait_for_timeout(700)
        err_loc = page.locator('.post-short-title-wrap .error-title').first
        err = err_loc.inner_text().strip() if err_loc.count() and err_loc.is_visible() else ''
        if err:
            todo.append('短标题未通过视频号校验（%s）：在页面上改，或回 06 在 per_platform.channels.short_title 里改' % err)
        elif short_inp.input_value().strip() != short_title:
            todo.append('短标题和要填的不一样，核对一下')

    if job['ai']:
        if pick_mark(page, AI_TEXT) != AI_TEXT:
            todo.append('AI 声明没选上：在「视频标注」里选「%s」' % AI_TEXT)
    elif job.get('mark'):
        if pick_mark(page, job['mark']) != job['mark']:
            todo.append('视频标注没选上「%s」：自己选' % job['mark'])

    end = time.time() + 900
    pub_btn = page.locator('div.form-btns button', has_text='发表').first
    while time.time() < end:
        cls = pub_btn.get_attribute('class') if pub_btn.count() else 'disabled'
        ready = 'disabled' not in (cls or 'disabled') and page.locator('.cover-preview-wrap img').count() > 0
        if ready and not visible(page, '取消上传', '正在处理文件'):
            break
        if visible(page, '上传失败', '转码失败', '处理失败'):
            return 'error', ['视频上传失败：在页面上重新上传，或者换个网络再跑']
        if blocked(page):
            return 'need_verify', ['视频号要你验证（%s）：在窗口里自己完成，再重跑' % blocked(page)]
        page.wait_for_timeout(2000)
    else:
        return 'error', ['15 分钟内未确认上传完成，请在原页面检查进度']
    log('视频传完了')

    if job['cover_portrait'] or job['cover_landscape']:
        try:
            todo.extend(set_covers(page, job['cover_portrait'], job['cover_landscape']))
        except Exception as e:
            todo.append('封面没设上（%s）：在页面上自己传' % str(e).splitlines()[0][:60])
    else:
        todo.append('没有封面图：视频号会用视频里的一帧，自己换一张')

    got = ed.inner_text()
    todo.extend(check_desc(job, got, 30))
    topics = [x.strip().lstrip('#') for x in ed.locator('span.hl.topic').all_inner_texts()]
    miss = [t for t in job['tags'] if t not in topics and ('#' + t) not in got]
    if miss:
        todo.append('这些话题没加上：' + '、'.join(miss))
    return 'filled', todo
