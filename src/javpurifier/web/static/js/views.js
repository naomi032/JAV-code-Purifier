// Pure view functions: every function takes the app state and returns HTML.
// No DOM listeners are attached here; main.js handles all delegated events.

import { icon } from './icons.js';
import { diffSegments, esc, fmtBytes, fmtTime, reasonLabel, truncateMiddle } from './util.js';

export const NAV = [
  { key: 'workbench', label: '整理', icon: 'layers' },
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

function themeButton(state) {
  const pref = state.themePref || 'auto';
  return `<button class="icon-btn" data-action="cycle-theme" title="切换主题（当前：${THEME_LABELS[pref]}）" aria-label="切换主题">${icon(THEME_ICONS[pref], 18)}</button>`;
}

function pageHead(state, eyebrow, title, subtitle, actions = '') {
  return `
    <header class="page-head reveal">
      <div class="page-head-copy">
        <div class="eyebrow">${eyebrow}</div>
        <h1>${title}</h1>
        <p class="lede">${subtitle}</p>
      </div>
      <div class="head-actions">${actions}${themeButton(state)}</div>
    </header>`;
}

function spinner(size = 16) {
  return `<span class="spinner" style="width:${size}px;height:${size}px" aria-hidden="true"></span>`;
}

function emptyState({ iconName = 'folder', title, text, actions = '' }) {
  return `
    <div class="empty-state">
      <div class="empty-icon">${icon(iconName, 26)}</div>
      <h3>${title}</h3>
      <p>${text}</p>
      ${actions ? `<div class="empty-actions">${actions}</div>` : ''}
    </div>`;
}

// ---------------------------------------------------------------------------
// Shell
// ---------------------------------------------------------------------------

export function renderShell(state) {
  const route = state.route || 'workbench';
  const navHtml = NAV.map((item) => {
    const active = item.key === route;
    return `<a class="nav-item ${active ? 'is-active' : ''}" href="#/${item.key}" ${active ? 'aria-current="page"' : ''}>${icon(item.icon, 18)}<span>${item.label}</span></a>`;
  }).join('');

  let viewHtml = '';
  if (route === 'workbench') viewHtml = renderWorkbench(state);
  else if (route === 'history') viewHtml = renderHistory(state);
  else if (route === 'rules') viewHtml = renderRules(state);
  else if (route === 'settings') viewHtml = renderSettings(state);

  return `
    <div class="shell">
      <aside class="sidebar">
        <a class="brand" href="#/workbench" aria-label="Code Purifier 首页">
          <span class="brand-mark">${icon('sparkles', 19)}</span>
          <span class="brand-copy">
            <strong>Code Purifier</strong>
            <small>媒体命名整理器</small>
          </span>
        </a>
        <nav class="side-nav" aria-label="主导航">${navHtml}</nav>
        <div class="side-foot">
          <div class="local-badge">
            <span class="pulse-dot" aria-hidden="true"></span>
            <div><strong>本地运行</strong><small>文件与数据不离开本机</small></div>
          </div>
          <span class="side-version">v${esc(state.boot?.version || '2.0.0')}</span>
        </div>
      </aside>
      <main class="main" id="main">
        ${state.loading ? '<div class="top-progress" aria-hidden="true"></div>' : ''}
        <div class="page page-${route}">${viewHtml}</div>
      </main>
    </div>
    ${renderModal(state)}
    ${renderPicker(state)}`;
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

function renderHero(state) {
  const demos = [
    ['hhd800.com@SSIS00123.chs.srt', 'SSIS-123.chs.srt', 'ok'],
    ['ABP-00001 中文字幕.mp4', 'ABP-001.mp4', 'ok'],
    ['SSIS00123.part2.mp4', 'SSIS-123.part2.mp4', 'ok'],
  ];
  const rows = demos
    .map(
      ([oldName, newName, kind]) => `
        <div class="demo-row">
          <span class="demo-old mono">${esc(oldName)}</span>
          <span class="demo-arrow">${icon('arrowRight', 13)}</span>
          <span class="demo-new mono">${esc(newName)}</span>
          <span class="demo-state ${kind}">${icon('check', 12)}</span>
        </div>`
    )
    .join('');

  return `
    <section class="hero reveal">
      <div class="hero-copy">
        <span class="hero-kicker">${icon('shieldCheck', 15)} 本地优先 · 不上传任何文件</span>
        <h2>让文件名回到<br><em>该有的秩序。</em></h2>
        <p class="hero-text">选一个文件夹，先看到规范后的名称。冲突会被提前拦住，确认后才会改动文件，每一步都能一键撤销。</p>
        <div class="hero-actions">
          <button class="btn btn-primary btn-lg" data-action="open-picker">${icon('folderPlus', 18)} 选择文件夹开始</button>
          <a class="btn btn-ghost btn-lg" href="#/rules">了解规则 ${icon('chevronRight', 15)}</a>
        </div>
        <ul class="hero-points">
          <li>${icon('check', 14)} 先预览，再确认</li>
          <li>${icon('check', 14)} 冲突与非法名称先拦住</li>
          <li>${icon('check', 14)} 重命名后可整批撤销</li>
        </ul>
      </div>
      <div class="hero-visual" aria-hidden="true">
        <div class="demo-window">
          <div class="demo-top">
            <span class="demo-dots"><i></i><i></i><i></i></span>
            <span class="demo-title">预览 · 3 项</span>
            <span class="demo-tag">未应用</span>
          </div>
          <div class="demo-list">${rows}</div>
          <div class="demo-foot">
            <div class="demo-chips"><span class="demo-chip">3 项可重命名</span><span class="demo-chip muted">0 冲突</span></div>
            <span class="demo-btn">应用重命名</span>
          </div>
        </div>
        <div class="hero-glow"></div>
      </div>
    </section>
    <section class="feature-grid reveal reveal-delay">
      <article class="feature-card">
        <span class="feature-num">01</span>
        <div class="feature-icon">${icon('search', 18)}</div>
        <h3>先预览，再动手</h3>
        <p>规则改动的每一行都实时呈现。原名称与新名称逐字对比，看得清楚才放心。</p>
      </article>
      <article class="feature-card">
        <span class="feature-num">02</span>
        <div class="feature-icon">${icon('shieldCheck', 18)}</div>
        <h3>冲突提前拦截</h3>
        <p>目标已存在、多个文件同名、系统保留名，统统在应用前标记出来，不会悄悄覆盖。</p>
      </article>
      <article class="feature-card">
        <span class="feature-num">03</span>
        <div class="feature-icon">${icon('undo', 18)}</div>
        <h3>每一步都可撤销</h3>
        <p>每批重命名都带着目录与时间写入本地历史，最近一批随时可以整批还原。</p>
      </article>
    </section>`;
}

function folderBar(state) {
  const folder = state.folder;
  return `
    <section class="folder-bar reveal">
      <div class="folder-ico">${icon('folder', 20)}</div>
      <div class="folder-meta">
        <span class="folder-eyebrow">当前文件夹</span>
        <span class="folder-path mono" title="${esc(folder)}">${esc(folder)}</span>
      </div>
      <div class="folder-actions">
        <button class="btn btn-ghost btn-sm" data-action="open-folder" title="在文件管理器中打开">${icon('external', 15)} 打开</button>
        <button class="btn btn-ghost btn-sm" data-action="refresh-preview" ${state.loading ? 'disabled' : ''}>${state.loading ? spinner(14) : icon('refresh', 15)} 重新扫描</button>
        <button class="btn btn-soft btn-sm" data-action="open-picker">更换</button>
      </div>
    </section>`;
}

function scopeRow(state) {
  const isFiles = state.scope === 'files';
  return `
    <div class="scope-row reveal">
      <div class="segmented" role="tablist" aria-label="整理对象">
        <button class="seg ${isFiles ? 'is-active' : ''}" data-action="set-scope" data-scope="files" role="tab" aria-selected="${isFiles}">${icon('file', 15)} 文件</button>
        <button class="seg ${!isFiles ? 'is-active' : ''}" data-action="set-scope" data-scope="folders" role="tab" aria-selected="${!isFiles}">${icon('folder', 15)} 文件夹</button>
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
        <span class="stat-label"><i class="dot dot-accent"></i>将重命名</span>
        <span class="stat-value">${counts.ok}</span>
        <span class="stat-note">已选择 ${included} 项</span>
      </div>
      <div class="stat ${issues ? 'stat-warn' : ''}">
        <span class="stat-label"><i class="dot ${issues ? 'dot-warn' : 'dot-muted'}"></i>需处理</span>
        <span class="stat-value">${issues}</span>
        <span class="stat-note">冲突 ${counts.conflict} · 无效 ${counts.invalid}</span>
      </div>
      <div class="stat">
        <span class="stat-label"><i class="dot dot-muted"></i>保持不变</span>
        <span class="stat-value">${counts.unchanged}</span>
        <span class="stat-note">名称已符合规则</span>
      </div>
    </section>`;
}

function rulesStrip(state) {
  const options = state.settings.options || {};
  const chips = OPTION_META.map((meta) => {
    const on = Boolean(options[meta.key]);
    return `<button class="rule-chip ${on ? 'is-on' : ''}" data-action="toggle-option" data-key="${meta.key}" aria-pressed="${on}" title="${esc(meta.desc)}">${icon(on ? 'check' : 'plus', 13)}<span>${meta.short}</span></button>`;
  }).join('');
  return `
    <section class="rules-strip reveal">
      <div class="rules-strip-head">
        <span class="mini-label">${icon('sliders', 14)} 内置规则</span>
        <a class="text-link" href="#/rules">自定义规则 ${icon('chevronRight', 13)}</a>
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
  if (row.status === 'invalid') return '<span class="chip chip-danger">名称无效</span>';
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
      : `<span class="check-placeholder" title="${row.status === 'unchanged' ? '无需修改' : '处理冲突后才能选择'}">${icon('minus', 14)}</span>`;

  const newCell = editing
    ? `<div class="edit-wrap">
         <input id="inline-edit-input" class="inline-input mono" data-input="inline-edit" value="${esc(state.editing.value)}" spellcheck="false" autocomplete="off" aria-label="新名称">
         <button class="icon-btn sm edit-ok" data-action="commit-edit" title="保存（Enter）" aria-label="保存">${icon('check', 15)}</button>
         <button class="icon-btn sm" data-action="cancel-edit" title="取消（Esc）" aria-label="取消">${icon('x', 15)}</button>
       </div>`
    : `<div class="name-row"><span class="name mono target-text">${newHtml}</span><button class="icon-btn sm edit-trigger" data-action="edit-row" data-id="${esc(row.id)}" title="手动修改名称" aria-label="编辑 ${esc(row.name)}">${icon('pencil', 14)}</button></div>
       <div class="new-meta">${rowMeta(row)}</div>`;

  const subLine =
    row.status === 'conflict' || row.status === 'invalid'
      ? `<span class="chip-sub ${row.status === 'invalid' ? 'is-danger' : ''}">${esc(reasonLabel(row.reason))}</span>`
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
      <div class="cell cell-arrow">${icon('arrowRight', 15)}</div>
      <div class="cell cell-new">${newCell}</div>
      <div class="cell cell-status">${statusChip(row)}${subLine}</div>
      <div class="cell cell-actions">
        ${row.overridden ? `<button class="icon-btn sm" data-action="reset-row" data-id="${esc(row.id)}" title="恢复推荐名称" aria-label="恢复推荐名称">${icon('undo', 14)}</button>` : ''}
        <button class="icon-btn sm" data-action="open-row-folder" data-id="${esc(row.id)}" title="打开所在文件夹" aria-label="打开所在文件夹">${icon('folder', 14)}</button>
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
  const someVisibleIncluded = visibleOk.some((row) => !state.excluded.has(row.id));

  const bodyHtml = rows.length
    ? rows.map((row) => renderRow(state, row)).join('')
    : `<div class="table-empty">
         <div class="empty-icon small">${icon(state.search ? 'search' : 'filter', 22)}</div>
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
            ${icon('search', 15)}
            <input id="search-input" type="search" data-input="search" value="${esc(state.search)}" placeholder="搜索名称…" autocomplete="off" spellcheck="false" aria-label="搜索名称">
            ${state.search ? `<button class="search-clear" data-action="clear-search" aria-label="清空搜索">${icon('x', 13)}</button>` : ''}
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
          <button class="btn btn-primary" data-action="apply" ${included === 0 || state.applying ? 'disabled' : ''}>${state.applying ? spinner(15) + ' 正在处理…' : icon('check', 16) + ` 应用重命名${included ? `（${included}）` : ''}`}</button>
        </div>
      </div>
    </section>`;
}

function renderWorkbench(state) {
  const actions = `<button class="btn btn-primary" data-action="open-picker">${icon('folderPlus', 16)} 选择文件夹</button>`;
  const head = pageHead(state, 'WORKBENCH', '整理文件', '把杂乱的文件名，变成统一的番号格式。', actions);

  if (!state.folder) {
    return `${head}${renderHero(state)}`;
  }

  if (!state.plan) {
    if (state.error) {
      return `${head}
        <section class="state-card reveal">
          ${emptyState({
            iconName: 'alert',
            title: '无法读取这个文件夹',
            text: esc(state.error),
            actions: `<button class="btn btn-primary" data-action="refresh-preview">${icon('refresh', 15)} 重新扫描</button><button class="btn btn-ghost" data-action="open-picker">选择其他文件夹</button>`,
          })}
        </section>`;
    }
    return `${head}
      <section class="skeleton-card reveal">
        <div class="skel-row"><span class="skel skel-sm"></span><span class="skel skel-lg"></span></div>
        <div class="skel-row"><span class="skel skel-md"></span><span class="skel skel-md"></span></div>
        <div class="skel-row"><span class="skel skel-lg"></span><span class="skel skel-sm"></span></div>
        <p class="skeleton-note">${spinner(14)} 正在扫描文件夹并生成预览…</p>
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
          actions: `<button class="btn btn-primary" data-action="open-picker">${icon('folderPlus', 15)} 换个文件夹</button><button class="btn btn-ghost" data-action="refresh-preview">${icon('refresh', 15)} 重新扫描</button>`,
        })}
      </section>`;
  }

  const banner = state.error
    ? `<div class="error-banner reveal">${icon('alert', 16)}<span>${esc(state.error)}</span><button class="icon-btn sm" data-action="dismiss-error" aria-label="关闭">${icon('x', 14)}</button></div>`
    : '';

  return `${head}${banner}${folderBar(state)}${scopeRow(state)}${statsCard(state)}${rulesStrip(state)}${tableCard(state)}`;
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
  const actions = `<button class="btn btn-soft btn-sm" data-action="refresh-history" ${state.historyLoading ? 'disabled' : ''}>${state.historyLoading ? spinner(14) : icon('refresh', 15)} 刷新</button>`;
  const head = pageHead(state, 'HISTORY', '历史记录', '每一次重命名都有据可查；最近一批随时可以整批撤销。', actions);

  if (state.history === null) {
    return `${head}<section class="state-card reveal"><div class="empty-state"><div class="empty-icon">${icon('history', 26)}</div><p>${spinner(14)} 正在读取历史…</p></div></section>`;
  }
  if (state.historyError) {
    return `${head}<section class="state-card reveal">${emptyState({
      iconName: 'alert',
      title: '历史记录读取失败',
      text: esc(state.historyError),
      actions: `<button class="btn btn-primary" data-action="refresh-history">${icon('refresh', 15)} 重试</button>`,
    })}</section>`;
  }
  if (!state.history.length) {
    return `${head}<section class="state-card reveal">${emptyState({
      iconName: 'history',
      title: '还没有重命名记录',
      text: '每次应用重命名后，这里会记录目录、时间与每一条改名结果。你可以随时撤销最近一批。',
      actions: `<a class="btn btn-primary" href="#/workbench">${icon('layers', 15)} 去整理文件</a>`,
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
            <span class="hist-arrow">${icon('arrowRight', 13)}</span>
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
              ${batch.can_undo ? `<button class="btn btn-soft btn-sm" data-action="ask-undo" data-batch="${batch.id}">${icon('undo', 15)} 撤销此批次</button>` : ''}
            </div>
          </header>
          <div class="history-folder">
            ${icon('folder', 14)}
            <span class="mono" title="${esc(batch.folder)}">${esc(batch.folder || '（未记录目录）')}</span>
          </div>
          ${batch.note ? `<div class="history-note">${icon('info', 14)} ${esc(batch.note)}</div>` : ''}
          <div class="history-counts">
            <span>${batch.total} 项重命名</span>
            ${batch.failed ? `<span class="count-bad">${batch.failed} 项失败</span>` : ''}
            ${reverted ? `<span class="count-muted">${reverted} 项已还原</span>` : ''}
            ${batch.status === 'archived' && !batch.can_undo ? '<span class="count-muted">仅存档，无法撤销</span>' : ''}
          </div>
          <details class="history-details" ${index === 0 || batch.can_undo ? 'open' : ''}>
            <summary>${icon('chevronDown', 14)} 查看 ${batch.entries.length} 条改名记录</summary>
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

const SAMPLE_RULES = [
  ['hhd800.com@SSIS00123.chs.srt', 'SSIS-123.chs.srt', '字幕保留语言标记'],
  ['ABP-00001 中文字幕.mp4', 'ABP-001.mp4', '番号统一格式'],
  ['SSIS00123.part2_001_002.mp4', 'SSIS-123.part2-cd1.mp4', '分集与 CD 标记'],
  ['T28-123 女优名.mp4', 'T28-123.mp4', '带数字的厂牌前缀'],
];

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
      <div class="always-on-item"><span class="always-icon">${icon('sparkles', 15)}</span><div><strong>番号标准化</strong><p>把 SSIS00123、abp-001 统一为 SSIS-123、ABP-001：字母大写、去掉多余前导零。</p></div></div>
      <div class="always-on-item"><span class="always-icon">${icon('layers', 15)}</span><div><strong>分集与 CD 标记</strong><p>partN 统一为 .partN，CD 统一为 -cdN；主视频文件只保留「番号 + 分集 + CD」。</p></div></div>
      <div class="always-on-item"><span class="always-icon">${icon('shield', 15)}</span><div><strong>附属文件保护</strong><p>字幕、图片等附属文件保留番号后的信息，例如 SSIS00123.chs.srt → SSIS-123.chs.srt。</p></div></div>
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
                <button class="icon-btn sm" data-action="rule-up" data-index="${index}" ${index === 0 ? 'disabled' : ''} title="上移" aria-label="上移">${icon('arrowUp', 14)}</button>
                <button class="icon-btn sm" data-action="rule-down" data-index="${index}" ${index === rules.length - 1 ? 'disabled' : ''} title="下移" aria-label="下移">${icon('arrowDown', 14)}</button>
                <button class="icon-btn sm danger-hover" data-action="rule-delete" data-index="${index}" title="删除" aria-label="删除">${icon('trash', 14)}</button>
              </div>
            </div>`;
        })
        .join('')
    : `<div class="empty-inline">${icon('info', 15)} 还没有自定义规则。添加一条前缀、后缀或替换规则试试。</div>`;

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
          <div class="panel-subhead">${icon('lock', 14)} 始终启用</div>
          ${alwaysOn}
        </section>
        <section class="panel reveal">
          <div class="panel-head"><div><h2>规则试算</h2><p>输入一个文件名，看看当前规则会把它变成什么。</p></div></div>
          <div class="tester-form">
            <input id="tester-input" class="input mono grow" data-input="tester-input" value="${esc(state.tester.input)}" placeholder="例如：hhd800.com@SSIS00123.chs.srt" autocomplete="off" spellcheck="false" aria-label="测试文件名">
            <button class="btn btn-primary btn-sm" data-action="run-tester" ${state.tester.loading ? 'disabled' : ''}>${state.tester.loading ? spinner(14) : icon('zap', 15)} 试算</button>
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
            ${SAMPLE_RULES.map(([from, to, why]) => `<div class="sample-row"><div class="sample-line"><span class="mono sample-old">${esc(from)}</span><span class="sample-arrow">${icon('arrowRight', 13)}</span><span class="mono sample-new">${esc(to)}</span></div><span class="sample-why">${why}</span></div>`).join('')}
          </div>
        </section>
      </div>
      <div class="rules-column">
        <section class="panel reveal">
          <div class="panel-head">
            <div><h2>自定义规则</h2><p>从上到下依次执行；前缀与后缀只添加一次，重复应用结果不变。</p></div>
            <button class="btn btn-ghost btn-sm" data-action="ask-reset-rules">${icon('refresh', 14)} 恢复默认</button>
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
            <button type="button" class="btn btn-primary" data-action="add-rule">${icon('plus', 16)} 添加规则</button>
          </form>
        </section>
        <section class="panel panel-tint reveal">
          <div class="panel-head"><div><h2>小提示</h2></div></div>
          <ul class="tips">
            <li>${icon('check', 14)} 规则只会保存在本机数据库，不会写入任何文件。</li>
            <li>${icon('check', 14)} 如果替换规则的「替换为」包含「查找内容」，重复应用可能继续变化，请留意结果。</li>
            <li>${icon('check', 14)} 手动改名只在当前这次整理中生效，不会改动规则。</li>
          </ul>
        </section>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

function renderSettings(state) {
  const head = pageHead(state, 'SETTINGS', '设置', '外观、本地数据与旧版本迁移。');
  const prefs = [
    { key: 'auto', label: '跟随系统', icon: 'monitor' },
    { key: 'light', label: '浅色', icon: 'sun' },
    { key: 'dark', label: '深色', icon: 'moon' },
  ];
  const themeOptions = prefs
    .map(
      (item) =>
        `<button class="theme-option ${state.themePref === item.key ? 'is-active' : ''}" data-action="set-theme" data-theme="${item.key}">${icon(item.icon, 17)}<span>${item.label}</span></button>`
    )
    .join('');

  const migrate = state.migrate;
  const migrateResult = migrate.result
    ? `<div class="migrate-result">
         ${migrate.result.already_imported
           ? `<div class="notice notice-muted">${icon('info', 15)} 该目录已经导入过，本次跳过以避免重复。</div>`
           : `<div class="notice notice-ok">${icon('checkCircle', 15)} 导入完成：新增 ${migrate.result.rules_imported} 条规则、${migrate.result.history_entries} 条历史（${migrate.result.batches_created} 个存档批次）。</div>
              ${migrate.result.options_imported ? '' : '<div class="notice notice-muted">选项设置未覆盖（已有设置）。</div>'}
              ${migrate.result.warnings.map((warning) => `<div class="notice notice-warn">${icon('alert', 15)} ${esc(warning)}</div>`).join('')}
              <p class="muted-text">旧版历史只作存档展示，不会被一键撤销；请在文件管理器中自行确认旧文件状态。</p>`}
       </div>`
    : '';

  return `${head}
    <div class="settings-grid">
      <section class="panel reveal">
        <div class="panel-head"><div><h2>外观</h2><p>选择界面主题，变化会立即生效并保存在当前浏览器。</p></div></div>
        <div class="theme-options">${themeOptions}</div>
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>数据与存储</h2><p>设置、自定义规则与历史记录全部保存在本机 SQLite 数据库中。</p></div></div>
        <div class="kv-list">
          <div class="kv"><span class="kv-label">数据目录</span><span class="kv-value mono" title="${esc(state.boot.data_dir)}">${esc(state.boot.data_dir)}</span></div>
          <div class="kv"><span class="kv-label">数据库</span><span class="kv-value mono" title="${esc(state.boot.db_path)}">${esc(state.boot.db_path)}</span></div>
          <div class="kv"><span class="kv-label">版本</span><span class="kv-value">${esc(state.boot.app)} v${esc(state.boot.version)}</span></div>
        </div>
        <div class="panel-actions">
          <button class="btn btn-soft btn-sm" data-action="open-data-dir">${icon('folder', 15)} 打开数据目录</button>
          <span class="muted-text">${icon('lock', 14)} 不联网、不上传、不收集遥测</span>
        </div>
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>从旧版迁移</h2><p>导入 v1 的 config.ini、state.json、custom_rules.json 与 history.json。</p></div></div>
        <p class="muted-text">选择旧版的工作目录（数据文件通常和旧脚本放在一起）。历史记录会作为存档保存在「历史」页，规则与开关会合并到当前设置。</p>
        <div class="migrate-form">
          <input id="migrate-input" class="input mono" data-input="migrate-input" value="${esc(migrate.path)}" placeholder="例如：D:\\tools\\JAV-code-Purifier" autocomplete="off" spellcheck="false" aria-label="旧版目录路径">
          <button class="btn btn-primary btn-sm" data-action="run-migrate" ${migrate.busy ? 'disabled' : ''}>${migrate.busy ? spinner(14) + ' 导入中…' : icon('cornerDownRight', 15) + ' 开始导入'}</button>
        </div>
        ${migrate.error ? `<div class="notice notice-danger">${icon('alert', 15)} ${esc(migrate.error)}</div>` : ''}
        ${migrateResult}
      </section>

      <section class="panel reveal">
        <div class="panel-head"><div><h2>关于</h2><p>本地优先的文件名整理工具，专注、安全、可撤销。</p></div></div>
        <div class="about">
          <span class="about-mark">${icon('sparkles', 22)}</span>
          <div><strong>JAV Code Purifier</strong><p>v${esc(state.boot.version)} · MIT License</p></div>
        </div>
        <p class="muted-text">所有处理都在你的电脑上完成。程序只在启动本地页面时使用 127.0.0.1，不访问外部网络，也不会删除或修改文件内容。</p>
        <div class="panel-actions">
          <a class="btn btn-ghost btn-sm" href="https://github.com/naomi032/JAV-code-Purifier" target="_blank" rel="noopener noreferrer">${icon('external', 14)} GitHub 仓库</a>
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
      <div class="confirm-lead"><span class="confirm-icon accent">${icon('zap', 20)}</span><div><p>即将重命名 <strong>${count}</strong> 个项目</p><span class="mono confirm-folder" title="${esc(folder)}">${esc(folder)}</span></div></div>
      <ul class="confirm-notes">
        <li>${icon('check', 14)} 只修改名称，不改动文件内容，也不会删除任何文件。</li>
        <li>${icon('check', 14)} 冲突与无效项已被排除，不会执行。</li>
        <li>${icon('check', 14)} 操作会写入本地历史，可以整批撤销。</li>
      </ul>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">先不执行</button>
      <button class="btn btn-primary" data-action="confirm-apply" ${state.applying || count === 0 ? 'disabled' : ''}>${state.applying ? spinner(15) + ' 正在处理…' : icon('check', 16) + ` 确认重命名（${count}）`}</button>`;
  } else if (modal.type === 'undo-confirm') {
    title = '撤销这次重命名？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('undo', 20)}</span><div><p>将把批次 <strong class="mono">#${modal.batchId}</strong> 的 ${modal.count} 个项目恢复为原名。</p><span class="muted-text">若原名称已被新文件占用，对应项目会被跳过并报告，不会覆盖。</span></div></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      <button class="btn btn-primary" data-action="confirm-undo" data-batch="${modal.batchId}" ${state.applying ? 'disabled' : ''}>${state.applying ? spinner(15) + ' 正在撤销…' : icon('undo', 16) + ' 确认撤销'}</button>`;
  } else if (modal.type === 'reset-rules') {
    title = '恢复默认规则？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('refresh', 20)}</span><div><p>内置开关将恢复默认开启，所有自定义规则会被清空。</p><span class="muted-text">文件本身不会受到影响，历史记录也不会被删除。</span></div></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      <button class="btn btn-primary" data-action="confirm-reset-rules">${icon('refresh', 16)} 恢复默认</button>`;
  } else if (modal.type === 'result') {
    const result = modal.result || {};
    const failed = result.failed || [];
    const skipped = result.skipped || [];
    const ok = result.renamed || 0;
    const hasProblem = failed.length > 0;
    title = hasProblem ? '重命名部分完成' : '重命名完成';
    body = `
      <div class="result-hero ${hasProblem ? 'has-problem' : ''}">
        <span class="result-icon">${icon(hasProblem ? 'alert' : 'checkCircle', 28)}</span>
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
      ${result.batch_id ? `<button class="btn btn-soft" data-action="undo-batch" data-batch="${result.batch_id}" ${state.applying ? 'disabled' : ''}>${icon('undo', 15)} 撤销本次重命名</button>` : ''}
      <button class="btn btn-primary" data-action="modal-cancel">完成</button>`;
  }

  return `
    <div class="overlay" data-overlay="modal" role="presentation">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <header class="modal-head">
          <h2 id="modal-title">${title}</h2>
          <button class="icon-btn" data-action="modal-cancel" aria-label="关闭">${icon('x', 18)}</button>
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
  const roots = (picker.roots || []).map((root) => `<button class="picker-chip" data-action="picker-go" data-path="${esc(root.path)}">${icon('drive', 14)} ${esc(root.label)}</button>`).join('');
  const shortcuts = (picker.shortcuts || []).map((item) => `<button class="picker-chip" data-action="picker-go" data-path="${esc(item.path)}">${icon('home', 14)} ${esc(item.label)}</button>`).join('');

  let listHtml = '';
  if (picker.loading) {
    listHtml = `<div class="picker-placeholder">${spinner(18)} 正在读取文件夹…</div>`;
  } else if (picker.error) {
    listHtml = `<div class="picker-placeholder is-error">${icon('alert', 18)}<span>${esc(picker.error)}</span></div>`;
  } else if (data) {
    if (!data.entries.length) {
      listHtml = `<div class="picker-placeholder">${icon('folder', 20)}<span>这个文件夹里没有子文件夹，可以直接选择它。</span></div>`;
    } else {
      listHtml = data.entries.map((entry) => `<button class="picker-row" data-action="picker-enter" data-path="${esc(entry.path)}">${icon('folder', 18)}<span class="picker-name">${esc(entry.name)}</span>${icon('chevronRight', 15)}</button>`).join('');
      if (data.truncated) listHtml += '<div class="picker-placeholder small">子文件夹过多，仅显示前 500 个。可以直接输入更具体的路径。</div>';
    }
  }

  return `
    <div class="overlay" data-overlay="picker" role="presentation">
      <div class="modal picker-modal" role="dialog" aria-modal="true" aria-labelledby="picker-title">
        <header class="modal-head">
          <div><h2 id="picker-title">选择文件夹</h2><p class="modal-sub">浏览本机文件夹，选中后开始预览。</p></div>
          <button class="icon-btn" data-action="picker-close" aria-label="关闭">${icon('x', 18)}</button>
        </header>
        <div class="modal-body picker-body">
          <div class="picker-quick"><span class="picker-quick-label">位置</span><div class="picker-chips">${roots}${shortcuts}</div></div>
          <div class="picker-path-row">
            <input id="picker-input" class="input mono grow" data-input="picker-input" value="${esc(picker.input)}" placeholder="输入或粘贴绝对路径，回车前往" autocomplete="off" spellcheck="false" aria-label="文件夹路径">
            <button class="btn btn-soft btn-sm" data-action="picker-go-input">${icon('arrowRight', 14)} 前往</button>
          </div>
          <div class="picker-current">
            <button class="icon-btn sm" data-action="picker-up" title="上一级" aria-label="上一级" ${!data || data.is_root || picker.loading ? 'disabled' : ''}>${icon('chevronLeft', 15)}</button>
            <span class="mono picker-path-text" title="${esc(data?.path || '')}">${esc(data?.path || '—')}</span>
          </div>
          <div class="picker-list" id="picker-list">${listHtml}</div>
        </div>
        <footer class="modal-foot">
          <span class="picker-hint">单击文件夹进入，当前路径即选中结果</span>
          <button class="btn btn-ghost" data-action="picker-close">取消</button>
          <button class="btn btn-primary" data-action="picker-choose" ${!data || picker.loading ? 'disabled' : ''}>${icon('check', 16)} 使用此文件夹</button>
        </footer>
      </div>
    </div>`;
}
