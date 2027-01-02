// MDCx → .strm mirror synchronization views (render-only).

import { icon } from './icons.js';
import { esc, fmtTime } from './util.js';

const STATUS_META = {
  baseline_required: { label: '待建立基线', cls: 'warn' },
  idle: { label: '已建立基线', cls: 'ok' },
  pending: { label: '等待文件稳定', cls: 'warn' },
  syncing: { label: '同步中', cls: 'info' },
  error: { label: '同步错误', cls: 'bad' },
  blocked: { label: '空源保护', cls: 'bad' },
  manual: { label: '仅手动', cls: 'muted' },
};

const RUN_STATUS = {
  running: { label: '进行中', cls: 'info' },
  succeeded: { label: '成功', cls: 'ok' },
  failed: { label: '失败', cls: 'bad' },
  blocked: { label: '已阻止', cls: 'warn' },
};

const TRIGGER_LABEL = { manual: '手动', auto: '自动', notify: '完成信号' };

function spinner(size = 14) {
  return `<span class="spinner" style="width:${size}px;height:${size}px" aria-hidden="true"></span>`;
}

function statusChip(status) {
  const meta = STATUS_META[status] || { label: status || '未知', cls: 'muted' };
  return `<span class="chip chip-${meta.cls}">${meta.label}</span>`;
}

function runChip(status) {
  const meta = RUN_STATUS[status] || { label: status, cls: 'muted' };
  return `<span class="chip chip-${meta.cls}">${meta.label}</span>`;
}

function sstate(state) {
  return state.sync || {};
}

function formOf(state) {
  const s = sstate(state);
  const defaults = s.state?.defaults || {};
  return {
    name: s.form?.name || '',
    source_path: s.form?.source_path || '',
    target_path: s.form?.target_path || '',
    settle_seconds: s.form?.settle_seconds ?? defaults.settle_seconds ?? 20,
    auto_sync: s.form?.auto_sync ?? true,
    enabled: s.form?.enabled ?? true,
  };
}

function mappingName(state, mappingId) {
  return (sstate(state).state?.mappings || []).find((mapping) => mapping.id === Number(mappingId))?.name || `映射 #${mappingId}`;
}

function renderForm(state) {
  const s = sstate(state);
  const form = formOf(state);
  return `
    <section class="panel sync-form-panel reveal">
      <div class="panel-head">
        <h2>新增路径映射</h2>
        <span class="panel-note">${icon('shieldCheck', 14)} 只读源目录 · 目标只写入映射根目录内</span>
      </div>
      <div class="sync-form-grid">
        <label class="sync-field">
          <span>名称 <small>可选，用于区分多个映射</small></span>
          <input id="sync-form-name" class="input" data-input="sync-form-name" value="${esc(form.name)}" placeholder="例如：115 主库 → adult" autocomplete="off" spellcheck="false">
        </label>
        <label class="sync-field">
          <span>自动稳定等待 <small>文件停止变化多久后才自动触发，单位秒</small></span>
          <input id="sync-form-settle" class="input" type="number" min="1" max="3600" data-input="sync-form-settle" value="${esc(form.settle_seconds)}">
        </label>
        <label class="sync-field sync-field-wide">
          <span>源目录 <small>MDCx 处理后的目录，例如 <span class="mono">/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified</span></small></span>
          <div class="sync-path-row">
            <input id="sync-form-source" class="input mono" data-input="sync-form-source" value="${esc(form.source_path)}" placeholder="选择或粘贴 MDCx 源根目录" autocomplete="off" spellcheck="false">
            <button class="btn btn-ghost btn-sm" data-action="sync-browse" data-field="source">${icon('folder', 14)} 浏览</button>
          </div>
        </label>
        <label class="sync-field sync-field-wide">
          <span>目标 .strm 目录 <small>对应目标根目录，例如 <span class="mono">/vol1/1000/tools/SA/adult/verified</span></small></span>
          <div class="sync-path-row">
            <input id="sync-form-target" class="input mono" data-input="sync-form-target" value="${esc(form.target_path)}" placeholder="选择或粘贴 .strm 目标根目录" autocomplete="off" spellcheck="false">
            <button class="btn btn-ghost btn-sm" data-action="sync-browse" data-field="target">${icon('folderPlus', 14)} 浏览</button>
          </div>
        </label>
      </div>
      <div class="sync-form-options">
        <label class="switch-inline"><input type="checkbox" data-action="sync-form-flag" data-key="auto_sync" ${form.auto_sync ? 'checked' : ''}><span class="switch-ui"></span><span>变化稳定后自动同步</span></label>
        <label class="switch-inline"><input type="checkbox" data-action="sync-form-flag" data-key="enabled" ${form.enabled ? 'checked' : ''}><span class="switch-ui"></span><span>启用此映射</span></label>
        <button class="btn btn-primary" data-action="sync-add" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在添加…' : icon('plus', 15) + ' 添加映射'}</button>
      </div>
      <p class="sync-small-note">${icon('info', 13)} 自动同步必须先手动成功同步一次以建立基线；首次观察不会自动清理目标。MDCx 写入过程中或源盘未挂载时，干净稳定的快照校验会阻止自动执行。</p>
    </section>`;
}

