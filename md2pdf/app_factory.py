"""Flask 应用工厂：注册蓝图、统一错误处理、启动任务队列与清理。"""
import logging
import os
import sys
import traceback

from flask import Flask, jsonify, render_template, request

from . import __version__, jobs, tasks
from .config import DEFAULT_HOST, DEFAULT_PORT, MAX_CONTENT_LENGTH, OUTPUT_DIR, TEMPLATE_DIR
from .errors import AppError, E_INTERNAL
from .routes import bp

log = logging.getLogger(__name__)


def _configure_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(
        fmt='[%(asctime)s] [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    ))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(os.environ.get('MD2PDF_LOG_LEVEL', 'INFO').upper())


def _wants_json() -> bool:
    """判断应返回 JSON 还是 HTML 错误页。

    规则：API 路径、非 GET 请求（前端 AJAX）一律 JSON；
    只有浏览器直接导航（Accept 明确要 HTML 且不要 JSON）才渲染 HTML 错误页。
    """
    if request.path.startswith('/api/'):
        return True
    if request.method != 'GET':
        return True
    best = request.accept_mimetypes.best
    if best is None:  # 无 Accept 头（curl / 测试）
        return True
    return not (request.accept_mimetypes.accept_html and not request.accept_mimetypes.accept_json)


def _error_payload(code: str, message: str, suggestion: str, status: int):
    return jsonify({'ok': False, 'error': message, 'message': message,
                    'code': code, 'suggestion': suggestion}), status


def create_app(start_workers: bool = True) -> Flask:
    """构建 Flask 应用。"""
    _configure_logging()

    app = Flask(__name__,
                template_folder=TEMPLATE_DIR,
                static_folder=os.path.join(os.path.dirname(TEMPLATE_DIR), 'static'),
                static_url_path='/static')
    app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
    app.config['JSON_AS_ASCII'] = False
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['TEMPLATES_AUTO_RELOAD'] = False

    app.register_blueprint(bp)
    from .api import register as register_api
    register_api(app)

    # WebSocket（可选依赖）
    try:
        from .ws import sock
        sock.init_app(app)
    except ImportError:
        log.warning('flask-sock 未安装，WebSocket 不可用，前端将回退到轮询')

    @app.route('/favicon.ico')
    def favicon():
        return '', 204

    @app.errorhandler(413)
    def too_large(e):
        return _error_payload('file_too_large',
                              f'文件超过大小限制（{MAX_CONTENT_LENGTH // (1024 * 1024)} MB）',
                              '请压缩文件或拆分后再上传', 413)

    @app.errorhandler(404)
    def handle_404(e):
        if _wants_json():
            return _error_payload('not_found', '资源不存在', '检查 URL 是否正确', 404)
        from . import branding
        return render_template('404.html', brand=branding.public_brand()), 404

    @app.errorhandler(AppError)
    def handle_app_error(e: AppError):
        if _wants_json():
            return jsonify(e.to_dict()), e.status
        from . import branding
        return render_template('error.html', error=e, brand=branding.public_brand()), e.status

    @app.errorhandler(Exception)
    def handle_any(e):
        log.exception('Unhandled exception')
        if hasattr(e, 'code') and hasattr(e, 'name'):  # werkzeug HTTPException
            return _error_payload(str(getattr(e, 'name', 'http_error')),
                                  f'{e.name}: {e.description}', '检查请求参数', e.code)
        if _wants_json():
            return _error_payload(E_INTERNAL, '服务器内部错误，请查看后台日志',
                                  '可尝试刷新页面或重新上传文件', 500)
        return render_template('error.html',
                               error=AppError(E_INTERNAL, '服务器内部错误',
                                              '请查看后台日志或稍后重试'),
                               brand=None), 500

    # 启动恢复：先恢复可恢复的任务，再清理真正的孤儿目录
    try:
        n = tasks.recover_from_disk()
        if n:
            log.info('已从磁盘恢复 %d 个历史任务', n)
    except Exception as e:
        log.warning('任务恢复失败: %s', e)
    try:
        n = tasks.cleanup_expired()
        if n:
            log.info('已清理 %d 个过期任务', n)
    except Exception as e:
        log.warning('过期清理失败: %s', e)
    try:
        n = tasks.cleanup_all_orphans()
        if n:
            log.info('已清理 %d 个孤立目录', n)
    except Exception as e:
        log.warning('孤立目录清理失败: %s', e)

    if start_workers:
        try:
            from .worker import run_conversion
            jobs.start(run_conversion)
        except Exception as e:  # pragma: no cover
            log.error('任务队列启动失败: %s', e)

    _install_teardown(app)
    log.info('md2pdf %s 就绪（输出目录 %s）', __version__, OUTPUT_DIR)
    return app


def _install_teardown(app) -> None:
    @app.cli.command('engines')
    def engines_command():  # pragma: no cover - 命令行工具
        from .engine import engine_status
        import json
        print(json.dumps(engine_status(force=True), ensure_ascii=False, indent=2))


def run():
    """开发服务器入口。"""
    app = create_app()
    logging.info('=' * 56)
    logging.info('md2pdf %s 已启动', __version__)
    logging.info('工作台: http://127.0.0.1:%d/', DEFAULT_PORT)
    logging.info('历史任务: http://127.0.0.1:%d/history', DEFAULT_PORT)
    logging.info('API 文档: 见 README / API_Contract')
    logging.info('=' * 56)
    try:
        from .renderer import warmup
        warmup()
    except Exception as e:  # pragma: no cover
        logging.warning('渲染引擎预热失败: %s', e)
    app.run(host=DEFAULT_HOST, port=DEFAULT_PORT, debug=False, use_reloader=False, threaded=True)


_application = None


def __getattr__(name):
    """惰性提供 gunicorn 入口：md2pdf.app_factory:application。

    不在 import 时创建应用，避免测试/CLI 场景意外启动工作线程。
    """
    global _application
    if name == 'application':
        if _application is None:
            _application = create_app()
        return _application
    raise AttributeError(name)
