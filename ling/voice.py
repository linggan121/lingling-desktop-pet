# -*- coding: utf-8 -*-
"""说话：把回复合成语音播出来（Breeze TTS → ffmpeg 转 wav → winsound 异步播放）。

为什么要经 ffmpeg：winsound 只认 wav，Breeze 给的是 mp3；
灵灵的 data/ 里就自带 ffmpeg.exe，不用额外装。

配置（data/settings.json）：
    "tts": true,
    "tts_voice": "voc_xxx",       # 音色 id
    "tts_speed": 1.0,
    "tts_guidance": 1.9
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import urllib.request

from . import paths

API = 'https://api.breeze.blue/v1/text-to-speech/'
# 钥匙只认"用户自己的"：先 data/breeze-key.txt，再环境变量 BREEZE_API_KEY。
# 绝不把作者自己的 key 写进代码——否则别人下载后用的就是作者的额度。
DEFAULT_VOICE = ''


def _read_key():
    import os
    k = (os.environ.get('BREEZE_API_KEY') or '').strip()
    if k:
        return k
    for p in (paths.data_path('breeze-key.txt'), paths.data_path('breeze-key')):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                v = f.read().strip().splitlines()[0].strip()
            if v:
                return v
        except Exception:
            continue
    return ''


def _ffmpeg():
    """找 ffmpeg：本地 data → PATH → 自动下载（复用转换引擎的下载器）。"""
    p = paths.data_path('ffmpeg.exe')
    if os.path.isfile(p):
        return p
    # ① 国内 CDN 直下（单文件，27MB gz → 78MB exe，比 GitHub/gyan 快很多）
    try:
        import gzip
        import urllib.request
        data = paths.DATA if hasattr(paths, 'DATA') else paths.data_path('')
        dst = os.path.join(data, 'ffmpeg.exe')
        url = 'https://registry.npmmirror.com/-/binary/ffmpeg-static/b5.0.1/win32-x64.gz'
        req = urllib.request.Request(url, headers={'User-Agent': 'lingling'})
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read()
        exe = gzip.decompress(raw)
        if exe[:2] == b'MZ':
            with open(dst, 'wb') as f:
                f.write(exe)
            try:
                os.chmod(dst, 0o755)
            except Exception:
                pass
            return dst
    except Exception:
        pass

    try:
        from . import convert_engine as ce
        found = ce.ffmpeg_path(paths.DATA if hasattr(paths, 'DATA') else paths.data_path(''))
        if found:
            return found
        # 没有就下一次（约 100MB，只在第一次用语音/转视频时发生）
        got = ce.download_ffmpeg(paths.DATA if hasattr(paths, 'DATA') else paths.data_path(''))
        if got:
            return got
    except Exception:
        pass
    try:
        import shutil
        return shutil.which('ffmpeg') or ''
    except Exception:
        return ''


def synth(text, voice=None, speed=1.0, guidance=1.9, timeout=40):
    """合成语音，返回 wav 路径（失败返回 ''）。"""
    key = _read_key()
    if not key:
        return ''
    voice = voice or DEFAULT_VOICE
    body = json.dumps({
        'text': str(text)[:400],
        'voice_settings': {'speed': float(speed), 'guidance_scale': float(guidance)}
    }).encode('utf-8')
    req = urllib.request.Request(API + voice, data=body, method='POST',
                                 headers={'content-type': 'application/json', 'xi-api-key': key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            audio = r.read()
    except Exception:
        return ''
    if not audio:
        return ''
    tmpdir = tempfile.mkdtemp(prefix='ling_tts_')
    mp3 = os.path.join(tmpdir, 'a.mp3')
    wav = os.path.join(tmpdir, 'a.wav')
    try:
        with open(mp3, 'wb') as f:
            f.write(audio)
        ff = _ffmpeg()
        if not ff:
            return ''
        subprocess.run([ff, '-y', '-v', 'error', '-i', mp3, '-ar', '44100', '-ac', '1', wav],
                       capture_output=True, timeout=30)
        return wav if os.path.isfile(wav) else ''
    except Exception:
        return ''


def speak(text, cfg=None):
    """播放（异步，不阻塞 UI）。返回 True/False。"""
    cfg = cfg or {}
    wav = synth(text,
                voice=cfg.get('tts_voice'),
                speed=cfg.get('tts_speed', 1.0),
                guidance=cfg.get('tts_guidance', 1.9))
    if not wav:
        return False
    try:
        import winsound
        winsound.PlaySound(wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:
        return False
