// Renders every view state through the real view module to catch template errors.
import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { renderShell, includedRows, filteredRows } from '../src/javpurifier/web/static/js/views.js';

const outDir = fileURLToPath(new URL('../.tmp/rendered/', import.meta.url));
mkdirSync(outDir, { recursive: true });

const options = { clean_prefix: true, remove_hhb: true, pad_digits: true, clean_decorations: true };
const boot = {
  app: 'JAV Code Purifier', version: '3.0.0', data_dir: 'C:/Users/Administrator/AppData/Local/JAVCodePurifier',
  db_path: 'C:/Users/Administrator/AppData/Local/JAVCodePurifier/purifier.db',
};
const mdcxConfig = { home: 'D:\\tools\\mdcx', python: '', sites: ['airav_cc', 'javbus'], proxy: '', timeout: 20, retries: 1 };
const mdcxOk = {
  available: true, home: 'D:\\tools\\mdcx', python: 'D:\\tools\\mdcx\\.venv\\Scripts\\python.exe',
  python_version: '3.13.5', sites: ['airav_cc', 'javbus'], config: mdcxConfig, error: '', issues: [], hints: [],
  known_sites: ['airav_cc', 'javbus', 'jav321', 'javdb'], checked_at: '2026-01-01T00:00:00+00:00',
};
const mdcxOff = {
  available: false, home: '', python: '', python_version: '', sites: ['airav_cc', 'javbus'], config: mdcxConfig,
  error: '未找到 MDCx 目录。请先安装 MDCx，或在设置中填写 MDCx 源码目录。', issues: [], hints: ['准备 MDCx 源码', '在 MDCx 目录执行 uv sync'], known_sites: ['airav_cc', 'javbus'], checked_at: '2026-01-01T00:00:00+00:00',
};
const metadataItems = [
  {
    code: 'SSIS-123', title: 'SSIS-123 示例标题', original_title: 'SSIS-123 示例原标题', actors: ['演员甲', '演员乙'],
    release: '2026-01-15', studio: '示例制作', publisher: '示例发行', series: '示例系列', runtime: '120', score: '4.5',
    tags: ['剧情', '高清'], outline: '这是一段示例简介，用于检查元数据卡片的排版与截断。', sites: ['airav_cc', 'javbus'],
    source: 'airav_cc, javbus', failed_sites: [], fetched_at: '2026-01-01T00:00:00+00:00', cached_at: '2026-01-01T00:00:00+00:00',
  },
  { code: 'ABP-001', title: 'ABP-001 另一部示例作品标题更长一些用于测试溢出省略', actors: ['演员丙'], release: '2025-12-01', studio: '示例制作', tags: [], outline: '', sites: ['airav_cc'], source: 'airav_cc', fetched_at: '2026-01-01T00:00:00+00:00', cached_at: '2025-12-31T00:00:00+00:00' },
];
const scrapeBase = { codes: 'SSIS-123\nABP-001', jobId: null, job: null, jobs: [], cache: metadataItems, cacheCount: metadataItems.length, cacheLoading: false, starting: false, timer: null };
const jobRunning = {
  id: 'abc123def0', status: 'running', codes: ['SSIS-123', 'ABP-001'], sites: ['airav_cc', 'javbus'], total: 2, completed: 1,
  succeeded: 1, failed: 0, created_at: '2026-01-01T00:00:00+00:00', finished_at: null, error: '', cancel_requested: false,
  items: [
    { code: 'SSIS-123', status: 'done', metadata: metadataItems[0], error: '', sites: [] },
    { code: 'ABP-001', status: 'running', metadata: null, error: '', sites: [] },
  ],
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
    rulesForm: { kind: 'replace', find: '', replace: '' },
    tester: { input: 'hhd800.com@SSIS00123.chs.srt', result: null, loading: false },
    migrate: { path: '', busy: false, result: null, error: null },
    mdcx: mdcxOk, mdcxLoading: false, mdcxSaving: false, mdcxConfig,
    mdcxForm: { home: 'D:\\tools\\mdcx', python: '', sites: 'airav_cc, javbus', proxy: '', timeout: 20, retries: 1 },
    scrape: { ...scrapeBase },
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

const cases = {
  'overview-empty': { route: 'overview', folder: '', plan: null },
  'overview-loaded': { route: 'overview', folder: 'D:\\Media\\Library', plan, history: historyBatches, scrape: { ...scrapeBase } },
  'overview-mdcx-off': { route: 'overview', folder: '', mdcx: mdcxOff },
  'overview-mdcx-wait': { route: 'overview', mdcx: null },
  'scrape-unavailable': { route: 'scrape', mdcx: mdcxOff, scrape: { ...scrapeBase, cache: [], cacheCount: 0 } },
  'scrape-available': { route: 'scrape', mdcx: mdcxOk, scrape: { ...scrapeBase } },
  'scrape-running': { route: 'scrape', mdcx: mdcxOk, plan, scrape: { ...scrapeBase, codes: 'SSIS-123\nABP-001', jobId: 'abc123def0', job: jobRunning } },
  'scrape-empty': { route: 'scrape', mdcx: mdcxOk, scrape: { ...scrapeBase, codes: '', cache: [], cacheCount: 0 } },
  'scrape-detect': { route: 'scrape', mdcx: null, mdcxLoading: true, scrape: { ...scrapeBase } },
  'workbench-empty': { folder: '' },
  'skeleton': { folder: 'D:\\Media\\Library', loading: true },
  'error-state': { folder: 'D:\\Media\\Library', error: '文件夹不存在: D:\\Media\\Library' },
  'empty-plan': { folder: 'D:\\Media\\Library', plan: { ...plan, rows: [], counts: { total: 0, ok: 0, unchanged: 0, conflict: 0, invalid: 0 } } },
  'workbench': { folder: 'D:\\Media\\Library', plan, recursive: false },
  'workbench-recursive': { folder: 'D:\\Media\\Library', plan, recursive: true, scope: 'folders' },
  'workbench-loading': { folder: 'D:\\Media\\Library', plan, loading: true },
  'workbench-filter': { folder: 'D:\\Media\\Library', plan, filter: 'issues', search: 'ABP' },
  'workbench-edit': { folder: 'D:\\Media\\Library', plan, editing: { id: 'SSIS00123.chs.srt', value: 'SSIS-123.CHS.srt' } },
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

