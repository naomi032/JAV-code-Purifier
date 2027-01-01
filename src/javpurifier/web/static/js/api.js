// Tiny fetch wrapper. The session token is embedded in the page's <meta> tag
// by the local server; every API call sends it as a custom header.

const TOKEN = document.querySelector('meta[name="purifier-token"]')?.getAttribute('content') || '';

export async function api(path, { method = 'GET', body, signal } = {}) {
  const headers = { 'X-Purifier-Token': TOKEN };
  let payload;
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, { method, headers, body: payload, signal, cache: 'no-store' });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    const failure = new Error('无法连接到本地服务，请确认终端中的程序仍在运行。');
    failure.code = 'network';
    throw failure;
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const info = data?.error || {};
    const failure = new Error(info.message || `请求失败（${response.status}）`);
    failure.code = info.code || 'error';
    failure.status = response.status;
    failure.data = info;
    if (response.status === 403 && info.code === 'forbidden') {
      failure.message = '页面会话已失效，请刷新页面后重试。';
    }
    throw failure;
  }
  return data;
}
