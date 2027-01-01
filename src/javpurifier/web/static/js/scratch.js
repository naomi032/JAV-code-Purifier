// Actor-based library filing view (render-only; events live in main.js).

import { icon } from './icons.js';
import { esc, fmtTime } from './util.js';

const STATUS_META = {
  ready: { label: '已识别', cls: 'ok' },
  needs_category: { label: '首次归类', cls: 'warn' },
  review: { label: '需确认', cls: 'warn' },
  unresolved: { label: '难以归类', cls: 'bad' },
};

function spinner(size = 14) {
  return `<span class="spinner" style="width:${size}px;height:${size}px" aria-hidden="true"></span>`;
}

function sstate(state) {
  return state.scratch || {};
}

function settingsOf(state) {
  const s = sstate(state);
  return s.scan?.settings || s.state?.settings || { nsfw_blur: true, hover_video: true };
}

function isBlurOn(state) {
  return Boolean(settingsOf(state).nsfw_blur);
}

function isRevealed(state, id) {
  const s = sstate(state);
  if (!isBlurOn(state)) return true;
  return Boolean(s.revealAll) || Boolean(s.revealed?.has?.(id));
}

function configDraft(state) {
  const s = sstate(state);
  const settings = s.state?.settings || s.scan?.settings || {};
  const draft = s.configDraft || {};
  return {
    library_root: draft.library_root ?? settings.library_root ?? '',
    inbox_path: draft.inbox_path ?? (settings.inbox_paths || [])[0] ?? '',
  };
}

function joinPath(root, ...parts) {
  const separator = String(root || '').includes('\\') ? '\\' : '/';
  return [String(root || '').replace(/[\\/]+$/, ''), ...parts.map((part) => String(part || '').replace(/^[\\/]+|[\\/]+$/g, ''))]
    .filter(Boolean)
    .join(separator);
}

function workDraft(state, item) {
  const s = sstate(state);
  const existing = s.drafts?.[item.id];
  return existing || { actor: item.actor || '', category: item.category || '', newCategory: '' };
}

function statusChip(status) {
  const meta = STATUS_META[status] || STATUS_META.unresolved;
  return `<span class="chip chip-${meta.cls}">${meta.label}</span>`;
}

function renderConfigPanel(state) {
  const s = sstate(state);
  const data = s.state;
  const settings = data?.settings || {};
  const configured = Boolean(data?.configured);
  const editing = !configured || Boolean(s.editingConfig);
  const draft = configDraft(state);
  if (!editing) {
    return `
      <section class="panel scratch-config-bar reveal">
        <div class="scratch-root">
          <span class="scratch-root-icon">${icon('layers', 17)}</span>
          <div><small>素材库根目录</small><strong class="mono" title="${esc(settings.library_root || '')}">${esc(settings.library_root || '—')}</strong></div>
        </div>
        <div class="scratch-root">
          <span class="scratch-root-icon">${icon('folderPlus', 17)}</span>
          <div><small>待归类目录</small><strong class="mono" title="${esc((settings.inbox_paths || []).join(' · '))}">${esc((settings.inbox_paths || []).join(' · ') || '—')}</strong></div>
        </div>
        <button class="btn btn-ghost btn-sm" data-action="scratch-edit-config">${icon('settings', 14)} 修改目录</button>
      </section>`;
  }
  return `
    <section class="panel scratch-config-panel reveal">
      <div class="panel-head">
        <h2>目录设置</h2>
        <span class="panel-note">${icon('shield', 14)} 先在暂存目录扫描，确认后才移动</span>
      </div>
      <div class="scratch-config-grid">
        <label class="scratch-field">
          <span>素材库根目录 <small>大类文件夹的父目录，例如 <span class="mono">L:\\115\\cloud\\verified</span></small></span>
          <div class="scratch-path-row">
            <input id="scratch-config-library" class="input mono" data-input="scratch-config-library" value="${esc(draft.library_root)}" placeholder="选择或粘贴素材库根目录" autocomplete="off" spellcheck="false">
            <button class="btn btn-ghost btn-sm" data-action="scratch-browse" data-field="library">${icon('folder', 14)} 浏览</button>
          </div>
        </label>
        <label class="scratch-field">
          <span>待归类目录 <small>MDCx 输出作品文件夹所在的目录；与素材库同卷</small></span>
          <div class="scratch-path-row">
            <input id="scratch-config-inbox" class="input mono" data-input="scratch-config-inbox" value="${esc(draft.inbox_path)}" placeholder="选择或粘贴待归类目录" autocomplete="off" spellcheck="false">
            <button class="btn btn-ghost btn-sm" data-action="scratch-browse" data-field="inbox">${icon('folderPlus', 14)} 浏览</button>
          </div>
        </label>
      </div>
      <div class="scratch-config-note">
        ${icon('info', 14)}
        <span>只扫描待归类目录中的直属作品文件夹，且文件夹内至少有一个顶层视频。移动时不改名、不删除、不覆盖；同卷文件夹会被整体移入「大类 / 演员 / 原作品文件夹」。</span>
      </div>
      <div class="scratch-config-actions">
        ${configured ? '<button class="btn btn-ghost" data-action="scratch-cancel-config">取消</button>' : ''}
        <button class="btn btn-primary" data-action="scratch-save-config" ${s.configBusy ? 'disabled' : ''}>${s.configBusy ? spinner(14) + ' 正在验证…' : icon('check', 15) + ' 保存并扫描'}</button>
      </div>
    </section>`;
}

