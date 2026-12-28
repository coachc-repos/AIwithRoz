// ✂️ Cut-out boards (explainer_edit.py; user, 2026-12-18: "look more like it's custom edited ... chalk-like
// drawing pointers to people ... a full screenshot of that person in his environment with an arrow to him").
// What the page adds to a section with class style-board, every frame a function of t:
// - chalk notes (.chalk[data-point]): a hand-drawn arrow from the note to its point, drawn on after the note
//   is written; chalk rings (.chalk-ring): a hand-drawn loop. The runtime's "chalk" animation calls el.__chalk.
// - a person in their surroundings (.photo-spot.env with CFG.edit.pointers[slide]): the surroundings in black
//   and white with a print dot screen, the person in colour over them, both pushing in slowly at different
//   speeds; data-point="person" is the person's head.
(function () {
    'use strict';
    var CFG = window.__EXPLAINER || {}, EDIT = CFG.edit || {}, POINT = EDIT.pointers || {};
    var NS = 'http://www.w3.org/2000/svg';
    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function hash(s) { var h = 2166136261; for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return ((h >>> 0) % 10000) / 10000; }
    function ease(p) { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); }

    // Where a point of an "env" photo is on the frame (the photo covers the frame, centred).
    function envPoint(p, x, y) {
        var k = Math.max(1920 / p.w, 1080 / p.h), w = p.w * k, h = p.h * k;
        return [(1920 - w) / 2 + x * w, (1080 - h) / 2 + y * h];
    }

    var envs = [];
    Array.prototype.forEach.call(document.querySelectorAll('section.slide'), function (sec) {
        var p = POINT[sec.id], spot = sec.querySelector('.photo-spot.env');
        if (spot) sec.classList.add('on-photo');         // (its chalk is light: it lies on a dark picture)
        if (!p || !spot) return;
        spot.classList.add('has-env');
        var back = document.createElement('img'), person = null;
        back.className = 'env-back'; back.alt = ''; back.decoding = 'sync'; back.src = p.back;
        spot.appendChild(back);
        if (p.person) {
            person = document.createElement('img');
            person.className = 'env-person'; person.alt = ''; person.decoding = 'sync'; person.src = p.person;
            spot.appendChild(person);
        }
        var head = p.head ? envPoint(p, p.head[0], p.head[1]) : [960, 420];
        sec.__envHead = head;
        var org = (head[0] / 19.2).toFixed(2) + '% ' + (Math.min(1080, head[1] + 160) / 10.8).toFixed(2) + '%';
        back.style.transformOrigin = org;
        if (person) person.style.transformOrigin = org;
        envs.push({ sec: sec, back: back, person: person, t0: +sec.dataset.t0 || 0, t1: +sec.dataset.t1 || 0 });
    });

    // A wobbly hand-drawn line through the points (a quadratic through a bent middle).
    // (away: a point the line bends away from: the middle of the note, so it does not run over the lettering)
    function arrowPath(x0, y0, x1, y1, seed, away) {
        var dx = x1 - x0, dy = y1 - y0, len = Math.sqrt(dx * dx + dy * dy) || 1;
        var nx = -dy / len, ny = dx / len, bend = (seed > 0.5 ? 1 : -1) * Math.min(90, len * 0.28);
        if (away && ((x0 + x1) / 2 + nx * bend - away[0]) * nx * bend + ((y0 + y1) / 2 + ny * bend - away[1]) * ny * bend < 0) bend = -bend;
        var cx = (x0 + x1) / 2 + nx * bend, cy = (y0 + y1) / 2 + ny * bend;
        // One clean arc (user, 2026-12-19: "make the arrow just an arc (no wiggles)"): the chalk's grain is in the
        // stroke itself, not in the line's path.
        var d = 'M' + x0.toFixed(1) + ' ' + y0.toFixed(1) + 'Q' + cx.toFixed(1) + ' ' + cy.toFixed(1) + ' ' + x1.toFixed(1) + ' ' + y1.toFixed(1);
        // The head: two short strokes back from the tip, along the line's last direction.
        var tx = x1 - (2 * (1 - 0.92) * 0.92 * cx + 0.92 * 0.92 * x1 + (1 - 0.92) * (1 - 0.92) * x0);
        var ty = y1 - (2 * (1 - 0.92) * 0.92 * cy + 0.92 * 0.92 * y1 + (1 - 0.92) * (1 - 0.92) * y0);
        var tl = Math.sqrt(tx * tx + ty * ty) || 1, ux = tx / tl, uy = ty / tl, hl = Math.min(46, Math.max(26, len * 0.14));
        var rot = function (ang) { var cs = Math.cos(ang), sn = Math.sin(ang); return [-(ux * cs - uy * sn) * hl, -(ux * sn + uy * cs) * hl]; };
        var l = rot(0.5), r = rot(-0.5);
        return { line: d, head: 'M' + (x1 + l[0]).toFixed(1) + ' ' + (y1 + l[1]).toFixed(1) + 'L' + x1.toFixed(1) + ' ' + y1.toFixed(1)
                 + 'L' + (x1 + r[0]).toFixed(1) + ' ' + (y1 + r[1]).toFixed(1) };
    }
    function ringPath(w, h, seed) {
        // One and a bit turns of a loop that does not quite close, like a pen circling something.
        var d = '', n = 44, rx = w / 2 - 8, ry = h / 2 - 8, cx = w / 2, cy = h / 2;
        for (var i = 0; i <= n; i++) {
            var f = i / n, ang = -2.2 + f * 6.283 * 1.12, k = 1 + 0.035 * Math.sin(f * 11 + seed * 9) - 0.05 * f;
            d += (i ? 'L' : 'M') + (cx + Math.cos(ang) * rx * k).toFixed(1) + ' ' + (cy + Math.sin(ang) * ry * k).toFixed(1);
        }
        return d;
    }
    function pen(path, p) {
        var len = path.__len;
        if (len == null) { try { len = path.getTotalLength(); } catch (e) { len = 0; } path.__len = len = len || 100; path.setAttribute('stroke-dasharray', len.toFixed(1)); }
        path.setAttribute('stroke-dashoffset', (len * (1 - clamp(p, 0, 1))).toFixed(1));
        path.style.visibility = p > 0 ? 'inherit' : 'hidden';       // (never 'visible': a 3D scene hides the slides under it)
    }
    function svgFor(sec) {
        if (sec.__chalkSvg) return sec.__chalkSvg;
        var svg = document.createElementNS(NS, 'svg');
        svg.setAttribute('class', 'chalk-ink');
        svg.setAttribute('viewBox', '0 0 1920 1080');
        sec.appendChild(svg);
        sec.__chalkSvg = svg;
        return svg;
    }
    // Chalk, not a marker (user, 2026-12-19: "should look more like chalk (not so smooth and filled in)"): each
    // stroke gets rough edges and the small bare specks a stick of chalk leaves on a board. The grain is a seeded
    // noise, so every frame of a render shows the same specks. One filter a stroke, over the stroke's own box.
    var chalkN = 0;
    function mk(svg, d) {
        var p = document.createElementNS(NS, 'path');
        p.setAttribute('d', d);
        svg.appendChild(p);
        try {
            var b = p.getBBox(), pad = 24, id = 'chalk-grain-' + (chalkN++);
            var defs = svg.querySelector('defs') || svg.insertBefore(document.createElementNS(NS, 'defs'), svg.firstChild);
            var f = document.createElementNS(NS, 'filter');
            f.setAttribute('id', id); f.setAttribute('filterUnits', 'userSpaceOnUse'); f.setAttribute('color-interpolation-filters', 'sRGB');
            f.setAttribute('x', (b.x - pad).toFixed(0)); f.setAttribute('y', (b.y - pad).toFixed(0));
            f.setAttribute('width', (b.width + 2 * pad).toFixed(0)); f.setAttribute('height', (b.height + 2 * pad).toFixed(0));
            f.innerHTML = '<feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="' + (7 + chalkN) + '" result="n"/>'
                + '<feDisplacementMap in="SourceGraphic" in2="n" scale="3" xChannelSelector="R" yChannelSelector="G" result="rough"/>'
                + '<feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -3.4 2.25" result="grain"/>'
                + '<feComposite in="rough" in2="grain" operator="in"/>';
            defs.appendChild(f);
            p.setAttribute('filter', 'url(#' + id + ')');
        } catch (e) { /* no filter: a plain stroke */ }
        return p;
    }
    // The note's box on the frame, from the layout (not from a transform that is mid-animation).
    function boxOf(el, sec) {
        var x = 0, y = 0, n = el;
        while (n && n !== sec) { x += n.offsetLeft; y += n.offsetTop; n = n.offsetParent; }
        return { x: x, y: y, w: el.offsetWidth, h: el.offsetHeight };
    }
    function build(el) {
        var sec = el.closest('section.slide');
        if (!sec || !el.offsetWidth) return false;
        var seed = hash((el.textContent || '') + (el.getAttribute('style') || ''));
        if (el.classList.contains('chalk-ring')) {
            var sv = document.createElementNS(NS, 'svg');
            sv.setAttribute('class', 'chalk-ink');
            sv.setAttribute('viewBox', '0 0 ' + el.offsetWidth + ' ' + el.offsetHeight);
            el.appendChild(sv);
            el.__parts = { ring: mk(sv, ringPath(el.offsetWidth, el.offsetHeight, seed)) };
            return true;
        }
        var raw = String(el.getAttribute('data-point') || '').trim(), to = null;
        if (raw === 'person') to = sec.__envHead ? [sec.__envHead[0], sec.__envHead[1] + 30] : null;
        else { var m = raw.split(/[\s,]+/).map(Number); if (m.length >= 2 && isFinite(m[0]) && isFinite(m[1])) to = [m[0], m[1]]; }
        el.__parts = {};
        if (!to) return true;
        var b = boxOf(el, sec), cx = b.x + b.w / 2, cy = b.y + b.h / 2;
        // It leaves the note from the side that faces the point, a little off the lettering.
        var dx = to[0] - cx, dy = to[1] - cy, from;
        if (Math.abs(dx) * b.h > Math.abs(dy) * b.w) from = [cx + (dx > 0 ? 1 : -1) * (b.w / 2 + 14), cy + clamp(dy * 0.2, -b.h * 0.3, b.h * 0.3)];
        else from = [cx + clamp(dx * 0.5, -b.w * 0.42, b.w * 0.42), cy + (dy > 0 ? 1 : -1) * (b.h / 2 + 16)];
        // ... and stops short of the point, so the head does not cover what it points at.
        var ddx = to[0] - from[0], ddy = to[1] - from[1], dl = Math.sqrt(ddx * ddx + ddy * ddy) || 1, stop = Math.min(26, dl * 0.2);
        var tip = [to[0] - ddx / dl * stop, to[1] - ddy / dl * stop];
        if (dl < 40) return true;
        var a = arrowPath(from[0], from[1], tip[0], tip[1], seed, [cx, cy]), svg = svgFor(sec);
        el.__parts = { line: mk(svg, a.line), head: mk(svg, a.head) };
        return true;
    }
    Array.prototype.forEach.call(document.querySelectorAll('section.style-board .chalk, section.style-board .chalk-ring, section.slide .photo-spot.env ~ .chalk'), function (el) {
        // p: how far the mark is drawn (0..1, after the lettering is on); on: its time has come.
        el.__chalk = function (p, on) {
            if (!el.__parts && !build(el)) return;
            var q = el.__parts || {};
            if (q.ring) { pen(q.ring, on ? ease(p) : 0); return; }
            if (q.line) pen(q.line, on ? ease(clamp(p / 0.78, 0, 1)) : 0);
            if (q.head) pen(q.head, on ? ease(clamp((p - 0.74) / 0.26, 0, 1)) : 0);
        };
        // A note with no animation of its own is there with its slide, arrow and all.
        if (!/\bchalk\b/.test(el.getAttribute('data-anim') || '')) el.__chalkStill = true;
    });

    // ---- Torn paper (user, 2026-12-20, with a reference frame: "This is what torn paper edges should look like").
    // Every cut-out is a piece of paper torn out by hand: its edge wanders in and out in slow waves with a fine,
    // uneven tooth and a few deeper nicks, and a paler fringe of torn fibre shows just outside it. A photo and a
    // footage cut-out lie on a larger torn sheet of kraft paper, turned a little, with two strips of masking tape
    // over the top corners. The edge is the same every time (seeded by the slide and the cut-out's place), so the
    // preview and the render match. The paper is drawn OUTSIDE the cut-out's box: the box keeps its size, so a
    // footage clip laid over it in the render still fits, and the torn edge shows round it.
    function rng(seed) {                 // (mulberry32)
        var a = Math.floor(hash(seed) * 4294967295) >>> 0;
        return function () {
            a = (a + 0x6D2B79F5) >>> 0;
            var t = Math.imul(a ^ (a >>> 15), 1 | a);
            t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }
    // A torn outline for a w x h sheet, as a clip-path polygon: `amp` px is how far the tear wanders in.
    function tornPolygon(w, h, seed, amp) {
        var r = rng(seed), pts = [], step = 7;
        function side(len, put) {
            var n = Math.max(4, Math.round(len / step)), wave = [], mid = [], k, waves = Math.max(2, Math.round(len / 110)),
                mids = Math.max(3, Math.round(len / 30));
            for (k = 0; k <= waves + 1; k++) wave.push(r());
            for (k = 0; k <= mids + 1; k++) mid.push(r());
            function at(list, f) { var i0 = Math.floor(f), m = f - i0; m = m * m * (3 - 2 * m); return list[i0] * (1 - m) + list[i0 + 1] * m; }
            for (k = 0; k < n; k++) {
                var u = k / n;
                // the slow wander of a hand tear, the scallops where the paper gave way, and a little fibre tooth
                var d = amp * (0.5 * at(wave, u * waves) + 0.36 * at(mid, u * mids) + 0.14 * r());
                if (r() < 0.03) d += amp * (0.4 + 0.6 * r());                     // a nick now and then
                put(u * len + (r() - 0.5) * step * 0.7, d);
            }
        }
        side(w, function (x, d) { pts.push([clamp(x, 0, w), d]); });
        side(h, function (y, d) { pts.push([w - d, clamp(y, 0, h)]); });
        side(w, function (x, d) { pts.push([clamp(w - x, 0, w), h - d]); });
        side(h, function (y, d) { pts.push([d, clamp(h - y, 0, h)]); });
        return 'polygon(' + pts.map(function (q) { return q[0].toFixed(1) + 'px ' + q[1].toFixed(1) + 'px'; }).join(',') + ')';
    }
    function sheet(cut, cls, w, h, out, seed, amp, color, extra) {
        var el = document.createElement('i'), b = cut.__bw, bt = cut.__bw;
        el.className = 'torn ' + cls; el.setAttribute('aria-hidden', 'true');
        el.style.cssText = 'left:' + (-b - out) + 'px;top:' + (-bt - out) + 'px;width:' + (w + 2 * out) + 'px;height:' + (h + 2 * out) + 'px;'
            + (color ? 'background-color:' + color + ';' : '') + (extra || '');
        el.style.clipPath = el.style.webkitClipPath = tornPolygon(w + 2 * out, h + 2 * out, seed, amp);
        return el;
    }
    function tear(cut, seed) {
        var w = cut.offsetWidth || parseFloat(cut.style.width) || 0, h = cut.offsetHeight || parseFloat(cut.style.height) || 0;
        if (w < 40 || h < 40 || (cut.__torn && cut.__torn === w + 'x' + h)) return;
        cut.__torn = w + 'x' + h;
        Array.prototype.slice.call(cut.querySelectorAll(':scope > i.torn')).forEach(function (n) { n.remove(); });
        // 📸 A cut-out that is a post's real screenshot (explainer_postshots): a print of it, taped on like a photo.
        // Its picture was the box's own background, which the torn paper covers (user, 2026-12-20, of an empty
        // dark cut-out with "his exact post" pointing at it: "there is no screen shot for the exact post here"):
        // the picture moves onto a layer of its own, over the paper.
        if (!cut.__shot && cut.classList.contains('xpost') && cut.classList.contains('shot') && cut.style.backgroundImage) {
            cut.__shot = true;
            var fill = document.createElement('div');
            fill.className = 'shot-fill';
            fill.style.backgroundImage = cut.style.backgroundImage;
            cut.style.backgroundImage = 'none';
            cut.appendChild(fill);
            cut.classList.add('photo');
        }
        if (!cut.__paper) {              // the paper's own colour, read once, before the box is made clear
            var cs = getComputedStyle(cut), framed = cut.classList.contains('photo') || cut.classList.contains('footage');
            cut.__paper = framed ? cs.borderTopColor : cs.backgroundColor;
            cut.__framed = framed;
            cut.__inside = cs.backgroundColor;                  // (what a photo or a clip lies on, inside the white border)
            cut.__bw = parseFloat(cs.borderTopWidth) || 0;      // (from the style: a section not on screen yet has no layout)
        }
        cut.classList.add('is-torn');
        var parts = [], OUT = cut.__framed ? 12 : 9, turn = (hash(seed + 'turn') - 0.5) * 5;
        if (cut.__framed) {
            var back = 46;               // the kraft sheet under a photo or a clip
            parts.push(sheet(cut, 'shade', w, h, back, seed + 'k', 13, '', 'transform:translate(10px,13px) rotate(' + turn.toFixed(2) + 'deg);'));
            parts.push(sheet(cut, 'kraft-fray', w, h, back + 3, seed + 'kf', 9, '', 'transform:rotate(' + turn.toFixed(2) + 'deg);'));
            parts.push(sheet(cut, 'kraft', w, h, back, seed + 'k', 13, '', 'transform:rotate(' + turn.toFixed(2) + 'deg);'));
            parts.push(sheet(cut, 'shade soft', w, h, OUT, seed + 'p', 8, '', 'transform:translate(5px,7px);'));
        } else {
            parts.push(sheet(cut, 'shade', w, h, OUT, seed + 'p', 8, '', 'transform:translate(10px,13px);'));
        }
        parts.push(sheet(cut, 'fray', w, h, OUT + 4, seed + 'f', 9, cut.__paper));
        parts.push(sheet(cut, 'paper', w, h, OUT, seed + 'p', 8, cut.__paper));
        if (cut.__framed) {              // (the paper lies over the box's own ground: the dark inside is drawn again on it)
            var inside = document.createElement('i');
            inside.className = 'torn inside'; inside.setAttribute('aria-hidden', 'true');
            inside.style.cssText = 'left:0;top:0;right:0;bottom:0;background-color:' + cut.__inside + ';';
            parts.push(inside);
        }
        if (cut.__framed) {
            [-1, 1].forEach(function (sgn) {            // masking tape over the two top corners
                var tape = document.createElement('i'), tw = clamp(w * 0.2, 110, 210), ang = sgn * (38 + 10 * hash(seed + 'tape' + sgn));
                tape.className = 'torn tape'; tape.setAttribute('aria-hidden', 'true');
                tape.style.cssText = 'width:' + tw.toFixed(0) + 'px;height:46px;top:' + (-cut.__bw - OUT - 30) + 'px;'
                    + (sgn < 0 ? 'left:' : 'right:') + (-cut.__bw - OUT - tw * 0.42).toFixed(0) + 'px;transform:rotate(' + ang.toFixed(1) + 'deg);';
                tape.style.clipPath = tape.style.webkitClipPath = tornPolygon(tw, 46, seed + 'tp' + sgn, 4);
                parts.push(tape);
            });
        }
        var first = cut.firstChild;
        parts.forEach(function (n) { cut.insertBefore(n, first); });
    }
    var cuts = [];
    Array.prototype.forEach.call(document.querySelectorAll('section.style-board'), function (sec) {
        Array.prototype.forEach.call(sec.querySelectorAll(':scope > .cut'), function (cut, n) { cuts.push([cut, sec.id + '.' + n]); });
    });
    cuts.forEach(function (c) { tear(c[0], c[1]); });
    if (window.ResizeObserver && cuts.length) {         // a section that was not laid out yet, a cut-out moved or sized in Arrange
        var ro = new ResizeObserver(function (list) {
            list.forEach(function (e) { for (var i = 0; i < cuts.length; i++) if (cuts[i][0] === e.target) tear(cuts[i][0], cuts[i][1]); });
        });
        cuts.forEach(function (c) { ro.observe(c[0]); });
    }

    // 🎞 A footage cut-out holds its footage's first picture, then its last (explainer_edit.still_parts): the frame comes
    // in and leaves with a picture in it, whatever way the scene changes. The clip plays over them in between.
    var STILLS = EDIT.stills || {}, prints = [];
    Array.prototype.forEach.call(document.querySelectorAll('.cut.footage[data-tile]'), function (cut) {
        var st = STILLS[cut.getAttribute('data-tile')];
        if (!st || !st.first || !st.last) return;
        var pics = [st.first, st.last].map(function (src) {
            var im = document.createElement('img');
            im.className = 'tile-still'; im.alt = ''; im.decoding = 'sync'; im.src = src;
            cut.appendChild(im);
            return im;
        });
        cut.classList.add('has-still');
        prints.push({ sec: cut.closest('section.slide'), first: pics[0], last: pics[1], mid: (+st.t0 + +st.t1) / 2 });
    });

    window.XVEdit = {
        on: true,
        place: function (t) {
            for (var n = 0; n < prints.length; n++) {
                var pr = prints[n];
                if (!pr.sec || !pr.sec.classList.contains('on')) continue;
                pr.first.style.visibility = t < pr.mid ? 'inherit' : 'hidden';     // (it goes when its frame goes)
                pr.last.style.visibility = t < pr.mid ? 'hidden' : 'inherit';
            }
            for (var i = 0; i < envs.length; i++) {
                var e = envs[i];
                if (!e.sec.classList.contains('on')) continue;
                var u = clamp((t - e.t0) / Math.max(1, e.t1 - e.t0), 0, 1), push = 1 - Math.pow(1 - u, 1.6);
                // (both at the same size: the person's own grey shape in the surroundings stays hidden behind them)
                e.back.style.transform = 'scale(' + (1.03 + 0.05 * push).toFixed(4) + ')';
                if (e.person) e.person.style.transform = 'scale(' + (1.03 + 0.05 * push).toFixed(4) + ')';
            }
            var still = document.querySelectorAll('section.slide.on .chalk, section.slide.on .chalk-ring');
            for (var j = 0; j < still.length; j++) if (still[j].__chalkStill && still[j].__chalk) {
                var at = still[j].__arrowT || 0;            // (the thing it points at comes in later: runtime.js arrowsAfter)
                still[j].__chalk(at ? clamp((t - at) / 0.3, 0, 1) : 1, t >= at);
            }
        }
    };
})();
