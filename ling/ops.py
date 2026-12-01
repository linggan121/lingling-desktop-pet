# -*- coding: utf-8 -*-
"""文件操作技能：让灵灵真的能看目录、搜文件、读文本、复制/移动/改名、删进回收站。

设计原则（和 persona 里的助理规矩一致）：
1. **只在允许的根目录里动**：用户目录、桌面、文档、下载，以及配置里加的根；
2. **破坏性操作必须确认**：删除/覆盖/批量改名，先回一句"要我删 X 吗"，等下一句"确认"；
3. **删除不是真删**：移到 data/trash/<时间戳>/，随时能捞回来；
4. **不编结果**：出错就把错误原文回给用户。

用法（在 pet.py 里）：
    from . import ops
    handled, reply, links = ops.handle(text)
"""
from __future__ import annotations

import io
import os
import shutil
import time

from . import paths

# 允许操作的根目录（小写比较）
def allowed_roots():
    home = os.path.expanduser('~')
    roots = [
        home,
        os.path.join(home, 'Desktop'),
        os.path.join(home, 'Documents'),
        os.path.join(home, 'Downloads'),
    ]  # 额外可写的根目录写在 data/ops-roots.json 里
    try:
        extra = paths.read_json(paths.data_path('ops-roots.json'), [])
        if isinstance(extra, list):
            roots.extend([str(x) for x in extra if x])
    except Exception:
        pass
    seen, out = set(), []
    for r in roots:
        r = os.path.normpath(r)
        k = r.lower()
        if k not in seen and os.path.isdir(r):
            seen.add(k)
            out.append(r)
    return out


def _under_allowed(path):
    p = os.path.normpath(os.path.abspath(path))
    low = p.lower()
    for root in allowed_roots():
        r = os.path.normpath(root).lower()
        if low == r or low.startswith(r + os.sep):
            return True
    return False


def _human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return ('%.0f%s' % (n, unit)) if unit == 'B' else ('%.1f%s' % (n, unit))
        n /= 1024.0
    return str(n)


# 待确认的破坏性操作（同一时间只挂一个，够用）
_PENDING = {'action': None, 'at': 0}

# 目录别名
_ALIAS = {
    '桌面': ['Desktop'],
    '下载': ['Downloads'],
    '文档': ['Documents'],
    '图片': ['Pictures'],
    '视频': ['Videos'],
}


def _resolve(path_text):
    """把「桌面/下载/文档」或相对路径变成绝对路径。"""
    t = (path_text or '').strip().strip('"\'')
    home = os.path.expanduser('~')
    for alias, names in _ALIAS.items():
        if t == alias or t.startswith(alias + os.sep) or t.startswith(alias + '/'):
            base = os.path.join(home, names[0])
            rest = t[len(alias):].lstrip('\\/')
            return os.path.join(base, rest) if rest else base
    if not t or t in ('.', './'):
        return home
    p = os.path.expanduser(t)
    if os.path.isabs(p):
        return os.path.normpath(p)
    # 相对路径先按桌面找，再按家目录
    cand = os.path.join(home, 'Desktop', p)
    if os.path.exists(cand):
        return os.path.normpath(cand)
    return os.path.normpath(os.path.join(home, p))


def list_dir(path, limit=20, dirs_only=False, files_only=False):
    if not os.path.isdir(path):
        return None, '这个位置不存在：%s' % path
    if not _under_allowed(path):
        return None, '这个位置不在我能动的范围内：%s' % path
    try:
        items = []
        with os.scandir(path) as it:
            for e in it:
                try:
                    is_dir = e.is_dir()
                    size = 0 if is_dir else e.stat().st_size
                except Exception:
                    is_dir, size = False, 0
                items.append((e.name, is_dir, size))
        items.sort(key=lambda x: (not x[1], x[0].lower()))
        dirs = [x for x in items if x[1]]
        files = [x for x in items if not x[1]]
        lines = ['%s 里有 %d 个文件夹、%d 个文件' % (os.path.basename(path) or path, len(dirs), len(files))]
        # 窄聊天框：名字截断、大小右对齐、文件夹和文件分开列
        def short(name, n=22):
            name = str(name)
            if len(name) <= n:
                return name
            head = max(6, n - 9)
            tail = 8
            return name[:head] + '…' + name[-tail:]

        show_dirs = [] if files_only else dirs[:8]
        show_files = [] if dirs_only else files[:8]
        for name, _is, _sz in show_dirs:
            lines.append('  [夹] ' + short(name, 24))
        for name, _is, size in show_files:
            lines.append('  ' + short(name, 24).ljust(26) + _human(size).rjust(8))
        rest = len(dirs) + len(files) - len(show_dirs) - len(show_files)
        if rest > 0:
            lines.append('  …还有 %d 项（说「只看文件夹」或「搜 关键词」能缩小范围）' % rest)
        return '\n'.join(lines), None
    except Exception as e:
        return None, '列目录失败：%s' % e