function renderStats(scan) {
  const counts = scan.counts || {};
  const entries = [
    ['total', '待归类作品', scan.total || 0, ''],
    ['ready', '已识别', counts.ready || 0, 'ok'],
    ['needs_category', '首次归类', counts.needs_category || 0, 'warn'],
    ['review', '需确认', counts.review || 0, 'warn'],
    ['unresolved', '难以归类', counts.unresolved || 0, 'bad'],
  ];
  return `
    <section class="scratch-stats reveal" aria-label="归类统计">
      ${entries
        .map(
          ([key, label, value, tone]) => `
            <div class="scratch-stat ${tone ? `tone-${tone}` : ''}">
              <span class="stat-label">${label}</span>
              <strong>${value}</strong>
              <small>${key === 'total' ? (scan.truncated ? '结果过多，仅显示前 500 部' : '视频作品文件夹') : key === 'ready' ? '高置信度 + 已有大类' : key === 'needs_category' ? '演员未归类，请选择大类' : key === 'review' ? '名称有出入或候选并列' : '请手动指定演员或大类'}</small>
            </div>`
        )
        .join('')}
    </section>`;
}

function renderControls(state) {
  const s = sstate(state);
  const settings = settingsOf(state);
  const blurOn = Boolean(settings.nsfw_blur);
  const revealedCount = s.revealed?.size || 0;
  return `
    <section class="panel scratch-control-panel reveal">
      <div class="panel-head">
        <h2>预览与隐私</h2>
        <span class="panel-note">${icon('shieldCheck', 14)} 默认模糊，悬停不会自动揭晓</span>
      </div>
      <div class="scratch-control-row">
        <label class="switch-inline" title="工作时默认模糊海报与视频，点击单项的「显示」才会揭晓">
          <input type="checkbox" data-action="scratch-setting" data-key="nsfw_blur" ${blurOn ? 'checked' : ''}>
          <span class="switch-ui"></span><span>工作时模糊预览</span>
        </label>
        <label class="switch-inline" title="鼠标停在卡片上时，在已显示的前提下静音循环预览视频">
          <input type="checkbox" data-action="scratch-setting" data-key="hover_video" ${settings.hover_video ? 'checked' : ''}>
          <span class="switch-ui"></span><span>悬停播放动态预览</span>
        </label>
        <div class="scratch-control-actions">
          ${blurOn ? `<button class="btn btn-ghost btn-sm" data-action="scratch-reveal-all">${icon('eye', 14)} ${s.revealAll ? '恢复全部模糊' : '暂时显示全部'}</button>` : ''}
          ${revealedCount ? `<button class="btn btn-ghost btn-sm" data-action="scratch-hide-all">${icon('eyeOff', 14)} 重新模糊 ${revealedCount} 项</button>` : ''}
        </div>
      </div>
    </section>`;
}

