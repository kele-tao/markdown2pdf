"""多文件合并等 PDF 后处理。"""
import logging
import os

log = logging.getLogger(__name__)


def merge_pdfs(pdf_paths, out_path: str, bookmarks=None) -> int:
    """按顺序合并 PDF，写入书签。返回总页数。"""
    from pypdf import PdfReader
    try:
        from pypdf import PdfWriter
    except ImportError:  # pragma: no cover - 仅在降级/裁剪环境发生
        PdfWriter = None
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    writer = PdfWriter() if PdfWriter is not None else None
    start = 0
    order = 0
    for idx, path in enumerate(pdf_paths):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, 'rb') as f:
                reader = PdfReader(f)
                pages = len(reader.pages)
                if writer is not None:
                    writer.append(reader)
                label = (bookmarks[idx] if bookmarks and idx < len(bookmarks) else '')
                label = label or os.path.splitext(os.path.basename(path))[0]
                if writer is not None:
                    writer.add_outline_item(label, start)
                start += pages
                order += 1
        except Exception as e:
            log.warning('合并时跳过 %s: %s', path, e)
    if order == 0:
        raise ValueError('没有可合并的有效 PDF')
    with open(out_path, 'wb') as f:
        if writer is not None:
            writer.write(f)
        else:  # pragma: no cover
            for path in pdf_paths:
                if os.path.isfile(path):
                    with open(path, 'rb') as src:
                        f.write(src.read())
    return start
