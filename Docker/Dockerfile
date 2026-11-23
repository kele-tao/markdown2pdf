# md2pdf 3.0 —— 生产镜像
# 关键点：内置 Chromium（主渲染引擎）+ LibreOffice（Word 转换）+ 中文字体，
#         并预置离线 KaTeX 资源，镜像启动后不依赖任何外网 CDN。

FROM python:3.12-slim AS builder

RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple || true

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        build-essential pkg-config libpango-1.0-0-dev libpangoft2-1.0-0 libcairo2-dev \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt


FROM python:3.12-slim

LABEL maintainer="md2pdf contributors" \
      description="Convert Markdown / Word to beautifully typeset PDF" \
      version="3.0.0"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONIOENCODING=UTF-8 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    MD2PDF_PORT=8000 \
    MD2PDF_RENDER_ENGINE=auto

# 运行时依赖：
#   chromium        —— 主渲染引擎（HTML → PDF，执行 JavaScript 渲染 KaTeX）
#   libreoffice     —— Word → PDF 无损转换
#   fonts-noto-cjk  —— 中文可内嵌字体
#   libpango/cairo  —— WeasyPrint 降级引擎
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        chromium \
        libreoffice-writer \
        pandoc \
        fonts-noto-cjk \
        fonts-noto-cjk-extra \
        fonts-dejavu-core \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libcairo2 \
        libffi8 \
        curl \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

WORKDIR /app
COPY . /app

# 让 Playwright 复用镜像里的 chromium，避免容器内再下载
ENV PLAYWRIGHT_BROWSERS_PATH=/usr/bin \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1

RUN mkdir -p /app/output /app/data /app/user_templates && \
    useradd -m -u 10001 md2pdf && chown -R md2pdf:md2pdf /app
USER md2pdf

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

# 单 worker + 多线程：任务队列与 Chromium 打印线程都在进程内，避免多 worker 抢任务目录
CMD ["gunicorn", "-w", "1", "-k", "gthread", "--threads", "8", \
     "-b", "0.0.0.0:8000", \
     "--timeout", "300", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "md2pdf.app_factory:application"]
