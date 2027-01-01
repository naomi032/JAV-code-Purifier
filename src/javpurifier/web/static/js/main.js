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
  rulesForm: { kind: 'replace', find: '', replace: '' },
  tester: { input: 'hhd800.com@SSIS00123.chs.srt', result: null, loading: false },
  migrate: { path: '', busy: false, result: null, error: null },
  mdcx: null,
  mdcxLoading: false,
  mdcxSaving: false,
  mdcxConfig: null,
  mdcxForm: { home: '', python: '', sites: '', proxy: '', timeout: 20, retries: 1 },
  scrape: {
    codes: '',
    jobId: null,
    job: null,
    jobs: [],
    cache: [],
    cacheCount: 0,
    cacheLoading: false,
    starting: false,
    timer: null,
  },
  themePref: localStorage.getItem('purifier.theme') || 'auto',
  effectiveTheme: 'dark',
  focus: null,
  animating: true,
};

let previewSeq = 0;
let settingsQueue = Promise.resolve();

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

function normalizeFolder(value) {
  return String(value || '').replace(/[\\/]+$/, '').replace(/\\/g, '/').toLowerCase();
}

async function doUndo(batchId) {
  if (state.applying) return;
  state.applying = true;
  render();
  try {
    const data = await api(`/api/history/${batchId}/undo`, { method: 'POST', body: {} });
    state.applying = false;
    state.modal = null;
    if (data.history) state.history = data.history;
    const result = data.result;
    if (state.route === 'workbench') {
      if (data.plan && state.folder && normalizeFolder(data.plan.folder) === normalizeFolder(state.folder)) {
        state.plan = data.plan;
        state.scope = data.plan.scope;
        state.recursive = Boolean(data.plan.recursive);
        state.overrides = {};
        state.excluded = new Set();
        state.editing = null;
        render();
      } else if (state.folder) {
        await preview();
      } else {
        render();
      }
    } else {
      render();
    }
    if (result.failed_count) toast(`已撤销 ${result.undone_count} 项，${result.failed_count} 项未完成，请查看历史详情`, 'warn');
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
// Folder picker
// ---------------------------------------------------------------------------

async function openPicker() {
  state.picker = {
    data: null,
    roots: [],
    shortcuts: [],
    loading: true,
    error: null,
    input: state.folder || state.settings.last_folder || '',
  };
  render();
  try {
    const roots = await api('/api/fs/roots');
    if (!state.picker) return;
    state.picker.roots = roots.roots || [];
    state.picker.shortcuts = roots.shortcuts || [];
    const start = state.folder || state.settings.last_folder || roots.home || '';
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
// MDCx integration
// ---------------------------------------------------------------------------

function seedMdcxForm() {
  const config = state.mdcxConfig;
  if (!config) return;
  state.mdcxForm = {
    home: config.home || '',
    python: config.python || '',
    sites: Array.isArray(config.sites) ? config.sites.join(', ') : config.sites || '',
    proxy: config.proxy || '',
    timeout: config.timeout ?? 20,
    retries: config.retries ?? 1,
  };
}

async function fetchMdcxStatus(force = false, notify = false) {
  state.mdcxLoading = true;
  if (['overview', 'scrape', 'settings'].includes(state.route)) render();
  try {
    const data = await api(`/api/mdcx/status${force ? '?refresh=1' : ''}`);
    state.mdcx = data.status;
    if (data.config && !state.mdcxSaving) state.mdcxConfig = data.config;
    if (notify) toast(state.mdcx.available ? `MDCx 已就绪（Python ${state.mdcx.python_version || ''}）` : '没有检测到可用的 MDCx 引擎', state.mdcx.available ? 'ok' : 'warn');
  } catch (error) {
    state.mdcx = { available: false, error: error.message, hints: [], issues: [], sites: [], known_sites: [] };
    if (notify) toastError(error);
  } finally {
    state.mdcxLoading = false;
    if (['overview', 'scrape', 'settings'].includes(state.route)) render();
  }
}

async function loadMetadata(silent = false) {
  if (!silent) {
    state.scrape.cacheLoading = true;
    render();
  }
  try {
    const data = await api('/api/metadata?limit=200');
    state.scrape.cache = data.items || [];
    state.scrape.cacheCount = data.count ?? state.scrape.cache.length;
  } catch (error) {
    if (!silent) toastError(error);
  } finally {
    state.scrape.cacheLoading = false;
    if (state.route === 'scrape' || state.route === 'overview') render();
  }
}

async function loadScrapeData() {
  render();
  await Promise.allSettled([loadMetadata(true), fetchMdcxStatus(false)]);
  try {
    const data = await api('/api/scrape/jobs');
    state.scrape.jobs = data.jobs || [];
    const active = state.scrape.jobs.find((job) => ['queued', 'running'].includes(job.status));
    if (active) {
      const full = await api(`/api/scrape/jobs/${active.id}`);
      state.scrape.jobId = full.job.id;
      state.scrape.job = full.job;
      scheduleScrapePoll();
    }
  } catch {
    /* job list is best-effort */
  }
  if (state.route === 'scrape') render();
}

function scheduleScrapePoll() {
  if (state.scrape.timer) clearTimeout(state.scrape.timer);
  state.scrape.timer = setTimeout(pollScrapeJob, 750);
}

async function pollScrapeJob() {
  const id = state.scrape.jobId;
  if (!id) return;
  try {
    const data = await api(`/api/scrape/jobs/${id}`);
    state.scrape.job = data.job;
    const active = ['queued', 'running'].includes(data.job.status);
    if (active) {
      if (state.route === 'scrape') render();
      state.scrape.timer = setTimeout(pollScrapeJob, 1100);
    } else {
      state.scrape.timer = null;
      await loadMetadata(true);
      if (state.route === 'scrape') render();
      if (data.job.status === 'done') toast(`刮削完成：${data.job.succeeded} 个番号已缓存`, 'ok');
      else if (data.job.status === 'partial') toast(`部分完成：成功 ${data.job.succeeded}，失败 ${data.job.failed}`, 'warn');
      else if (data.job.status === 'failed') toast(`刮削失败：${data.job.items.find((item) => item.error)?.error || '所有来源均未返回结果'}`, 'danger');
    }
  } catch (error) {
    state.scrape.timer = null;
    toastError(error);
  }
}

function stopScrapePolling() {
  if (state.scrape.timer) {
    clearTimeout(state.scrape.timer);
    state.scrape.timer = null;
  }
}

async function startScrape() {
  if (state.scrape.starting) return;
  const codes = [...new Set(
    (state.scrape.codes || '')
      .split(/[\s,，、;；]+/)
      .map((item) => item.trim())
      .filter(Boolean)
  )];
  if (!codes.length) {
    toast('请输入至少一个番号，例如 SSIS-123', 'warn');
    return;
  }
  if (!state.mdcx || !state.mdcx.available) {
    toast('MDCx 引擎尚未就绪，请先在设置中配置', 'warn');
    return;
  }
  state.scrape.starting = true;
  render();
  try {
    const data = await api('/api/scrape', { method: 'POST', body: { codes } });
    state.scrape.starting = false;
    state.scrape.job = data.job;
    state.scrape.jobId = data.job.id;
    state.scrape.jobs = [data.job, ...(state.scrape.jobs || [])].slice(0, 20);
    render();
    scheduleScrapePoll();
    toast(`已开始刮削 ${data.job.total} 个番号`, 'ok');
  } catch (error) {
    state.scrape.starting = false;
    if (error.data?.status) state.mdcx = error.data.status;
    render();
    toastError(error);
  }
}

async function cancelScrape() {
  if (!state.scrape.jobId) return;
  try {
    const data = await api(`/api/scrape/jobs/${state.scrape.jobId}/cancel`, { method: 'POST', body: {} });
    state.scrape.job = data.job;
    render();
  } catch (error) {
    toastError(error);
  }
}

function usePlanCodes() {
  const codes = [...new Set((state.plan?.rows || []).map((row) => row.code).filter(Boolean))];
  if (!codes.length) {
    toast('当前预览中没有识别到番号', 'warn');
    return;
  }
  state.scrape.codes = codes.join('\n');
  state.focus = { selector: '#scrape-codes', caret: state.scrape.codes.length };
  render();
  toast(`已填入 ${codes.length} 个番号`, 'ok');
}

async function saveMdcxConfig() {
  if (state.mdcxSaving) return;
  const form = state.mdcxForm;
  state.mdcxSaving = true;
  render();
  try {
    const data = await api('/api/mdcx/config', {
      method: 'PATCH',
      body: {
        home: form.home,
        python: form.python,
        sites: form.sites,
        proxy: form.proxy,
        timeout: Number(form.timeout) || 20,
        retries: Number(form.retries) || 0,
      },
    });
    state.mdcxConfig = data.config;
    state.mdcx = data.status;
    seedMdcxForm();
    toast(state.mdcx.available ? 'MDCx 已就绪' : '已保存设置，但 MDCx 仍不可用', state.mdcx.available ? 'ok' : 'warn');
  } catch (error) {
    toastError(error);
  } finally {
    state.mdcxSaving = false;
    render();
  }
}

async function launchMdcx() {
  try {
    await api('/api/mdcx/launch', { method: 'POST', body: {} });
    toast('已启动 MDCx 桌面版', 'ok');
  } catch (error) {
    toastError(error);
  }
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

function routeFromHash() {
  const hash = location.hash.replace(/^#\/?/, '');
  return ['overview', 'workbench', 'scrape', 'history', 'rules', 'settings'].includes(hash) ? hash : 'overview';
}

function handleRouteChange() {
  const next = routeFromHash();
  if (next === state.route) return;
  state.route = next;
  state.animating = true;
  state.modal = null;
  state.editing = null;
  state.picker = null;
  if (state.scrape.timer) stopScrapePolling();
  if (next === 'history') {
    loadHistory();
  } else if (next === 'scrape') {
    loadScrapeData();
  } else {
    if (next === 'settings' && state.mdcxConfig) seedMdcxForm();
    render();
    if (next === 'overview' && state.history === null) loadHistory(true);
    if (next !== 'workbench' && !state.mdcx) fetchMdcxStatus(false);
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
      openPicker();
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
    case 'confirm-undo':
      doUndo(Number(button.dataset.batch));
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
      if (path) selectFolder(path);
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
    case 'detect-mdcx':
      fetchMdcxStatus(true, true);
      break;
    case 'start-scrape':
      startScrape();
      break;
    case 'cancel-scrape':
      cancelScrape();
      break;
    case 'refresh-metadata':
      loadMetadata();
      break;
    case 'fill-plan-codes':
      usePlanCodes();
      break;
    case 'save-mdcx':
      saveMdcxConfig();
      break;
    case 'launch-mdcx':
      launchMdcx();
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
  } else if (kind === 'rule-find') {
    state.rulesForm.find = target.value;
  } else if (kind === 'rule-replace') {
    state.rulesForm.replace = target.value;
  } else if (kind === 'scrape-codes') {
    state.scrape.codes = target.value;
  } else if (kind.startsWith('mdcx-') && kind !== 'mdcx-status') {
    const key = kind.slice('mdcx-'.length);
    state.mdcxForm[key] = target.value;
  }
}

function handleKeydown(event) {
  const target = event.target;
  const inputKind = target instanceof HTMLElement ? target.dataset?.input : undefined;
  const isTyping = target instanceof HTMLElement && Boolean(target.closest('input, textarea, select, [contenteditable="true"]'));

  if (event.key === 'Escape') {
    if (state.applying) return;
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
    if (inputKind && inputKind.startsWith('mdcx-')) {
      event.preventDefault();
      saveMdcxConfig();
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
    state.mdcxConfig = boot.mdcx_config || null;
    seedMdcxForm();
    state.scope = boot.settings.scope || 'files';
    state.recursive = Boolean(boot.settings.recursive);
    state.folder = boot.settings.last_folder || '';
    render();
    if (state.route === 'history') loadHistory();
    else if (state.route === 'scrape') loadScrapeData();
    if (state.folder) preview();
    if (state.route !== 'scrape') {
      loadHistory(true);
      loadMetadata(true);
      fetchMdcxStatus(false);
    }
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
window.addEventListener('hashchange', handleRouteChange);
window.addEventListener('dragover', (event) => event.preventDefault());
window.addEventListener('drop', (event) => event.preventDefault());

init();
