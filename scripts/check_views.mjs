// Renders every view state through the real view module to catch template errors.
import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { renderShell, includedRows, filteredRows } from '../src/javpurifier/web/static/js/views.js';

const outDir = fileURLToPath(new URL('../.tmp/rendered/', import.meta.url));
mkdirSync(outDir, { recursive: true });

const options = { clean_prefix: true, remove_hhb: true, pad_digits: true, clean_decorations: true };
const boot = {
  app: 'JAV Code Purifier', version: '3.3.1', data_dir: 'C:/Users/Administrator/AppData/Local/JAVCodePurifier',
  db_path: 'C:/Users/Administrator/AppData/Local/JAVCodePurifier/purifier.db',
};
function makeState(patch = {}) {
  return {
    boot: makeState.boot,
    settings: { options: { ...options }, rules: [], last_folder: '', scope: 'files', recursive: false },
    defaults: { ...options },
    route: 'workbench', folder: '', scope: 'files', recursive: false,
    plan: null, loading: false, error: null,
    overrides: {}, excluded: new Set(), editing: null, search: '', filter: 'all',
    history: null, historyLoading: false, historyError: null, modal: null, applying: false, picker: null,
    scratch: {
      loaded: false, loading: false, scanning: false, state: null, scan: null, error: null,
      configDraft: { library_root: '', inbox_path: '' }, editingConfig: false, configBusy: false,
      drafts: {}, revealed: new Set(), revealAll: false, modalRevealed: false, busy: false, hoverId: null,
      aliasForm: { actor: '', alias: '', category: '' }, categoryForm: '',
    },
    sync: {
      loaded: false, loading: false, state: null, error: null,
      form: { name: '', source_path: '', target_path: '', settle_seconds: 20, auto_sync: true, enabled: true },
      settles: {}, busy: false,
    },
    rulesForm: { kind: 'replace', find: '', replace: '' },
    tester: { input: 'hhd800.com@SSIS00123.chs.srt', result: null, loading: false },
    migrate: { path: '', busy: false, result: null, error: null },
    themePref: 'dark', effectiveTheme: 'dark', focus: null,
    ...patch,
  };
}
makeState.boot = boot;

function row(overrides = {}) {
  return {
    id: 'hhd800.com@SSIS00123 中文字幕.mp4', name: 'hhd800.com@SSIS00123 中文字幕.mp4', parent: '', kind: 'file', ext: '.mp4',
    size: 1500000000, mtime: 0, target: 'SSIS-123.mp4', suggested: 'SSIS-123.mp4', status: 'ok', reason: '', code: 'SSIS-123',
    notes: ['prefix', 'code'], overridden: false, case_only: false, ...overrides,
  };
}
const rows = [
  row(),
  row({ id: 'SSIS00123.chs.srt', name: 'SSIS00123.chs.srt', target: 'SSIS-123.chs.srt', ext: '.srt', size: 52000, code: 'SSIS-123' }),
  row({ id: 'ABP-00001 女优名 1080p.mp4', name: 'ABP-00001 女优名 1080p.mp4', target: 'ABP-001.mp4', ext: '.mp4', size: 900000, code: 'ABP-001' }),
  row({ id: 'ABP-001.mp4', name: 'ABP-001.mp4', target: 'ABP-001.mp4', suggested: 'ABP-001.mp4', ext: '.mp4', status: 'conflict', reason: 'exists', code: 'ABP-001' }),
  row({ id: 'XYZ0001.mp4', name: 'XYZ0001.mp4', target: 'XYZ-001.mp4', ext: '.mp4', status: 'conflict', reason: 'duplicate', code: 'XYZ-001' }),
  row({ id: 'bad.mp4', name: 'bad.mp4', target: 'bad/name.mp4', suggested: 'BAD-1.mp4', ext: '.mp4', status: 'invalid', reason: 'invalid_chars', overridden: true, code: null }),
  row({ id: 'Already Clean.mp4', name: 'Already Clean.mp4', target: 'Already Clean.mp4', suggested: 'Already Clean.mp4', ext: '.mp4', status: 'unchanged', code: null, notes: [] }),
  row({ id: 'sub/abc-123.mp4', name: 'abc-123.mp4', parent: 'sub', target: 'ABC-123.mp4', suggested: 'ABC-123.mp4', ext: '.mp4', code: 'ABC-123', case_only: true }),
  row({ id: 'custom.mp4', name: 'custom.mp4', target: 'My Folder/custom.mp4', suggested: 'CUSTOM-1.mp4', ext: '.mp4', status: 'ok', overridden: true, code: null }),
];
const counts = { total: rows.length, ok: 5, unchanged: 1, conflict: 2, invalid: 1 };
const plan = { folder: 'D:\\Media\\Library', scope: 'files', recursive: false, rows, counts, truncated: false, generated_at: '2026-01-01T00:00:00+00:00' };

