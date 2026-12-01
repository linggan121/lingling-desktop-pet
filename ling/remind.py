# -*- coding: utf-8 -*-
"""定时提醒：说一句「10 分钟后提醒我喝水」，到点它自己冒泡。

存在 data/reminders.json，进程重启也不丢。
到点动作由 pet.py 注册的回调完成（弹气泡 + 写聊天记录）。
"""
from __future__ import annotations

import datetime
import json
import re
import time

from . import paths

FILE = 'reminders.json'


def _load():
    data = paths.read_json(paths.data_path(FILE), [])
    return data if isinstance(data, list) else []


def _save(items):
    paths.write_json(paths.data_path(FILE), items)


def add(text, when_ts):
    items = _load()
    items.append({'text': text, 'ts': float(when_ts), 'done': False, 'created': time.time()})
    _save(items)
    return items[-1]


def pending():
    return [x for x in _load() if not x.get('done')]


def due(now=None):
    now = now or time.time()
    return [x for x in _load() if not x.get('done') and x['ts'] <= now]


def mark_done(item):
    items = _load()
    for x in items:
        if x.get('created') == item.get('created') and x.get('text') == item.get('text'):
            x['done'] = True
    _save(items)


def clear_done():
    _save([x for x in _load() if not x.get('done')])


def _fmt(ts):
    d = datetime.datetime.fromtimestamp(ts)
    return d.strftime('%H:%M')


# ── 自然语言 ──

_CN_NUM = {'半': 0.5, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5,
            '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}


def _num(tok):
    tok = tok.strip()
    if tok.isdigit():
        return int(tok)
    if tok in _CN_NUM:
        return _CN_NUM[tok]
    if tok.startswith('十') and len(tok) == 1:
        return 10
    return None


_UNITS = {'秒': 1, 's': 1, 'sec': 1, '分钟': 60, '分': 60, 'min': 60,
          '小时': 3600, '时': 3600, 'h': 3600, '天': 86400, 'd': 86400}


def parse(text, now=None):
    """返回 (when_ts, what) 或 (None, None)。"""
    t = (text or '').strip()
    now = now or time.time()

    # 提醒内容：提醒我之后的部分，或者"提醒"之后
    what = ''
    m = re.search(r'提醒我?(.*)$', t)
    if m:
        what = m.group(1).strip(' ：:，,。')
    if not what:
        m = re.search(r'(?:记得|叫我|喊我)(.*)$', t)
        if m:
            what = m.group(1).strip(' ：:，,。')
    if not what:
        what = '提醒'

    # 相对：X 分钟后 / X 小时后
    m = re.search(r'(\d+|半|一|二|两|三|四|五|六|七|八|九|十)\s*(个)?\s*(秒|分钟|分|小时|时|天|s|min|h|d)\s*(?:后|以后|之后)?', t)
    if m:
        n = _num(m.group(1)) or 1
        unit = m.group(3)
        sec = n * _UNITS.get(unit, 60)
        return now + sec, what

    # 绝对：今天/明天 3 点 / 下午 3:30
    m = re.search(r'(今天|明天|后天)?\s*(上午|中午|下午|晚上|早上|凌晨)?\s*(\d{1,2})\s*[点:：]\s*(\d{1,2})?', t)
    if m:
        day_word, period, hh, mm = m.group(1), m.group(2), int(m.group(3)), int(m.group(4) or 0)
        base = datetime.datetime.fromtimestamp(now)
        day = base
        if day_word == '明天':
            day = base + datetime.timedelta(days=1)
        elif day_word == '后天':
            day = base + datetime.timedelta(days=2)
        if period in ('下午', '晚上') and hh < 12:
            hh += 12
        if period == '中午' and hh < 12:
            hh += 12
        if period == '凌晨' and hh == 12:
            hh = 0
        target = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target.timestamp() <= now and not day_word:
            target += datetime.timedelta(days=1)
        return target.timestamp(), what

    return None, None


def handle(text, now=None):
    """返回 (handled, reply)。"""
    t = (text or '').strip()
    if not t:
        return False, ''
    if '提醒' not in t and not re.search(r'\d+\s*(分钟|小时|分|秒)\s*(?:后|以后)', t):
        return False, ''

    when, what = parse(t, now)
    if not when:
        return True, '没听出什么时候提醒你，换个说法（比如「10 分钟后提醒我喝水」）'
    if when - (now or time.time()) > 30 * 86400:
        return True, '这个时间太远了，我只能记 30 天内的'

    add(what, when)
    left = when - (now or time.time())
    if left < 90:
        when_txt = '%d 秒后' % int(left)
    elif left < 3600:
        when_txt = '%d 分钟后' % int(left // 60)
    elif left < 86400:
        when_txt = '%d 小时后' % int(left // 3600)
    else:
        when_txt = '%.0f 天后' % (left / 86400)
    return True, '好，%s提醒你：%s' % (when_txt, what)
