/* history.js：任务历史页（查看 / 重跑 / 删除 / 批量下载）。 */
(function () {
    'use strict';
    const $ = s => document.querySelector(s);
    const $$ = s => Array.from(document.querySelectorAll(s));
    const t = (k, v) => window.t(k, v);

    const state = { tasks: [], selected: new Set(), query: '', filter: 'all' };

    function stateBadge(st) {
        const map = {
            SUCCESS: 'badge-ok', FAILURE: 'badge-err', RUNNING: 'badge-ok',
            QUEUED: 'badge-ok', CANCELLED: 'badge-err', READY: 'badge-ok'
        };
        const cls = map[st] || 'badge-ok';
        return '<span class="badge ' + cls + '">' + window.UI.escape(t('state_' + st) || st) + '</span>';
    }

    function filtered() {
        const q = state.query.trim().toLowerCase();
        return state.tasks.filter(item => {
            if (state.filter !== 'all') {
                if (state.filter === 'RUNNING') {
                    if (!['RUNNING', 'QUEUED', 'PREPARING'].includes(item.state)) return false;
                } else if (item.state !== state.filter) return false;
            }
            if (!q) return true;
            const hay = [item.id, item.mode, item.title, item.error || ''].join(' ').toLowerCase();
            return hay.includes(q);
        });
    }

    function render() {
        const body = $('#history-body');
        const items = filtered();
        if (!items.length) {
            body.innerHTML = '<div class="empty-state">' + window.UI.icon('history')
                + '<span class="t">' + window.UI.escape(state.tasks.length ? t('no_history_match') : t('history_empty'))
                + '</span><span>' + window.UI.escape(state.tasks.length ? '' : t('history_empty_hint')) + '</span></div>';
            return;
        }
        const table = document.createElement('table');
        table.className = 'table';
        table.innerHTML = '<thead><tr>'
            + '<th style="width:34px"><input type="checkbox" id="check-all" aria-label="' + window.UI.escape(t('select_all')) + '"></th>'
            + '<th>' + window.UI.escape(t('col_created')) + '</th>'
            + '<th>' + window.UI.escape(t('col_mode')) + '</th>'
            + '<th>' + window.UI.escape(t('col_state')) + '</th>'
            + '<th>' + window.UI.escape(t('col_files')) + '</th>'
            + '<th>' + window.UI.escape(t('col_duration')) + '</th>'
            + '<th style="text-align:right">' + window.UI.escape(t('col_actions')) + '</th>'
            + '</tr></thead>';
        const tbody = document.createElement('tbody');
        items.forEach(item => {
            const tr = document.createElement('tr');
            const canDownload = item.state === 'SUCCESS';
            tr.innerHTML = '<td><input type="checkbox" class="row-check" data-id="' + window.UI.escape(item.id) + '"'
                + (state.selected.has(item.id) ? ' checked' : '') + ' aria-label="' + window.UI.escape(t('select_row')) + '"></td>'
                + '<td class="num">' + window.UI.escape(window.UI.fmtTime(item.created_at)) + '</td>'
                + '<td>' + window.UI.escape(item.mode === 'word' ? t('mode_word') : t('mode_markdown')) + '</td>'
                + '<td>' + stateBadge(item.state) + '</td>'
                + '<td class="num">' + (item.success_count != null
                    ? (item.success_count + ' / ' + ((item.success_count || 0) + (item.fail_count || 0)))
                    : '—') + '</td>'
                + '<td class="num">' + window.UI.escape(window.UI.fmtDuration(item.duration)) + '</td>'
                + '<td><div class="actions">'
                + (item.preview_url ? '<a class="btn btn-sm btn-ghost" href="' + window.UI.escape(item.preview_url) + '" target="_blank" rel="noopener" title="' + window.UI.escape(t('action_view')) + '" aria-label="' + window.UI.escape(t('action_view')) + '"><svg><use href="#i-eye"/></svg></a>' : '')
                + (canDownload ? '<a class="btn btn-sm btn-ghost" href="/download/' + encodeURIComponent(item.id) + '" title="' + window.UI.escape(t('action_download')) + '" aria-label="' + window.UI.escape(t('action_download')) + '"><svg><use href="#i-download"/></svg></a>' : '')
                + (item.mode === 'markdown' ? '<button class="btn btn-sm btn-ghost act-rerun" data-id="' + window.UI.escape(item.id) + '" title="' + window.UI.escape(t('action_rerun')) + '" aria-label="' + window.UI.escape(t('action_rerun')) + '"><svg><use href="#i-refresh"/></svg></button>' : '')
                + '<button class="btn btn-sm btn-ghost act-del" data-id="' + window.UI.escape(item.id) + '" title="' + window.UI.escape(t('action_delete')) + '" aria-label="' + window.UI.escape(t('action_delete')) + '"><svg><use href="#i-trash"/></svg></button>'
                + '</div></td>';
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        body.innerHTML = '';
        body.appendChild(table);

        table.querySelectorAll('.act-del').forEach(btn => btn.addEventListener('click', () => removeTask(btn.dataset.id)));
        table.querySelectorAll('.act-rerun').forEach(btn => btn.addEventListener('click', () => rerun(btn.dataset.id)));
        table.querySelectorAll('.row-check').forEach(cb => cb.addEventListener('change', () => {
            if (cb.checked) state.selected.add(cb.dataset.id); else state.selected.delete(cb.dataset.id);
            updateBatchBtn();
        }));
        const all = $('#check-all');
        if (all) {
            all.checked = items.length > 0 && items.every(i => state.selected.has(i.id));
            all.addEventListener('change', () => {
                items.forEach(i => { if (all.checked) state.selected.add(i.id); else state.selected.delete(i.id); });
                render();
            });
        }
        updateBatchBtn();
    }

    function updateBatchBtn() {
        const btn = $('#history-batch');
        if (!btn) return;
        btn.disabled = state.selected.size === 0;
        btn.textContent = t('batch_download') + ' (' + state.selected.size + ')';
    }

    async function load() {
        try {
            const data = await window.UI.request('/api/history');
            state.tasks = data.tasks || [];
            render();
        } catch (err) {
            window.UI.toast(err.message, 'danger');
        }
    }

    async function removeTask(id) {
        const ok = await window.UI.confirm(t('confirm_delete'));
        if (!ok) return;
        try {
            await window.UI.request('/api/history/' + encodeURIComponent(id), { method: 'DELETE' });
            state.selected.delete(id);
            window.UI.toast(t('toast_deleted'), 'success');
            load();
        } catch (err) { window.UI.showError(err); }
    }

    async function rerun(id) {
        try {
            await window.UI.request('/start_conversion', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ task_id: id, style_options: {} })
            });
            window.UI.toast(t('toast_queued'), 'success');
            setTimeout(load, 800);
        } catch (err) { window.UI.showError(err); }
    }

    function batchDownload() {
        const ids = Array.from(state.selected);
        if (!ids.length) { window.UI.toast(t('toast_select_none'), 'warning'); return; }
        ids.forEach((id, i) => {
            const item = state.tasks.find(x => x.id === id);
            if (!item || item.state !== 'SUCCESS') return;
            setTimeout(() => {
                const a = document.createElement('a');
                a.href = '/download/' + encodeURIComponent(id);
                a.download = '';
                document.body.appendChild(a);
                a.click();
                a.remove();
            }, i * 350);
        });
    }

    function init() {
        window.UI.initTheme();
        window.UI.initLang(render);
        $('#history-search').addEventListener('input', e => { state.query = e.target.value; render(); });
        $('#history-filter').addEventListener('change', e => { state.filter = e.target.value; render(); });
        $('#history-refresh').addEventListener('click', load);
        $('#history-batch').addEventListener('click', batchDownload);
        load();
        setInterval(load, 8000);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
