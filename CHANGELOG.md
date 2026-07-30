# Changelog

All notable changes to md2pdf are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-07-30

### 🎉 Complete Rewrite

This is a ground-up rewrite from the v13 monolithic `app.py` (900 lines in one file) to a clean, modular, production-ready v2.0.

### Added

- **Modular backend**: split into 11 Python modules (`md2pdf/` package)
- **WebSocket real-time progress** (`/ws/<task_id>`) with automatic polling fallback
- **Built-in PDF.js viewer** (`/preview_inline/`) — works on any browser including mobile and locked-down corporate machines
- **Header / footer + page number** (CSS `@page` rules)
- **Math support** (MathJax injection, pending actual rendering)
- **Image size limits** for output PDF control
- **Image compression** via optional Pillow integration
- **Merge multiple files into a single PDF** option
- **Append files to existing task** (`/append_files/<task_id>`)
- **CSV summary report** standalone download
- **4 preset themes**: default / academic / modern / elegant
- **Style persistence** via `localStorage`
- **Recover completed tasks from disk** on service restart
- **PWA manifest** (installable as desktop app)
- **Light / dark theme** with system preference detection
- **Friendly error system**: every error has a code + message + actionable suggestion
- **Result dashboard** with success/failed counts and per-file actions
- **Real-time progress** with WebSocket and progress bar + live log
- **Toast notifications** for status changes
- **Keyboard shortcuts**: `Ctrl+Enter` to convert, `Ctrl+R` to reset
- **Confirmation dialogs** for destructive actions
- **Page-leave protection** during conversion
- **Built-in sample files** (`/sample/basic.md`, `/sample/advanced.md`)
- **Healthcheck endpoint** for orchestration (`/healthz` returns version)
- **Comprehensive test suite**: 36 unit + integration + E2E tests
- **Multi-stage production Dockerfile**
- **GitHub-friendly project structure** (`tests/`, `requirements.txt`, `requirements-dev.txt`)

### Changed

- **Templates**: single `templates/index.html` replaces inline 300+ lines of HTML
- **Frontend**: split into 3 focused JS modules (`i18n.js`, `options.js`, `app.js`) + 1 CSS file
- **Brand**: unified indigo-to-purple gradient color scheme
- **Log container**: capped at 500 lines (was unbounded)
- **ZIP output**: explicit UTF-8 filenames (no more Windows GBK gibberish)
- **Word conversion**: cross-platform font selection (was hardcoded `Microsoft YaHei`)
- **Upload filtering**: skips non-target file types in folder uploads
- **All error responses**: JSON instead of HTML

### Security

- **ZIP-bomb protection**: rejects archives with >10× uncompressed ratio or >1 GB total
- **Path traversal protection**: all user-supplied paths validated
- **Stronger input validation**: `mode` and `upload_type` whitelisted
- **Max upload size enforced**: 413 with friendly JSON

### Fixed

- Service no longer crashes when WeasyPrint system libraries are missing
- Empty uploads return actionable error
- Invalid ZIP returns descriptive error (not bare exception)
- Tasks directory disappearing is detected gracefully
- Concurrent task creation is thread-safe
- Memory leak: completed tasks no longer hold all logs forever

### Migration from v13

v13 was a single-file `app.py`. v2.0 is a Python package. To migrate:

- `python app.py` still works (entry point preserved)
- API endpoints and behavior are backward-compatible
- Output format unchanged: still ZIP of PDFs + CSV
- User data: existing `output/<task_id>/` directories are auto-recovered

---

## [1.3.0] - Earlier

Single-file Flask application (legacy). See git history.
