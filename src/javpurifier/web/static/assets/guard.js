// Early boot guard: surface module / runtime errors that would otherwise leave
// the SPA on a blank screen. Loaded as a same-origin classic script.
(function () {
  function show(message) {
    var el = document.getElementById('boot-error');
    if (!el) {
      el = document.createElement('pre');
      el.id = 'boot-error';
      el.style.cssText =
        'position:fixed;left:12px;right:12px;bottom:12px;z-index:9999;margin:0;padding:12px 14px;' +
        'background:#2a1c1e;color:#ffd7db;border:1px solid #f4a5ad;border-radius:10px;' +
        'font:12px/1.6 ui-monospace,Consolas,monospace;white-space:pre-wrap;max-height:45vh;overflow:auto';
      document.body.appendChild(el);
    }
    el.textContent += message + '\n';
  }
  window.addEventListener(
    'error',
    function (event) {
      if (event.target && event.target !== window && event.target.src) {
        show('资源加载失败: ' + event.target.src);
      } else {
        show('JS 错误: ' + (event.message || '') + ' @ ' + (event.filename || '') + ':' + (event.lineno || 0) + ':' + (event.colno || 0));
      }
    },
    true
  );
  window.addEventListener('unhandledrejection', function (event) {
    var reason = event.reason;
    show('未处理的 Promise 错误: ' + ((reason && (reason.stack || reason.message)) || reason));
  });
})();