const historyBatches = [
  {
    id: 12, created_at: '2026-01-01T11:20:00+00:00', folder: 'D:\\Media\\Library', scope: 'files', recursive: false,
    status: 'applied', undoable: true, total: 3, failed: 1, note: '', undone_at: null,
    entries: [
      { id: 1, seq: 0, source_rel: 'SSIS00123.mp4', target_rel: 'SSIS-123.mp4', state: 'applied', size: 100, mtime: 0, error: '' },
      { id: 2, seq: 1, source_rel: 'ABP001.mp4', target_rel: 'ABP-001.mp4', state: 'reverted', size: 100, mtime: 0, error: '' },
    ],
  },
  {
    id: 11, created_at: '2025-12-30T08:00:00+00:00', folder: 'E:\\Old\\Library', scope: 'folders', recursive: false,
    status: 'archived', undoable: false, total: 2, failed: 0, note: '旧版 v1 历史导入（仅存档，不可撤销）', undone_at: null,
    entries: [
      { id: 3, seq: 0, source_rel: 'MIDE00099', target_rel: 'MIDE-099', state: 'applied', size: 0, mtime: 0, error: '' },
      { id: 4, seq: 1, source_rel: 'ABP001', target_rel: 'ABP-001', state: 'applied', size: 0, mtime: 0, error: '' },
    ],
  },
];

const rules = [
  { kind: 'prefix', find: 'FAV-', replace: '' },
  { kind: 'replace', find: '中文字幕', replace: 'CHS' },
  { kind: 'suffix', find: '-收藏', replace: '' },
];

