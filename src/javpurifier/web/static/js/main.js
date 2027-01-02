// Application controller: state, actions, delegated events and boot.

import { api } from './api.js';
import { icon } from './icons.js';
import { esc } from './util.js';
import { includedRows, filteredRows, renderShell } from './views.js';

const app = document.getElementById('app');
const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');

const state = {
  boot: null,
  settings: { options: {}, rules: [], last_folder: '', scope: 'files', recursive: false },
  defaults: null,
  route: 'overview',
  folder: '',
  scope: 'files',
  recursive: false,
  plan: null,
  loading: false,
  error: null,
  overrides: {},
  excluded: new Set(),
  editing: null,
  search: '',
  filter: 'all',
  history: null,
  historyLoading: false,
  historyError: null,
  modal: null,
  applying: false,
  picker: null,
  scratch: {
    loaded: false,
    loading: false,
    scanning: false,
    state: null,
    scan: null,
    error: null,
    configDraft: { library_root: '', inbox_path: '' },
    editingConfig: false,
    configBusy: false,
    drafts: {},
    revealed: new Set(),
    revealAll: false,
    modalRevealed: false,
    busy: false,
    hoverId: null,
    aliasForm: { actor: '', alias: '', category: '' },
    categoryForm: '',
  },
  sync: {
    loaded: false,
    loading: false,
    state: null,
    error: null,
    form: {
      name: '',
      source_path: '',
      target_path: '',
      settle_seconds: 20,
      auto_sync: true,
      enabled: true,
    },
    settles: {},
    busy: false,
  },
  rulesForm: { kind: 'replace', find: '', replace: '' },
  tester: { input: 'hhd800.com@SSIS00123.chs.srt', result: null, loading: false },
  migrate: { path: '', busy: false, result: null, error: null },
  themePref: localStorage.getItem('purifier.theme') || 'auto',
  effectiveTheme: 'dark',
  focus: null,
  animating: true,
};

let previewSeq = 0;
let settingsQueue = Promise.resolve();
let scratchRevealTimer = null;
let scratchHoverTimer = null;
let scratchHoverToken = 0;
let scratchHoverRange = { start: 0, end: 0 };
const SCRATCH_HOVER_DELAY_MS = 420;
const SCRATCH_PREVIEW_SECONDS = 8;

