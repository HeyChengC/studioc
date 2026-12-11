# -*- coding: utf-8 -*-
"""写 01-topic/topic.md（spec 格式），可选在账号的选题记录里记一行。

  python topic.py <项目> --title 题目 --one 一句话 --who 给谁看 [--why 为什么现在] [--ref 参考] [--log 账号] [--force]

选题记录放 <projects_root>/_profiles/<账号>/used-topics.md（projects_root 读 studioc/config.json，没有就用项目的上一级目录），
属于用户自己，不进 studioc 仓库。
"""
import argparse, datetime, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..', '..', '..'))


def one_line(s):
    return ' '.join(str(s or '').split())


def projects_root(proj):
    try:
        with open(os.path.join(ROOT, 'config.json'), encoding='utf-8-sig') as f:
            pr = (json.load(f) or {}).get('projects_root')
        if isinstance(pr, str) and pr.strip():
            return os.path.abspath(os.path.expanduser(pr.strip()))
    except (OSError, ValueError, AttributeError):
        pass
    return os.path.dirname(os.path.abspath(proj))


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='写 01-topic/topic.md')
    ap.add_argument('proj')
    ap.add_argument('--title', required=True)
    ap.add_argument('--one', required=True, help='这条片让观众记住什么')
    ap.add_argument('--who', required=True, help='目标观众')
    ap.add_argument('--why', default='无', help='热点、时间点；没有写"无"')
    ap.add_argument('--ref', default='无', help='00-input/ref/ 里哪条，或链接')
    ap.add_argument('--log', help='账号名：在该账号的 used-topics.md 记一行')
    ap.add_argument('--force', action='store_true', help='topic.md 已存在时覆盖')
    a = ap.parse_args()
    proj = os.path.abspath(a.proj)
    if not os.path.isdir(proj):
        sys.exit('项目文件夹不存在：%s' % proj)
    d = os.path.join(proj, '01-topic')
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'topic.md')
    if os.path.exists(p) and not a.force:
        sys.exit('01-topic/topic.md 已经有了；要改就加 --force')
    title = one_line(a.title)
    if not title:
        sys.exit('--title 不能是空的')
    body = '# %s\n- 一句话：%s\n- 给谁看：%s\n- 为什么现在：%s\n- 参考：%s\n' % (
        title, one_line(a.one), one_line(a.who), one_line(a.why) or '无', one_line(a.ref) or '无')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    print('写好了 01-topic/topic.md：%s' % title)
    if a.log:
        acct = one_line(a.log).replace('/', '_').replace('\\', '_')
        lp = os.path.join(projects_root(proj), '_profiles', acct, 'used-topics.md')
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        new = not os.path.exists(lp)
        with open(lp, 'a', encoding='utf-8') as f:
            if new:
                f.write('# 选题记录（%s）\n\n| 日期 | 题目 | 状态 |\n|---|---|---|\n' % acct)
            f.write('| %s | %s | 选定 |\n' % (datetime.date.today().isoformat(), title.replace('|', '｜')))
        print('选题记录已追加：%s' % lp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
