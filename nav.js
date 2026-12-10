/* Post menu (click the N/30 in a post title) and the home page filter. */
(function () {
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  // Home page filter
  var input = document.querySelector('.filter');
  if (input) {
    var items = [].slice.call(document.querySelectorAll('.post-list li'));
    var none = document.querySelector('.no-match');
    input.addEventListener('input', function () {
      var q = input.value.trim().toLowerCase(), shown = 0;
      items.forEach(function (li) {
        var hit = !q || q.split(/\s+/).every(function (w) { return li.getAttribute('data-search').indexOf(w) !== -1; });
        li.hidden = !hit; if (hit) shown++;
      });
      if (none) none.hidden = shown !== 0;
    });
    var sort = document.querySelector('.sort'), list = document.querySelector('.post-list');
    if (sort && list) sort.addEventListener('change', function () {
      var k = sort.value;
      if (k !== 'old' && k !== 'new' && k !== 'long' && k !== 'short') k = 'old';
      var key = k === 'new' || k === 'old' ? 'data-n' : 'data-words', dir = k === 'old' || k === 'short' ? 1 : -1;
      items.slice().sort(function (a, b) { return dir * (+a.getAttribute(key) - +b.getAttribute(key)); })
        .forEach(function (li) { list.appendChild(li); });
      sort.value = k;
      document.documentElement.setAttribute('data-home-sort', k);
      try { localStorage.setItem('home-sort', k); } catch (e) {}
    });
    var sortBtn = document.querySelector('.sort-btn');
    var sortWrap = document.querySelector('.sort-wrap');
    if (sort && sortBtn && sortWrap) {
      var sortMenu = document.createElement('div');
      sortMenu.className = 'sort-menu';
      sortMenu.setAttribute('role', 'menu');
      sortMenu.setAttribute('aria-label', 'Sort');
      [].forEach.call(sort.options, function (opt) {
        var b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('role', 'menuitemradio');
        b.setAttribute('data-value', opt.value);
        b.innerHTML = '<svg class="sort-check" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5 6.5 11.5 12.5 4.5"/></svg><span>' + opt.text + '</span>';
        sortMenu.appendChild(b);
      });
      sortWrap.appendChild(sortMenu);
      function syncSortUi() {
        var k = sort.value;
        [].forEach.call(sortMenu.querySelectorAll('[data-value]'), function (b) {
          b.setAttribute('aria-checked', b.getAttribute('data-value') === k ? 'true' : 'false');
        });
      }
      function closeSort() {
        sortMenu.classList.remove('open');
        sortBtn.setAttribute('aria-expanded', 'false');
      }
      function openSort() {
        syncSortUi();
        sortMenu.classList.add('open');
        sortBtn.setAttribute('aria-expanded', 'true');
        var cur = sortMenu.querySelector('[aria-checked="true"]') || sortMenu.querySelector('button');
        if (cur) cur.focus();
      }
      syncSortUi();
      sortBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        sortMenu.classList.contains('open') ? closeSort() : openSort();
      });
      sortMenu.addEventListener('click', function (e) {
        var b = e.target.closest('[data-value]');
        if (!b) return;
        e.preventDefault();
        var k = b.getAttribute('data-value');
        if (sort.value !== k) {
          sort.value = k;
          sort.dispatchEvent(new Event('change'));
        }
        syncSortUi();
        closeSort();
        sortBtn.focus();
      });
      document.addEventListener('click', function (e) {
        if (sortMenu.classList.contains('open') && !sortWrap.contains(e.target)) closeSort();
      });
      sortWrap.addEventListener('keydown', function (e) {
        if (!sortMenu.classList.contains('open')) return;
        var btns = [].slice.call(sortMenu.querySelectorAll('button'));
        var i = btns.indexOf(document.activeElement);
        if (e.key === 'Escape') { e.preventDefault(); closeSort(); sortBtn.focus(); }
        else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault();
          if (i === -1) i = 0;
          i = e.key === 'ArrowDown' ? (i + 1) % btns.length : (i - 1 + btns.length) % btns.length;
          btns[i].focus();
        } else if (e.key === 'Home') { e.preventDefault(); btns[0].focus(); }
        else if (e.key === 'End') { e.preventDefault(); btns[btns.length - 1].focus(); }
      });
    }

    var VIEW_KEY = 'home-view';
    var GRID_SIZES = '(max-width: 35.99rem) calc(50vw - 1.7rem), 13rem';
    var LIST_SIZES = '(max-width: 520px) 84px, 108px';
    var viewBtns = [].slice.call(document.querySelectorAll('.view-btn'));
    var viewGroup = document.querySelector('.view-toggle');
    function currentView() {
      var v = document.documentElement.getAttribute('data-home-view');
      return (v === 'grid' || v === 'tldr') ? v : 'list';
    }
    function applyView(view, save) {
      if (view === 'grid' || view === 'tldr') document.documentElement.setAttribute('data-home-view', view);
      else document.documentElement.removeAttribute('data-home-view');
      viewBtns.forEach(function (b) {
        b.setAttribute('aria-pressed', b.getAttribute('data-view') === view ? 'true' : 'false');
      });
      var sizes = view === 'grid' ? GRID_SIZES : LIST_SIZES;
      [].forEach.call(document.querySelectorAll('.post-list .thumb img'), function (img) {
        img.sizes = sizes;
      });
      if (save) {
        try { localStorage.setItem(VIEW_KEY, view); } catch (e) {}
      }
    }
    applyView(currentView(), false);
    viewBtns.forEach(function (b) {
      b.addEventListener('click', function () { applyView(b.getAttribute('data-view'), true); });
    });
    if (viewGroup) viewGroup.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault();
      var order = viewBtns.map(function (b) { return b.getAttribute('data-view'); });
      var i = order.indexOf(currentView());
      if (i < 0) i = 0;
      var next = order[(i + (e.key === 'ArrowRight' ? 1 : -1) + order.length) % order.length];
      applyView(next, true);
      var focus = viewGroup.querySelector('.view-btn[data-view="' + next + '"]');
      if (focus) focus.focus();
    });
  }

  // Post title menu
  var btn = document.querySelector('.num-menu');
  if (!btn) return;
  var wrap = btn.parentNode, pop = null, dim = null;
  var here = location.pathname.replace(/\/+$/, '').split('/').pop();
  function ensureDim() {
    if (dim) return dim;
    dim = document.createElement('div');
    dim.className = 'num-menu-dim';
    dim.setAttribute('aria-hidden', 'true');
    document.body.appendChild(dim);
    dim.addEventListener('click', function () { close(); });
    return dim;
  }
  var coarse = window.matchMedia('(hover: none), (pointer: coarse)');
  var input2 = null, none2 = null;
  function build(posts) {
    pop = document.createElement('div');
    pop.className = 'num-menu-pop';
    pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-labelledby', 'nm-head');
    pop.innerHTML = '<div class="nm-top"><div class="nm-head" id="nm-head">All meditations</div>' +
      '<input class="nm-filter" type="search" placeholder="Filter by title, number or date" aria-label="Filter meditations" autocomplete="off" spellcheck="false"></div>' +
      '<div class="nm-list">' +
      posts.map(function (p) {
      var cur = p.slug === here;
      var search = (p.n + '/30 ' + p.short + ' ' + p.date).toLowerCase();
      return '<a href="/' + p.slug + '/" data-search="' + esc(search) + '"' + (cur ? ' class="current" aria-current="page"' : '') + '>' +
        '<span class="nm-n">' + p.n + '/30</span><span class="nm-t">' + esc(p.short) + '</span>' +
        '<span class="nm-d">' + esc(p.date.replace(/ \d{4}$/, '')) + ' &middot; ' + p.words.toLocaleString('en') + ' words' +
        (cur ? '<span class="nm-now"> &middot; Current</span>' : '') + '</span></a>';
    }).join('') + '<p class="nm-none" hidden>No matches</p></div>' +
      '<a class="nm-all" href="/">View all on the home page</a>';
    wrap.appendChild(pop);
    input2 = pop.querySelector('.nm-filter');
    none2 = pop.querySelector('.nm-none');
    input2.addEventListener('input', filter);
    input2.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        var first = visible()[0];
        if (first && !first.classList.contains('nm-all')) location.href = first.href;
      } else if (e.key === 'Escape' && input2.value) {
        e.preventDefault(); e.stopPropagation();
        input2.value = ''; filter();
      }
    });
  }
  function filter() {
    var q = input2.value.trim().toLowerCase(), shown = 0;
    [].forEach.call(pop.querySelectorAll('a[data-search]'), function (a) {
      var hit = !q || q.split(/\s+/).every(function (w) { return a.getAttribute('data-search').indexOf(w) !== -1; });
      a.hidden = !hit; if (hit) shown++;
    });
    none2.hidden = shown !== 0;
  }
  function visible() { return [].slice.call(pop.querySelectorAll('a')).filter(function (a) { return !a.hidden; }); }
  function sizePop() {
    if (!pop) return;
    var top = pop.getBoundingClientRect().top;
    if (top > 0) pop.style.setProperty('--nm-max', 'calc(100dvh - ' + Math.round(top) + 'px - 1.25rem)');
  }
  function revealCurrent() {
    var cur = pop.querySelector('a.current');
    if (!cur) return;
    cur.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  function open() {
    if (!pop) return;
    ensureDim();
    dim.classList.add('on');
    wrap.classList.add('open'); btn.setAttribute('aria-expanded', 'true');
    sizePop();
    revealCurrent();
    // desktop: focus the filter; touch: don't pop the keyboard, focus the current post
    if (!coarse.matches && input2) { input2.focus({ preventScroll: true }); return; }
    var c = pop.querySelector('.current') || pop.querySelector('a'); if (c) c.focus({ preventScroll: true });
  }
  function close(focus) {
    wrap.classList.remove('open');
    if (dim) dim.classList.remove('on');
    btn.setAttribute('aria-expanded', 'false');
    if (input2 && input2.value) { input2.value = ''; filter(); }
    if (focus) btn.focus();
  }
  btn.addEventListener('click', function (e) { e.stopPropagation(); wrap.classList.contains('open') ? close() : open(); });
  window.addEventListener('resize', function () { if (wrap.classList.contains('open')) { sizePop(); revealCurrent(); } });
  document.addEventListener('click', function (e) { if (pop && !pop.contains(e.target)) close(); });
  document.addEventListener('keydown', function (e) {
    if (!wrap.classList.contains('open')) return;
    if (e.key === 'Escape') { close(true); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      var links = [input2].concat(visible()), i = links.indexOf(document.activeElement);
      if (i === -1) i = 0;
      i = e.key === 'ArrowDown' ? (i + 1) % links.length : (i - 1 + links.length) % links.length;
      links[i].focus();
    }
  });
  // Shift + ArrowLeft / ArrowRight: previous (older) / next (newer) meditation
  var order = null;
  btn.title = 'All meditations (Shift + \u2190 / \u2192 for previous / next)';
  document.addEventListener('keydown', function (e) {
    if (!order || !e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || e.defaultPrevented) return;
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    var sel = window.getSelection && window.getSelection();
    if (sel && !sel.isCollapsed && String(sel)) return;
    var i = -1;
    for (var k = 0; k < order.length; k++) if (order[k].slug === here) i = k;
    if (i === -1) return;
    var to = order[i + (e.key === 'ArrowLeft' ? -1 : 1)];
    if (!to) return;
    e.preventDefault();
    location.href = '/' + to.slug + '/';
  });

  fetch('/posts.json?v=8ca441c836').then(function (r) { if (!r.ok) throw r; return r.json(); }).then(function (posts) {
    // Oldest (0/30 The Start) at the top, newest at the bottom.
    // Shift+arrows already use this same order (left = previous / older).
    order = posts.slice().sort(function (a, b) { return a.n - b.n; });
    build(order);
  }).catch(function () {});

  // Previous / next line: fade a title only when it actually overflows.
  var pagerTexts = [].slice.call(document.querySelectorAll('.pager-text'));
  function fitPager() {
    pagerTexts.forEach(function (t) { t.classList.toggle('fade', t.scrollWidth > t.clientWidth + 1); });
  }
  if (pagerTexts.length) {
    fitPager();
    if (window.ResizeObserver) new ResizeObserver(fitPager).observe(pagerTexts[0].parentNode.parentNode);
    else window.addEventListener('resize', fitPager);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitPager);
  }

  // Reading position, per post, in localStorage ("pos:<slug>"). Stored as the
  // block at the top of the viewport plus the pixel offset into it (survives
  // small layout changes), with the plain scrollY as a fallback. A #hash in
  // the URL wins; a post never opened before starts at the top.
  var main = document.querySelector('main');
  if (!main || !here) return;
  var KEY = 'pos:' + here;
  try { if ('scrollRestoration' in history) history.scrollRestoration = 'manual'; } catch (e) {}
  function blocks() { return main.querySelectorAll('article > *, main > :not(article):not(.toc)'); }
  function read() { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } }
  var ready = false, userMoved = false, saveT = 0;
  function save() {
    saveT = 0;
    if (!ready) return;
    var y = window.pageYOffset, b = blocks(), i = -1, o = 0;
    if (y > 0) for (var k = 0; k < b.length; k++) {
      var r = b[k].getBoundingClientRect();
      if (r.bottom > 0) { i = k; o = Math.round(-r.top); break; }
    }
    try { localStorage.setItem(KEY, JSON.stringify({ i: i, o: o, y: Math.round(y) })); } catch (e) {}
  }
  function target(p) {
    if (!p || !p.y) return 0;
    var b = blocks()[p.i];
    return b ? b.getBoundingClientRect().top + window.pageYOffset + p.o : p.y;
  }
  var stored = location.hash ? null : read();
  function restore() {
    if (!stored || userMoved) return;
    var y = Math.round(target(stored));
    if (Math.abs(window.pageYOffset - y) > 1) window.scrollTo(0, y);
  }
  ['wheel', 'touchstart', 'keydown', 'mousedown'].forEach(function (ev) {
    window.addEventListener(ev, function () { userMoved = true; }, { passive: true, once: true });
  });
  if (stored) {
    restore();
    // re-apply once layout settles (fonts, images, embeds), unless the reader already moved
    var again = function () { restore(); };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(again);
    if (document.readyState === 'complete') setTimeout(again, 0); else window.addEventListener('load', function () { again(); setTimeout(again, 400); });
  }
  ready = true;
  if (!stored && !location.hash) save();  // mark as opened (at the top)
  window.addEventListener('scroll', function () { if (!saveT) saveT = setTimeout(save, 250); }, { passive: true });
  window.addEventListener('pagehide', save);
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') save(); });
})();