def search_files(root, keyword, limit=20):
    root = _resolve(root)
    if not os.path.isdir(root):
        return None, '这个位置不存在：%s' % root
    if not _under_allowed(root):
        return None, '这个位置不在我能动的范围内：%s' % root
    kw = (keyword or '').lower()
    hits = []
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith('.')]
            for f in filenames:
                if kw and kw not in f.lower():
                    continue
                p = os.path.join(dirpath, f)
                try:
                    hits.append((p, os.path.getsize(p)))
                except Exception:
                    pass
                if len(hits) >= limit:
                    raise StopIteration
    except StopIteration:
        pass
    except Exception as e:
        return None, '搜索出错：%s' % e
    if not hits:
        return '没找到名字里带「%s」的文件（范围：%s）' % (keyword, root), None
    lines = ['在 %s 找到 %d 个：' % (root, len(hits))]
    for p, size in hits:
        lines.append('  %s  %s' % (os.path.basename(p), _human(size)))
    return '\n'.join(lines), None


def read_text(path, max_chars=2000):
    path = _resolve(path)
    if not os.path.isfile(path):
        return None, '找不到这个文件：%s' % path
    if not _under_allowed(path):
        return None, '这个位置不在我能动的范围内：%s' % path
    if os.path.getsize(path) > 8 * 1024 * 1024:
        return None, '文件太大了（超过 8MB），先别整份读'
    for enc in ('utf-8', 'gbk', 'utf-16'):
        try:
            with io.open(path, 'r', encoding=enc) as f:
                data = f.read(max_chars + 1)
            cut = '' if len(data) <= max_chars else '\n…（后面还有，先读这么多）'
            return data[:max_chars] + cut, None
        except UnicodeDecodeError:
            continue
        except Exception as e:
            return None, '读文件失败：%s' % e
    return None, '这个文件不是文本（试过 utf-8/gbk/utf-16）'


def _trash_path():
    d = paths.data_path(os.path.join('trash', time.strftime('%Y%m%d-%H%M%S')))
    os.makedirs(d, exist_ok=True)
    return d


def do_delete(path):
    path = _resolve(path)
    if not os.path.exists(path):
        return '这个东西不存在：%s' % path
    if not _under_allowed(path):
        return '这个位置不在我能动的范围内'
    try:
        dst = os.path.join(_trash_path(), os.path.basename(path.rstrip('\\/')))
        shutil.move(path, dst)
        return '已移到回收站：%s\n（想找回就说「恢复 %s」）' % (os.path.basename(path), os.path.basename(path))
    except Exception as e:
        return '删除失败：%s' % e


def do_copy(src, dst):
    src, dst = _resolve(src), _resolve(dst)
    if not os.path.exists(src):
        return '源文件不存在：%s' % src
    if not (_under_allowed(src) and _under_allowed(dst)):
        return '路径超出我能动的范围'
    try:
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            os.makedirs(os.path.dirname(dst), exist_ok=True) if os.path.dirname(dst) else None
            shutil.copy2(src, dst)
        return '已复制到：%s' % dst
    except Exception as e:
        return '复制失败：%s' % e


