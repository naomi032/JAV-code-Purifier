// Formatting and diff helpers shared by the views.

const ESCAPE_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ESCAPE_MAP[ch]);
}

export function fmtBytes(bytes) {
  const value = Number(bytes) || 0;
  if (value < 1024) return `${value} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let size = value / 1024;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size >= 100 ? Math.round(size) : size.toFixed(1)} ${units[index]}`;
}

export function fmtTime(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function parentOf(path) {
  const text = String(path || '').replace(/[\\/]+$/, '');
  const index = Math.max(text.lastIndexOf('/'), text.lastIndexOf('\\'));
  if (index <= 0) return '';
  return text.slice(0, index);
}

export function baseName(path) {
  const text = String(path || '').replace(/[\\/]+$/, '');
  const index = Math.max(text.lastIndexOf('/'), text.lastIndexOf('\\'));
  return index >= 0 ? text.slice(index + 1) : text;
}

// Character-level common prefix/suffix diff. Case-insensitive matching keeps
// case-only renames readable ("abc-123" -> "ABC-123" highlights the change).
export function diffSegments(oldText, newText) {
  const a = String(oldText ?? '');
  const b = String(newText ?? '');
  let prefix = 0;
  const minLength = Math.min(a.length, b.length);
  while (prefix < minLength && a[prefix].toLowerCase() === b[prefix].toLowerCase()) prefix += 1;
  let suffix = 0;
  while (
    suffix < a.length - prefix &&
    suffix < b.length - prefix &&
    a[a.length - 1 - suffix].toLowerCase() === b[b.length - 1 - suffix].toLowerCase()
  ) {
    suffix += 1;
  }
  return {
    // Prefix / suffix are returned separately for both sides: a case-only
    // rename must display the *new* casing in the target column.
    prefix: a.slice(0, prefix),
    prefixNew: b.slice(0, prefix),
    oldMid: a.slice(prefix, a.length - suffix),
    newMid: b.slice(prefix, b.length - suffix),
    suffix: a.slice(a.length - suffix),
    suffixNew: b.slice(b.length - suffix),
  };
}

export const REASON_LABELS = {
  exists: '目标名称已存在',
  duplicate: '多个项目会得到相同名称',
  empty: '名称不能为空',
  whitespace: '名称首尾不能有空白',
  separator: '名称不合法',
  invalid_chars: '包含 \\ / : * ? " < > | 等字符',
  trailing: '名称不能以点或空格结尾',
  reserved: '系统保留名称',
  too_long: '名称超过 255 个字符',
  not_found: '项目已不存在',
  unchanged: '名称未变化',
  missing: '源文件不存在',
  permission: '没有操作权限',
};

export function reasonLabel(code) {
  return REASON_LABELS[code] || String(code || '');
}

export function truncateMiddle(text, max = 56) {
  const value = String(text ?? '');
  if (value.length <= max) return value;
  const head = Math.ceil((max - 1) / 2);
  const tail = Math.floor((max - 1) / 2);
  return `${value.slice(0, head)}…${value.slice(value.length - tail)}`;
}
