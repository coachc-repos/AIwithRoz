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
        var d = '', n = 22;
        for (var i = 0; i <= n; i++) {
            var f = i / n, a = (1 - f) * (1 - f), b = 2 * (1 - f) * f, c = f * f;
            var x = a * x0 + b * cx + c * x1 + Math.sin(f * 13 + seed * 20) * 3.4;
            var y = a * y0 + b * cy + c * y1 + Math.cos(f * 11 + seed * 31) * 3.4;
            d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
        }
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
        path.style.visibility = p > 0 ? 'visible' : 'hidden';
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
                + '<feDisplacementMap in="SourceGraphic" in2="n" scale="4.5" xChannelSelector="R" yChannelSelector="G" result="rough"/>'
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

    window.XVEdit = {
        on: true,
        place: function (t) {
            for (var i = 0; i < envs.length; i++) {
                var e = envs[i];
                if (!e.sec.classList.contains('on')) continue;
                var u = clamp((t - e.t0) / Math.max(1, e.t1 - e.t0), 0, 1), push = 1 - Math.pow(1 - u, 1.6);
                // (both at the same size: the person's own grey shape in the surroundings stays hidden behind them)
                e.back.style.transform = 'scale(' + (1.03 + 0.05 * push).toFixed(4) + ')';
                if (e.person) e.person.style.transform = 'scale(' + (1.03 + 0.05 * push).toFixed(4) + ')';
            }
            var still = document.querySelectorAll('section.slide.on .chalk, section.slide.on .chalk-ring');
            for (var j = 0; j < still.length; j++) if (still[j].__chalkStill && still[j].__chalk) still[j].__chalk(1, true);
        }
    };
})();