const scratchSettings = {
  library_root: 'L:\\115\\cloud\\verified',
  inbox_paths: ['L:\\115\\cloud\\inbox'],
  nsfw_blur: true,
  hover_video: true,
};
const scratchProfiles = [
  { key: '大槻响', name: '大槻响', category: '妻之味', aliases: ['大槻ひびき', '大槻ヒビキ'] },
];
const scratchActors = [
  { name: '大槻响', category: '妻之味', aliases: ['大槻响', '大槻ひびき'], known: true },
  { name: '三上悠亜', category: '', aliases: ['三上悠亚', '三上悠亜'], known: false },
];
const scratchItem = {
  id: 'L:\\115\\cloud\\inbox\\大槻响\\BKD-353-4K 大槻响 母子交配',
  source: 'L:\\115\\cloud\\inbox\\大槻响\\BKD-353-4K 大槻响 母子交配',
  inbox: 'L:\\115\\cloud\\inbox',
  folder: 'BKD-353-4K 大槻响 母子交配',
  code: 'BKD-353',
  actor_context: '大槻响',
  layout: 'actor-work',
  poster: { name: 'poster.jpg', path: 'L:\\115\\cloud\\inbox\\BKD-353-4K 大槻响 母子交配\\poster.jpg', url: '/media/demo-poster', size: 1024, mtime: 0 },
  video: { name: 'BKD-353-4K.mp4', path: 'L:\\115\\cloud\\inbox\\BKD-353-4K 大槻响 母子交配\\BKD-353-4K.mp4', url: '/media/demo-video', size: 1000000, mtime: 0 },
  media: { videos: ['BKD-353-4K.mp4'], images: ['poster.jpg'], subtitles: ['BKD-353-4K.chs.srt'] },
  candidates: [{ name: '大槻响', category: '妻之味', known: true, score: 1, matched: '大槻响', confidence: 'high' }],
  ambiguous: false,
  status: 'ready',
  actor: '大槻响',
  category: '妻之味',
};
const scratchMove = {
  id: 8, created_at: '2026-01-01T12:00:00+00:00',
  source: 'L:\\115\\cloud\\inbox\\BKD-350 大槻响 标题',
  destination: 'L:\\115\\cloud\\verified\\妻之味\\大槻响\\BKD-350 大槻响 标题',
  actor: '大槻响', category: '妻之味', work_name: 'BKD-350 大槻响 标题',
  state: 'applied', undone_at: null, can_undo: true, previous_category: '', actor_was_new: false,
};
const scratchState = {
  configured: true, settings: scratchSettings, defaults: scratchSettings,
  categories: ['妻之味', '熟之韵', '青柑', '形之美'], default_categories: ['妻之味', '熟之韵', '青柑', '形之美'],
  actors: scratchActors, profiles: scratchProfiles, moves: [scratchMove], warnings: [],
};
const scratchScan = {
  settings: scratchSettings, categories: scratchState.categories, actors: scratchActors,
  profiles: scratchProfiles, items: [scratchItem], total: 1, counts: { ready: 1, needs_category: 0, review: 0, unresolved: 0 },
  truncated: false, warnings: [], moves: [scratchMove],
};
const defaultScratchState = {
  loaded: true, loading: false, scanning: false, state: scratchState, scan: scratchScan, error: null,
  configDraft: { library_root: scratchSettings.library_root, inbox_path: scratchSettings.inbox_paths[0] },
  editingConfig: false, configBusy: false, drafts: {}, revealed: new Set(), revealAll: false,
  modalRevealed: false, busy: false, hoverId: null,
  aliasForm: { actor: '', alias: '', category: '' }, categoryForm: '',
};

const syncMapping = {
  id: 1, name: '115 主库 → adult', source_path: '/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified',
  target_path: '/vol1/1000/tools/SA/adult/verified', enabled: true, auto_sync: true, settle_seconds: 20,
  status: 'idle', last_source_hash: 'abcdef0123456789', last_sync_at: '2026-01-02T02:20:00+00:00',
  last_check_at: '2026-01-02T02:21:00+00:00', last_error: '', last_run_id: 28,
  created_at: '2026-01-01T00:00:00+00:00', updated_at: '2026-01-02T02:20:00+00:00',
};
const syncRun = {
  id: 28, mapping_id: 1, trigger: 'auto', status: 'succeeded', started_at: '2026-01-02T02:20:00+00:00',
  finished_at: '2026-01-02T02:20:03+00:00', source_hash: 'abcdef0123456789',
  counts: { dirs_create: 1, copy_create: 3, copy_update: 1, strm_create: 1, strm_update: 2, files_unchanged: 20, removed_files: 2, removed_dirs: 1, conflict_roots: 0, cleanup_roots: 2, total_changes: 8 },
  error: '', trashed: 2,
};
const syncState = {
  mappings: [syncMapping], runs: [syncRun],
  defaults: { settle_seconds: 20, enabled: true, auto_sync: true, retention_days: 30, trash_dir: '.purifier-sync-trash' },
  watcher: { running: true, poll_seconds: 5 },
};
const syncPlan = {
  mapping_id: 1, source: syncMapping.source_path, target: syncMapping.target_path, source_hash: 'newhash',
  counts: { dirs_create: 1, copy_create: 3, copy_update: 1, strm_create: 1, strm_update: 2, files_unchanged: 20, removed_files: 2, removed_dirs: 1, conflict_roots: 0, cleanup_roots: 2, total_changes: 8 },
  writes: [
    { action: 'update', kind: 'strm', target: '妻之味/水户香奈/JUL-731/JUL-731.strm', source: '妻之味/水户香奈/JUL-731/JUL-731.mp4' },
    { action: 'update', kind: 'copy', target: '妻之味/水户香奈/JUL-731/JUL-731.nfo', source: '妻之味/水户香奈/JUL-731/JUL-731.nfo' },
    { action: 'create', kind: 'copy', target: '妻之味/水户香奈/JUL-731/cover.jpg', source: '妻之味/水户香奈/JUL-731/cover.jpg' },
  ],
  removals: [
    { path: '妻之味/水户香奈/JUL-731 旧文件夹', reason: 'extra', kind: 'target_extra' },
    { path: '妻之味/水户香奈/JUL-731 旧文件夹/old.strm', reason: 'extra', kind: 'target_extra' },
  ],
  source_empty: false, empty_source_blocked: false, blocked: false,
  writes_truncated: false, removals_truncated: false, generated_at: '2026-01-02T02:30:00+00:00',
};
const defaultSyncState = {
  loaded: true, loading: false, state: syncState, error: null,
  form: { name: '', source_path: '', target_path: '', settle_seconds: 20, auto_sync: true, enabled: true },
  settles: {}, busy: false,
};

