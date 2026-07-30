# md2pdf - Production Dockerfile
# Multi-stage build for smaller image

# ============================================
# Stage 1: Builder
# ============================================
FROM python:3.12-slim AS builder

# 替换为清华源（国内构建加速）
RUN sed -i 's|http://deb.debian.org/debian|https://mirrors.tuna.tsinghua.edu.cn/debian|g' /etc/apt/sources.list.d/debian.sources && \
    sed -i 's|http://security.debian.org/debian-security|https://mirrors.tuna.tsinghua.edu.cn/debian-security|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true

RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 编译时需要的系统依赖
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        build-essential \
        libpango-1.0-0-dev \
        libpangoft2-1.0-0 \
        libcairo2-dev \
        pkg-config && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# 先装依赖（利用 docker layer 缓存）
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# ============================================
# Stage 2: Runtime
# ============================================
FROM python:3.12-slim

LABEL maintainer="md2pdf contributors" \
      description="Convert Markdown / Word to beautifully typeset PDF" \
      version="2.0.0"

# 运行时系统依赖
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        # pandoc
        pandoc \
        # LaTeX (Word → PDF)
        texlive-xetex \
        texlive-lang-chinese \
        texlive-fonts-recommended \
        # 中文字体
        fonts-noto-cjk \
        fonts-noto-cjk-extra \
        # WeasyPrint 运行时依赖
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libcairo2 \
        libffi-dev \
        # 清理
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# 从 builder 复制 Python 包
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

WORKDIR /app

# 复制应用代码
COPY . /app

# 环境变量
ENV PYTHONIOENCODING=UTF-8 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1

# 启动 gunicorn
CMD ["gunicorn", "-w", "2", "-k", "gthread", "--threads", "4", \
     "-b", "0.0.0.0:8000", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "md2pdf.app_factory:application"]
