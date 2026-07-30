"""Flask 应用工厂 + 全局异常处理。"""
import logging
import os
import sys
import traceback

from flask import Flask, jsonify

from . import tasks
from .config import DEFAULT_HOST, DEFAULT_PORT, MAX_CONTENT_LENGTH, OUTPUT_DIR, TEMPLATE_DIR
from .errors import AppError, E_INTERNAL
from .routes import bp


def _configure_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(
        fmt='[%(asctime)s] [%(levelname)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    ))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def create_app() -> Flask:
    """构建 Flask 应用。"""
    _configure_logging()

    app = Flask(__name__,
                template_folder=TEMPLATE_DIR,
                static_folder=os.path.join(os.path.dirname(TEMPLATE_DIR), 'static'),
                static_url_path='/static')
    app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
    app.config['JSON_AS_ASCII'] = False
    # 防止客户端 XSS（虽然现在没用，但防患于未然）
    app.config['SESSION_COOKIE_HTTPONLY'] = True

    app.register_blueprint(bp)

    # WebSocket（可选依赖）
    try:
        from .ws import sock
        sock.init_app(app)
    except ImportError:
        logging.warning('flask-sock 未安装，WebSocket 不可用，前端将回退到轮询')

    @app.route('/favicon.ico')
    def favicon():
        return '', 204

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(error=f'文件超过大小限制（{MAX_CONTENT_LENGTH // (1024*1024)} MB）',
                       code='file_too_large',
                       suggestion='请压缩文件或拆分后再上传'), 413

    @app.errorhandler(AppError)
    def handle_app_error(e: AppError):
        return jsonify(e.to_dict()), e.status

    @app.errorhandler(404)
    def handle_404(e):
        return jsonify(error='资源不存在', code='not_found',
                       suggestion='检查 URL 是否正确'), 404

    @app.errorhandler(Exception)
    def handle_any(e):
        logging.getLogger().error('Unhandled exception: %s', e)
        traceback.print_exc()
        if hasattr(e, 'code') and hasattr(e, 'name'):
            return jsonify(error=f'{e.name}: {e.description}'), e.code
        return jsonify(error='服务器内部错误，请查看后台日志',
                       code=E_INTERNAL,
                       suggestion='可尝试刷新页面或重新上传文件'), 500

    # 启动时清理（捕获异常，确保服务能起来）
    try:
        n = tasks.cleanup_expired()
        if n:
            logging.info('Cleaned up %d expired tasks', n)
    except Exception as e:
        logging.warning('cleanup_expired failed: %s', e)
    try:
        n = tasks.cleanup_all_orphans()
        if n:
            logging.info('Cleaned up %d orphan task directories', n)
    except Exception as e:
        logging.warning('cleanup_all_orphans failed: %s', e)
    try:
        n = tasks.recover_from_disk()
        if n:
            logging.info('Recovered %d completed tasks from disk', n)
    except Exception as e:
        logging.warning('recover_from_disk failed: %s', e)

    return app


def run():
    """开发服务器入口。生产请用 gunicorn。"""
    app = create_app()
    logging.info('=' * 50)
    logging.info('md2pdf 已启动')
    logging.info('输出目录: %s', OUTPUT_DIR)
    logging.info('访问地址: http://%s:%d', DEFAULT_HOST, DEFAULT_PORT)
    logging.info('生产部署：gunicorn -w 2 -k gthread md2pdf.app_factory:create_app()')
    logging.info('=' * 50)
    # debug=False / use_reloader=False 是为了避免 spawn 子进程抢任务目录
    app.run(host=DEFAULT_HOST, port=DEFAULT_PORT, debug=False, use_reloader=False, threaded=True)


# 给 gunicorn 用的入口
application = create_app()
