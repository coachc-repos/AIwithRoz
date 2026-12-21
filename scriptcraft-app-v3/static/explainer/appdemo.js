/* 🖥️ Simulated demos (explainer_appdemo.py): a drawn app window that plays like the real product.
   Every frame is a pure function of the video time: seek(t) folds the slide's steps up to t into the
   window's state and draws it. No timers, no dates, no random numbers, so the preview and each render
   worker show the same frame at the same t. */
(function () {
    'use strict';
    var DEMOS = window.__APPDEMOS || [];
    var stage = document.getElementById('stage');
    if (!stage || !DEMOS.length) { window.XVApp = { seek: function () {}, sfx: function () { return []; }, ids: [] }; return; }

    function esc(s) {
        return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/\x3c/g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }
    function c01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
    function ease(p) { p = c01(p); return p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2; }
    function out3(p) { p = c01(p); return 1 - Math.pow(1 - p, 3); }
    function copy(o) { return JSON.parse(JSON.stringify(o)); }
    function isClick(s) { return s.do === 'click' || s.do === 'send'; }

    // ---- the state of the window at local time L (seconds from the slide's start) ----
    function stateAt(d, L) {
        var st = { base: null, over: null, fade: 1, overP: 1, values: {}, focus: null, typing: false, msgs: [],
                   pressed: null, ring: null, toast: null, caption: '', progress: null, hover: null };
        var steps = d.steps;
        for (var i = 0; i < steps.length; i++) {
            var s = steps[i];
            if (s.t > L) break;
            var e = L - s.t, p = c01(e / Math.max(0.001, s.dur));
            if (s.caption) st.caption = s.caption;
            if (s.do === 'screen') {
                var scr = copy(s.screen);
                if (scr.kind === 'form' && scr.over && st.base) { st.over = scr; st.overP = p; }
                else {
                    st.base = scr; st.over = null; st.fade = p; st.values = {}; st.progress = null;
                    st.msgs = (scr.messages || []).map(function (m) { return { from: m.from, name: m.name, text: m.text, done: true }; });
                    st.suggest = (scr.suggestions || []).slice(); st.sugP = 1;
                }
                (scr.fields || []).forEach(function (f) { if (f.value) st.values[f.id] = f.value; });
                st.focus = null; st.typing = false;
            } else if (!st.base) {
                continue;
            } else if (s.do === 'click') {
                if (p < 1) st.hover = e > s.dur * 0.7 ? s.target : st.hover;
                else {
                    if (e < s.dur + 0.16) st.pressed = s.target;
                    var scrn = st.over || st.base;
                    if ((scrn.fields || []).some(function (f) { return f.id === s.target; }) || s.target === 'input') st.focus = s.target;
                    // 📱 a suggested word on the phone's keyboard goes into the message box; 📧 a mail folder turns active
                    var sg = /^sug([123])$/.exec(s.target || '');
                    if (sg && st.base.kind === 'phone' && (st.suggest || [])[+sg[1] - 1]) {
                        var cur = (st.values.input || '').replace(/\s+$/, '');
                        st.values.input = (cur ? cur + ' ' : '') + st.suggest[+sg[1] - 1] + ' ';
                        st.focus = 'input';
                    }
                    if (st.base.kind === 'mail' && (st.base.folders || []).some(function (x) { return x.id === s.target; })) {
                        st.base.folders.forEach(function (x) { x.active = x.id === s.target; });
                    }
                    var side = st.base.sidebar;
                    if (!st.over && side && (side.items || []).some(function (x) { return x.id === s.target; })) {
                        side.items.forEach(function (x) { x.active = x.id === s.target; });
                    }
                }
            } else if (s.do === 'type') {
                var n = Math.round(p * s.text.length);
                st.values[s.target] = s.text.slice(0, n);
                st.focus = s.target; st.typing = p < 1;
            } else if (s.do === 'send') {
                if (p >= 1) {
                    if (e < s.dur + 0.16) st.pressed = 'send';
                    if (st.values.input) st.msgs.push({ from: 'user', text: st.values.input, done: true, born: s.t + s.dur });
                    st.values.input = ''; st.focus = 'input'; st.typing = false;
                }
            } else if (s.do === 'suggest') {
                st.suggest = s.words.slice(); st.sugP = p;
            } else if (s.do === 'reply') {
                var wait = s.wait || 0, ticks = s.ticks || 0, work = s.steps || [];
                var m = { from: 'bot', text: '', steps: [], thinking: e < wait, born: s.t, done: p >= 1 };
                if (work.length) {
                    var per = ticks / work.length;
                    for (var k = 0; k < work.length; k++) {
                        var at = wait + k * per;
                        if (e >= at) m.steps.push({ text: work[k], done: e >= at + per });
                    }
                }
                var body = Math.max(0.001, s.dur - wait - ticks);
                var shown = e < wait + ticks ? 0 : Math.round(c01((e - wait - ticks) / body) * s.text.length);
                // a streamed answer ends on a whole word
                var cut = s.text.slice(0, shown);
                if (shown < s.text.length && shown > 0) { var sp = cut.lastIndexOf(' '); if (sp > 0) cut = cut.slice(0, sp); }
                m.text = cut; m.streaming = shown < s.text.length && !m.thinking;
                st.msgs.push(m);
            } else if (s.do === 'log') {
                var count = Math.min(s.lines.length, Math.floor(e / Math.max(0.001, s.dur / s.lines.length)) + 1);
                var lines = s.lines.slice(0, count);
                if (st.base.kind === 'build') st.base.lines = (st.base.lines || []).concat(lines);
                else {
                    var lastBot = null;
                    for (var q = st.msgs.length - 1; q >= 0; q--) { if (st.msgs[q].from === 'bot') { lastBot = st.msgs[q]; break; } }
                    if (!lastBot) { lastBot = { from: 'bot', text: '', steps: [], done: true, born: s.t }; st.msgs.push(lastBot); }
                    lastBot.log = (lastBot.log || []).concat(lines);
                }
            } else if (s.do === 'add') {
                if (st.base.sidebar) {
                    var item = copy(s.item); item.pop = p;
                    if (item.active) st.base.sidebar.items.forEach(function (x) { x.active = false; });
                    st.base.sidebar.items.push(item);
                }
            } else if (s.do === 'progress') {
                var from = st.progress ? st.progress.pct : 0;
                st.progress = { label: s.label, pct: from + (s.to - from) * p };
            } else if (s.do === 'close') {
                st.over = null; st.focus = null;
            } else if (s.do === 'highlight') {
                if (e < s.dur) st.ring = s.target;
            } else if (s.do === 'toast') {
                if (e < s.dur) st.toast = { text: s.text, p: e / s.dur };
            }
        }
        st.blink = Math.floor(L * 2) % 2 === 0;
        return st;
    }

    // ---- drawing ----
    function cls(st, id, base) {
        return base + (st.pressed === id ? ' ad-press' : '') + (st.hover === id ? ' ad-hover' : '') + (st.ring === id ? ' ad-ring' : '');
    }
    function caret(st, id) {
        if (st.focus !== id) return '';
        return '<i class="ad-caret' + (st.typing || st.blink ? '' : ' ad-off') + '"></i>';
    }
    function field(st, f) {
        var v = st.values[f.id] || '';
        var shown = f.secret ? v.replace(/./g, '•') : esc(v);
        return '<label class="ad-field"><span class="ad-lab">' + esc(f.label) + '</span>'
            + '<span data-k="' + esc(f.id) + '" class="' + cls(st, f.id, 'ad-input' + (f.multiline ? ' ad-multi' : '') + (st.focus === f.id ? ' ad-focus' : '')) + '">'
            + '<span class="ad-val">' + shown + '</span>' + caret(st, f.id) + '</span></label>';
    }
    function button(st, b, extra) {
        return '<span data-k="' + esc(b.id) + '" class="' + cls(st, b.id, 'ad-btn' + (b.primary ? ' ad-primary' : '') + (extra || '')) + '">' + esc(b.label) + '</span>';
    }
    function logo(d, size) {
        var a = d.app;
        if (a.logo) return '<img class="ad-logo" style="width:' + size + 'px;height:' + size + 'px" src="' + a.logo + '" alt="">';
        return '<span class="ad-logo ad-mono" style="width:' + size + 'px;height:' + size + 'px;line-height:' + size + 'px;font-size:' + Math.round(size * 0.56) + 'px">' + esc((a.name || 'A').charAt(0).toUpperCase()) + '</span>';
    }
    function drawSignin(d, st, s) {
        return '<div class="ad-center"><div class="ad-card ad-signin">' + logo(d, 64)
            + '<div class="ad-h1">' + esc(s.heading) + '</div>'
            + (s.fields || []).map(function (f) { return field(st, f); }).join('')
            + '<div class="ad-row">' + (s.buttons || []).map(function (b) { return button(st, b, ' ad-wide'); }).join('') + '</div>'
            + ((s.providers || []).length ? '<div class="ad-or"><span>or</span></div>' + s.providers.map(function (b) { return button(st, b, ' ad-wide ad-ghost'); }).join('') : '')
            + '</div></div>';
    }
    function drawForm(d, st, s) {
        return '<div class="ad-card ad-form">' + (s.heading ? '<div class="ad-h2">' + esc(s.heading) + '</div>' : '')
            + (s.fields || []).map(function (f) { return field(st, f); }).join('')
            + '<div class="ad-row ad-end">' + (s.buttons || []).map(function (b) { return button(st, b, ''); }).join('') + '</div></div>';
    }
    function drawMsg(d, m) {
        if (m.from === 'user') return '<div class="ad-msg ad-user"><div class="ad-bubble">' + esc(m.text) + '</div></div>';
        var h = '<div class="ad-msg ad-bot">' + logo(d, 40) + '<div class="ad-says">';
        (m.steps || []).forEach(function (x) {
            h += '<div class="ad-work' + (x.done ? ' ad-done' : '') + '"><i></i>' + esc(x.text) + '</div>';
        });
        if (m.thinking) h += '<div class="ad-dots"><i></i><i></i><i></i></div>';
        if (m.text) h += '<div class="ad-text">' + esc(m.text) + (m.streaming ? '<i class="ad-caret ad-block"></i>' : '') + '</div>';
        (m.log || []).forEach(function (x) { h += '<div class="ad-work ad-done"><i></i>' + esc(x) + '</div>'; });
        return h + '</div></div>';
    }
    function drawChat(d, st, s) {
        var side = s.sidebar || {}, h = '<div class="ad-chat">';
        if ((side.items || []).length || side.button) {
            h += '<div class="ad-side"><div class="ad-brand">' + logo(d, 36) + '<b>' + esc(d.app.name) + '</b></div>';
            if (side.button) h += button(st, side.button, ' ad-wide ad-ghost ad-new');
            if (side.heading) h += '<div class="ad-sidehead">' + esc(side.heading) + '</div>';
            (side.items || []).forEach(function (x) {
                var pop = x.pop == null ? 1 : out3(x.pop);
                h += '<div data-k="' + esc(x.id) + '" class="' + cls(st, x.id, 'ad-item' + (x.active ? ' ad-active' : '') + (x.pop != null && x.pop < 1 ? ' ad-fresh' : ''))
                    + '" style="opacity:' + pop.toFixed(3) + ';transform:translateX(' + ((1 - pop) * -24).toFixed(1) + 'px)">' + esc(x.label) + '</div>';
            });
            h += '</div>';
        }
        h += '<div class="ad-main">' + (s.title ? '<div class="ad-title">' + esc(s.title) + '</div>' : '') + '<div class="ad-thread"><div class="ad-msgs">';
        if (!st.msgs.length) h += '<div class="ad-empty">' + logo(d, 84) + '<div>' + esc(s.title || d.app.name) + '</div></div>';
        st.msgs.forEach(function (m) { h += drawMsg(d, m); });
        h += '</div></div>';
        if (st.progress) h += drawProgress(st.progress);
        var v = st.values.input || '';
        h += '<div class="ad-composer"><span data-k="input" class="' + cls(st, 'input', 'ad-box' + (st.focus === 'input' ? ' ad-focus' : '')) + '">'
            + (v ? '<span class="ad-val">' + esc(v) + '</span>' : (st.focus === 'input' ? '' : '<span class="ad-ph">' + esc(s.placeholder) + '</span>')) + caret(st, 'input') + '</span>'
            + '<span data-k="send" class="' + cls(st, 'send', 'ad-send' + (v ? ' ad-ready' : '')) + '"><svg viewBox="0 0 24 24"><path d="M12 19V6M6 11l6-6 6 6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg></span></div>';
        return h + '</div></div>';
    }
    function drawProgress(pr) {
        return '<div class="ad-progress"><div class="ad-plab"><span>' + esc(pr.label || '') + '</span><b>' + Math.round(pr.pct) + '%</b></div><div class="ad-track"><i style="width:' + pr.pct.toFixed(2) + '%"></i></div></div>';
    }
    function drawBuild(d, st, s) {
        var h = '<div class="ad-build">';
        if ((s.files || []).length) {
            h += '<div class="ad-files"><div class="ad-sidehead">Files</div>' + s.files.map(function (f) { return '<div class="ad-file">' + esc(f) + '</div>'; }).join('') + '</div>';
        }
        h += '<div class="ad-main"><div class="ad-title">' + esc(s.title || 'Build') + '</div><div class="ad-thread"><div class="ad-msgs ad-log">';
        (s.lines || []).forEach(function (x) { h += '<div class="ad-work ad-done"><i></i>' + esc(x) + '</div>'; });
        h += '</div></div>' + (st.progress ? drawProgress(st.progress) : '') + '</div></div>';
        return h;
    }
    function drawSite(d, st, s) {
        var h = '<div class="ad-site"><div class="ad-sitebar"><b>' + esc(s.title || '') + '</b><span class="ad-nav">'
            + (s.nav || []).map(function (n, i) { return '<span' + (i === 0 ? ' class="ad-on"' : '') + '>' + esc(n) + '</span>'; }).join('') + '</span></div>';
        h += '<div class="ad-sitebody">' + (s.heading ? '<div class="ad-h1">' + esc(s.heading) + '</div>' : '') + '<div class="ad-cards">';
        (s.cards || []).forEach(function (c) {
            h += '<div data-k="' + esc(c.id) + '" class="' + cls(st, c.id, 'ad-tile') + '"><b>' + esc(c.title) + '</b>' + (c.text ? '<span>' + esc(c.text) + '</span>' : '') + '</div>';
        });
        return h + '</div>' + (st.progress ? drawProgress(st.progress) : '') + '</div></div>';
    }
    function drawTable(d, st, s) {
        var h = '<div class="ad-site"><div class="ad-sitebody">' + (s.title ? '<div class="ad-h1">' + esc(s.title) + '</div>' : '') + '<div class="ad-table">';
        if ((s.columns || []).length) h += '<div class="ad-tr ad-th">' + s.columns.map(function (c) { return '<span>' + esc(c) + '</span>'; }).join('') + '</div>';
        (s.rows || []).forEach(function (r) { h += '<div class="ad-tr">' + r.map(function (c) { return '<span>' + esc(c) + '</span>'; }).join('') + '</div>'; });
        return h + '</div></div></div>';
    }
    // 📱 A text-message thread on a phone, and 📧 an email app (user, 2026-12-18: "when it should show an email
    // application it should look like an actual email application or if it is a text app like iphone it should
    // look like an iphone screen with messages"): drawn like the real things, with the same ids to click and type in.
    var KEYS = ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'];
    function drawPhone(d, st, s) {
        var v = st.values.input || '', typing = st.typing && st.focus === 'input', last = typing ? v.slice(-1).toUpperCase() : '';
        var h = '<div class="ad-phone"><div class="ad-ph-top"><span>9:41</span><span class="ad-ph-island"></span><span class="ad-ph-stat"><i class="ad-ph-sig"></i><i class="ad-ph-wifi"></i><i class="ad-ph-bat"></i></span></div>'
            + '<div class="ad-ph-head"><span class="ad-ph-back">‹</span><span class="ad-ph-who"><span class="ad-ph-av">' + esc((s.title || 'M').charAt(0).toUpperCase()) + '</span><b>' + esc(s.title) + '</b>'
            + (s.subtitle ? '<small>' + esc(s.subtitle) + '</small>' : '') + '</span><span class="ad-ph-cam"></span></div><div class="ad-ph-thread"><div class="ad-ph-msgs">';
        st.msgs.forEach(function (m, i) {
            var me = m.from === 'user', fresh = m.born != null;
            h += '<div class="ad-ph-row' + (me ? ' ad-me' : '') + (fresh ? ' ad-fresh' : '') + '">' + (!me && m.name ? '<small>' + esc(m.name) + '</small>' : '')
                + '<span class="ad-ph-bub">' + esc(m.text) + '</span>' + (me && i === st.msgs.length - 1 && fresh ? '<em>Delivered</em>' : '') + '</div>';
        });
        h += '</div></div><div class="ad-ph-compose"><span class="ad-ph-plus">+</span><span data-k="input" class="' + cls(st, 'input', 'ad-ph-box') + '">'
            + (v ? '<span class="ad-val">' + esc(v) + '</span>' : '<span class="ad-ph">' + esc(s.placeholder) + '</span>') + caret(st, 'input') + '</span>'
            + '<span data-k="send" class="' + cls(st, 'send', 'ad-ph-send' + (v.trim() ? ' ad-ready' : '')) + '">↑</span></div>';
        var sug = st.suggest || [], sp = out3(st.sugP == null ? 1 : st.sugP);
        h += '<div class="ad-ph-sugs">' + [0, 1, 2].map(function (i) {
            return '<span data-k="sug' + (i + 1) + '" class="' + cls(st, 'sug' + (i + 1), 'ad-ph-sug') + '" style="opacity:' + (sug[i] ? sp.toFixed(3) : '0') + '">' + esc(sug[i] || '') + '</span>';
        }).join('') + '</div><div class="ad-ph-keys">';
        KEYS.forEach(function (row, r) {
            h += '<div class="ad-ph-krow">' + (r === 2 ? '<span class="ad-ph-key ad-wide">⇧</span>' : '')
                + row.split('').map(function (k) { return '<span class="ad-ph-key' + (k === last ? ' ad-down' : '') + '">' + k + '</span>'; }).join('')
                + (r === 2 ? '<span class="ad-ph-key ad-wide">⌫</span>' : '') + '</div>';
        });
        h += '<div class="ad-ph-krow"><span class="ad-ph-key ad-wide">123</span><span class="ad-ph-key ad-space' + (last === ' ' ? ' ad-down' : '') + '">space</span><span class="ad-ph-key ad-wide">return</span></div></div><div class="ad-ph-home"></div></div>';
        return '<div class="ad-phonewrap">' + h + '</div>';
    }
    function drawMail(d, st, s) {
        var h = '<div class="ad-mail"><div class="ad-ml-side"><div class="ad-ml-compose">✎ New message</div>';
        (s.folders || []).forEach(function (f) {
            h += '<div data-k="' + esc(f.id) + '" class="' + cls(st, f.id, 'ad-ml-folder' + (f.active ? ' ad-active' : '')) + '"><span>' + esc(f.label) + '</span>' + (f.count ? '<b>' + esc(String(f.count)) + '</b>' : '') + '</div>';
        });
        h += (s.account ? '<div class="ad-ml-acct">' + esc(s.account) + '</div>' : '') + '</div><div class="ad-ml-list' + (s.open ? '' : ' ad-full') + '"><div class="ad-ml-search">Search mail</div><div class="ad-ml-head">' + esc(s.heading)
            + '<small>' + (s.rows || []).length + ' message' + ((s.rows || []).length === 1 ? '' : 's') + '</small></div>' + (s.notice ? '<div class="ad-ml-notice">' + esc(s.notice) + '</div>' : '');
        (s.rows || []).forEach(function (r) {
            h += '<div data-k="' + esc(r.id) + '" class="' + cls(st, r.id, 'ad-ml-row' + (r.unread ? ' ad-unread' : '') + (s.open && s.open.subject === r.subject ? ' ad-active' : '')) + '"><i></i><span class="ad-ml-from">' + esc(r.from) + '</span><span class="ad-ml-time">' + esc(r.time) + '</span>'
                + '<span class="ad-ml-subj">' + esc(r.subject) + '</span><span class="ad-ml-prev">' + esc(r.preview) + '</span></div>';
        });
        h += '</div>';
        if (s.open) {
            h += '<div class="ad-ml-read"><div class="ad-ml-tools"><span>↩ Reply</span><span>↪ Forward</span><span>🗑 Delete</span><span>⚑ Junk</span></div><h3>' + esc(s.open.subject) + '</h3><div class="ad-ml-meta"><span class="ad-ph-av">' + esc((s.open.from || 'M').charAt(0).toUpperCase())
                + '</span><b>' + esc(s.open.from) + '</b><small>' + esc(s.open.time) + '</small></div><p>' + esc(s.open.body) + '</p></div>';
        }
        return h + '</div>';
    }
    function drawScreen(d, st, s) {
        if (s.kind === 'phone') return drawPhone(d, st, s);
        if (s.kind === 'mail') return drawMail(d, st, s);
        if (s.kind === 'signin') return drawSignin(d, st, s);
        if (s.kind === 'chat') return drawChat(d, st, s);
        if (s.kind === 'form') return '<div class="ad-center">' + drawForm(d, st, s) + '</div>';
        if (s.kind === 'build') return drawBuild(d, st, s);
        if (s.kind === 'site') return drawSite(d, st, s);
        if (s.kind === 'table') return drawTable(d, st, s);
        return '';
    }
    function html(d, st) {
        if (!st.base) return '';
        if (st.base.kind === 'phone') {         // a phone has no browser bar around it
            var ph = '<div class="ad-body ad-nobar"><div class="ad-screen" style="opacity:' + out3(st.fade).toFixed(3) + '">' + drawScreen(d, st, st.base) + '</div>';
            if (st.toast) {
                var tq = Math.min(c01(st.toast.p / 0.12), c01((1 - st.toast.p) / 0.15));
                ph += '<div class="ad-toast" style="opacity:' + tq.toFixed(3) + '">' + esc(st.toast.text) + '</div>';
            }
            return ph + '</div>';
        }
        var url = (st.base.kind === 'site' && st.base.url) || d.app.url || '';
        var h = '<div class="ad-bar"><span class="ad-lights"><i></i><i></i><i></i></span>'
            + '<span class="ad-tab">' + logo(d, 26) + '<span>' + esc(d.app.name) + '</span></span>'
            + (url ? '<span class="ad-url"><svg viewBox="0 0 24 24"><path d="M7 11V8a5 5 0 0110 0v3M6 11h12v9H6z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></svg>' + esc(url) + '</span>' : '')
            + (d.tag ? '<span class="ad-tag">Simulated</span>' : '') + '</div>';
        h += '<div class="ad-body"><div class="ad-screen" style="opacity:' + out3(st.fade).toFixed(3) + '">' + drawScreen(d, st, st.base) + '</div>';
        if (st.over) {
            var p = out3(st.overP);
            h += '<div class="ad-veil" style="opacity:' + p.toFixed(3) + '"></div><div class="ad-over" style="opacity:' + p.toFixed(3)
                + ';transform:translateY(' + ((1 - p) * 26).toFixed(1) + 'px) scale(' + (0.96 + 0.04 * p).toFixed(4) + ')">' + drawForm(d, st, st.over) + '</div>';
        }
        if (st.toast) {
            var tp = Math.min(c01(st.toast.p / 0.12), c01((1 - st.toast.p) / 0.15));
            h += '<div class="ad-toast" style="opacity:' + tp.toFixed(3) + ';transform:translateY(' + ((1 - tp) * -18).toFixed(1) + 'px)">' + esc(st.toast.text) + '</div>';
        }
        return h + '</div>';
    }

    // ---- the DOM, once ----
    var CURSOR = '<svg class="ad-cur" viewBox="0 0 48 48"><polygon points="3,3 3,40 16,28 26,44 33,40 22,24 40,24" fill="#f2f4f8" stroke="#090c12" stroke-width="2.4" stroke-linejoin="round"></polygon></svg>';
    DEMOS.forEach(function (d) {
        var el = document.createElement('div');
        // 🖍️ a cartoon video: the demo is drawn like the cartoon (ink outlines that wobble a little, flat colours, hand lettering)
        // A tweet scene keeps the post: the demo is a quarter-screen inset (ad-inset), with ad-narrow so the
        // chrome fits that box. A full-frame demo stays the wide window.
        var inset = d.window[2] * d.window[3] <= 1920 * 1080 * 0.25;      // (a small window; a half beside a post keeps the full-size chrome)
        el.className = 'sc-appdemo ad-' + (d.toon ? 'light ad-toon' : d.app.theme === 'light' ? 'light' : 'dark')
            + (d.window[2] < 1100 ? ' ad-narrow' : '') + (inset ? ' ad-inset' : '');
        el.setAttribute('data-slide', d.id);
        el.style.setProperty('--ad-accent', d.app.accent || '#4f8cff');
        var w = d.window;
        el.innerHTML = '<div class="ad-win" style="left:' + w[0] + 'px;top:' + w[1] + 'px;width:' + w[2] + 'px;height:' + w[3] + 'px"></div>'
            + '<div class="ad-cap"></div><div class="ad-pulse"></div>' + CURSOR
            + (d.toon ? '<svg width="0" height="0" style="position:absolute"><filter id="adwob-' + d.id + '" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency="0.018" numOctaves="2" seed="7" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G"/></filter></svg>' : '');
        if (d.toon) el.style.setProperty('--ad-wob', 'url(#adwob-' + d.id + ')');
        if (d.caption) {
            var c = el.querySelector('.ad-cap');
            c.style.left = d.caption[0] + 'px'; c.style.top = d.caption[1] + 'px'; c.style.width = d.caption[2] + 'px';
        }
        stage.appendChild(el);
        d.el = el; d.win = el.querySelector('.ad-win'); d.cap = el.querySelector('.ad-cap');
        d.cur = el.querySelector('.ad-cur'); d.pulse = el.querySelector('.ad-pulse');
        d.clicks = d.steps.filter(isClick);
        d.pts = null; d.last = null; d.lastCap = null;
        d.home = [w[0] + w[2] * 0.66, w[1] + w[3] * 0.62];
    });

    function paint(d, L) {
        var h = html(d, stateAt(d, L));
        if (h !== d.last) { d.win.innerHTML = h; d.last = h; }
    }
    // Where each click lands, measured once from the window as it is drawn just before that click.
    function measure(d) {
        var keep = d.el.style.display;
        d.el.style.display = 'block';
        var root = d.el.getBoundingClientRect(), k = (root.width / 1920) || 1;
        d.pts = d.clicks.map(function (s) {
            paint(d, s.t + s.dur - 0.002);
            var id = s.do === 'send' ? 'send' : s.target;
            var hits = d.win.querySelectorAll('[data-k="' + id + '"]');
            var e = hits.length ? hits[hits.length - 1] : null;      // a dialog's field is drawn after the screen under it
            if (!e) return d.home.slice();
            var r = e.getBoundingClientRect();
            if (!r.width || !r.height) return d.home.slice();
            var fx = e.classList.contains('ad-input') || e.classList.contains('ad-box') ? Math.min(0.5, 90 * k / Math.max(1, r.width)) : 0.5;
            return [(r.left + r.width * fx - root.left) / k, (r.top + r.height * 0.55 - root.top) / k];
        });
        d.el.style.display = keep;
        d.last = null;
    }
    function cursorAt(d, L) {
        var pos = d.home, land = null;
        for (var i = 0; i < d.clicks.length; i++) {
            var s = d.clicks[i];
            if (s.t > L) break;
            var from = i ? d.pts[i - 1] : d.home, to = d.pts[i], p = ease((L - s.t) / Math.max(0.001, s.dur));
            pos = [from[0] + (to[0] - from[0]) * p, from[1] + (to[1] - from[1]) * p];
            land = L >= s.t + s.dur ? { at: s.t + s.dur, pos: to } : null;
        }
        return { pos: pos, land: land };
    }

    function seek(t) {
        for (var i = 0; i < DEMOS.length; i++) {
            var d = DEMOS[i], on = t >= d.t0 && t < d.t1;
            if (!on) { if (d.el.style.display !== 'none') d.el.style.display = 'none'; continue; }
            if (!d.pts) measure(d);
            d.el.style.display = 'block';
            var L = t - d.t0, st = stateAt(d, L);
            var h = html(d, st);
            if (h !== d.last) { d.win.innerHTML = h; d.last = h; }
            // The window comes on with the slide, and is still by the first click.
            var inP = out3(L / 0.4);
            d.win.style.opacity = inP.toFixed(3);
            d.win.style.transform = 'translateY(' + ((1 - inP) * 28).toFixed(1) + 'px) scale(' + (0.985 + 0.015 * inP).toFixed(4) + ')';
            var c = cursorAt(d, L);
            d.cur.style.left = c.pos[0].toFixed(1) + 'px'; d.cur.style.top = c.pos[1].toFixed(1) + 'px';
            d.cur.style.opacity = inP.toFixed(3);
            var since = c.land ? L - c.land.at : -1;
            if (since >= 0 && since < 0.36) {
                var pp = since / 0.36;
                d.pulse.style.display = 'block';
                d.pulse.style.left = c.land.pos[0].toFixed(1) + 'px'; d.pulse.style.top = c.land.pos[1].toFixed(1) + 'px';
                d.pulse.style.opacity = (0.75 * (1 - pp)).toFixed(3);
                d.pulse.style.transform = 'scale(' + (0.35 + 0.65 * out3(pp)).toFixed(3) + ')';
                d.cur.style.transform = 'scale(' + (since < 0.12 ? 0.86 : 1) + ')';
            } else {
                d.pulse.style.display = 'none';
                d.cur.style.transform = 'none';
            }
            if (d.caption) {
                if (st.caption !== d.lastCap) { d.cap.textContent = st.caption || ''; d.lastCap = st.caption; }
                d.cap.style.display = st.caption ? 'block' : 'none';
            }
        }
    }

    // The sounds a demo makes: a mouse click where a click lands, keys while letters are typed.
    function sfx() {
        var out = [];
        DEMOS.forEach(function (d) {
            d.steps.forEach(function (s) {
                if (isClick(s)) {
                    var at = d.t0 + s.t + s.dur;
                    if (at < d.t1) out.push({ t: +at.toFixed(3), kind: 'click' });
                } else if (s.do === 'type') {
                    var a = d.t0 + s.t;
                    if (a >= d.t1) return;
                    out.push({ t: +a.toFixed(3), kind: 'typing', dur: +Math.max(0.05, Math.min(s.dur, d.t1 - a)).toFixed(3) });
                    for (var i = 0; i < s.text.length; i++) {
                        var kt = a + (i + 0.5) / s.text.length * s.dur;
                        if (kt >= d.t1) break;
                        var ch = s.text.charAt(i);
                        out.push({ t: +kt.toFixed(3), kind: ch === ' ' ? 'space' : 'key' + (1 + (i * 7 + ch.charCodeAt(0)) % 3) });
                    }
                }
            });
        });
        return out;
    }

    window.XVApp = { seek: seek, sfx: sfx, ids: DEMOS.map(function (d) { return d.id; }),
                     stateAt: function (id, L) { var d = DEMOS.filter(function (x) { return x.id === id; })[0]; return d ? stateAt(d, L) : null; } };
})();