const cases = {
  'overview-empty': { route: 'overview', folder: '', plan: null },
  'overview-loaded': { route: 'overview', folder: 'D:\\Media\\Library', plan, history: historyBatches },
  'overview-rules': { route: 'overview', folder: '', settings: { options: { clean_prefix: false, remove_hhb: true, pad_digits: true, clean_decorations: false }, rules, last_folder: '', scope: 'files', recursive: false } },
  'workbench-empty': { folder: '' },
  'skeleton': { folder: 'D:\\Media\\Library', loading: true },
  'error-state': { folder: 'D:\\Media\\Library', error: '文件夹不存在: D:\\Media\\Library' },
  'empty-plan': { folder: 'D:\\Media\\Library', plan: { ...plan, rows: [], counts: { total: 0, ok: 0, unchanged: 0, conflict: 0, invalid: 0 } } },
  'workbench': { folder: 'D:\\Media\\Library', plan, recursive: false },
  'workbench-recursive': { folder: 'D:\\Media\\Library', plan, recursive: true, scope: 'folders' },
  'workbench-loading': { folder: 'D:\\Media\\Library', plan, loading: true },
  'workbench-filter': { folder: 'D:\\Media\\Library', plan, filter: 'issues', search: 'ABP' },
  'workbench-edit': { folder: 'D:\\Media\\Library', plan, editing: { id: 'SSIS00123.chs.srt', value: 'SSIS-123.CHS.srt' } },
  'workbench-manual': { folder: 'D:\\Media\\Library', plan, overrides: { 'custom.mp4': 'My Folder/custom.mp4' } },
  'workbench-errorbanner': { folder: 'D:\\Media\\Library', plan, error: '扫描时出错' },
  'history-loading': { route: 'history', history: null },
  'history-empty': { route: 'history', history: [] },
  'history-error': { route: 'history', history: [], historyError: '读取失败' },
  'history': { route: 'history', history: historyBatches },
  'rules-empty': { route: 'rules', folder: 'D:\\Media\\Library', plan },
  'rules-filled': { route: 'rules', settings: { options: { clean_prefix: false, remove_hhb: true, pad_digits: false, clean_decorations: true }, rules, last_folder: '', scope: 'files', recursive: false }, rulesForm: { kind: 'replace', find: 'foo', replace: 'bar' }, tester: { input: 'SSIS00123.chs.srt', result: { original: 'SSIS00123.chs.srt', target: 'SSIS-123.chs.srt', changed: true, code: 'SSIS-123', notes: ['code'] }, loading: false } },
  'settings': { route: 'settings', migrate: { path: 'D:\\Old', busy: false, result: { already_imported: false, rules_imported: 2, history_entries: 4, batches_created: 1, options_imported: true, warnings: ['一条提示'] }, error: null } },
  'settings-migrated': { route: 'settings', migrate: { path: 'D:\\Old', busy: false, result: { already_imported: true, warnings: [] }, error: null } },
  'settings-error': { route: 'settings', migrate: { path: 'D:\\Nope', busy: false, result: null, error: '旧版目录不存在' } },
  'modal-apply': { folder: 'D:\\Media\\Library', plan, modal: { type: 'apply-confirm' } },
  'modal-apply-busy': { folder: 'D:\\Media\\Library', plan, modal: { type: 'apply-confirm' }, applying: true },
  'modal-undo': { route: 'history', history: historyBatches, modal: { type: 'undo-confirm', batchId: 12, count: 3 } },
  'modal-reset': { route: 'rules', modal: { type: 'reset-rules' } },
  'modal-result-ok': { folder: 'D:\\Media\\Library', plan, modal: { type: 'result', result: { batch_id: 12, renamed: 5, failed: [], skipped: [] } } },
  'modal-result-problem': { folder: 'D:\\Media\\Library', plan, modal: { type: 'result', result: { batch_id: null, renamed: 2, failed: [{ name: 'x.mp4', error: '目标名称已存在' }], skipped: [{ id: 'y.mp4', code: 'conflict' }] } } },
  'picker-loading': { picker: { loading: true, error: null, data: null, roots: [], shortcuts: [], input: '' } },
  'picker-data': { picker: { loading: false, error: null, data: { path: 'D:\\Media\\Library', parent: 'D:\\Media', is_root: false, truncated: false, entries: [{ name: '系列合集', path: 'D:\\Media\\Library\\系列合集' }, { name: 'Old', path: 'D:\\Media\\Library\\Old' }] }, roots: [{ label: 'C:\\', path: 'C:\\' }, { label: 'D:\\', path: 'D:\\' }], shortcuts: [{ label: '主目录', path: 'C:\\Users\\Administrator' }], input: 'D:\\Media\\Library' } },
  'picker-empty': { picker: { loading: false, error: null, data: { path: 'D:\\Media', parent: 'D:\\', is_root: false, truncated: true, entries: [] }, roots: [], shortcuts: [], input: 'D:\\Media' } },
  'picker-error': { picker: { loading: false, error: '文件夹不存在', data: null, roots: [], shortcuts: [], input: 'Z:\\Nope' } },
  'scratch-loading': { route: 'scratch', scratch: { ...defaultScratchState, state: null, scan: null, loaded: false } },
  'scratch-unconfigured': { route: 'scratch', scratch: { ...defaultScratchState, state: { ...scratchState, configured: false, settings: { ...scratchSettings, library_root: '', inbox_paths: [] } }, scan: null, configDraft: { library_root: '', inbox_path: '' } } },
  'scratch-error': { route: 'scratch', scratch: { ...defaultScratchState, scan: null, error: '待归类目录不可用' } },
  'scratch-empty': { route: 'scratch', scratch: { ...defaultScratchState, scan: { ...scratchScan, items: [], total: 0, counts: { ready: 0, needs_category: 0, review: 0, unresolved: 0 } } } },
  'scratch-ready': { route: 'scratch', scratch: defaultScratchState },
  'scratch-revealed': { route: 'scratch', scratch: { ...defaultScratchState, revealed: new Set([scratchItem.id]) } },
  'scratch-editing': { route: 'scratch', scratch: { ...defaultScratchState, editingConfig: true } },
  'scratch-needs-category': { route: 'scratch', scratch: { ...defaultScratchState, scan: { ...scratchScan, items: [{ ...scratchItem, status: 'needs_category', category: '', candidates: [{ ...scratchItem.candidates[0], category: '' }] }], counts: { ready: 0, needs_category: 1, review: 0, unresolved: 0 } } } },
  'scratch-modal-confirm': { route: 'scratch', scratch: defaultScratchState, modal: { type: 'scratch-confirm', itemId: scratchItem.id, actor: '大槻响', category: '妻之味' } },
  'scratch-modal-confirm-new': { route: 'scratch', scratch: defaultScratchState, modal: { type: 'scratch-confirm', itemId: scratchItem.id, actor: '大槻响', category: '新大类' } },
  'scratch-modal-player': { route: 'scratch', scratch: defaultScratchState, modal: { type: 'scratch-player', itemId: scratchItem.id } },
  'scratch-modal-player-revealed': { route: 'scratch', scratch: { ...defaultScratchState, modalRevealed: true }, modal: { type: 'scratch-player', itemId: scratchItem.id } },
  'scratch-modal-image': { route: 'scratch', scratch: defaultScratchState, modal: { type: 'scratch-image', itemId: scratchItem.id } },
  'scratch-modal-undo': { route: 'scratch', scratch: defaultScratchState, modal: { type: 'scratch-undo-confirm', moveId: 8 } },
  'modal-undo-entry': { route: 'history', history: historyBatches, modal: { type: 'undo-entry-confirm', batchId: 12, entryId: 1, source: 'SSIS00123.mp4', target: 'SSIS-123.mp4' } },
  'sync-loading': { route: 'sync', sync: { ...defaultSyncState, state: null } },
  'sync-empty': { route: 'sync', sync: { ...defaultSyncState, state: { ...syncState, mappings: [], runs: [] } } },
  'sync-configured': { route: 'sync', sync: defaultSyncState },
  'sync-baseline': { route: 'sync', sync: { ...defaultSyncState, state: { ...syncState, mappings: [{ ...syncMapping, status: 'baseline_required', last_source_hash: '', last_sync_at: null, last_check_at: '2026-01-02T02:21:00+00:00' }] } } },
  'sync-error': { route: 'sync', sync: { ...defaultSyncState, state: { ...syncState, mappings: [{ ...syncMapping, status: 'error', last_error: '目标目录不可用' }] } } },
  'sync-modal-plan': { route: 'sync', sync: defaultSyncState, modal: { type: 'sync-plan', mappingId: 1, plan: syncPlan } },
  'sync-modal-blocked': { route: 'sync', sync: defaultSyncState, modal: { type: 'sync-plan', mappingId: 1, plan: { ...syncPlan, source_empty: true, empty_source_blocked: true, blocked: true, counts: { ...syncPlan.counts, total_changes: 0, writes: 0 } } } },
  'sync-modal-delete': { route: 'sync', sync: defaultSyncState, modal: { type: 'sync-delete-confirm', mappingId: 1 } },
};

