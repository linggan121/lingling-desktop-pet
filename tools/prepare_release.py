# -*- coding: utf-8 -*-
"""发布前清理：把灵灵打包成"别人能直接用、但不会花作者额度"的目录。

它会复制一份 release/ 目录，并做这些事：
  1. 删掉作者的密钥（data/breeze-key.txt、settings.json 里的 api_key）
  2. 清空个人数据（memory.json、chat_log.json、history.json、reminders.json）
  3. 删掉 __pycache__、tests/_tmp、.bak-* 备份
  4. 生成 settings.json（api_key 留空，等用户自己填）
  5. 生成 首次运行说明.txt

用法：
    python tools/prepare_release.py            # 输出到 release/
    python tools/prepare_release.py D:\\out    # 指定输出目录
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SRC, '..', 'ling-release')

SKIP_DIRS = {'__pycache__', '.git', '_tmp', 'release'}
SKIP_FILES = {'breeze-key.txt', 'breeze-key', 'settings.example.json'}

CLEAN_JSON = {
    'memory.json': {'version': 1, 'facts': []},
    'reminders.json': [],
    'chat_log.json': [],
    'history.json': [],
    'ops-roots.json': [],
}


def main():
    out = os.path.abspath(OUT)
    if os.path.isdir(out):
        shutil.rmtree(out)
    print('输出目录：' + out)
    shutil.copytree(SRC, out, ignore=shutil.ignore_patterns(*SKIP_DIRS))

    # 1) 删密钥
    for name in list(SKIP_FILES):
        for d in ('data', '.'):
            p = os.path.join(out, d, name)
            if os.path.isfile(p):
                os.remove(p)
                print('  删除 ' + name)

    # 2) 清个人数据
    for name, payload in CLEAN_JSON.items():
        p = os.path.join(out, 'data', name)
        if os.path.isdir(os.path.dirname(p)):
            with io.open(p, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print('  重置 data/' + name)

    # 3) settings.json：清空 api_key
    sp = os.path.join(out, 'data', 'settings.json')
    cfg = {}
    try:
        with io.open(sp, encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception:
        pass
    if isinstance(cfg.get('llm'), dict):
        cfg['llm']['api_key'] = ''
        cfg['llm']['provider'] = 'siliconflow'
        cfg['llm']['model'] = 'Qwen/Qwen2.5-7B-Instruct'
        cfg['llm']['base_url'] = 'https://api.siliconflow.cn/v1'
    cfg['tts'] = False
    cfg['tts_voice'] = ''
    with io.open(sp, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print('  重置 data/settings.json（api_key 留空）')

    # 4) 删备份
    for root, _dirs, files in os.walk(out):
        for f in files:
            if '.bak-' in f:
                os.remove(os.path.join(root, f))

    # 5) 首次运行说明
    readme = os.path.join(out, '首次运行说明.txt')
    with io.open(readme, 'w', encoding='utf-8') as f:
        f.write(
            '灵灵 · 首次运行\n'
            '================\n\n'
            '1) 装 Python 3.12（带 tkinter），或把 python 目录放到本目录下\n'
            '2) 双击 启动灵灵.bat\n'
            '3) 托盘右键 → 设置 → 填自己的模型 Key（SiliconFlow / DeepSeek 都行）\n'
            '4) 想用语音：设置 → 勾选「启用语音」→ 填自己的 Breeze 音色 ID 和 Key\n'
            '   （音色与 Key 都在 api.breeze.blue 申请，包里不带作者的）\n\n'
            '注意：本发布包不含任何作者的密钥，用的是你自己的额度。\n'
            'data/memory.json 是空的，她会从你们的对话里慢慢记。\n'
        )
    print('  已写 首次运行说明.txt')
    print('\n完成。发布前请再自查：data/ 下不应有 breeze-key.txt、settings.json 的 api_key 应为空')


if __name__ == '__main__':
    main()