function renderMapping(state, mapping) {
  const s = sstate(state);
  const status = mapping.status || 'baseline_required';
  const baseline = !mapping.last_source_hash;
  const settleDraft = s.settles?.[mapping.id] ?? mapping.settle_seconds;
  let statusNote = '';
  if (status === 'baseline_required' || baseline) {
    statusNote = '还没有成功同步基线：先点击「预览并同步」手动执行一次，之后自动同步才会生效。';
  } else if (!mapping.auto_sync) {
    statusNote = '自动同步已关闭；可用「立即同步」或 MDCx 完成钩子调用 sync notify。';
  } else if (status === 'pending') {
    statusNote = `源目录刚发生变化，正在等待文件稳定（${mapping.settle_seconds} 秒）后自动同步。`;
  } else if (status === 'syncing') {
    statusNote = '正在同步映射，请稍候刷新。';
  } else if (status === 'blocked') {
    statusNote = '源目录没有文件但目标仍有内容，已被空源保护阻止；确认源盘正常后可预览并强制同步。';
  } else if (status === 'error') {
    statusNote = '上次检查或同步失败；修复后重试。';
  } else {
    statusNote = '基线已建立，后台会监视源目录变化；稳定窗口结束后自动同步。';
  }
  return `
    <article class="panel sync-mapping reveal" data-sync-id="${mapping.id}">
      <header class="sync-mapping-head">
        <div class="sync-mapping-title">
          <span class="sync-id mono">#${mapping.id}</span>
          <h3>${esc(mapping.name)}</h3>
          ${statusChip(status)}
          <span class="mini-badge ${mapping.auto_sync ? 'badge-code' : ''}">${mapping.auto_sync ? '自动' : '手动'}</span>
          ${mapping.enabled ? '' : '<span class="mini-badge badge-warn">已停用</span>'}
        </div>
        <div class="sync-mapping-actions">
          <button class="btn btn-soft btn-sm" data-action="sync-preview" data-id="${mapping.id}" ${s.busy ? 'disabled' : ''}>${icon('search', 14)} 预览并同步</button>
          <button class="btn btn-ghost btn-sm" data-action="sync-delete" data-id="${mapping.id}" ${s.busy ? 'disabled' : ''}>${icon('trash', 14)} 删除映射</button>
        </div>
      </header>
      <div class="sync-paths">
        <div class="sync-path-line"><span class="sync-path-label">源</span><span class="mono" title="${esc(mapping.source_path)}">${esc(mapping.source_path)}</span></div>
        <div class="sync-path-arrow">${icon('arrowDown', 14)}</div>
        <div class="sync-path-line"><span class="sync-path-label target">目标</span><span class="mono" title="${esc(mapping.target_path)}">${esc(mapping.target_path)}</span></div>
      </div>
      <div class="sync-meta-grid">
        <span><b>上次同步</b>${mapping.last_sync_at ? fmtTime(mapping.last_sync_at) : '尚未同步'}</span>
        <span><b>最近检查</b>${mapping.last_check_at ? fmtTime(mapping.last_check_at) : '—'}</span>
        <label class="sync-inline-settle"><b>稳定等待</b><input class="input sync-settle-input" type="number" min="1" max="3600" data-input="sync-mapping-settle" data-id="${mapping.id}" value="${esc(settleDraft)}" aria-label="映射 ${mapping.id} 稳定等待秒数"><span>秒</span><button class="btn btn-ghost btn-sm" data-action="sync-save-settle" data-id="${mapping.id}">保存</button></label>
        <span class="sync-toggles">
          <label class="switch-inline"><input type="checkbox" data-action="sync-toggle" data-id="${mapping.id}" data-key="auto_sync" ${mapping.auto_sync ? 'checked' : ''}><span class="switch-ui"></span><span>自动</span></label>
          <label class="switch-inline"><input type="checkbox" data-action="sync-toggle" data-id="${mapping.id}" data-key="enabled" ${mapping.enabled ? 'checked' : ''}><span class="switch-ui"></span><span>启用</span></label>
        </span>
      </div>
      <p class="sync-status-note ${status === 'error' || status === 'blocked' ? 'is-warn' : ''}">${icon('info', 13)} ${esc(statusNote)}</p>
      ${mapping.last_error ? `<div class="sync-error-line">${icon('alert', 13)} ${esc(mapping.last_error)}</div>` : ''}
      <div class="sync-mapping-foot">
        <span>${icon('shield', 13)} 旧目标文件会移入 <span class="mono">${esc(sstate(state).state?.defaults?.trash_dir || '.purifier-sync-trash')}</span></span>
        <button class="btn btn-ghost btn-sm" data-action="sync-open-folder" data-path="${esc(mapping.target_path)}">${icon('external', 13)} 打开目标目录</button>
      </div>
    </article>`;
}