function renderPoster(state, item) {
  const blurOn = isBlurOn(state);
  const revealed = isRevealed(state, item.id);
  const revealAll = Boolean(sstate(state).revealAll);
  const posterUrl = item.poster?.url || '';
  const img = posterUrl
    ? `<img src="${esc(posterUrl)}" alt="${esc(item.folder)} 的海报预览" loading="lazy">`
    : `<div class="scratch-poster-empty">${icon('image', 26)}<span>暂无海报</span></div>`;
  return `
    <div class="scratch-poster nsfw-shell ${revealed ? 'is-revealed' : 'is-blurred'}" data-action="scratch-image" data-id="${esc(item.id)}" title="点击查看海报">
      ${img}
      ${blurOn && !revealed ? `<button class="nsfw-cover" data-action="scratch-reveal" data-id="${esc(item.id)}">${icon('eyeOff', 18)}<span>内容已模糊<small>点击显示</small></span></button>` : ''}
      ${blurOn && revealed && !revealAll ? `<button class="nsfw-hide" data-action="scratch-hide" data-id="${esc(item.id)}">${icon('eyeOff', 13)} 隐藏</button>` : ''}
      <span class="scratch-status-badge">${statusChip(item.status)}</span>
      ${item.video ? `<button class="scratch-play-btn" data-action="scratch-player" data-id="${esc(item.id)}">${icon('play', 16)} 播放</button>` : ''}
    </div>`;
}

