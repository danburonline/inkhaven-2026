/* Home export row: copies meditations.txt (every published meditation,
   written by tools/build.py) to the clipboard. The href is the no-JS fallback. */
(function () {
  var link = document.querySelector('a.copy-all');
  if (!link) return;
  var status = document.querySelector('.copy-all-status');
  var label = link.querySelector('.copy-all-label') || link;
  var src = link.getAttribute('href') || '/meditations.txt';
  var idle = label.textContent;
  var idleAria = link.getAttribute('aria-label') || idle;
  var timer = 0, busy = false;
  var ICON_COPY = '<svg class="copy-all-icon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="8" height="8.5" rx="1.5"/><path d="M10.5 3.5V3A1.5 1.5 0 0 0 9 1.5H3.5A1.5 1.5 0 0 0 2 3v6.5A1.5 1.5 0 0 0 3.5 11H4"/></g></svg>';
  var ICON_CHECK = '<svg class="copy-all-icon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M3.2 8.4 6.5 11.6 12.8 4.6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function fetchText() {
    return fetch(src, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.text();
    });
  }
  function legacyCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', ''); ta.setAttribute('aria-hidden', 'true');
    ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
    document.body.appendChild(ta); ta.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
    if (!ok) throw new Error('copy failed');
  }
  function copy() {
    var cb = navigator.clipboard;
    // the text is handed over as a promise, so the copy still counts as part
    // of the click (Safari needs that) while the file downloads
    if (cb && cb.write && window.ClipboardItem) {
      var p = fetchText();
      return cb.write([new ClipboardItem({ 'text/plain': p.then(function (t) { return new Blob([t], { type: 'text/plain' }); }) })]);
    }
    return fetchText().then(function (t) {
      if (cb && cb.writeText) return cb.writeText(t).catch(function () { legacyCopy(t); });
      legacyCopy(t);
    });
  }
  function setIcon(html) {
    var icon = link.querySelector('.copy-all-icon');
    if (icon) icon.outerHTML = html;
  }
  var feedback = link.querySelector('.copy-all-feedback');
  function show(state, text) {
    clearTimeout(timer);
    // Keep the idle label in the layout so the pill does not resize or reflow.
    if (feedback) {
      feedback.textContent = state === 'idle' ? '' : text;
      if (state === 'idle') feedback.setAttribute('aria-hidden', 'true');
      else feedback.removeAttribute('aria-hidden');
    }
    setIcon(state === 'done' ? ICON_CHECK : ICON_COPY);
    link.classList.toggle('done', state === 'done');
    link.classList.toggle('fail', state === 'fail');
    if (status) status.textContent = state === 'idle' ? '' : text;
    if (state === 'idle') link.setAttribute('aria-label', idleAria);
    else link.setAttribute('aria-label', text);
    if (state !== 'idle') timer = setTimeout(function () { show('idle', idle); }, 2500);
  }
  link.addEventListener('click', function (e) {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (busy) return;
    busy = true; link.setAttribute('aria-busy', 'true');
    var done = function () { busy = false; link.removeAttribute('aria-busy'); };
    copy().then(function () { show('done', 'Copied'); done(); },
                function () { show('fail', 'Could not copy'); done(); });
  });
})();
