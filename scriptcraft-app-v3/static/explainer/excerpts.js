// ✂️ Article excerpts and posts, drawn like a hand-edited video (user, 2026-12-18: "take a screenshot of an
// article and clip some of the screenshots from that article and place it with different sections of the
// article", "for things like tweets, I need to show the tweet kind of blurred out").
//
// Two styles of an article in the middle of the frame, next to the old tilted sheet (runtime.js placeArticle):
//   clips  the page lies blurred and dark behind; the chosen passages are cut out of it as sharp strips,
//          stacked in the middle. The strip being spoken is lit and its lines get the highlighter; the other
//          strips are dimmed, and the lines of a strip that were not chosen are greyed.
//   post   the picture (an X post) sharp in the middle of a black field, pushed in slowly, its key line
//          highlighted when it is spoken. (What follows the post fades out in the picture itself.)
// Everything is a pure function of t, from the article's own payload (explainer_articles.article_runtime):
// {id, style, src, w, h, t0, t1, stroke, accent, lines: [{x,y,w,h,t}], strips: [{x,y,w,h,t,bg,dark,lines,ctx}], back}.
(function () {
    'use strict';
    var W = 1920, H = 1080, MAX_W = 1300, MAX_H = 880, GAP = 30, FIELD = '#04060a';
    var NS = 'http://www.w3.org/2000/svg';
    var root = null, built = '', parts = null;

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function easeOut(p) { p = clamp(p, 0, 1); return 1 - Math.pow(1 - p, 3); }
    function smooth(p) { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); }
    function el(tag, css) { var e = document.createElement(tag); if (css) e.style.cssText = css; return e; }

    // The strips as they lie on the frame: one scale for all (so their type is the same size), widest strip
    // MAX_W wide, a line of type no taller than about 62 px, the whole stack no taller than MAX_H.
    function layout(a) {
        var strips = a.style === 'post' ? [{ x: 0, y: 0, w: 1, h: 1, t: +a.t0, lines: a.lines || [], ctx: [], post: true }] : (a.strips || []);
        var iw = +a.w || 1, ih = +a.h || 1, k = Infinity, lh = [];
        strips.forEach(function (s) {
            k = Math.min(k, MAX_W / (s.w * iw));
            (s.lines || []).forEach(function (ln) { lh.push(ln.h * ih); });
        });
        lh.sort(function (p, q) { return p - q; });
        if (a.style !== 'post' && lh.length) k = Math.min(k, 62 / Math.max(1, lh[lh.length >> 1]));
        if (a.style === 'post') k = Math.min(1180 / iw, 1000 / ih);
        var total = 0;
        strips.forEach(function (s) { total += s.h * ih * k; });
        total += GAP * (strips.length - 1);
        var cap = a.style === 'post' ? 1000 : MAX_H;
        if (total > cap) { k *= (cap - GAP * (strips.length - 1)) / (total - GAP * (strips.length - 1)); total = cap; }
        var y = (H - total) / 2 + (a.style === 'post' ? 0 : 6), out = [];
        strips.forEach(function (s) {
            var w = s.w * iw * k, h = s.h * ih * k;
            out.push({ s: s, x: (W - w) / 2, y: y, w: w, h: h, k: k });
            y += h + GAP;
        });
        return out;
    }

    function build(a, home) {
        if (root && root.parentNode) root.parentNode.removeChild(root);
        root = el('div', 'position:absolute; left:0; top:0; width:' + W + 'px; height:' + H + 'px; overflow:hidden; background:' + (a.style === 'post' ? '#000000' : FIELD) + ';');
        root.id = 'excerpt-layer';
        parts = { back: null, veil: null, stack: null, rows: [] };
        if (a.style === 'clips' && a.back) {
            parts.back = el('img', 'position:absolute; left:0; top:0; width:' + W + 'px; height:' + H + 'px; object-fit:cover; transform-origin:50% 50%;');
            parts.back.alt = '';
            parts.back.src = a.back;
            // (the page behind is anchored where its first strip was cut from)
            var first = (a.strips || [])[0];
            if (first) parts.back.style.objectPosition = '50% ' + clamp((first.y + first.h / 2) * 100, 0, 100).toFixed(1) + '%';
            root.appendChild(parts.back);
        }
        parts.stack = el('div', 'position:absolute; left:0; top:0; width:' + W + 'px; height:' + H + 'px; transform-origin:50% 50%;');
        root.appendChild(parts.stack);
        layout(a).forEach(function (r, i) {
            var s = r.s, iw = +a.w || 1, ih = +a.h || 1;
            var box = el('div', 'position:absolute; left:' + r.x.toFixed(1) + 'px; top:' + r.y.toFixed(1) + 'px; width:' + r.w.toFixed(1) + 'px; height:' + r.h.toFixed(1)
                + 'px; overflow:hidden; border-radius:' + (s.post ? 0 : 16) + 'px; transform-origin:50% 50%;'
                + (s.post ? '' : ' box-shadow:0 0 0 2px rgba(255,255,255,0.16), 0 18px 0 rgba(0,0,0,0.30);'));
            var img = el('img', 'position:absolute; left:' + (-s.x * iw * r.k).toFixed(1) + 'px; top:' + (-s.y * ih * r.k).toFixed(1) + 'px; width:' + (iw * r.k).toFixed(1)
                + 'px; height:' + (ih * r.k).toFixed(1) + 'px; max-width:none;');
            img.alt = '';
            img.src = a.src || '';
            box.appendChild(img);
            var svg = document.createElementNS(NS, 'svg');
            svg.setAttribute('viewBox', '0 0 ' + r.w.toFixed(1) + ' ' + r.h.toFixed(1));
            svg.style.cssText = 'position:absolute; left:0; top:0; width:100%; height:100%;';
            box.appendChild(svg);
            var dim = el('div', 'position:absolute; left:0; top:0; width:100%; height:100%; background:' + FIELD + '; opacity:0;');
            box.appendChild(dim);
            parts.stack.appendChild(box);
            parts.rows.push({ r: r, box: box, svg: svg, dim: dim, i: i });
        });
        home.appendChild(root);
        built = a.id + '|' + a.style;
    }

    // In strip coordinates: where a line of the picture lies.
    function lineBox(a, r, ln) {
        var iw = +a.w || 1, ih = +a.h || 1;
        return { x: (ln.x - r.s.x) * iw * r.k, y: (ln.y - r.s.y) * ih * r.k, w: ln.w * iw * r.k, h: Math.max(8, ln.h * ih * r.k) };
    }

    function place(a, t, home) {
        if (!a || !a.style) { hide(); return; }
        if (built !== a.id + '|' + a.style || !root || root.parentNode !== home) build(a, home);
        root.style.display = 'block';
        var t0 = +a.t0, t1 = +a.t1, stroke = +a.stroke || 1.15, color = a.accent || '#f5b83d';
        var life = clamp((t - t0) / Math.max(0.5, t1 - t0), 0, 1);
        root.style.opacity = (clamp((t - t0) / 0.3, 0, 1) * clamp((t1 - t) / 0.4, 0, 1)).toFixed(3);
        if (parts.back) parts.back.style.transform = 'scale(' + (1.1 + 0.07 * life).toFixed(4) + ')';
        // A slow push in on the whole stack: more on a post, which is alone on its field.
        parts.stack.style.transform = 'scale(' + (1 + (a.style === 'post' ? 0.07 : 0.025) * life).toFixed(4) + ')';
        var rows = parts.rows, n = rows.length;
        for (var i = 0; i < n; i++) {
            var row = rows[i], r = row.r, s = r.s;
            // In, one after the other; the first is there almost at once.
            var u = easeOut((t - (t0 + 0.12 + 0.18 * i)) / 0.6);
            // Lit from its own first words until the next strip's (the first one from the start).
            var from = i === 0 ? -1e9 : +s.t - 0.25, to = i + 1 < n ? +rows[i + 1].r.s.t - 0.25 : 1e9;
            var lit = s.post ? 1 : smooth((t - from) / 0.45) * (1 - smooth((t - to) / 0.45));
            row.box.style.opacity = u.toFixed(3);
            row.box.style.transform = 'translate3d(0,' + ((1 - u) * 70).toFixed(1) + 'px,0) scale(' + (s.post ? 0.94 + 0.06 * u : 0.955 + 0.055 * lit).toFixed(4) + ')';
            row.dim.style.opacity = (0.62 * (1 - lit)).toFixed(3);
            var svg = '';
            var firstCue = Infinity;
            (s.lines || []).forEach(function (ln) { firstCue = Math.min(firstCue, +ln.t); });
            // The lines that were not chosen are greyed once the first chosen one is being marked.
            var grey = isFinite(firstCue) ? 0.58 * smooth((t - firstCue + 0.2) / 0.6) : 0;
            if (grey > 0.001) {
                (s.ctx || []).forEach(function (c) {
                    var b = lineBox(a, r, c);
                    svg += '<rect x="' + (b.x - 6).toFixed(1) + '" y="' + (b.y - b.h * 0.2).toFixed(1) + '" width="' + (b.w + 12).toFixed(1) + '" height="' + (b.h * 1.4).toFixed(1)
                        + '" fill="' + (s.bg || '#ffffff') + '" fill-opacity="' + grey.toFixed(3) + '"/>';
                });
            }
            // The highlighter: a see-through band the height of the line, drawn across it on its words.
            (s.lines || []).forEach(function (ln) {
                if (t < +ln.t) return;
                var b = lineBox(a, r, ln), p = smooth((t - (+ln.t)) / stroke);
                var pad = b.h * 0.16;
                svg += '<rect x="' + (b.x - 8).toFixed(1) + '" y="' + (b.y - pad).toFixed(1) + '" width="' + ((b.w + 16) * p).toFixed(1) + '" height="' + (b.h + pad * 2).toFixed(1)
                    + '" rx="' + (b.h * 0.14).toFixed(1) + '" fill="' + color + '" fill-opacity="' + (s.dark || s.post ? 0.34 : 0.42) + '" style="mix-blend-mode:' + (s.dark || s.post ? 'screen' : 'multiply') + '"/>';
            });
            if (row.__svg !== svg) { row.svg.innerHTML = svg; row.__svg = svg; }
        }
    }

    function hide() {
        if (root) root.style.display = 'none';
    }

    window.XVExcerpts = { place: place, hide: hide, layout: layout };
})();
