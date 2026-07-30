"""通用工具：文件读取、ZIP 解压、路径安全、图片 base64 内联。"""
import base64
import mimetypes
import os
import re
import shutil
import zipfile

from .config import MAX_TOTAL_UNCOMPRESS_MB, MAX_UNCOMPRESS_RATIO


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
    """打包 ZIP，**显式使用 UTF-8 文件名**，避免 Windows GBK 工具解压后乱码。"""
    import zipfile
    if not os.path.isdir(src_dir):
        raise ValueError(f'源目录不存在: {src_dir}')

    with zipfile.ZipFile(out_zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, _, files in os.walk(src_dir):
            for f in files:
                full = os.path.join(root, f)
                arc = os.path.relpath(full, src_dir)
                arcname = arc.replace(os.sep, '/')
                zf.write(full, arcname)


def merge_pdfs(pdf_paths: list, out_path: str) -> int:
    """合并多个 PDF 为一个，按列表顺序。"""
    if not pdf_paths:
        raise ValueError('没有 PDF 文件可合并')

    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)

    # 兼容 pypdf 4 (PdfMerger) 和 pypdf 5+ (PdfWriter)
    merger = None
    use_writer = False
    try:
        # 优先尝试 PdfWriter (pypdf 5+)
        from pypdf import PdfWriter
        merger = PdfWriter()
        use_writer = True
    except ImportError:
        from pypdf import PdfMerger
        merger = PdfMerger()

    try:
        for p in pdf_paths:
            if os.path.isfile(p):
                merger.append(p)
        if use_writer:
            with open(out_path, 'wb') as f:
                merger.write(f)
        else:
            merger.write(out_path)
    finally:
        if hasattr(merger, 'close'):
            try: merger.close()
            except Exception: pass

    try:
        from pypdf import PdfReader
        with open(out_path, 'rb') as f:
            return len(PdfReader(f).pages)
    except Exception:
        return 0


def compress_image_to_jpeg(src_path: str, dst_path: str, max_width: int = 1600, quality: int = 85) -> int:
    """压缩图片到 JPEG（限制最大宽度），返回压缩后字节数。

    如果原图已经是 JPEG 且小于阈值，跳过压缩。
    """
    try:
        from PIL import Image
    except ImportError:
        # 缺 PIL：直接拷贝
        with open(src_path, 'rb') as f:
            data = f.read()
        with open(dst_path, 'wb') as f:
            f.write(data)
        return len(data)

    try:
        img = Image.open(src_path)
        # RGBA → RGB (JPEG 不支持透明)
        if img.mode in ('RGBA', 'LA', 'P'):
            bg = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            bg.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
            img = bg
        elif img.mode != 'RGB':
            img = img.convert('RGB')

        # 缩放
        if img.width > max_width:
            ratio = max_width / img.width
            new_size = (max_width, int(img.height * ratio))
            img = img.resize(new_size, Image.LANCZOS)

        img.save(dst_path, 'JPEG', quality=quality, optimize=True)
        return os.path.getsize(dst_path)
    except Exception:
        # 失败就原样拷贝
        with open(src_path, 'rb') as f:
            data = f.read()
        with open(dst_path, 'wb') as f:
            f.write(data)
        return len(data)


def unzip_with_encoding_fix(zip_path: str, extract_dir: str) -> None:
    """解压 ZIP，修复中文文件名编码（Windows cp437 → utf-8/gbk）。

    安全：
    - 跳过 __MACOSX / ._* 元数据
    - 防路径穿越
    - 防 zip bomb：限制总解压比和总大小
    """
    # 先做一次预检
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        infos = zip_ref.infolist()
        total_uncompressed = sum(i.file_size for i in infos)
        total_compressed = sum(i.compress_size for i in infos)
        if total_compressed > 0 and total_uncompressed / total_compressed > MAX_UNCOMPRESS_RATIO:
            raise ValueError(
                f'ZIP 解压比 {total_uncompressed // max(total_compressed, 1)}x 超过限制 {MAX_UNCOMPRESS_RATIO}x，疑似 zip bomb'
            )
        if total_uncompressed > MAX_TOTAL_UNCOMPRESS_MB * 1024 * 1024:
            raise ValueError(
                f'ZIP 解压后总大小 {total_uncompressed // (1024*1024)} MB 超过 {MAX_TOTAL_UNCOMPRESS_MB} MB 限制'
            )

    # 真正解压
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        for member in zip_ref.infolist():
            name = member.filename
            try:
                name_decoded = name.encode('cp437').decode('utf-8')
            except (UnicodeDecodeError, UnicodeEncodeError):
                try:
                    name_decoded = name.encode('cp437').decode('gbk')
                except Exception:
                    name_decoded = name

            if name_decoded.startswith('__MACOSX/') or os.path.basename(name_decoded).startswith('._'):
                continue

            target = os.path.join(extract_dir, name_decoded)
            if not is_within(extract_dir, target):
                continue

            if member.is_dir():
                os.makedirs(target, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zip_ref.open(member, 'r') as src, open(target, 'wb') as dst:
                    shutil.copyfileobj(src, dst)


_IMAGE_RE = re.compile(r'!\[(.*?)\]\((.*?)\)')


def preprocess_markdown_images(md_content: str, md_file_dir: str) -> str:
    """把 Markdown 中的本地图片转 base64 内联，远程/data URI 跳过。"""

    def repl(match: re.Match) -> str:
        alt, link = match.group(1), match.group(2)
        if link.startswith(('http://', 'https://', 'data:')):
            return match.group(0)
        # 去掉 query / fragment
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
    for dp, dn, fn in os.walk(root):
        if skip_macos_meta and '__MACOSX' in dp.split(os.sep):
            continue
        for f in fn:
            if f.startswith('._'):
                continue
            if f.lower().endswith(extensions):
                found.append(os.path.join(dp, f))
    return sorted(set(found))
