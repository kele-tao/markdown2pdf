/* ui.js：通用 UI 组件（主题 / 语言 / toast / 模态框 / fetch 封装）。 */
(function () {
    'use strict';
    const UI = {};

    // ---------- 主题 ----------
    UI.applyTheme = function (theme) {
        document.documentElement.setAttribute('data-theme', theme);
        try { localStorage.setItem('md2pdf.theme', theme); } catch (e) { /* ignore */ }
        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.setAttribute('content', theme === 'dark' ? '#0d1117' : (window.__BOOT__?.brand?.theme_color || '#1d4ed8'));
    };
    UI.initTheme = function () {
        let theme = 'light';
        try {
            theme = localStorage.getItem('md2pdf.theme')
                || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        } catch (e) { /* ignore */ }
        UI.applyTheme(theme);
        const btn = document.getElementById('theme-toggle');
        if (btn) btn.addEventListener('click', () => {
            const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            UI.applyTheme(next);
        });
    };

    // ---------- 语言 ----------
    UI.applyLang = function (lang) {
        window.CURRENT_LANG = lang;
        document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
        const zh = document.getElementById('lang-zh');
        const en = document.getElementById('lang-en');
        if (zh) zh.className = lang === 'zh' ? 'on' : 'off';
        if (en) en.className = lang === 'en' ? 'on' : 'off';
        try { localStorage.setItem('md2pdf.lang', lang); } catch (e) { /* ignore */ }
        document.querySelectorAll('[data-i18n]').forEach(el => {
            const key = el.getAttribute('data-i18n');
            const text = window.t(key);
            if (text && text !== key) el.textContent = text;
        });
        document.querySelectorAll('[data-i18n-ph]').forEach(el => {
            const key = el.getAttribute('data-i18n-ph');
            const text = window.t(key);
            if (text && text !== key) el.setAttribute('placeholder', text);
        });
        if (UI._onLangChange) UI._onLangChange(lang);
    };
    UI.initLang = function (onChange) {
        UI._onLangChange = onChange;
        let lang = 'zh';
        try {
            lang = localStorage.getItem('md2pdf.lang')
                || ((navigator.language || 'zh').toLowerCase().startsWith('zh') ? 'zh' : 'en');
        } catch (e) { /* ignore */ }
        const btn = document.getElementById('lang-toggle');
        if (btn) btn.addEventListener('click', () => {
            UI.applyLang(window.CURRENT_LANG === 'zh' ? 'en' : 'zh');
        });
        UI.applyLang(lang);
    };

    // ---------- 图标 ----------
    UI.icon = function (name) {
        return '<svg aria-hidden="true"><use href="#i-' + name + '"/></svg>';
    };

    // ---------- Toast ----------
    UI.toast = function (message, kind) {
        const stack = document.getElementById('toast-stack');
        if (!stack) return;
        const el = document.createElement('div');
        el.className = 'toast ' + (kind || 'info');
        const iconName = kind === 'success' ? 'check-circle' : kind === 'danger' ? 'alert'
            : kind === 'warning' ? 'alert' : 'file';
        el.innerHTML = UI.icon(iconName) + '<span></span>';
        el.querySelector('span').textContent = message;
        stack.appendChild(el);
        setTimeout(() => {
            el.style.transition = 'opacity .2s, transform .2s';
            el.style.opacity = '0';
            el.style.transform = 'translateY(6px)';
            setTimeout(() => el.remove(), 220);
        }, 3600);
    };

    // ---------- 模态框 ----------
    UI.modal = function (opts) {
        const box = document.getElementById('modal');
        if (!box) return Promise.resolve(false);
        const ok = document.getElementById('modal-ok');
        const cancel = document.getElementById('modal-cancel');
        document.getElementById('modal-title').textContent = opts.title || '';
        document.getElementById('modal-msg').textContent = opts.message || '';
        const sug = document.getElementById('modal-suggestion');
        if (opts.suggestion) {
            sug.textContent = opts.suggestion;
            sug.classList.remove('hidden');
        } else {
            sug.classList.add('hidden');
        }
        ok.textContent = opts.okText || window.t('modal_close');
        cancel.classList.toggle('hidden', !opts.confirm);
        if (opts.confirm) cancel.textContent = opts.cancelText || window.t('cancel');
        box.classList.remove('hidden');
        ok.focus();
        return new Promise(resolve => {
            function cleanup(result) {
                box.classList.add('hidden');
                ok.removeEventListener('click', onOk);
                cancel.removeEventListener('click', onCancel);
                box.removeEventListener('keydown', onKey);
                box.removeEventListener('click', onBackdrop);
                resolve(result);
            }
            function onOk() { cleanup(true); }
            function onCancel() { cleanup(false); }
            function onKey(e) {
                if (e.key === 'Escape') cleanup(false);
                if (e.key === 'Enter' && !opts.confirm) cleanup(true);
                if (e.key === 'Tab') {
                    const focusables = [ok, cancel].filter(b => !b.classList.contains('hidden'));
                    const idx = focusables.indexOf(document.activeElement);
                    e.preventDefault();
                    const next = focusables[(idx + (e.shiftKey ? -1 : 1) + focusables.length) % focusables.length];
                    if (next) next.focus();
                }
            }
            function onBackdrop(e) { if (e.target === box) cleanup(false); }
            ok.addEventListener('click', onOk);
            cancel.addEventListener('click', onCancel);
            box.addEventListener('keydown', onKey);
            box.addEventListener('click', onBackdrop);
        });
    };

    UI.confirm = function (message, title) {
        return UI.modal({
            title: title || window.t('modal_title_warn'),
            message, confirm: true,
            okText: window.t('confirm'), cancelText: window.t('cancel')
        });
    };

    // ---------- fetch：统一错误响应 code/message/suggestion ----------
    UI.request = async function (url, options) {
        const resp = await fetch(url, options);
        const ctype = resp.headers.get('content-type') || '';
        if (!resp.ok) {
            let payload = {};
            if (ctype.includes('application/json')) {
                try { payload = await resp.json(); } catch (e) { /* ignore */ }
            } else {
                payload = { message: (await resp.text() || '').slice(0, 300) };
            }
            const err = new Error(payload.message || payload.error || ('HTTP ' + resp.status));
            err.code = payload.code || 'http_' + resp.status;
            err.suggestion = payload.suggestion || '';
            err.status = resp.status;
            throw err;
        }
        if (ctype.includes('application/json')) return resp.json();
        return resp;
    };

    UI.errorTitle = function (code) {
        const map = {
            no_files: 'error_title_no_files', invalid_zip: 'error_title_invalid_zip',
            no_matching_files: 'error_title_no_matching_files', file_too_large: 'error_title_file_too_large',
            engine_unavailable: 'error_title_engine_unavailable', word_engine_missing: 'error_title_word_engine_missing',
            libreoffice_missing: 'error_title_libreoffice_missing', path_traversal: 'error_title_path_traversal',
            task_not_found: 'error_title_task_not_found', task_invalid_state: 'error_title_task_invalid_state',
            conversion_timeout: 'error_title_conversion_timeout', queue_full: 'error_title_queue_full',
            zip_bomb: 'error_title_zip_bomb', unauthorized: 'error_title_unauthorized',
            quota_exceeded: 'error_title_quota_exceeded',
        };
        return window.t(map[code] || 'error_title_default');
    };

    UI.showError = function (err) {
        return UI.modal({
            title: UI.errorTitle(err.code),
            message: err.message || String(err),
            suggestion: err.suggestion || '',
        });
    };

    // ---------- 小工具 ----------
    UI.fmtBytes = function (bytes) {
        if (!bytes && bytes !== 0) return '—';
        const units = ['B', 'KB', 'MB', 'GB'];
        let i = 0, n = Number(bytes);
        while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
        return (i === 0 ? n : n.toFixed(1)) + ' ' + units[i];
    };
    UI.fmtDuration = function (sec) {
        if (sec === null || sec === undefined || sec === '') return '—';
        const s = Number(sec);
        if (isNaN(s)) return '—';
        if (s < 60) return s.toFixed(1) + 's';
        const m = Math.floor(s / 60), r = Math.round(s % 60);
        return m + 'm ' + r + 's';
    };
    UI.fmtTime = function (ts) {
        if (!ts) return '—';
        const d = new Date(Number(ts) * 1000);
        if (isNaN(d.getTime())) return '—';
        const p = n => String(n).padStart(2, '0');
        return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
            + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
    };
    UI.escape = function (text) {
        const div = document.createElement('div');
        div.textContent = text == null ? '' : String(text);
        return div.innerHTML;
    };

    window.UI = UI;
})();