def do_move(src, dst):
    src, dst = _resolve(src), _resolve(dst)
    if not os.path.exists(src):
        return '源文件不存在：%s' % src
    if not (_under_allowed(src) and _under_allowed(dst)):
        return '路径超出我能动的范围'
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True) if os.path.dirname(dst) else None
        shutil.move(src, dst)
        return '已移动到：%s' % dst
    except Exception as e:
        return '移动失败：%s' % e


def disk_info():
    try:
        import shutil as _sh
        total, used, free = _sh.disk_usage(os.path.expanduser('~'))
        return 'C 盘：总共 %s，已用 %s，剩 %s' % (_human(total), _human(used), _human(free))
    except Exception as e:
        return '查磁盘失败：%s' % e


# ── 自然语言入口 ──

def handle(text):
    """返回 (handled, reply, links)。handled=False 表示这不是文件操作，交给模型。"""
    t = (text or '').strip()
    if not t:
        return False, '', []

    # 确认/取消
    if _PENDING['action'] and t in ('确认', '可以', '删吧', '好的', 'yes', 'ok', '嗯'):
        act = _PENDING['action']
        _PENDING['action'] = None
        if act[0] == 'delete':
            return True, do_delete(act[1]), []
        if act[0] == 'move':
            return True, do_move(act[1], act[2]), []
        if act[0] == 'copy':
            return True, do_copy(act[1], act[2]), []
    if _PENDING['action'] and t in ('不用了', '算了', '取消', 'no'):
        _PENDING['action'] = None
        return True, '好，那我不动它。', []

    # 看目录
    m = __import__('re').search(r'(?:看看|列出|列一下|有什么|看看有什么)\s*(.{0,24}?)(?:里|文件夹|目录|有什么|吧|$)', t)
    if m and ('看看' in t or '列出' in t or '有什么' in t):
        target = m.group(1).strip() or '桌面'
        if '磁盘' in t or '空间' in t:
            return True, disk_info(), []
        p = _resolve(target)
        if not os.path.isdir(p):
            p = _resolve('桌面')
        _dirs_only = ('只看文件夹' in t or '只看目录' in t)
        reply, err = list_dir(p, dirs_only=_dirs_only,
                               files_only=('只看文件' in t and not _dirs_only))
        return True, reply or err, []

    # 搜文件
    m = __import__('re').search(r'(?:搜|找|查找|搜索)(?:一下|找)?\s*(?:名字里带|叫|带)?\s*「?([^」\s，,。]{1,20})」?', t)
    if m:
        kw = m.group(1)
        root = '桌面'
        for alias in _ALIAS:
            if alias in t:
                root = alias
        reply, err = search_files(root, kw)
        return True, reply or err, []

    # 读文件
    m = __import__('re').search(r'(?:读|打开|看一下|看看)\s*(?:一下)?\s*([^\s，,。]{2,80}\.(?:txt|md|json|log|csv|py|js|mjs|html|yml|yaml|ini))', t, __import__('re').I)
    if m:
        reply, err = read_text(m.group(1))
        return True, reply or err, []

    # 删
    m = __import__('re').search(r'(?:删掉|删除|删了|清掉)\s*([^\s，,。]{2,80})', t)
    if m:
        p = _resolve(m.group(1))
        if not os.path.exists(p):
            return True, '没找到这个：%s' % m.group(1), []
        _PENDING['action'] = ('delete', p)
        return True, '要删「%s」吗？确认一下（回「确认」我就移到回收站，能找回）' % os.path.basename(p), []

    # 复制/移动
    m = __import__('re').search(r'(复制|拷贝|移动|搬)\s*([^\s，,。]{2,80})\s*(?:到|去)\s*([^\s，,。]{2,80})', t)
    if m:
        verb, src, dst = m.group(1), m.group(2), m.group(3)
        kind = 'copy' if verb in ('复制', '拷贝') else 'move'
        _PENDING['action'] = (kind, _resolve(src), _resolve(dst))
        return True, '把「%s」%s到「%s」？确认一下就动手' % (src, '复制' if kind == 'copy' else '移动', dst), []

    # 磁盘
    if '磁盘' in t and ('多少' in t or '空间' in t or '剩' in t):
        return True, disk_info(), []

    return False, '', []