function renderWorkCard(state, item, index) {
  const s = sstate(state);
  const scan = s.scan || {};
  const settings = settingsOf(state);
  const draft = workDraft(state, item);
  const categories = scan.categories || s.state?.categories || [];
  const profiles = scan.profiles || s.state?.profiles || [];
  const selectedCategory = draft.category || '';
  const selectionExists = categories.some((value) => value === selectedCategory);
  const categoryOptions = `
    <option value="">选择大类…</option>
    ${categories.map((value) => `<option value="${esc(value)}" ${value === selectedCategory ? 'selected' : ''}>${esc(value)}</option>`).join('')}
    ${selectedCategory && !selectionExists ? `<option value="${esc(selectedCategory)}" selected>${esc(selectedCategory)}</option>` : ''}`;
  const candidateHtml = (item.candidates || [])
    .slice(0, 3)
    .map(
      (candidate) =>
        `<span class="scratch-candidate ${candidate.score >= 0.95 ? 'is-exact' : ''}" title="匹配到「${esc(candidate.matched || '')}」 · 分数 ${candidate.score}">${esc(candidate.name)}<small>${candidate.score >= 0.95 ? '精确' : '相近'}</small></span>`
    )
    .join('');
  const profile = profiles.find((entry) => entry.name === draft.actor);
  const knownHint = profile?.category
    ? `已有大类：${esc(profile.category)}`
    : item.status === 'unresolved'
      ? '没有可靠候选：请手动填写演员，或直接新建一个大类'
      : '首次归类会在此作品移动成功后记住该演员的大类';
  const counts = item.media || {};
  const filesSummary = `${(counts.videos || []).length} 视频 · ${(counts.images || []).length} 图片 · ${(counts.subtitles || []).length} 字幕`;
  const destination = joinPath(
    scan.settings?.library_root || s.state?.settings?.library_root || '',
    draft.newCategory || draft.category || '大类',
    draft.actor || '演员',
    item.folder
  );
  const revealed = isRevealed(state, item.id);
  const hoverBadgeText = !isBlurOn(state) || revealed ? '悬停片刻后播放' : '揭晓后可预览';
  return `
    <article class="scratch-card reveal" data-work-id="${esc(item.id)}" data-index="${index}">
      <div class="scratch-card-layout">
        ${renderPoster(state, item)}
        <div class="scratch-card-body">
          <div class="scratch-card-top">
            ${statusChip(item.status)}
            ${item.code ? `<span class="mini-badge badge-code">${esc(item.code)}</span>` : ''}
            ${item.ambiguous ? '<span class="mini-badge badge-warn">多个候选</span>' : ''}
            ${item.actor_context ? `<span class="mini-badge badge-context" title="作品位于演员目录下">${icon('users', 10)} ${esc(item.actor_context)}</span>` : ''}
          </div>
          <h3 class="scratch-title" title="${esc(item.folder)}">${esc(item.folder)}</h3>
          <div class="scratch-candidates"><span>演员线索</span>${candidateHtml || '<em>未找到已知演员</em>'}</div>
          <div class="scratch-fields">
            <label class="scratch-field">
              <span>演员</span>
              <input id="scratch-actor-${index}" class="input" list="scratch-actor-options" data-input="scratch-actor" data-work-id="${esc(item.id)}" value="${esc(draft.actor)}" placeholder="选择候选或手动填写" autocomplete="off" spellcheck="false">
            </label>
            <label class="scratch-field">
              <span>归入大类</span>
              <select id="scratch-category-${index}" class="input" data-action="scratch-category" data-work-id="${esc(item.id)}">${categoryOptions}</select>
            </label>
          </div>
          <label class="scratch-field scratch-new-category">
            <span>或为此作品新建大类 <small>填写后优先于上面的选择</small></span>
            <input id="scratch-newcat-${index}" class="input" data-input="scratch-category-new" data-work-id="${esc(item.id)}" value="${esc(draft.newCategory)}" placeholder="例如：妻之味、特别收藏…" autocomplete="off" spellcheck="false">
          </label>
          <p class="scratch-hint">${icon('info', 13)} ${knownHint}</p>
          <div class="scratch-card-actions">
            <button class="btn btn-ghost btn-sm" data-action="scratch-open-folder" data-path="${esc(item.source)}">${icon('folder', 14)} 打开</button>
            ${item.video ? `<button class="btn btn-soft btn-sm" data-action="scratch-player" data-id="${esc(item.id)}">${icon('play', 14)} 播放</button>` : ''}
            <button class="btn btn-primary btn-sm" data-action="scratch-organize" data-id="${esc(item.id)}">${icon('cornerDownRight', 14)} 归类…</button>
          </div>
        </div>
      </div>
      <div class="scratch-hover ${revealed ? 'is-revealed' : 'is-blurred'}" aria-hidden="true">
        ${item.video ? `<div class="scratch-hover-media"><video data-hover-video muted playsinline preload="none" poster="${esc(item.poster?.url || '')}" class="nsfw-media"></video><span class="scratch-hover-badge" data-hover-badge>${hoverBadgeText}</span><span class="scratch-hover-progress"><i data-hover-progress></i></span></div>` : ''}
        <div class="scratch-hover-copy">
          <strong>${esc(item.folder)}</strong>
          <span>${filesSummary}</span>
          <span class="mono" title="${esc(destination)}">${esc(destination)}</span>
        </div>
      </div>
    </article>`;
}