function clearScratchRevealTimer() {
  if (scratchRevealTimer) {
    clearTimeout(scratchRevealTimer);
    scratchRevealTimer = null;
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function resolveTheme() {
  const prefersDark = mediaQuery.matches;
  state.effectiveTheme = state.themePref === 'auto' ? (prefersDark ? 'dark' : 'light') : state.themePref;
  document.documentElement.dataset.theme = state.effectiveTheme;
}

function syncDynamicDom() {
  const master = document.querySelector('.master-check');
  if (!master) return;
  const rows = filteredRows(state).filter((row) => row.status === 'ok');
  const included = rows.filter((row) => !state.excluded.has(row.id)).length;
  master.indeterminate = included > 0 && included < rows.length;
}

function render() {
  if (state.scratch?.hoverId || scratchHoverTimer) stopScratchHover();
  resolveTheme();
  app.classList.remove('boot');
  app.classList.toggle('is-initial', Boolean(state.animating));
  state.animating = false;

  // Keep focus in controls across background re-renders (job polling etc.).
  const activeElement = document.activeElement;
  const keepFocus = !state.focus && activeElement && activeElement.id &&
    (activeElement.tagName === 'INPUT' || activeElement.tagName === 'TEXTAREA' || activeElement.tagName === 'SELECT')
    ? {
        id: activeElement.id,
        start: typeof activeElement.selectionStart === 'number' ? activeElement.selectionStart : null,
        end: typeof activeElement.selectionEnd === 'number' ? activeElement.selectionEnd : null,
      }
    : null;

  const previousMain = document.querySelector('.main');
  const scrollTop = previousMain ? previousMain.scrollTop : 0;
  app.innerHTML = renderShell(state);
  const newMain = document.querySelector('.main');
  if (newMain) newMain.scrollTop = scrollTop;

  if (state.focus) {
    const spec = state.focus;
    state.focus = null;
    const element = document.querySelector(spec.selector);
    if (element) {
      element.focus({ preventScroll: true });
      if (spec.selectAll && element.select) element.select();
      else if (spec.caret !== undefined && element.setSelectionRange) {
        try {
          element.setSelectionRange(spec.caret, spec.caret);
        } catch {
          /* not a text input */
        }
      }
    }
  } else if (keepFocus) {
    const element = document.getElementById(keepFocus.id);
    if (element) {
      element.focus({ preventScroll: true });
      if (keepFocus.start !== null && element.setSelectionRange) {
        try {
          element.setSelectionRange(keepFocus.start, keepFocus.end ?? keepFocus.start);
        } catch {
          /* select or non-text control */
        }
      }
    }
  }
  syncDynamicDom();
}

function renderFatal(error) {
  resolveTheme();
  app.classList.remove('boot');
  app.innerHTML = `
    <div class="fatal">
      <div class="fatal-card">
        <img src="/assets/icon.png" alt="" width="56" height="56">
        <h1>无法启动界面</h1>
        <p>${esc(error?.message || '未知错误')}</p>
        <p class="muted-text">请确认终端中的 JAV Code Purifier 仍在运行，然后刷新页面。</p>
        <button class="btn btn-primary" data-action="reload-app">${icon('refresh', 15)} 重新加载</button>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Toasts
// ---------------------------------------------------------------------------

function toast(message, kind = 'info') {
  let host = document.getElementById('toast-host');
  if (!host) {
    host = document.createElement('div');
    host.id = 'toast-host';
    host.className = 'toast-host';
    host.setAttribute('role', 'status');
    host.setAttribute('aria-live', 'polite');
    document.body.appendChild(host);
  }
  const name = kind === 'ok' ? 'checkCircle' : kind === 'danger' || kind === 'warn' ? 'alert' : 'info';
  const element = document.createElement('div');
  element.className = `toast toast-${kind}`;
  element.innerHTML = `${icon(name, 15)}<span>${esc(message)}</span>`;
  host.appendChild(element);
  requestAnimationFrame(() => element.classList.add('is-visible'));
  setTimeout(() => {
    element.classList.remove('is-visible');
    setTimeout(() => element.remove(), 240);
  }, 4200);
}

function toastError(error) {
  toast(error?.message || '操作失败', 'danger');
}

// ---------------------------------------------------------------------------
// Settings & rename preview
// ---------------------------------------------------------------------------

async function patchSettings(patch) {
  const data = await api('/api/settings', { method: 'PATCH', body: patch });
  state.settings = data.settings;
  state.defaults = data.defaults;
  if (data.settings.scope) state.scope = data.settings.scope;
  state.recursive = Boolean(data.settings.recursive);
  return data.settings;
}

function enqueue(task) {
  settingsQueue = settingsQueue.then(task).catch((error) => {
    toastError(error);
    render();
  });
  return settingsQueue;
}

async function preview() {
  if (!state.folder) return;
  const seq = ++previewSeq;
  state.loading = true;
  state.error = null;
  render();
  try {
    const plan = await api('/api/preview', {
      method: 'POST',
      body: { folder: state.folder, scope: state.scope, recursive: state.recursive, overrides: state.overrides },
    });
    if (seq !== previewSeq) return;
    state.plan = plan;
    state.folder = plan.folder;
    state.scope = plan.scope;
    state.recursive = Boolean(plan.recursive);
    state.settings.last_folder = plan.folder;
    state.settings.scope = plan.scope;
    state.settings.recursive = state.recursive;
    const ids = new Set(plan.rows.map((row) => row.id));
    for (const key of Object.keys(state.overrides)) if (!ids.has(key)) delete state.overrides[key];
    for (const id of Array.from(state.excluded)) if (!ids.has(id)) state.excluded.delete(id);
    state.loading = false;
    render();
  } catch (error) {
    if (seq !== previewSeq) return;
    state.loading = false;
    if (state.plan) {
      render();
      toastError(error);
    } else {
      state.error = error.message;
      state.plan = null;
      render();
    }
  }
}

async function selectFolder(path) {
  state.folder = path;
  state.plan = null;
  state.overrides = {};
  state.excluded = new Set();
  state.editing = null;
  state.search = '';
  state.filter = 'all';
  state.error = null;
  state.picker = null;
  state.modal = null;
  if (state.route !== 'workbench') {
    state.route = 'workbench';
    location.hash = '#/workbench';
  }
  await preview();
}

function toggleRow(id, checked) {
  if (checked) state.excluded.delete(id);
  else state.excluded.add(id);
  render();
}

function toggleAllVisible(checked) {
  const visibleOk = filteredRows(state).filter((row) => row.status === 'ok');
  for (const row of visibleOk) {
    if (checked) state.excluded.delete(row.id);
    else state.excluded.add(row.id);
  }
  render();
}

function startEdit(id) {
  const row = state.plan?.rows.find((item) => item.id === id);
  if (!row) return;
  state.editing = { id, value: row.target };
  state.focus = { selector: '#inline-edit-input', selectAll: true };
  render();
}

function cancelEdit() {
  if (!state.editing) return;
  state.editing = null;
  render();
}

async function commitEdit() {
  if (!state.editing) return;
  const { id, value } = state.editing;
  const row = state.plan?.rows.find((item) => item.id === id);
  if (!row) {
    state.editing = null;
    render();
    return;
  }
  if (!value.trim()) {
    toast('名称不能为空', 'warn');
    return;
  }
  if (value === row.suggested) delete state.overrides[id];
  else state.overrides[id] = value;
  state.editing = null;
  await preview();
}

async function resetRow(id) {
  delete state.overrides[id];
  state.editing = null;
  await preview();
}

async function resetOverrides() {
  if (!Object.keys(state.overrides || {}).length) return;
  state.overrides = {};
  state.editing = null;
  await preview();
  toast('已清除全部手动修改，恢复推荐名称', 'ok');
}

// ---------------------------------------------------------------------------
// Apply / undo
// ---------------------------------------------------------------------------

function openApplyModal() {
  state.modal = { type: 'apply-confirm' };
  render();
}

async function confirmApply() {
  if (state.applying) return;
  const included = includedRows(state).map((row) => row.id);
  if (!included.length) return;
  state.applying = true;
  render();
  try {
    const data = await api('/api/apply', {
      method: 'POST',
      body: {
        folder: state.folder,
        scope: state.scope,
        recursive: state.recursive,
        included,
        overrides: state.overrides,
      },
    });
    state.applying = false;
    state.plan = data.plan;
    state.overrides = {};
    state.excluded = new Set();
    state.editing = null;
    state.search = '';
    state.filter = 'all';
    state.history = null;
    state.modal = { type: 'result', result: data.result };
    render();
  } catch (error) {
    state.applying = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

function askUndo(batchId) {
  const batch = (state.history || []).find((item) => item.id === Number(batchId));
  const count = batch ? batch.entries.filter((entry) => entry.state === 'applied').length : 0;
  state.modal = { type: 'undo-confirm', batchId: Number(batchId), count };
  render();
}

function askUndoEntry(batchId, entryId) {
  const batch = (state.history || []).find((item) => item.id === Number(batchId));
  const entry = batch?.entries.find((item) => item.id === Number(entryId));
  if (!batch || !entry || entry.state !== 'applied') {
    toast('这一条已经撤销或不存在', 'info');
    return;
  }
  state.modal = {
    type: 'undo-entry-confirm',
    batchId: batch.id,
    entryId: entry.id,
    source: entry.source_rel,
    target: entry.target_rel,
  };
  render();
}

function normalizeFolder(value) {
  return String(value || '').replace(/[\\/]+$/, '').replace(/\\/g, '/').toLowerCase();
}

async function doUndo(batchId, entryId = null) {
  if (state.applying) return;
  state.applying = true;
  render();
  try {
    const body = entryId === null ? {} : { entry_ids: [Number(entryId)] };
    const data = await api(`/api/history/${batchId}/undo`, { method: 'POST', body });
    state.applying = false;
    state.modal = null;
    if (data.history) state.history = data.history;
    const result = data.result;
    // An undo can be triggered from History (or by Ctrl+Z on any page). Keep
    // the cached preview in sync whenever the undone batch belongs to the
    // folder currently shown, so returning to Workbench never shows the
    // pre-undo names.
    if (data.plan && state.folder && normalizeFolder(data.plan.folder) === normalizeFolder(state.folder)) {
      state.plan = data.plan;
      state.scope = data.plan.scope;
      state.recursive = Boolean(data.plan.recursive);
      state.overrides = {};
      state.excluded = new Set();
      state.editing = null;
      render();
    } else if (state.route === 'workbench' && state.folder) {
      await preview();
    } else {
      render();
    }
    if (result.failed_count) toast(`已撤销 ${result.undone_count} 项，${result.failed_count} 项未完成，请查看历史详情`, 'warn');
    else if (entryId !== null) toast('这一条已恢复原名，批次内其他项目保持不变', 'ok');
    else toast(`已撤销 ${result.undone_count} 项，名称已恢复`, 'ok');
  } catch (error) {
    state.applying = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

async function undoLatest() {
  try {
    const data = await api('/api/history');
    state.history = data.batches;
    const latest = data.batches.find((batch) => batch.can_undo);
    if (!latest) {
      toast('没有可以撤销的重命名批次', 'info');
      return;
    }
    await doUndo(latest.id);
  } catch (error) {
    toastError(error);
  }
}

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------

async function loadHistory(silent = false) {
  if (!silent) {
    state.historyLoading = true;
    state.historyError = null;
    if (state.route === 'history') render();
  }
  try {
    const data = await api('/api/history');
    state.history = data.batches;
  } catch (error) {
    state.historyError = error.message;
  } finally {
    state.historyLoading = false;
    if (state.route === 'history' || state.route === 'overview') render();
  }
}

// ---------------------------------------------------------------------------
// Actor filing (scratch)
// ---------------------------------------------------------------------------

function scratchSettings() {
  return state.scratch.scan?.settings || state.scratch.state?.settings || { nsfw_blur: true, hover_video: true };
}

function scratchItemRevealed(id) {
  if (!scratchSettings().nsfw_blur) return true;
  return Boolean(state.scratch.revealAll) || state.scratch.revealed.has(id);
}

function cleanScratchDrafts() {
  const items = state.scratch.scan?.items || [];
  const ids = new Set(items.map((item) => item.id));
  for (const key of Object.keys(state.scratch.drafts)) {
    if (!ids.has(key)) delete state.scratch.drafts[key];
  }
  for (const id of Array.from(state.scratch.revealed)) {
    if (!ids.has(id)) state.scratch.revealed.delete(id);
  }
}

async function loadScratch() {
  const s = state.scratch;
  if (s.loading) return;
  s.loading = true;
  s.error = null;
  if (state.route === 'scratch') render();
  try {
    const data = await api('/api/scratch/state');
    s.state = data;
    s.loaded = true;
    s.loading = false;
    s.configDraft = {
      library_root: data.settings?.library_root || '',
      inbox_path: (data.settings?.inbox_paths || [])[0] || '',
    };
    if (state.route === 'scratch') render();
    if (data.configured) await scanScratch();
  } catch (error) {
    s.loading = false;
    s.loaded = false;
    s.error = error.message;
    if (state.route === 'scratch') render();
  }
}

async function scanScratch() {
  const s = state.scratch;
  if (s.scanning || !s.state?.configured) return;
  s.scanning = true;
  s.error = null;
  if (state.route === 'scratch') render();
  try {
    const data = await api('/api/scratch/scan', { method: 'POST', body: {} });
    s.scan = data;
    s.scanning = false;
    s.state = {
      ...(s.state || {}),
      configured: true,
      settings: data.settings,
      categories: data.categories,
      actors: data.actors,
      profiles: data.profiles,
      moves: data.moves,
      warnings: data.warnings,
    };
    s.configDraft = {
      library_root: data.settings?.library_root || '',
      inbox_path: (data.settings?.inbox_paths || [])[0] || '',
    };
    cleanScratchDrafts();
    if (state.route === 'scratch') render();
  } catch (error) {
    s.scanning = false;
    s.error = error.message;
    if (state.route === 'scratch') render();
  }
}

async function saveScratchConfig() {
  const s = state.scratch;
  if (s.configBusy) return;
  const library = (s.configDraft?.library_root || '').trim();
  const inbox = (s.configDraft?.inbox_path || '').trim();
  if (!library || !inbox) {
    toast('请填写素材库根目录和待归类目录', 'warn');
    return;
  }
  s.configBusy = true;
  s.error = null;
  render();
  try {
    const data = await api('/api/scratch/config', {
      method: 'POST',
      body: { library_root: library, inbox_paths: [inbox] },
    });
    s.configBusy = false;
    s.state = data;
    s.scan = null;
    s.editingConfig = false;
    s.drafts = {};
    s.revealed = new Set();
    s.revealAll = false;
    clearScratchRevealTimer();
    s.configDraft = {
      library_root: data.settings?.library_root || '',
      inbox_path: (data.settings?.inbox_paths || [])[0] || '',
    };
    render();
    toast('目录已保存，正在扫描待归类作品', 'ok');
    await scanScratch();
  } catch (error) {
    s.configBusy = false;
    s.error = error.message;
    render();
    toastError(error);
  }
}

async function saveScratchSetting(key, value) {
  try {
    const data = await api('/api/scratch/settings', { method: 'POST', body: { [key]: value } });
    state.scratch.state = data;
    if (state.scratch.scan) {
      state.scratch.scan = {
        ...state.scratch.scan,
        settings: data.settings,
        categories: data.categories,
        actors: data.actors,
        profiles: data.profiles,
        moves: data.moves,
      };
    }
    if (key === 'nsfw_blur' && value) {
      clearScratchRevealTimer();
      state.scratch.revealed = new Set();
      state.scratch.revealAll = false;
      state.scratch.modalRevealed = false;
    }
    render();
  } catch (error) {
    render();
    toastError(error);
  }
}

function toggleScratchRevealAll() {
  clearScratchRevealTimer();
  state.scratch.revealAll = !state.scratch.revealAll;
  if (state.scratch.revealAll) {
    // "Temporarily show all" is intentionally short-lived so a paused moment
    // does not leave the whole workspace unblurred for the rest of the day.
    scratchRevealTimer = setTimeout(() => {
      state.scratch.revealAll = false;
      scratchRevealTimer = null;
      if (state.route === 'scratch') render();
    }, 90000);
  }
  render();
}

function hideAllScratchReveal() {
  clearScratchRevealTimer();
  state.scratch.revealed = new Set();
  state.scratch.revealAll = false;
  state.scratch.modalRevealed = false;
  render();
}

function scratchActorCategory(actorName) {
  const needle = String(actorName || '').trim().toLowerCase();
  if (!needle) return '';
  const profiles = state.scratch.scan?.profiles || state.scratch.state?.profiles || [];
  const profile = profiles.find(
    (entry) =>
      String(entry.name || '').trim().toLowerCase() === needle ||
      (entry.aliases || []).some((alias) => String(alias).trim().toLowerCase() === needle)
  );
  return profile?.category || '';
}

function openScratchOrganize(id) {
  const s = state.scratch;
  const item = s.scan?.items?.find((entry) => entry.id === id);
  if (!item) return;
  const draft = s.drafts[id] || { actor: item.actor || '', category: item.category || '', newCategory: '' };
  const actor = String(draft.actor || '').trim();
  const newCategory = String(draft.newCategory || '').trim();
  const category = newCategory || String(draft.category || '').trim();
  if (!actor) {
    toast('请先填写演员名称', 'warn');
    return;
  }
  if (!category) {
    toast('请选择一个大类，或直接填写新大类', 'warn');
    return;
  }
  s.drafts[id] = { ...draft, actor, newCategory };
  s.modalRevealed = false;
  state.modal = { type: 'scratch-confirm', itemId: id, actor, category };
  render();
}

async function confirmScratchOrganize() {
  const s = state.scratch;
  const modal = state.modal;
  if (s.busy || !modal || modal.type !== 'scratch-confirm') return;
  const item = s.scan?.items?.find((entry) => entry.id === modal.itemId);
  if (!item) return;
  s.busy = true;
  render();
  try {
    const data = await api('/api/scratch/organize', {
      method: 'POST',
      body: { source: item.source, actor: modal.actor, category: modal.category },
    });
    s.busy = false;
    s.state = data.state;
    s.scan = null;
    state.modal = null;
    delete s.drafts[item.id];
    s.revealed.delete(item.id);
    render();
    toast(`已归入「${modal.category} / ${modal.actor}」，可随时单独撤销`, 'ok');
    await scanScratch();
  } catch (error) {
    s.busy = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

async function confirmScratchUndo(moveId) {
  const s = state.scratch;
  if (s.busy) return;
  s.busy = true;
  render();
  try {
    const data = await api(`/api/scratch/moves/${Number(moveId)}/undo`, { method: 'POST', body: {} });
    s.busy = false;
    s.state = data.state;
    s.scan = null;
    state.modal = null;
    render();
    toast('这次归类已撤销，作品已回到待归类目录', 'ok');
    await scanScratch();
  } catch (error) {
    s.busy = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

function openScratchPlayer(id) {
  stopScratchHover();
  state.scratch.modalRevealed = false;
  state.modal = { type: 'scratch-player', itemId: id };
  render();
}

function openScratchImage(id) {
  stopScratchHover();
  state.scratch.modalRevealed = false;
  state.modal = { type: 'scratch-image', itemId: id };
  render();
}

async function addScratchAlias() {
  const s = state.scratch;
  const form = s.aliasForm;
  if (!String(form.actor || '').trim() || !String(form.alias || '').trim()) {
    toast('请填写演员名称和别名', 'warn');
    return;
  }
  try {
    const data = await api('/api/scratch/aliases', {
      method: 'POST',
      body: {
        actor: form.actor.trim(),
        alias: form.alias.trim(),
        category: form.category || undefined,
      },
    });
    s.state = data.state;
    s.aliasForm = { actor: form.actor, alias: '', category: form.category };
    s.scan = null;
    render();
    toast('别名已保存，正在用新词典重新识别', 'ok');
    await scanScratch();
  } catch (error) {
    toastError(error);
  }
}

async function removeScratchAlias(actor, alias) {
  try {
    const data = await api('/api/scratch/aliases/remove', {
      method: 'POST',
      body: { actor, alias },
    });
    state.scratch.state = data.state;
    state.scratch.scan = null;
    render();
    toast('别名已移除', 'ok');
    await scanScratch();
  } catch (error) {
    toastError(error);
  }
}

async function addScratchCategory() {
  const s = state.scratch;
  const name = String(s.categoryForm || '').trim();
  if (!name) {
    toast('请填写新大类名称', 'warn');
    return;
  }
  try {
    const data = await api('/api/scratch/categories', { method: 'POST', body: { name } });
    s.state = data.state;
    s.categoryForm = '';
    s.scan = null;
    render();
    toast(`大类「${name}」已添加`, 'ok');
    await scanScratch();
  } catch (error) {
    toastError(error);
  }
}

function clearScratchHoverTimer() {
  if (scratchHoverTimer) {
    clearTimeout(scratchHoverTimer);
    scratchHoverTimer = null;
  }
}

function scratchTextHash(value) {
  let hash = 2166136261;
  const text = String(value || '');
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function scratchPreviewRange(duration, id, videoName) {
  const safeDuration = Number.isFinite(duration) && duration > 0 ? duration : SCRATCH_PREVIEW_SECONDS;
  const segment = Math.min(SCRATCH_PREVIEW_SECONDS, Math.max(2, safeDuration));
  if (!Number.isFinite(duration) || safeDuration <= segment + 2) {
    return { start: 0, end: Number.isFinite(duration) && duration > 0 ? duration : segment };
  }
  // Pornhub-style hover preview: start somewhere in the interesting middle
  // of the clip instead of always showing the first frame, and loop a short
  // mute segment.  The start position is deterministic per work/video so the
  // same card does not jump to a different part on every hover.
  const spread = (scratchTextHash(`${id}|${videoName}`) % 2800) / 10000;
  const startAt = Math.min(safeDuration * (0.22 + spread), Math.max(0, safeDuration - segment - 0.25));
  return { start: Math.max(0, startAt), end: Math.min(safeDuration, startAt + segment) };
}

function setScratchHoverProgress(card, fraction) {
  const bar = card.querySelector('[data-hover-progress]');
  if (bar instanceof HTMLElement) {
    bar.style.transform = `scaleX(${Math.max(0, Math.min(1, fraction))})`;
  }
}

function startScratchHoverPreview(card) {
  const hover = card.querySelector('.scratch-hover');
  const video = card.querySelector('video[data-hover-video]');
  const badge = card.querySelector('[data-hover-badge]');
  if (!(hover instanceof HTMLElement) || !(video instanceof HTMLVideoElement)) return;
  const id = card.dataset.workId;
  const item = state.scratch.scan?.items?.find((entry) => entry.id === id);
  if (!item?.video?.url || !id) return;

  hover.classList.remove('is-playing', 'is-error');
  hover.classList.add('is-loading');
  if (badge) badge.textContent = '正在准备预览…';
  setScratchHoverProgress(card, 0);

  const beginPlayback = () => {
    if (!video.isConnected || state.scratch.hoverId !== id) return;
    const range = scratchPreviewRange(Number(video.duration), id, item.video.name);
    scratchHoverRange = range;
    try {
      if (range.start > 0) video.currentTime = range.start;
    } catch {
      /* metadata is complete here; a browser may still refuse a seek */
    }
    video.play().catch(() => {
      if (video.isConnected) {
        hover.classList.remove('is-loading');
        hover.classList.add('is-error');
        if (badge) badge.textContent = '点击播放查看完整视频';
      }
    });
  };

  video.onloadedmetadata = beginPlayback;
  video.onplaying = () => {
    if (!video.isConnected) return;
    hover.classList.remove('is-loading', 'is-error');
    hover.classList.add('is-playing');
    if (badge) badge.textContent = '静音循环预览';
  };
  video.onerror = () => {
    if (!video.isConnected) return;
    hover.classList.remove('is-loading', 'is-playing');
    hover.classList.add('is-error');
    if (badge) badge.textContent = '此视频无法在网页内预览';
  };
  video.ontimeupdate = () => {
    if (!video.isConnected) return;
    const { start, end } = scratchHoverRange;
    if (!(end > start)) return;
    let current = video.currentTime;
    if (Number.isFinite(end) && current >= end - 0.06) {
      try {
        video.currentTime = start;
      } catch {
        /* ignore seek races while the decoder is loading */
      }
      current = start;
    }
    setScratchHoverProgress(card, (current - start) / (end - start));
  };
  video.onended = () => {
    if (!video.isConnected) return;
    try {
      video.currentTime = scratchHoverRange.start;
    } catch {
      /* ignore */
    }
    video.play().catch(() => {});
  };

  video.muted = true;
  video.preload = 'auto';
  video.src = item.video.url;
  video.load();
}

function stopScratchHover() {
  clearScratchHoverTimer();
  scratchHoverToken += 1;
  for (const video of document.querySelectorAll('video[data-hover-video]')) {
    video.onloadedmetadata = null;
    video.onplaying = null;
    video.onerror = null;
    video.ontimeupdate = null;
    video.onended = null;
    video.pause();
    video.removeAttribute('src');
    try {
      video.load();
    } catch {
      /* element may already be detached after a re-render */
    }
  }
  for (const hover of document.querySelectorAll('.scratch-hover.is-loading, .scratch-hover.is-playing, .scratch-hover.is-error')) {
    hover.classList.remove('is-loading', 'is-playing', 'is-error');
  }
  for (const bar of document.querySelectorAll('[data-hover-progress]')) {
    if (bar instanceof HTMLElement) bar.style.transform = 'scaleX(0)';
  }
  for (const card of document.querySelectorAll('.scratch-card')) {
    const badge = card.querySelector('[data-hover-badge]');
    if (badge) {
      badge.textContent = scratchItemRevealed(card.dataset.workId) ? '悬停片刻后播放' : '揭晓后可预览';
    }
  }
  scratchHoverRange = { start: 0, end: 0 };
  state.scratch.hoverId = null;
}

function handlePointerOver(event) {
  const target = event.target;
  if (!(target instanceof Element) || state.modal) return;
  const poster = target.closest('.scratch-poster');
  if (!poster) return;
  const card = poster.closest('.scratch-card');
  if (!card) return;
  const id = card.dataset.workId;
  if (!id || state.scratch.hoverId === id) return;
  stopScratchHover();
  state.scratch.hoverId = id;
  if (!scratchSettings().hover_video || !scratchItemRevealed(id)) return;
  const item = state.scratch.scan?.items?.find((entry) => entry.id === id);
  if (!item?.video?.url || !card.querySelector('video[data-hover-video]')) return;
  const token = scratchHoverToken;
  scratchHoverTimer = setTimeout(() => {
    scratchHoverTimer = null;
    if (token !== scratchHoverToken || state.modal || state.scratch.hoverId !== id) return;
    if (!card.isConnected) return;
    startScratchHoverPreview(card);
  }, SCRATCH_HOVER_DELAY_MS);
}

function handlePointerOut(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;
  const surface = target.closest('.scratch-poster, .scratch-hover');
  if (!surface) return;
  const card = surface.closest('.scratch-card');
  if (!card) return;
  // The enlarged preview overlaps the card body.  Moving from the thumbnail
  // into that preview is still the same hover interaction (and makes the
  // preview feel like a Pornhub-style inline player rather than a tooltip that
  // vanishes as soon as the pointer leaves the thumbnail).
  if (event.relatedTarget instanceof Element) {
    const nextSurface = event.relatedTarget.closest('.scratch-poster, .scratch-hover');
    if (nextSurface && nextSurface.closest('.scratch-card') === card) return;
  }
  stopScratchHover();
}

// ---------------------------------------------------------------------------
// MDCx → .strm sync
// ---------------------------------------------------------------------------

async function loadSync() {
  const s = state.sync;
  if (s.loading) return;
  s.loading = true;
  s.error = null;
  if (state.route === 'sync') render();
  try {
    const data = await api('/api/sync/state');
    s.state = data;
    s.loaded = true;
    s.loading = false;
    if (!s.form.settle_seconds && data.defaults?.settle_seconds) {
      s.form.settle_seconds = data.defaults.settle_seconds;
    }
    if (state.route === 'sync') render();
  } catch (error) {
    s.loading = false;
    s.error = error.message;
    if (state.route === 'sync') render();
  }
}

async function addSyncMapping() {
  const s = state.sync;
  if (s.busy) return;
  const form = s.form;
  if (!String(form.source_path || '').trim() || !String(form.target_path || '').trim()) {
    toast('请填写源目录和目标 .strm 目录', 'warn');
    return;
  }
  const settle = Number(form.settle_seconds);
  if (!Number.isInteger(settle) || settle < 1 || settle > 3600) {
    toast('稳定等待时间必须是 1–3600 的整数秒', 'warn');
    return;
  }
  s.busy = true;
  render();
  try {
    const data = await api('/api/sync/mappings', {
      method: 'POST',
      body: {
        name: String(form.name || '').trim(),
        source_path: String(form.source_path).trim(),
        target_path: String(form.target_path).trim(),
        settle_seconds: settle,
        auto_sync: Boolean(form.auto_sync),
        enabled: Boolean(form.enabled),
      },
    });
    s.busy = false;
    s.state = data.state;
    s.form = {
      name: '',
      source_path: '',
      target_path: '',
      settle_seconds: settle,
      auto_sync: true,
      enabled: true,
    };
    render();
    toast('映射已添加；请先「预览并同步」一次建立基线', 'ok');
  } catch (error) {
    s.busy = false;
    render();
    toastError(error);
  }
}

async function updateSyncMapping(id, patch, successMessage = '') {
  const s = state.sync;
  try {
    const data = await api(`/api/sync/mappings/${Number(id)}`, { method: 'PATCH', body: patch });
    s.state = data.state;
    render();
    if (successMessage) toast(successMessage, 'ok');
  } catch (error) {
    render();
    toastError(error);
  }
}

async function saveSyncSettle(id) {
  const mapping = (state.sync.state?.mappings || []).find((item) => item.id === Number(id));
  const value = Number(state.sync.settles?.[id] ?? mapping?.settle_seconds);
  if (!Number.isInteger(value) || value < 1 || value > 3600) {
    toast('稳定等待时间必须是 1–3600 的整数秒', 'warn');
    return;
  }
  try {
    const data = await api(`/api/sync/mappings/${Number(id)}`, {
      method: 'PATCH',
      body: { settle_seconds: value },
    });
    state.sync.state = data.state;
    delete state.sync.settles[id];
    render();
    toast('稳定等待时间已更新', 'ok');
  } catch (error) {
    toastError(error);
  }
}

async function previewSyncMapping(id) {
  const s = state.sync;
  if (s.busy) return;
  s.busy = true;
  render();
  try {
    const data = await api(`/api/sync/mappings/${Number(id)}/plan`, { method: 'POST', body: {} });
    s.busy = false;
    s.state = data.state;
    state.modal = { type: 'sync-plan', mappingId: Number(id), plan: data.plan };
    render();
  } catch (error) {
    s.busy = false;
    render();
    toastError(error);
  }
}

async function confirmSyncRun(id, forceEmpty = false) {
  const s = state.sync;
  if (s.busy) return;
  s.busy = true;
  render();
  try {
    const data = await api(`/api/sync/mappings/${Number(id)}/run`, {
      method: 'POST',
      body: { confirm_empty_source: Boolean(forceEmpty) },
    });
    s.busy = false;
    s.state = data.state;
    state.modal = null;
    render();
    if (data.result.status === 'succeeded') {
      toast(`同步完成：写入 ${data.result.writes} 项，旧路径已进入回收站`, 'ok');
    } else if (data.result.status === 'blocked') {
      toast(data.result.message || '源目录为空，同步被阻止', 'warn');
    } else {
      toast('同步未完成，请查看同步记录', 'warn');
    }
  } catch (error) {
    s.busy = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

async function deleteSyncMapping(id) {
  const s = state.sync;
  if (s.busy) return;
  s.busy = true;
  render();
  try {
    const data = await api(`/api/sync/mappings/${Number(id)}/delete`, { method: 'POST', body: {} });
    s.busy = false;
    s.state = data.state;
    state.modal = null;
    render();
    toast('同步映射已删除，源目录与目标内容保持不变', 'ok');
  } catch (error) {
    s.busy = false;
    state.modal = null;
    render();
    toastError(error);
  }
}

// ---------------------------------------------------------------------------
// Folder picker
// ---------------------------------------------------------------------------

async function openPicker(target = 'folder') {
  const scratchDraft = state.scratch.configDraft || {};
  let initial = state.folder || state.settings.last_folder || '';
  if (target === 'scratch-library') initial = scratchDraft.library_root || '';
  else if (target === 'scratch-inbox') initial = scratchDraft.inbox_path || '';
  else if (target === 'sync-source') initial = state.sync.form?.source_path || '';
  else if (target === 'sync-target') initial = state.sync.form?.target_path || '';
  state.picker = {
    data: null,
    roots: [],
    shortcuts: [],
    loading: true,
    error: null,
    pickTarget: target,
    input: initial,
  };
  render();
  try {
    const roots = await api('/api/fs/roots');
    if (!state.picker) return;
    state.picker.roots = roots.roots || [];
    state.picker.shortcuts = roots.shortcuts || [];
    const start = initial || roots.home || '';
    await pickerList(start);
  } catch (error) {
    if (!state.picker) return;
    state.picker.loading = false;
    state.picker.error = error.message;
    render();
  }
}

async function pickerList(path) {
  if (!state.picker) return;
  state.picker.loading = true;
  state.picker.error = null;
  state.picker.data = null;
  render();
  try {
    const data = await api(`/api/fs/list?path=${encodeURIComponent(path || '')}`);
    if (!state.picker) return;
    state.picker.data = data;
    state.picker.input = data.path;
    state.picker.loading = false;
    render();
  } catch (error) {
    if (!state.picker) return;
    state.picker.loading = false;
    state.picker.error = error.message;
    render();
  }
}

function closePicker() {
  state.picker = null;
  render();
}

// ---------------------------------------------------------------------------
// Rules
// ---------------------------------------------------------------------------

async function saveRules(rules) {
  const data = await api('/api/rules', { method: 'PUT', body: { rules } });
  state.settings.rules = data.rules;
}

async function afterRulesChange() {
  state.tester.result = null;
  if (state.folder) await preview();
  else render();
}

function addRule() {
  const form = state.rulesForm;
  const find = form.find;
  const replace = form.kind === 'replace' ? form.replace : '';
  if (!find) {
    toast(form.kind === 'replace' ? '请填写要查找的内容' : '请填写要添加的文本', 'warn');
    return;
  }
  const rules = [...(state.settings.rules || []), { kind: form.kind, find, replace }];
  enqueue(async () => {
    await saveRules(rules);
    state.rulesForm = { kind: form.kind, find: '', replace: '' };
    state.focus = { selector: '#rule-find' };
    toast('规则已添加', 'ok');
    await afterRulesChange();
  });
}

function moveRule(index, delta) {
  const rules = [...(state.settings.rules || [])];
  const target = index + delta;
  if (target < 0 || target >= rules.length) return;
  [rules[index], rules[target]] = [rules[target], rules[index]];
  enqueue(async () => {
    await saveRules(rules);
    await afterRulesChange();
  });
}

function deleteRule(index) {
  const rules = [...(state.settings.rules || [])];
  rules.splice(index, 1);
  enqueue(async () => {
    await saveRules(rules);
    toast('规则已删除', 'ok');
    await afterRulesChange();
  });
}

async function runTester() {
  if (state.tester.loading) return;
  const name = state.tester.input;
  if (!name.trim()) {
    toast('请输入要测试的文件名', 'warn');
    return;
  }
  state.tester.loading = true;
  render();
  try {
    const data = await api('/api/test-name', { method: 'POST', body: { name } });
    state.tester.result = data.result;
    state.tester.loading = false;
    render();
  } catch (error) {
    state.tester.loading = false;
    render();
    toastError(error);
  }
}

async function resetRules() {
  try {
    await patchSettings({ options: state.defaults });
    await saveRules([]);
    state.rulesForm = { kind: 'replace', find: '', replace: '' };
    state.modal = null;
    toast('已恢复默认规则', 'ok');
    await afterRulesChange();
  } catch (error) {
    state.modal = null;
    render();
    toastError(error);
  }
}

// ---------------------------------------------------------------------------
// Settings: migration & theme
// ---------------------------------------------------------------------------

async function runMigrate() {
  if (state.migrate.busy) return;
  const path = state.migrate.path.trim();
  if (!path) {
    toast('请输入旧版数据目录', 'warn');
    return;
  }
  state.migrate.busy = true;
  state.migrate.error = null;
  state.migrate.result = null;
  render();
  try {
    const data = await api('/api/migrate', { method: 'POST', body: { path } });
    state.migrate.busy = false;
    state.migrate.result = data.summary;
    state.settings = data.settings;
    state.history = data.history;
    state.scope = data.settings.scope || state.scope;
    state.recursive = Boolean(data.settings.recursive);
    if (!state.folder && data.settings.last_folder) state.folder = data.settings.last_folder;
    render();
    toast(data.summary.already_imported ? '该目录此前已导入过' : '旧版数据导入完成', 'ok');
    if (state.folder && !state.plan) await preview();
  } catch (error) {
    state.migrate.busy = false;
    state.migrate.error = error.message;
    render();
  }
}

function cycleTheme() {
  const order = ['auto', 'light', 'dark'];
  const index = order.indexOf(state.themePref);
  applyTheme(order[(index + 1) % order.length]);
}

function applyTheme(pref) {
  state.themePref = pref;
  localStorage.setItem('purifier.theme', pref);
  resolveTheme();
  render();
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

function routeFromHash() {
  const hash = location.hash.replace(/^#\/?/, '');
  return ['overview', 'workbench', 'scratch', 'sync', 'history', 'rules', 'settings'].includes(hash) ? hash : 'overview';
}

function handleRouteChange() {
  const next = routeFromHash();
  if (next === state.route) return;
  if (state.route === 'scratch' && next !== 'scratch') {
    stopScratchHover();
    clearScratchRevealTimer();
    state.scratch.revealed = new Set();
    state.scratch.revealAll = false;
    state.scratch.modalRevealed = false;
  }
  state.route = next;
  state.animating = true;
  state.modal = null;
  state.editing = null;
  state.picker = null;
  if (next === 'history') {
    loadHistory();
  } else if (next === 'sync') {
    if (!state.sync.loaded) loadSync();
    else {
      render();
      loadSync();
    }
  } else if (next === 'scratch') {
    if (!state.scratch.loaded) loadScratch();
    else if (state.scratch.state?.configured && !state.scratch.scan) {
      render();
      scanScratch();
    } else {
      render();
    }
  } else {
    render();
    if (next === 'overview' && state.history === null) loadHistory(true);
  }
}

// ---------------------------------------------------------------------------
// Event delegation
// ---------------------------------------------------------------------------

function handleClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;

  if (target.matches('[data-overlay]')) {
    if (state.applying) return;
    if (state.scratch.busy && ['scratch-confirm', 'scratch-undo-confirm'].includes(state.modal?.type)) return;
    if (target.dataset.overlay === 'picker') closePicker();
    else {
      state.modal = null;
      render();
    }
    return;
  }

  // Checkboxes and selects are handled by the "change" listener.
  if (target.closest('input, select, textarea')) return;

  const button = target.closest('[data-action]');
  if (!button) return;
  const action = button.dataset.action;

  switch (action) {
    case 'open-picker':
      openPicker(button.dataset.pick || 'folder');
      break;
    case 'scratch-browse':
      openPicker(button.dataset.field === 'inbox' ? 'scratch-inbox' : 'scratch-library');
      break;
    case 'scratch-edit-config':
      state.scratch.editingConfig = true;
      state.scratch.configDraft = {
        library_root: scratchSettings().library_root || '',
        inbox_path: (scratchSettings().inbox_paths || [])[0] || '',
      };
      render();
      break;
    case 'scratch-cancel-config':
      state.scratch.editingConfig = false;
      state.scratch.configDraft = {
        library_root: scratchSettings().library_root || '',
        inbox_path: (scratchSettings().inbox_paths || [])[0] || '',
      };
      render();
      break;
    case 'scratch-save-config':
      saveScratchConfig();
      break;
    case 'scratch-refresh':
      scanScratch();
      break;
    case 'scratch-reload':
      loadScratch();
      break;
    case 'scratch-dismiss-error':
      state.scratch.error = null;
      render();
      break;
    case 'scratch-reveal':
      stopScratchHover();
      if (button.dataset.id) state.scratch.revealed.add(button.dataset.id);
      render();
      break;
    case 'scratch-hide':
      stopScratchHover();
      if (button.dataset.id) state.scratch.revealed.delete(button.dataset.id);
      render();
      break;
    case 'scratch-reveal-all':
      stopScratchHover();
      toggleScratchRevealAll();
      break;
    case 'scratch-hide-all':
      stopScratchHover();
      hideAllScratchReveal();
      break;
    case 'scratch-player':
      openScratchPlayer(button.dataset.id);
      break;
    case 'scratch-image':
      openScratchImage(button.dataset.id);
      break;
    case 'scratch-reveal-modal':
      state.scratch.modalRevealed = true;
      render();
      break;
    case 'scratch-organize':
      openScratchOrganize(button.dataset.id);
      break;
    case 'scratch-confirm-organize':
      confirmScratchOrganize();
      break;
    case 'scratch-undo':
      state.scratch.modalRevealed = false;
      state.modal = { type: 'scratch-undo-confirm', moveId: Number(button.dataset.move) };
      render();
      break;
    case 'scratch-confirm-undo':
      confirmScratchUndo(button.dataset.move);
      break;
    case 'scratch-add-alias':
      addScratchAlias();
      break;
    case 'scratch-remove-alias':
      removeScratchAlias(button.dataset.actor, button.dataset.alias);
      break;
    case 'scratch-add-category':
      addScratchCategory();
      break;
    case 'scratch-open-folder':
      if (button.dataset.path) {
        api('/api/open-folder', { method: 'POST', body: { path: button.dataset.path } }).catch(toastError);
      }
      break;
    case 'sync-browse':
      openPicker(button.dataset.field === 'source' ? 'sync-source' : 'sync-target');
      break;
    case 'sync-add':
      addSyncMapping();
      break;
    case 'sync-refresh':
      loadSync();
      break;
    case 'sync-dismiss-error':
      state.sync.error = null;
      render();
      break;
    case 'sync-preview':
      previewSyncMapping(button.dataset.id);
      break;
    case 'sync-confirm-run':
      confirmSyncRun(button.dataset.id, button.dataset.force === '1');
      break;
    case 'sync-delete':
      state.modal = { type: 'sync-delete-confirm', mappingId: Number(button.dataset.id) };
      render();
      break;
    case 'sync-confirm-delete':
      deleteSyncMapping(button.dataset.id);
      break;
    case 'sync-save-settle':
      saveSyncSettle(Number(button.dataset.id));
      break;
    case 'sync-open-folder':
      if (button.dataset.path) {
        api('/api/open-folder', { method: 'POST', body: { path: button.dataset.path } }).catch(toastError);
      }
      break;
    case 'refresh-preview':
      preview();
      break;
    case 'toggle-option': {
      const key = button.dataset.key;
      if (!key) break;
      enqueue(async () => {
        const value = !state.settings.options[key];
        state.settings.options = { ...state.settings.options, [key]: value };
        state.tester.result = null;
        await patchSettings({ options: { [key]: value } });
        await preview();
      });
      break;
    }
    case 'set-scope': {
      const scope = button.dataset.scope;
      if (!scope || scope === state.scope) break;
      enqueue(async () => {
        state.scope = scope;
        state.overrides = {};
        state.excluded = new Set();
        state.filter = 'all';
        state.search = '';
        await patchSettings({ scope });
        await preview();
      });
      break;
    }
    case 'set-filter':
      state.filter = button.dataset.filter || 'all';
      render();
      break;
    case 'clear-search':
      state.search = '';
      state.focus = { selector: '#search-input' };
      render();
      break;
    case 'apply':
      openApplyModal();
      break;
    case 'confirm-apply':
      confirmApply();
      break;
    case 'modal-cancel':
      if (state.applying) break;
      if (state.scratch.busy && ['scratch-confirm', 'scratch-undo-confirm'].includes(state.modal?.type)) break;
      state.modal = null;
      render();
      break;
    case 'edit-row':
      startEdit(button.dataset.id);
      break;
    case 'commit-edit':
      commitEdit();
      break;
    case 'cancel-edit':
      cancelEdit();
      break;
    case 'reset-row':
      resetRow(button.dataset.id);
      break;
    case 'reset-overrides':
      resetOverrides();
      break;
    case 'open-row-folder': {
      const row = state.plan?.rows.find((item) => item.id === button.dataset.id);
      if (!row) break;
      const separator = state.folder.includes('\\') ? '\\' : '/';
      const folderPath = row.parent ? `${state.folder.replace(/[\\/]+$/, '')}${separator}${row.parent.replace(/\//g, separator)}` : state.folder;
      api('/api/open-folder', { method: 'POST', body: { path: folderPath } }).catch(toastError);
      break;
    }
    case 'open-folder':
      api('/api/open-folder', { method: 'POST', body: { path: state.folder } }).catch(toastError);
      break;
    case 'ask-undo':
      askUndo(button.dataset.batch);
      break;
    case 'ask-undo-entry':
      askUndoEntry(button.dataset.batch, button.dataset.entry);
      break;
    case 'confirm-undo':
      doUndo(Number(button.dataset.batch));
      break;
    case 'confirm-undo-entry':
      doUndo(Number(button.dataset.batch), Number(button.dataset.entry));
      break;
    case 'undo-batch':
      doUndo(Number(button.dataset.batch));
      break;
    case 'refresh-history':
      loadHistory();
      break;
    case 'picker-close':
      closePicker();
      break;
    case 'picker-enter':
    case 'picker-go':
      pickerList(button.dataset.path || '');
      break;
    case 'picker-up': {
      const parent = state.picker?.data?.parent;
      if (parent) pickerList(parent);
      break;
    }
    case 'picker-go-input':
      pickerList(state.picker?.input || '');
      break;
    case 'picker-choose': {
      const path = state.picker?.data?.path;
      if (path) {
        const target = state.picker?.pickTarget || 'folder';
        if (target === 'scratch-library' || target === 'scratch-inbox') {
          state.scratch.configDraft = {
            ...(state.scratch.configDraft || {}),
            [target === 'scratch-library' ? 'library_root' : 'inbox_path']: path,
          };
          state.picker = null;
          render();
        } else if (target === 'sync-source' || target === 'sync-target') {
          state.sync.form = {
            ...(state.sync.form || {}),
            [target === 'sync-source' ? 'source_path' : 'target_path']: path,
          };
          state.picker = null;
          render();
        } else {
          selectFolder(path);
        }
      }
      break;
    }
    case 'rule-up':
      moveRule(Number(button.dataset.index), -1);
      break;
    case 'rule-down':
      moveRule(Number(button.dataset.index), 1);
      break;
    case 'rule-delete':
      deleteRule(Number(button.dataset.index));
      break;
    case 'add-rule':
      addRule();
      break;
    case 'ask-reset-rules':
      state.modal = { type: 'reset-rules' };
      render();
      break;
    case 'confirm-reset-rules':
      resetRules();
      break;
    case 'run-tester':
      runTester();
      break;
    case 'run-migrate':
      runMigrate();
      break;
    case 'open-data-dir':
      api('/api/open-folder', { method: 'POST', body: { path: state.boot.data_dir } }).catch(toastError);
      break;
    case 'cycle-theme':
      cycleTheme();
      break;
    case 'set-theme':
      applyTheme(button.dataset.theme || 'auto');
      break;
    case 'dismiss-error':
      state.error = null;
      render();
      break;
    case 'reload-app':
      location.reload();
      break;
    default:
      break;
  }
}

function handleChange(event) {
  const target = event.target;
  if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) return;
  const action = target.dataset.action;
  if (action === 'toggle-row' && target instanceof HTMLInputElement) {
    toggleRow(target.dataset.id, target.checked);
  } else if (action === 'toggle-all' && target instanceof HTMLInputElement) {
    toggleAllVisible(target.checked);
  } else if (action === 'scratch-setting' && target instanceof HTMLInputElement) {
    saveScratchSetting(target.dataset.key, target.checked);
  } else if (action === 'sync-toggle' && target instanceof HTMLInputElement) {
    updateSyncMapping(target.dataset.id, { [target.dataset.key]: target.checked });
  } else if (action === 'sync-form-flag' && target instanceof HTMLInputElement) {
    if (state.sync.form && target.dataset.key) {
      state.sync.form[target.dataset.key] = target.checked;
    }
  } else if (action === 'scratch-category' && target instanceof HTMLSelectElement) {
    const id = target.dataset.workId;
    if (id) {
      const draft = state.scratch.drafts[id] || {};
      state.scratch.drafts[id] = { ...draft, category: target.value, newCategory: '' };
      render();
    }
  } else if (target.dataset.input === 'scratch-alias-category' && target instanceof HTMLSelectElement) {
    state.scratch.aliasForm.category = target.value;
  } else if (target.dataset.input === 'scratch-actor' && target instanceof HTMLInputElement) {
    const id = target.dataset.workId;
    if (id) {
      const draft = state.scratch.drafts[id] || { actor: '', category: '', newCategory: '' };
      const category = scratchActorCategory(target.value);
      state.scratch.drafts[id] = {
        ...draft,
        actor: target.value,
        ...(category ? { category } : {}),
      };
      const card = target.closest('.scratch-card');
      const select = card?.querySelector('[data-action="scratch-category"]');
      if (category && select instanceof HTMLSelectElement) select.value = category;
    }
  } else if (action === 'toggle-recursive' && target instanceof HTMLInputElement) {
    const checked = target.checked;
    enqueue(async () => {
      state.recursive = checked;
      await patchSettings({ recursive: checked });
      await preview();
    });
  } else if (action === 'toggle-option' && target instanceof HTMLInputElement) {
    const key = target.dataset.key;
    const checked = target.checked;
    enqueue(async () => {
      state.settings.options = { ...state.settings.options, [key]: checked };
      state.tester.result = null;
      await patchSettings({ options: { [key]: checked } });
      if (state.folder) await preview();
      else render();
    });
  } else if (target.dataset.change === 'rule-kind' && target instanceof HTMLSelectElement) {
    state.rulesForm.kind = target.value;
    state.focus = { selector: '#rule-kind' };
    render();
  }
}

function handleInput(event) {
  const target = event.target;
  if (!(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement)) return;
  const kind = target.dataset.input;
  if (!kind) return;
  if (kind === 'search') {
    state.search = target.value;
    state.focus = { selector: '#search-input', caret: target.value.length };
    render();
  } else if (kind === 'inline-edit') {
    if (state.editing) state.editing.value = target.value;
  } else if (kind === 'tester-input') {
    state.tester.input = target.value;
  } else if (kind === 'picker-input') {
    if (state.picker) state.picker.input = target.value;
  } else if (kind === 'migrate-input') {
    state.migrate.path = target.value;
  } else if (kind === 'scratch-config-library') {
    state.scratch.configDraft = { ...(state.scratch.configDraft || {}), library_root: target.value };
  } else if (kind === 'scratch-config-inbox') {
    state.scratch.configDraft = { ...(state.scratch.configDraft || {}), inbox_path: target.value };
  } else if (kind === 'scratch-actor') {
    const id = target.dataset.workId;
    if (id) {
      const draft = state.scratch.drafts[id] || { actor: '', category: '', newCategory: '' };
      state.scratch.drafts[id] = { ...draft, actor: target.value };
    }
  } else if (kind === 'scratch-category-new') {
    const id = target.dataset.workId;
    if (id) {
      const draft = state.scratch.drafts[id] || { actor: '', category: '', newCategory: '' };
      state.scratch.drafts[id] = { ...draft, newCategory: target.value };
    }
  } else if (kind === 'scratch-alias-actor') {
    state.scratch.aliasForm.actor = target.value;
  } else if (kind === 'scratch-alias-value') {
    state.scratch.aliasForm.alias = target.value;
  } else if (kind === 'scratch-category-name') {
    state.scratch.categoryForm = target.value;
  } else if (kind === 'sync-form-name') {
    state.sync.form.name = target.value;
  } else if (kind === 'sync-form-source') {
    state.sync.form.source_path = target.value;
  } else if (kind === 'sync-form-target') {
    state.sync.form.target_path = target.value;
  } else if (kind === 'sync-form-settle') {
    state.sync.form.settle_seconds = target.value;
  } else if (kind === 'sync-mapping-settle') {
    const id = target.dataset.id;
    if (id) state.sync.settles[id] = target.value;
  } else if (kind === 'rule-find') {
    state.rulesForm.find = target.value;
  } else if (kind === 'rule-replace') {
    state.rulesForm.replace = target.value;
  }
}

function handleKeydown(event) {
  const target = event.target;
  const inputKind = target instanceof HTMLElement ? target.dataset?.input : undefined;
  const isTyping = target instanceof HTMLElement && Boolean(target.closest('input, textarea, select, [contenteditable="true"]'));

  if (event.key === 'Escape') {
    if (state.applying) return;
    if (state.scratch.busy && ['scratch-confirm', 'scratch-undo-confirm'].includes(state.modal?.type)) return;
    if (state.modal) {
      state.modal = null;
      render();
      return;
    }
    if (state.picker) {
      closePicker();
      return;
    }
    if (state.editing) {
      cancelEdit();
      return;
    }
    if (inputKind === 'search') {
      state.search = '';
      state.focus = { selector: '#search-input' };
      render();
    }
    return;
  }

  if (event.key === 'Enter') {
    if (inputKind === 'inline-edit') {
      event.preventDefault();
      commitEdit();
      return;
    }
    if (inputKind === 'picker-input') {
      event.preventDefault();
      pickerList(state.picker?.input || '');
      return;
    }
    if (inputKind === 'rule-find' || inputKind === 'rule-replace') {
      event.preventDefault();
      addRule();
      return;
    }
    if (inputKind === 'tester-input') {
      event.preventDefault();
      runTester();
      return;
    }
    if (inputKind === 'migrate-input') {
      event.preventDefault();
      runMigrate();
      return;
    }
    if (inputKind === 'scratch-config-library' || inputKind === 'scratch-config-inbox') {
      event.preventDefault();
      saveScratchConfig();
      return;
    }
    if (inputKind === 'scratch-alias-actor' || inputKind === 'scratch-alias-value') {
      event.preventDefault();
      addScratchAlias();
      return;
    }
    if (inputKind === 'scratch-category-name') {
      event.preventDefault();
      addScratchCategory();
      return;
    }
    if (['sync-form-name', 'sync-form-source', 'sync-form-target', 'sync-form-settle'].includes(inputKind)) {
      event.preventDefault();
      addSyncMapping();
      return;
    }
  }

  const mod = event.ctrlKey || event.metaKey;
  if (mod && !event.shiftKey && !event.altKey) {
    const key = event.key.toLowerCase();
    if (key === 'o' && !isTyping) {
      event.preventDefault();
      openPicker();
      return;
    }
    if (key === 'z' && !isTyping && ['workbench', 'overview', 'history'].includes(state.route) && !state.editing) {
      event.preventDefault();
      undoLatest();
    }
  }
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

async function init() {
  resolveTheme();
  state.route = routeFromHash();
  history.replaceState(null, '', `#/${state.route}`);
  try {
    const boot = await api('/api/bootstrap');
    state.boot = boot;
    state.settings = boot.settings;
    state.defaults = boot.defaults;
    state.scope = boot.settings.scope || 'files';
    state.recursive = Boolean(boot.settings.recursive);
    state.folder = boot.settings.last_folder || '';
    render();
    if (state.route === 'scratch') loadScratch();
    else if (state.route === 'sync') loadSync();
    else if (state.folder) preview();
    loadHistory(true);
  } catch (error) {
    renderFatal(error);
  }
}

mediaQuery.addEventListener('change', () => {
  if (state.themePref === 'auto' && state.boot) {
    resolveTheme();
    render();
  }
});

document.addEventListener('click', handleClick);
document.addEventListener('change', handleChange);
document.addEventListener('input', handleInput);
document.addEventListener('keydown', handleKeydown);
document.addEventListener('submit', (event) => event.preventDefault());
document.addEventListener('pointerover', handlePointerOver);
document.addEventListener('pointerout', handlePointerOut);
window.addEventListener('hashchange', handleRouteChange);
window.addEventListener('dragover', (event) => event.preventDefault());
window.addEventListener('drop', (event) => event.preventDefault());

init();
