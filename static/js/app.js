/* app.js — 工作台主逻辑：上传 → 模板/预览 → 队列转换 → 结果下载。 */
(function () {
    'use strict';

    const BOOT = window.__BOOT__ || {};
    const $ = sel => document.querySelector(sel);
    const $$ = sel => Array.from(document.querySelectorAll(sel));
    const t = (k, v) => window.t(k, v);

    const state = {
        taskId: null,
        mode: 'markdown',
        uploadType: 'zip',
        previewFiles: [],
        themeId: (BOOT.themes && BOOT.themes[0] && BOOT.themes[0].id) || 'classic',
        step: 1,
        inProgress: false,
        ws: null,
        pollTimer: null,
        lastState: null,
        previewToken: 0,
        resultFiles: [],
        availableFonts: BOOT.fonts || {}
    };

    // ==================== 样式持久化 ====================
    const STYLE_KEY = 'md2pdf.style.v3';

    function collectStyle() {
        const style = { theme: state.themeId };
        (window.STYLE_FIELDS.select || []).forEach(id => {
            const el = document.getElementById(id);
            if (el && el.value) style[id] = el.value;
        });
        (window.STYLE_FIELDS.text || []).forEach(id => {
            const el = document.getElementById(id);
            if (el) style[id] = el.value;
        });
        (window.STYLE_FIELDS.range || []).forEach(id => {
            const el = document.getElementById(id);
            if (el) style[id] = Number(el.value);
        });
        (window.STYLE_FIELDS.check || []).forEach(id => {
            const el = document.getElementById(id);
            if (el) style[id] = el.checked;
        });
        (window.STYLE_FIELDS.color || []).forEach(id => {
            const el = document.getElementById(id);
            if (el) style[id] = el.value;
        });
        return style;
    }

    function applyStyle(style) {
        if (!style) return;
        (window.STYLE_FIELDS.select || []).forEach(id => {
            const el = document.getElementById(id);
            if (!el || style[id] === undefined || style[id] === null) return;
            const want = String(style[id]);
            el.value = want;
            if (el.value !== want) {
                // 模板里的值与下拉选项不完全一致时做包含匹配，避免下拉框空白
                const norm = s => String(s).replace(/["'\s]/g, '').toLowerCase();
                const target = norm(want);
                const match = Array.from(el.options).find(o => {
                    const n = norm(o.value);
                    return n === target || n.includes(target.split(',')[0]) || target.includes(n.split(',')[0]);
                });
                el.value = match ? match.value : (el.options[0] ? el.options[0].value : '');
            }
        });
        (window.STYLE_FIELDS.text || []).forEach(id => {
            const el = document.getElementById(id);
            if (el && style[id] !== undefined) el.value = style[id];
        });
        (window.STYLE_FIELDS.range || []).forEach(id => {
            const el = document.getElementById(id);
            if (el && style[id] !== undefined) el.value = style[id];
        });
        (window.STYLE_FIELDS.check || []).forEach(id => {
            const el = document.getElementById(id);
            if (el && style[id] !== undefined) el.checked = !!style[id];
        });
        (window.STYLE_FIELDS.color || []).forEach(id => {
            const el = document.getElementById(id);
            if (el && style[id]) el.value = style[id];
        });
        syncColorCodes();
    }

    function saveStyle() {
        try { localStorage.setItem(STYLE_KEY, JSON.stringify(collectStyle())); } catch (e) { /* ignore */ }
    }

    function restoreStyle() {
        let saved = null;
        try { saved = JSON.parse(localStorage.getItem(STYLE_KEY) || 'null'); } catch (e) { /* ignore */ }
        applyStyle(Object.assign({}, window.DEFAULT_STYLE, saved || {}));
        if (saved && saved.theme) selectTheme(saved.theme, false);
    }

    function syncColorCodes() {
        (window.STYLE_FIELDS.color || []).forEach(id => {
            const el = document.getElementById(id);
            const code = document.getElementById(id + '_code');
            if (el && code) code.textContent = el.value;
        });
    }

    // ==================== 主题模板 ====================
    function renderTemplates() {
        const grid = $('#template-grid');
        if (!grid) return;
        grid.innerHTML = '';
        (BOOT.themes || []).forEach(theme => {
            const label = theme.label || {};
            const desc = theme.description || {};
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'template-card' + (theme.id === state.themeId ? ' active' : '');
            btn.dataset.themeId = theme.id;
            btn.innerHTML = '<span class="template-thumb"><span class="t-line h"></span>'
                + '<span class="t-line w85"></span><span class="t-line w70"></span>'
                + '<span class="t-accent"></span><span class="t-line w60"></span></span>'
                + '<div class="t-name"></div><div class="t-desc"></div>';
            btn.querySelector('.t-name').textContent = (window.CURRENT_LANG === 'en' ? label.en : label.zh) || theme.id;
            btn.querySelector('.t-desc').textContent = (window.CURRENT_LANG === 'en' ? desc.en : desc.zh) || '';
            btn.addEventListener('click', () => {
                selectTheme(theme.id, true);
                saveStyle();
            });
            grid.appendChild(btn);
        });
    }

    function selectTheme(themeId, refreshPreview) {
        const theme = (BOOT.themes || []).find(x => x.id === themeId);
        if (!theme) return;
        state.themeId = themeId;
        $$('.template-card').forEach(c => c.classList.toggle('active', c.dataset.themeId === themeId));
        if (theme.style) applyStyle(theme.style);
        if (refreshPreview && state.taskId && state.mode === 'markdown') generatePreview();
    }

    // ==================== 下拉框 ====================
    function populateSelects() {
        const fill = (id, items, defaultVal) => {
            const sel = document.getElementById(id);
            if (!sel) return;
            sel.innerHTML = '';
            items.forEach(item => {
                const opt = document.createElement('option');
                opt.value = item.value;
                opt.textContent = item.label;
                if (item.value === defaultVal) opt.selected = true;
                sel.appendChild(opt);
            });
        };
        fill('font_family', window.OPTIONS.font_family, window.DEFAULT_STYLE.font_family);
        fill('font_size', window.OPTIONS.font_size, window.DEFAULT_STYLE.font_size);
        fill('page_margin', window.OPTIONS.page_margin, window.DEFAULT_STYLE.page_margin);
        fill('line_height', window.OPTIONS.line_height, window.DEFAULT_STYLE.line_height);
        fill('text_align', window.OPTIONS.text_align, window.DEFAULT_STYLE.text_align);
        fill('code_theme', (BOOT.codeThemes || []).map(c => ({
            value: c.id, label: c.label + (c.mode === 'dark' ? ' · 深色' : '')
        })), 'github');
    }

    function checkFonts() {
        const sel = $('#font_family');
        const hint = $('#font-hint');
        if (!sel) return;
        Array.from(sel.options).forEach(opt => {
            const def = window.OPTIONS.font_family.find(x => x.value === opt.value);
            if (!def || !def.probe) return;
            const found = state.availableFonts[def.probe] || [];
            opt.textContent = opt.textContent.replace(' ✓', '').replace(' ⚠', '')
                + (found.length ? ' ✓' : ' ⚠');
        });
        const updateHint = () => {
            const def = window.OPTIONS.font_family.find(x => x.value === sel.value);
            if (!def || !def.probe) { hint.textContent = ''; hint.className = 'hint'; return; }
            const found = state.availableFonts[def.probe] || [];
            hint.textContent = found.length ? '' : t('font_missing');
            hint.className = found.length ? 'hint' : 'hint warn';
        };
        sel.addEventListener('change', updateHint);
        updateHint();
    }

    // ==================== 步骤 ====================
    function setStep(n) {
        state.step = n;
        $$('.step').forEach(el => {
            const s = Number(el.dataset.step);
            el.classList.toggle('active', s === n);
            el.classList.toggle('done', s < n);
        });
    }

    // ==================== 提示 ====================
    function showAlert(msg, kind, suggestion) {
        const el = $('#upload-status');
        if (!el) return;
        el.className = 'alert ' + (kind || 'info');
        el.innerHTML = '';
        const icon = document.createElement('span');
        icon.innerHTML = UI.icon(kind === 'success' ? 'check-circle' : kind === 'danger' ? 'alert' : 'alert');
        el.appendChild(icon.firstChild);
        const body = document.createElement('div');
        const text = document.createElement('div');
        text.textContent = msg;
        body.appendChild(text);
        if (suggestion) {
            const sug = document.createElement('span');
            sug.className = 'suggestion';
            sug.textContent = suggestion;
            body.appendChild(sug);
        }
        el.appendChild(body);
        el.classList.remove('hidden');
    }

    function hideAlert() {
        const el = $('#upload-status');
        if (el) el.classList.add('hidden');
    }

    // ==================== 模式 / 上传方式 ====================
    function onModeChange() {
        const checked = document.querySelector('input[name="mode"]:checked');
        state.mode = checked ? checked.value : 'markdown';
        const fileInput = $('#file-input');
        if (fileInput) {
            fileInput.multiple = state.uploadType === 'folder';
            fileInput.accept = state.uploadType === 'zip' ? '.zip'
                : (state.mode === 'markdown' ? '.md,.markdown' : '.docx,.doc');
        }
        const sub = $('.dropzone-hint');
        if (sub) sub.textContent = state.mode === 'markdown' ? t('drop_subhint') : t('drop_subhint_word');
        const previewBtn = $('#preview-btn');
        if (previewBtn) previewBtn.disabled = !(state.mode === 'markdown' && state.taskId);
        const fileWrap = $('#preview-file-wrap');
        if (fileWrap && state.mode === 'word') fileWrap.hidden = true;
        $('.template-grid')?.classList.remove('style-disabled');
    }

    function onUploadTypeChange() {
        const checked = document.querySelector('input[name="upload_type"]:checked');
        state.uploadType = checked ? checked.value : 'zip';
        const fileInput = $('#file-input');
        if (fileInput) {
            fileInput.multiple = state.uploadType === 'folder';
            fileInput.accept = state.uploadType === 'zip' ? '.zip'
                : (state.mode === 'markdown' ? '.md,.markdown' : '.docx,.doc');
            if (state.uploadType === 'folder') fileInput.setAttribute('webkitdirectory', '');
            else fileInput.removeAttribute('webkitdirectory');
        }
    }

    // ==================== 上传 ====================
    function setUploading(busy) {
        const dz = $('#dropzone');
        if (dz) dz.style.pointerEvents = busy ? 'none' : '';
        if (dz) dz.style.opacity = busy ? '.6' : '';
    }

    function renderFileChips(files) {
        const box = $('#file-chips');
        if (!box) return;
        box.innerHTML = '';
        (files || []).slice(0, 12).forEach(name => {
            const chip = document.createElement('span');
            chip.className = 'file-chip';
            chip.innerHTML = UI.icon('file') + '<span></span>';
            chip.querySelector('span').textContent = name;
            chip.title = name;
            box.appendChild(chip);
        });
        if (files && files.length > 12) {
            const more = document.createElement('span');
            more.className = 'file-chip';
            more.textContent = '+' + (files.length - 12);
            box.appendChild(more);
        }
    }

    async function upload(files) {
        if (!files || !files.length) return;
        const fd = new FormData();
        fd.append('mode', state.mode);
        fd.append('upload_type', state.uploadType);
        if (state.uploadType === 'zip') {
            const zip = Array.from(files).find(f => /\.zip$/i.test(f.name));
            if (!zip) {
                UI.toast(window.t('error_title_invalid_zip') + '：请选择 .zip 文件', 'danger');
                return;
            }
            fd.append('zipfile', zip);
        } else {
            const list = Array.from(files);
            const pattern = state.mode === 'markdown' ? /\.(md|markdown)$/i : /\.(docx|doc)$/i;
            const matched = list.filter(f => pattern.test(f.webkitRelativePath || f.name));
            if (!matched.length) {
                UI.toast(t('error_title_no_matching_files'), 'danger');
                return;
            }
            matched.forEach(f => fd.append('files[]', f, f.webkitRelativePath || f.name));
            state.pendingChips = matched.map(f => f.webkitRelativePath || f.name);
        }

        setUploading(true);
        showAlert(t('uploading'), 'info');
        setStep(2);
        try {
            const data = await UI.request('/prepare_upload', { method: 'POST', body: fd });
            state.taskId = data.task_id;
            state.previewFiles = data.preview_files || [];
            try { sessionStorage.setItem('md2pdf.taskId', data.task_id); } catch (e) { /* ignore */ }
            $('#upload-extra').hidden = false;
            $('#convert-btn').disabled = false;
            renderFileChips(state.previewFiles.length ? state.previewFiles : (state.pendingChips || []));

            if (data.warning === 'uploaded_but_no_md') {
                showAlert(t('upload_no_md'), 'warning');
                setStep(3);
                $('#preview-btn').disabled = true;
            } else if (state.mode === 'markdown' && state.previewFiles.length) {
                showAlert(t('upload_ready_md', { n: state.previewFiles.length }), 'success');
                const sel = $('#preview-file-select');
                sel.innerHTML = '';
                state.previewFiles.forEach(name => {
                    const opt = document.createElement('option');
                    opt.value = name;
                    opt.textContent = name;
                    sel.appendChild(opt);
                });
                $('#preview-file-wrap').hidden = false;
                $('#preview-btn').disabled = false;
                setStep(3);
                generatePreview();
            } else {
                showAlert(t('upload_ready_word'), 'success');
                setStep(3);
                renderPreviewEmpty(t('preview_placeholder'));
            }
        } catch (err) {
            showAlert(err.message, 'danger', err.suggestion);
            UI.showError(err);
            state.taskId = null;
            setStep(2);
        } finally {
            setUploading(false);
        }
    }

    // ==================== 预览 ====================
    function renderPreviewEmpty(text) {
        const empty = $('#preview-empty');
        if (empty) {
            empty.classList.remove('hidden');
            const span = empty.querySelector('span');
            if (span) span.textContent = text;
            const svg = empty.querySelector('svg');
            if (svg) svg.style.display = '';
        }
    }

    async function generatePreview() {
        if (!state.taskId) { UI.toast(t('toast_upload_first'), 'warning'); return; }
        const sel = $('#preview-file-select');
        const file = sel && sel.value ? sel.value : (state.previewFiles[0] || '');
        if (!file) { UI.toast(t('toast_no_preview'), 'warning'); return; }

        const token = ++state.previewToken;
        const skeleton = $('#preview-skeleton');
        const empty = $('#preview-empty');
        const btn = $('#preview-btn');
        skeleton.classList.remove('hidden');
        empty.classList.add('hidden');
        btn.classList.add('loading');
        btn.disabled = true;
        $('#preview-name').textContent = file;

        try {
            const resp = await fetch('/preview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    task_id: state.taskId,
                    style_options: collectStyle(),
                    preview_file: file
                })
            });
            if (token !== state.previewToken) return;
            if (!resp.ok) {
                const text = await resp.text();
                throw new Error(text.slice(0, 240) || ('HTTP ' + resp.status));
            }
            const blob = await resp.blob();
            const url = URL.createObjectURL(blob);
            const frame = $('#preview-frame');
            const oldUrl = frame.dataset.url;
            frame.src = url;
            frame.dataset.url = url;
            if (oldUrl) setTimeout(() => URL.revokeObjectURL(oldUrl), 8000);
            const openBtn = $('#preview-open');
            openBtn.hidden = false;
            openBtn.onclick = () => window.open(url, '_blank', 'noopener');
            skeleton.classList.add('hidden');
            // 部分环境（内嵌 WebView / 未启用 PDF 插件）无法内嵌渲染，超时后给出可操作提示
            const hint = $('#preview-hint');
            if (hint) {
                hint.classList.add('hidden');
                setTimeout(() => {
                    const f = $('#preview-frame');
                    if (!f || !f.contentWindow || f.contentWindow.length < 0) hint.classList.remove('hidden');
                }, 4000);
            }
        } catch (err) {
            if (token !== state.previewToken) return;
            skeleton.classList.add('hidden');
            renderPreviewEmpty(t('toast_preview_failed', { msg: err.message }));
        } finally {
            if (token === state.previewToken) {
                btn.classList.remove('loading');
                btn.disabled = !state.taskId;
            }
        }
    }

    // ==================== 转换 ====================
    function resetResult() {
        $('#result').classList.add('hidden');
        $('#progress-block').classList.add('hidden');
        $('#log-box').innerHTML = '';
        $('#progress-bar').style.width = '0%';
        $('#progress-bar').className = 'progress-bar';
        $('#progress-pct').textContent = '0%';
        state.resultFiles = [];
    }

    function setProgress(stateName, progress) {
        $('#progress-block').classList.remove('hidden');
        const bar = $('#progress-bar');
        bar.style.width = Math.max(0, Math.min(100, progress)) + '%';
        bar.className = 'progress-bar' + (stateName === 'SUCCESS' ? ' is-success'
            : (stateName === 'FAILURE' || stateName === 'CANCELLED') ? ' is-danger' : '');
        $('#progress-pct').textContent = Math.round(progress) + '%';
        $('#progress-state-text').textContent = t('state_' + stateName) || stateName;
        const dot = $('#progress-dot');
        dot.className = 'dot ' + (stateName === 'SUCCESS' ? 'ok'
            : (stateName === 'FAILURE' || stateName === 'CANCELLED') ? 'err' : 'warn');
    }

    function appendLogs(logs) {
        const box = $('#log-box');
        if (!box || !logs) return;
        logs.forEach(item => {
            const line = document.createElement('div');
            const text = item.log || '';
            let cls = 'log-line';
            if (item.is_diag) cls += ' diag';
            else if (/❌|失败|error/i.test(text)) cls += ' error';
            else if (/⚠/.test(text)) cls += ' warn';
            else if (/✅|🎉/.test(text)) cls += ' ok';
            line.className = cls;
            line.textContent = text;
            box.appendChild(line);
        });
        while (box.children.length > 300) box.removeChild(box.firstChild);
        box.scrollTop = box.scrollHeight;
    }

    function startProgress(taskId) {
        closeStreams();
        state.inProgress = true;
        $('#convert-btn').disabled = true;
        $('#cancel-btn').hidden = false;
        $('#result').classList.add('hidden');
        $('#queue-hint').textContent = '';
        setProgress('QUEUED', 0);
        setStep(4);

        try {
            const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
            const ws = new WebSocket(proto + '//' + location.host + '/ws/' + taskId);
            state.ws = ws;
            ws.onmessage = ev => {
                try { handleStatus(JSON.parse(ev.data)); } catch (e) { /* ignore */ }
            };
            ws.onerror = () => { startPolling(taskId); };
            ws.onclose = () => {
                if (state.inProgress) startPolling(taskId);
            };
        } catch (e) {
            startPolling(taskId);
        }
    }

    function startPolling(taskId) {
        if (state.pollTimer) return;
        state.pollTimer = setInterval(async () => {
            try {
                const data = await UI.request('/status/' + taskId);
                handleStatus(data);
            } catch (e) { /* 网络抖动忽略 */ }
        }, 900);
    }

    function closeStreams() {
        if (state.ws) { try { state.ws.close(); } catch (e) { /* ignore */ } state.ws = null; }
        if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
    }

    function handleStatus(data) {
        if (!data || data.type === 'error') return;
        const stateName = data.state || 'UNKNOWN';
        state.lastState = stateName;
        setProgress(stateName, data.progress || 0);
        appendLogs(data.logs);
        if (data.queue_position) $('#queue-hint').textContent = '队列第 ' + data.queue_position + ' 位';
        if (stateName === 'SUCCESS' || stateName === 'FAILURE' || stateName === 'CANCELLED') {
            state.inProgress = false;
            closeStreams();
            $('#convert-btn').disabled = false;
            $('#cancel-btn').hidden = true;
            $('#queue-hint').textContent = '';
            renderResult(data);
        }
    }

    function renderResult(data) {
        const files = data.result_files || [];
        state.resultFiles = files;
        const ok = files.filter(f => f.status === 'success');
        const bad = files.filter(f => f.status === 'failed');
        const box = $('#result');
        box.classList.remove('hidden');

        const badge = $('#result-badge');
        const title = $('#result-title');
        if (data.state === 'CANCELLED') {
            badge.className = 'result-badge warn';
            badge.innerHTML = UI.icon('stop');
            title.textContent = t('state_CANCELLED');
        } else if (data.state === 'FAILURE') {
            badge.className = 'result-badge err';
            badge.innerHTML = UI.icon('alert');
            title.textContent = t('result_title_fail');
        } else if (bad.length) {
            badge.className = 'result-badge warn';
            badge.innerHTML = UI.icon('alert');
            title.textContent = t('result_title_partial');
        } else {
            badge.className = 'result-badge';
            badge.innerHTML = UI.icon('check');
            title.textContent = t('result_title_ok');
        }

        $('#stat-success').textContent = data.success_count != null ? data.success_count : ok.length;
        $('#stat-failed').textContent = data.fail_count != null ? data.fail_count : bad.length;
        $('#stat-pages').textContent = data.total_pages != null ? data.total_pages
            : ok.reduce((s, f) => s + (f.pages || 0), 0);
        $('#stat-time').textContent = UI.fmtDuration(data.duration);

        const sub = [];
        if (data.engine) sub.push('引擎：' + data.engine);
        if (data.task_id) sub.push('任务 ' + data.task_id.slice(0, 8));
        $('#result-sub').textContent = sub.join(' · ');

        const dl = $('#download-link');
        const csv = $('#download-csv');
        const retry = $('#retry-btn');
        if (data.state === 'SUCCESS' && ok.length) {
            dl.href = data.result_url || ('/download/' + (data.task_id || state.taskId));
            dl.hidden = false;
            csv.href = '/download/' + (data.task_id || state.taskId) + '/csv';
            csv.hidden = false;
            retry.hidden = false;
        } else {
            dl.hidden = true;
            csv.hidden = true;
            retry.hidden = data.state !== 'FAILURE';
        }

        const errBox = $('#result-error');
        if (data.error) {
            errBox.classList.remove('hidden');
            errBox.innerHTML = '';
            const body = document.createElement('div');
            const strong = document.createElement('strong');
            strong.textContent = data.error;
            body.appendChild(strong);
            if (data.suggestion) {
                const sug = document.createElement('span');
                sug.className = 'suggestion';
                sug.textContent = data.suggestion;
                body.appendChild(sug);
            }
            errBox.appendChild(body);
        } else {
            errBox.classList.add('hidden');
        }

        const table = $('#file-table');
        const rows = $('#file-rows');
        rows.innerHTML = '';
        if (files.length) {
            table.hidden = false;
            files.forEach(f => {
                const row = document.createElement('div');
                row.className = 'file-row' + (f.status === 'failed' ? ' failed' : '');
                const nameCell = document.createElement('div');
                nameCell.className = 'file-name';
                nameCell.innerHTML = UI.icon('file') + '<span></span>';
                nameCell.querySelector('span').textContent = f.name;
                nameCell.title = f.name;
                const pages = document.createElement('div');
                pages.className = 'file-meta';
                pages.textContent = f.status === 'failed' ? (f.error_code || '—') : (f.pages + ' 页');
                const size = document.createElement('div');
                size.className = 'file-meta col-hide';
                size.textContent = f.size ? UI.fmtBytes(f.size) : '—';
                const actions = document.createElement('div');
                actions.style.textAlign = 'right';
                if (f.status === 'success' && f.url) {
                    const a = document.createElement('a');
                    a.className = 'file-link';
                    a.href = f.url;
                    a.textContent = t('action_download') || '下载';
                    actions.appendChild(a);
                } else {
                    const span = document.createElement('span');
                    span.className = 'badge badge-err';
                    span.textContent = t('result_failed');
                    span.title = f.error || '';
                    actions.appendChild(span);
                }
                row.appendChild(nameCell);
                row.appendChild(pages);
                row.appendChild(size);
                row.appendChild(actions);
                rows.appendChild(row);
            });
        } else {
            table.hidden = true;
        }
        box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        if (data.state === 'SUCCESS') UI.toast(t('toast_download_ready'), 'success');
        else if (data.state === 'CANCELLED') UI.toast(t('toast_cancelled'), 'warning');
        else if (data.error) UI.toast(data.error, 'danger');
        loadQueueHint();
    }

    async function loadQueueHint() {
        try {
            const data = await UI.request('/api/system');
            const q = data.queue || {};
            $('#queue-hint').textContent = q.running != null
                ? ('并发 ' + q.running + '/' + q.workers + '，排队 ' + q.queued) : '';
        } catch (e) { /* ignore */ }
    }

    async function startConversion() {
        if (!state.taskId) { UI.toast(t('toast_upload_first'), 'warning'); return; }
        if (state.inProgress) return;
        try {
            resetResult();
            const data = await UI.request('/start_conversion', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ task_id: state.taskId, style_options: collectStyle() })
            });
            saveStyle();
            UI.toast(t('toast_queued'), 'success');
            startProgress(state.taskId);
            if (data.queue_position > 1) $('#queue-hint').textContent = '队列第 ' + data.queue_position + ' 位';
        } catch (err) {
            UI.showError(err);
        }
    }

    async function cancelConversion() {
        if (!state.taskId) return;
        const ok = await UI.confirm(t('confirm_cancel'));
        if (!ok) return;
        try {
            await UI.request('/cancel/' + state.taskId, { method: 'POST' });
            UI.toast(t('toast_cancelled'), 'warning');
        } catch (err) {
            UI.showError(err);
        }
    }

    function resetAll() {
        closeStreams();
        state.taskId = null;
        state.previewFiles = [];
        state.inProgress = false;
        state.resultFiles = [];
        try { sessionStorage.removeItem('md2pdf.taskId'); } catch (e) { /* ignore */ }
        $('#convert-btn').disabled = true;
        $('#cancel-btn').hidden = true;
        $('#preview-btn').disabled = true;
        $('#preview-file-wrap').hidden = true;
        $('#upload-extra').hidden = true;
        $('#file-chips').innerHTML = '';
        $('#preview-name').textContent = t('preview_title');
        $('#preview-frame').src = 'about:blank';
        $('#preview-open').hidden = true;
        renderPreviewEmpty(t('preview_placeholder'));
        hideAlert();
        setStep(1);
        resetResult();
    }

    // ==================== 事件绑定 ====================
    function bindEvents() {
        $$('input[name="mode"]').forEach(el => el.addEventListener('change', onModeChange));
        $$('input[name="upload_type"]').forEach(el => el.addEventListener('change', onUploadTypeChange));

        const dz = $('#dropzone');
        const fileInput = $('#file-input');
        if (dz && fileInput) {
            dz.addEventListener('click', () => fileInput.click());
            dz.addEventListener('keydown', e => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); }
            });
            fileInput.addEventListener('change', () => {
                upload(fileInput.files);
                fileInput.value = '';
            });
            ['dragenter', 'dragover'].forEach(name => dz.addEventListener(name, e => {
                e.preventDefault(); dz.classList.add('drag-over');
            }));
            ['dragleave', 'drop'].forEach(name => dz.addEventListener(name, e => {
                e.preventDefault(); dz.classList.remove('drag-over');
            }));
            dz.addEventListener('drop', e => {
                if (e.dataTransfer && e.dataTransfer.files.length) upload(e.dataTransfer.files);
            });
        }

        const appendBtn = $('#append-btn');
        const appendInput = $('#append-input');
        if (appendBtn && appendInput) {
            appendBtn.addEventListener('click', () => appendInput.click());
            appendInput.addEventListener('change', async () => {
                if (!state.taskId || !appendInput.files.length) return;
                const fd = new FormData();
                fd.append('upload_type', state.uploadType);
                if (state.uploadType === 'zip') fd.append('zipfile', appendInput.files[0]);
                else Array.from(appendInput.files).forEach(f => fd.append('files[]', f, f.webkitRelativePath || f.name));
                try {
                    const data = await UI.request('/append_files/' + state.taskId, { method: 'POST', body: fd });
                    state.previewFiles = data.preview_files || state.previewFiles;
                    renderFileChips(state.previewFiles);
                    const sel = $('#preview-file-select');
                    sel.innerHTML = '';
                    state.previewFiles.forEach(name => {
                        const opt = document.createElement('option');
                        opt.value = name;
                        opt.textContent = name;
                        sel.appendChild(opt);
                    });
                    showAlert(t('upload_ready_md', { n: state.previewFiles.length }), 'success');
                    generatePreview();
                } catch (err) {
                    UI.showError(err);
                } finally {
                    appendInput.value = '';
                }
            });
        }

        $('#preview-btn')?.addEventListener('click', generatePreview);
        $('#preview-file-select')?.addEventListener('change', generatePreview);
        $('#convert-btn')?.addEventListener('click', startConversion);
        $('#cancel-btn')?.addEventListener('click', cancelConversion);
        $('#reset-btn')?.addEventListener('click', async () => {
            const ok = await UI.confirm(t('confirm_reset'));
            if (ok) resetAll();
        });
        $('#retry-btn')?.addEventListener('click', () => {
            if (!state.taskId) return;
            startConversion();
        });

        (window.STYLE_FIELDS.select || []).forEach(id =>
            document.getElementById(id)?.addEventListener('change', saveStyle));
        (window.STYLE_FIELDS.text || []).forEach(id =>
            document.getElementById(id)?.addEventListener('change', saveStyle));
        (window.STYLE_FIELDS.check || []).forEach(id =>
            document.getElementById(id)?.addEventListener('change', saveStyle));
        (window.STYLE_FIELDS.range || []).forEach(id =>
            document.getElementById(id)?.addEventListener('input', () => { syncColorCodes(); saveStyle(); }));
        (window.STYLE_FIELDS.color || []).forEach(id =>
            document.getElementById(id)?.addEventListener('input', () => { syncColorCodes(); saveStyle(); }));

        document.addEventListener('keydown', e => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                if (!state.inProgress) startConversion();
            }
        });
        window.addEventListener('beforeunload', e => {
            if (state.inProgress) {
                e.preventDefault();
                e.returnValue = '';
            }
        });
    }

    // ==================== 启动 ====================
    function init() {
        UI.initTheme();
        UI.initLang(() => {
            renderTemplates();
            onModeChange();
        });
        populateSelects();
        restoreStyle();
        renderTemplates();
        checkFonts();
        bindEvents();
        onModeChange();
        onUploadTypeChange();
        syncColorCodes();
        loadQueueHint();
        if (window.CURRENT_LANG) UI.applyLang(window.CURRENT_LANG);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
