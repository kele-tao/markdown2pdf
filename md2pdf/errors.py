"""错误码体系：把后端异常分类成稳定错误码 + 面向用户的中文建议。

对外统一响应体：
    {"ok": false, "code": "engine_unavailable", "message": "...", "suggestion": "...",
     "error": "..."}   # error 字段保留给旧前端
错误码本身不随文案变化，可以被集成方程序判断。
"""
from typing import Optional


class AppError(Exception):
    """应用层业务错误，带错误码和给用户的建议。"""

    def __init__(self, code: str, message: str = '', suggestion: str = '', status: int = 400):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.suggestion = suggestion
        self.status = status

    def to_dict(self) -> dict:
        return {
            'ok': False,
            'error': self.message,      # 兼容旧前端
            'message': self.message,
            'code': self.code,
            'suggestion': self.suggestion,
        }

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f'AppError(code={self.code!r}, status={self.status}, message={self.message!r})'


# ============ 上传 / 校验 ============
E_NO_FILES = 'no_files'
E_INVALID_ZIP = 'invalid_zip'
E_EMPTY_ZIP = 'empty_zip'
E_NO_MATCHING_FILES = 'no_matching_files'
E_FILE_TOO_LARGE = 'file_too_large'
E_TOO_MANY_FILES = 'too_many_files'
E_EMPTY_CONTENT = 'empty_content'
E_INVALID_MODE = 'invalid_mode'
E_INVALID_UPLOAD_TYPE = 'invalid_upload_type'
E_INVALID_REQUEST = 'invalid_request'
E_INVALID_STYLE = 'invalid_style'
E_MISSING_PARAM = 'missing_param'

# ============ 安全 ============
E_PATH_TRAVERSAL = 'path_traversal'
E_PERMISSION_ERROR = 'permission_error'
E_DISK_FULL = 'disk_full'
E_ZIP_BOMB = 'zip_bomb'
E_UNSAFE_CONTENT = 'unsafe_content'

# ============ 任务 ============
E_TASK_NOT_FOUND = 'task_not_found'
E_TASK_INVALID_STATE = 'task_invalid_state'
E_TASK_CANCELLED = 'task_cancelled'
E_QUEUE_FULL = 'queue_full'
E_CONVERSION_TIMEOUT = 'conversion_timeout'
E_ALL_FAILED = 'all_failed'
E_INTERNAL = 'internal_error'

# ============ 引擎 / 依赖 ============
E_ENGINE_UNAVAILABLE = 'engine_unavailable'
E_RENDER_FAILED = 'render_failed'
E_WORD_ENGINE_MISSING = 'word_engine_missing'
E_PANDOC_MISSING = 'pandoc_missing'
E_FONT_MISSING = 'font_missing'
E_LIBREOFFICE_MISSING = 'libreoffice_missing'

# ============ 鉴权 / 配额 ============
E_UNAUTHORIZED = 'unauthorized'
E_QUOTA_EXCEEDED = 'quota_exceeded'
E_FORBIDDEN = 'forbidden'

# ============ 历史遗留（保留兼容） ============
E_XELATEX_MISSING = 'xelatex_missing'
E_ENCODING_ERROR = 'encoding_error'
E_LATEX_ERROR = 'latex_error'
E_YAML_ERROR = 'yaml_error'
E_OUT_OF_MEMORY = 'out_of_memory'
E_FILE_NOT_FOUND = 'file_not_found'


# 错误码 → 默认中文建议（供 API 与前端兜底）
ERROR_SUGGESTIONS = {
    E_ENGINE_UNAVAILABLE: '请安装 Playwright Chromium（python -m playwright install chromium）或 LibreOffice，然后重启服务。',
    E_WORD_ENGINE_MISSING: 'Word 转换需要 LibreOffice：Windows 安装 LibreOffice 后重启服务，Linux 执行 apt install libreoffice-writer。',
    E_LIBREOFFICE_MISSING: '未找到 soffice 可执行文件，请安装 LibreOffice 并确保其在 PATH 中。',
    E_PANDOC_MISSING: 'Markdown 转换依赖 pandoc：请安装（https://pandoc.org/installing.html）并加入 PATH。',
    E_CONVERSION_TIMEOUT: '文件可能过大或排版过于复杂：可拆分文件、减少图片、或调高 MD2PDF_CONVERSION_TIMEOUT。',
    E_TASK_CANCELLED: '任务已被取消，可重新开始转换。',
    E_QUEUE_FULL: '同时排队的任务过多，请稍后重试或调高 MD2PDF_MAX_QUEUE。',
    E_ZIP_BOMB: 'ZIP 解压后体积异常，已拦截。请检查压缩包内容后重新上传。',
    E_TOO_MANY_FILES: '压缩包内文件过多，请拆分后分批上传。',
    E_UNAUTHORIZED: '请在请求头提供有效的 X-API-Key，或联系管理员获取密钥。',
    E_QUOTA_EXCEEDED: '今日 API 调用额度已用完，请明日再试或联系管理员提升额度。',
    E_FONT_MISSING: '系统中缺少所选字体：请安装对应字体包（如 fonts-noto-cjk），或换用默认字体。',
    E_PATH_TRAVERSAL: '检测到非法路径访问，请求已被拒绝。',
    E_FILE_TOO_LARGE: '请压缩文件或拆分后再上传。',
    E_EMPTY_CONTENT: '请先粘贴要转换的 Markdown 文本。',
}


