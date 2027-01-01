// Pure view functions: every function takes the app state and returns HTML.
// No DOM listeners are attached here; main.js handles all delegated events.
//
// Visual language: inspired by the Crossbow desktop client (MIT) — a quiet
// chrome-coloured top bar with brand + tabs, a rounded content canvas, flat
// bordered panels, compact 13px typography, monospaced numbers / codes, and a
// restrained periwinkle accent with light primary buttons in dark mode.

import { icon } from './icons.js';
import { diffSegments, esc, fmtBytes, fmtTime, reasonLabel } from './util.js';

export const NAV = [
  { key: 'overview', label: '概览', icon: 'home' },
  { key: 'workbench', label: '整理', icon: 'layers' },
  { key: 'scrape', label: '刮削', icon: 'search' },
  { key: 'history', label: '历史', icon: 'history' },
  { key: 'rules', label: '规则', icon: 'sliders' },
  { key: 'settings', label: '设置', icon: 'settings' },
];

export const OPTION_META = [
  {
    key: 'clean_prefix',
    label: '清理下载前缀',
    short: '清理下载前缀',
    desc: '移除文件名开头的 hhd800.com@、www.98T.la@ 等下载站标签。',
  },
  {
    key: 'remove_hhb',
    label: '移除 hhb 后缀',
    short: '移除 hhb',
    desc: '从 hhb 开始的后缀视为冗余信息并移除。',
  },
  {
    key: 'pad_digits',
    label: '番号数字补零',
    short: '数字补零',
    desc: '把 ABP001 / ABP-001 统一补足为 ABP-001；关闭后不补零。',
  },
  {
    key: 'clean_decorations',
    label: '清理括号与画质标签',
    short: '清理装饰',
    desc: '清理没有可识别番号的文件名中的括号、画质标签等装饰。',
  },
];

const THEME_LABELS = { auto: '跟随系统', light: '浅色', dark: '深色' };
const THEME_ICONS = { auto: 'monitor', light: 'sun', dark: 'moon' };
const JOB_STATUS = {
  queued: '排队中',
  running: '刮削中',
  done: '已完成',
  partial: '部分完成',
  failed: '失败',
  cancelled: '已取消',
};
const ITEM_STATUS = { pending: '等待', running: '刮削中', done: '完成', failed: '失败', cancelled: '已取消' };

const SAMPLE_RULES = [
  ['hhd800.com@SSIS00123.chs.srt', 'SSIS-123.chs.srt', '字幕保留语言标记'],
  ['ABP-00001 中文字幕.mp4', 'ABP-001.mp4', '番号统一格式'],
  ['SSIS00123.part2_001_002.mp4', 'SSIS-123.part2-cd1.mp4', '分集与 CD 标记'],
  ['T28-123 女优名.mp4', 'T28-123.mp4', '带数字的厂牌前缀'],
];

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

function spinner(size = 16) {
  return `<span class="spinner" style="width:${size}px;height:${size}px" aria-hidden="true"></span>`;
}

function pageHead(state, _eyebrow, title, subtitle, actions = '') {
  return `
    <header class="page-head reveal">
      <div class="page-head-copy">
        <h1>${title}</h1>
        <p class="lede">${subtitle}</p>
      </div>
      ${actions ? `<div class="head-actions">${actions}</div>` : ''}
    </header>`;
}

function themeButton(state) {
  const pref = state.themePref || 'auto';
  return `<button class="icon-btn topbar-btn" data-action="cycle-theme" title="切换主题（当前：${THEME_LABELS[pref]}）" aria-label="切换主题">${icon(THEME_ICONS[pref], 17)}</button>`;
}

function statusDot(kind = 'muted') {
  return `<i class="dot dot-${kind}" aria-hidden="true"></i>`;
}

function emptyState({ iconName = 'folder', title, text, actions = '' }) {
  return `
    <div class="empty-state">
      <div class="empty-icon">${icon(iconName, 22)}</div>
      <h3>${title}</h3>
      <p>${text}</p>
      ${actions ? `<div class="empty-actions">${actions}</div>` : ''}
    </div>`;
}

function primaryButton(action, label, iconName = '', extra = '') {
  return `<button class="btn btn-primary" data-action="${action}" ${extra}>${iconName ? icon(iconName, 15) : ''}${label}</button>`;
}

function mdcxBadge(state) {
  const status = state.mdcx;
  if (!status) {
    return `<span class="engine-pill is-wait">${spinner(10)} MDCx 检测中</span>`;
  }
  if (status.available) {
    return `<span class="engine-pill is-ok" title="${esc(status.home || '')}">${statusDot('ok')} MDCx 已就绪</span>`;
  }
  return `<span class="engine-pill is-off" title="${esc(status.error || '')}">${statusDot('muted')} MDCx 未连接</span>`;
}

// ---------------------------------------------------------------------------
// Shell
// ---------------------------------------------------------------------------

export function renderShell(state) {
  const route = state.route || 'overview';
  const navHtml = NAV.map((item) => {
    const active = item.key === route;
    return `<a class="nav-link ${active ? 'is-active' : ''}" href="#/${item.key}" ${active ? 'aria-current="page"' : ''}>${item.label}</a>`;
  }).join('');

  let viewHtml = '';
  if (route === 'overview') viewHtml = renderOverview(state);
  else if (route === 'workbench') viewHtml = renderWorkbench(state);
  else if (route === 'scrape') viewHtml = renderScrape(state);
  else if (route === 'history') viewHtml = renderHistory(state);
  else if (route === 'rules') viewHtml = renderRules(state);
  else if (route === 'settings') viewHtml = renderSettings(state);
  else viewHtml = renderOverview(state);

  const engineReady = Boolean(state.mdcx && state.mdcx.available);

  return `
    <div class="app-frame">
      <header class="topbar">
        <a class="brand" href="#/overview" aria-label="Code Purifier × MDCx 概览">
          <img class="brand-icon" src="/assets/icon.png" alt="" width="28" height="28">
          <span class="brand-name">Code Purifier</span>
          <span class="brand-x">×</span>
          <span class="brand-sub">MDCx</span>
        </a>
        <nav class="topnav" aria-label="主导航">${navHtml}</nav>
        <div class="topbar-right">
          ${mdcxBadge(state)}
          ${themeButton(state)}
        </div>
      </header>
      <main class="main" id="main">
        ${state.loading ? '<div class="top-progress" aria-hidden="true"></div>' : ''}
        <div class="page page-${route}">${viewHtml}</div>
      </main>
      <footer class="statusbar">
        <span class="status-left">
          <i class="dot dot-ok" aria-hidden="true"></i> 本地服务运行中
          <span class="sep">·</span> 仅监听 127.0.0.1
          <span class="sep">·</span> 数据仅存本机
        </span>
        <span class="status-right">${engineReady ? 'MDCx 已接入' : 'MDCx 未接入'} <span class="sep">·</span> v${esc(state.boot?.version || '3.0.0')}</span>
      </footer>
    </div>
    ${renderModal(state)}
    ${renderPicker(state)}`;
}

// ---------------------------------------------------------------------------
// Overview
// ---------------------------------------------------------------------------

