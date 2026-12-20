"""X 专用窗口预填。看到附件和可用的发帖按钮才报告完成。"""
import re
import time
from urllib.parse import urlsplit

UPLOAD = 'https://x.com/compose/post'
EDITOR = '[data-testid="tweetTextarea_0"][contenteditable="true"], [data-testid="tweetTextarea_0"] [contenteditable="true"]'


def logged_in(page):
    return urlsplit(page.url).hostname == 'x.com' and page.locator(
        '[data-testid="SideNav_AccountSwitcher_Button"]:visible, [data-testid="AppTabBar_Profile_Link"]:visible, '
        '[data-testid="tweetTextarea_0"]:visible').count() > 0


def blocked(page):
    return page.get_by_text(re.compile('验证你的身份|安全验证|验证码|Verify your identity|Authentication code')).first.is_visible()


def fill(page, job, wait_seconds, log):
    page.goto(UPLOAD, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(2500)
    end = time.monotonic() + wait_seconds
    prompted = False
    while not logged_in(page):
        if blocked(page):
            return 'need_verify', ['请在专用窗口完成 X 身份验证']
        if not prompted and page.get_by_text(re.compile('使用手机继续|电子邮箱或用户名|登录 X|Sign in|Log in')).first.is_visible():
            log('请在专用窗口登录 X')
            prompted = True
        if time.monotonic() >= end:
            if prompted:
                return 'need_login', ['在专用窗口完成 X 登录后继续']
            return 'error', ['X 页面加载异常，未确认登录状态']
        page.wait_for_timeout(1000)
    if not urlsplit(page.url).path.startswith('/compose/'):
        page.goto(UPLOAD, wait_until='domcontentloaded', timeout=60000)
    dialog = page.locator('[role="dialog"]').filter(has=page.locator(EDITOR)).last
    dialog.wait_for(state='visible', timeout=20000)
    editor = dialog.locator(EDITOR).first
    attachments = dialog.locator('[data-testid="attachments"]:visible, video:visible')
    if editor.inner_text().strip() or attachments.count():
        return 'error', ['X 已有草稿，请在专用窗口核对后继续']
    editor.click()
    page.keyboard.insert_text(job['desc'])
    page.wait_for_timeout(400)
    if ' '.join(editor.inner_text().split()) != ' '.join(job['desc'].split()):
        return 'error', ['X 正文回读与定稿不符，请核对']
    dialog.locator('input[type=file][data-testid="fileInput"]').first.set_input_files(job['video'])
    log('视频开始上传')
    submit = dialog.locator('[data-testid="tweetButton"]').first
    end = time.monotonic() + 900
    ready_since = None
    while time.monotonic() < end:
        if blocked(page):
            return 'need_verify', ['请在专用窗口完成 X 验证']
        if page.get_by_text(re.compile('上传失败|处理失败|failed to upload|could not be processed', re.I)).first.is_visible():
            return 'error', ['X 视频上传或处理失败，请在原页面检查']
        if (attachments.first.is_visible() and submit.is_visible() and submit.is_enabled()
                and not dialog.locator('[role="progressbar"]:visible').count()
                and not dialog.get_by_text(re.compile('正在上传|正在处理|Uploading|Processing', re.I)).first.is_visible()):
            if ready_since is None:
                ready_since = time.monotonic()
            elif time.monotonic() - ready_since >= 3:
                return 'filled', ['请预览视频并核对正文，再自行发帖']
        else:
            ready_since = None
        page.wait_for_timeout(1500)
    return 'error', ['X 视频处理超时，请在原页面核对上传状态']
