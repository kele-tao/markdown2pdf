"""上传落盘：把 multipart 请求变成任务目录里的安全文件树。"""
import logging
import os
import zipfile

from . import tasks
from .config import ALLOWED_MD_EXTS, ALLOWED_WORD_EXTS, ALLOWED_ZIP_EXTS, MAX_FILE_COUNT
from .errors import (
    AppError, E_INVALID_UPLOAD_TYPE, E_INVALID_ZIP, E_NO_FILES, E_NO_MATCHING_FILES,
    E_TOO_MANY_FILES, E_ZIP_BOMB,
)
from .utils import ZipBombError, is_within, unzip_with_encoding_fix

log = logging.getLogger(__name__)


def allowed_exts(mode: str):
    return ALLOWED_MD_EXTS if mode == 'markdown' else ALLOWED_WORD_EXTS


def safe_rel_path(filename: str):
    """规范化上传文件名；非法返回 None。"""
    rel = (filename or '').replace('\\', '/')
    if not rel or rel.startswith('/') or ':' in rel:
        return None
    parts = [p for p in rel.split('/') if p not in ('', '.')]
    if any(p == '..' for p in parts):
        return None
    if not parts:
        return None
    return os.path.join(*parts)


def save_folder_upload(files, src_dir: str, mode: str) -> dict:
    """保存文件夹上传（多文件）。返回 {kept, skipped}。"""
    allowed = tuple(allowed_exts(mode))
    kept = 0
    skipped = 0
    for f in files:
        rel = safe_rel_path(f.filename)
        if not rel:
            skipped += 1
            continue
        if not rel.lower().endswith(allowed):
            skipped += 1
            continue
        dest = os.path.join(src_dir, rel)
        if not is_within(src_dir, dest):
            skipped += 1
            continue
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            f.save(dest)
            kept += 1
        except OSError as e:
            log.warning('保存上传文件失败 %s: %s', rel, e)
            skipped += 1
        if kept >= MAX_FILE_COUNT:
            raise AppError(E_TOO_MANY_FILES, f'文件数超过上限 {MAX_FILE_COUNT}',
                           '请拆分后分批上传，或调高 MD2PDF_MAX_FILE_COUNT')
    return {'kept': kept, 'skipped': skipped}


def save_zip_upload(file_storage, task_id: str, src_dir: str) -> None:
    """保存 ZIP 并解压到 src_dir（含安全拦截）。"""
    if not file_storage or not file_storage.filename:
        raise AppError(E_NO_FILES, '请上传 ZIP 文件', '选择 .zip 压缩包后再试')
    if not file_storage.filename.lower().endswith(tuple(ALLOWED_ZIP_EXTS)):
        raise AppError(E_INVALID_ZIP, '仅支持 .zip 格式', '请压缩为 ZIP 后再上传')
    td = tasks.task_dir(task_id)
    if not td:
        raise AppError('internal_error', '任务目录创建失败', '请重试', status=500)
    zip_path = os.path.join(td, 'source.zip')
    try:
        file_storage.save(zip_path)
    except OSError as e:
        raise AppError(E_INVALID_ZIP, f'保存 ZIP 失败: {e}', '文件可能过大或磁盘已满') from e
    try:
        unzip_with_encoding_fix(zip_path, src_dir)
    except zipfile.BadZipFile:
        raise AppError(E_INVALID_ZIP, 'ZIP 文件已损坏', '请用其他解压软件重新压缩后上传') from None
    except ZipBombError as e:
        raise AppError(E_ZIP_BOMB, str(e), '请检查压缩包内容后重新上传') from e
    except AppError:
        raise
    except Exception as e:
        raise AppError(E_INVALID_ZIP, f'ZIP 解压失败: {e}',
                       '文件可能已损坏，或使用了不受支持的压缩格式') from e


def find_preview_files(task_id: str, mode: str) -> list:
    """扫源目录找可预览的 .md 文件，返回相对路径列表。"""
    if mode != 'markdown':
        return []
    src_dir = tasks.source_dir(task_id)
    if not src_dir or not os.path.isdir(src_dir):
        return []
    out = []
    for dp, _dn, fn in os.walk(src_dir):
        if '__MACOSX' in dp.split(os.sep):
            continue
        for name in sorted(fn):
            if name.startswith('._'):
                continue
            if name.lower().endswith(tuple(ALLOWED_MD_EXTS)):
                full = os.path.join(dp, name)
                out.append(os.path.relpath(full, src_dir).replace(os.sep, '/'))
    return sorted(out)


__all__ = ['allowed_exts', 'safe_rel_path', 'save_folder_upload', 'save_zip_upload',
           'find_preview_files', 'E_INVALID_UPLOAD_TYPE', 'E_NO_MATCHING_FILES']