function renderMappings(state) {
  const mappings = sstate(state).state?.mappings || [];
  if (!mappings.length) {
    return `
      <section class="state-card reveal">
        <div class="empty-state">
          <div class="empty-icon">${icon('sync', 23)}</div>
          <h3>还没有同步映射</h3>
          <p>把 MDCx 处理后的源目录和 .strm 目标目录配对。添加后先预览一次；目标里的视频会变成本地 .strm 文件，元数据按原目录结构同步。</p>
        </div>
      </section>`;
  }
  return `<div class="sync-mapping-list">${mappings.map((mapping) => renderMapping(state, mapping)).join('')}</div>`;
}

function renderRuns(state) {
  const stateData = sstate(state).state;
  const runs = stateData?.runs || [];
  if (!runs.length) return '';
  const rows = runs.slice(0, 20).map((run) => {
    const counts = run.counts || {};
    const changes = (counts.copy_create || 0) + (counts.copy_update || 0) + (counts.strm_create || 0) + (counts.strm_update || 0);
    return `
      <div class="sync-run ${run.status}">
        <span class="sync-run-id mono">#${run.id}</span>
        <div class="sync-run-main">
          <div><strong>${esc(mappingName(state, run.mapping_id))}</strong>${runChip(run.status)}<span class="mini-badge">${esc(TRIGGER_LABEL[run.trigger] || run.trigger)}</span><small>${fmtTime(run.started_at)}</small></div>
          <span class="sync-run-detail">写入 ${changes} 项 · 回收 ${run.trashed || 0} 个旧路径${run.error ? ` · ${esc(run.error)}` : ''}</span>
        </div>
      </div>`;
  }).join('');
  return `
    <section class="panel sync-runs reveal">
      <div class="panel-head"><h2>最近同步记录</h2><span class="panel-note">${icon('history', 14)} 最近 ${runs.slice(0, 20).length} 条</span></div>
      <div class="sync-run-list">${rows}</div>
    </section>`;
}

