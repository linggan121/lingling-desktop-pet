# -*- coding: utf-8 -*-
"""让它真的能执行命令——但只执行"说得出理由"的命令。

三条底线：
1. **白名单**：只放行常见开发/查询命令，其它一律拒绝并说明原因；
2. **不许串命令**：`&&` `||` `|` `>` `<` `;` 这类连接符直接拒绝（避免一条命令干十件事）；
3. **危险词硬拦**：删盘、关机、改注册表、清空目录之类，不管在不在白名单里都拦。

用法：
    from . import shell_skill
    handled, reply = shell_skill.handle(text)
"""
from __future__ import annotations

import os
import shlex
import subprocess
import time

# 允许执行的可执行文件（只认第一个词）
ALLOW = {
    'python', 'python3', 'py', 'node', 'npm', 'npx', 'pnpm', 'yarn',
    'git', 'pip', 'pip3',
    'dir', 'type', 'where', 'findstr', 'more',
    'tasklist', 'ipconfig', 'ping', 'nslookup', 'netstat', 'systeminfo',
    'ffmpeg', 'ffprobe', 'curl', 'certutil',
    'powershell',
}

# 绝对不许出现的东西
BLOCK_WORDS = (
    'rmdir', 'rd ', 'del ', 'erase', 'format', 'diskpart', 'shutdown', 'restart',
    'reg add', 'reg delete', 'sc delete', 'net user', 'net localgroup',
    'takeown', 'icacls', 'cipher', 'vssadmin', 'bcdedit', 'mklink /d',
    'taskkill', 'wmic', 'rm -rf', 'sudo', 'chmod 777',
    'curl -o', 'certutil -urlcache',  # 常见下载落地手法
)

SHELL_META = ('&&', '||', '|', '>', '<', ';', '`', '$(')

TIMEOUT = 60
MAX_OUT = 3000

_PENDING = {'cmd': None, 'at': 0}


def _first_word(cmd):
    try:
        parts = shlex.split(cmd, posix=False)
    except Exception:
        parts = cmd.split()
    return (parts[0].lower() if parts else ''), parts


def check(cmd):
    """返回 (ok, reason)。"""
    cmd = (cmd or '').strip()
    if not cmd:
        return False, '命令是空的'
    low = cmd.lower()
    for meta in SHELL_META:
        if meta in low:
            return False, '不许用 %s 把多条命令串起来，一次只说一条' % meta
    for w in BLOCK_WORDS:
        if w in low:
            return False, '这条命令里有我拦下的危险操作（%s），我不执行' % w.strip()
    first, parts = _first_word(cmd)
    if first not in ALLOW:
        return False, '「%s」不在我的白名单里，改天你确认了我再加' % first
    return True, ''


def run(cmd):
    ok, why = check(cmd)
    if not ok:
        return '不执行：' + why
    t0 = time.time()
    try:
        proc = subprocess.run(
            cmd, shell=True, capture_output=True, timeout=TIMEOUT,
            cwd=os.path.expanduser('~'))
        out = (proc.stdout or b'').decode('utf-8', 'replace')
        err = (proc.stderr or b'').decode('utf-8', 'replace')
        cost = time.time() - t0
        body = (out + ('\n' + err if err.strip() else '')).strip()
        if len(body) > MAX_OUT:
            body = body[:MAX_OUT] + '\n…（输出太长，截断）'
        head = '执行完（%.1fs，退出码 %d）' % (cost, proc.returncode)
        return head + ('\n' + body if body else '\n（没有输出）')
    except subprocess.TimeoutExpired:
        return '超时了（超过 %d 秒），已经把它停掉' % TIMEOUT
    except Exception as e:
        return '执行失败：%s' % e


def is_readonly(cmd):
    first, _ = _first_word(cmd)
    return first in {'dir', 'type', 'where', 'findstr', 'more', 'tasklist',
                     'ipconfig', 'ping', 'nslookup', 'netstat', 'systeminfo'}


def handle(text):
    """返回 (handled, reply)。exec 前缀或"执行/运行/跑"触发。"""
    t = (text or '').strip()

    if _PENDING['cmd'] and t in ('确认', '执行', '跑吧', '可以', 'ok', 'yes'):
        cmd = _PENDING['cmd']
        _PENDING['cmd'] = None
        return True, run(cmd)
    if _PENDING['cmd'] and t in ('算了', '取消', '不用了', 'no'):
        _PENDING['cmd'] = None
        return True, '好，不执行了。'

    # 明确前缀：exec 命令 / !命令
    body = ''
    if t.lower().startswith('exec '):
        body = t[5:].strip()
    elif t.startswith('!'):
        body = t[1:].strip()
    else:
        for kw in ('执行命令', '执行一下', '运行命令', '跑一下', '执行'):
            if t.startswith(kw):
                body = t[len(kw):].strip(' ：:')
                break
    if not body:
        return False, ''

    ok, why = check(body)
    if not ok:
        return True, '不执行：' + why
    if is_readonly(body):
        return True, run(body)
    _PENDING['cmd'] = body
    return True, '要执行「%s」吗？这条会改动系统，回「确认」我就跑' % body