def suggestion_for(code: str, default: str = '') -> str:
    return ERROR_SUGGESTIONS.get(code, default)


def classify_exception(e: Exception) -> AppError:
    """把任意异常分类成 AppError。优先识别系统级错误。"""
    msg = str(e)
    msg_low = msg.lower()

    if isinstance(e, AppError):
        return e
    # 系统级错误优先
    if isinstance(e, FileNotFoundError):
        return AppError(E_FILE_NOT_FOUND, f'文件不存在: {msg[:100]}',
                        '请检查文件路径或重新上传', status=400)
    if isinstance(e, PermissionError):
        return AppError(E_PERMISSION_ERROR, '没有文件访问权限',
                        '请检查文件权限或换一份文件', status=403)
    if isinstance(e, UnicodeDecodeError):
        return AppError(E_ENCODING_ERROR, '文件编码无法识别',
                        '请将文件保存为 UTF-8 编码后再上传', status=400)
    if isinstance(e, MemoryError):
        return AppError(E_OUT_OF_MEMORY, '服务器内存不足',
                        '请拆分文件或减少图片数量', status=507)

    if 'zip bomb' in msg_low or '解压比' in msg:
        return AppError(E_ZIP_BOMB, 'ZIP 解压比异常，疑似压缩炸弹', suggestion_for(E_ZIP_BOMB))
    if 'playwright' in msg_low or 'chromium' in msg_low or 'executable doesn' in msg_low:
        return AppError(E_ENGINE_UNAVAILABLE, '当前环境缺少 HTML 渲染引擎（Chromium）',
                        suggestion_for(E_ENGINE_UNAVAILABLE), status=503)
    if 'soffice' in msg_low or 'libreoffice' in msg_low:
        return AppError(E_WORD_ENGINE_MISSING, '未找到 LibreOffice，无法转换 Word',
                        suggestion_for(E_WORD_ENGINE_MISSING), status=503)
    if 'pandoc' in msg_low and ('not found' in msg_low or 'no such' in msg_low or 'missing' in msg_low):
        return AppError(E_PANDOC_MISSING, '系统未安装 pandoc',
                        suggestion_for(E_PANDOC_MISSING), status=503)
    if ('xelatex' in msg_low and ('not found' in msg_low or 'no such' in msg_low)):
        return AppError(E_XELATEX_MISSING,
                        'Word 转换需要 XeLaTeX，但系统未找到（新版本已改用 LibreOffice）。',
                        '请安装 LibreOffice；若仍使用旧链路，请安装 texlive-xetex。', status=500)
    if 'undefined control sequence' in msg_low or 'emergency stop' in msg_low:
        return AppError(E_LATEX_ERROR, 'LaTeX 渲染错误',
                        '文件中的 LaTeX 语法可能有误，请检查公式或特殊字符。', status=400)
    if 'yaml' in msg_low and ('exception' in msg_low or 'parse' in msg_low):
        return AppError(E_YAML_ERROR, 'Markdown 中的 YAML 元数据格式错误',
                        '请检查文件开头的 --- 元数据块是否符合 YAML 语法。', status=400)
    if 'font' in msg_low and ('not found' in msg_low or 'missing' in msg_low):
        return AppError(E_FONT_MISSING, '所选字体在系统中不存在',
                        suggestion_for(E_FONT_MISSING), status=400)
    if 'no space' in msg_low or 'disk full' in msg_low or 'errno 28' in msg_low:
        return AppError(E_DISK_FULL, '服务器磁盘空间不足',
                        '请清理 output/ 目录下的历史任务文件，或联系管理员扩容。', status=507)
    if 'timeout' in msg_low or 'timed out' in msg_low:
        return AppError(E_CONVERSION_TIMEOUT, '转换超时',
                        suggestion_for(E_CONVERSION_TIMEOUT), status=504)

    return AppError(
        E_INTERNAL,
        message=f'操作失败：{msg[:200]}',
        suggestion='可尝试：换一份文件测试、检查文件编码是否为 UTF-8、查看实时日志获取详情。',
        status=500,
    )
