"""系统字体检测：扫描可用中文字体，用于在 UI 上提示用户。"""
import os
import platform
from typing import Dict, List


def _scan_dirs() -> List[str]:
    """返回要扫描的字体目录列表。"""
    system = platform.system()
    if system == 'Windows':
        win = os.environ.get('WINDIR', r'C:\Windows')
        return [os.path.join(win, 'Fonts')]
    if system == 'Darwin':
        return ['/System/Library/Fonts', '/Library/Fonts',
                os.path.expanduser('~/Library/Fonts')]
    # Linux / 其他
    candidates = [
        '/usr/share/fonts',
        '/usr/local/share/fonts',
        os.path.expanduser('~/.fonts'),
        os.path.expanduser('~/.local/share/fonts'),
    ]
    return [c for c in candidates if os.path.isdir(c)]


# 字体名关键字 → 实际可用检测
FONT_PROBES: Dict[str, List[str]] = {
    '思源宋体 / Source Han Serif':   ['Noto Serif CJK SC', 'Source Han Serif SC', 'Songti SC', 'SimSun', '宋体'],
    '思源黑体 / Source Han Sans':    ['Noto Sans CJK SC', 'Source Han Sans SC', 'Heiti SC', 'SimHei', '黑体'],
    '楷体 / KaiTi':                 ['KaiTi', 'STKaiti', '楷体'],
    '仿宋 / FangSong':              ['FangSong', 'STFangsong', '仿宋'],
    '隶书 / LiSu':                  ['LiSu', 'STLiSu', '隶书'],
    '微软雅黑 / Microsoft YaHei':   ['Microsoft YaHei', '微软雅黑'],
}


def detect_available_fonts() -> Dict[str, List[str]]:
    """返回每个字体名可用的具体字体名列表。"""
    import glob
    found: Dict[str, set] = {k: set() for k in FONT_PROBES}
    font_extensions = ('*.ttf', '*.otf', '*.ttc')

    for d in _scan_dirs():
        if not os.path.isdir(d):
            continue
        for ext in font_extensions:
            for path in glob.glob(os.path.join(d, ext)):
                base = os.path.splitext(os.path.basename(path))[0]
                for key, probes in FONT_PROBES.items():
                    for p in probes:
                        if p.lower() in base.lower():
                            found[key].add(p)

    return {k: sorted(v) for k, v in found.items()}