export function renderSyncPage(state) {
  const s = sstate(state);
  const data = s.state;
  const head = `
    <header class="page-head reveal">
      <div class="page-head-copy">
        <h1>同步</h1>
        <p class="lede">把 MDCx 对源目录的改名、移动、新增和删除，镜像到对应的 .strm 目录。视频写成 .strm，NFO / 海报等元数据原样同步。</p>
      </div>
      <div class="head-actions">
        <button class="btn btn-ghost" data-action="sync-refresh" ${s.loading ? 'disabled' : ''}>${s.loading ? spinner(14) + ' 刷新中…' : icon('refresh', 15) + ' 刷新状态'}</button>
      </div>
    </header>`;
  const errorBanner = s.error
    ? `<div class="error-banner reveal">${icon('alert', 15)}<span>${esc(s.error)}</span><button class="icon-btn sm" data-action="sync-dismiss-error" aria-label="关闭">${icon('x', 13)}</button></div>`
    : '';
  if (!data) {
    if (s.error) {
      return `${head}${errorBanner}<section class="state-card reveal"><div class="empty-state"><div class="empty-icon">${icon('alert', 22)}</div><h3>无法读取同步状态</h3><p>${esc(s.error)}</p><button class="btn btn-primary" data-action="sync-refresh">${icon('refresh', 15)} 重试</button></div></section>`;
    }
    return `${head}<section class="skeleton-card reveal"><div class="skel-row"><span class="skel skel-lg"></span><span class="skel skel-sm"></span></div><div class="skel-row"><span class="skel skel-md"></span><span class="skel skel-md"></span></div><p class="skeleton-note">${spinner(13)} 正在读取同步映射…</p></section>`;
  }
  const watcher = data.watcher || {};
  const watcherLine = watcher.running
    ? `后台 MDCx 变化监视器运行中${watcher.poll_seconds ? `，每 ${Math.round(watcher.poll_seconds)} 秒检查一次` : ''}`
    : '后台自动监视未运行（当前只有手动同步 / CLI）';
  return `${head}${errorBanner}
    <section class="sync-hero reveal">
      <div class="sync-hero-copy">
        <span class="sync-hero-icon">${icon('sync', 20)}</span>
        <div><strong>${icon('shieldCheck', 14)} ${watcherLine}</strong><p>自动触发 = 源文件树发生变化 → 持续稳定 ${esc(data.defaults?.settle_seconds || 20)} 秒 → 执行镜像。首次必须手动建立基线；空源不会自动清空目标。</p></div>
      </div>
      <div class="sync-safety-pills">
        <span>${icon('shield', 12)} 旧路径进回收站</span>
        <span>${icon('clock', 12)} 保留 ${esc(data.defaults?.retention_days || 30)} 天</span>
        <span>${icon('lock', 12)} 不触碰源目录</span>
      </div>
    </section>
    ${renderForm(state)}
    ${renderMappings(state)}
    ${renderRuns(state)}`;
}

function planCountCell(label, value, tone = '') {
  return `<div class="sync-plan-count ${tone}"><span>${label}</span><strong>${value}</strong></div>`;
}