function renderMoves(state) {
  const s = sstate(state);
  const moves = s.scan?.moves || s.state?.moves || [];
  if (!moves.length) return '';
  const rows = moves
    .slice(0, 12)
    .map(
      (move) => `
        <div class="scratch-move ${move.can_undo ? '' : 'is-undone'}">
          <div class="scratch-move-main">
            <div class="scratch-move-head"><strong>${esc(move.actor)}</strong><span class="chip chip-muted">${esc(move.category)}</span>${move.can_undo ? '' : '<span class="mini-badge badge-info">已撤销</span>'}<small>${fmtTime(move.created_at)}</small></div>
            <div class="scratch-move-path mono" title="${esc(move.source)} → ${esc(move.destination)}">${esc(move.source)} <span>→</span> ${esc(move.destination)}</div>
          </div>
          ${move.can_undo ? `<button class="btn btn-ghost btn-sm" data-action="scratch-undo" data-move="${move.id}">${icon('undo', 14)} 撤销此条</button>` : ''}
        </div>`
    )
    .join('');
  return `
    <section class="panel scratch-moves reveal">
      <div class="panel-head"><h2>最近归类</h2><span class="panel-note">${icon('history', 14)} 每条移动可独立撤销</span></div>
      <div class="scratch-move-list">${rows}</div>
    </section>`;
}

function renderLexicon(state) {
  const s = sstate(state);
  const data = s.scan || s.state;
  if (!data) return '';
  const profiles = data.profiles || [];
  const categories = data.categories || [];
  const actors = data.actors || [];
  const form = s.aliasForm || { actor: '', alias: '', category: '' };
  const categoryForm = s.categoryForm || '';
  const profileRows = profiles.length
    ? profiles.slice(0, 80).map((profile) => `
        <div class="scratch-profile">
          <div class="scratch-profile-head"><strong>${esc(profile.name)}</strong>${profile.category ? `<span class="chip chip-muted">${esc(profile.category)}</span>` : '<span class="mini-badge">未分类</span>'}</div>
          <div class="scratch-profile-aliases">
            ${(profile.aliases || []).length
              ? (profile.aliases || []).map((alias) => `<button class="scratch-alias" data-action="scratch-remove-alias" data-actor="${esc(profile.name)}" data-alias="${esc(alias)}" title="移除别名 ${esc(alias)}">${esc(alias)} ${icon('x', 11)}</button>`).join('')
              : '<span class="muted-text">仅使用演员名匹配，可在左侧添加别名</span>'}
          </div>
        </div>`).join('')
    : '<div class="empty-inline">' + icon('info', 14) + ' 素材库里还没有识别到演员目录。添加别名或确认一次归类后会出现在这里。</div>';
  return `
    <details class="panel scratch-lexicon reveal">
      <summary>${icon('users', 16)} 演员词典与自定义大类 <span class="scratch-lexicon-count">${profiles.length} 位已记录演员 · ${categories.length} 个大类</span>${icon('chevronDown', 14)}</summary>
      <div class="scratch-lexicon-grid">
        <div>
          <h3>添加别名</h3>
          <div class="scratch-alias-form">
            <input id="scratch-alias-actor" class="input" list="scratch-actor-options" data-input="scratch-alias-actor" value="${esc(form.actor)}" placeholder="演员名称，例如 大槻响" autocomplete="off" spellcheck="false">
            <input id="scratch-alias-value" class="input" data-input="scratch-alias-value" value="${esc(form.alias)}" placeholder="别名，例如 大槻ひびき" autocomplete="off" spellcheck="false">
            <select id="scratch-alias-category" class="input" data-input="scratch-alias-category">
              <option value="">大类（可选）</option>
              ${categories.map((value) => `<option value="${esc(value)}" ${value === form.category ? 'selected' : ''}>${esc(value)}</option>`).join('')}
            </select>
            <button class="btn btn-primary btn-sm" data-action="scratch-add-alias">${icon('plus', 14)} 保存别名</button>
          </div>
          <p class="scratch-small-note">别名会被自动折叠空格、全半角、片假名 / 平假名与常见异体字后匹配；不需要重复添加这些自动变体。</p>
          <h3>已记录演员 <small>别名可点击移除</small></h3>
          <div class="scratch-profile-list">${profileRows}</div>
        </div>
        <div>
          <h3>新建大类</h3>
          <div class="scratch-alias-form scratch-category-form">
            <input id="scratch-category-name" class="input" data-input="scratch-category-name" value="${esc(categoryForm)}" placeholder="新的大类文件夹名" autocomplete="off" spellcheck="false">
            <button class="btn btn-ghost btn-sm" data-action="scratch-add-category">${icon('folderPlus', 14)} 添加大类</button>
          </div>
          <p class="scratch-small-note">大类列表会自动读取素材库根目录下的现有文件夹。只在确实需要时新建；也可以在作品卡片上直接填写新大类。</p>
          <h3>识别与移动规则</h3>
          <ul class="scratch-rules">
            <li>在完整文件夹名里寻找演员别名，不假设「番号 / 演员 / 标题」的先后顺序。</li>
            <li>先匹配素材库已有演员目录和已保存别名，再回退到内置别名与近似匹配。</li>
            <li>低置信度、多个候选或没有候选时不会自动移动，必须由你确认演员与大类。</li>
            <li>每次只移动一个完整作品文件夹，保留视频、海报、字幕等全部内容。</li>
          </ul>
        </div>
      </div>
    </details>`;
}