function renderOverview(state) {
  const plan = state.plan;
  const counts = plan ? plan.counts : null;
  const folder = state.folder || state.settings?.last_folder || '';
  const mdcx = state.mdcx;
  const cacheCount = state.scrape?.cacheCount || 0;
  const history = state.history || [];
  const cache = state.scrape?.cache || [];
  const latest = history[0];
  const okCount = counts ? counts.ok : 0;
  const issues = counts ? counts.conflict + counts.invalid : 0;

  const actions = `
    ${primaryButton('open-picker', '选择文件夹', 'folderPlus')}
    <a class="btn btn-ghost" href="#/scrape">${icon('search', 15)} 打开刮削</a>`;

  const folderNodeSub = folder ? (plan ? `${counts.total} 项已扫描` : '等待预览') : '尚未选择';
  const renameNodeSub = counts ? `可重命名 ${okCount} 项 · 需处理 ${issues} 项` : '选择文件夹后生成预览';
  const scrapeNodeSub = mdcx ? (mdcx.available ? `已就绪 · 缓存 ${cacheCount} 条` : '尚未配置引擎') : '正在检测 MDCx';
  const historyNodeSub = latest ? `最近批次 #${latest.id} · ${fmtTime(latest.created_at)}` : '暂无整理记录';

  const flow = `
    <div class="flow" role="list" aria-label="整理工作流">
      <div class="flow-node" role="listitem">
        <span class="flow-node-icon">${icon('folder', 24)}</span>
        <strong>原文件</strong>
        <small title="${esc(folder)}">${esc(folder ? folder.split(/[\\/]/).filter(Boolean).pop() || folder : '尚未选择文件夹')}</small>
        <em>${folderNodeSub}</em>
      </div>
      <span class="flow-link" aria-hidden="true"></span>
      <div class="flow-node" role="listitem">
        <span class="flow-node-icon">${icon('layers', 24)}</span>
        <strong>番号净化</strong>
        <small>统一格式 · 检测冲突</small>
        <em>${renameNodeSub}</em>
      </div>
      <span class="flow-link" aria-hidden="true"></span>
      <div class="flow-node" role="listitem">
        <span class="flow-node-icon">${icon('search', 24)}</span>
        <strong>MDCx 元数据</strong>
        <small>标题 · 演员 · 发行</small>
        <em>${scrapeNodeSub}</em>
      </div>
      <span class="flow-link" aria-hidden="true"></span>
      <div class="flow-node" role="listitem">
        <span class="flow-node-icon">${icon('history', 24)}</span>
        <strong>媒体库</strong>
        <small>本地缓存 · 随时撤销</small>
        <em>${historyNodeSub}</em>
      </div>
    </div>`;

  const folderPanel = `
    <section class="panel side-panel">
      <div class="panel-head"><h2>当前文件夹</h2><a class="panel-link" href="#/workbench">打开整理 ${icon('chevronRight', 13)}</a></div>
      ${folder
        ? `<div class="path-line mono" title="${esc(folder)}">${esc(folder)}</div>
           <div class="kv-rows">
             <div><span>扫描项目</span><strong>${counts ? counts.total : '—'}</strong></div>
             <div><span>可重命名</span><strong class="text-ok">${counts ? counts.ok : '—'}</strong></div>
             <div><span>需处理</span><strong class="${issues ? 'text-warn' : ''}">${counts ? issues : '—'}</strong></div>
           </div>`
        : `<p class="muted-text">还没有选择要整理的文件夹。选择后会立即生成预览，不会改动任何文件。</p>
           ${primaryButton('open-picker', '选择文件夹', 'folderPlus', 'data-inline="1"')}`}
    </section>`;

  let mdcxBody = '';
  if (!mdcx) {
    mdcxBody = `<p class="muted-text">${spinner(12)} 正在检测 MDCx 引擎…</p>`;
  } else if (mdcx.available) {
    mdcxBody = `
      <div class="status-line">${statusDot('ok')}<span>引擎已就绪</span><span class="mono">${esc(mdcx.python_version || '')}</span></div>
      <div class="path-line mono" title="${esc(mdcx.home || '')}">${esc(mdcx.home || '')}</div>
      <p class="muted-text">站点：${esc((mdcx.sites || []).join(' · ') || '—')}</p>`;
  } else {
    mdcxBody = `
      <div class="status-line">${statusDot('muted')}<span>尚未接入 MDCx</span></div>
      <p class="muted-text">${esc(mdcx.error || '在设置中填写 MDCx 目录后即可按番号刮削元数据。')}</p>`;
  }
  const mdcxPanel = `
    <section class="panel side-panel">
      <div class="panel-head"><h2>MDCx 引擎</h2><a class="panel-link" href="#/settings">配置 ${icon('chevronRight', 13)}</a></div>
      ${mdcxBody}
    </section>`;

  const historyRows = history.length
    ? history.slice(0, 4).map((batch) => {
        const status = historyStatus(batch);
        return `<a class="mini-row" href="#/history">
          <span class="mini-code mono">#${batch.id}</span>
          <span class="mini-title"><strong>${batch.total} 项重命名</strong><small>${fmtTime(batch.created_at)} · ${esc(batch.folder || '—')}</small></span>
          <span class="chip chip-${status.cls}">${status.label}</span>
        </a>`;
      }).join('')
    : `<div class="empty-inline">${icon('history', 15)} 还没有重命名记录。应用一次整理后，这里会出现可撤销的批次。</div>`;

  const metaRows = cache.length
    ? cache.slice(0, 4).map((item) => `<a class="mini-row" href="#/scrape">
          <span class="mini-code mono">${esc(item.code)}</span>
          <span class="mini-title"><strong>${esc(item.title || '（无标题）')}</strong><small>${esc((item.actors || []).join(' / ') || '—')}${item.release ? ' · ' + esc(item.release) : ''}</small></span>
          <span class="mini-src">${esc((item.sites || []).join(' / ') || item.source || '')}</span>
        </a>`).join('')
    : `<div class="empty-inline">${icon('search', 15)} 还没有缓存的元数据。打开刮削页，输入番号即可通过 MDCx 获取。</div>`;

  return `
    ${pageHead(state, 'OVERVIEW', '概览', '文件名净化、MDCx 元数据刮削与可撤销的整理记录，都在这个本地工作台里。', actions)}
    <section class="flow-grid reveal">
      <div class="panel flow-panel">
        <div class="panel-head"><h2>工作流</h2><span class="panel-note">${icon('shieldCheck', 14)} 本地优先 · 不上传任何文件</span></div>
        ${flow}
        <div class="flow-actions">
          ${primaryButton('open-picker', folder ? '更换文件夹' : '选择文件夹开始', 'folderPlus')}
          <a class="btn btn-ghost" href="#/workbench">${icon('layers', 15)} 打开整理</a>
          <a class="btn btn-ghost" href="#/scrape">${icon('search', 15)} 开始刮削</a>
        </div>
      </div>
      <div class="side-stack">
        ${folderPanel}
        ${mdcxPanel}
      </div>
    </section>
    <section class="overview-grid reveal">
      <div class="panel">
        <div class="panel-head"><h2>最近整理</h2><a class="panel-link" href="#/history">全部历史 ${icon('chevronRight', 13)}</a></div>
        <div class="mini-list">${historyRows}</div>
      </div>
      <div class="panel">
        <div class="panel-head"><h2>最近刮削</h2><a class="panel-link" href="#/scrape">打开刮削 ${icon('chevronRight', 13)}</a></div>
        <div class="mini-list">${metaRows}</div>
      </div>
    </section>`;
}

// ---------------------------------------------------------------------------
// Workbench
// ---------------------------------------------------------------------------

export function includedRows(state) {
  const plan = state.plan;
  if (!plan) return [];
  return plan.rows.filter((row) => row.status === 'ok' && !state.excluded.has(row.id));
}