let failed = 0;
for (const [name, patch] of Object.entries(cases)) {
  try {
    const state = makeState(patch);
    const html = renderShell(state);
    if (typeof html !== 'string' || html.length < 200) throw new Error('render too small: ' + html.length);
    if (!html.includes('class="app-frame"')) throw new Error('missing app frame');
    if (/undefined|\[object Object\]|NaN/.test(html)) throw new Error('suspicious token in HTML: ' + (html.match(/.{0,40}(undefined|\[object Object\]|NaN).{0,40}/) || [])[0]);
    writeFileSync(`${outDir}${name}.html`, html);
    console.log(`OK   ${name.padEnd(22)} ${html.length} chars`);
  } catch (error) {
    failed += 1;
    console.log(`FAIL ${name}: ${error.message}`);
  }
}

// Pure helper checks
const s = makeState({ folder: 'D:', plan, excluded: new Set(['SSIS00123.chs.srt']) });
console.log('included rows (expect 4 of 5 ok):', includedRows(s).length);
console.log('filtered issues:', filteredRows(makeState({ plan, filter: 'issues' })).length);
console.log('filtered changed+search:', filteredRows(makeState({ plan, filter: 'changed', search: 'abp' })).length);
console.log('failed cases:', failed);
process.exit(failed ? 1 : 0);