export function renderScratchPage(state) {
  const s = sstate(state);
  const data = s.state;
  const scan = s.scan;
  const settings = settingsOf(state);
  const actions = `
    <button class="btn btn-ghost" data-action="scratch-refresh" ${s.scanning ? 'disabled' : ''}>${s.scanning ? spinner(14) + ' 正在扫描…' : icon('refresh', 15) + ' 重新扫描'}</button>
    ${data?.configured && !s.editingConfig ? `<button class="btn btn-ghost" data-action="scratch-edit-config">${icon('settings', 15)} 目录设置</button>` : ''}`;
  const head = `
    <header class="page-head reveal">
      <div class="page-head-copy">
        <h1>演员归类</h1>
        <p class="lede">把 MDCx 生成的「番号 + 演员 + 标题」作品文件夹，按演员归入大类。先预览、再确认，逐条可撤销。</p>
      </div>
      <div class="head-actions">${actions}</div>
    </header>`;
  const errorBanner = s.error
    ? `<div class="error-banner reveal">${icon('alert', 15)}<span>${esc(s.error)}</span><button class="icon-btn sm" data-action="scratch-dismiss-error" aria-label="关闭">${icon('x', 13)}</button></div>`
    : '';
  const warnings = scan?.warnings || data?.warnings || [];
  const warningBanner = warnings.length
    ? `<div class="scratch-warning reveal">${icon('info', 15)}<div>${warnings.slice(0, 4).map((warning) => `<span>${esc(warning)}</span>`).join('')}</div></div>`
    : '';

  if (!data) {
    if (s.error) {
      return `${head}${errorBanner}
        <section class="state-card reveal">
          <div class="empty-state">
            <div class="empty-icon">${icon('alert', 22)}</div>
            <h3>无法读取演员归类设置</h3>
            <p>${esc(s.error)}</p>
            <button class="btn btn-primary" data-action="scratch-reload">${icon('refresh', 15)} 重试</button>
          </div>
        </section>`;
    }
    return `${head}${errorBanner}
      <section class="skeleton-card reveal">
        <div class="skel-row"><span class="skel skel-sm"></span><span class="skel skel-lg"></span></div>
        <div class="skel-row"><span class="skel skel-md"></span><span class="skel skel-md"></span></div>
        <p class="skeleton-note">${spinner(13)} 正在读取演员词典与归类设置…</p>
      </section>`;
  }

  if (!data.configured && !s.editingConfig) {
    return `${head}${errorBanner}${renderConfigPanel(state)}
      <section class="panel scratch-intro reveal">
        <div class="empty-state">
          <div class="empty-icon">${icon('users', 23)}</div>
          <h3>先设置素材库与待归类目录</h3>
          <p>素材库是已经按「大类 / 演员 / 作品」整理好的目录。待归类目录里放着 MDCx 刚生成的作品文件夹。设置后只会读取扫描，不会立刻移动任何内容。</p>
        </div>
      </section>`;
  }

  let content = renderConfigPanel(state) + errorBanner + warningBanner;
  if (data.configured) {
    if (!scan && s.scanning) {
      content += `
        <section class="skeleton-card reveal">
          <div class="skel-row"><span class="skel skel-lg"></span><span class="skel skel-sm"></span></div>
          <div class="skel-row"><span class="skel skel-md"></span><span class="skel skel-md"></span></div>
          <p class="skeleton-note">${spinner(13)} 正在读取作品文件夹、海报与演员线索…</p>
        </section>`;
    } else if (!scan) {
      content += `<section class="state-card reveal"><div class="empty-state"><div class="empty-icon">${icon('refresh', 22)}</div><h3>还没有扫描结果</h3><p>点击「重新扫描」读取待归类目录里的作品文件夹。</p><button class="btn btn-primary" data-action="scratch-refresh">${icon('refresh', 15)} 开始扫描</button></div></section>`;
    } else if (!(scan.items || []).length) {
      content += renderControls(state);
      content += `<section class="state-card reveal"><div class="empty-state"><div class="empty-icon">${icon('checkCircle', 22)}</div><h3>待归类目录里没有作品</h3><p>这里只识别包含顶层视频的直属文件夹。完成新的 MDCx 输出后，把它们放进待归类目录再重新扫描即可。</p></div></section>`;
    } else {
      content += renderStats(scan);
      content += renderControls(state);
      content += `<div class="scratch-grid">${(scan.items || []).map((item, index) => renderWorkCard(state, item, index)).join('')}</div>`;
    }
  }
  content += renderMoves(state);
  content += renderLexicon(state);
  content += `<datalist id="scratch-actor-options">${(scan?.actors || data.actors || []).map((actor) => `<option value="${esc(actor.name)}"></option>`).join('')}</datalist>`;
  return `${head}${content}`;
}