export function filteredRows(state) {
  const plan = state.plan;
  if (!plan) return [];
  const query = (state.search || '').trim().toLowerCase();
  return plan.rows.filter((row) => {
    if (state.filter === 'changed' && row.status === 'unchanged') return false;
    if (state.filter === 'issues' && !(row.status === 'conflict' || row.status === 'invalid')) return false;
    if (state.filter === 'unchanged' && row.status !== 'unchanged') return false;
    if (query) {
      const haystack = `${row.name} ${row.target} ${row.parent}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
}

function folderBar(state) {
  const folder = state.folder;
  return `
    <section class="folder-bar reveal">
      <div class="folder-ico">${icon('folder', 18)}</div>
      <div class="folder-meta">
        <span class="folder-eyebrow">当前文件夹</span>
        <span class="folder-path mono" title="${esc(folder)}">${esc(folder)}</span>
      </div>
      <div class="folder-actions">
        <button class="btn btn-ghost btn-sm" data-action="open-folder" title="在文件管理器中打开">${icon('external', 14)} 打开</button>
        <button class="btn btn-ghost btn-sm" data-action="refresh-preview" ${state.loading ? 'disabled' : ''}>${state.loading ? spinner(13) : icon('refresh', 14)} 重新扫描</button>
        <button class="btn btn-soft btn-sm" data-action="open-picker">更换</button>
      </div>
    </section>`;
}

function scopeRow(state) {
  const isFiles = state.scope === 'files';
  return `
    <div class="scope-row reveal">
      <div class="segmented" role="tablist" aria-label="整理对象">
        <button class="seg ${isFiles ? 'is-active' : ''}" data-action="set-scope" data-scope="files" role="tab" aria-selected="${isFiles}">${icon('file', 14)} 文件</button>
        <button class="seg ${!isFiles ? 'is-active' : ''}" data-action="set-scope" data-scope="folders" role="tab" aria-selected="${!isFiles}">${icon('folder', 14)} 文件夹</button>
      </div>
      ${
        isFiles
          ? `<label class="switch-inline"><input type="checkbox" data-action="toggle-recursive" ${state.recursive ? 'checked' : ''}><span class="switch-ui"></span><span>包含子文件夹</span></label>`
          : `<span class="scope-hint">${icon('info', 14)} 文件夹模式只整理当前目录，不递归</span>`
      }
    </div>`;
}

function statsCard(state) {
  const plan = state.plan;
  const counts = plan.counts;
  const included = includedRows(state).length;
  const issues = counts.conflict + counts.invalid;
  const unit = state.scope === 'files' ? '个文件' : '个文件夹';
  return `
    <section class="stats-card reveal" aria-label="扫描统计">
      <div class="stat">
        <span class="stat-label">扫描项目</span>
        <span class="stat-value">${counts.total}</span>
        <span class="stat-note">${unit}${plan.truncated ? ' · 仅显示前 5000 项' : ''}</span>
      </div>
      <div class="stat stat-accent">
        <span class="stat-label">${statusDot('accent')} 将重命名</span>
        <span class="stat-value">${counts.ok}</span>
        <span class="stat-note">已选择 ${included} 项</span>
      </div>
      <div class="stat ${issues ? 'stat-warn' : ''}">
        <span class="stat-label">${statusDot(issues ? 'warn' : 'muted')} 需处理</span>
        <span class="stat-value">${issues}</span>
        <span class="stat-note">冲突 ${counts.conflict} · 无效 ${counts.invalid}</span>
      </div>
      <div class="stat">
        <span class="stat-label">${statusDot('muted')} 保持不变</span>
        <span class="stat-value">${counts.unchanged}</span>
        <span class="stat-note">名称已符合规则</span>
      </div>
    </section>`;
}

function rulesStrip(state) {
  const options = state.settings.options || {};
  const chips = OPTION_META.map((meta) => {
    const on = Boolean(options[meta.key]);
    return `<button class="rule-chip ${on ? 'is-on' : ''}" data-action="toggle-option" data-key="${meta.key}" aria-pressed="${on}" title="${esc(meta.desc)}">${icon(on ? 'check' : 'plus', 12)}<span>${meta.short}</span></button>`;
  }).join('');
  return `
    <section class="rules-strip reveal">
      <div class="rules-strip-head">
        <span class="mini-label">${icon('sliders', 14)} 内置规则</span>
        <a class="text-link" href="#/rules">管理规则 ${icon('chevronRight', 13)}</a>
      </div>
      <div class="chips">${chips}</div>
    </section>`;
}

function diffHtml(row) {
  if (row.status === 'unchanged' || row.name === row.target) {
    return { oldHtml: esc(row.name), newHtml: esc(row.target) };
  }
  if (!row.target) {
    return { oldHtml: esc(row.name), newHtml: '<span class="empty-name">（空名称）</span>' };
  }
  const parts = diffSegments(row.name, row.target);
  const oldHtml = `${esc(parts.prefix)}${parts.oldMid ? `<mark class="diff-old">${esc(parts.oldMid)}</mark>` : ''}${esc(parts.suffix)}`;
  const newHtml = `${esc(parts.prefixNew)}${parts.newMid ? `<mark class="diff-new">${esc(parts.newMid)}</mark>` : ''}${esc(parts.suffixNew)}`;
  return { oldHtml, newHtml };
}

function statusChip(row) {
  if (row.status === 'ok') return '<span class="chip chip-ok">可重命名</span>';
  if (row.status === 'conflict') return '<span class="chip chip-warn">名称冲突</span>';
  if (row.status === 'invalid') return '<span class="chip chip-bad">名称无效</span>';
  return '<span class="chip chip-muted">无需修改</span>';
}

function rowMeta(row) {
  const bits = [];
  if (row.overridden) bits.push('<span class="mini-badge badge-manual">手动</span>');
  if (row.case_only) bits.push('<span class="mini-badge badge-info">仅大小写</span>');
  if (row.code) bits.push(`<span class="mini-badge badge-code">${esc(row.code)}</span>`);
  if (row.kind === 'folder') bits.push('<span class="mini-badge">文件夹</span>');
  if (row.size && row.kind === 'file') bits.push(`<span class="row-size">${fmtBytes(row.size)}</span>`);
  return bits.join('');
}

function renderRow(state, row) {
  const editing = state.editing && state.editing.id === row.id;
  const included = row.status === 'ok' && !state.excluded.has(row.id);
  const { oldHtml, newHtml } = diffHtml(row);
  const checkCell =
    row.status === 'ok'
      ? `<input type="checkbox" class="row-check" data-action="toggle-row" data-id="${esc(row.id)}" ${included ? 'checked' : ''} aria-label="选择 ${esc(row.name)}">`
      : `<span class="check-placeholder" title="${row.status === 'unchanged' ? '无需修改' : '处理冲突后才能选择'}">${icon('minus', 13)}</span>`;

  const newCell = editing
    ? `<div class="edit-wrap">
         <input id="inline-edit-input" class="inline-input mono" data-input="inline-edit" value="${esc(state.editing.value)}" spellcheck="false" autocomplete="off" aria-label="新名称">
         <button class="icon-btn sm edit-ok" data-action="commit-edit" title="保存（Enter）" aria-label="保存">${icon('check', 14)}</button>
         <button class="icon-btn sm" data-action="cancel-edit" title="取消（Esc）" aria-label="取消">${icon('x', 14)}</button>
       </div>`
    : `<div class="name-row"><span class="name mono target-text">${newHtml}</span><button class="icon-btn sm edit-trigger" data-action="edit-row" data-id="${esc(row.id)}" title="手动修改名称" aria-label="编辑 ${esc(row.name)}">${icon('pencil', 13)}</button></div>
       <div class="new-meta">${rowMeta(row)}</div>`;

  const subLine =
    row.status === 'conflict' || row.status === 'invalid'
      ? `<span class="chip-sub ${row.status === 'invalid' ? 'is-bad' : ''}">${esc(reasonLabel(row.reason))}</span>`
      : row.overridden
        ? `<span class="chip-sub">可恢复推荐名称</span>`
        : '';

  return `
    <div class="row row-${row.status} ${included ? 'is-included' : ''}" data-row-id="${esc(row.id)}">
      <div class="cell cell-check">${checkCell}</div>
      <div class="cell cell-old">
        <div class="name mono">${oldHtml}</div>
        ${row.parent ? `<div class="subpath mono">${esc(row.parent)}/</div>` : ''}
      </div>
      <div class="cell cell-arrow">${icon('arrowRight', 14)}</div>
      <div class="cell cell-new">${newCell}</div>
      <div class="cell cell-status">${statusChip(row)}${subLine}</div>
      <div class="cell cell-actions">
        ${row.overridden ? `<button class="icon-btn sm" data-action="reset-row" data-id="${esc(row.id)}" title="恢复推荐名称" aria-label="恢复推荐名称">${icon('undo', 13)}</button>` : ''}
        <button class="icon-btn sm" data-action="open-row-folder" data-id="${esc(row.id)}" title="打开所在文件夹" aria-label="打开所在文件夹">${icon('folder', 13)}</button>
      </div>
    </div>`;
}

function tableCard(state) {
  const plan = state.plan;
  const counts = plan.counts;
  const rows = filteredRows(state);
  const included = includedRows(state).length;
  const issues = counts.conflict + counts.invalid;
  const tabs = [
    { key: 'all', label: '全部', count: counts.total },
    { key: 'changed', label: '有变更', count: counts.ok + counts.conflict + counts.invalid },
    { key: 'issues', label: '需处理', count: issues },
    { key: 'unchanged', label: '未变化', count: counts.unchanged },
  ];
  const tabsHtml = tabs
    .map(
      (tab) =>
        `<button class="ftab ${state.filter === tab.key ? 'is-active' : ''}" data-action="set-filter" data-filter="${tab.key}">${tab.label}<span class="ftab-count">${tab.count}</span></button>`
    )
    .join('');

  const visibleOk = rows.filter((row) => row.status === 'ok');
  const allVisibleIncluded = visibleOk.length > 0 && visibleOk.every((row) => !state.excluded.has(row.id));

  const bodyHtml = rows.length
    ? rows.map((row) => renderRow(state, row)).join('')
    : `<div class="table-empty">
         <div class="empty-icon small">${icon(state.search ? 'search' : 'filter', 20)}</div>
         <h3>${state.search ? '没有匹配的项目' : '这个筛选下没有内容'}</h3>
         <p>${state.search ? '换一个关键词，或者清空搜索框再试。' : '切换到其他筛选条件看看。'}</p>
         ${state.search ? `<button class="btn btn-soft btn-sm" data-action="clear-search">清空搜索</button>` : ''}
       </div>`;

  return `
    <section class="table-card reveal ${state.loading ? 'is-loading' : ''}">
      <div class="table-toolbar">
        <div class="ftabs" role="tablist" aria-label="筛选">${tabsHtml}</div>
        <div class="toolbar-right">
          <div class="search-box">
            ${icon('search', 14)}
            <input id="search-input" type="search" data-input="search" value="${esc(state.search)}" placeholder="搜索名称…" autocomplete="off" spellcheck="false" aria-label="搜索名称">
            ${state.search ? `<button class="search-clear" data-action="clear-search" aria-label="清空搜索">${icon('x', 12)}</button>` : ''}
          </div>
        </div>
      </div>
      <div class="table-head" role="row">
        <div class="cell cell-check"><input type="checkbox" class="master-check" data-action="toggle-all" ${allVisibleIncluded ? 'checked' : ''} title="全选当前筛选下可重命名的项目" aria-label="全选当前筛选下可重命名的项目"></div>
        <div class="cell cell-old">原文件名</div>
        <div class="cell cell-arrow"></div>
        <div class="cell cell-new">新文件名 <span class="head-hint">点击铅笔可手动修改</span></div>
        <div class="cell cell-status">状态</div>
        <div class="cell cell-actions"></div>
      </div>
      <div class="table-body" id="table-body" role="rowgroup">${bodyHtml}</div>
      <div class="table-foot">
        <div class="foot-info">
          <strong>${included}</strong> 项已选择
          <span class="dot-sep">·</span>
          ${issues ? `${issues} 项需处理后才能重命名` : '冲突已全部排除'}
        </div>
        <div class="foot-actions">
          <span class="kbd-hint"><kbd>Ctrl</kbd><kbd>Z</kbd> 撤销最近一批</span>
          <button class="btn btn-primary" data-action="apply" ${included === 0 || state.applying ? 'disabled' : ''}>${state.applying ? spinner(14) + ' 正在处理…' : icon('check', 15) + ` 应用重命名${included ? `（${included}）` : ''}`}</button>
        </div>
      </div>
    </section>`;
}

function renderWorkbench(state) {
  const actions = `<button class="btn btn-primary" data-action="open-picker">${icon('folderPlus', 15)} 选择文件夹</button>`;
  const head = pageHead(state, 'WORKBENCH', '整理', '把杂乱的文件名规范成统一的番号格式。先预览，再决定是否应用。', actions);

  if (!state.folder) {
    return `${head}
      <section class="state-card reveal">
        ${emptyState({
          iconName: 'folderPlus',
          title: '选择一个文件夹开始整理',
          text: '选择后会立即生成预览：原文件名、新文件名与冲突一目了然。整个过程只读扫描，确认前不会改动任何文件。',
          actions: `${primaryButton('open-picker', '选择文件夹', 'folderPlus')}<a class="btn btn-ghost" href="#/scrape">打开刮削</a>`,
        })}
      </section>`;
  }

  if (!state.plan) {
    if (state.error) {
      return `${head}
        <section class="state-card reveal">
          ${emptyState({
            iconName: 'alert',
            title: '无法读取这个文件夹',
            text: esc(state.error),
            actions: `<button class="btn btn-primary" data-action="refresh-preview">${icon('refresh', 14)} 重新扫描</button><button class="btn btn-ghost" data-action="open-picker">选择其他文件夹</button>`,
          })}
        </section>`;
    }
    return `${head}
      <section class="skeleton-card reveal">
        <div class="skel-row"><span class="skel skel-sm"></span><span class="skel skel-lg"></span></div>
        <div class="skel-row"><span class="skel skel-md"></span><span class="skel skel-md"></span></div>
        <div class="skel-row"><span class="skel skel-lg"></span><span class="skel skel-sm"></span></div>
        <p class="skeleton-note">${spinner(13)} 正在扫描文件夹并生成预览…</p>
      </section>`;
  }

  const plan = state.plan;
  if (!plan.rows.length) {
    return `${head}
      ${folderBar(state)}
      ${scopeRow(state)}
      <section class="state-card reveal">
        ${emptyState({
          iconName: 'folder',
          title: '这里没有可整理的项目',
          text:
            state.scope === 'files'
              ? '当前文件夹里没有找到可整理的普通文件。隐藏文件、系统文件与未完成的下载会被自动跳过。'
              : '当前文件夹里没有子文件夹；如果你要整理文件，请切换到「文件」模式。',
          actions: `<button class="btn btn-primary" data-action="open-picker">${icon('folderPlus', 14)} 换个文件夹</button><button class="btn btn-ghost" data-action="refresh-preview">${icon('refresh', 14)} 重新扫描</button>`,
        })}
      </section>`;
  }

  const banner = state.error
    ? `<div class="error-banner reveal">${icon('alert', 15)}<span>${esc(state.error)}</span><button class="icon-btn sm" data-action="dismiss-error" aria-label="关闭">${icon('x', 13)}</button></div>`
    : '';

  return `${head}${banner}${folderBar(state)}${scopeRow(state)}${statsCard(state)}${rulesStrip(state)}${tableCard(state)}`;
}

// ---------------------------------------------------------------------------
// Scrape (MDCx)
// ---------------------------------------------------------------------------

function mdcxStatusPanel(state) {
  const status = state.mdcx;
  if (state.mdcxLoading && !status) {
    return `<section class="panel"><div class="empty-inline">${spinner(14)} 正在检测 MDCx 引擎…</div></section>`;
  }
  if (!status) {
    return `<section class="panel"><div class="empty-inline">${spinner(14)} 正在检测 MDCx 引擎…</div></section>`;
  }
  if (!status.available) {
    const hints = (status.hints || []).map((hint) => `<li>${esc(hint)}</li>`).join('');
    const issues = (status.issues || []).slice(0, 3).map((issue) => `<li class="issue">${esc(issue)}</li>`).join('');
    return `
      <section class="callout callout-warn reveal">
        <div class="callout-icon">${icon('alert', 18)}</div>
        <div class="callout-body">
          <strong>MDCx 引擎还没有接入</strong>
          <p>${esc(status.error || '需要单独安装 MDCx 并配置其目录与 Python。')}</p>
          ${issues ? `<ul class="hints-list">${issues}</ul>` : ''}
          ${hints ? `<ul class="hints-list">${hints}</ul>` : ''}
          <div class="callout-actions">
            <button class="btn btn-soft btn-sm" data-action="detect-mdcx" ${state.mdcxLoading ? 'disabled' : ''}>${icon('refresh', 14)} 重新检测</button>
            <a class="btn btn-ghost btn-sm" href="#/settings">${icon('settings', 14)} 配置 MDCx</a>
          </div>
        </div>
      </section>`;
  }
  return `
    <section class="panel engine-card reveal">
      <div class="engine-main">
        <span class="engine-dot ok">${statusDot('ok')}</span>
        <div class="engine-copy">
          <strong>MDCx 引擎已就绪</strong>
          <small class="mono" title="${esc(status.home || '')}">${esc(status.home || '')}</small>
        </div>
      </div>
      <div class="engine-meta">
        <span class="chip chip-muted">Python ${esc(status.python_version || '')}</span>
        <span class="chip chip-muted">${esc((status.sites || []).join(' · ') || '—')}</span>
      </div>
      <div class="engine-actions">
        <button class="btn btn-ghost btn-sm" data-action="detect-mdcx" ${state.mdcxLoading ? 'disabled' : ''}>${state.mdcxLoading ? spinner(13) : icon('refresh', 14)} 重新检测</button>
        <button class="btn btn-ghost btn-sm" data-action="launch-mdcx">${icon('external', 14)} 启动 MDCx 桌面版</button>
      </div>
    </section>`;
}

function renderJob(state) {
  const job = state.scrape.job;
  if (!job) return '';
  const running = job.status === 'queued' || job.status === 'running';
  const percent = job.total ? Math.round((job.completed / job.total) * 100) : 0;
  const items = (job.items || [])
    .map((item) => {
      const meta = item.metadata || {};
      const details = item.status === 'failed'
        ? `<span class="job-error">${esc(item.error || '失败')}</span>`
        : meta.title
          ? `<span class="job-title">${esc(meta.title)}</span>`
          : '';
      return `<div class="job-item is-${item.status}">
        <span class="job-code mono">${esc(item.code)}</span>
        <span class="chip chip-${item.status === 'done' ? 'ok' : item.status === 'failed' ? 'bad' : item.status === 'running' ? 'info' : 'muted'}">${ITEM_STATUS[item.status] || item.status}</span>
        ${details}
      </div>`;
    })
    .join('');
  return `
    <section class="panel job-panel reveal">
      <div class="panel-head">
        <h2>${icon(running ? 'refresh' : 'checkCircle', 16)} 刮削任务 <span class="job-id mono">#${esc(job.id)}</span></h2>
        <div class="job-head-right">
          <span class="chip chip-${job.status === 'done' ? 'ok' : job.status === 'failed' ? 'bad' : job.status === 'partial' || job.status === 'cancelled' ? 'warn' : 'info'}">${JOB_STATUS[job.status] || job.status}</span>
          ${running ? `<button class="btn btn-ghost btn-sm" data-action="cancel-scrape">${icon('x', 13)} 取消</button>` : ''}
        </div>
      </div>
      <div class="progress" role="progressbar" aria-valuenow="${percent}" aria-valuemin="0" aria-valuemax="100"><span class="progress-bar" style="width:${percent}%"></span></div>
      <div class="job-meta"><span>${job.completed} / ${job.total} 已完成</span><span class="sep">·</span><span>成功 ${job.succeeded}</span><span class="sep">·</span><span>失败 ${job.failed}</span></div>
      ${items ? `<div class="job-items">${items}</div>` : ''}
    </section>`;
}

function renderMetadataList(state) {
  const cache = state.scrape.cache || [];
  if (!cache.length) {
    return `<div class="empty-inline">${icon('info', 15)} 本地还没有缓存的元数据。刮削成功后，结果会自动保存在这里。</div>`;
  }
  return cache
    .slice(0, 60)
    .map((item) => {
      const tags = (item.tags || []).slice(0, 6).map((tag) => `<span class="tag">${esc(tag)}</span>`).join('');
      const actors = (item.actors || []).join(' / ') || '—';
      const lineBits = [actors, item.release, item.studio || item.publisher || item.series].filter(Boolean);
      return `
        <article class="meta-card">
          <div class="meta-tile" aria-hidden="true"><span>${esc(String(item.code || '').split('-')[0] || '?')}</span><small>${esc(String(item.code || '').split('-').slice(1).join('-') || '')}</small></div>
          <div class="meta-body">
            <div class="meta-top"><span class="meta-code mono">${esc(item.code || '')}</span><span class="meta-src">${esc((item.sites || []).join(' / ') || item.source || '')}</span></div>
            <h3 class="meta-title">${esc(item.title || '（无标题）')}</h3>
            <p class="meta-line">${esc(lineBits.join(' · '))}</p>
            ${tags ? `<div class="meta-tags">${tags}</div>` : ''}
            ${item.outline ? `<p class="meta-outline">${esc(String(item.outline).slice(0, 160))}${String(item.outline).length > 160 ? '…' : ''}</p>` : ''}
            <div class="meta-foot">${item.original_title ? `<span title="${esc(item.original_title)}">原标题：${esc(String(item.original_title).slice(0, 46))}</span>` : ''}<span>缓存于 ${esc(fmtTime(item.cached_at || item.fetched_at))}</span></div>
          </div>
        </article>`;
    })
    .join('');
}

function renderScrape(state) {
  const status = state.mdcx;
  const available = Boolean(status && status.available);
  const jobRunning = Boolean(state.scrape.job && ['queued', 'running'].includes(state.scrape.job.status));
  const actions = `<a class="btn btn-ghost" href="#/settings">${icon('settings', 15)} 引擎设置</a>`;
  const head = pageHead(state, 'SCRAPE', '刮削', '通过 MDCx 引擎按番号获取标题、演员与发行元数据；结果缓存在本地，离线也可以查看。', actions);

  const planCodes = state.plan ? [...new Set(state.plan.rows.map((row) => row.code).filter(Boolean))] : [];
  const codesPlaceholder = 'SSIS-123\nABP-001\n每行一个，或用逗号分隔';
  const form = `
    <section class="panel scrape-form reveal">
      <div class="panel-head">
        <div><h2>番号列表</h2><p>将交给 MDCx 的抓取器逐个查询；一次最多 30 个番号。</p></div>
        <span class="panel-note">${icon('info', 13)} 站点：${esc((status?.sites || state.mdcxConfig?.sites || []).join(' · ') || '—')}</span>
      </div>
      <textarea id="scrape-codes" class="textarea mono" data-input="scrape-codes" rows="3" placeholder="${codesPlaceholder}" spellcheck="false" aria-label="要刮削的番号列表">${esc(state.scrape.codes)}</textarea>
      <div class="form-foot">
        <span class="field-hint">${planCodes.length ? `当前预览中识别到 ${planCodes.length} 个番号` : '还没有整理预览时可以手动输入番号'}</span>
        <div class="form-actions">
          <button class="btn btn-ghost btn-sm" data-action="fill-plan-codes" ${planCodes.length ? '' : 'disabled'}>${icon('layers', 14)} 从当前预览填入</button>
          <button class="btn btn-primary btn-sm" data-action="start-scrape" ${!available || state.scrape.starting || jobRunning ? 'disabled' : ''}>${state.scrape.starting || jobRunning ? spinner(13) + ' 刮削中…' : icon('search', 14) + ' 开始刮削'}</button>
        </div>
      </div>
    </section>`;

  const jobHtml = renderJob(state);
  const metaPanel = `
    <section class="panel metadata-panel reveal">
      <div class="panel-head">
        <div><h2>本地元数据库</h2><p>已缓存 ${state.scrape.cacheCount || 0} 个番号 · 最近更新在前</p></div>
        <button class="btn btn-ghost btn-sm" data-action="refresh-metadata" ${state.scrape.cacheLoading ? 'disabled' : ''}>${state.scrape.cacheLoading ? spinner(13) : icon('refresh', 14)} 刷新</button>
      </div>
      <div class="meta-list">${renderMetadataList(state)}</div>
    </section>`;

  return `${head}${mdcxStatusPanel(state)}${form}${jobHtml}${metaPanel}`;
}

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------

function historyStatus(batch) {
  if (batch.status === 'undone') return { label: '已撤销', cls: 'muted' };
  if (batch.status === 'partially_undone') return { label: '部分撤销', cls: 'warn' };
  if (batch.status === 'archived') return { label: '旧版存档', cls: 'neutral' };
  return { label: '已应用', cls: 'ok' };
}

function renderHistory(state) {
  const actions = `<button class="btn btn-ghost btn-sm" data-action="refresh-history" ${state.historyLoading ? 'disabled' : ''}>${state.historyLoading ? spinner(13) : icon('refresh', 14)} 刷新</button>`;
  const head = pageHead(state, 'HISTORY', '历史', '每一次重命名都有据可查；最近一批随时可以整批撤销。', actions);

  if (state.history === null) {
    return `${head}<section class="state-card reveal"><div class="empty-state"><div class="empty-icon">${icon('history', 22)}</div><p>${spinner(13)} 正在读取历史…</p></div></section>`;
  }
  if (state.historyError) {
    return `${head}<section class="state-card reveal">${emptyState({
      iconName: 'alert',
      title: '历史记录读取失败',
      text: esc(state.historyError),
      actions: `<button class="btn btn-primary" data-action="refresh-history">${icon('refresh', 14)} 重试</button>`,
    })}</section>`;
  }
  if (!state.history.length) {
    return `${head}<section class="state-card reveal">${emptyState({
      iconName: 'history',
      title: '还没有重命名记录',
      text: '每次应用重命名后，这里会记录目录、时间与每一条改名结果。你可以随时撤销最近一批。',
      actions: `<a class="btn btn-primary" href="#/workbench">${icon('layers', 14)} 去整理文件</a>`,
    })}</section>`;
  }

  const cards = state.history
    .map((batch, index) => {
      const status = historyStatus(batch);
      const reverted = batch.entries.filter((entry) => entry.state === 'reverted').length;
      const entriesHtml = batch.entries
        .map((entry) => {
          const isReverted = entry.state === 'reverted';
          return `<div class="hist-entry ${isReverted ? 'is-reverted' : ''}">
            <span class="hist-source mono">${esc(entry.source_rel)}</span>
            <span class="hist-arrow">${icon('arrowRight', 12)}</span>
            <span class="hist-target mono">${esc(entry.target_rel)}</span>
            <span class="hist-state">${isReverted ? '<span class="mini-badge badge-info">已撤销</span>' : ''}</span>
          </div>`;
        })
        .join('');
      const scopeText = batch.scope === 'folders' ? '文件夹' : '文件';
      return `
        <article class="history-card reveal" data-batch-id="${batch.id}">
          <header class="history-head">
            <div class="history-title-wrap">
              <span class="chip chip-${status.cls}">${status.label}</span>
              <span class="history-id mono">#${batch.id}</span>
              <span class="history-time">${fmtTime(batch.created_at)}</span>
              <span class="history-scope">${scopeText}${batch.recursive ? ' · 包含子文件夹' : ''}</span>
            </div>
            <div class="history-actions">
              ${batch.can_undo ? `<button class="btn btn-soft btn-sm" data-action="ask-undo" data-batch="${batch.id}">${icon('undo', 14)} 撤销此批次</button>` : ''}
            </div>
          </header>
          <div class="history-folder">${icon('folder', 13)}<span class="mono" title="${esc(batch.folder)}">${esc(batch.folder || '（未记录目录）')}</span></div>
          ${batch.note ? `<div class="history-note">${icon('info', 13)} ${esc(batch.note)}</div>` : ''}
          <div class="history-counts">
            <span>${batch.total} 项重命名</span>
            ${batch.failed ? `<span class="count-bad">${batch.failed} 项失败</span>` : ''}
            ${reverted ? `<span class="count-muted">${reverted} 项已还原</span>` : ''}
            ${batch.status === 'archived' && !batch.can_undo ? '<span class="count-muted">仅存档，无法撤销</span>' : ''}
          </div>
          <details class="history-details" ${index === 0 || batch.can_undo ? 'open' : ''}>
            <summary>${icon('chevronDown', 13)} 查看 ${batch.entries.length} 条改名记录</summary>
            <div class="hist-entries">${entriesHtml}</div>
          </details>
        </article>`;
    })
    .join('');

  return `${head}<div class="history-list">${cards}</div>`;
}

// ---------------------------------------------------------------------------
// Rules
// ---------------------------------------------------------------------------

function renderRules(state) {
  const head = pageHead(state, 'RULES', '规则', '内置规则负责番号规范化；自定义规则按顺序追加在前缀、后缀与替换中。');
  const options = state.settings.options || {};
  const rules = state.settings.rules || [];

  const optionItems = OPTION_META.map((meta) => {
    const on = Boolean(options[meta.key]);
    return `
      <div class="rule-item">
        <div class="rule-item-copy">
          <strong>${meta.label}</strong>
          <p>${esc(meta.desc)}</p>
        </div>
        <label class="switch" title="启用或关闭此规则">
          <input type="checkbox" data-action="toggle-option" data-key="${meta.key}" ${on ? 'checked' : ''}>
          <span class="switch-ui"></span>
        </label>
      </div>`;
  }).join('');

  const alwaysOn = `
    <div class="always-on-list">
      <div class="always-on-item"><span class="always-icon">${icon('sparkles', 14)}</span><div><strong>番号标准化</strong><p>把 SSIS00123、abp-001 统一为 SSIS-123、ABP-001：字母大写、去掉多余前导零。</p></div></div>
      <div class="always-on-item"><span class="always-icon">${icon('layers', 14)}</span><div><strong>分集与 CD 标记</strong><p>partN 统一为 .partN，CD 统一为 -cdN；主视频文件只保留「番号 + 分集 + CD」。</p></div></div>
      <div class="always-on-item"><span class="always-icon">${icon('shield', 14)}</span><div><strong>附属文件保护</strong><p>字幕、图片等附属文件保留番号后的信息，例如 SSIS00123.chs.srt → SSIS-123.chs.srt。</p></div></div>
    </div>`;

  const ruleItems = rules.length
    ? rules
        .map((rule, index) => {
          const kindLabel = rule.kind === 'prefix' ? '前缀' : rule.kind === 'suffix' ? '后缀' : '替换';
          let expression = '';
          if (rule.kind === 'prefix') expression = `在开头添加 <code>${esc(rule.find)}</code>`;
          else if (rule.kind === 'suffix') expression = `在结尾添加 <code>${esc(rule.find)}</code>`;
          else expression = `<code>${esc(rule.find)}</code> <span class="arrow-mini">→</span> <code>${esc(rule.replace) || '（删除）'}</code>`;
          return `
            <div class="custom-rule-row">
              <span class="rule-index mono">${String(index + 1).padStart(2, '0')}</span>
              <div class="custom-rule-copy">
                <span class="mini-badge badge-${rule.kind}">${kindLabel}</span>
                <span class="rule-expression">${expression}</span>
              </div>
              <div class="rule-row-actions">
                <button class="icon-btn sm" data-action="rule-up" data-index="${index}" ${index === 0 ? 'disabled' : ''} title="上移" aria-label="上移">${icon('arrowUp', 13)}</button>
                <button class="icon-btn sm" data-action="rule-down" data-index="${index}" ${index === rules.length - 1 ? 'disabled' : ''} title="下移" aria-label="下移">${icon('arrowDown', 13)}</button>
                <button class="icon-btn sm danger-hover" data-action="rule-delete" data-index="${index}" title="删除" aria-label="删除">${icon('trash', 13)}</button>
              </div>
            </div>`;
        })
        .join('')
    : `<div class="empty-inline">${icon('info', 14)} 还没有自定义规则。添加一条前缀、后缀或替换规则试试。</div>`;

  const form = state.rulesForm;
  const findLabel = form.kind === 'replace' ? '查找内容' : form.kind === 'prefix' ? '前缀内容' : '后缀内容';
  const formFields =
    form.kind === 'replace'
      ? `<div class="field"><label for="rule-find">查找内容</label><input id="rule-find" class="input mono" data-input="rule-find" value="${esc(form.find)}" placeholder="例如：中文字幕" autocomplete="off"></div>
         <div class="field"><label for="rule-replace">替换为</label><input id="rule-replace" class="input mono" data-input="rule-replace" value="${esc(form.replace)}" placeholder="例如：CHS（留空表示删除）" autocomplete="off"></div>`
      : `<div class="field"><label for="rule-find">${findLabel}</label><input id="rule-find" class="input mono" data-input="rule-find" value="${esc(form.find)}" placeholder="${form.kind === 'prefix' ? '例如：FAV-' : '例如：-收藏'}" autocomplete="off"></div>`;

  const tester = state.tester;
  const testerResult = tester.result
    ? `<div class="tester-result">
         <div class="tester-line"><span class="tester-label">结果</span><span class="mono tester-out">${esc(tester.result.target)}</span></div>
         ${tester.result.changed ? '<span class="mini-badge badge-ok">名称会改变</span>' : '<span class="mini-badge badge-muted">无需修改</span>'}
         ${tester.result.code ? `<span class="mini-badge badge-code">${esc(tester.result.code)}</span>` : ''}
       </div>`
    : '';

  return `${head}
    <div class="rules-layout">
      <div class="rules-column">
        <section class="panel reveal">
          <div class="panel-head"><div><h2>内置规则</h2><p>四个可调开关，随时在整理页也能切换。</p></div></div>
          <div class="rule-list">${optionItems}</div>
          <div class="panel-sep"></div>
          <div class="panel-subhead">${icon('lock', 13)} 始终启用</div>
          ${alwaysOn}
        </section>
        <section class="panel reveal">
          <div class="panel-head"><div><h2>规则试算</h2><p>输入一个文件名，看看当前规则会把它变成什么。</p></div></div>
          <div class="tester-form">
            <input id="tester-input" class="input mono grow" data-input="tester-input" value="${esc(state.tester.input)}" placeholder="例如：hhd800.com@SSIS00123.chs.srt" autocomplete="off" spellcheck="false" aria-label="测试文件名">
            <button class="btn btn-primary btn-sm" data-action="run-tester" ${state.tester.loading ? 'disabled' : ''}>${state.tester.loading ? spinner(13) : icon('zap', 14)} 试算</button>
          </div>
          ${testerResult}
        </section>
        <section class="panel reveal">
          <div class="panel-head"><div><h2>规则如何工作</h2><p>从原名到规范名，依次经过这些步骤。</p></div></div>
          <ol class="pipeline">
            <li><span>01</span><div><strong>清理</strong><p>移除下载站前缀、hhb 冗余尾巴与非法字符。</p></div></li>
            <li><span>02</span><div><strong>提取</strong><p>先取出 partN 与 CD 标记，再识别番号并统一为「字母-数字」。</p></div></li>
            <li><span>03</span><div><strong>组装</strong><p>主视频只保留番号、分集与 CD；附属文件额外保留语言等信息。</p></div></li>
            <li><span>04</span><div><strong>自定义</strong><p>按你设定的顺序追加前缀、后缀与替换规则，并再次清理非法字符。</p></div></li>
          </ol>
        </section>
        <section class="panel reveal">
          <div class="panel-head"><div><h2>示例</h2><p>几条典型的重命名结果。</p></div></div>
          <div class="sample-list">
            ${SAMPLE_RULES.map(([from, to, why]) => `<div class="sample-row"><div class="sample-line"><span class="mono sample-old">${esc(from)}</span><span class="sample-arrow">${icon('arrowRight', 12)}</span><span class="mono sample-new">${esc(to)}</span></div><span class="sample-why">${why}</span></div>`).join('')}
          </div>
        </section>
      </div>
      <div class="rules-column">
        <section class="panel reveal">
          <div class="panel-head">
            <div><h2>自定义规则</h2><p>从上到下依次执行；前缀与后缀只添加一次，重复应用结果不变。</p></div>
            <button class="btn btn-ghost btn-sm" data-action="ask-reset-rules">${icon('refresh', 13)} 恢复默认</button>
          </div>
          <div class="custom-rule-list">${ruleItems}</div>
          <div class="panel-sep"></div>
          <form class="rule-form" id="rule-form">
            <div class="field">
              <label for="rule-kind">规则类型</label>
              <select id="rule-kind" class="input" data-change="rule-kind">
                <option value="replace" ${form.kind === 'replace' ? 'selected' : ''}>替换 · 查找并替换文本</option>
                <option value="prefix" ${form.kind === 'prefix' ? 'selected' : ''}>前缀 · 添加到名称开头</option>
                <option value="suffix" ${form.kind === 'suffix' ? 'selected' : ''}>后缀 · 添加到名称结尾</option>
              </select>
            </div>
            <div class="field-row">${formFields}</div>
            <button type="button" class="btn btn-primary" data-action="add-rule">${icon('plus', 15)} 添加规则</button>
          </form>
        </section>
        <section class="panel reveal">
          <div class="panel-head"><div><h2>小提示</h2></div></div>
          <ul class="tips">
            <li>${icon('check', 13)} 规则只会保存在本机数据库，不会写入任何文件。</li>
            <li>${icon('check', 13)} 如果替换规则的「替换为」包含「查找内容」，重复应用可能继续变化，请留意结果。</li>
            <li>${icon('check', 13)} 手动改名只在当前这次整理中生效，不会改动规则。</li>
          </ul>
        </section>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

function mdcxSettingsPanel(state) {
  const status = state.mdcx;
  const form = state.mdcxForm || { home: '', python: '', sites: '', proxy: '', timeout: 20, retries: 1 };
  const badge = status
    ? status.available
      ? '<span class="chip chip-ok">已就绪</span>'
      : '<span class="chip chip-muted">未连接</span>'
    : '<span class="chip chip-muted">检测中</span>';
  const detail = [];
  if (status && status.available) {
    detail.push(`<div class="status-line">${statusDot('ok')}<span>已找到可用的 MDCx：<span class="mono">${esc(status.home)}</span></span></div>`);
    detail.push(`<p class="muted-text">Python ${esc(status.python_version)} · ${esc(status.python)}</p>`);
  } else if (status && status.error) {
    detail.push(`<div class="callout-inline">${icon('alert', 14)}<span>${esc(status.error)}</span></div>`);
  }
  for (const issue of (status?.issues || []).slice(0, 3)) detail.push(`<div class="issue-line">${icon('info', 13)} ${esc(issue)}</div>`);
  for (const hint of (status?.available ? [] : status?.hints || []).slice(0, 4)) detail.push(`<div class="issue-line">${esc(hint)}</div>`);

  return `
    <section class="panel span-2 reveal" id="mdcx-settings">
      <div class="panel-head">
        <div><h2>MDCx 集成</h2><p>可选的外部元数据引擎（GPLv3 独立项目，通过它自己的命令行调用，不分发其代码）。</p></div>
        ${badge}
      </div>
      <div class="form-grid">
    <div class="field field-wide"><label for="mdcx-home">MDCx 源码目录</label><input id="mdcx-home" class="input mono" data-input="mdcx-home" value="${esc(form.home)}" placeholder="例如：D:\\tools\\mdcx-new（须包含 mdcx\\cmd\\crawl.py，不是 exe 目录）" autocomplete="off" spellcheck="false"></div>
        <div class="field field-wide"><label for="mdcx-python">Python 解释器（可留空自动探测 .venv）</label><input id="mdcx-python" class="input mono" data-input="mdcx-python" value="${esc(form.python)}" placeholder="例如：D:\\tools\\mdcx\\.venv\\Scripts\\python.exe" autocomplete="off" spellcheck="false"></div>
        <div class="field"><label for="mdcx-sites">抓取站点（逗号分隔）</label><input id="mdcx-sites" class="input mono" data-input="mdcx-sites" value="${esc(form.sites)}" placeholder="airav_cc, javbus" autocomplete="off" spellcheck="false"></div>
        <div class="field"><label for="mdcx-proxy">代理（可选）</label><input id="mdcx-proxy" class="input mono" data-input="mdcx-proxy" value="${esc(form.proxy)}" placeholder="http://127.0.0.1:7890" autocomplete="off" spellcheck="false"></div>
        <div class="field field-small"><label for="mdcx-timeout">单站超时（秒）</label><input id="mdcx-timeout" class="input" type="number" min="5" max="120" data-input="mdcx-timeout" value="${esc(form.timeout)}"></div>
        <div class="field field-small"><label for="mdcx-retries">重试次数</label><input id="mdcx-retries" class="input" type="number" min="0" max="3" data-input="mdcx-retries" value="${esc(form.retries)}"></div>
      </div>
      <div class="form-actions">
        <button class="btn btn-primary btn-sm" data-action="save-mdcx" ${state.mdcxSaving ? 'disabled' : ''}>${state.mdcxSaving ? spinner(13) + ' 检测中…' : icon('check', 14) + ' 保存并检测'}</button>
        <button class="btn btn-ghost btn-sm" data-action="detect-mdcx" ${state.mdcxLoading ? 'disabled' : ''}>${state.mdcxLoading ? spinner(13) : icon('refresh', 14)} 重新检测</button>
        <button class="btn btn-ghost btn-sm" data-action="launch-mdcx" ${status && status.available ? '' : 'disabled'}>${icon('external', 14)} 启动 MDCx 桌面版</button>
        <span class="muted-text">可用站点示例：${esc((status?.known_sites || []).slice(0, 8).join(', ') || 'airav_cc, javbus, jav321, javdb, dmm …')}</span>
      </div>
      <div class="mdcx-detail">${detail.join('')}</div>
    </section>`;
}

function renderSettings(state) {
  const head = pageHead(state, 'SETTINGS', '设置', '外观、MDCx 引擎、本地数据与旧版本迁移。');
  const prefs = [
    { key: 'auto', label: '跟随系统', icon: 'monitor' },
    { key: 'light', label: '浅色', icon: 'sun' },
    { key: 'dark', label: '深色', icon: 'moon' },
  ];
  const themeOptions = prefs
    .map(
      (item) =>
        `<button class="theme-option ${state.themePref === item.key ? 'is-active' : ''}" data-action="set-theme" data-theme="${item.key}">${icon(item.icon, 15)}<span>${item.label}</span></button>`
    )
    .join('');

  const migrate = state.migrate;
  const migrateResult = migrate.result
    ? `<div class="migrate-result">
         ${migrate.result.already_imported
           ? `<div class="notice notice-muted">${icon('info', 14)} 该目录已经导入过，本次跳过以避免重复。</div>`
           : `<div class="notice notice-ok">${icon('checkCircle', 14)} 导入完成：新增 ${migrate.result.rules_imported} 条规则、${migrate.result.history_entries} 条历史（${migrate.result.batches_created} 个存档批次）。</div>
              ${migrate.result.options_imported ? '' : '<div class="notice notice-muted">选项设置未覆盖（已有设置）。</div>'}
              ${migrate.result.warnings.map((warning) => `<div class="notice notice-warn">${icon('alert', 14)} ${esc(warning)}</div>`).join('')}
              <p class="muted-text">旧版历史只作存档展示，不会被一键撤销；请在文件管理器中自行确认旧文件状态。</p>`}
       </div>`
    : '';

  return `${head}
    <div class="settings-grid">
      ${mdcxSettingsPanel(state)}
      <section class="panel reveal">
        <div class="panel-head"><div><h2>外观</h2><p>选择界面主题，变化会立即生效并保存在当前浏览器。</p></div></div>
        <div class="theme-options">${themeOptions}</div>
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>数据与存储</h2><p>设置、自定义规则、历史与元数据缓存全部保存在本机 SQLite 数据库中。</p></div></div>
        <div class="kv-list">
          <div class="kv"><span class="kv-label">数据目录</span><span class="kv-value mono" title="${esc(state.boot.data_dir)}">${esc(state.boot.data_dir)}</span></div>
          <div class="kv"><span class="kv-label">数据库</span><span class="kv-value mono" title="${esc(state.boot.db_path)}">${esc(state.boot.db_path)}</span></div>
          <div class="kv"><span class="kv-label">版本</span><span class="kv-value">${esc(state.boot.app)} v${esc(state.boot.version)}</span></div>
        </div>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" data-action="open-data-dir">${icon('folder', 14)} 打开数据目录</button>
          <span class="muted-text">${icon('lock', 13)} 不联网、不上传、不收集遥测（仅 MDCx 刮削会访问所配置的站点）</span>
        </div>
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>从旧版迁移</h2><p>导入 v1 的 config.ini、state.json、custom_rules.json 与 history.json。</p></div></div>
        <p class="muted-text">选择旧版的工作目录（数据文件通常和旧脚本放在一起）。历史记录会作为存档保存在「历史」页，规则与开关会合并到当前设置。</p>
        <div class="migrate-form">
          <input id="migrate-input" class="input mono" data-input="migrate-input" value="${esc(migrate.path)}" placeholder="例如：D:\\tools\\JAV-code-Purifier" autocomplete="off" spellcheck="false" aria-label="旧版目录路径">
          <button class="btn btn-primary btn-sm" data-action="run-migrate" ${migrate.busy ? 'disabled' : ''}>${migrate.busy ? spinner(13) + ' 导入中…' : icon('cornerDownRight', 14) + ' 开始导入'}</button>
        </div>
        ${migrate.error ? `<div class="notice notice-danger">${icon('alert', 14)} ${esc(migrate.error)}</div>` : ''}
        ${migrateResult}
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>关于</h2><p>本地优先的文件名整理与元数据工作台。</p></div></div>
        <div class="about">
          <img class="about-mark" src="/assets/icon.png" alt="Code Purifier 原版图标" width="44" height="44">
          <div><strong>JAV Code Purifier × MDCx</strong><p>v${esc(state.boot.version)} · 本项目 MIT · MDCx 为独立 GPLv3 项目</p></div>
        </div>
        <p class="muted-text">整理、历史、规则与缓存全部在本机完成；只有你主动发起刮削时，MDCx 才会访问所配置的站点。</p>
        <div class="panel-actions">
          <a class="btn btn-ghost btn-sm" href="https://github.com/naomi032/JAV-code-Purifier" target="_blank" rel="noopener noreferrer">${icon('external', 13)} 本项目仓库</a>
        <a class="btn btn-ghost btn-sm" href="https://github.com/longyudev/mdcx-new" target="_blank" rel="noopener noreferrer">${icon('external', 13)} MDCx 上游</a>
        </div>
      </section>
    </div>`;
}

// ---------------------------------------------------------------------------
// Modal
// ---------------------------------------------------------------------------

export function renderModal(state) {
  const modal = state.modal;
  if (!modal) return '';
  let title = '';
  let body = '';
  let footer = '';

  if (modal.type === 'apply-confirm') {
    const count = includedRows(state).length;
    const folder = state.folder || '';
    title = '确认应用重命名';
    body = `
      <div class="confirm-lead"><span class="confirm-icon accent">${icon('zap', 18)}</span><div><p>即将重命名 <strong>${count}</strong> 个项目</p><span class="mono confirm-folder" title="${esc(folder)}">${esc(folder)}</span></div></div>
      <ul class="confirm-notes">
        <li>${icon('check', 13)} 只修改名称，不改动文件内容，也不会删除任何文件。</li>
        <li>${icon('check', 13)} 冲突与无效项已被排除，不会执行。</li>
        <li>${icon('check', 13)} 操作会写入本地历史，可以整批撤销。</li>
      </ul>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">先不执行</button>
      <button class="btn btn-primary" data-action="confirm-apply" ${state.applying || count === 0 ? 'disabled' : ''}>${state.applying ? spinner(14) + ' 正在处理…' : icon('check', 15) + ` 确认重命名（${count}）`}</button>`;
  } else if (modal.type === 'undo-confirm') {
    title = '撤销这次重命名？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('undo', 18)}</span><div><p>将把批次 <strong class="mono">#${modal.batchId}</strong> 的 ${modal.count} 个项目恢复为原名。</p><span class="muted-text">若原名称已被新文件占用，对应项目会被跳过并报告，不会覆盖。</span></div></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      <button class="btn btn-primary" data-action="confirm-undo" data-batch="${modal.batchId}" ${state.applying ? 'disabled' : ''}>${state.applying ? spinner(14) + ' 正在撤销…' : icon('undo', 15) + ' 确认撤销'}</button>`;
  } else if (modal.type === 'reset-rules') {
    title = '恢复默认规则？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('refresh', 18)}</span><div><p>内置开关将恢复默认开启，所有自定义规则会被清空。</p><span class="muted-text">文件本身不会受到影响，历史记录也不会被删除。</span></div></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      <button class="btn btn-primary" data-action="confirm-reset-rules">${icon('refresh', 15)} 恢复默认</button>`;
  } else if (modal.type === 'result') {
    const result = modal.result || {};
    const failed = result.failed || [];
    const skipped = result.skipped || [];
    const ok = result.renamed || 0;
    const hasProblem = failed.length > 0;
    title = hasProblem ? '重命名部分完成' : '重命名完成';
    body = `
      <div class="result-hero ${hasProblem ? 'has-problem' : ''}">
        <span class="result-icon">${icon(hasProblem ? 'alert' : 'checkCircle', 24)}</span>
        <div>
          <p class="result-title">${ok ? `已成功重命名 ${ok} 个项目` : '没有项目被重命名'}</p>
          <p class="muted-text">${hasProblem ? '部分项目没有完成，原因见下方。' : '文件名已更新，预览也已刷新。'}</p>
        </div>
      </div>
      <div class="result-stats">
        <div><span>成功</span><strong>${ok}</strong></div>
        <div><span>失败</span><strong>${failed.length}</strong></div>
        <div><span>跳过</span><strong>${skipped.length}</strong></div>
      </div>
      ${failed.length ? `<div class="result-list"><span class="section-label">失败项目</span>${failed.slice(0, 12).map((item) => `<div class="result-row"><span class="mono">${esc(item.name || item.source || item.id)}</span><span class="row-error">${esc(item.error || '')}</span></div>`).join('')}${failed.length > 12 ? `<p class="muted-text">… 其余 ${failed.length - 12} 项</p>` : ''}</div>` : ''}
      ${!hasProblem && skipped.length ? `<p class="muted-text">${skipped.length} 个项目因为状态变化被跳过（例如已被占用或已不存在）。</p>` : ''}`;
    footer = `
      ${result.batch_id ? `<button class="btn btn-soft" data-action="undo-batch" data-batch="${result.batch_id}" ${state.applying ? 'disabled' : ''}>${icon('undo', 14)} 撤销本次重命名</button>` : ''}
      <button class="btn btn-primary" data-action="modal-cancel">完成</button>`;
  }

  return `
    <div class="overlay" data-overlay="modal" role="presentation">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <header class="modal-head">
          <h2 id="modal-title">${title}</h2>
          <button class="icon-btn sm" data-action="modal-cancel" aria-label="关闭">${icon('x', 16)}</button>
        </header>
        <div class="modal-body">${body}</div>
        <footer class="modal-foot">${footer}</footer>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Folder picker
// ---------------------------------------------------------------------------

export function renderPicker(state) {
  const picker = state.picker;
  if (!picker) return '';
  const data = picker.data;
  const roots = (picker.roots || []).map((root) => `<button class="picker-chip" data-action="picker-go" data-path="${esc(root.path)}">${icon('drive', 13)} ${esc(root.label)}</button>`).join('');
  const shortcuts = (picker.shortcuts || []).map((item) => `<button class="picker-chip" data-action="picker-go" data-path="${esc(item.path)}">${icon('home', 13)} ${esc(item.label)}</button>`).join('');

  let listHtml = '';
  if (picker.loading) {
    listHtml = `<div class="picker-placeholder">${spinner(16)} 正在读取文件夹…</div>`;
  } else if (picker.error) {
    listHtml = `<div class="picker-placeholder is-error">${icon('alert', 17)}<span>${esc(picker.error)}</span></div>`;
  } else if (data) {
    if (!data.entries.length) {
      listHtml = `<div class="picker-placeholder">${icon('folder', 18)}<span>这个文件夹里没有子文件夹，可以直接选择它。</span></div>`;
    } else {
      listHtml = data.entries.map((entry) => `<button class="picker-row" data-action="picker-enter" data-path="${esc(entry.path)}">${icon('folder', 16)}<span class="picker-name">${esc(entry.name)}</span>${icon('chevronRight', 14)}</button>`).join('');
      if (data.truncated) listHtml += '<div class="picker-placeholder small">子文件夹过多，仅显示前 500 个。可以直接输入更具体的路径。</div>';
    }
  }

  return `
    <div class="overlay" data-overlay="picker" role="presentation">
      <div class="modal picker-modal" role="dialog" aria-modal="true" aria-labelledby="picker-title">
        <header class="modal-head">
          <div><h2 id="picker-title">选择文件夹</h2><p class="modal-sub">浏览本机文件夹，选中后开始预览。</p></div>
          <button class="icon-btn sm" data-action="picker-close" aria-label="关闭">${icon('x', 16)}</button>
        </header>
        <div class="modal-body picker-body">
          <div class="picker-quick"><span class="picker-quick-label">位置</span><div class="picker-chips">${roots}${shortcuts}</div></div>
          <div class="picker-path-row">
            <input id="picker-input" class="input mono grow" data-input="picker-input" value="${esc(picker.input)}" placeholder="输入或粘贴绝对路径，回车前往" autocomplete="off" spellcheck="false" aria-label="文件夹路径">
            <button class="btn btn-ghost btn-sm" data-action="picker-go-input">${icon('arrowRight', 13)} 前往</button>
          </div>
          <div class="picker-current">
            <button class="icon-btn sm" data-action="picker-up" title="上一级" aria-label="上一级" ${!data || data.is_root || picker.loading ? 'disabled' : ''}>${icon('chevronLeft', 14)}</button>
            <span class="mono picker-path-text" title="${esc(data?.path || '')}">${esc(data?.path || '—')}</span>
          </div>
          <div class="picker-list" id="picker-list">${listHtml}</div>
        </div>
        <footer class="modal-foot">
          <span class="picker-hint">单击文件夹进入，当前路径即选中结果</span>
          <button class="btn btn-ghost" data-action="picker-close">取消</button>
          <button class="btn btn-primary" data-action="picker-choose" ${!data || picker.loading ? 'disabled' : ''}>${icon('check', 15)} 使用此文件夹</button>
        </footer>
      </div>
    </div>`;
}
