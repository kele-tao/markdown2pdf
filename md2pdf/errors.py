"""错误码体系：把后端异常分类成对用户友好的错误码 + 建议。"""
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
            'error': self.message,
            'code': self.code,
            'suggestion': self.suggestion,
        }


# 错误码常量
E_NO_FILES = 'no_files'
E_INVALID_ZIP = 'invalid_zip'
E_EMPTY_ZIP = 'empty_zip'
E_NO_MATCHING_FILES = 'no_matching_files'
E_FILE_TOO_LARGE = 'file_too_large'
E_PANDOC_MISSING = 'pandoc_missing'
E_XELATEX_MISSING = 'xelatex_missing'
E_FONT_MISSING = 'font_missing'
E_PATH_TRAVERSAL = 'path_traversal'
E_TASK_NOT_FOUND = 'task_not_found'
E_TASK_INVALID_STATE = 'task_invalid_state'
E_CONVERSION_TIMEOUT = 'conversion_timeout'
E_DISK_FULL = 'disk_full'
E_INTERNAL = 'internal_error'
E_FILE_NOT_FOUND = 'file_not_found'
E_PERMISSION_ERROR = 'permission_error'
E_ENCODING_ERROR = 'encoding_error'
E_LATEX_ERROR = 'latex_error'
E_YAML_ERROR = 'yaml_error'
E_OUT_OF_MEMORY = 'out_of_memory'
E_ALL_FAILED = 'all_failed'


def classify_exception(e: Exception) -> AppError:
    """把任意异常分类成 AppError。优先识别系统级错误。"""
    msg = str(e)
    msg_low = msg.lower()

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

    # 字符串模式匹配
    if ('xelatex' in msg_low and ('not found' in msg_low or 'no such' in msg_low)):
        return AppError(E_XELATEX_MISSING,
                        message='Word 转换需要 XeLaTeX，但系统未找到。',
                        suggestion='请安装 texlive-xetex 和 texlive-lang-chinese。',
                        status=500)
    if 'pandoc' in msg_low and ('not found' in msg_low or 'no such' in msg_low):
        return AppError(E_PANDOC_MISSING,
                        message='系统未安装 pandoc。',
                        suggestion='请前往 https://pandoc.org/installing.html 安装，并将 pandoc 加入 PATH。',
                        status=500)
    if 'font' in msg_low and ('not found' in msg_low or 'missing' in msg_low):
        return AppError(E_FONT_MISSING,
                        message='所选字体在系统中不存在。',
                        suggestion='请安装对应字体包（如 fonts-noto-cjk），或换一个可用字体。',
                        status=400)
    if 'no space' in msg_low or 'disk full' in msg_low:
        return AppError(E_DISK_FULL,
                        message='服务器磁盘空间不足。',
                        suggestion='请清理 output/ 目录下的历史任务文件，或联系管理员扩容。',
                        status=507)
    if 'undefined control sequence' in msg_low or 'emergency stop' in msg_low:
        return AppError(E_LATEX_ERROR,
                        message='LaTeX 渲染错误。',
                        suggestion='文件中的 LaTeX 语法可能有误，请检查公式或特殊字符。',
                        status=400)
    if 'yaml' in msg_low and ('exception' in msg_low or 'parse' in msg_low):
        return AppError(E_YAML_ERROR,
                        message='Markdown 中的 YAML 元数据格式错误。',
                        suggestion='请检查文件开头的 --- 元数据块是否符合 YAML 语法。',
                        status=400)

    # 兜底
    return AppError(
        E_INTERNAL,
        message=f'操作失败：{msg[:200]}',
        suggestion='可尝试：换一份文件测试、检查文件编码是否为 UTF-8、查看实时日志获取详情。',
        status=500,
    )