export function renderScratchModal(state) {
  const modal = state.modal;
  const s = sstate(state);
  if (!modal || !String(modal.type || '').startsWith('scratch-')) return '';
  let title = '';
  let body = '';
  let footer = '';
  let sizeClass = '';

  if (modal.type === 'scratch-confirm') {
    const item = s.scan?.items?.find((entry) => entry.id === modal.itemId);
    if (!item) return '';
    const categories = s.scan?.categories || s.state?.categories || [];
    const newCategory = !categories.includes(modal.category);
    const destination = joinPath(s.scan?.settings?.library_root || '', modal.category, modal.actor, item.folder);
    title = '确认归类这部作品';
    body = `
      <div class="confirm-lead"><span class="confirm-icon accent">${icon('cornerDownRight', 18)}</span><div><p>将移动 <strong>${esc(item.folder)}</strong></p><span class="muted-text">整个作品文件夹会原样移动，视频、海报与字幕等文件不会被改名或删除。</span></div></div>
      <div class="scratch-dest-preview"><span class="section-label">目标位置</span><code class="mono">${esc(destination)}</code></div>
      <ul class="confirm-notes">
        <li>${icon('check', 13)} 演员：<strong>${esc(modal.actor)}</strong> · 大类：<strong>${esc(modal.category)}</strong></li>
        ${newCategory ? `<li>${icon('folderPlus', 13)} 将为此作品新建大类文件夹「${esc(modal.category)}」。</li>` : `<li>${icon('folder', 13)} 目标大类已存在。</li>`}
        <li>${icon('info', 13)} 若演员首次归类，成功后会自动记住此大类，后续作品直接建议。</li>
        <li>${icon('shieldCheck', 13)} 目标已存在时不会覆盖；移动记录可单独撤销。</li>
      </ul>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">再想想</button>
      <button class="btn btn-primary" data-action="scratch-confirm-organize" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在移动…' : icon('check', 15) + ' 确认归类'}</button>`;
  } else if (modal.type === 'scratch-undo-confirm') {
    const move = (s.scan?.moves || s.state?.moves || []).find((entry) => entry.id === modal.moveId);
    if (!move) return '';
    title = '撤销这次归类？';
    body = `
      <div class="confirm-lead"><span class="confirm-icon warn">${icon('undo', 18)}</span><div><p>将把作品移回待归类目录。</p><span class="muted-text">若原位置已被占用，会保留当前状态并报告，不会覆盖。</span></div></div>
      <div class="scratch-dest-preview"><span class="section-label">作品</span><code class="mono">${esc(move.work_name)}</code><span class="section-label">从</span><code class="mono">${esc(move.destination)}</code><span class="section-label">移回</span><code class="mono">${esc(move.source)}</code></div>`;
    footer = `
      <button class="btn btn-ghost" data-action="modal-cancel">取消</button>
      <button class="btn btn-primary" data-action="scratch-confirm-undo" data-move="${move.id}" ${s.busy ? 'disabled' : ''}>${s.busy ? spinner(14) + ' 正在撤销…' : icon('undo', 15) + ' 确认撤销'}</button>`;
  } else if (modal.type === 'scratch-player' || modal.type === 'scratch-image') {
    const item = s.scan?.items?.find((entry) => entry.id === modal.itemId);
    if (!item) return '';
    const isPlayer = modal.type === 'scratch-player';
    const media = isPlayer ? item.video : item.poster;
    if (!media) return '';
    const blurOn = isBlurOn(state);
    const revealed = !blurOn || Boolean(s.revealAll) || Boolean(s.modalRevealed);
    title = isPlayer ? '播放预览' : '海报预览';
    sizeClass = isPlayer ? ' player-modal' : ' image-modal';
    body = `
      <div class="scratch-preview-head">
        <div><strong title="${esc(item.folder)}">${esc(item.folder)}</strong><span class="muted-text">${esc(item.actor ? `${item.actor} · ${item.category || '未分类'}` : '尚未确认演员')}</span></div>
        <span class="mono">${esc(media.name)}</span>
      </div>
      <div class="scratch-player-wrap nsfw-shell ${revealed ? 'is-revealed' : 'is-blurred'}">
        ${isPlayer
          ? `<video id="scratch-player-video" class="scratch-player-video" ${revealed ? `src="${esc(media.url)}"` : ''} poster="${esc(item.poster?.url || '')}" controls playsinline preload="metadata"></video>`
          : `<img class="scratch-player-image" src="${esc(media.url)}" alt="${esc(item.folder)} 的海报">`}
        ${blurOn && !revealed ? `<button class="nsfw-cover" data-action="scratch-reveal-modal">${icon('eyeOff', 22)}<span>内容已模糊<small>点击显示${isPlayer ? '并启用播放' : '海报'}</small></span></button>` : ''}
      </div>
      <p class="scratch-small-note">${icon('shield', 13)} 媒体内容只通过带签名、会过期的本机地址读取；不会上传或转码。</p>`;
    footer = `<button class="btn btn-primary" data-action="modal-cancel">关闭</button>`;
  }

  if (!body) return '';
  return `
    <div class="overlay" data-overlay="modal" role="presentation">
      <div class="modal scratch-modal${sizeClass}" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <header class="modal-head">
          <h2 id="modal-title">${title}</h2>
          <button class="icon-btn sm" data-action="modal-cancel" aria-label="关闭">${icon('x', 16)}</button>
        </header>
        <div class="modal-body">${body}</div>
        <footer class="modal-foot">${footer}</footer>
      </div>
    </div>`;
}
