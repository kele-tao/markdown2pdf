/* md2pdf 主前端
 * PM-driven 改进：
 * - WebSocket 实时进度（失败回退到轮询）
 * - 错误码 → 友好提示 + 可操作建议
 * - 预设主题一键应用
 * - 转换结果仪表盘（成功/失败/单文件操作）
 * - localStorage 历史记录
 * - 键盘快捷键
 * - 重置流程
 * - 离开页面保护
 */
(function () {
    'use strict';

    // ===== 工具 =====
    const $ = (sel) => document.querySelector(sel);
    const $$ = (sel) => Array.from(document.querySelectorAll(sel));
    const t = (key, vars) => {
        const lang = window.CURRENT_LANG || 'zh';
        let s = (window.I18N[lang] && window.I18N[lang][key]) || key;
        if (vars) for (const k of Object.keys(vars)) s = s.replace('{' + k + '}', vars[k]);
        return s;
    };

    let toastTimer = null;
    function showToast(msg, kind) {
        const el = $('#toast');
        el.textContent = msg;
        el.className = 'toast' + (kind ? ' status ' + kind : '');
        el.classList.remove('hidden');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.add('hidden'), 3500);
    }

    // ===== 样式持久化 =====
    const STYLE_STORAGE_KEY = 'md2pdf.style';
    function saveStyle() {
        const data = {};
        $$('#style-grid select, .color-row input, .extra-options input, .extra-options select').forEach(el => {
            if (el.id) data[el.id] = el.type === 'checkbox' ? el.checked : el.value;
        });
        localStorage.setItem(STYLE_STORAGE_KEY, JSON.stringify(data));
    }
    function restoreStyle() {
        try {
            const data = JSON.parse(localStorage.getItem(STYLE_STORAGE_KEY) || '{}');
            Object.keys(data).forEach(k => {
                const el = $('#' + k);
                if (!el) return;
                if (el.type === 'checkbox') el.checked = data[k];
                else el.value = data[k];
            });
        } catch (e) { /* 忽略 */ }
    }
    function autoSaveStyle() {
        $$('#style-grid select, .color-row input, .extra-options input, .extra-options select').forEach(el => {
            el.addEventListener('change', saveStyle);
        });
    }

    function showErrorModal(title, message, suggestion, kind) {
        $('#modal-title').textContent = title;
        $('#modal-message').textContent = message;
        $('#modal-suggestion').textContent = suggestion || '';
        $('#modal-suggestion').classList.toggle('hidden', !suggestion);
        const icon = $('.modal-icon');
        icon.className = 'modal-icon ' + (kind || 'warning');
        icon.textContent = kind === 'danger' ? '✕' : kind === 'success' ? '✓' : '⚠';
        $('#error-modal').classList.remove('hidden');
    }
    function hideErrorModal() { $('#error-modal').classList.add('hidden'); }

    // ===== 状态 =====
    const state = {
        taskId: null,
        mode: 'markdown',
        uploadType: 'zip',
        previewFiles: [],
        step: 1,
        pollTimer: null,
        ws: null,
        inProgress: false,
        currentPreset: 'default',
        availableFonts: window.AVAILABLE_FONTS || {},
    };

    // ===== i18n =====
    function applyI18n() {
        $$('[data-i18n]').forEach(el => {
            const key = el.getAttribute('data-i18n');
            const text = t(key);
            if (text) el.textContent = text;
        });
        // 预设主题标签
        $$('.preset-chip').forEach(chip => {
            const name = chip.dataset.preset;
            const labelKey = 'preset_' + name;
            const label = t(labelKey);
            if (label) chip.textContent = label;
        });
    }

    function setLang(lang) {
        window.CURRENT_LANG = lang;
        document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
        const cur = $('.lang-current'), other = $('.lang-other');
        if (lang === 'zh') { cur.textContent = '中'; other.textContent = 'EN'; }
        else { cur.textContent = 'EN'; other.textContent = '中'; }
        localStorage.setItem('md2pdf.lang', lang);
        applyI18n();
    }

    // ===== 主题 =====
    function setTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        localStorage.setItem('md2pdf.theme', theme);
        const light = $('#hljs-light'), dark = $('#hljs-dark');
        if (theme === 'dark') { light.disabled = true; dark.disabled = false; }
        else                  { light.disabled = false; dark.disabled = true; }
    }

    // ===== 步骤指示 =====
    function setStep(n) {
        state.step = n;
        $$('.step').forEach(el => {
            const s = +el.getAttribute('data-step');
            el.classList.toggle('active', s === n);
            el.classList.toggle('done',   s <  n);
        });
    }

    // PM #15: Word 模式下禁用预设主题按钮
    function syncPresetEnabled() {
        const enabled = state.mode === 'markdown';
        $$('.preset-chip').forEach(c => {
            c.disabled = !enabled;
            c.classList.toggle('style-disabled', !enabled);
        });
    }

    // ===== 状态消息 =====
    function setStatus(msg, kind) {
        const el = $('#upload-status');
        el.textContent = msg;
        el.className = 'status ' + (kind || 'info');
        el.classList.remove('hidden');
    }
    function setSuggestion(msg) {
        const el = $('#upload-suggestion');
        if (msg) { el.textContent = msg; el.classList.remove('hidden'); }
        else { el.classList.add('hidden'); }
    }
    function hideStatus() { $('#upload-status').classList.add('hidden'); }

    // ===== 填充下拉 =====
    function populateSelects() {
        const setSelect = (id, options, defaultValue) => {
            const sel = document.getElementById(id);
            sel.innerHTML = '';
            options.forEach(o => {
                const opt = document.createElement('option');
                opt.value = o.value;
                opt.textContent = o.label;
                if (o.value === defaultValue) opt.selected = true;
                sel.appendChild(opt);
            });
        };
        setSelect('font_family',  window.OPTIONS.font_family,  window.DEFAULTS.font_family);
        setSelect('font_size',    window.OPTIONS.font_size,    window.DEFAULTS.font_size);
        setSelect('page_margin',  window.OPTIONS.page_margin,  window.DEFAULTS.page_margin);
        setSelect('text_align',   window.OPTIONS.text_align,   window.DEFAULTS.text_align);
        setSelect('line_height',  window.OPTIONS.line_height,  window.DEFAULTS.line_height);
        setSelect('code_theme',   window.OPTIONS.code_theme,   window.DEFAULTS.code_theme);
    }

    // ===== 字体可用性 =====
    function checkFontAvailability() {
        const sel = $('#font_family');
        const hint = $('#font-hint');
        const opts = Array.from(sel.options);
        opts.forEach(o => {
            const def = window.OPTIONS.font_family.find(x => x.value === o.value);
            if (!def || !def.probe) return;
            const found = state.availableFonts[def.probe] || [];
            if (found.length === 0) {
                o.dataset.unavailable = '1';
                o.textContent = o.textContent + ' ⚠';
            } else {
                o.textContent = o.textContent + ' ✓';
            }
        });
        sel.addEventListener('change', () => {
            const def = window.OPTIONS.font_family.find(x => x.value === sel.value);
            if (!def) { hint.textContent = ''; return; }
            const found = state.availableFonts[def.probe] || [];
            hint.textContent = found.length === 0 ? t('font_unavailable') : '';
        });
    }

    // ===== 预设主题 =====
    function applyPreset(name) {
        const p = window.PRESETS[name];
        if (!p) return;
        state.currentPreset = name;
        $$('.preset-chip').forEach(c => c.classList.toggle('active', c.dataset.preset === name));
        ['font_family', 'font_size', 'page_margin', 'text_align', 'line_height',
         'text_color', 'heading_color', 'link_color', 'code_theme'].forEach(k => {
            const el = $('#' + k);
            if (el && p[k] !== undefined) el.value = p[k];
        });
        if (state.taskId && state.mode === 'markdown') generatePreview();
    }

    // ===== 模式切换 =====
    function onModeChange() {
        const isMd = $('input[name="mode"]:checked').value === 'markdown';
        state.mode = isMd ? 'markdown' : 'word';
        $('#style-grid').classList.toggle('style-disabled', !isMd);
        $('#preset-row').classList.toggle('style-disabled', !isMd);
        syncPresetEnabled();
        $('#style-disabled-hint').hidden = isMd;
        $('#preview-btn').disabled = !isMd || !state.taskId;
        const sub = $('.dropzone-hint');
        sub.textContent = isMd ? t('drop_subhint') : t('drop_subhint_word');
    }

    // ===== 上传 =====
    async function upload(files) {
        if (!files || files.length === 0) return;

        const fd = new FormData();
        fd.append('mode', state.mode);
        fd.append('upload_type', state.uploadType);
        if (state.uploadType === 'zip') {
            fd.append('zipfile', files[0]);
        } else {
            for (const f of files) fd.append('files[]', f, f.webkitRelativePath || f.name);
        }

        setStatus(t('status_uploading'), 'info');
        setSuggestion('');
        $('#preview-btn').disabled = true;
        $('#convert-btn').disabled = true;
        $('#preview-file-row').classList.add('hidden');
        $('#preview-placeholder').classList.remove('hidden');
        $('#preview-frame').src = 'about:blank';

        try {
            const r = await fetch('/prepare_upload', { method: 'POST', body: fd });
            const data = await r.json();
            if (!r.ok) {
                // 后端错误响应带 code/suggestion
                showErrorModal(getErrorTitle(data.code), data.error || 'Upload failed', data.suggestion);
                throw new Error(data.error || 'Upload failed');
            }

            state.taskId = data.task_id;
            sessionStorage.setItem('md2pdf.taskId', data.task_id);
            state.previewFiles = data.preview_files || [];
            $('#convert-btn').disabled = false;
            $('#upload-extra').classList.remove('hidden');

            if (data.warning === 'uploaded_but_no_md') {
                setStatus(t('status_no_md'), 'warning');
                setStep(3);
            } else if (state.mode === 'markdown' && state.previewFiles.length > 0) {
                setStatus(t('status_ready_md', { n: state.previewFiles.length }), 'success');
                const sel = $('#preview-file-select');
                sel.innerHTML = '';
                state.previewFiles.forEach(f => {
                    const opt = document.createElement('option');
                    opt.value = f; opt.textContent = f;
                    sel.appendChild(opt);
                });
                $('#preview-file-row').classList.remove('hidden');
                $('#preview-btn').disabled = false;
                setStep(3);
                generatePreview();
            } else {
                setStatus(t('status_ready_word'), 'success');
                setStep(4);
            }

            saveHistory();
        } catch (e) {
            setStatus(t('status_error', { msg: e.message }), 'danger');
            state.taskId = null;
        }
    }

    function getErrorTitle(code) {
        const titles = {
            no_files: '没有文件', invalid_zip: 'ZIP 文件无效',
            empty_zip: 'ZIP 为空', no_matching_files: '没有可处理的文件',
            file_too_large: '文件过大', pandoc_missing: '缺少 pandoc',
            xelatex_missing: '缺少 XeLaTeX', font_missing: '字体缺失',
            path_traversal: '非法路径', task_not_found: '任务不存在',
            task_invalid_state: '任务状态异常', conversion_timeout: '转换超时',
            disk_full: '磁盘空间不足', sample_not_found: '示例文件不存在',
        };
        return titles[code] || '出错了';
    }

    // ===== 预览 =====
    let previewToken = 0;
    async function generatePreview() {
        if (!state.taskId) return;
        const sel = $('#preview-file-select');
        const file = sel.value;
        if (!file) { showToast(t('toast_no_preview')); return; }

        const myToken = ++previewToken;
        $('#preview-loading').classList.remove('hidden');
        $('#preview-placeholder').classList.add('hidden');
        $('#preview-btn').disabled = true;

        const payload = {
            task_id: state.taskId,
            style_options: getStyleOptions(),
            preview_file: file,
        };
        try {
            const r = await fetch('/preview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            if (!r.ok) throw new Error(await r.text());
            if (myToken !== previewToken) return;
            const blob = await r.blob();
            const url = URL.createObjectURL(blob);
            const frame = $('#preview-frame');
            frame.onload = () => {
                if (myToken === previewToken) $('#preview-loading').classList.add('hidden');
            };
            frame.src = url;
        } catch (e) {
            showToast(t('toast_preview_failed', { msg: e.message }), 'danger');
            $('#preview-loading').classList.add('hidden');
            $('#preview-placeholder').classList.remove('hidden');
        } finally {
            $('#preview-btn').disabled = false;
        }
    }

    // ===== 转换 =====
    function getStyleOptions() {
        return {
            font_family:   $('#font_family').value,
            font_size:     $('#font_size').value,
            page_margin:   $('#page_margin').value,
            text_align:    $('#text_align').value,
            line_height:   $('#line_height').value,
            code_theme:    $('#code_theme').value,
            text_color:    $('#text_color').value,
            heading_color: $('#heading_color').value,
            link_color:    $('#link_color').value,
            // 新增
            header_text:   $('#header_text')?.value || '',
            footer_text:   $('#footer_text')?.value || '',
            enable_mathjax: $('#enable_mathjax')?.checked ?? true,
            show_page_number: $('#show_page_number')?.checked ?? true,
            merge_into_single: $('#merge_into_single')?.checked ?? false,
        };
    }

    async function startConversion() {
        if (!state.taskId) { showToast(t('toast_upload_first')); return; }

        const btn = $('#convert-btn');
        btn.disabled = true;
        btn.querySelector('.btn-text').textContent = t('convert_btn_loading');
        state.inProgress = true;
        $('#progress-wrap').classList.remove('hidden');
        $('#result-dashboard').classList.add('hidden');
        $('#log-container').innerHTML = '';
        $('#progress-bar').style.width = '0%';
        $('#progress-bar').textContent = '0%';
        $('#progress-bar').classList.remove('bg-danger', 'bg-success');
        setStep(4);
        // 滚到结果区
        document.getElementById('card-convert').scrollIntoView({ behavior: 'smooth', block: 'start' });

        try {
            const r = await fetch('/start_conversion', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ task_id: state.taskId, style_options: state.mode === 'markdown' ? getStyleOptions() : {} }),
            });
            const data = await r.json();
            if (!r.ok) {
                showErrorModal(getErrorTitle(data.code), data.error, data.suggestion);
                throw new Error(data.error || 'Failed');
            }
            appendLog(`转换任务已开始，ID: ${data.task_id}`);
            subscribeProgress(data.task_id);
        } catch (e) {
            showToast(t('toast_convert_failed', { msg: e.message }), 'danger');
            btn.disabled = false;
            btn.querySelector('.btn-text').textContent = t('convert_btn');
            state.inProgress = false;
        }
    }

    // ===== 进度：WebSocket 优先，回退到轮询 =====
    function subscribeProgress(taskId) {
        if (state.ws) { try { state.ws.close(); } catch (e) {} state.ws = null; }
        if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }

        const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${proto}//${location.host}/ws/${taskId}`;
        let ws;
        try {
            ws = new WebSocket(wsUrl);
        } catch (e) {
            console.warn('WS not supported, falling back to polling', e);
            startPolling(taskId);
            return;
        }

        let opened = false;
        const wsTimeout = setTimeout(() => {
            if (!opened) {
                try { ws.close(); } catch (e) {}
                startPolling(taskId);
            }
        }, 2000);

        ws.onopen = () => {
            opened = true;
            clearTimeout(wsTimeout);
        };
        ws.onmessage = (ev) => {
            try {
                const data = JSON.parse(ev.data);
                handleProgress(data);
            } catch (e) { console.warn('WS msg parse error', e); }
        };
        ws.onerror = () => { /* onclose will handle */ };
        ws.onclose = () => {
            clearTimeout(wsTimeout);
            if (state.ws === ws) state.ws = null;
        };
        state.ws = ws;
    }

    function startPolling(taskId) {
        if (state.pollTimer) clearInterval(state.pollTimer);
        const tick = async () => {
            try {
                const r = await fetch('/status/' + taskId);
                const d = await r.json();
                handleProgress(d);
            } catch (e) {
                appendLog('⚠ 轮询失败: ' + e.message, 'warn');
            }
        };
        tick();
        state.pollTimer = setInterval(tick, 1500);
    }

    function handleProgress(data) {
        $('#progress-bar').style.width = (data.progress || 0) + '%';
        $('#progress-bar').textContent = (data.progress || 0) + '%';
        (data.logs || []).forEach(log => appendLog(log.log, classifyLog(log.log)));

        if (data.state === 'SUCCESS') {
            finishTask(true, data);
        } else if (data.state === 'FAILURE') {
            finishTask(false, data);
        }
    }

    function finishTask(ok, data) {
        state.inProgress = false;
        if (state.ws) { try { state.ws.close(); } catch (e) {} state.ws = null; }
        if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }

        const btn = $('#convert-btn');
        btn.disabled = false;
        btn.querySelector('.btn-text').textContent = t('convert_btn');

        if (ok) {
            $('#progress-bar').classList.add('bg-success');
            showResultDashboard(data);
            saveHistory();
        } else {
            $('#progress-bar').classList.add('bg-danger');
            // 全局错误提示
            const title = getErrorTitle(data.error_code);
            showErrorModal(title, data.error || 'Unknown error', data.suggestion);
            // 也显示在结果区
            showInlineError(data);
        }
    }

    // ===== 结果仪表盘 =====
    function showResultDashboard(data) {
        const dashboard = $('#result-dashboard');
        dashboard.classList.remove('hidden');
        // 强制重新触发动画
        dashboard.style.animation = 'none';
        dashboard.offsetHeight; // reflow
        dashboard.style.animation = '';

        const files = data.result_files || [];
        const success = files.filter(f => f.status === 'success');
        const failed  = files.filter(f => f.status === 'failed');

        $('#summary-success').textContent = success.length;
        $('#summary-failed').textContent  = failed.length;
        $('#summary-total').textContent   = files.length;

        // 副标题
        const subtitle = failed.length === 0
            ? t('result_success_count', { n: success.length })
            : t('result_partial', { s: success.length, f: failed.length });
        $('#dashboard-subtitle').textContent = subtitle;

        $('#download-link').href = data.result_url || '#';
        $('#download-csv').hidden = true;

        // 文件列表
        const list = $('#result-files');
        list.innerHTML = '';
        files.forEach(f => {
            const row = document.createElement('div');
            row.className = 'file-row ' + f.status;
            const pages = f.pages !== null && f.pages !== undefined
                ? `${f.pages} ${t('result_total') === 'Total' ? 'p' : '页'}` : '';
            const sizeKB = f.size ? `${(f.size/1024).toFixed(1)} KB` : '';
            const errorBadge = f.status === 'failed'
                ? `<span class="badge badge-error">${t('result_file_failed')}</span>`
                : `<span class="badge badge-success">${pages || 'OK'}</span>`;
            // 用 inline 路由（PDF.js viewer，兼容所有浏览器）
            const inlineUrl = f.url ? f.url.replace('/download/', '/preview_inline/') : '#';
            const actions = f.status === 'success'
                ? `<a href="${inlineUrl}" target="_blank" title="${t('result_file_view')}">👁</a>
                   <a href="${f.url}" download title="${t('result_file_download')}">⬇</a>`
                : `<span class="file-error" title="${escapeAttr(f.error || '')}">${escapeText(f.error_code || 'error')}</span>`;
            row.innerHTML = `
                <div class="file-name" title="${escapeAttr(f.name)}">${escapeText(f.name)}</div>
                ${errorBadge}
                <div class="file-meta">${sizeKB}</div>
                <div class="file-actions">${actions}</div>
            `;
            list.appendChild(row);
        });

        // CSV 下载
        const csvBtn = $('#download-csv');
        if (csvBtn) { csvBtn.hidden = false; csvBtn.href = `/download/${data.task_id}/csv`; }

        updateBadgeCount(success.length);
        showToast(subtitle, failed.length === 0 ? 'success' : 'warning');
    }

    function showInlineError(data) {
        const errEl = $('#result-error');
        errEl.classList.remove('hidden');
        $('#error-title').textContent = getErrorTitle(data.error_code);
        $('#error-suggestion').textContent = data.suggestion || '';
    }

    function escapeText(s) {
        const d = document.createElement('div');
        d.textContent = s;
        return d.innerHTML;
    }
    function escapeAttr(s) { return escapeText(s).replace(/"/g, '&quot;'); }

    // ===== 重置 =====
    function reset() {
        if (state.inProgress) {
            if (!confirm(t('confirm_leave'))) return;
        }
        state.taskId = null;
        sessionStorage.removeItem('md2pdf.taskId');
        state.previewFiles = [];
        state.inProgress = false;
        if (state.ws) { try { state.ws.close(); } catch (e) {} state.ws = null; }
        if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }

        $('#file-input').value = '';
        $('#preview-btn').disabled = true;
        $('#convert-btn').disabled = true;
        $('#preview-frame').src = 'about:blank';
        $('#preview-file-row').classList.add('hidden');
        $('#progress-wrap').classList.add('hidden');
        $('#result-dashboard').classList.add('hidden');
        $('#preview-placeholder').classList.remove('hidden');
        $('#preview-loading').classList.add('hidden');
        hideStatus();
        setSuggestion('');
        applyPreset('default');
        setStep(1);
    }

    // ===== 日志 =====
    const MAX_LOG_LINES = 500;
    function appendLog(msg, kind) {
        const c = $('#log-container');
        // 限长：超过 MAX_LOG_LINES 就从顶部裁掉
        while (c.children.length >= MAX_LOG_LINES) c.removeChild(c.firstChild);
        const line = document.createElement('pre');
        line.className = 'log-line ' + (kind || classifyLog(msg));
        line.textContent = '> ' + msg;
        c.appendChild(line);
        c.scrollTop = c.scrollHeight;
    }
    function classifyLog(msg) {
        if (!msg) return '';
        if (msg.includes('❌') || /failed|error/i.test(msg)) return 'error';
        if (msg.includes('⚠')) return 'warn';
        if (msg.includes('🎉')) return 'success';
        if (msg.includes('开始') || msg.toLowerCase().includes('start')) return 'info';
        return '';
    }

    // ===== 追加文件 =====
    async function appendFiles(files) {
        if (!state.taskId || !files || files.length === 0) return;
        const fd = new FormData();
        fd.append('upload_type', state.uploadType);
        if (state.uploadType === 'zip') {
            fd.append('zipfile', files[0]);
        } else {
            for (const f of files) fd.append('files[]', f, f.webkitRelativePath || f.name);
        }
        setStatus(t('status_uploading'), 'info');
        try {
            const r = await fetch(`/append_files/${state.taskId}`, { method: 'POST', body: fd });
            const data = await r.json();
            if (!r.ok) {
                showErrorModal(getErrorTitle(data.code), data.error, data.suggestion);
                throw new Error(data.error || 'Append failed');
            }
            state.previewFiles = data.preview_files || [];
            setStatus(t('status_ready_md', { n: state.previewFiles.length }), 'success');
            // 重新填充预览下拉
            const sel = $('#preview-file-select');
            sel.innerHTML = '';
            state.previewFiles.forEach(f => {
                const opt = document.createElement('option');
                opt.value = f; opt.textContent = f;
                sel.appendChild(opt);
            });
            showToast(`已追加 ${data.added || 0} 个文件`);
        } catch (e) {
            setStatus(t('status_error', { msg: e.message }), 'danger');
        }
    }
    function saveHistory() {
        const hist = JSON.parse(localStorage.getItem('md2pdf.history') || '[]');
        const entry = {
            taskId: state.taskId,
            mode: state.mode,
            files: state.previewFiles.length || 1,
            preset: state.currentPreset,
            ts: Date.now(),
        };
        hist.unshift(entry);
        // 最多保留 10 条
        localStorage.setItem('md2pdf.history', JSON.stringify(hist.slice(0, 10)));
        renderHistory();
    }
    function renderHistory() {
        const list = $('#history-list');
        const hist = JSON.parse(localStorage.getItem('md2pdf.history') || '[]');
        if (hist.length === 0) {
            list.innerHTML = `<div class="history-empty">${t('history_empty')}</div>`;
            return;
        }
        list.innerHTML = hist.map(h => {
            const date = new Date(h.ts);
            const dateStr = date.toLocaleString(window.CURRENT_LANG === 'zh' ? 'zh-CN' : 'en-US');
            return `<div class="history-item">
                <span class="history-mode">${h.mode === 'word' ? '📄' : '📝'}</span>
                <span class="history-meta">${dateStr}</span>
                <span class="history-files">${h.files} files</span>
                <span class="history-preset">${h.preset}</span>
            </div>`;
        }).join('');
    }
    function updateBadgeCount(n) {
        const cur = parseInt(localStorage.getItem('md2pdf.totalFiles') || '0');
        const total = cur + n;
        localStorage.setItem('md2pdf.totalFiles', String(total));
        $('#badge-tasks').textContent = total;
    }

    // ===== 拖拽 =====
    function setupDropzone() {
        const dz = $('#dropzone');
        const input = $('#file-input');
        dz.addEventListener('click', () => input.click());
        input.addEventListener('change', e => upload(e.target.files));

        ['dragenter', 'dragover'].forEach(ev => {
            dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('drag-over'); });
        });
        ['dragleave', 'drop'].forEach(ev => {
            dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('drag-over'); });
        });
        dz.addEventListener('drop', e => {
            upload(e.dataTransfer.files);
        });
    }

    // ===== 快捷键 =====
    function setupKeyboard() {
        document.addEventListener('keydown', e => {
            // Ctrl/Cmd + Enter → 开始转换
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                if (!$('#convert-btn').disabled) startConversion();
            }
            // Ctrl/Cmd + R → 浏览器默认刷新，我们改成"重置"
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'r' && !e.shiftKey) {
                e.preventDefault();
                if (confirm(t('confirm_reset'))) reset();
            }
        });
        // 离开保护
        window.addEventListener('beforeunload', e => {
            if (state.inProgress) {
                e.preventDefault();
                e.returnValue = '';
                return '';
            }
        });
    }

    // ===== 启动 =====
    function init() {
        const savedLang = localStorage.getItem('md2pdf.lang');
        const browserLang = (navigator.language || 'zh').toLowerCase();
        setLang(savedLang || (browserLang.startsWith('zh') ? 'zh' : 'en'));

        const savedTheme = localStorage.getItem('md2pdf.theme') ||
            (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        setTheme(savedTheme);

        populateSelects();
        restoreStyle();
        checkFontAvailability();
        setupDropzone();
        setupKeyboard();
        renderHistory();
        syncPresetEnabled();
        autoSaveStyle();

        // 追加文件
        const appendInput = $('#append-input');
        if (appendInput) {
            appendInput.addEventListener('change', e => appendFiles(e.target.files));
        }
        const appendBtn = $('#append-btn');
        if (appendBtn) {
            appendBtn.addEventListener('click', () => {
                appendInput.accept = state.uploadType === 'zip' ? '.zip' : '';
                if (state.uploadType === 'folder') {
                    appendInput.webkitdirectory = true;
                    appendInput.directory = true;
                    appendInput.multiple = true;
                } else {
                    appendInput.webkitdirectory = false;
                    appendInput.directory = false;
                    appendInput.multiple = false;
                }
                appendInput.click();
            });
        }

        // 事件
        $('#lang-toggle').addEventListener('click', () => {
            setLang(window.CURRENT_LANG === 'zh' ? 'en' : 'zh');
        });
        $('#theme-toggle').addEventListener('click', () => {
            setTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
        });
        $$('input[name="mode"]').forEach(el => el.addEventListener('change', onModeChange));
        $$('input[name="upload_type"]').forEach(el => el.addEventListener('change', e => {
            state.uploadType = e.target.value;
        }));
        $('#preview-btn').addEventListener('click', generatePreview);
        $('#convert-btn').addEventListener('click', startConversion);
        $('#reset-btn').addEventListener('click', () => {
            if (confirm(t('confirm_reset'))) reset();
        });
        $('#preview-file-select').addEventListener('change', generatePreview);
        $('#close-preview-btn')?.addEventListener('click', () => $('#preview-frame').src = 'about:blank');
        $('#modal-close').addEventListener('click', hideErrorModal);
        $('#error-modal').addEventListener('click', e => {
            if (e.target === $('#error-modal')) hideErrorModal();
        });

        // 预设主题
        $$('.preset-chip').forEach(chip => {
            chip.addEventListener('click', () => {
                if (state.mode === 'markdown') applyPreset(chip.dataset.preset);
            });
        });

        // 样式变化触发预览
        $$('#style-grid select, .color-row input[type="color"]').forEach(el => {
            el.addEventListener('change', () => {
                // 切了任何样式选项都脱离当前预设
                $$('.preset-chip').forEach(c => c.classList.remove('active'));
                state.currentPreset = 'custom';
                if (state.taskId && state.mode === 'markdown') generatePreview();
            });
        });

        // 徽章
        $('#badge-tasks').textContent = localStorage.getItem('md2pdf.totalFiles') || '0';

        // PM #16: 恢复上次的 task_id（如果后端还认得）
        const savedTaskId = sessionStorage.getItem('md2pdf.taskId');
        if (savedTaskId) {
            fetch('/status/' + savedTaskId)
                .then(r => r.ok ? r.json() : null)
                .then(d => {
                    if (!d || d.state === 'UNKNOWN') {
                        sessionStorage.removeItem('md2pdf.taskId');
                        return;
                    }
                    state.taskId = savedTaskId;
                    $('#convert-btn').disabled = false;
                    if (d.state === 'SUCCESS') {
                        showResultDashboard(d);
                        setStep(4);
                    } else if (d.state === 'PROGRESS' || d.state === 'QUEUED') {
                        setStep(4);
                        $('#progress-wrap').classList.remove('hidden');
                        $('#convert-btn').querySelector('.btn-text').textContent = t('convert_btn_loading');
                        $('#convert-btn').disabled = true;
                        subscribeProgress(savedTaskId);
                    } else if (d.state === 'FAILURE') {
                        setStep(4);
                        showErrorModal(getErrorTitle(d.error_code), d.error, d.suggestion, 'danger');
                    }
                })
                .catch(() => sessionStorage.removeItem('md2pdf.taskId'));
        }

        setStep(1);
    }

    document.addEventListener('DOMContentLoaded', init);
})();
