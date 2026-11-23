
"""通用工具：文件读取、ZIP 解压、路径安全、图片 base64 内联、PDF 合并。"""
import base64
import mimetypes
import os
import re
import shutil
import zipfile

from .config import (
    MAX_TOTAL_UNCOMPRESS_MB, MAX_UNCOMPRESS_RATIO, MAX_ZIP_ENTRIES,
)


def read_file_with_fallback(file_path: str) -> str:
    """优先 UTF-8（含 BOM），失败回退 GBK。"""
    try:
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            return f.read()
    except UnicodeDecodeError:
        with open(file_path, 'r', encoding='gbk', errors='ignore') as f:
            return f.read()


def is_within(base: str, target: str) -> bool:
    """检查 target 是否在 base 目录内（防路径穿越，跨平台）。"""
    try:
        base_abs = os.path.realpath(base)
        target_abs = os.path.realpath(target)
    except (OSError, ValueError):
        return False
    return target_abs == base_abs or target_abs.startswith(base_abs + os.sep)


def safe_join(base: str, *parts: str) -> str:
    """安全拼接路径，越界则抛异常。"""
    p = os.path.normpath(os.path.join(base, *parts))
    if not is_within(base, p):
        raise ValueError(f"非法的路径: {p}")
    return p


def create_zip_with_utf8(src_dir: str, out_zip_path: str) -> None:
    """打包 ZIP，显式使用 UTF-8 文件名，避免 Windows GBK 工具解压后乱码。"""
    if not os.path.isdir(src_dir):
        raise ValueError(f'源目录不存在: {src_dir}')
    with zipfile.ZipFile(out_zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _dirs, files in os.walk(src_dir):
            for name in files:
                full = os.path.join(root, name)
                arc = os.path.relpath(full, src_dir).replace(os.sep, '/')
                zf.write(full, arc)


def merge_pdfs(pdf_paths: list, out_path: str) -> int:
    """合并多个 PDF 为一个，按列表顺序（保留旧签名）。"""
    from .merge import merge_pdfs as _merge
    return _merge(pdf_paths, out_path)


def compress_image_to_jpeg(src_path: str, dst_path: str, max_width: int = 1600,
                           quality: int = 85) -> int:
    """压缩图片到 JPEG（限制最大宽度），返回压缩后字节数。"""
    try:
        from PIL import Image
    except ImportError:
        with open(src_path, 'rb') as f:
            data = f.read()
        with open(dst_path, 'wb') as f:
            f.write(data)
        return len(data)

    try:
        img = Image.open(src_path)
        if img.mode in ('RGBA', 'LA', 'P'):
            bg = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            bg.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
            img = bg
        elif img.mode != 'RGB':
            img = img.convert('RGB')
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, int(img.height * ratio)), Image.LANCZOS)
        img.save(dst_path, 'JPEG', quality=quality, optimize=True)
        return os.path.getsize(dst_path)
    except Exception:
        with open(src_path, 'rb') as f:
            data = f.read()
        with open(dst_path, 'wb') as f:
            f.write(data)
        return len(data)


def _decode_zip_name(name: str) -> str:
    """修复中文文件名编码（Windows cp437 → utf-8/gbk）。"""
    try:
        return name.encode('cp437').decode('utf-8')
    except (UnicodeDecodeError, UnicodeEncodeError):
        try:
            return name.encode('cp437').decode('gbk')
        except Exception:
            return name


class ZipBombError(ValueError):
    """ZIP 解压比 / 体积 / 条目数超限。"""


def unzip_with_encoding_fix(zip_path: str, extract_dir: str) -> None:
    """解压 ZIP，修复中文文件名编码。

    安全拦截：路径穿越、ZIP 炸弹（解压比 / 总大小 / 条目数）。
    """
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        infos = zip_ref.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ZipBombError(f'ZIP 条目数 {len(infos)} 超过限制 {MAX_ZIP_ENTRIES}（疑似 zip bomb）')
        total_uncompressed = sum(i.file_size for i in infos)
        total_compressed = sum(i.compress_size for i in infos)
        if total_compressed > 0 and total_uncompressed / total_compressed > MAX_UNCOMPRESS_RATIO:
            raise ZipBombError(
                f'ZIP 解压比 {total_uncompressed // max(total_compressed, 1)}x 超过限制 '
                f'{MAX_UNCOMPRESS_RATIO}x，疑似 zip bomb'
            )
        if total_uncompressed > MAX_TOTAL_UNCOMPRESS_MB * 1024 * 1024:
            raise ZipBombError(
                f'ZIP 解压后总大小 {total_uncompressed // (1024 * 1024)} MB 超过 '
                f'{MAX_TOTAL_UNCOMPRESS_MB} MB 限制'
            )

        written = 0
        for member in infos:
            name = _decode_zip_name(member.filename)
            if name.startswith('__MACOSX/') or os.path.basename(name).startswith('._'):
                continue
            target = os.path.join(extract_dir, name)
            if not is_within(extract_dir, target):
                continue  # 路径穿越：静默跳过
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zip_ref.open(member, 'r') as src, open(target, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            written += 1


_IMAGE_RE = re.compile(r'!\[(.*?)\]\((.*?)\)')


def preprocess_markdown_images(md_content: str, md_file_dir: str) -> str:
    """把 Markdown 中的本地图片转 base64 内联，远程/data URI 跳过。"""

    def repl(match: re.Match) -> str:
        alt, link = match.group(1), match.group(2)
        if link.startswith(('http://', 'https://', 'data:')):
            return match.group(0)
        clean = link.split('?', 1)[0].split('#', 1)[0]
        abs_path = os.path.normpath(os.path.join(md_file_dir, clean))
        if not is_within(md_file_dir, abs_path) or not os.path.exists(abs_path):
            return match.group(0)
        mime, _ = mimetypes.guess_type(abs_path)
        if not mime:
            mime = 'application/octet-stream'
        try:
            with open(abs_path, 'rb') as f:
                data = f.read()
        except OSError:
            return match.group(0)
        b64 = base64.b64encode(data).decode('ascii')
        return f'![{alt}](data:{mime};base64,{b64})'

    return _IMAGE_RE.sub(repl, md_content)


def find_files(root: str, extensions: tuple, skip_macos_meta: bool = True) -> list:
    """递归找指定扩展名的文件，跳过 __MACOSX 和 ._* 元数据。"""
    found = []
    for dp, _dn, fn in os.walk(root):
        if skip_macos_meta and '__MACOSX' in dp.split(os.sep):
            continue
        for f in fn:
            if f.startswith('._'):
                continue
            if f.lower().endswith(extensions):
                found.append(os.path.join(dp, f))
    return sorted(set(found))