export function renderSyncModal(state) {
  const modal = state.modal;
  if (!modal || !String(modal.type || '').startsWith('sync-')) return '';
  const s = sstate(state);
  let title = '';
  let body = '';
  let footer = '';
  if (modal.type === 'sync-plan') {
    const plan = modal.plan || {};
    const counts = plan.counts || {};
    const mapping = (s.state?.mappings || []).find((item) => item.id === Number(modal.mappingId));
    title = `同步计划 · ${mapping?.name || `映射 #${modal.mappingId}`}`;
    const total = counts.copy_create + counts.copy_update + counts.strm_create + counts.strm_update;
    const needBaseline = !mapping?.last_source_hash;
    body = `
      <div class="confirm-lead"><span class="confirm-icon ${plan.empty_source_blocked ? 'warn' : 'accent'}">${icon('sync', 18)}</span><div><p>${total ? `将更新 ${total} 个文件` : '目标已与源目录一致'}</p><span class="muted-text">源目录只读；目标中的旧文件或冲突项会移入回收站，不直接删除。</span></div></div>
      <div class="sync-plan-paths"><code class="mono">${esc(plan.source || '')}</code>${icon('arrowRight', 13)}<code class="mono">${esc(plan.target || '')}</code></div>
      ${plan.empty_source_blocked ? `<div class="sync-plan-warning">${icon('alert', 15)}<div><strong>源目录没有文件，但目标仍有内容</strong><span>这可能是源盘未挂载或 MDCx 尚未开始。自动同步会跳过；只有确认要清空目标时才应强制继续。</span></div></div>` : ''}
      <div class="sync-plan-counts">
        ${planCountCell('新建目录', counts.dirs_create || 0)}
        ${planCountCell('新增 .strm', counts.strm_create || 0, 'accent')}
        ${planCountCell('更新 .strm', counts.strm_update || 0, 'accent')}
        ${planCountCell('新增元数据', counts.copy_create || 0)}
        ${planCountCell('更新元数据', counts.copy_update || 0)}
        ${planCountCell('未变化', counts.files_unchanged || 0, 'muted')}
        ${planCountCell('回收文件', counts.removed_files || 0, counts.removed_files ? 'warn' : 'muted')}
        ${planCountCell('回收目录', counts.removed_dirs || 0, counts.removed_dirs ? 'warn' : 'muted')}
      </div>
      ${(plan.removals || []).length ? `<div class="sync-plan-list"><span class="section-label">目标中将被回收的旧路径</span>${plan.removals.slice(0, 12).map((item) => `<div class="sync-plan-row"><span class="mini-badge ${item.reason === 'conflict' ? 'badge-warn' : ''}">${item.reason === 'conflict' ? '冲突' : '旧路径'}</span><span class="mono">${esc(item.path)}</span></div>`).join('')}${plan.removals_truncated ? '<p class="muted-text">… 其余旧路径未展开</p>' : ''}</div>` : ''}
      ${(plan.writes || []).length ? `<div class="sync-plan-list"><span class="section-label">将写入 / 更新</span>${plan.writes.slice(0, 12).map((item) => `<div class="sync-plan-row"><span class="mini-badge">${item.kind === 'strm' ? '.strm' : '元数据'}</span><span class="mono">${esc(item.target)}</span></div>`).join('')}${plan.writes_truncated ? '<p class="muted-text">… 其余写入未展开</p>' : ''}</div>` : ''}
      <p class="sync-small-note">${icon('info', 13)} ${plan.empty_source_blocked ? '强制同步会按当前空源快照清空目标中对应内容并放进回收站。' : '自动同步会等待源文件稳定窗口；预览本身不会修改任何文件。'}</p>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      ${plan.empty_source_blocked
        ? `<button class="btn btn-primary" data-action="sync-confirm-run" data-id="${mapping?.id || modal.mappingId}" data-force="1" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在同步…' : icon('alert', 15) + ' 仍强制同步'}</button>`
        : counts.total_changes > 0 || needBaseline
          ? `<button class="btn btn-primary" data-action="sync-confirm-run" data-id="${mapping?.id || modal.mappingId}" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在同步…' : icon('check', 15) + (needBaseline ? ' 执行同步并建立基线' : ' 执行同步')}</button>`
          : `<button class="btn btn-primary" data-action="modal-cancel">关闭</button>`}`;
  } else if (modal.type === 'sync-delete-confirm') {
    const mapping = (s.state?.mappings || []).find((item) => item.id === Number(modal.mappingId));
    title = '删除这个同步映射？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('trash', 18)}</span><div><p>将删除映射 <strong>${esc(mapping?.name || `#${modal.mappingId}`)}</strong> 及其同步记录。</p><span class="muted-text">源目录与目标 .strm 目录中的现有文件都不会被删除，回收站也会保留。</span></div></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">保留</button>
      <button class="btn btn-primary" data-action="sync-confirm-delete" data-id="${modal.mappingId}" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在删除…' : icon('trash', 15) + ' 删除映射'}</button>`;
  }
  if (!body) return '';
  return `
    <div class="overlay" data-overlay="modal" role="presentation">
      <div class="modal sync-modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <header class="modal-head">
          <h2 id="modal-title">${title}</h2>
          <button class="icon-btn sm" data-action="modal-cancel" aria-label="关闭">${icon('x', 16)}</button>
        </header>
        <div class="modal-body">${body}</div>
        <footer class="modal-foot">${footer}</footer>
      </div>
    </div>`;
}
