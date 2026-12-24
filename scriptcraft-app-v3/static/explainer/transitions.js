/* Stylized slide transitions. A pure function of time, so the preview and the
   frame renderer (headless Chrome calling __seek) draw the same frame.
   The effect overlaps both slides. It does not change their text. The wave
   background stays underneath: masks reveal it, and the overlay canvas is
   transparent except for the accent marks.

   Reveals use two inline SVG <mask> elements (one for the incoming slide,
   one for the outgoing slide). Both are drawn from the same shape each
   frame, so the two slides never overlap, and a vector mask needs no image
   decode before the frame is captured. Content units are the element's own
   box, so a clip or demo pane uses the same shape scaled to its size.

   Styles: glitch, paint (ink bleed), warp, pixel, lightleak, burn (film
   burn), shatter (shown as "Strobe wipe": a steady light bar sweeps left to
   right; no flicker). Added 2026-11-25: cube (a 3D cube turn), curl (the old
   slide peels off from the corner), zoom (zoom-through), liquid (a liquid blob
   grows over the frame), lightspeed (a hyperspace jump) and split (slats draw
   away up and down). Added 2026-12-02: slam, the opening's own cut (a fast
   punch-in with a flash and a shockwave; the first slide slams in from the dark).
   Added 2026-12-18 (user: "a couple more transitions, like a camera lens that is
   flipping"; cuts that read as edited by hand): lens (an iris closes to a round lens on
   the old picture, the lens flips over, the new picture is behind it, the iris opens),
   shutter (a camera shutter snaps shut and opens on the new picture, a touch over-exposed)
   and whip (a fast whip pan: both pictures smear sideways as one move).
   xmas (user, 2026-12-18: "a x-mas themed transition"; only where it is picked, never
   automatic): a red ribbon with gold edges sweeps across and the new picture is behind it,
   while snow falls thicker and thicker, gold stars twinkle along the ribbon, then it clears.

   Added 2026-12-20 (the user's transition spec: "add these transitions and make them default in
   additional to the others"): whipy (the whip pan up the frame), tear (a data tear wipe: the edge
   is torn into blocks with split colours and settles with a two-frame jitter), glitchcut (a cut
   inside a few frames of glitch), flythrough (the old picture recedes out of focus, the new one
   comes forward into focus), titlepush (the old picture flies into the lens, the new one settles),
   chevron and chevronl (a solid chevron in the deck's accent colours crosses the frame as the
   matte), iris (two solid circles grow from the centre, the new picture opens inside them),
   softcut (a short blur crossfade), flash (a warm burn of light, the cut under its brightest
   frame), radial (a hard cut inside a few frames of zoom blur), vanish (the old picture shrinks
   to the centre and fades), punch (the old picture is blown up through one of its own panels
   into the new one) and dissolve (a slow cross-dissolve, dealt only between two pictures).

   2026-12-04: zoom, lightspeed, pixel, glitch, warp, burn and split were rebuilt
   (the user, style by style: more detail, more fidelity, more professional). Two
   rules came with that day's other change, a 3D scene's picture taking part as a
   solid canvas styled like a slide (paint() also runs on <canvas> elements):
   - No edge of a picture may show inside the frame. An element is never scaled
     below the frame's size or slid out of it unless a soft mask hides its edge,
     and a filter never pulls in see-through pixels from outside it.
   - A picture behind a reveal mask is not scaled or moved, because its mask
     would move with it and no longer meet the other picture's mask. */
(function () {
    'use strict';
    var W = 1920, H = 1080, TAU = Math.PI * 2;
    var GOLD = [245, 184, 61];
    var RED = [240, 82, 82];
    var BLUE = [76, 141, 255];
    var CYAN = [90, 220, 255];
    var SVGNS = 'http://www.w3.org/2000/svg';
    var svgReady = false;
    var maskPaths = null;

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function strSeed(s) {
        var h = 2166136261;
        s = String(s);
        for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
        return h >>> 0;
    }
    // Integer hash to [0, 1). Exact in every engine, so a frame is the same
    // in the preview and in the renderer.
    function ih(a, b, c) {
        var h = Math.imul((a | 0) ^ 0x9e3779b9, 0x85ebca6b);
        h ^= Math.imul((b | 0) + 0x7f4a7c15, 0xc2b2ae35);
        h = Math.imul(h ^ (h >>> 13), 0x27d4eb2d);
        h ^= Math.imul((c | 0) + 0x165667b1, 0x9e3779b1);
        h = Math.imul(h ^ (h >>> 15), 0x85ebca6b);
        h ^= h >>> 16;
        return (h >>> 0) / 4294967296;
    }
    function smooth(p) { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); }
    function bell(p) { return Math.sin(clamp(p, 0, 1) * Math.PI); }
    function rgba(rgb, a) { return 'rgba(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ',' + clamp(a, 0, 1).toFixed(3) + ')'; }
    function mod(a, n) { return ((a % n) + n) % n; }
    // Smooth value noise on a ring of `period` cells (x in cells).
    function vnoiseP(s, x, period) {
        var i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f);
        var a = ih(s, mod(i, period), 17), b = ih(s, mod(i + 1, period), 17);
        return a + (b - a) * u;
    }
    function vnoise2(s, x, y) {
        var ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy;
        var ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy);
        var a = ih(s, ix, iy), b = ih(s, ix + 1, iy), c = ih(s, ix, iy + 1), d = ih(s, ix + 1, iy + 1);
        return (a + (b - a) * ux) * (1 - uy) + (c + (d - c) * ux) * uy;
    }
    // Organic outline noise around a closed shape, in [-0.5, 0.5].
    var RING_F = [4, 9, 19, 41], RING_A = [0.5, 0.27, 0.15, 0.08];
    function ring(s, a) {
        var v = 0;
        for (var k = 0; k < 4; k++) v += RING_A[k] * vnoiseP(s + k * 101, a * RING_F[k], RING_F[k]);
        return v - 0.5;
    }

    // ------------------------------------------------------------------
    // SVG: the two reveal masks and the filters
    // ------------------------------------------------------------------
    function maskDef(which, base, ink) {
        return '<mask id="xv-m-' + which + '" maskUnits="objectBoundingBox" maskContentUnits="objectBoundingBox"'
            + ' x="0" y="0" width="1" height="1" style="mask-type:luminance">'
            + '<g transform="scale(' + (1 / W).toFixed(10) + ',' + (1 / H).toFixed(10) + ')">'
            + '<rect x="0" y="0" width="' + W + '" height="' + H + '" fill="' + base + '"/>'
            + '<path id="xv-mp-' + which + '" fill="' + ink + '" fill-rule="nonzero" d=""/>'
            + '</g></mask>';
    }
    // (`vert`: the same pan up the frame, for whipy: the tile repeats down, the smear is vertical)
    function whipDef(which, vert) {
        var id = 'xv-whip' + (vert ? 'v' : '') + '-' + which;
        return '<filter id="' + id + '" ' + (vert ? 'x="0%" y="-60%" width="100%" height="220%"' : 'x="-60%" y="0%" width="220%" height="100%"')
            + ' color-interpolation-filters="sRGB">'
            + '<feOffset in="SourceGraphic" dx="0" dy="0" x="0%" y="0%" width="100%" height="100%" result="box"/>'
            + '<feTile in="box" result="wrap"/>'
            + '<feOffset id="' + id + '-off" in="wrap" dx="0" dy="0" result="pan"/>'
            + '<feGaussianBlur id="' + id + '-blur" in="pan" stdDeviation="0 0" x="0%" y="0%" width="100%" height="100%"/>'
            + '</filter>';
    }
    function setWhip(which, d, blur, vert) {
        ensureSvg();
        var id = 'xv-whip' + (vert ? 'v' : '') + '-' + which, b = Math.max(0, blur).toFixed(2);
        attr(id + '-off', vert ? 'dy' : 'dx', d.toFixed(1));
        attr(id + '-blur', 'stdDeviation', vert ? '0 ' + b : b + ' 0');
    }
    function ensureSvg() {
        if (svgReady && document.getElementById('xv-fx-svg')) return;
        if (document.getElementById('xv-fx-svg')) { svgReady = true; return; }
        if (!document.body) return;
        var svg = document.createElementNS(SVGNS, 'svg');
        svg.id = 'xv-fx-svg';
        svg.setAttribute('aria-hidden', 'true');
        svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
        svg.innerHTML = ''
            + maskDef('inn', '#000', '#fff')
            + maskDef('out', '#fff', '#000')
            // Warp: three displacements of one moving noise field, one per colour channel, so
            // the bend leaves rainbow fringes. 2026-12-04 (user: "should warp the screen a lot
            // more"): the field is wide and slow (large bends, not ripples) and four times as
            // strong, and it moves by slowly changing its scale (setWarp), which needs no
            // shifting, so there is never a hole in it. The bend falls to nothing at the
            // picture's edges (the field is multiplied by a soft box that is 0 there): the
            // edges stay where they are, like a sheet pinned to the frame, so however far the
            // middle bends, nothing see-through is pulled in from outside the picture.
            // (Sliding a tiled field under the box was tried: three times the drawing time.)
            + '<filter id="xv-warp" x="0%" y="0%" width="100%" height="100%" color-interpolation-filters="sRGB">'
            + '<feTurbulence id="xv-warp-turb" type="fractalNoise" baseFrequency="0.0026 0.0046" numOctaves="2" seed="3" result="t0"/>'
            + '<feColorMatrix in="t0" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 0 1" result="noise"/>'
            + '<feFlood flood-color="#000" result="k0"/>'
            + '<feFlood flood-color="#fff" x="11.5%" y="20%" width="77%" height="60%" result="k1"/>'
            + '<feMerge result="k2"><feMergeNode in="k0"/><feMergeNode in="k1"/></feMerge>'
            + '<feGaussianBlur in="k2" stdDeviation="75" result="k3"/>'
            // (the blur leaves the box see-through at its rim; the field must be solid there)
            + '<feColorMatrix in="k3" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 0 1" result="pin"/>'
            // map = 0.5 + (noise - 0.5) * pin
            + '<feComposite in="noise" in2="pin" operator="arithmetic" k1="1" k2="0" k3="-0.5" k4="0.5" result="n2"/>'
            + '<feDisplacementMap id="xv-warp-r" in="SourceGraphic" in2="n2" scale="0" xChannelSelector="R" yChannelSelector="G" result="dr"/>'
            + '<feDisplacementMap id="xv-warp-g" in="SourceGraphic" in2="n2" scale="0" xChannelSelector="R" yChannelSelector="G" result="dg"/>'
            + '<feDisplacementMap id="xv-warp-b" in="SourceGraphic" in2="n2" scale="0" xChannelSelector="R" yChannelSelector="G" result="db"/>'
            + '<feColorMatrix in="dr" type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="r"/>'
            + '<feColorMatrix in="dg" type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" result="g"/>'
            + '<feColorMatrix in="db" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" result="b"/>'
            + '<feComposite in="r" in2="g" operator="arithmetic" k1="0" k2="1" k3="1" k4="0" result="rg"/>'
            + '<feComposite in="rg" in2="b" operator="arithmetic" k1="0" k2="1" k3="1" k4="0"/>'
            + '</filter>'
            // Glitch: noise that only varies down the frame, cut into steps, shifts whole
            // slices sideways (two octaves of it, so wide slices carry fine ones). Red is torn
            // further than green, and red and blue are then pushed apart, so every torn slice
            // splits into colours. Before the tearing the picture is laid out as a repeating
            // tile and shifted as a whole (xv-gl-jump): a jump or a roll of the frame, like a
            // lost sync, with the picture coming round from the other side. Because of the
            // tile nothing see-through is ever pulled in from outside the picture, and the
            // last step cuts the result back to the element's own box (2026-12-04: a 3D
            // scene's picture is solid to its edges, and no edge of it may show).
            // The tiles reach 13% past the box each side and 7% above and below: more than
            // the longest jump plus the longest tear. The costly steps (the noise and the two
            // tears) are worked out only for the box and a 2% strip each side of it, which
            // the colour split needs.
            + '<filter id="xv-glitch" x="-13%" y="-7%" width="126%" height="114%" color-interpolation-filters="sRGB">'
            + '<feOffset in="SourceGraphic" dx="0" dy="0" x="0%" y="0%" width="100%" height="100%" result="box"/>'
            + '<feTile in="box" result="wrap"/>'
            + '<feOffset id="xv-gl-jump" in="wrap" dx="0" dy="0" result="jump"/>'
            + '<feTurbulence id="xv-gl-turb" type="fractalNoise" baseFrequency="0 0.04" numOctaves="2" seed="1" x="-2%" y="0%" width="104%" height="100%" result="nb"/>'
            + '<feColorMatrix in="nb" type="matrix" values="1 0 0 0 0  0 0 0 0 0.5  0 0 0 0 0  0 0 0 0 1" result="nb1"/>'
            + '<feComponentTransfer in="nb1" result="map"><feFuncR id="xv-gl-tab" type="discrete" tableValues="0.5"/></feComponentTransfer>'
            + '<feDisplacementMap id="xv-gl-d1" in="jump" in2="map" scale="0" xChannelSelector="R" yChannelSelector="G" x="-2%" y="0%" width="104%" height="100%" result="d1"/>'
            + '<feDisplacementMap id="xv-gl-d2" in="jump" in2="map" scale="0" xChannelSelector="R" yChannelSelector="G" x="-2%" y="0%" width="104%" height="100%" result="d2"/>'
            + '<feOffset id="xv-gl-offr" in="d2" dx="0" dy="0" result="d2o"/>'
            + '<feOffset id="xv-gl-offb" in="d1" dx="0" dy="0" result="d1o"/>'
            + '<feColorMatrix in="d2o" type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="r"/>'
            + '<feColorMatrix in="d1" type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" result="g"/>'
            + '<feColorMatrix in="d1o" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" result="b"/>'
            + '<feComposite in="r" in2="g" operator="arithmetic" k1="0" k2="1" k3="1" k4="0" result="rg"/>'
            + '<feComposite in="rg" in2="b" operator="arithmetic" k1="0" k2="1" k3="1" k4="0" x="0%" y="0%" width="100%" height="100%"/>'
            + '</filter>'
            // Whip pan: the picture is laid out as a repeating tile, slid sideways as a whole and
            // smeared along the move, then cut back to its own box. Because of the tile nothing
            // see-through is pulled in from outside the picture and no edge of it shows (the same
            // idea as the glitch's jump). One filter for each of the two pictures: they are at
            // different places in the move in the same frame.
            + whipDef('out') + whipDef('inn') + whipDef('out', true) + whipDef('inn', true)
            + '<filter id="xv-blur" x="-8%" y="-4%" width="116%" height="108%">'
            + '<feGaussianBlur id="xv-blur-amt" stdDeviation="0 0"/>'
            + '</filter>';
        document.body.appendChild(svg);
        maskPaths = null;
        svgReady = true;
    }
    function attr(id, name, value) {
        var node = document.getElementById(id);
        if (node && node.getAttribute(name) !== value) node.setAttribute(name, value);
    }
    var region = { d: null, rule: null };
    function setRegion(d, rule) {
        ensureSvg();
        if (!maskPaths) {
            var a = document.getElementById('xv-mp-inn'), b = document.getElementById('xv-mp-out');
            if (!a || !b) return;
            maskPaths = [a, b];
        }
        if (region.d === d && region.rule === rule) return;
        region.d = d;
        region.rule = rule;
        for (var i = 0; i < 2; i++) {
            maskPaths[i].setAttribute('d', d || '');
            maskPaths[i].setAttribute('fill-rule', rule || 'nonzero');
        }
    }
    function setMask(el, which) {
        var m = which ? 'url(#xv-m-' + which + ')' : 'none';
        el.style.webkitMaskImage = m;
        el.style.maskImage = m;
        el.style.maskMode = which ? 'luminance' : '';
        el.style.webkitMaskSize = '';
        el.style.maskSize = '';
        el.style.webkitMaskRepeat = '';
        el.style.maskRepeat = '';
        el.style.webkitMaskPosition = '';
        el.style.maskPosition = '';
        if (el.__fxbox) { el.style.webkitMaskComposite = ''; el.style.maskComposite = ''; el.__fxbox = false; }
    }
    function clearEl(el) {
        if (!el) return;
        if (el.__fxo) { el.style.transformOrigin = ''; el.style.backfaceVisibility = ''; el.__fxo = false; }
        setMask(el, '');
        el.style.filter = '';
        el.style.opacity = '';
        el.style.transform = '';
    }

    function fxCanvas() {
        var c = document.getElementById('fx');
        if (!c) {
            var stage = document.getElementById('stage');
            if (!stage) return null;
            c = document.createElement('canvas');
            c.id = 'fx';
            c.width = W;
            c.height = H;
            stage.appendChild(c);
        }
        return c;
    }
    var mainDirty = true;
    function overlayCtx(blend, use, res) {
        var c = fxCanvas();
        if (!c) return null;
        var k = (window.devicePixelRatio || 1) * (res || 1);
        if (c.width !== Math.round(W * k) || c.height !== Math.round(H * k)) {
            c.width = Math.round(W * k);
            c.height = Math.round(H * k);
        }
        if (c.style.mixBlendMode !== (blend || '')) c.style.mixBlendMode = blend || '';
        if (!c.style.width) { c.style.width = W + 'px'; c.style.height = H + 'px'; }
        var ctx = c.getContext('2d');
        ctx.setTransform(k, 0, 0, k, 0, 0);
        if (mainDirty) ctx.clearRect(0, 0, W, H);
        mainDirty = !!use;
        ctx.globalCompositeOperation = 'source-over';
        ctx.globalAlpha = 1;
        return ctx;
    }
    // Big soft light (blooms, leaks, flashes) goes on a canvas at a third of
    // the resolution, scaled up. It looks the same and costs a ninth.
    var SOFT_K = 3;
    function softCanvas() {
        var c = document.getElementById('fx-soft');
        if (!c) {
            var stage = document.getElementById('stage');
            if (!stage) return null;
            c = document.createElement('canvas');
            c.id = 'fx-soft';
            c.style.cssText = 'position:absolute;left:0;top:0;width:' + W + 'px;height:' + H + 'px;z-index:940;pointer-events:none;display:none';
            var main = fxCanvas();
            if (main && main.parentNode === stage) stage.insertBefore(c, main); else stage.appendChild(c);
        }
        return c;
    }
    function softCtx(blend, use) {
        var c = softCanvas();
        if (!c) return null;
        if (!use) {
            if (c.style.display !== 'none') {
                c.getContext('2d').clearRect(0, 0, c.width, c.height);
                c.style.display = 'none';
            }
            return null;
        }
        var k = (window.devicePixelRatio || 1) / SOFT_K;
        if (c.width !== Math.round(W * k) || c.height !== Math.round(H * k)) {
            c.width = Math.round(W * k);
            c.height = Math.round(H * k);
        }
        c.style.display = '';
        if (c.style.mixBlendMode !== (blend || '')) c.style.mixBlendMode = blend || '';
        var ctx = c.getContext('2d');
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.clearRect(0, 0, W, H);
        ctx.globalCompositeOperation = 'source-over';
        ctx.globalAlpha = 1;
        return ctx;
    }
    function radial(ctx, x, y, r, stops) {
        var gr = ctx.createRadialGradient(x, y, 0, x, y, r);
        for (var i = 0; i < stops.length; i++) gr.addColorStop(stops[i][0], stops[i][1]);
        ctx.fillStyle = gr;
        var x0 = Math.max(0, x - r), y0 = Math.max(0, y - r);
        var x1 = Math.min(W, x + r), y1 = Math.min(H, y + r);
        if (x1 > x0 && y1 > y0) ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    }

    // Film grain / paper tooth: one 256 px tile made once, drawn shifted.
    var grainTile = null;
    function grain() {
        if (grainTile) return grainTile;
        var c = document.createElement('canvas');
        c.width = 256; c.height = 256;
        var g = c.getContext('2d');
        var img = g.createImageData(256, 256), d = img.data;
        // Sparse specks, not noise on every pixel: it reads as grain, and
        // the captured PNG frames stay quick to encode.
        for (var y = 0; y < 256; y++) {
            for (var x = 0; x < 256; x++) {
                var v = ih(911, x, y), i = (y * 256 + x) * 4;
                if (v > 0.018 && v < 0.982) continue;
                d[i] = d[i + 1] = d[i + 2] = v > 0.5 ? 255 : 0;
                d[i + 3] = Math.round(120 + 135 * ih(912, x, y));
            }
        }
        g.putImageData(img, 0, 0);
        grainTile = c;
        return c;
    }
    // The same specks, the dark ones only: paper tooth. On a dark picture it does not show (the light specks
    // of the full grain read there as static: user, 2026-12-09, of an ink wipe over a dark scene).
    var darkGrainTile = null;
    function darkGrain() {
        if (darkGrainTile) return darkGrainTile;
        var c = document.createElement('canvas');
        c.width = 256; c.height = 256;
        var g = c.getContext('2d');
        g.drawImage(grain(), 0, 0);
        var img = g.getImageData(0, 0, 256, 256), d = img.data;
        for (var i = 0; i < d.length; i += 4) if (d[i] > 127) d[i + 3] = 0;
        g.putImageData(img, 0, 0);
        darkGrainTile = c;
        return c;
    }
    // Grain for light (the light leak): dense warm specks of every strength,
    // so a soft glow reads as exposed film, not a clean gradient.
    var lightGrainTile = null;
    function lightGrain() {
        if (lightGrainTile) return lightGrainTile;
        var c = document.createElement('canvas');
        c.width = 256; c.height = 256;
        var g = c.getContext('2d');
        var img = g.createImageData(256, 256), d = img.data;
        for (var y = 0; y < 256; y++) {
            for (var x = 0; x < 256; x++) {
                var v = ih(913, x, y), i = (y * 256 + x) * 4;
                if (v < 0.5) continue;
                d[i] = 255; d[i + 1] = 236; d[i + 2] = 214;
                d[i + 3] = Math.round(255 * Math.pow((v - 0.5) / 0.5, 1.6));
            }
        }
        g.putImageData(img, 0, 0);
        lightGrainTile = c;
        return c;
    }
    var grainScaled = {};
    function grainAt(n, kind) {
        var key = (kind || '') + n;
        if (grainScaled[key]) return grainScaled[key];
        var c = document.createElement('canvas');
        c.width = n; c.height = n;
        c.getContext('2d').drawImage(kind === 'light' ? lightGrain() : kind === 'dark' ? darkGrain() : grain(), 0, 0, n, n);
        grainScaled[key] = c;
        return c;
    }
    // Soft light that falls off as (1 - t²)²: smooth all the way to zero,
    // so no glow or streak shows the edge of its shape.
    var SOFT_FALL = [[0, 1], [0.2, 0.922], [0.4, 0.706], [0.6, 0.41], [0.8, 0.13], [1, 0]];
    function softSpot(ctx, x, y, rx, ry, rot, rgb, a) {
        if (a < 0.004 || rx < 1 || ry < 1) return;
        ctx.save();
        ctx.translate(x, y);
        if (rot) ctx.rotate(rot);
        ctx.scale(rx / 100, ry / 100);
        var gr = ctx.createRadialGradient(0, 0, 0, 0, 0, 100);
        for (var i = 0; i < SOFT_FALL.length; i++) gr.addColorStop(SOFT_FALL[i][0], rgba(rgb, a * SOFT_FALL[i][1]));
        ctx.fillStyle = gr;
        ctx.fillRect(-100, -100, 200, 200);
        ctx.restore();
    }
    var patterns = { ctx: null };
    function patternOf(ctx, key, source) {
        if (patterns.ctx !== ctx) patterns = { ctx: ctx };
        if (!patterns[key]) patterns[key] = ctx.createPattern(source, 'repeat');
        return patterns[key];
    }
    // Grain is blitted as whole tiles in device pixels: no resampling per
    // pixel, which is what makes a scaled pattern fill slow.
    function drawGrain(ctx, alpha, step, scale, box, kind) {
        // No grain in any transition (user, 2026-12-24, with a 4K frame of the light leak covered in black and
        // white static: "make sure the transitions DON'T HAVE GRAIN"). Every effect keeps its light and shapes.
        if (!window.__XV_FX_GRAIN) return;
        if (alpha < 0.005) return;
        var m = ctx.getTransform ? ctx.getTransform() : { a: 1 };
        var k = m.a || 1;
        var n = Math.max(32, Math.round(256 * (scale || 1.5) * k));
        var tile = grainAt(n, kind);
        var x0 = (box ? Math.max(0, box[0]) : 0) * k, y0 = (box ? Math.max(0, box[1]) : 0) * k;
        var x1 = (box ? Math.min(W, box[2]) : W) * k, y1 = (box ? Math.min(H, box[3]) : H) * k;
        if (x1 <= x0 || y1 <= y0) return;
        var ox = Math.floor(ih(5, step, 1) * n), oy = Math.floor(ih(5, step, 2) * n);
        ctx.save();
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.globalAlpha = clamp(alpha, 0, 1);
        var sx = Math.floor((x0 + ox) / n) * n - ox, sy = Math.floor((y0 + oy) / n) * n - oy;
        for (var y = sy; y < y1; y += n) {
            for (var x = sx; x < x1; x += n) ctx.drawImage(tile, x, y);
        }
        ctx.restore();
    }
    var scanTile = null;
    function drawScanlines(ctx, alpha, step) {
        if (!scanTile) {
            scanTile = document.createElement('canvas');
            scanTile.width = 4; scanTile.height = 3;
            var sg = scanTile.getContext('2d');
            sg.fillStyle = '#000';
            sg.fillRect(0, 2, 4, 1);
        }
        var pat = patternOf(ctx, 'scan', scanTile);
        ctx.save();
        ctx.globalAlpha = clamp(alpha, 0, 1);
        ctx.translate(0, step % 3);
        ctx.fillStyle = pat;
        ctx.fillRect(0, -3, W, H + 3);
        ctx.restore();
    }

    function polyD(pts) {
        var s = 'M' + pts[0].toFixed(1) + ' ' + pts[1].toFixed(1);
        for (var i = 2; i < pts.length; i += 2) s += 'L' + pts[i].toFixed(1) + ' ' + pts[i + 1].toFixed(1);
        return s + 'Z';
    }
    function tracePoly(ctx, pts) {
        ctx.moveTo(pts[0], pts[1]);
        for (var i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
        ctx.closePath();
    }
    // The same for a list of [x, y] points (curl, liquid); trace2 starts its own path.
    function polyD2(pts) {
        var s = 'M' + pts[0][0].toFixed(1) + ' ' + pts[0][1].toFixed(1);
        for (var i = 1; i < pts.length; i++) s += 'L' + pts[i][0].toFixed(1) + ' ' + pts[i][1].toFixed(1);
        return s + 'Z';
    }
    function trace2(ctx, pts) {
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.closePath();
    }

    // ------------------------------------------------------------------
    // Shapes. One per frame, shared by both masks and the overlay.
    // ------------------------------------------------------------------

    // Pixel: a mosaic that resolves from coarse to fine (user, 2026-12-04: "more detail,
    // fidelity, more pixels more professional"). The frame is a grid of 64 px blocks. Each
    // block has a start time: a front that sweeps across the frame, bent by smooth noise,
    // plus a little of the block's own. From its start a block does not switch at once: its
    // four quarters start at four different moments, their quarters after them, and so on
    // down to 4 px cells (sixteen times as many cells as the old 8 px ones). So at the front
    // large blocks appear first and fill in with finer and finer cells.
    // A cell's switch time is the sum of one number per level, each a hash of that level's
    // block. Every block therefore knows the earliest and the latest switch time inside it
    // without looking: a block that is wholly new is one rectangle in the mask, a block that
    // is wholly old is none, and only the blocks in between are opened up. That keeps the
    // mask to a few thousand rectangles a frame, and no table of cells is kept.
    var PX_W = [0.092, 0.062, 0.04, 0.022];            // the spread of the 32, 16, 8 and 4 px levels
    var PX_REM = [0.216, 0.124, 0.062, 0.022, 0];      // what is still to come below a block of 64, 32, 16, 8, 4 px
    var PX_COLS = 30, PX_ROWS = 17;                    // 64 px blocks (the last row runs past the frame)
    var pixCache = { sn: null, base: null };
    function pixelBase(sn) {
        if (pixCache.sn === sn) return pixCache.base;
        var base = new Float32Array(PX_COLS * PX_ROWS);
        // The front crosses from one side, tilted a little; each transition picks its own.
        var tilt = (ih(sn, 3, 71) - 0.5) * 0.9, dir = ih(sn, 4, 71) > 0.5 ? 1 : -1;
        var cs = Math.cos(tilt) * dir, sv = Math.sin(tilt), L = W * Math.abs(cs) + H * Math.abs(sv);
        var span = 1 - PX_REM[0];
        for (var j = 0; j < PX_ROWS; j++) {
            for (var i = 0; i < PX_COLS; i++) {
                var cx = i * 64 + 32, cy = Math.min(H, j * 64 + 32);
                var d = ((cx - W / 2) * cs + (cy - H / 2) * sv) / L + 0.5;
                var wob = vnoise2(sn + 3, cx / 340, cy / 340), fine = vnoise2(sn + 5, cx / 120, cy / 120);
                base[j * PX_COLS + i] = span * clamp(0.74 * d + 0.12 * wob + 0.05 * fine + 0.09 * ih(sn, i, j), 0, 1);
            }
        }
        pixCache = { sn: sn, base: base };
        return base;
    }
    // The front starts just before the frame and ends just past it; it eases in and out.
    function pixelE(p) { return -0.02 + 1.045 * (0.22 * p + 0.78 * smooth(p)); }
    function pixRect(out, x, y, w, h) {
        if (y >= H) return;
        if (y + h > H) h = H - y;
        out.push('M' + x + ' ' + y + 'h' + w + 'v' + h + 'h-' + w + 'z');
    }
    // One block of `size` px at (x, y), at level k (0 = 64 px), whose earliest cell switches at a.
    function pixSplit(sn, x, y, size, k, a, e, out) {
        if (e >= a + PX_REM[k]) { pixRect(out, x, y, size, size); return; }
        if (e < a || k === 4 || y >= H) return;
        var h = size >> 1, s2 = sn + 7919 * (k + 1), xi = x / h, yi = y / h, w = PX_W[k];
        pixSplit(sn, x, y, h, k + 1, a + w * ih(s2, xi, yi), e, out);
        pixSplit(sn, x + h, y, h, k + 1, a + w * ih(s2, xi + 1, yi), e, out);
        pixSplit(sn, x, y + h, h, k + 1, a + w * ih(s2, xi, yi + 1), e, out);
        pixSplit(sn, x + h, y + h, h, k + 1, a + w * ih(s2, xi + 1, yi + 1), e, out);
    }
    function pixelPath(sn, e) {
        var base = pixelBase(sn), out = [];
        for (var j = 0; j < PX_ROWS; j++) {
            var run = -1;
            for (var i = 0; i <= PX_COLS; i++) {
                var a = i < PX_COLS ? base[j * PX_COLS + i] : 9;
                if (e >= a + PX_REM[0]) { if (run < 0) run = i; continue; }       // whole blocks side by side: one rectangle
                if (run >= 0) { pixRect(out, run * 64, j * 64, (i - run) * 64, 64); run = -1; }
                if (i < PX_COLS && e >= a) pixSplit(sn, i * 64, j * 64, 64, 0, a, e, out);
            }
        }
        return out.join('');
    }
    // Every block, at every level, whose cells switch between e - after and e + before
    // (the overlay lights those). cb(x, y, size, k, a).
    function pixVisit(sn, x, y, size, k, a, e, before, after, cb) {
        if (a > e + before || a + PX_REM[k] < e - after || y >= H) return;
        cb(x, y, size, k, a);
        if (k === 4) return;
        var h = size >> 1, s2 = sn + 7919 * (k + 1), xi = x / h, yi = y / h, w = PX_W[k];
        pixVisit(sn, x, y, h, k + 1, a + w * ih(s2, xi, yi), e, before, after, cb);
        pixVisit(sn, x + h, y, h, k + 1, a + w * ih(s2, xi + 1, yi), e, before, after, cb);
        pixVisit(sn, x, y + h, h, k + 1, a + w * ih(s2, xi, yi + 1), e, before, after, cb);
        pixVisit(sn, x + h, y + h, h, k + 1, a + w * ih(s2, xi + 1, yi + 1), e, before, after, cb);
    }

    // Film burn (user, 2026-12-04: "much more detail and much more professional"; then:
    // "start in the corner, the burn part should be in other parts aside from just the main
    // edge, the edge should crinkle a little bit as well"). The burn starts in one corner
    // of the frame and eats across it. Its front is uneven: it runs ahead along some
    // directions and lags along others, it boils, and its edge is crinkled at two fine
    // scales. Ahead of the front, and away from it, other spots scorch, blister and burn
    // through on their own: small holes that grow until the front swallows them. Every hole
    // is star-shaped about its own seed, so the mask is the plain union of a few polygons.
    var BURN_SPOTS = 9;
    // How far the front has come from its corner, on average: slowly out of the corner, then
    // steadily across the frame, and the last of the film goes quickly at the end (so the far
    // corner is always gone before the effect is over, whichever way the front leans).
    function burnReach(q) { return 30 + 2450 * Math.pow(q, 1.55) + 1700 * smooth((q - 0.86) / 0.14); }
    function burnFront(sn, q, k0, fr, a) {       // the front's distance from its corner along a (0..1 across the frame's quarter turn)
        var s0 = ring(sn + k0 * 7919, 0.31 * a + 0.07), s1 = ring(sn + (k0 + 1) * 7919, 0.31 * a + 0.07);
        var fing = 0;
        for (var f = 0; f < 4; f++) {            // tongues: the directions the fire runs ahead along
            var d = (a - (0.12 + 0.76 * ih(sn, f, 71))) / (0.035 + 0.05 * ih(sn, f, 72));
            fing += (0.07 + 0.12 * ih(sn, f, 73)) * Math.exp(-d * d);
        }
        return burnReach(q) * (1 + 0.5 * (s0 + (s1 - s0) * fr) + fing * Math.min(1, q * 3));
    }
    function burnShape(sn, p) {
        var corner = Math.floor(ih(sn, 1, 1) * 4) % 4;                 // 0 top left, then clockwise
        var cx = corner === 0 || corner === 3 ? -30 : W + 30, cy = corner < 2 ? -30 : H + 30;
        var aS = corner * Math.PI / 2 - 0.24, aE = (corner + 1) * Math.PI / 2 + 0.24;
        var q = clamp((p - 0.02) / 0.9, 0, 1), tk = q * 3.2, k0 = Math.floor(tk), fr = smooth(tk - k0);
        var holes = [], i, N = 380, pts = new Array(N * 2 + 2), rs = new Array(N), ang = new Array(N);
        for (i = 0; i < N; i++) {
            var a = i / (N - 1), th = aS + (aE - aS) * a;
            var r = burnFront(sn, q, k0, fr, a);
            // The crinkle: folds of about forty pixels, smaller ones on them, and a ragged tooth.
            r += (vnoiseP(sn + 9, a * 131, 131) - 0.5) * (8 + 0.022 * r) + (vnoiseP(sn + 10, a * 47 + q * 3, 47) - 0.5) * (10 + 0.03 * r)
                + (ih(sn, i, 77) - 0.5) * (3 + 0.004 * r);
            r = Math.max(2, r);
            rs[i] = r; ang[i] = th;
            pts[2 * i] = cx + Math.cos(th) * r;
            pts[2 * i + 1] = cy + Math.sin(th) * r;
        }
        pts[2 * N] = cx; pts[2 * N + 1] = cy;                            // close through the corner (outside the frame)
        holes.push({ main: true, cx: cx, cy: cy, pts: pts, rs: rs, ang: ang, N: N, aS: aS, aE: aE, R: burnReach(q), g: Math.min(1, q * 8) });
        // The other spots. Each opens a while before the front would reach it.
        var spots = [];
        for (var k = 0; k < BURN_SPOTS; k++) {
            var sx = W * (0.1 + 0.8 * ih(sn, k, 81)), sy = H * (0.12 + 0.76 * ih(sn, k, 82));
            var dx = sx - cx, dy = sy - cy, dist = Math.sqrt(dx * dx + dy * dy);
            var sa = Math.atan2(dy, dx);
            if (sa < aS) sa += TAU;
            var af = clamp((sa - aS) / (aE - aS), 0, 1);
            var lean = burnFront(sn, 0.5, 1, 0, af) / burnReach(0.5);     // how far ahead the front runs this way
            var lo = 0, hi = 1, want = dist / lean;
            for (var it = 0; it < 14; it++) { var mid = (lo + hi) / 2; if (burnReach(mid) < want) lo = mid; else hi = mid; }
            var pa = 0.02 + 0.9 * lo;
            var opens = k < 6, t0 = pa - (0.1 + 0.16 * ih(sn, k, 83));
            var spot = { x: sx, y: sy, t0: t0, opens: opens && t0 > 0.05, heat: smooth((p - (t0 - 0.14)) / 0.14), size: 110 + 200 * ih(sn, k, 84) };
            spots.push(spot);
            if (!spot.opens || p <= t0) continue;
            var u = (p - t0) / 0.3, R = (240 + 300 * ih(sn, k, 85)) * Math.pow(u, 1.45);
            var M = 110, sp = new Array(M * 2), srs = new Array(M), sang = new Array(M), ss = sn + 1013 * (k + 1);
            var tk2 = u * 2.4, k2 = Math.floor(tk2), f2 = smooth(tk2 - k2);
            for (i = 0; i < M; i++) {
                var b = i / M, n0 = ring(ss + k2 * 557, b), n1 = ring(ss + (k2 + 1) * 557, b);
                var rr = Math.max(1.5, R * (1 + 0.7 * (n0 + (n1 - n0) * f2)) + (vnoiseP(ss + 9, b * 61, 61) - 0.5) * (5 + 0.06 * R)
                    + (ih(ss, i, 77) - 0.5) * (2 + 0.02 * R));
                srs[i] = rr; sang[i] = b * TAU;
                sp[2 * i] = sx + Math.cos(b * TAU) * rr;
                sp[2 * i + 1] = sy + Math.sin(b * TAU) * rr;
            }
            holes.push({ main: false, cx: sx, cy: sy, pts: sp, rs: srs, ang: sang, N: M, R: R, g: Math.min(1, u * 6) });
        }
        // The points of every hole's edge that are on the frame and not inside another hole:
        // the burning rim. [x, y, outward x, outward y, hole, index]
        var rim = [];
        for (var h = 0; h < holes.length; h++) {
            var ho = holes[h];
            for (i = 0; i < ho.N; i++) {
                var x = ho.pts[2 * i], y = ho.pts[2 * i + 1];
                if (x < -60 || x > W + 60 || y < -60 || y > H + 60 || burnInside(holes, h, x, y)) continue;
                rim.push([x, y, Math.cos(ho.ang[i]), Math.sin(ho.ang[i]), h, i]);
            }
        }
        return { holes: holes, spots: spots, rim: rim, q: q, cx: cx, cy: cy, R: burnReach(q), corner: corner };
    }
    function burnInside(holes, skip, x, y) {
        for (var j = 0; j < holes.length; j++) {
            if (j === skip) continue;
            var o = holes[j], dx = x - o.cx, dy = y - o.cy, a = Math.atan2(dy, dx), i;
            if (o.main) {
                if (a < o.aS) a += TAU;
                if (a > o.aE) continue;
                i = Math.round((a - o.aS) / (o.aE - o.aS) * (o.N - 1));
            } else {
                if (a < 0) a += TAU;
                i = Math.round(a / TAU * o.N) % o.N;
            }
            var r = o.rs[i] - 3;
            if (r > 0 && dx * dx + dy * dy < r * r) return true;
        }
        return false;
    }
    function burnTrace(c, holes) {
        c.beginPath();
        for (var j = 0; j < holes.length; j++) tracePoly(c, holes[j].pts);
    }

    // Ink bleed: five blots that bloom at different moments, with pointed
    // tendrils, and splatter drops thrown ahead of the edge.
    var INK_AT = [[0.26, 0.34], [0.70, 0.28], [0.40, 0.74], [0.80, 0.72], [0.55, 0.50]];
    var INK_DELAY = [0, 0.09, 0.16, 0.23, 0.30];
    function inkShapes(sn, p) {
        var blots = [];
        var order = [0, 1, 2, 3, 4].sort(function (a, b) { return ih(sn, a, 5) - ih(sn, b, 5); });
        for (var k = 0; k < 5; k++) {
            var d = INK_DELAY[order.indexOf(k)];
            var g = clamp((p - d) / (0.86 - d), 0, 1);
            if (g <= 0) continue;
            var cx = W * (INK_AT[k][0] + (ih(sn, k, 1) - 0.5) * 0.10);
            var cy = H * (INK_AT[k][1] + (ih(sn, k, 2) - 0.5) * 0.10);
            var R = 1350 * (0.35 * g + 0.65 * Math.pow(g, 1.9));
            var s = sn + k * 1013;
            var N = 300, pts = new Array(N * 2), rs = new Array(N);
            var tk = g * 2.2, k0 = Math.floor(tk), fr = smooth(tk - k0);
            var tendrils = [];
            for (var t = 0; t < 16; t++) {
                tendrils.push([ih(s, t, 3), 0.006 + 0.016 * ih(s, t, 4), (0.04 + 0.16 * ih(s, t, 6)) * Math.min(1, g * 1.8)]);
            }
            for (var i = 0; i < N; i++) {
                var a = i / N;
                var n0 = ring(s + k0 * 557, a), n1 = ring(s + (k0 + 1) * 557, a);
                var n = n0 + (n1 - n0) * fr;
                var r = R * (1 + 0.56 * n) + (vnoiseP(s + 7, a * 113, 113) - 0.5) * (8 + 0.05 * R)
                    + (vnoiseP(s + 8, a * 211, 211) - 0.5) * (4 + 0.02 * R);
                for (var j = 0; j < tendrils.length; j++) {
                    var dt = Math.abs(a - tendrils[j][0]);
                    if (dt > 0.5) dt = 1 - dt;
                    if (dt < tendrils[j][1] * 6) r += R * tendrils[j][2] * Math.exp(-dt / tendrils[j][1]);
                }
                rs[i] = r;
                pts[2 * i] = cx + Math.cos(a * TAU) * r;
                pts[2 * i + 1] = cy + Math.sin(a * TAU) * r;
            }
            var drops = [];
            for (var q = 0; q < 14; q++) {
                var g0 = 0.04 + 0.4 * ih(s, q, 8);
                if (g < g0) continue;
                var phi = ih(s, q, 9) * TAU, dist = 120 + 900 * ih(s, q, 10);
                if (dist < R * 0.72) continue;    // swallowed by the blot
                var rad = (3 + 22 * Math.pow(ih(s, q, 11), 2)) * Math.min(1, (g - g0) * 6);
                drops.push([cx + Math.cos(phi) * dist, cy + Math.sin(phi) * dist, rad]);
            }
            blots.push({ k: k, s: s, g: g, cx: cx, cy: cy, R: R, pts: pts, rs: rs, N: N, drops: drops });
        }
        return blots;
    }
    function circleD(x, y, r) {
        var s = '';
        for (var i = 0; i < 14; i++) {
            var a = i / 14 * TAU;
            s += (i ? 'L' : 'M') + (x + Math.cos(a) * r).toFixed(1) + ' ' + (y + Math.sin(a) * r).toFixed(1);
        }
        return s + 'Z';
    }

    // Glitch: the signal breaks up and the new picture shows through the breaks (user,
    // 2026-12-04: "should not sweep but start in random places and the scene should peek
    // through more and more as the glitch gives way"; and "more detail, much more fidelity,
    // should wiggle / jump / pulse more... much more professional"). Nothing travels across
    // the frame. The new picture is seen through two kinds of opening:
    //  - patches: a few dozen blocks and long thin slices at scattered spots, each with its
    //    own start time. A patch flickers and jumps about for a moment, then stays open
    //    and grows;
    //  - cells: the frame is cut into rows of squares and short bars (6 to 32 px high), and
    //    each cell has its own switch time. The times come from a smooth noise field plus a
    //    hash, so the cells open in clusters here and there, flicker just before they
    //    switch, and fill the frame by the end.
    // Over that the whole signal jumps, rolls, tears and splits into colours on a beat
    // (glitchBeat), strongly at first and less as the new picture takes over.
    var glitchCache = { sn: null, rows: null };
    function glitchCells(sn) {
        if (glitchCache.sn === sn) return glitchCache.rows;
        var SIZES = [6, 8, 8, 10, 12, 12, 16, 16, 20, 24, 32];
        var rows = [], y = 0, r = 0, k = 0;
        while (y < H) {
            var h = Math.min(SIZES[Math.floor(ih(sn, r, 1) * SIZES.length)], H - y);
            var cells = [], x = 0;
            while (x < W) {
                var u = ih(sn, k, 2);
                var m = u < 0.3 ? 1 : u < 0.55 ? 2 : u < 0.75 ? 3 : u < 0.88 ? 5 : u < 0.96 ? 8 : 14;   // squares, then bars
                var w = Math.min(h * m, W - x);
                var n = clamp((vnoise2(sn + 17, (x + w / 2) / 330, (y + h / 2) / 210) - 0.5) * 1.9 + 0.5, 0, 1);
                // t: when the cell switches for good; f: how long before that it flickers.
                cells.push({ x: x, w: w, k: k, t: 0.2 + 0.68 * (0.64 * n + 0.36 * ih(sn, k, 3)), f: 0.05 + 0.13 * ih(sn, k, 4) });
                x += w;
                k++;
            }
            rows.push({ y: y, h: h, r: r, cells: cells });
            y += h;
            r++;
        }
        glitchCache = { sn: sn, rows: rows };
        return rows;
    }
    // The patches open at time pm (the stepped time of the beat). Each is [x, y, w, h, hot];
    // hot marks one that is still flickering or has only just settled.
    var GL_PATCHES = 46;
    function glitchPatches(sn, pm, step) {
        var out = [];
        for (var i = 0; i < GL_PATCHES; i++) {
            var t0 = 0.015 + 0.5 * Math.pow(ih(sn, i, 201), 1.25), fl = 0.07 + 0.15 * ih(sn, i, 202), ts = t0 + fl;
            if (pm < t0) continue;
            var slice = ih(sn, i, 203) < 0.5;
            var w = slice ? 260 + 1300 * ih(sn, i, 204) : 70 + 380 * ih(sn, i, 204);
            var h = slice ? 6 + 50 * Math.pow(ih(sn, i, 205), 2) : 40 + 230 * ih(sn, i, 205);
            var cx = ih(sn, i, 206) * W, cy = ih(sn, i, 207) * H;
            if (pm < ts) {
                // Flickering: there on more and more steps, never twice in the same place.
                if (ih(sn, i * 7 + 1, step + 300) > 0.35 + 0.6 * (pm - t0) / fl) continue;
                cx += (ih(sn, i, step + 310) - 0.5) * 110;
                cy += (ih(sn, i, step + 320) - 0.5) * 36;
                w *= 0.55 + 0.6 * ih(sn, i, step + 330);
            } else {
                // Settled: it grows, slowly and then fast. A slice gets taller, a block wider.
                var u = clamp((pm - ts) / (0.97 - ts), 0, 1), u2 = u * u;
                w += (slice ? 0.5 : 2.2) * W * u2 * u;
                h += (slice ? 2.2 : 1.6) * H * u2 * u;
            }
            var x0 = Math.max(0, Math.round((cx - w / 2) / 2) * 2), y0 = Math.max(0, Math.round((cy - h / 2) / 2) * 2);
            var x1 = Math.min(W, Math.round((cx + w / 2) / 2) * 2), y1 = Math.min(H, Math.round((cy + h / 2) / 2) * 2);
            if (x1 - x0 > 1 && y1 - y0 > 1) out.push([x0, y0, x1 - x0, y1 - y0, pm < ts + 0.06 ? 1 : 0]);
        }
        return out;
    }
    // The glitch changes on a time grid of about thirty steps a second, so a frame is the
    // same whenever it is drawn. A longer effect has more steps, not slower ones.
    function glitchSteps(dur) { return Math.round(clamp((dur || 0.72) * 34, 18, 60)); }
    // What the signal does at this moment. Some steps repeat the one before (the picture
    // freezes for a frame), some are clean (it recovers for an instant), and every fourth is
    // a beat: a hard hit with a jump, a roll, wide tears, a wide colour split and a pulse of
    // light. The hits get weaker as the new picture takes over; the last one comes a little
    // before the end, and after it the picture is clean.
    var GLB = { key: '' };
    function glitchBeat(sn, p, amp, dur) {
        var key = sn + '|' + p.toFixed(5) + '|' + amp + '|' + dur;
        if (GLB.key === key) return GLB;
        var N = glitchSteps(dur), raw = Math.floor(p * N), step = raw;
        var last = Math.round(N * 0.83);
        if (raw > 1 && raw !== last && ih(sn, raw, 77) < 0.18) step = raw - 1;          // a held frame
        var env = smooth(p / 0.06) * (step > last + 1 ? 0 : 1) * (1 - 0.62 * smooth((p - 0.38) / 0.42));
        var phase = Math.floor(ih(sn, 5, 78) * 4);
        var beat = step % 4 === phase || step === last;
        var quiet = !beat && ih(sn, step, 79) < 0.2;
        var level = quiet ? 0 : beat ? 0.8 + 0.2 * ih(sn, step, 1) : 0.22 + 0.4 * ih(sn, step, 1);
        var b = { key: key, N: N, raw: raw, step: step, beat: beat, env: env, level: level, burst: env * level * amp };
        var side = ih(sn, step, 6) > 0.5 ? 1 : -1;
        // The whole frame jumps sideways and rolls up or down (most on a beat).
        b.jx = beat ? side * (18 + 70 * ih(sn, step, 21)) * env * amp : (ih(sn, step, 21) - 0.5) * 14 * b.burst;
        b.jy = beat && ih(sn, step, 23) > 0.35 ? (ih(sn, step, 22) - 0.5) * 2 * 64 * env * amp : (ih(sn, step, 22) - 0.5) * 6 * b.burst;
        b.tear = (40 + 190 * ih(sn, step, 5)) * b.burst;                          // how far the slices are torn
        b.split = side * (3 + 24 * ih(sn, step, 7)) * b.burst;                      // red one way, blue the other
        b.lit = beat ? 1 + 0.24 * env * amp * ih(sn, step, 24) : 1 - 0.12 * b.burst * ih(sn, step, 24);
        b.hue = beat && ih(sn, step, 25) > 0.6 ? (ih(sn, step, 26) - 0.5) * 36 * env * amp : 0;
        // The openings do not arrive smoothly either: their clock moves in the beat's steps.
        b.pm = clamp(p + ((step + 0.5) / N - p) * 0.8 * (1 - smooth((p - 0.8) / 0.15)), 0, 1);
        GLB = b;
        return b;
    }

    function strobeX(p) { return -150 + (W + 300) * (0.72 * p + 0.28 * smooth(p)); }

    // ---- Page curl: the corner peels toward the top left along d. The fold
    // line moves out from the bottom-right corner; past it the new slide shows
    // and the old page's back curls over (drawn on the overlay).
    var CURL_D = (function () { var x = -1, y = -0.58, l = Math.sqrt(x * x + y * y); return [x / l, y / l]; })();
    function clipHalf(poly, test) {      // keep the points where test(pt) >= 0 (Sutherland-Hodgman, one edge)
        var out = [];
        for (var i = 0; i < poly.length; i++) {
            var a = poly[i], b = poly[(i + 1) % poly.length], fa = test(a), fb = test(b);
            if (fa >= 0) out.push(a);
            if ((fa >= 0) !== (fb >= 0)) {
                var k = fa / (fa - fb);
                out.push([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]);
            }
        }
        return out;
    }
    function polyArea(pts) {
        var a = 0;
        for (var i = 0; i < pts.length; i++) {
            var p0 = pts[i], p1 = pts[(i + 1) % pts.length];
            a += p0[0] * p1[1] - p1[0] * p0[1];
        }
        return Math.abs(a / 2);
    }
    function curlShape(p, amp) {
        var d = CURL_D, C = [W, H];
        var far = (0 - C[0]) * d[0] + (0 - C[1]) * d[1];
        var e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
        var s = (far + 260) * e;
        var frame = [[0, 0], [W, 0], [W, H], [0, H]];
        var along = function (pt) { return (pt[0] - C[0]) * d[0] + (pt[1] - C[1]) * d[1]; };
        var peel = clipHalf(frame, function (pt) { return s - along(pt); });
        var k = 0.62 + 0.18 * (1 - e);       // the flap is narrower than the peel: the page is curling
        var flap = peel.map(function (pt) {
            var dist = s - along(pt);
            return [pt[0] + (1 + k) * dist * d[0], pt[1] + (1 + k) * dist * d[1]];
        });
        var mid = [C[0] + s * d[0], C[1] + s * d[1]];
        return { s: s, peel: peel, flap: flap, area: polyArea(peel), mid: mid, k: k };
    }
    // ---- Liquid: a smooth blob from one side with two droplets that merge.
    function liquidShapes(sn, p) {
        var e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
        var side = ih(sn, 1, 41) > 0.5;
        var ox = side ? W * 0.18 : W * 0.82, oy = H * (0.35 + 0.3 * ih(sn, 2, 41));
        var R = 2300 * e;
        var out = [];
        function blob(cx, cy, r, seed, wob) {
            var pts = [];
            for (var i = 0; i < 128; i++) {
                var a = i / 128 * TAU;
                var rr = r * (1 + wob * (0.32 * ring(seed, i / 128 + p * 0.35) + 0.05 * Math.sin(5 * a + p * 9)));
                pts.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr * 0.92]);
            }
            return { pts: pts, cx: cx, cy: cy, r: r };
        }
        if (R > 4) out.push(blob(ox, oy, R, sn, 1 - 0.6 * e));
        for (var k = 0; k < 3; k++) {
            var t0 = 0.08 + k * 0.1, u = clamp((p - t0) / 0.5, 0, 1);
            if (u <= 0 || u >= 1) continue;
            var ang = (ih(sn, k, 42) - 0.5) * 1.6 + (side ? 0 : Math.PI);
            var dist = R + (220 + 160 * k) * (1 - u);
            var r2 = (60 + 50 * k) * Math.sin(u * Math.PI * 0.9 + 0.2);
            if (r2 > 2) out.push(blob(ox + Math.cos(ang) * dist, oy + Math.sin(ang) * dist, r2, sn + 7 + k, 0.5));
        }
        return out;
    }
    // ---- Split panels: the old picture is a row of upright slats that draw away, one up, the
    // next down, and the new picture is behind them (user, 2026-12-04: "should be more
    // professional e.g. easing, detail"). Eight slats of slightly different widths. They go
    // in order from the middle outward, not all at once. Each one waits a moment with a
    // glint on its edge, then picks up speed quickly and takes a long time to come to rest
    // (its last stretch is the slowest), so nothing starts or stops abruptly.
    var SPLIT_N = 8, splitCache = { sn: null, xs: null };
    function splitEdges(sn) {
        if (splitCache.sn === sn) return splitCache.xs;
        var ws = [], sum = 0, xs = [0], i;
        for (i = 0; i < SPLIT_N; i++) { ws.push(0.8 + 0.4 * ih(sn, i, 61)); sum += ws[i]; }
        for (i = 0; i < SPLIT_N; i++) xs.push(i === SPLIT_N - 1 ? W : Math.round(xs[i] + ws[i] / sum * W));
        splitCache = { sn: sn, xs: xs };
        return xs;
    }
    function splitEase(u) {            // 0..1: a wait, then a strong start and a long soft finish
        var v = clamp((u - 0.1) / 0.9, 0, 1);
        return v < 0.4 ? 0.5 * Math.pow(v / 0.4, 3.2) : 1 - 0.5 * Math.pow((1 - v) / 0.6, 4);
    }
    function splitPanels(sn, p) {
        var out = [], xs = splitEdges(sn), mid = (SPLIT_N - 1) / 2;
        for (var i = 0; i < SPLIT_N; i++) {
            var far = Math.abs(i - mid) / mid;
            var u = clamp((p - 0.03 - 0.25 * Math.pow(far, 0.85) - 0.035 * ih(sn, i, 62)) / 0.64, 0, 1);
            var e = splitEase(u), h = Math.round(H * e), top = i % 2 === 0;
            // y0..y1 is the part of the column where the new picture shows.
            out.push({ x: xs[i], w: xs[i + 1] - xs[i], y: top ? 0 : H - h, h: h, y0: top ? 0 : H - h, y1: top ? h : H, top: top, e: e, u: u });
        }
        return out;
    }
    var GEO = { key: '' };
    function geometry(fx) {
        var p = fx.p, amp = fx.amp || 1;
        var key = fx.style + '|' + fx.seed + '|' + p.toFixed(5) + '|' + amp;
        if (GEO.key === key) return GEO;
        var sn = strSeed(fx.seed + ':' + fx.style);
        var g = { key: key, sn: sn, d: '', rule: 'nonzero', cov: smooth(p), masked: true };
        var parts, i;
        if (fx.style === 'pixel') {
            g.e = pixelE(p);
            g.d = pixelPath(sn, g.e);
            g.cov = clamp(g.e, 0, 1);
        } else if (fx.style === 'shatter') {
            g.x = strobeX(p);
            var x = clamp(g.x, 0, W);
            g.d = x > 0 ? 'M0 0H' + x.toFixed(1) + 'V' + H + 'H0Z' : '';
            g.cov = x / W;
        } else if (fx.style === 'xmas') {
            // The new picture is everything the ribbon has passed: a slanted edge, hidden under the ribbon.
            g.x = xmasX(p);
            g.d = 'M-8 -8L' + (g.x + XMAS.slant).toFixed(1) + ' -8L' + (g.x - XMAS.slant).toFixed(1) + ' ' + (H + 8) + 'L-8 ' + (H + 8) + 'Z';
            g.cov = clamp(g.x / W, 0, 1);
        } else if (fx.style === 'tear') {
            g.tear = tearShape(sn, p, fx.dur);
            g.d = g.tear.d;
            g.cov = g.tear.cov;
        } else if (fx.style === 'chevron' || fx.style === 'chevronl') {
            // The new picture is everything the chevron's middle line has passed; the band hides the edge.
            g.left = fx.style === 'chevronl';
            g.x = chevronX(p);
            var cx0 = g.left ? W - g.x : g.x, cs = g.left ? -CHEV.slant : CHEV.slant, far = g.left ? W + 8 : -8;
            g.d = 'M' + far + ' -8L' + (cx0 - cs).toFixed(1) + ' -8L' + cx0.toFixed(1) + ' ' + (H / 2) + 'L' + (cx0 - cs).toFixed(1) + ' ' + (H + 8)
                + 'L' + far + ' ' + (H + 8) + 'Z';
            g.cov = clamp((g.x - CHEV.slant / 2) / W, 0, 1);
        } else if (fx.style === 'iris') {
            g.iris = irisMove(p);
            g.d = g.iris.r3 > 0.5 ? roundD(W / 2, H / 2, g.iris.r3) : '';
            g.cov = clamp(Math.pow(g.iris.r3 / IRIS.R, 2), 0, 1);
        } else if (fx.style === 'burn') {
            g.burn = burnShape(sn, p);
            g.d = g.burn.holes.map(function (h) { return polyD(h.pts); }).join('');
            g.cov = clamp(Math.PI / 4 * Math.pow(g.burn.R, 2) / (W * H), 0, 1);
        } else if (fx.style === 'paint') {
            g.blots = inkShapes(sn, p);
            parts = [];
            for (i = 0; i < g.blots.length; i++) {
                parts.push(polyD(g.blots[i].pts));
                for (var j = 0; j < g.blots[i].drops.length; j++) {
                    var dr = g.blots[i].drops[j];
                    if (dr[2] > 0.6) parts.push(circleD(dr[0], dr[1], dr[2]));
                }
            }
            g.d = parts.join('');
            g.cov = smooth(p / 0.82);
        } else if (fx.style === 'glitch') {
            var gb = glitchBeat(sn, p, amp, fx.dur);
            var rows = glitchCells(sn), step = gb.step, pm = gb.pm, b = gb.env * amp;
            parts = [];
            g.gl = gb;
            g.hot = [];        // openings that are flickering or just opened: the overlay's marks gather on them
            var pts = glitchPatches(sn, pm, step);
            for (i = 0; i < pts.length; i++) {
                var pt = pts[i];
                parts.push('M' + pt[0] + ' ' + pt[1] + 'h' + pt[2] + 'v' + pt[3] + 'h-' + pt[2] + 'z');
                if (pt[4]) g.hot.push(pt);
            }
            for (i = 0; i < rows.length; i++) {
                var row = rows[i], run = -1, cells = row.cells;
                // On some steps a row slips sideways (its openings with it).
                var slip = ih(sn, row.r, step + 900) > (gb.beat ? 0.82 : 0.95) ? Math.round((ih(sn, row.r, step + 950) - 0.5) * 220 * b) : 0;
                for (var j = 0; j <= cells.length; j++) {
                    var cell = cells[j], on = false;
                    if (cell) {
                        var dd = pm - cell.t;
                        on = dd >= 0 || (dd > -cell.f && ih(sn, cell.k, step + 500) < 0.55 * (1 + dd / cell.f));
                        if (on && dd < 0.05 && g.hot.length < 360 && ih(sn, cell.k, 9) > 0.5) g.hot.push([cell.x, row.y, cell.w, row.h, 1]);
                    }
                    if (on && run < 0) run = cell.x;
                    if (!on && run >= 0) {
                        var xa = clamp(run + slip, 0, W), xb = clamp((cell ? cell.x : W) + slip, 0, W);
                        if (xb > xa) parts.push('M' + xa + ' ' + row.y + 'H' + xb + 'V' + (row.y + row.h) + 'H' + xa + 'Z');
                        run = -1;
                    }
                }
            }
            g.d = parts.join('');
            g.cov = smooth((pm - 0.18) / 0.66);
        } else if (fx.style === 'curl') {
            g.curl = curlShape(p, amp);
            g.d = g.curl.peel.length > 2 ? polyD2(g.curl.peel) : '';
            g.cov = clamp(g.curl.area / (W * H), 0, 1);
        } else if (fx.style === 'liquid') {
            g.blobs = liquidShapes(sn, p);
            g.d = g.blobs.map(function (b) { return polyD2(b.pts); }).join('');
            g.cov = smooth(clamp(p / 0.85, 0, 1));
        } else if (fx.style === 'split') {
            g.panels = splitPanels(sn, p);
            g.d = g.panels.map(function (r) {
                return r.h > 0.5 ? 'M' + r.x + ' ' + r.y + 'H' + (r.x + r.w) + 'V' + (r.y + r.h) + 'H' + r.x + 'Z' : '';
            }).join('');
            g.cov = g.panels.reduce(function (a, r) { return a + r.w * r.h; }, 0) / (W * H);
        } else {
            g.masked = false;
        }
        if (g.masked) setRegion(g.d, g.rule);
        GEO = g;
        return g;
    }

    // ------------------------------------------------------------------
    // Filters set per frame
    // ------------------------------------------------------------------
    function setWarp(scale, p) {
        ensureSvg();
        // The field flows as the effect plays: it tightens across the frame and loosens down
        // it, so its bends drift toward the top left across and away from it down the frame.
        attr('xv-warp-turb', 'baseFrequency', (0.0023 + 0.0008 * p + 0.00012 * Math.sin(p * 5.1)).toFixed(6) + ' '
            + (0.0052 - 0.0012 * p + 0.00015 * Math.cos(p * 4.3)).toFixed(6));
        // Red bends a little further than green and blue a little less: rainbow fringes
        // that grow with the bend.
        attr('xv-warp-r', 'scale', (scale * 1.15).toFixed(2));
        attr('xv-warp-g', 'scale', scale.toFixed(2));
        attr('xv-warp-b', 'scale', (scale * 0.85).toFixed(2));
    }
    // How hard the warp bends: up smoothly to the swap, down smoothly to nothing a little
    // before the end, so the new picture comes to rest clean.
    function warpEnv(p) { return smooth(p / 0.5) * (1 - smooth((p - 0.5) / 0.44)); }
    function setGlitch(sn, gb) {
        ensureSvg();
        var step = gb.step;
        attr('xv-gl-turb', 'seed', String(1 + mod(sn + step * 13, 997)));
        // Wide slices on a beat, fine ones between beats.
        var fq = gb.beat ? 0.005 + 0.022 * ih(sn, step, 2) : 0.012 + 0.05 * ih(sn, step, 2);
        attr('xv-gl-turb', 'baseFrequency', '0 ' + fq.toFixed(4));
        var tv = [];
        for (var i = 0; i < 32; i++) {
            var h = ih(sn, step * 31 + i, 3);
            tv.push(h < 0.58 ? '0.5' : ih(sn, step * 31 + i, 4).toFixed(3));
        }
        attr('xv-gl-tab', 'tableValues', tv.join(' '));
        attr('xv-gl-d1', 'scale', gb.tear.toFixed(1));
        attr('xv-gl-d2', 'scale', (gb.tear * 1.35).toFixed(1));
        attr('xv-gl-jump', 'dx', gb.jx.toFixed(1));
        attr('xv-gl-jump', 'dy', gb.jy.toFixed(1));
        attr('xv-gl-offr', 'dx', gb.split.toFixed(1));
        attr('xv-gl-offb', 'dx', (-gb.split).toFixed(1));
    }
    function setBlur(x) {
        ensureSvg();
        attr('xv-blur-amt', 'stdDeviation', x.toFixed(2) + ' 0.15');
    }

    // ---- Easing. Nothing in an effect moves at a constant rate: it starts and stops softly.
    function easeIn(x, n) { return Math.pow(clamp(x, 0, 1), n || 3); }
    function easeOut(x, n) { return 1 - Math.pow(1 - clamp(x, 0, 1), n || 3); }
    function easeIO(x) { x = clamp(x, 0, 1); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
    function gauss(x, w) { x /= w; return Math.exp(-x * x); }

    // A soft round opening as a CSS mask on the element (an ellipse that touches the middle of
    // each side at 100%). a0..a1 is the feathered rim, in percent of that ellipse; it follows
    // a smooth curve, so the rim has no visible start or end. `hole` turns it inside out.
    var RIM = [[0, 1], [0.15, 0.94], [0.3, 0.78], [0.5, 0.5], [0.7, 0.22], [0.85, 0.06], [1, 0]];
    function roundMask(el, a0, a1, hole) {
        var st = [];
        for (var i = 0; i < RIM.length; i++) {
            var al = hole ? 1 - RIM[i][1] : RIM[i][1];
            st.push('rgba(0,0,0,' + al.toFixed(3) + ') ' + (a0 + (a1 - a0) * RIM[i][0]).toFixed(2) + '%');
        }
        var m = 'radial-gradient(ellipse 50% 50% at 50% 50%, ' + st.join(', ') + ')';
        el.style.webkitMaskImage = m;
        el.style.maskImage = m;
        el.style.maskMode = '';
    }

    // Light streaks are one small picture, made once, drawn stretched and turned: a line of
    // light with a soft width, a bright head and a tail that fades to nothing. `core` is the
    // colour of the middle of the head, `glow` the colour it falls off to.
    var STREAK_W = 192, STREAK_H = 12, streakTiles = {};
    function streakTile(name, core, glow) {
        if (streakTiles[name]) return streakTiles[name];
        var c = document.createElement('canvas');
        c.width = STREAK_W; c.height = STREAK_H;
        var g = c.getContext('2d'), img = g.createImageData(STREAK_W, STREAK_H), d = img.data;
        for (var y = 0; y < STREAK_H; y++) {
            var v = (y + 0.5) / STREAK_H * 2 - 1, across = Math.exp(-v * v * 5.5) * (1 - v * v);
            for (var x = 0; x < STREAK_W; x++) {
                var u = (x + 0.5) / STREAK_W;
                var along = Math.pow(u, 1.7) * (1 - smooth((u - 0.93) / 0.07));
                var a = clamp(across * along, 0, 1), hot = Math.pow(a, 1.6), i = (y * STREAK_W + x) * 4;
                d[i] = Math.round(glow[0] + (core[0] - glow[0]) * hot);
                d[i + 1] = Math.round(glow[1] + (core[1] - glow[1]) * hot);
                d[i + 2] = Math.round(glow[2] + (core[2] - glow[2]) * hot);
                d[i + 3] = Math.round(255 * a);
            }
        }
        g.putImageData(img, 0, 0);
        streakTiles[name] = c;
        return c;
    }
    // One streak from its tail (x0, y0) to its head (x1, y1), `w` wide. `k` is the canvas scale.
    function streak(ctx, k, tile, x0, y0, x1, y1, w, alpha) {
        var dx = x1 - x0, dy = y1 - y0, len = Math.sqrt(dx * dx + dy * dy);
        if (alpha < 0.004 || len < 0.01) return;
        var ux = dx / len, uy = dy / len;
        ctx.globalAlpha = alpha > 1 ? 1 : alpha;
        ctx.setTransform(k * ux * len / STREAK_W, k * uy * len / STREAK_W, -k * uy * w / STREAK_H, k * ux * w / STREAK_H,
            k * (x0 + uy * w / 2), k * (y0 - ux * w / 2));
        ctx.drawImage(tile, 0, 0);
    }
    function scaleOf(ctx) { var m = ctx.getTransform ? ctx.getTransform() : null; return (m && m.a) || 1; }

    // ---- Zoom-through: one camera move through two pictures, the old one near and the new one
    // far (user, 2026-12-04: "it should put the background out of focus and have it fly through
    // blurring the details - make it much more high fidelity"). ZM_E is how far along the
    // move the camera is: it speeds up to the swap, then slows and overshoots a little before
    // it settles. Both pictures follow it, a fixed distance apart, so they move as one.
    var ZM = { m: 0.3, c1: 1.8, depth: 1.25, depthIn: 0.8 };
    function zoomE(p) {
        var m = ZM.m, c1 = ZM.c1, c3 = c1 + 1;
        var a = (c1 + 3) * m / (3 * (1 - m) + (c1 + 3) * m);     // the speed is the same on both sides of m
        if (p <= m) { var u = Math.max(0, p) / m; return a * u * u * u; }
        var x = (Math.min(1, p) - m) / (1 - m) - 1;
        return a + (1 - a) * (1 + c3 * x * x * x + c1 * x * x);
    }
    var ZMV = { key: '' };
    function zoomMove(p, amp) {
        var key = p.toFixed(5) + '|' + amp;
        if (ZMV.key === key) return ZMV;
        var depth = ZM.depth * (0.5 + 0.5 * amp), d = 0.004;
        var p0 = Math.max(0, p - d), p1 = Math.min(1, p + d), E = zoomE(p);
        var v = Math.abs(zoomE(p1) - zoomE(p0)) / (p1 - p0) * depth;       // how fast the scale grows (per unit of p)
        var a = (ZM.c1 + 3) * ZM.m / (3 * (1 - ZM.m) + (ZM.c1 + 3) * ZM.m);
        var arrive = ZM.m + (1 - ZM.c1 / (ZM.c1 + 1)) * (1 - ZM.m);       // the new picture reaches full size here
        // The new picture starts nearer than the old one ends (it has less far to come), so it
        // fills the frame sooner and has longer to settle.
        var zo = depth * E, zi = ZM.depthIn * (0.5 + 0.5 * amp) * (E - 1);
        var m = { key: key, p: p, v: v, vmax: depth * 3 * a / ZM.m, zo: zo, zi: zi, so: Math.exp(zo), si: Math.exp(zi), arrive: arrive };
        // Out of focus by the distance from where the picture is sharp (in frame pixels).
        m.fo = 40 * Math.pow(zo, 1.25);
        m.fi = 30 * Math.pow(Math.abs(zi), 1.15);
        // The new picture is seen through a soft round opening that grows with it. While the
        // picture is smaller than the frame the opening stays inside it, so no edge of the
        // picture ever shows (2026-12-04: a 3D scene's picture is solid to its edges); once it
        // fills the frame the opening runs out past the corners.
        // rf..Rf is its feathered rim in half-frames (1 touches the middle of each side).
        var grow = smooth((p - 0.12) / (arrive - 0.12)), open = clamp((p - arrive) / 0.24, 0, 1.4);
        var Rf = p < arrive ? m.si * (0.14 + 0.86 * grow) : 1 + 1.25 * open;
        var rf = p < arrive ? Rf * (0.2 + 0.3 * grow) : 0.5 + 1.15 * open;
        m.a1 = Rf / m.si * 100;
        m.a0 = rf / m.si * 100;
        m.inShown = smooth((p - 0.12) / 0.1);
        // The old picture dims a little as it passes the camera, so the eye goes to the new one.
        m.outLit = 1 + 0.05 * smooth(p / ZM.m) - 0.12 * smooth((p - ZM.m) / (arrive - ZM.m));
        // The old picture gets a hole just inside the solid part of that opening (never
        // wider: the two must not leave a gap), and is gone once the opening covers the frame.
        m.core = rf;
        m.outShown = 1 - smooth((rf - 1.42) / 0.2);
        ZMV = m;
        return m;
    }

    // ---- Light speed: a hyperspace jump (user, 2026-12-04: "needs a lot more work. much more
    // detailed, more dynamics, more profesional"). One speed curve drives everything: the
    // stars creep, the speed climbs slowly and then very fast into the jump (the fourth power
    // of the time), holds for an instant, and falls away quickly at first and then gently as
    // the ship drops out. `run` is the distance flown so far (the curve's own integral, in
    // closed form, so any frame can be drawn without the frames before it).
    var LS = { p0: 0.05, pc: 0.5, p1: 0.95, creep: 0.22, top: 15 };
    var LSV = { key: '' };
    function lightMove(p, amp) {
        var key = p.toFixed(5) + '|' + amp;
        if (LSV.key === key) return LSV;
        var k = 0.5 + 0.5 * amp, rise = LS.pc - LS.p0, fall = LS.p1 - LS.pc;
        var u = clamp((p - LS.p0) / rise, 0, 1), w = clamp((p - LS.pc) / fall, 0, 1);
        var up = u * u * u * u, down = Math.pow(1 - w, 3);
        var m = { key: key, p: p, n: p < LS.pc ? up : down };              // the speed now, 0..1
        m.v = LS.creep + LS.top * m.n;
        m.run = LS.creep * p + LS.top * (rise * Math.pow(u, 5) / 5 + (p >= LS.pc ? fall * (1 - Math.pow(1 - w, 4)) / 4 : 0));
        var settle = smooth(p / 0.12);
        // The old picture leans in and its light goes down, so the stars show over it (over a
        // bright 3D scene they were lost, 2026-12-04); then it rushes at the camera and
        // brightens into the jump.
        m.so = 1 + 0.014 * settle + 0.62 * Math.pow(up, 1.1) * k;
        m.bo = 15 * Math.pow(up, 1.2) * k;
        var lit = Math.pow(up, 0.9);
        m.lito = (1 - 0.48 * smooth(p / 0.26) * k) * (1 - lit) + (1 + 0.42 * k) * lit;
        m.outShown = 1 - smooth((p - (LS.pc - 0.04)) / 0.07);
        // The new one arrives stretched and bright and settles as the speed falls away.
        m.si = 1 + 0.5 * Math.pow(down, 1.25) * k;
        m.bi = 13 * Math.pow(down, 1.5) * k;
        m.liti = 1 + 0.5 * Math.pow(down, 1.2) * k;
        m.inShown = smooth((p - (LS.pc - 0.03)) / 0.07);
        LSV = m;
        return m;
    }

    // ------------------------------------------------------------------
    // Slides
    // ------------------------------------------------------------------
    function paint(slide, fx) {
        var el = slide.el;
        var incoming = slide === fx.inn;
        var p = fx.p, amp = fx.amp || 1;
        if (!fx.seed) fx.seed = (fx.inn && fx.inn.el && fx.inn.el.id) || 'fx';
        el.style.filter = '';
        setMask(el, '');
        el.style.transform = '';
        if (p > 0.985) {
            // The new slide is whole; the old one is gone (no last-frame flash).
            el.style.opacity = incoming ? '' : '0';
            return incoming ? 1 : 0;
        }
        if (el.__fxo) { el.style.transformOrigin = ''; el.style.backfaceVisibility = ''; el.__fxo = false; }
        var g = geometry(fx);
        var o = 1, shown = 1;
        var sm = smooth(p);
        if (g.masked) {
            setMask(el, incoming ? 'inn' : 'out');
            o = incoming ? g.cov : 1 - g.cov;
        }
        if (fx.style === 'glitch') {
            // Both pictures are one signal: on each step of the beat the whole frame jumps,
            // rolls, tears into slices and splits into colours together, and pulses in
            // brightness. All of it happens inside the filter, so neither element moves and
            // the two masks stay edge to edge. After the last beat the picture is clean.
            var gb = g.gl;
            if (gb.burst > 0.03) {
                setGlitch(g.sn, gb);
                el.style.filter = 'url(#xv-glitch) brightness(' + gb.lit.toFixed(3) + ')'
                    + (gb.beat ? ' contrast(' + (1 + 0.14 * gb.env).toFixed(3) + ') saturate(' + (1 + 0.3 * gb.env).toFixed(3) + ')' : '')
                    + (gb.hue ? ' hue-rotate(' + gb.hue.toFixed(1) + 'deg)' : '');
            }
        } else if (fx.style === 'burn') {
            if (!incoming) {
                // The old frame heats: browner, then brighter near the end.
                var heat = smooth(p / 0.7);
                el.style.filter = 'sepia(' + (0.55 * heat).toFixed(3) + ') saturate(' + (1 + 0.5 * heat).toFixed(3)
                    + ') brightness(' + (1 + 0.12 * heat).toFixed(3) + ')';
            } else if (p < 0.45) {
                el.style.filter = 'brightness(' + (1 + 0.35 * (1 - p / 0.45)).toFixed(3) + ')';
            }
        } else if (fx.style === 'paint') {
            if (incoming) el.style.filter = 'saturate(' + (1 + 0.25 * bell(p)).toFixed(3) + ')';
        } else if (fx.style === 'warp') {
            // The whole picture bends: up to about a tenth of the frame's width either way
            // at the swap (it was about a fiftieth). The old picture stays solid until the
            // new one is nearly so, so nothing shows through between two solid pictures.
            var we = warpEnv(p), sc = Math.pow(we, 1.1) * 560 * amp;
            setWarp(sc, p);
            if (incoming) {
                shown = smooth((p - 0.24) / 0.4);
                el.style.transform = 'scale(' + (1.16 - 0.16 * sm).toFixed(4) + ') rotate(' + (-2.6 * (1 - sm) * amp).toFixed(3) + 'deg)';
            } else {
                shown = 1 - smooth((p - 0.42) / 0.36);
                el.style.transform = 'scale(' + (1 + 0.2 * sm).toFixed(4) + ') rotate(' + (2.6 * sm * amp).toFixed(3) + 'deg)';
            }
            if (sc > 1 && shown > 0.02) el.style.filter = 'url(#xv-warp) brightness(' + (1 + 0.06 * we * amp).toFixed(3) + ')';
            o = incoming ? smooth((p - 0.3) / 0.4) : 1 - smooth((p - 0.3) / 0.4);
        } else if (fx.style === 'pixel') {
            // Mask only.
        } else if (fx.style === 'lightleak') {
            // The blur fades with the slide, so a solid picture's soft rim never comes inside the frame.
            var blur = bell(p) * 7 * amp * (p < 0.55 ? 1 : clamp((1 - sm) * 3.2, 0, 1));
            setBlur(blur);
            var warm = bell(p) * amp;
            var lit = 1 + 0.28 * warm + 0.3 * leakFlash(p) * amp;
            el.style.filter = (blur > 0.4 ? 'url(#xv-blur) ' : '') + 'brightness(' + lit.toFixed(3)
                + ') sepia(' + (0.22 * warm).toFixed(3) + ')';
            // The swap is tighter than before and sits under the flash. Each picture slides
            // sideways a little while it is enlarged by more than twice that slide, so its
            // edge stays outside the frame (2026-12-04: it used to slide 90 to 120 px at 3 to
            // 6% larger, which showed the edge of a 3D scene's solid picture).
            if (incoming) {
                shown = smooth((p - 0.36) / 0.24);
                el.style.transform = 'translateX(' + ((1 - sm) * 34 * amp).toFixed(2) + 'px) scale(' + (1.08 - 0.08 * sm).toFixed(4) + ')';
            } else {
                shown = 1 - smooth((p - 0.30) / 0.24);
                el.style.transform = 'translateX(' + (-sm * 40 * amp).toFixed(2) + 'px) scale(' + (1 + 0.09 * sm).toFixed(4) + ')';
            }
            o = shown;
        } else if (fx.style === 'shatter') {
            // Strobe wipe: mask only; the bar is on the overlay.
        } else if (fx.style === 'cube') {
            // Both faces turn about the cube's centre, half a frame behind the screen.
            var ce = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
            // Out to the cube's surface, turn about its centre, back again: at rest the face is the frame.
            el.__fxo = true;
            el.style.backfaceVisibility = 'hidden';
            el.style.transform = 'perspective(2400px) translateZ(-960px) rotateY('
                + ((incoming ? 90 * (1 - ce) : -90 * ce) * Math.min(1, amp + 0.2)).toFixed(3) + 'deg) translateZ(960px)';
            el.style.filter = 'brightness(' + (incoming ? 0.5 + 0.5 * ce : 1 - 0.5 * ce).toFixed(3) + ')';
            o = incoming ? ce : 1 - ce;
        } else if (fx.style === 'zoom') {
            // The camera flies through the old picture into the new one. Each picture is
            // scaled by where the camera is and out of focus by how far it is from where it
            // is sharp. (A true smear along the rays was tried as an SVG displacement filter:
            // right to look at, but about 80 ms per copy in the frame renderer, 2026-12-04.
            // The streaks on the overlay carry the speed instead.)
            var zm = zoomMove(p, amp), zf = '', zb;
            if (incoming) {
                shown = zm.inShown;
                if (shown > 0.004) {
                    el.style.transform = 'scale(' + zm.si.toFixed(5) + ')';
                    zb = zm.fi / zm.si;
                    zf = zb > 0.3 ? 'blur(' + zb.toFixed(2) + 'px) ' : '';
                    var zl = 1 + 0.16 * clamp(-zm.zi / ZM.depthIn, 0, 1);
                    if (zl > 1.004) zf += 'brightness(' + zl.toFixed(3) + ')';
                    el.style.filter = zf.trim();
                    if (zm.core < 1.43) roundMask(el, zm.a0, zm.a1, false);
                }
                o = smooth((p - 0.3) / 0.3);
            } else {
                shown = zm.outShown;
                if (shown > 0.004) {
                    el.style.transform = 'scale(' + zm.so.toFixed(5) + ')';
                    zb = zm.fo / zm.so;
                    zf = zb > 0.3 ? 'blur(' + zb.toFixed(2) + 'px) ' : '';
                    zf += 'brightness(' + zm.outLit.toFixed(3) + ')';
                    el.style.filter = zf.trim();
                    var zh = 0.92 * zm.core / zm.so * 100;
                    if (zh > 0.4) roundMask(el, zh * 0.4, zh, true);
                }
                o = 1 - smooth((p - 0.3) / 0.3);
            }
        } else if (fx.style === 'lightspeed') {
            // The old picture leans in, then rushes at the camera, brightens and goes soft
            // into the jump; the new one comes out of the flare large, bright and soft, and
            // settles as the speed falls away. Neither is ever smaller than the frame, so no
            // edge of a picture shows.
            var ls = lightMove(p, amp);
            if (incoming) {
                shown = ls.inShown;
                if (shown > 0.004) {
                    if (ls.si > 1.0004) el.style.transform = 'scale(' + ls.si.toFixed(5) + ')';
                    el.style.filter = ((ls.bi > 0.3 ? 'blur(' + ls.bi.toFixed(2) + 'px) ' : '') + (ls.liti > 1.004 ? 'brightness(' + ls.liti.toFixed(3) + ')' : '')).trim();
                }
            } else {
                shown = ls.outShown;
                if (shown > 0.004) {
                    el.style.transform = 'scale(' + ls.so.toFixed(5) + ')';
                    el.style.filter = (ls.bo > 0.3 ? 'blur(' + ls.bo.toFixed(2) + 'px) ' : '') + 'brightness(' + ls.lito.toFixed(3) + ')';
                }
            }
            o = incoming ? smooth((p - 0.4) / 0.2) : 1 - smooth((p - 0.4) / 0.2);
        } else if (fx.style === 'liquid') {
            var wob = Math.pow(bell(p), 1.3) * 55 * amp;
            setWarp(wob, p);
            if (wob > 1) el.style.filter = 'url(#xv-warp)';
            // (The new picture is not scaled any more: scaled, its mask no longer met the old one's.)
        } else if (fx.style === 'split') {
            // Neither picture is scaled or moved (2026-12-04: the old one used to shrink to
            // 96%, which showed its edges once a 3D scene's solid picture took part, and a
            // scaled picture no longer lines up with its mask). The old picture only loses a
            // little light as its slats draw away; the depth is drawn on the overlay.
            if (!incoming) el.style.filter = 'brightness(' + (1 - 0.22 * smooth(p / 0.8)).toFixed(3) + ')';
        } else if (fx.style === 'curl') {
            if (!incoming) el.style.filter = 'brightness(' + (1 - 0.08 * smooth(p)).toFixed(3) + ')';
        } else if (fx.style === 'lens') {
            // The picture is only seen through the lens's opening (the overlay is solid around
            // it), so it may turn with the lens: its edges stay behind the lens body. The old
            // picture turns away to edge-on, the new one turns in from edge-on.
            var lm = lensMove(p);
            el.__fxo = true;
            el.style.backfaceVisibility = 'hidden';
            if (incoming) {
                shown = p >= SWAP_AT.lens ? 1 : 0;
                if (shown) el.style.transform = 'perspective(2400px) rotateY(' + (-(180 - lm.deg)).toFixed(3) + 'deg) scale(' + (1 + 0.07 * lm.tight).toFixed(4) + ')';
                if (shown && lm.tight > 0.02) el.style.filter = 'brightness(' + (1 - 0.3 * lm.side).toFixed(3) + ')';
            } else {
                shown = p < SWAP_AT.lens ? 1 : 0;
                if (shown) el.style.transform = 'perspective(2400px) rotateY(' + lm.deg.toFixed(3) + 'deg) scale(' + (1 + 0.07 * lm.tight).toFixed(4) + ')';
                if (shown && lm.tight > 0.02) el.style.filter = 'brightness(' + (1 - 0.3 * lm.side).toFixed(3) + ')';
            }
            o = incoming ? (p >= SWAP_AT.lens ? 1 : 0) : (p < SWAP_AT.lens ? 1 : 0);
        } else if (fx.style === 'shutter') {
            // The curtains are on the overlay. The new picture opens a touch over-exposed and
            // settles, like the first frame after a shutter opens.
            var shm = shutterMove(p);
            if (incoming) {
                shown = p >= SWAP_AT.shutter ? 1 : 0;
                var ex = Math.pow(1 - shm.open, 2) * amp;
                if (shown && ex > 0.01) el.style.filter = 'brightness(' + (1 + 0.75 * ex).toFixed(3) + ') saturate(' + (1 - 0.25 * ex).toFixed(3) + ')';
            } else {
                shown = p < SWAP_AT.shutter ? 1 : 0;
                if (shown) el.style.filter = 'brightness(' + (1 - 0.18 * shm.close).toFixed(3) + ')';
            }
            o = shown;
        } else if (fx.style === 'whip') {
            // One pan through both pictures: the old one runs off to the left and smears, the
            // new one comes round from the right, smeared, and stops with a small settle. The
            // slide and the smear happen inside a filter on a repeating copy of the picture, so
            // the element itself never moves and no edge of it comes into the frame.
            var wm = whipMove(p, amp), bw = (el.offsetWidth || W) / W;
            if (incoming) {
                shown = smooth((p - (SWAP_AT.whip - 0.07)) / 0.14);
                if (shown > 0.004 && (wm.blurIn > 0.4 || Math.abs(wm.dxIn) > 0.5)) {
                    setWhip('inn', wm.dxIn * bw, wm.blurIn * bw);
                    el.style.filter = 'url(#xv-whip-inn)';
                }
            } else {
                shown = 1 - smooth((p - (SWAP_AT.whip - 0.07)) / 0.14);
                if (shown > 0.004 && (wm.blurOut > 0.4 || Math.abs(wm.dxOut) > 0.5)) {
                    setWhip('out', wm.dxOut * bw, wm.blurOut * bw);
                    el.style.filter = 'url(#xv-whip-out)';
                }
            }
            o = shown;
        } else if (fx.style === 'whipy') {
            // The whip pan up the frame: as whip, with the travel and the smear down the picture.
            var wv = whipMove(p, amp), bh = (el.offsetHeight || H) / H, vk = H / W * 1.25;
            if (incoming) {
                shown = smooth((p - (SWAP_AT.whipy - 0.07)) / 0.14);
                if (shown > 0.004 && (wv.blurIn > 0.4 || Math.abs(wv.dxIn) > 0.5)) {
                    setWhip('inn', wv.dxIn * vk * bh, wv.blurIn * vk * bh, true);
                    el.style.filter = 'url(#xv-whipv-inn)';
                }
            } else {
                shown = 1 - smooth((p - (SWAP_AT.whipy - 0.07)) / 0.14);
                if (shown > 0.004 && (wv.blurOut > 0.4 || Math.abs(wv.dxOut) > 0.5)) {
                    setWhip('out', wv.dxOut * vk * bh, wv.blurOut * vk * bh, true);
                    el.style.filter = 'url(#xv-whipv-out)';
                }
            }
            o = shown;
        } else if (fx.style === 'tear') {
            // The wipe's edge is the mask (torn into blocks). Both pictures go through the glitch
            // filter while the edge crosses: their slices tear a little and split into colours, and
            // in the last two frames the whole frame jumps down and back up as the new picture
            // settles. All of it is inside the filter: neither element moves, the masks stay edge to edge.
            var ts = g.tear, tjy = ts.step === ts.N - 2 ? 9 * amp : ts.step === ts.N - 1 ? -4 * amp : 0;
            if (ts.env * amp > 0.05 || tjy) {
                setGlitch(g.sn, { step: ts.step + 40, beat: false, tear: 34 * ts.env * amp, jx: 0, jy: tjy, split: 9 * ts.env * amp });
                el.style.filter = 'url(#xv-glitch)';
            }
        } else if (fx.style === 'glitchcut') {
            // A cut inside three or four frames of a broken signal: the old picture tears and splits
            // into colours, the new one is there on the next frame, still torn, and is clean a frame later.
            var gc = glitchCutMove(g.sn, p, amp);
            shown = incoming ? (gc.after ? 1 : 0) : (gc.after ? 0 : 1);
            if (shown && (gc.tear > 1 || Math.abs(gc.jx) > 0.5)) {
                setGlitch(g.sn, { step: gc.step + 70, beat: true, tear: gc.tear, jx: gc.jx, jy: gc.jy, split: gc.split });
                el.style.filter = 'url(#xv-glitch) brightness(' + gc.lit.toFixed(3) + ')';
            }
            o = shown;
        } else if (fx.style === 'flythrough') {
            // One move in depth: the old picture recedes (to a third of its size), goes out of focus
            // and fades; the new one comes forward from far away into focus. A picture smaller than
            // the frame has a soft edge (boxMask), so no hard edge of it shows.
            var fe = easeIO4(p);
            if (incoming) {
                shown = smooth((p - 0.3) / 0.42);
                var fsi = 0.2 + 0.8 * fe, fbi = 18 * (1 - fe) * (1 - fe) * amp;
                if (shown > 0.004) {
                    if (fsi < 0.9995) { el.style.transform = 'scale(' + fsi.toFixed(5) + ')'; boxMask(el, 7); }
                    if (fbi > 0.3) el.style.filter = 'blur(' + fbi.toFixed(2) + 'px)';
                }
            } else {
                shown = 1 - smooth((p - 0.18) / 0.44);
                var fso = 1 - 0.7 * fe, fbo = 16 * Math.pow(fe, 0.8) * amp;
                if (shown > 0.004) {
                    if (fso < 0.9995) { el.style.transform = 'scale(' + fso.toFixed(5) + ')'; boxMask(el, 7); }
                    el.style.filter = ((fbo > 0.3 ? 'blur(' + fbo.toFixed(2) + 'px) ' : '') + 'brightness(' + (1 - 0.3 * fe).toFixed(3) + ')').trim();
                }
            }
            o = incoming ? smooth((p - 0.3) / 0.42) : 1 - smooth((p - 0.3) / 0.42);
        } else if (fx.style === 'titlepush') {
            // The old picture flies into the lens (1 to 5.6 times its size, faster and faster) and is
            // gone in the last fifth; the new one comes up from a little small and settles. A solid
            // picture (a 3D scene, a video) settles from a little large instead: it must cover the frame.
            var tm = titleMove(p, amp);
            if (incoming) {
                shown = tm.inShown;
                if (shown > 0.004) {
                    var tsi = solidEl(el) ? 1 + 0.1 * (1 - tm.u) : 0.8 + 0.2 * tm.u;
                    if (Math.abs(tsi - 1) > 0.0005) el.style.transform = 'scale(' + tsi.toFixed(5) + ')';
                    if (tsi < 0.9995) boxMask(el, 6);
                    if (tm.bi > 0.3) el.style.filter = 'blur(' + tm.bi.toFixed(2) + 'px)';
                }
            } else {
                shown = tm.outShown;
                if (shown > 0.004) {
                    el.style.transform = 'scale(' + tm.so.toFixed(5) + ')';
                    if (tm.bo > 0.3) el.style.filter = 'blur(' + (tm.bo / tm.so).toFixed(2) + 'px)';
                }
            }
            o = incoming ? smooth((p - 0.5) / 0.3) : 1 - smooth((p - 0.5) / 0.3);
        } else if (fx.style === 'chevron' || fx.style === 'chevronl' || fx.style === 'iris') {
            // Mask only: the solid shapes are on the overlay.
        } else if (fx.style === 'softcut' || fx.style === 'dissolve') {
            // The new picture comes up over the old one, which stays solid under it until late (two
            // half-shown pictures would let the background through between them). The soft cut also
            // puts the old one out of focus and brings the new one into focus; a blurred solid picture
            // (a 3D scene, a video) is a touch larger, so its soft rim stays outside the frame.
            var xb = fx.style === 'softcut' ? 20 * amp * (incoming ? Math.pow(1 - p, 2) : easeOut(p, 2)) : 0;
            shown = incoming ? clamp(p / 0.985, 0, 1) : 1 - easeIn(p, 2.5);
            if (xb > 0.3 && shown > 0.004) {
                el.style.filter = 'blur(' + xb.toFixed(2) + 'px)';
                if (solidEl(el)) el.style.transform = 'scale(' + (1 + 0.0026 * xb).toFixed(5) + ')';
            }
            o = incoming ? p : 1 - p;
        } else if (fx.style === 'flash') {
            // A burn of warm light (on the overlay); the pictures change under its brightest frame.
            var ff = flashEnv(p) * amp;
            shown = incoming ? (p >= SWAP_AT.flash ? 1 : 0) : (p < SWAP_AT.flash ? 1 : 0);
            if (shown && ff > 0.01) el.style.filter = 'brightness(' + (1 + 0.9 * ff).toFixed(3) + ') sepia(' + (0.3 * ff).toFixed(3) + ') saturate(' + (1 + 0.3 * ff).toFixed(3) + ')';
            o = shown;
        } else if (fx.style === 'radial') {
            // A hard cut inside a few frames of zoom blur: the old picture lunges at the camera, the
            // new one is there on the next frame, still large and bright, and is at rest at once.
            // The blur along the rays is a layer over both (zoomBlur), set from the overlay.
            var rm = radialMove(p, amp);
            shown = incoming ? (rm.before ? 0 : 1) : (rm.before ? 1 : 0);
            if (shown) {
                var rs = incoming ? rm.si : rm.so;
                if (rs > 1.0005) el.style.transform = 'scale(' + rs.toFixed(5) + ')';
                if (rm.lit > 1.004) el.style.filter = 'brightness(' + rm.lit.toFixed(3) + ')';
            }
            o = shown;
        } else if (fx.style === 'vanish') {
            // The old picture shrinks to the centre (to a fifth) and fades into the background; the
            // new one comes up behind it.
            var ve = easeIn(p / 0.8, 1.8);
            if (incoming) {
                shown = smooth((p - 0.38) / 0.5);
                var vsi = 1 + 0.05 * (1 - easeOut((p - 0.38) / 0.6, 3));
                if (shown > 0.004 && vsi > 1.0005) el.style.transform = 'scale(' + vsi.toFixed(5) + ')';
            } else {
                shown = 1 - smooth((p - 0.34) / 0.46);
                if (shown > 0.004) {
                    var vso = 1 - 0.8 * ve;
                    if (vso < 0.9995) { el.style.transform = 'scale(' + vso.toFixed(5) + ')'; boxMask(el, 6); }
                    if (ve > 0.03) el.style.filter = 'blur(' + (5 * ve * amp).toFixed(2) + 'px)';
                }
            }
            o = incoming ? smooth((p - 0.38) / 0.5) : 1 - smooth((p - 0.38) / 0.5);
        } else if (fx.style === 'punch') {
            // The old picture is blown up 16 times about one of its own panels or pictures (the
            // largest that is not the whole frame; else its centre), faster and faster, until that
            // panel has filled the frame and gone past; the new picture is behind it, a little
            // large, and drifts back to rest. The blur along the rays is the layer over both.
            var pm = punchMove(p, amp);
            if (incoming) {
                shown = pm.inShown;
                if (shown > 0.004) {
                    if (pm.si > 1.0005) el.style.transform = 'scale(' + pm.si.toFixed(5) + ')';
                    if (pm.bi > 0.3) el.style.filter = 'blur(' + pm.bi.toFixed(2) + 'px)';
                }
            } else {
                shown = pm.outShown;
                if (shown > 0.004) {
                    var za = zoomAnchor(el), zw = el.offsetWidth || W, zhh = el.offsetHeight || H;
                    el.style.transform = 'translate(' + ((za[0] - zw / 2) * (1 - pm.so)).toFixed(2) + 'px,' + ((za[1] - zhh / 2) * (1 - pm.so)).toFixed(2)
                        + 'px) scale(' + pm.so.toFixed(5) + ')';
                    if (pm.lit > 1.004) el.style.filter = 'brightness(' + pm.lit.toFixed(3) + ')';
                }
            }
            o = incoming ? smooth((p - 0.6) / 0.22) : 1 - smooth((p - 0.6) / 0.22);
        } else if (fx.style === 'slam') {
            // The opening's own cut (user 2026-12-02): the old frame rushes at the camera
            // and whites out; the new one slams in from 1.4x with motion blur, overshoots
            // a hair below full size, and shakes as it settles. The first slide slams in
            // from the dark (no old frame).
            var sw = SWAP_AT.slam;
            if (incoming) {
                var si = clamp((p - (sw - 0.04)) / (1 - sw + 0.04), 0, 1);
                shown = smooth((p - (sw - 0.07)) / 0.09);
                var land = backOut(si), shake = amp * Math.pow(1 - si, 2.2) * 18;
                var step2 = Math.floor(p * 46);
                var jx = (ih(g.sn, step2, 21) - 0.5) * 2 * shake, jy = (ih(g.sn, step2, 22) - 0.5) * 2 * shake;
                var ssc = 1.4 - 0.4 * land;
                // A solid picture (a 3D scene's canvas, a video) must cover the frame through
                // the overshoot and the shake, or its edge shows; a slide's see-through page
                // keeps the bounce below full size.
                if (el.tagName === 'CANVAS' || el.tagName === 'VIDEO') ssc = Math.max(ssc, 1 + shake * 0.0042);
                el.style.transform = 'translate(' + jx.toFixed(2) + 'px,' + jy.toFixed(2) + 'px) scale(' + ssc.toFixed(4) + ')';
                var bl = 16 * Math.pow(1 - clamp(si / 0.5, 0, 1), 2) * amp;
                var br = 1 + 1.2 * Math.pow(1 - clamp(si / 0.42, 0, 1), 2) * amp;
                el.style.filter = (bl > 0.3 ? 'blur(' + bl.toFixed(1) + 'px) ' : '') + 'brightness(' + br.toFixed(3) + ')';
            } else {
                var so = smooth(p / sw);
                shown = 1 - smooth((p - (sw - 0.05)) / 0.06);
                // From where the opening's camera push left it (no jump back to full size).
                var base = el.dataset && el.dataset.hookCam === '1' ? (window.__xvHookPush || 1) : 1;
                el.style.transform = 'scale(' + (base * (1 + 0.38 * so * so * amp)).toFixed(4) + ')';
                el.style.filter = 'blur(' + (12 * so * so * amp).toFixed(1) + 'px) brightness(' + (1 + 1.5 * so * so * amp).toFixed(3) + ')';
            }
            o = shown;
        }
        if (incoming && !NO_PUNCH[fx.style] && !OWN_LANDING[fx.style]) {
            // Just after the swap the new slide lands with a small zoom punch and,
            // for an instant, a red / cyan fringe on its edges.
            var kp = (p - (SWAP_AT[fx.style] || 0.5)) / 0.32;
            if (kp > 0 && kp < 1) {
                var pk = 1 - kp;
                // A picture behind a reveal mask is not scaled: its mask would grow with it
                // and no longer meet the old picture's (a gap, once both pictures are solid
                // 3D scenes, 2026-12-04).
                if (!g.masked) el.style.transform = ((el.style.transform || '') + ' scale(' + (1 + 0.035 * pk * pk * amp).toFixed(4) + ')').trim();
                if (kp < 0.45) {
                    var fr = (1 - kp / 0.45) * 5 * amp;
                    el.style.filter = ((el.style.filter || '') + ' drop-shadow(' + (-fr).toFixed(2) + 'px 0 0 rgba(255,60,80,0.5)) drop-shadow('
                        + fr.toFixed(2) + 'px 0 0 rgba(60,220,255,0.5))').trim();
                }
            }
        }
        el.style.opacity = shown >= 0.999 ? '' : Math.max(0, shown).toFixed(3);
        return clamp(o, 0, 1);
    }
    var SWAP_AT = { glitch: 0.55, paint: 0.6, warp: 0.5, pixel: 0.55, lightleak: 0.48, burn: 0.6, shatter: 0.55,
                    zoom: 0.44, lightspeed: 0.5, liquid: 0.6, split: 0.6, slam: 0.24,
                    lens: 0.5, shutter: 0.5, whip: 0.5, xmas: 0.5,
                    whipy: 0.5, tear: 0.5, glitchcut: 0.5, flythrough: 0.5, titlepush: 0.6, chevron: 0.5, chevronl: 0.5, iris: 0.6,
                    softcut: 0.5, flash: 0.5, radial: 0.36, vanish: 0.55, punch: 0.68, dissolve: 0.5 };
    // Ease out past the end and back (a landing with a little overshoot).
    function backOut(x) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); }
    var NO_PUNCH = { cube: 1, curl: 1, lens: 1, shutter: 1, whip: 1, xmas: 1,
                     whipy: 1, tear: 1, glitchcut: 1, flythrough: 1, titlepush: 1, chevron: 1, chevronl: 1, iris: 1,
                     softcut: 1, flash: 1, radial: 1, vanish: 1, punch: 1, dissolve: 1 };
    // These styles bring the new picture to rest themselves (their own ease and settle).
    var OWN_LANDING = { zoom: 1, lightspeed: 1, pixel: 1, glitch: 1, warp: 1, burn: 1, split: 1 };

    // ------------------------------------------------------------------
    // Overlay drawings
    // ------------------------------------------------------------------
    // TV static: one tile of grey specks of every strength, made once.
    var staticTile = null;
    function tvStatic() {
        if (staticTile) return staticTile;
        var c = document.createElement('canvas');
        c.width = 256; c.height = 256;
        var g = c.getContext('2d'), img = g.createImageData(256, 256), d = img.data;
        for (var y = 0; y < 256; y++) {
            for (var x = 0; x < 256; x++) {
                var v = ih(921, x, y), i = (y * 256 + x) * 4;
                if (v < 0.42) continue;
                d[i] = d[i + 1] = d[i + 2] = Math.round(255 * Math.pow(ih(922, x, y), 0.8));
                d[i + 3] = Math.round(255 * (v - 0.42) / 0.58);
            }
        }
        g.putImageData(img, 0, 0);
        staticTile = c;
        return c;
    }
    function staticBand(ctx, x, y, w, h, alpha, step) {
        if (alpha < 0.01 || w < 1 || h < 0.5) return;
        var ox = Math.floor(ih(6, step, 1) * 256), oy = Math.floor(ih(6, step, 2) * 256);
        ctx.save();
        ctx.beginPath();
        ctx.rect(x, y, w, h);
        ctx.clip();
        ctx.globalAlpha = clamp(alpha, 0, 1);
        ctx.translate(-ox, -oy);
        ctx.fillStyle = patternOf(ctx, 'static', tvStatic());
        ctx.fillRect(x + ox, y + oy, w, h);
        ctx.restore();
    }
    // Glitch, over the pictures: the marks of a broken signal, fine and many, changing on
    // the same beat as the pictures. They gather on the openings that are flickering or have
    // just opened (g.hot), wherever on the frame those are.
    function hotSpot(g, sn, q) {
        var hot = g.hot || [];
        if (!hot.length) return [ih(sn, q, 41) * W, ih(sn, q, 42) * H, 200, 80];
        var h = hot[Math.floor(ih(sn, q, 43) * hot.length) % hot.length];
        return [h[0] + h[2] / 2, h[1] + h[3] / 2, h[2], h[3]];
    }
    function drawGlitch(ctx, fx, g) {
        var sn = g.sn, gb = g.gl;
        if (!gb || gb.env < 0.02) return;
        var step = gb.step, burst = gb.burst, b = gb.env * (fx.amp || 1);
        var i, hot = g.hot || [], at;
        var cols = [RED, CYAN, [255, 255, 255], [255, 60, 200], [120, 140, 255]];
        drawScanlines(ctx, 0.07 * b + 0.1 * burst, step);
        if (burst < 0.015) return;
        // 1. Openings that have just appeared flash, and some carry a red / cyan ghost
        //    knocked sideways.
        for (i = 0; i < hot.length; i++) {
            var s = hot[i], hv = ih(sn, i, step + 700);
            if (hv < 0.5) continue;
            var small = Math.min(1, 5000 / (s[2] * s[3]));
            ctx.fillStyle = rgba(hv > 0.9 && small === 1 ? cols[Math.floor(ih(sn, i, step + 710) * 5)] : [255, 255, 255],
                (0.06 + 0.26 * (hv - 0.5) / 0.5) * burst * (0.25 + 0.75 * small));
            ctx.fillRect(s[0], s[1], s[2], s[3]);
            if (hv > 0.78) {
                var gd = (3 + 14 * ih(sn, i, step + 720)) * burst, half = Math.max(1, s[3] * 0.5);
                ctx.fillStyle = rgba(RED, 0.4 * burst);
                ctx.fillRect(s[0] - gd, s[1], s[2], half);
                ctx.fillStyle = rgba(CYAN, 0.4 * burst);
                ctx.fillRect(s[0] + gd, s[1] + s[3] - half, s[2], half);
            }
            if (hv > 0.7 && s[2] > 40) {            // a hairline of light on the opening's edges
                ctx.fillStyle = 'rgba(255,255,255,' + (0.55 * burst).toFixed(3) + ')';
                ctx.fillRect(s[0], s[1], s[2], 1);
                ctx.fillRect(s[0], s[1] + s[3] - 1, s[2], 1);
            }
        }
        // 2. Thin slivers of colour: some by the openings, some right across the frame.
        var n = 16 + Math.floor(40 * burst);
        for (i = 0; i < n; i++) {
            var q = step * 41 + i;
            var wide = ih(sn, q, 8) > 0.7, sh = 1 + Math.pow(ih(sn, q, 3), 4) * 12;
            at = hotSpot(g, sn, q);
            var sw = wide ? W * (0.4 + 0.6 * ih(sn, q, 7)) : 40 + Math.pow(ih(sn, q, 7), 1.5) * 420;
            var sx = wide ? ih(sn, q, 4) * (W - sw) : at[0] + (ih(sn, q, 4) - 0.5) * (at[2] + 200) - sw / 2;
            var sy = wide ? ih(sn, q, 2) * H : at[1] + (ih(sn, q, 2) - 0.5) * (at[3] + 120);
            ctx.fillStyle = rgba(cols[Math.floor(ih(sn, q, 5) * 5)], (0.1 + 0.34 * ih(sn, q, 6)) * burst * (wide ? 0.6 : 1));
            ctx.fillRect(sx, sy, sw, sh);
        }
        // 3. Bands of static, each with a bright line where the band tears from the picture.
        var bands = 1 + Math.floor(4 * burst + (gb.beat ? 2 : 0));
        for (i = 0; i < bands; i++) {
            var qb = step * 47 + i;
            var by = ih(sn, qb, 1) * H, bh = 3 + Math.pow(ih(sn, qb, 2), 2) * (gb.beat ? 70 : 34);
            var bw = W * (0.25 + 0.75 * ih(sn, qb, 3)), bx = ih(sn, qb, 4) * (W - bw);
            staticBand(ctx, bx, by, bw, bh, (0.3 + 0.5 * ih(sn, qb, 5)) * burst, qb);
            ctx.fillStyle = 'rgba(255,255,255,' + (0.5 * burst).toFixed(3) + ')';
            ctx.fillRect(bx, by, bw, 1);
            ctx.fillStyle = 'rgba(0,0,0,' + (0.35 * burst).toFixed(3) + ')';
            ctx.fillRect(bx, by + bh, bw, 1);
        }
        // 4. Datamosh: small grids of blocks stuck at one value, with a smear trailing down.
        var m = 1 + Math.floor(4 * burst);
        for (i = 0; i < m; i++) {
            var qm = step * 53 + i;
            at = hotSpot(g, sn, qm);
            var bs = ih(sn, qm, 1) > 0.55 ? 8 : 16;
            var gx = Math.floor((at[0] + (ih(sn, qm, 2) - 0.5) * 260) / 16) * 16;
            var gy = Math.floor(clamp(at[1] + (ih(sn, qm, 3) - 0.5) * 200, 0, H - 160) / 16) * 16;
            var cw = 4 + Math.floor(ih(sn, qm, 4) * 18), ch = 2 + Math.floor(ih(sn, qm, 5) * 7);
            var base = cols[Math.floor(ih(sn, qm, 6) * 5)];
            for (var cy = 0; cy < ch; cy++) {
                for (var cx = 0; cx < cw; cx++) {
                    var hb = ih(sn + i, cx + step * 17, cy);
                    if (hb > 0.6) continue;
                    var tint = hb < 0.24 ? [10, 14, 24] : hb < 0.42 ? [226, 232, 244] : base;
                    ctx.fillStyle = rgba(tint, (0.14 + 0.5 * hb) * burst);
                    ctx.fillRect(gx + cx * bs, gy + cy * bs, bs, bs);
                }
            }
            var smear = ctx.createLinearGradient(0, gy + ch * bs, 0, gy + ch * bs + 160);
            smear.addColorStop(0, rgba(base, 0.2 * burst));
            smear.addColorStop(1, rgba(base, 0));
            ctx.fillStyle = smear;
            ctx.fillRect(gx, gy + ch * bs, cw * bs, 160);
        }
        // 5. Dropped bits: hundreds of specks of two to six pixels around the openings.
        for (i = 0; i < 260; i++) {
            var qs = step * 61 + i;
            var h1 = ih(sn, qs, 3), h2 = ih(sn, qs, 4), h3 = ih(sn, qs, 5);
            at = hotSpot(g, sn, step * 67 + (i >> 3));               // eight specks to a spot
            var v = Math.round(160 + 95 * h3);
            ctx.fillStyle = h3 > 0.9 ? rgba(cols[i % 5], 0.8 * burst) : 'rgba(' + v + ',' + v + ',' + v + ',' + ((0.2 + 0.6 * h3) * burst).toFixed(3) + ')';
            ctx.fillRect(at[0] + (h1 + ih(sn, qs, 6) - 1) * (at[2] * 0.6 + 120), at[1] + (h2 + ih(sn, qs, 7) - 1) * (at[3] * 0.6 + 60),
                2 + Math.pow(h3, 3) * 10, 1 + h1 * 3);
        }
        // 6. On a beat: the signal drops for a frame. A bar of light across the frame, tear
        //    lines, and a breath of colour over everything.
        if (gb.beat) {
            var ty = ih(sn, step, 30) * H, th = 2 + 10 * ih(sn, step, 31);
            var bar = ctx.createLinearGradient(0, ty - 30, 0, ty + th + 30);
            bar.addColorStop(0, 'rgba(200,225,255,0)');
            bar.addColorStop(0.45, 'rgba(200,225,255,' + (0.22 * burst).toFixed(3) + ')');
            bar.addColorStop(0.5, 'rgba(255,255,255,' + (0.7 * burst).toFixed(3) + ')');
            bar.addColorStop(0.55, 'rgba(200,225,255,' + (0.22 * burst).toFixed(3) + ')');
            bar.addColorStop(1, 'rgba(200,225,255,0)');
            ctx.fillStyle = bar;
            ctx.fillRect(0, ty - 30, W, th + 60);
            for (i = 0; i < 4; i++) {
                ctx.fillStyle = 'rgba(255,255,255,' + (0.5 * burst * ih(sn, step, 20 + i)).toFixed(3) + ')';
                ctx.fillRect(0, ih(sn, step * 7 + i, 21) * H, W, 1);
            }
            ctx.fillStyle = rgba(ih(sn, step, 10) > 0.5 ? CYAN : [255, 60, 200], 0.05 * burst);
            ctx.fillRect(0, 0, W, H);
        }
    }

    function traceInk(ctx, blots) {
        for (var k = 0; k < blots.length; k++) {
            tracePoly(ctx, blots[k].pts);
            for (var q = 0; q < blots[k].drops.length; q++) {
                var dr = blots[k].drops[q];
                if (dr[2] < 0.6) continue;
                ctx.moveTo(dr[0] + dr[2], dr[1]);
                ctx.arc(dr[0], dr[1], dr[2], 0, TAU);
            }
        }
    }
    function insideOther(blots, k, x, y) {
        for (var j = 0; j < blots.length; j++) {
            if (j === k) continue;
            var o = blots[j];
            var dx = x - o.cx, dy = y - o.cy;
            var a = Math.atan2(dy, dx) / TAU;
            if (a < 0) a += 1;
            var r = o.rs[Math.round(a * o.N) % o.N];
            if (dx * dx + dy * dy < (r - 3) * (r - 3)) return true;
        }
        return false;
    }
    function drawInk(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn;
        var fade = 1 - smooth((p - 0.72) / 0.26);
        if (fade <= 0.01 || !g.blots.length) return;
        var k, i;
        var box = [W, H, 0, 0];
        for (k = 0; k < g.blots.length; k++) {
            var pb = g.blots[k].pts;
            for (i = 0; i < pb.length; i += 2) {
                if (pb[i] < box[0]) box[0] = pb[i];
                if (pb[i] > box[2]) box[2] = pb[i];
                if (pb[i + 1] < box[1]) box[1] = pb[i + 1];
                if (pb[i + 1] > box[3]) box[3] = pb[i + 1];
            }
        }
        box = [Math.max(0, box[0] - 40), Math.max(0, box[1] - 40), Math.min(W, box[2] + 40), Math.min(H, box[3] + 40)];
        // 1. The ink itself: it floods in just ahead of the new slide and
        //    clears behind the front, so a band of wet indigo leads the reveal.
        ctx.save();
        ctx.beginPath();
        traceInk(ctx, g.blots);
        ctx.fillStyle = 'rgba(14,19,70,' + (0.94 * amp).toFixed(3) + ')';
        ctx.fill();
        ctx.globalCompositeOperation = 'source-atop';
        for (k = 0; k < g.blots.length; k++) {
            var bl0 = g.blots[k];
            radial(ctx, bl0.cx, bl0.cy, bl0.R * 1.3, [[0, 'rgba(78,112,246,0.75)'], [0.3, 'rgba(78,112,246,0.75)'],
                [0.78, 'rgba(46,70,200,0.32)'], [1, 'rgba(46,70,200,0)']]);
        }
        drawGrain(ctx, 0.6, 11, 1.25, box);   // pigment texture inside the wet band
        ctx.globalCompositeOperation = 'destination-out';
        var lags = [[0.02, 0.22], [0.04, 0.28], [0.065, 0.36], [0.09, 0.48], [0.12, 0.66], [0.16, 1]];
        for (i = 0; i < lags.length; i++) {
            var back = inkShapes(sn, p - lags[i][0]);
            if (!back.length) break;
            ctx.beginPath();
            traceInk(ctx, back);
            ctx.fillStyle = 'rgba(0,0,0,' + lags[i][1] + ')';
            ctx.fill();
        }
        ctx.restore();
        // 2. The outer edge of all the blots together: a dark pigment rim,
        //    a soft halo of wet paper, and a bright wet line just inside.
        ctx.lineJoin = 'round';
        ctx.lineCap = 'round';
        for (k = 0; k < g.blots.length; k++) {
            var bl = g.blots[k];
            var e = Math.min(1, bl.g * 5) * fade * amp;
            if (e < 0.01) continue;
            var edgeOn = new Array(bl.N);
            for (i = 0; i < bl.N; i++) edgeOn[i] = !insideOther(g.blots, k, bl.pts[2 * i], bl.pts[2 * i + 1]);
            var tracer = function (off) {
                ctx.beginPath();
                var open = false;
                for (var j = 0; j <= bl.N; j++) {
                    var ii = j % bl.N;
                    if (!edgeOn[ii]) { open = false; continue; }
                    var a = ii / bl.N * TAU, r = Math.max(0, bl.rs[ii] + off);
                    var x = bl.cx + Math.cos(a) * r, y = bl.cy + Math.sin(a) * r;
                    if (open) ctx.lineTo(x, y); else { ctx.moveTo(x, y); open = true; }
                }
            };
            tracer(10);
            ctx.strokeStyle = 'rgba(40,64,190,' + (0.20 * e).toFixed(3) + ')';
            ctx.lineWidth = 26;
            ctx.stroke();
            tracer(0);
            ctx.strokeStyle = 'rgba(10,14,58,' + (0.9 * e).toFixed(3) + ')';
            ctx.lineWidth = 5;
            ctx.stroke();
            tracer(-7);
            ctx.strokeStyle = 'rgba(150,182,255,' + (0.38 * e).toFixed(3) + ')';
            ctx.lineWidth = 1.6;
            ctx.stroke();
            // Capillary fibres feathering out of the edge into the paper.
            ctx.beginPath();
            for (var f = 0; f < 150; f++) {
                var idx = Math.floor(ih(bl.s, f, 1) * bl.N);
                if (!edgeOn[idx]) continue;
                var aa = idx / bl.N * TAU;
                var turn = (ih(bl.s, f, 2) - 0.5) * 1.2, len = (5 + 30 * Math.pow(ih(bl.s, f, 3), 2)) * Math.min(1, bl.g * 3);
                var ex = bl.pts[2 * idx], ey = bl.pts[2 * idx + 1];
                ctx.moveTo(ex, ey);
                ctx.quadraticCurveTo(ex + Math.cos(aa) * len * 0.5, ey + Math.sin(aa) * len * 0.5,
                    ex + Math.cos(aa + turn) * len, ey + Math.sin(aa + turn) * len);
            }
            ctx.strokeStyle = 'rgba(22,34,128,' + (0.6 * e).toFixed(3) + ')';
            ctx.lineWidth = 1.2;
            ctx.stroke();
            // Granulation: pigment specks settling just inside the rim.
            ctx.fillStyle = 'rgba(8,12,60,' + (0.55 * e).toFixed(3) + ')';
            for (var d = 0; d < 160; d++) {
                var id2 = Math.floor(ih(bl.s, d, 12) * bl.N);
                if (!edgeOn[id2]) continue;
                var a2 = id2 / bl.N * TAU, r2 = bl.rs[id2] - ih(bl.s, d, 13) * 40;
                var sz = 1 + ih(bl.s, d, 14) * 2.5;
                ctx.fillRect(bl.cx + Math.cos(a2) * r2, bl.cy + Math.sin(a2) * r2, sz, sz);
            }
            // Rims on the splatter drops.
            for (var q = 0; q < bl.drops.length; q++) {
                var dr = bl.drops[q];
                if (dr[2] < 0.6 || insideOther(g.blots, -1, dr[0], dr[1])) continue;
                ctx.beginPath();
                ctx.arc(dr[0], dr[1], dr[2], 0, TAU);
                ctx.strokeStyle = 'rgba(10,14,58,' + (0.85 * e).toFixed(3) + ')';
                ctx.lineWidth = Math.min(3, 1 + dr[2] * 0.2);
                ctx.stroke();
            }
        }
        drawGrain(ctx, 0.25 * bell(p) * amp, 3, 1.25, box, 'dark');    // paper tooth
    }

    // Film burn, over the pictures. From the hole outward the film is: a white-hot line at
    // the very edge, falling off through yellow and orange to deep red (four blurred
    // strokes of the same outline, so the falloff is smooth: the old stepped bands read as
    // a cartoon, 2026-12-04); a curled, charred lip, darker where the film has lifted, with
    // fine folds across it; black char; then browned emulsion with blisters. Parts of the
    // rim burn brighter than others, and that changes with time. Embers and ash come off
    // the rim and drift up behind it; the rim throws a soft bloom. Everything is drawn for
    // all the holes at once and then the holes themselves are cut out, so nothing of the
    // burn lies over the new picture and merging holes share one rim.
    function burnStroke(ctx, k, holes, width, blur, color, dash, offset) {
        ctx.filter = blur > 0.2 ? 'blur(' + (blur * k).toFixed(2) + 'px)' : 'none';
        ctx.setLineDash(dash || []);
        ctx.lineDashOffset = offset || 0;
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        burnTrace(ctx, holes);
        ctx.stroke();
    }
    function drawBurn(ctx, soft, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, b = g.burn, holes = b.holes, rim = b.rim;
        var film = Math.floor(p * 30);            // one "film frame" per video frame
        var flick = 0.8 + 0.2 * ih(sn, film, 1);
        var env = smooth(p / 0.05) * (1 - smooth((p - 0.9) / 0.09));
        var edge = env * amp, k = scaleOf(ctx), i, j, pt;
        // Warm, flickering light over the whole frame.
        soft.fillStyle = 'rgba(255,150,70,' + (0.06 * bell(p) * flick * amp).toFixed(3) + ')';
        soft.fillRect(0, 0, W, H);
        if (edge < 0.01) return;
        ctx.save();
        ctx.lineJoin = 'round';
        ctx.lineCap = 'round';
        // 1. Heat on the film where a spot is about to burn through, or only scorches.
        for (i = 0; i < b.spots.length; i++) {
            var sp = b.spots[i];
            if (sp.heat < 0.02) continue;
            var hs = sp.size * (0.5 + 0.7 * sp.heat) * (sp.opens ? 1 : 0.8);
            softSpot(ctx, sp.x, sp.y, hs * 1.5, hs * 1.3, 0, [70, 30, 8], 0.5 * sp.heat * edge);
            softSpot(ctx, sp.x, sp.y, hs * 0.7, hs * 0.6, 0, [20, 8, 2], 0.6 * sp.heat * edge);
            for (j = 0; j < 22; j++) {            // blisters in the scorched patch
                var ba = ih(sn + i, j, 91) * TAU, bd = hs * 0.9 * Math.sqrt(ih(sn + i, j, 92));
                var bt = clamp((sp.heat - 0.2 - 0.6 * ih(sn + i, j, 93)) / 0.25, 0, 1);
                if (bt <= 0) continue;
                blister(ctx, sp.x + Math.cos(ba) * bd, sp.y + Math.sin(ba) * bd * 0.9, (2 + 9 * Math.pow(ih(sn + i, j, 94), 2)) * bt, 0.75 * edge);
            }
        }
        // 2. Browned emulsion and char, wide and soft, along every edge.
        burnStroke(ctx, k, holes, 230, 62, 'rgba(66,28,8,' + (0.5 * edge).toFixed(3) + ')');
        burnStroke(ctx, k, holes, 70, 17, 'rgba(14,6,2,' + (0.92 * edge).toFixed(3) + ')');
        ctx.filter = 'none';
        // 3. Blisters in the browned band ahead of the rim.
        for (i = 0; i < rim.length; i += 3) {
            pt = rim[i];
            var h1 = ih(sn, pt[5] * 7 + pt[4], 95);
            if (h1 > 0.55) continue;
            var off = 26 + 150 * Math.pow(ih(sn, pt[5] * 7 + pt[4], 96), 1.6), side = (ih(sn, pt[5] * 7 + pt[4], 97) - 0.5) * 60;
            blister(ctx, pt[0] + pt[2] * off - pt[3] * side, pt[1] + pt[3] * off + pt[2] * side,
                2 + 7 * Math.pow(ih(sn, pt[5] * 7 + pt[4], 98), 2.6), (0.7 - 0.5 * off / 176) * edge);
        }
        // 4. The curled lip: a dark band of uneven width just outside the edge, lighter along
        //    its outer side where the lifted film catches the light, and folds across it.
        ctx.fillStyle = 'rgba(8,3,1,' + (0.96 * edge).toFixed(3) + ')';
        var lit = [], folds = [];
        for (j = 0; j < holes.length; j++) {
            var ho = holes[j], n = ho.N, outer = new Array(n * 2), s2 = sn + 31 * (j + 1);
            for (i = 0; i < n; i++) {
                var lw = (4 + 15 * Math.pow(vnoiseP(s2, i / n * 53, 53), 2) + 5 * ih(s2, i, 5)) * ho.g;
                var ca = Math.cos(ho.ang[i]), sa = Math.sin(ho.ang[i]), r = ho.rs[i] + lw;
                outer[2 * i] = ho.cx + ca * r;
                outer[2 * i + 1] = ho.cy + sa * r;
                if (lw > 9 && ih(s2, i, 6) > 0.4) lit.push(outer[2 * i], outer[2 * i + 1], i > 0 ? outer[2 * i - 2] : outer[0], i > 0 ? outer[2 * i - 1] : outer[1]);
                if (ih(s2, i, 7) > 0.62) {
                    var turn = (ih(s2, i, 8) - 0.5) * 1.3, fl = (7 + 30 * Math.pow(ih(s2, i, 9), 2)) * ho.g;
                    var fx0 = ho.cx + ca * (ho.rs[i] + 1), fy0 = ho.cy + sa * (ho.rs[i] + 1);
                    folds.push(fx0, fy0, fx0 + Math.cos(ho.ang[i] + turn) * fl, fy0 + Math.sin(ho.ang[i] + turn) * fl);
                }
            }
            ctx.beginPath();
            tracePoly(ctx, ho.main ? outer.concat([ho.cx, ho.cy]) : outer);
            ctx.fill();
        }
        ctx.lineWidth = 1.2;
        ctx.strokeStyle = 'rgba(150,96,54,' + (0.55 * edge).toFixed(3) + ')';
        ctx.beginPath();
        for (i = 0; i < lit.length; i += 4) { ctx.moveTo(lit[i], lit[i + 1]); ctx.lineTo(lit[i + 2], lit[i + 3]); }
        ctx.stroke();
        ctx.strokeStyle = 'rgba(6,2,0,' + (0.7 * edge).toFixed(3) + ')';
        ctx.beginPath();
        for (i = 0; i < folds.length; i += 4) { ctx.moveTo(folds[i], folds[i + 1]); ctx.lineTo(folds[i + 2], folds[i + 3]); }
        ctx.stroke();
        // 5. The fire in the edge: deep red, orange, yellow, white. A steady part, and over
        //    it long stretches that burn brighter and wander along the rim.
        ctx.globalCompositeOperation = 'lighter';
        var drift = p * 900, hot = edge * flick;
        burnStroke(ctx, k, holes, 54, 24, 'rgba(176,34,8,' + (0.5 * hot).toFixed(3) + ')');
        burnStroke(ctx, k, holes, 54, 24, 'rgba(200,44,10,' + (0.5 * hot).toFixed(3) + ')', [260, 190, 120, 300], drift);
        burnStroke(ctx, k, holes, 22, 9, 'rgba(255,112,18,' + (0.6 * hot).toFixed(3) + ')');
        burnStroke(ctx, k, holes, 22, 9, 'rgba(255,128,24,' + (0.7 * hot).toFixed(3) + ')', [180, 240, 90, 160], -drift * 0.7);
        burnStroke(ctx, k, holes, 9, 3.4, 'rgba(255,206,104,' + (0.75 * hot).toFixed(3) + ')', [140, 110, 60, 200, 220, 150], drift * 0.5);
        burnStroke(ctx, k, holes, 9, 3.4, 'rgba(255,196,90,' + (0.4 * hot).toFixed(3) + ')');
        burnStroke(ctx, k, holes, 2.6, 0.7, 'rgba(255,250,232,' + (0.95 * hot).toFixed(3) + ')', [90, 70, 40, 150, 160, 120], -drift * 0.4);
        burnStroke(ctx, k, holes, 1.6, 0.5, 'rgba(255,240,210,' + (0.5 * hot).toFixed(3) + ')');
        ctx.filter = 'none';
        ctx.setLineDash([]);
        // 6. Cut the holes out: the new picture shows clean, and the rim's inner half goes.
        ctx.globalCompositeOperation = 'destination-out';
        burnTrace(ctx, holes);
        ctx.fillStyle = '#000';
        ctx.fill();
        ctx.globalCompositeOperation = 'source-over';
        // 7. Embers and ash come off the rim and are left behind it, rising.
        if (rim.length) {
            for (i = 0; i < 130; i++) {
                var born = ih(sn, i, 40) * 0.92, age = (p - born) / (0.16 + 0.14 * ih(sn, i, 44));
                if (age <= 0 || age >= 1) continue;
                pt = rim[Math.floor(ih(sn, i, 41) * rim.length) % rim.length];
                var back = (30 + 190 * ih(sn, i, 42)) * age, sway = Math.sin(age * 7 + i) * 18 * age;
                var ex = pt[0] - pt[2] * back + sway + (ih(sn, i, 45) - 0.5) * 70 * age;
                var ey = pt[1] - pt[3] * back - (60 + 150 * ih(sn, i, 43)) * age * age;
                if (i % 5 < 3) {                 // an ember: white, then orange, then red, then out
                    var er = (1.1 + 2.2 * ih(sn, i, 46)) * (1 - 0.5 * age);
                    softSpot(ctx, ex, ey, er * 4, er * 4, 0, [255, 110, 20], 0.5 * (1 - age) * edge);
                    ctx.fillStyle = 'rgba(255,' + Math.round(240 - 150 * age) + ',' + Math.round(190 - 170 * age) + ',' + ((1 - age * age) * edge).toFixed(3) + ')';
                    ctx.beginPath();
                    ctx.arc(ex, ey, er, 0, TAU);
                    ctx.fill();
                } else {                         // ash: a dark flake that turns as it drifts
                    ctx.fillStyle = 'rgba(' + (18 + i % 30) + ',' + (14 + i % 20) + ',' + (12 + i % 14) + ',' + (0.8 * (1 - age) * edge).toFixed(3) + ')';
                    ctx.beginPath();
                    ctx.ellipse(ex, ey, 1.5 + 4 * ih(sn, i, 47), 0.8 + 1.6 * ih(sn, i, 48), age * 5 + i, 0, TAU);
                    ctx.fill();
                }
            }
            // 8. The rim's bloom, on the soft layer: over both pictures, a light leak.
            for (i = Math.floor(ih(sn, film, 2) * 9); i < rim.length; i += 17) {
                pt = rim[i];
                var bl = 0.5 + 0.5 * vnoiseP(sn + 41, i * 0.13 + p * 18, 64);
                softSpot(soft, pt[0], pt[1], 150, 150, 0, [255, 120, 30], 0.11 * bl * hot);
            }
        }
        ctx.restore();
        // A short flare in the corner as the film catches.
        if (p < 0.2) {
            var f = 1 - p / 0.2, fxx = clamp(b.cx, 0, W), fyy = clamp(b.cy, 0, H);
            softSpot(soft, fxx, fyy, 260 + 700 * (p / 0.2), 220 + 600 * (p / 0.2), 0, [255, 170, 70], 0.6 * f * amp);
            softSpot(soft, fxx, fyy, 120 + 260 * (p / 0.2), 100 + 220 * (p / 0.2), 0, [255, 246, 220], 0.7 * f * amp);
        }
        // Film: grain, a scratch or two, dust.
        drawGrain(ctx, 0.22 * env * amp, film, 1.5);
        for (var sc = 0; sc < 3; sc++) {
            if (ih(sn, film, 50 + sc) < 0.45) continue;
            var sx = ih(sn, film * 5 + sc, 51) * W;
            ctx.strokeStyle = sc % 2 ? 'rgba(255,240,220,' + (0.16 * env).toFixed(3) + ')' : 'rgba(0,0,0,' + (0.22 * env).toFixed(3) + ')';
            ctx.lineWidth = 0.8 + ih(sn, film, 52 + sc);
            ctx.beginPath();
            ctx.moveTo(sx, 0);
            ctx.bezierCurveTo(sx + 6, H * 0.3, sx - 6, H * 0.7, sx + 3, H);
            ctx.stroke();
        }
        for (var d = 0; d < 10; d++) {
            var dx = ih(sn, film * 12 + d, 60) * W, dy = ih(sn, film * 12 + d, 61) * H;
            ctx.fillStyle = ih(sn, d, film) > 0.5 ? 'rgba(10,6,2,' + (0.5 * env).toFixed(3) + ')' : 'rgba(255,245,230,' + (0.32 * env).toFixed(3) + ')';
            ctx.beginPath();
            ctx.ellipse(dx, dy, 1 + ih(sn, d, 62) * 3, 1 + ih(sn, d, 63) * 2, ih(sn, d, 64) * 3, 0, TAU);
            ctx.fill();
        }
    }
    // A blister in the emulsion: a small dark bubble with a paler dome and a speck of light.
    function blister(ctx, x, y, r, a) {
        if (r < 0.8 || a < 0.02) return;
        ctx.fillStyle = 'rgba(24,9,2,' + clamp(a, 0, 1).toFixed(3) + ')';
        ctx.beginPath();
        ctx.ellipse(x, y, r, r * 0.86, 0, 0, TAU);
        ctx.fill();
        if (r < 2.2) return;
        ctx.fillStyle = 'rgba(118,62,26,' + clamp(a * 0.7, 0, 1).toFixed(3) + ')';
        ctx.beginPath();
        ctx.ellipse(x - r * 0.12, y - r * 0.14, r * 0.62, r * 0.5, 0, 0, TAU);
        ctx.fill();
        ctx.fillStyle = 'rgba(255,196,130,' + clamp(a * 0.5, 0, 1).toFixed(3) + ')';
        ctx.beginPath();
        ctx.arc(x - r * 0.3, y - r * 0.32, Math.max(0.6, r * 0.16), 0, TAU);
        ctx.fill();
    }

    // Pixel, over the pictures. Only fine marks, and only where cells are switching:
    //  - a block about to start shows a faint outline (the grid arming ahead of the front);
    //  - while a 64 or 32 px block fills in it is a raised tile: a lit line on its top and
    //    left, a shadow on its bottom and right, and the screen's red, green and blue
    //    sub-pixel columns showing faintly through it;
    //  - 16 and 8 px blocks flash once as they start; and 4 px cells sparkle in pure red,
    //    green or blue for an instant as they switch (the sub-pixel shimmer at the front).
    // The marks are collected by colour and strength and filled a few dozen times, however
    // many there are.
    var subpixTile = null;
    function subpix() {
        if (subpixTile) return subpixTile;
        var c = document.createElement('canvas');
        c.width = 6; c.height = 4;
        var g = c.getContext('2d'), cols = ['#ff3040', '#30ff70', '#4080ff'];
        for (var i = 0; i < 3; i++) { g.fillStyle = cols[i]; g.fillRect(i * 2, 0, 2, 3); }      // three columns and a dark row under them
        subpixTile = c;
        return c;
    }
    var PIX_INK = [[255, 255, 255], [150, 215, 255], [8, 12, 22], [255, 60, 70], [60, 255, 120], [70, 130, 255], [255, 205, 110]];
    function drawPixel(ctx, fx, g) {
        var amp = fx.amp || 1, e = g.e, sn = g.sn, base = pixelBase(sn);
        var NA = 5, bins = [], i, j;
        for (i = 0; i < PIX_INK.length * NA; i++) bins.push([]);
        var put = function (ink, al, x, y, w, h) {
            if (al < 0.03 || y >= H) return;
            var lv = Math.min(NA - 1, Math.floor(al * NA));
            bins[ink * NA + lv].push(x, y, w, h);
        };
        var tiles = [];
        var each = function (x, y, size, k, a) {
            var t;
            if (k <= 1) {
                var rem = PX_REM[k], u = (e - a) / rem;
                if (u < 0) {
                    // Arming: a hairline frame that brightens until the block starts.
                    t = clamp(1 + (e - a) / 0.045, 0, 1) * (k ? 0.45 : 0.7) * amp;
                    put(1, t * 0.5, x, y, size, 1);
                    put(1, t * 0.5, x, y, 1, size);
                } else if (u <= 1) {
                    // Filling in: a raised tile. It lands with a small pop (the frame starts
                    // a few pixels outside the block and closes onto it).
                    var b = Math.pow(Math.sin(u * Math.PI), 0.7) * amp, pop = Math.round(3 * (1 - smooth(u / 0.3)) * (k ? 0.6 : 1));
                    var x0 = x - pop, y0 = y - pop, sz = size + 2 * pop;
                    put(0, 0.85 * b, x0, y0, sz, 1);
                    put(0, 0.6 * b, x0, y0, 1, sz);
                    put(2, 0.42 * b, x0, y0 + sz - 1, sz, 1);
                    put(2, 0.34 * b, x0 + sz - 1, y0, 1, sz);
                    put(2, 0.2 * b, x0 + 3, y0 + sz, sz, 2);              // the tile's shadow, below and to the right
                    put(2, 0.16 * b, x0 + sz, y0 + 3, 2, sz);
                    if (!k) tiles.push(x, y, size, b);
                }
                return;
            }
            var d = e - a;
            if (d < 0) return;
            if (k === 2) {
                t = 1 - d / 0.03;
                if (t > 0) { put(1, 0.3 * t * amp, x, y, size, size); put(0, 0.7 * t * amp, x, y, size, 1); }
            } else if (k === 3) {
                t = 1 - d / 0.022;
                if (t > 0 && ih(sn + 11, x, y) < 0.6) put(ih(sn + 12, x, y) < 0.8 ? 0 : 6, 0.5 * t * amp, x, y, size, size);
            } else {
                t = 1 - d / 0.014;
                var hv = ih(sn + 13, x, y);
                if (t > 0 && hv < 0.42) put(3 + Math.floor(hv / 0.42 * 3), 0.85 * t * amp, x, y, size, size);
            }
        };
        for (j = 0; j < PX_ROWS; j++) {
            for (i = 0; i < PX_COLS; i++) pixVisit(sn, i * 64, j * 64, 64, 0, base[j * PX_COLS + i], e, 0.045, 0.03, each);
        }
        // The sub-pixel columns inside the tiles that are filling in.
        if (tiles.length) {
            ctx.save();
            ctx.fillStyle = patternOf(ctx, 'subpix', subpix());
            for (i = 0; i < tiles.length; i += 4) {
                ctx.globalAlpha = clamp(0.16 * tiles[i + 3], 0, 1);
                ctx.fillRect(tiles[i], tiles[i + 1], tiles[i + 2], Math.min(tiles[i + 2], H - tiles[i + 1]));
            }
            ctx.restore();
        }
        for (i = 0; i < bins.length; i++) {
            var q = bins[i];
            if (!q.length) continue;
            ctx.fillStyle = rgba(PIX_INK[Math.floor(i / NA)], ((i % NA) + 0.6) / NA);
            ctx.beginPath();
            for (j = 0; j < q.length; j += 4) ctx.rect(q[j], q[j + 1], q[j + 2], q[j + 3]);
            ctx.fill();
        }
    }

    function drawLeak(main, soft, fx) {
        var p = fx.p, amp = fx.amp || 1;
        var env = smooth(p / 0.14) * (1 - smooth((p - 0.66) / 0.31)) * amp;
        if (env < 0.01) return;
        var ctx = soft;
        // Every glow and streak fades smoothly to nothing (softSpot), so the
        // shapes melt into each other instead of showing their outlines
        // (the user saw the ellipses too cleanly, 2026-11-23).
        function blob(x, y, r, rgb, a) { softSpot(ctx, x, y, r, r, 0, rgb, 0.86 * a); }
        // Light pours in from the top-left and the bottom-right edges and
        // drifts slowly across. The middle of the far corners stays dark.
        blob(-260 + 980 * p, 110 + 90 * Math.sin(p * 2.6), 860, [255, 112, 40], 0.78 * env);
        blob(-120 + 520 * p, 520, 520, [255, 70, 50], 0.40 * env);
        blob(2160 - 760 * p, 990 - 60 * Math.sin(p * 2.1), 780, [255, 196, 88], 0.62 * env);
        blob(1260 + 240 * Math.sin(p * 1.7), -170, 600, [255, 70, 120], 0.36 * env);
        // A burnt-orange edge leak that breathes.
        var edgeA = 0.46 * env * (0.65 + 0.35 * Math.sin(p * 4.2));
        softSpot(ctx, -80, 330, 440, 660, 0, [255, 72, 40], edgeA);
        // Soft diagonal streaks sliding left to right at their own speeds.
        // Wide and overlapping, each fading out along its length and width.
        var streak = [[255, 170, 80], [255, 110, 60], [255, 226, 170], [255, 140, 90], [255, 200, 120],
            [255, 150, 70], [255, 214, 150]];
        for (var i = 0; i < streak.length; i++) {
            var w = 100 + 220 * ih(17, i, 1);
            var x = (-0.2 + 0.35 * ih(17, i, 2) + p * (0.35 + 0.45 * ih(17, i, 3))) * (W + 400);
            var len = 800 + 600 * ih(17, i, 7);
            var a = (0.22 + 0.24 * ih(17, i, 4)) * env;
            softSpot(ctx, x, 260 + 300 * ih(17, i, 8), w / 2, len / 2, -0.34 + 0.12 * (ih(17, i, 9) - 0.5), streak[i], a);
        }
        // Dust motes catching the light.
        for (var m = 0; m < 26; m++) {
            var mx = (ih(23, m, 1) * W + p * 160 * (0.5 + ih(23, m, 2))) % W;
            var my = ih(23, m, 3) * H - p * 60 * ih(23, m, 4);
            var mr = 4 + 8 * ih(23, m, 5);
            radial(ctx, mx, my, mr, [[0, 'rgba(255,236,200,' + (0.5 * env).toFixed(3) + ')'], [1, 'rgba(255,236,200,0)']]);
        }
        // A short, local flare that covers the swap.
        var wash = bell((p - 0.32) / 0.36);
        if (wash > 0.01) {
            blob(420 + 1100 * p, 380, 760, [255, 228, 196], 0.55 * wash * amp);
        }
        // A quick flash as the slides swap: up in a few frames, gone soon
        // after. It blooms from the flare, so the far corners stay dark.
        var fl = leakFlash(p) * amp;
        if (fl > 0.01) {
            var fxx = 420 + 1100 * p;
            blob(fxx, 430, 900, [255, 238, 214], 0.62 * fl);
            blob(fxx, 430, 340, [255, 252, 244], 0.9 * fl);
        }
        // Film grain in the light. Dark specks are punched out of the glow,
        // and fine bright specks go on the sharp canvas, kept to where the
        // glow is (the glow is their mask). Both change every video frame.
        var film = Math.floor(p * 24);
        ctx.save();
        ctx.globalCompositeOperation = 'destination-out';
        drawGrain(ctx, 0.3 * env, film + 31, 1, null, 'light');
        ctx.restore();
        if (main && main !== soft && window.__XV_FX_GRAIN) {
            drawGrain(main, 0.75 * env, film, 1.25, null, 'light');
            main.save();
            main.setTransform(1, 0, 0, 1, 0, 0);
            main.globalCompositeOperation = 'destination-in';
            main.drawImage(soft.canvas, 0, 0, main.canvas.width, main.canvas.height);
            main.restore();
        }
    }
    function leakFlash(p) { return p < 0.45 ? smooth((p - 0.37) / 0.08) : 1 - smooth((p - 0.45) / 0.17); }

    // Warp, over the pictures: light bent with them. A bloom in the middle, soft rings of
    // refracted light running outward (each split into a warm and a cool ring a little
    // apart, as glass splits light), and fine streaks along the rays. All of it soft or
    // hair-thin: the drawn wavy rings and thick streaks of before read as line art.
    var WARP_TINT = [['wpw', [255, 255, 255], [170, 205, 255]], ['wpc', [246, 255, 255], [90, 220, 255]], ['wpg', [255, 250, 236], [245, 184, 61]]];
    function drawWarp(ctx, soft, fx) {
        var p = fx.p, amp = fx.amp || 1;
        var b = warpEnv(p) * amp;
        if (b < 0.02) return;
        var cx = W / 2, cy = H / 2, c = soft || ctx, i;
        softSpot(c, cx, cy, 820, 620, 0, [170, 205, 255], 0.12 * b);
        softSpot(c, cx, cy, 300, 240, 0, [226, 238, 255], 0.1 * b);
        for (i = 0; i < 3; i++) {
            var r = (p * 1.7 - i * 0.3) * 1400;
            if (r < 30 || r > 2300) continue;
            var a = b * 0.1 * (1 - r / 2300) * smooth(r / 300);
            ringOfLight(c, cx, cy, r - 30, 160 + r * 0.2, [255, 150, 120], a * 0.7);
            ringOfLight(c, cx, cy, r, 140 + r * 0.18, [235, 244, 255], a);
            ringOfLight(c, cx, cy, r + 30, 160 + r * 0.2, [90, 190, 255], a * 0.8);
        }
        var k = scaleOf(ctx), tiles = WARP_TINT.map(function (t) { return streakTile(t[0], t[1], t[2]); });
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (i = 0; i < 300; i++) {
            var ang = ih(29, i, 1) * TAU + 0.5 * (p - 0.5) * (ih(29, i, 7) - 0.5);
            var l = ih(29, i, 2) + p * (0.5 + 0.7 * ih(29, i, 8));
            l -= Math.floor(l);
            var r0 = 80 * Math.exp(l * 2.9), len = (30 + 300 * ih(29, i, 3)) * b * (0.4 + r0 / 900);
            var al = (0.08 + 0.5 * Math.pow(ih(29, i, 4), 2)) * b * smooth(l / 0.15) * (1 - smooth((l - 0.85) / 0.15));
            if (al < 0.01 || len < 4) continue;
            var pick = ih(29, i, 5), ca = Math.cos(ang), sa = Math.sin(ang);
            streak(ctx, k, tiles[pick < 0.6 ? 0 : pick < 0.86 ? 1 : 2], cx + ca * r0, cy + sa * r0 * 0.7,
                cx + ca * (r0 + len), cy + sa * (r0 + len) * 0.7, 1.2 + 2.4 * Math.pow(ih(29, i, 6), 2), al);
        }
        ctx.restore();
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.globalAlpha = 1;
    }

    function drawStrobe(ctx, soft, fx, g) {
        // Steady light: the strength only eases in and out (no per-frame random
        // jumps or whole-frame flashes; the user found those flickery, 2026-11-23).
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, x = g.x;
        var env = smooth(p / 0.12) * (1 - smooth((p - 0.82) / 0.16));
        var I = env * amp;
        if (env < 0.01) return;
        // Exposure flash on the slides around the bar.
        var main = ctx;
        ctx = soft;
        var ex = ctx.createLinearGradient(x - 520, 0, x + 360, 0);
        ex.addColorStop(0, 'rgba(255,248,235,0)');
        ex.addColorStop(0.5, 'rgba(255,248,235,' + (0.20 * I).toFixed(3) + ')');
        ex.addColorStop(0.59, 'rgba(255,248,235,' + (0.34 * I).toFixed(3) + ')');
        ex.addColorStop(0.7, 'rgba(255,248,235,' + (0.14 * I).toFixed(3) + ')');
        ex.addColorStop(1, 'rgba(255,248,235,0)');
        ctx.fillStyle = ex;
        ctx.fillRect(x - 520, 0, 880, H);
        // Bloom halo.
        ctx.save();
        ctx.translate(x, H / 2);
        ctx.scale(0.55, 1.25);
        var halo = ctx.createRadialGradient(0, 0, 0, 0, 0, 560);
        halo.addColorStop(0, 'rgba(160,220,255,' + (0.34 * I).toFixed(3) + ')');
        halo.addColorStop(1, 'rgba(160,220,255,0)');
        ctx.fillStyle = halo;
        ctx.fillRect(-560, -560, 1120, 1120);
        ctx.restore();
        // Coloured glow, then the white-hot core.
        var gl = ctx.createLinearGradient(x - 170, 0, x + 170, 0);
        gl.addColorStop(0, 'rgba(76,141,255,0)');
        gl.addColorStop(0.36, 'rgba(90,200,255,' + (0.55 * I).toFixed(3) + ')');
        gl.addColorStop(0.5, 'rgba(230,248,255,' + (0.85 * I).toFixed(3) + ')');
        gl.addColorStop(0.64, 'rgba(245,184,61,' + (0.45 * I).toFixed(3) + ')');
        gl.addColorStop(1, 'rgba(245,184,61,0)');
        ctx.fillStyle = gl;
        ctx.fillRect(x - 170, 0, 340, H);
        ctx = main;
        var cw = 16;
        ctx.fillStyle = 'rgba(255,255,255,' + Math.min(1, 0.6 + 0.4 * I).toFixed(3) + ')';
        ctx.fillRect(x - cw / 2, 0, cw, H);
        // Slivers running ahead and trailing behind the bar, at a steady strength.
        var sl = [[-46, 5, 0.65], [-108, 3, 0.48], [-186, 7, 0.32], [-300, 2, 0.26], [-430, 4, 0.16], [38, 3, 0.45], [86, 2, 0.24]];
        for (var i = 0; i < sl.length; i++) {
            ctx.fillStyle = (i % 3 === 1 ? 'rgba(120,215,255,' : i % 3 === 2 ? 'rgba(255,214,140,' : 'rgba(255,255,255,')
                + (sl[i][2] * 0.8 * I).toFixed(3) + ')';
            ctx.fillRect(x + sl[i][0] - sl[i][1] / 2, 0, sl[i][1], H);
        }
        // Faint vertical streaks that travel with the bar.
        for (var s = 0; s < 34; s++) {
            var dx = (ih(sn, s, 10) - 0.5) * 900;
            var a = 0.18 * I * (1 - Math.abs(dx) / 450) * ih(sn, s, 11);
            if (a < 0.01) continue;
            var y0 = ih(sn, s, 12) * H * 0.7, y1 = y0 + (0.2 + 0.6 * ih(sn, s, 13)) * H;
            ctx.fillStyle = 'rgba(220,240,255,' + a.toFixed(3) + ')';
            ctx.fillRect(x + dx, y0, 1 + ih(sn, s, 14) * 1.5, y1 - y0);
        }
        // Anamorphic flare across the frame, and lens ghosts.
        var fy = H * (0.38 + 0.24 * ih(sn, 1, 15));
        var an = ctx.createLinearGradient(x - 1100, 0, x + 1100, 0);
        an.addColorStop(0, 'rgba(100,180,255,0)');
        an.addColorStop(0.5, 'rgba(160,215,255,' + (0.6 * I).toFixed(3) + ')');
        an.addColorStop(1, 'rgba(100,180,255,0)');
        ctx.fillStyle = an;
        ctx.fillRect(x - 1100, fy - 2, 2200, 4);
        ctx.fillRect(x - 1100, fy + 26, 2200, 1.5);
        for (var gi = 0; gi < 4; gi++) {
            var gx = W / 2 + (W / 2 - x) * (0.35 + 0.4 * gi), gy = H / 2 + (H / 2 - fy) * (0.3 + 0.35 * gi);
            var gr = 26 + 70 * ih(sn, gi, 16);
            var gg = ctx.createRadialGradient(gx, gy, gr * 0.3, gx, gy, gr);
            gg.addColorStop(0, rgba(gi % 2 ? GOLD : CYAN, 0));
            gg.addColorStop(0.8, rgba(gi % 2 ? GOLD : CYAN, 0.14 * I));
            gg.addColorStop(1, rgba(gi % 2 ? GOLD : CYAN, 0));
            ctx.fillStyle = gg;
            ctx.fillRect(gx - gr, gy - gr, gr * 2, gr * 2);
        }
    }

    // ---- Extra layers on the first seven styles (2026-11-25: "much more detailed")
    function extraPixel(ctx, fx, g) {
        // A soft cool light on the blocks that are filling in, so the front glows a little
        // (the lines and cells above are sharp; this is the only soft thing in the effect).
        var amp = fx.amp || 1, e = g.e, sn = g.sn, base = pixelBase(sn), n = 0;
        for (var j = 0; j < PX_ROWS && n < 60; j++) {
            for (var i = 0; i < PX_COLS && n < 60; i++) {
                var u = (e - base[j * PX_COLS + i]) / PX_REM[0];
                if (u <= 0.05 || u >= 0.95 || ih(sn + 21, i, j) < 0.45) continue;
                softSpot(ctx, i * 64 + 32, j * 64 + 32, 120, 120, 0, [120, 190, 255], 0.1 * Math.sin(u * Math.PI) * amp);
                n++;
            }
        }
    }
    function extraGlitch(ctx, fx, g) {
        var p = fx.p, sn = g.sn, gb = g.gl, k;
        if (!gb || gb.env < 0.03) return;
        var b = gb.env * (fx.amp || 1), step = gb.step, burst = gb.burst;
        // A tracking band rolling down the frame: a dim bar of static with a bright upper edge.
        var by = ((p * 1.6 + ih(sn, 1, 90)) % 1) * (H + 300) - 150, bh = 46 + 80 * ih(sn, step, 91);
        ctx.fillStyle = 'rgba(8,12,22,' + (0.2 * b).toFixed(3) + ')';
        ctx.fillRect(0, by, W, bh);
        staticBand(ctx, 0, by, W, bh, 0.22 * b + 0.3 * burst, step + 3);
        ctx.fillStyle = 'rgba(235,242,255,' + (0.3 * b).toFixed(3) + ')';
        ctx.fillRect(0, by, W, 1.5);
        for (k = 0; k < 30; k++) {
            var y = by + ih(sn, step * 29 + k, 92) * bh;
            ctx.fillStyle = 'rgba(255,255,255,' + ((0.06 + 0.3 * ih(sn, step * 29 + k, 93)) * b).toFixed(3) + ')';
            ctx.fillRect(ih(sn, step * 29 + k, 95) * W * 0.5, y, W * (0.1 + 0.5 * ih(sn, step * 29 + k, 96)), 1);
        }
        if (burst < 0.02) return;
        // Pixel-sort smears: thin columns of colour dragged down from the openings.
        var cols = [RED, CYAN, [255, 255, 255], [255, 60, 200], [120, 140, 255]];
        for (k = 0; k < 44; k++) {
            var q = step * 31 + k, at = hotSpot(g, sn, q);
            var sx = at[0] + (ih(sn, q, 94) - 0.5) * at[2];
            var sy = at[1] + (ih(sn, q, 98) - 0.5) * at[3], sh = 60 + 360 * Math.pow(ih(sn, q, 99), 2);
            var c = cols[Math.floor(ih(sn, q, 100) * 5)];
            var gr = ctx.createLinearGradient(0, sy, 0, sy + sh);
            gr.addColorStop(0, rgba(c, 0.5 * burst));
            gr.addColorStop(1, rgba(c, 0));
            ctx.fillStyle = gr;
            ctx.fillRect(sx, sy, 1 + 4 * ih(sn, q, 101), sh);
        }
    }
    function extraInk(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1;
        if (!g.blots || p > 0.8) return;
        var a0 = (1 - smooth((p - 0.55) / 0.25)) * amp;
        // Flecks flung off each blot, with short wet trails.
        g.blots.forEach(function (bl, j) {
            for (var k = 0; k < 16; k++) {
                var h = ih(bl.s || j, k, 120), ang = h * TAU, sp = 0.4 + 0.6 * ih(bl.s || j, k, 121);
                var launch = 0.05 + 0.3 * ih(bl.s || j, k, 122), u = clamp((p - launch) / 0.45, 0, 1);
                if (u <= 0 || u >= 1) continue;
                var r = bl.R * 1.05 + 420 * sp * (1 - Math.pow(1 - u, 2));
                var x = bl.cx + Math.cos(ang) * r, y = bl.cy + Math.sin(ang) * r;
                var tr = 40 * sp * (1 - u), sz = 3 + 9 * ih(bl.s || j, k, 123);
                ctx.strokeStyle = 'rgba(40,62,170,' + (0.55 * a0 * (1 - u)).toFixed(3) + ')';
                ctx.lineWidth = sz * 0.6;
                ctx.lineCap = 'round';
                ctx.beginPath();
                ctx.moveTo(x - Math.cos(ang) * tr, y - Math.sin(ang) * tr);
                ctx.lineTo(x, y);
                ctx.stroke();
                ctx.fillStyle = 'rgba(52,80,210,' + (0.8 * a0).toFixed(3) + ')';
                ctx.beginPath();
                ctx.arc(x, y, sz * (1 - 0.4 * u), 0, TAU);
                ctx.fill();
            }
        });
    }
    function bokeh(c, sn, p, n, rgb, alpha, drift) {
        for (var k = 0; k < n; k++) {
            var x = ih(sn, k, 130) * W + (p - 0.5) * drift * (ih(sn, k, 131) - 0.3);
            var y = ih(sn, k, 132) * H + (p - 0.5) * 80 * (ih(sn, k, 133) - 0.5);
            var r = 24 + 90 * Math.pow(ih(sn, k, 134), 1.5), a = alpha * (0.4 + 0.6 * ih(sn, k, 135));
            radial(c, x, y, r, [[0, rgba(rgb, a * 0.35)], [0.78, rgba(rgb, a * 0.5)], [0.9, rgba(rgb, a * 0.7)], [1, rgba(rgb, 0)]]);
        }
    }
    function extraLeak(ctx, soft, fx, g) {
        var env = bell(fx.p) * (fx.amp || 1);
        if (env > 0.03) bokeh(soft || ctx, g.sn, fx.p, 14, [255, 214, 160], 0.6 * env, 520);
    }
    function extraWarp(ctx, soft, fx, g) {
        var env = bell(fx.p) * (fx.amp || 1);
        if (env > 0.03) {
            bokeh(soft || ctx, g.sn + 3, fx.p, 8, [140, 200, 255], 0.5 * env, 700);
            bokeh(soft || ctx, g.sn + 9, fx.p, 6, [255, 150, 210], 0.35 * env, -600);
        }
    }
    function extraBurn(ctx, soft, fx, g) {
        var b = g.burn, p = fx.p;
        if (!b || !b.rim.length || p > 0.95) return;
        var env = smooth(p / 0.15) * (1 - smooth((p - 0.7) / 0.25)) * (fx.amp || 1);
        var c = soft || ctx;
        // Smoke rising off the burning rim.
        for (var k = 0; k < 22; k++) {
            var pt = b.rim[Math.floor(ih(g.sn, k, 140) * b.rim.length) % b.rim.length];
            var rise = (p * 1.4 + ih(g.sn, k, 141)) % 1;
            var x = pt[0] + (ih(g.sn, k, 142) - 0.5) * 60 + Math.sin(rise * 5 + k) * 30 * rise, y = pt[1] - rise * 260;
            var a = 0.2 * env * (1 - rise) * smooth(rise / 0.15);
            softSpot(c, x, y, 70 + 150 * rise, 70 + 170 * rise, 0, [58, 50, 44], a);
        }
    }
    function extraStrobe(ctx, soft, fx, g) {
        var p = fx.p, I = smooth(p / 0.12) * (1 - smooth((p - 0.82) / 0.16)) * (fx.amp || 1), x = g.x;
        if (I < 0.02) return;
        // The bar splits like light through a prism.
        [[-14, [255, 70, 90]], [-7, [255, 200, 90]], [8, [80, 220, 255]], [15, [150, 110, 255]]].forEach(function (pr) {
            ctx.fillStyle = rgba(pr[1], 0.32 * I);
            ctx.fillRect(x + pr[0] - 2, 0, 4, H);
        });
        // Dust in the air, lit as the bar passes.
        for (var k = 0; k < 70; k++) {
            var dx = (ih(g.sn, k, 150) - 0.5) * 700, dy = ih(g.sn, k, 151) * H;
            var a = I * 0.8 * Math.max(0, 1 - Math.abs(dx) / 350) * ih(g.sn, k, 152);
            if (a < 0.02) continue;
            ctx.fillStyle = 'rgba(255,250,235,' + a.toFixed(3) + ')';
            var s = 1 + 3 * ih(g.sn, k, 153);
            ctx.fillRect(x + dx, dy + (p - 0.5) * 40 * (ih(g.sn, k, 154) - 0.5), s, s);    // a slow, steady drift
        }
    }
    // A thin anamorphic streak of light where the slides swap.
    function swapFlare(c, fx, sn) {
        var at = SWAP_AT[fx.style] || 0.5, f = clamp(1 - Math.abs(fx.p - at) / 0.13, 0, 1) * (fx.amp || 1);
        if (f < 0.02) return;
        f = f * f * (3 - 2 * f);
        var y = H * (0.36 + 0.28 * ih(sn, 3, 160));
        var gr = c.createLinearGradient(0, 0, W, 0);
        gr.addColorStop(0, 'rgba(110,180,255,0)');
        gr.addColorStop(0.5, 'rgba(200,230,255,' + (0.75 * f).toFixed(3) + ')');
        gr.addColorStop(1, 'rgba(110,180,255,0)');
        c.fillStyle = gr;
        c.fillRect(0, y - 2, W, 4);
        var halo = c.createLinearGradient(0, y - 40, 0, y + 40);
        halo.addColorStop(0, 'rgba(120,180,255,0)');
        halo.addColorStop(0.5, 'rgba(120,180,255,' + (0.18 * f).toFixed(3) + ')');
        halo.addColorStop(1, 'rgba(120,180,255,0)');
        c.fillStyle = halo;
        c.fillRect(0, y - 40, W, 80);
    }

    // A new chapter (a step of the video) lands with a punch on top of its style:
    // a warm flash over the whole frame at the swap, then a ring of light that
    // races out from the middle and fades (user, 2026-11-27: steps must read strong).
    function chapterPunch(c, fx) {
        if (OWN_SWAP[fx.style]) return;          // (the 2026-12-20 styles cover or light their own swap)
        var at = SWAP_AT[fx.style] || 0.5, p = fx.p;
        // A style that lights its own swap (zoom, light speed) gets less of the flash on top:
        // over a pale 3D scene the two together went to plain white (2026-12-04).
        var own = OWN_LIGHT[fx.style] ? 0.4 : 1;
        var f = clamp(1 - Math.abs(p - at) / 0.1, 0, 1);
        f = f * f * (3 - 2 * f);
        if (f > 0.01) {
            c.fillStyle = 'rgba(255,246,230,' + (0.5 * f * own).toFixed(3) + ')';
            c.fillRect(0, 0, W, H);
        }
        var q = clamp((p - at + 0.02) / 0.42, 0, 1);
        if (q <= 0 || q >= 1) return;
        // The ring is a soft wave of light, widest at its crest and fading to nothing on both
        // sides (a stroked circle read as a drawn outline, 2026-12-04).
        var e = 1 - Math.pow(1 - q, 3), fade = (1 - q) * (1 - q) * smooth(q / 0.08);
        var R = e * Math.hypot(W, H) * 0.62, cx = W / 2, cy = H / 2, wd = 90 + 200 * e;
        var r0 = Math.max(0, R - wd), r1 = R + wd * 0.45, glow = c.createRadialGradient(cx, cy, r0, cx, cy, r1);
        var crest = (R - r0) / (r1 - r0), a = 0.4 * fade * (0.5 + 0.5 * own);
        glow.addColorStop(0, 'rgba(255,220,160,0)');
        glow.addColorStop(crest * 0.55, 'rgba(255,220,160,' + (0.22 * a).toFixed(3) + ')');
        glow.addColorStop(crest * 0.9, 'rgba(255,232,190,' + (0.78 * a).toFixed(3) + ')');
        glow.addColorStop(crest, 'rgba(255,244,222,' + a.toFixed(3) + ')');
        glow.addColorStop(crest + (1 - crest) * 0.45, 'rgba(255,232,190,' + (0.35 * a).toFixed(3) + ')');
        glow.addColorStop(1, 'rgba(255,220,160,0)');
        c.fillStyle = glow;
        c.fillRect(0, 0, W, H);
    }

    // ---- Overlays for the 2026-11-25 styles
    function drawCube(ctx, fx) {
        // The turning corner catches the light: a bright seam with a soft halo.
        var p = fx.p, ce = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
        var a = -90 * ce * Math.PI / 180, P = 2400, D = 960;
        // The edge both faces share: the old face's right edge, on a cube of half-width D.
        var xr = D * Math.cos(a) + D * Math.sin(a), zr = -D * Math.sin(a) + D * Math.cos(a) - D;
        var X = W / 2 + xr * P / (P - zr);
        var b = bell(p);
        if (b < 0.02) return;
        var gr = ctx.createLinearGradient(X - 90, 0, X + 90, 0);
        gr.addColorStop(0, 'rgba(255,255,255,0)');
        gr.addColorStop(0.5, 'rgba(255,240,210,' + (0.5 * b).toFixed(3) + ')');
        gr.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.fillStyle = gr;
        ctx.fillRect(X - 90, 0, 180, H);
        ctx.fillStyle = 'rgba(255,255,255,' + (0.85 * b).toFixed(3) + ')';
        ctx.fillRect(X - 1.5, 0, 3, H);
        drawGrain(ctx, 0.18 * b, Math.floor(p * 24), 1, [X - 200, 0, X + 200, H]);
    }
    function drawCurl(ctx, fx, g) {
        var c = g.curl, p = fx.p;
        if (!c || c.peel.length < 3 || p > 0.985) return;
        var d = CURL_D, nx = -d[0], ny = -d[1];
        // Shadow the curl casts on the new slide, along the fold.
        ctx.save();
        trace2(ctx, c.peel);
        ctx.clip();
        var sg = ctx.createLinearGradient(c.mid[0], c.mid[1], c.mid[0] + nx * 280, c.mid[1] + ny * 280);
        sg.addColorStop(0, 'rgba(0,0,0,0.42)');
        sg.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = sg;
        ctx.fillRect(0, 0, W, H);
        ctx.restore();
        // The page's back, curling over the old slide: paper, lit at the fold.
        ctx.save();
        ctx.shadowColor = 'rgba(0,0,0,0.38)';
        ctx.shadowBlur = 36;
        ctx.shadowOffsetX = 14;
        ctx.shadowOffsetY = 18;
        trace2(ctx, c.flap);
        ctx.fillStyle = '#d9dee6';
        ctx.fill();
        ctx.restore();
        ctx.save();
        trace2(ctx, c.flap);
        ctx.clip();
        // Across the flap, away from the fold: a bright roll at the fold, a
        // darker band where the page turns over, then the flat back of the page.
        var reach = Math.max(200, c.s * c.k);
        var fg = ctx.createLinearGradient(c.mid[0], c.mid[1], c.mid[0] + d[0] * reach, c.mid[1] + d[1] * reach);
        fg.addColorStop(0, '#f7f9fc');
        fg.addColorStop(0.06, '#ffffff');
        fg.addColorStop(0.2, '#c9d0da');
        fg.addColorStop(0.42, '#e3e7ee');
        fg.addColorStop(1, '#b9c2ce');
        ctx.fillStyle = fg;
        ctx.fillRect(0, 0, W, H);
        drawGrain(ctx, 0.22, 3, 1, [0, 0, W, H]);
        ctx.restore();
        // A crisp highlight along the fold.
        var L = 2600, fx0 = c.mid[0] - (-d[1]) * L, fy0 = c.mid[1] - d[0] * L;
        ctx.save();
        trace2(ctx, c.flap);
        ctx.clip();
        ctx.strokeStyle = 'rgba(255,255,255,0.9)';
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.moveTo(fx0, fy0);
        ctx.lineTo(c.mid[0] + (-d[1]) * L, c.mid[1] + d[0] * L);
        ctx.stroke();
        ctx.restore();
    }
    // Speed streaks for the opening's slam: fine lines of light along the rays from the
    // centre, each with a soft width and a tail that fades out (2026-12-04: they were 130
    // drawn lines three pixels thick, which read as a cartoon). Twice as many, a third as wide.
    function speedLines(ctx, sn, p, count, inner, len, rgbA, rgbB, alpha, width) {
        var k = scaleOf(ctx), ta = streakTile('sl' + rgbA.join('-'), [255, 255, 255], rgbA), tb = streakTile('sl' + rgbB.join('-'), [255, 255, 255], rgbB);
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (var i = 0; i < count * 2; i++) {
            var a = ih(sn, i, 51) * TAU, r0 = inner + ih(sn, i, 52) * 420;
            var l = len * (0.3 + 1.0 * ih(sn, i, 53));
            var ca = Math.cos(a), sa = Math.sin(a) * 0.75;
            streak(ctx, k, ih(sn, i, 54) > 0.65 ? tb : ta, W / 2 + ca * r0, H / 2 + sa * r0, W / 2 + ca * (r0 + l), H / 2 + sa * (r0 + l),
                width * (0.45 + 0.9 * Math.pow(ih(sn, i, 56), 2)), alpha * (0.35 + 0.65 * ih(sn, i, 55)));
        }
        ctx.restore();
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.globalAlpha = 1;
    }
    // Zoom-through, over the pictures: fine streaks of light along the rays from the centre,
    // as long as the camera is fast (user, 2026-12-04: the drawn speed lines read as a
    // cartoon), a few out-of-focus highlights going past, and a soft bloom where the two
    // pictures change places. No white-out: the blur and the bloom hide the swap.
    var ZOOM_TINT = [['zw', [255, 252, 244], [255, 218, 160]], ['zc', [246, 250, 255], [140, 186, 255]], ['zn', [255, 255, 255], [226, 232, 244]]];
    function drawZoom(ctx, soft, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, mv = zoomMove(p, amp);
        var sp = clamp(mv.v / mv.vmax, 0, 1);          // how fast the camera is now, 0..1
        var cx = W / 2, cy = H / 2, i;
        var c = soft || ctx;
        if (sp > 0.03) {
            var k = scaleOf(ctx), tiles = ZOOM_TINT.map(function (t) { return streakTile(t[0], t[1], t[2]); });
            var R0 = 90, LR = Math.log(1500 / R0);
            ctx.save();
            ctx.globalCompositeOperation = 'lighter';
            for (i = 0; i < 620; i++) {
                var par = 0.45 + 1.1 * Math.pow(ih(sn, i, 52), 1.6);            // near things pass faster
                var l = ih(sn, i, 53) + par * mv.zo * 0.5;
                l -= Math.floor(l);
                var r = R0 * Math.exp(l * LR);
                var len = r * (1 - Math.exp(-par * mv.v * 0.07));
                if (len < 4) continue;
                var ends = smooth(l / 0.14) * (1 - smooth((l - 0.88) / 0.12));
                var h4 = ih(sn, i, 54), al = (0.10 + 0.9 * h4 * h4) * Math.pow(sp, 1.25) * ends * amp;
                if (al < 0.01) continue;
                var a = ih(sn, i, 51) * TAU, ca = Math.cos(a), sa = Math.sin(a);
                var wd = (1.1 + 2.6 * Math.pow(ih(sn, i, 56), 3)) * (0.7 + r / 1400);
                var pick = ih(sn, i, 55);
                streak(ctx, k, tiles[pick < 0.5 ? 0 : pick < 0.82 ? 1 : 2], cx + ca * (r - len), cy + sa * (r - len),
                    cx + ca * r, cy + sa * r, wd, al);
            }
            ctx.restore();
            // Out-of-focus highlights drifting out past the camera.
            for (i = 0; i < 16; i++) {
                var bl = ih(sn, i, 71) + (0.7 + 0.8 * ih(sn, i, 72)) * mv.zo * 0.45;
                bl -= Math.floor(bl);
                var br = 120 * Math.exp(bl * 2.5), ba = ih(sn, i, 73) * TAU;
                var bs = (26 + 70 * ih(sn, i, 74)) * (0.5 + 1.2 * bl);
                var bal = (0.05 + 0.12 * ih(sn, i, 75)) * sp * smooth(bl / 0.2) * (1 - smooth((bl - 0.75) / 0.25)) * amp;
                if (bal < 0.006) continue;
                var tint = ih(sn, i, 76) > 0.5 ? [255, 226, 178] : [186, 214, 255];
                radial(c, cx + Math.cos(ba) * br, cy + Math.sin(ba) * br, bs, [[0, rgba(tint, bal * 0.8)], [0.55, rgba(tint, bal * 0.72)],
                    [0.82, rgba(tint, bal * 0.4)], [1, rgba(tint, 0)]]);
            }
        }
        // The bloom: widest and brightest as the new picture comes through, gone as it lands.
        var f = gauss(p - (ZM.m + 0.1), 0.15) * amp;
        if (f > 0.01) {
            c.fillStyle = 'rgba(255,238,214,' + (0.04 * f).toFixed(3) + ')';
            c.fillRect(0, 0, W, H);
            softSpot(c, cx, cy, 1150, 800, 0, [255, 236, 206], 0.2 * f);
            softSpot(c, cx, cy, 520, 400, 0, [255, 248, 236], 0.24 * f);
        }
        drawGrain(ctx, 0.14 * sp * amp, Math.floor(p * 24), 1, [0, 0, W, H]);
    }
    // Light speed, over the pictures. Three layers of stars at different depths (the near ones
    // are few, bright and fast; the far ones many, faint and slow), each a fine streak with a
    // white-hot core that falls off to blue or violet. A star's streak is as long as the
    // distance it covered while the shutter was open, so it is a point while the ship creeps,
    // stretches with the speed, reaches off the frame at the jump, and draws back to a point
    // after it. Under them: the glow of the tunnel at the vanishing point, wide soft rays, and
    // rings of light that travel out with the stars; at the jump a short flare.
    var LS_TINT = [['lsb', [255, 255, 255], [112, 164, 255]], ['lsv', [255, 252, 255], [168, 128, 255]],
        ['lsc', [252, 255, 255], [96, 214, 255]], ['lsw', [255, 255, 250], [255, 222, 176]]];
    var LS_LAYERS = [
        // count, speed, width from..to, light from..to
        [440, 0.55, 1.1, 1.9, 0.22, 0.62],
        [230, 1.0, 1.6, 2.8, 0.36, 0.88],
        [64, 1.7, 2.8, 5.0, 0.6, 1.0]
    ];
    function ringOfLight(c, cx, cy, r, wd, rgb, a) {
        if (a < 0.004 || r < 2) return;
        var r0 = Math.max(0, r - wd), r1 = r + wd * 0.6, gr = c.createRadialGradient(cx, cy, r0, cx, cy, r1);
        var crest = (r - r0) / (r1 - r0);
        gr.addColorStop(0, rgba(rgb, 0));
        gr.addColorStop(crest * 0.6, rgba(rgb, a * 0.3));
        gr.addColorStop(crest, rgba(rgb, a));
        gr.addColorStop(crest + (1 - crest) * 0.5, rgba(rgb, a * 0.3));
        gr.addColorStop(1, rgba(rgb, 0));
        c.fillStyle = gr;
        var x0 = Math.max(0, cx - r1), y0 = Math.max(0, cy - r1), x1 = Math.min(W, cx + r1), y1 = Math.min(H, cy + r1);
        if (x1 > x0 && y1 > y0) c.fillRect(x0, y0, x1 - x0, y1 - y0);
    }
    function drawLightspeed(ctx, soft, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, mv = lightMove(p, amp);
        var c = soft || ctx, cx = W / 2, cy = H / 2, i, L;
        var env = smooth(p / 0.1) * (1 - smooth((p - 0.74) / 0.23)) * (0.55 + 0.45 * amp);
        if (env < 0.004) return;
        var n = mv.n, k = scaleOf(ctx), ks = scaleOf(c);
        var tiles = LS_TINT.map(function (t) { return streakTile(t[0], t[1], t[2]); });
        var R0 = 36, LR = Math.log(1560 / R0), shutter = 0.105;
        // 1. The tunnel: a glow at the vanishing point that swells with the speed.
        var glow = (0.1 + 0.9 * Math.pow(n, 0.55)) * env;
        softSpot(c, cx, cy, 380 + 900 * n, 300 + 700 * n, 0, [70, 110, 255], 0.34 * glow);
        softSpot(c, cx, cy, 200 + 420 * n, 170 + 340 * n, 0, [150, 130, 255], 0.3 * glow);
        softSpot(c, cx, cy, 60 + 240 * n, 54 + 200 * n, 0, [236, 242, 255], 0.75 * Math.pow(n, 0.8) * env);
        // 2. Wide soft rays out of it, turning slowly.
        if (n > 0.02) {
            c.save();
            c.globalCompositeOperation = 'lighter';
            for (i = 0; i < 30; i++) {
                var ra = ih(sn, i, 81) * TAU + 0.05 * mv.run * (ih(sn, i, 82) - 0.5);
                var rl = 500 + 900 * ih(sn, i, 83), rw = 50 + 190 * ih(sn, i, 84);
                var ral = (0.05 + 0.13 * ih(sn, i, 85)) * Math.pow(n, 0.8) * env;
                streak(c, ks, tiles[i % 3], cx + Math.cos(ra) * 40, cy + Math.sin(ra) * 40,
                    cx + Math.cos(ra) * (40 + rl * (0.5 + 0.5 * n)), cy + Math.sin(ra) * (40 + rl * (0.5 + 0.5 * n)), rw, ral);
            }
            c.restore();
            c.setTransform(ks, 0, 0, ks, 0, 0);
            c.globalAlpha = 1;
        }
        // 3. Rings of light that travel out with the stars: the walls of the tunnel going by.
        for (i = 0; i < 4; i++) {
            var gl = i / 4 + mv.run * 0.9 / LR;
            gl -= Math.floor(gl);
            var gr = R0 * Math.exp(gl * LR);
            ringOfLight(c, cx, cy, gr, 30 + gr * 0.22, i % 2 ? [150, 140, 255] : [110, 170, 255],
                0.2 * Math.pow(n, 0.7) * env * smooth(gl / 0.2) * (1 - smooth((gl - 0.8) / 0.2)));
        }
        // 4. The stars.
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        var idx = 0;
        for (L = 0; L < LS_LAYERS.length; L++) {
            var lay = LS_LAYERS[L], sd = sn + 7001 * (L + 1);
            var adv = lay[1] * mv.run / LR, str = Math.exp(-lay[1] * (mv.v - LS.creep) * shutter);
            for (i = 0; i < lay[0]; i++, idx++) {
                var l = ih(sd, i, 62) + adv * (0.8 + 0.4 * ih(sd, i, 66));
                l -= Math.floor(l);
                var r = R0 * Math.exp(l * LR), wd = lay[2] + (lay[3] - lay[2]) * Math.pow(ih(sd, i, 65), 2);
                var len = Math.max(r * (1 - str), wd * 1.5);
                var ends = smooth(l / 0.1) * (1 - smooth((l - 0.9) / 0.1));
                var al = (lay[4] + (lay[5] - lay[4]) * ih(sd, i, 64)) * ends * env * (0.72 + 0.5 * n);
                if (al < 0.012) continue;
                var a = ih(sd, i, 61) * TAU, ca = Math.cos(a), sa = Math.sin(a);
                if ((r - len) * Math.abs(ca) > cx + 40 || (r - len) * Math.abs(sa) > cy + 40) continue;      // wholly off the frame
                var pick = ih(sd, i, 63), tile = tiles[pick < 0.5 ? 0 : pick < 0.74 ? 1 : pick < 0.92 ? 2 : 3];
                // A streak thins as it stretches, as a real exposure of a moving point does.
                var thin = 1 / (1 + 0.006 * len);
                streak(ctx, k, tile, cx + ca * (r - len), cy + sa * (r - len), cx + ca * r, cy + sa * r, wd * (0.62 + 0.38 * thin) * (0.75 + r / 1900), al);
                if (L === 2 && c !== ctx) {
                    // The near stars bloom.
                    streak(c, ks, tile, cx + ca * (r - len * 1.04), cy + sa * (r - len * 1.04), cx + ca * (r + 6), cy + sa * (r + 6), wd * 7, al * 0.42);
                }
            }
        }
        ctx.restore();
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.globalAlpha = 1;
        c.setTransform(ks, 0, 0, ks, 0, 0);
        c.globalAlpha = 1;
        // 5. The jump: a short flare from the vanishing point, brightest in the middle, with a
        //    thin streak of light across the frame (not a flat white frame).
        var fl = gauss(p - LS.pc, 0.052) * (0.6 + 0.4 * amp);
        if (fl > 0.01) {
            radial(c, cx, cy, 1250, [[0, 'rgba(244,248,255,' + (0.94 * fl).toFixed(3) + ')'], [0.22, 'rgba(214,230,255,' + (0.74 * fl).toFixed(3) + ')'],
                [0.55, 'rgba(150,186,255,' + (0.46 * fl).toFixed(3) + ')'], [1, 'rgba(110,140,255,' + (0.26 * fl).toFixed(3) + ')']]);
            softSpot(c, cx, cy, 1500 * fl + 300, 30 + 40 * fl, 0, [190, 216, 255], 0.7 * fl);
            softSpot(c, cx, cy, 2000 * fl + 300, 9, 0, [236, 244, 255], 0.8 * fl);
        }
        // 6. Dropping out: one soft wave of light runs out from the vanishing point.
        var q = clamp((p - LS.pc) / 0.36, 0, 1);
        if (q > 0 && q < 1) {
            var we = easeOut(q, 2.4);
            ringOfLight(c, cx, cy, 60 + 1350 * we, 80 + 260 * we, [170, 200, 255], 0.42 * (1 - q) * (1 - q) * smooth(q / 0.1) * (0.6 + 0.4 * amp));
        }
        drawGrain(ctx, 0.16 * Math.pow(n, 0.6) * env, Math.floor(p * 27), 1, [0, 0, W, H]);
    }
    // The opening's slam: speed streaks as the old frame flies at the camera, a white
    // flash at the cut, then a shockwave ring (white with a gold edge) out from the middle.
    function drawSlam(ctx, soft, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sw = SWAP_AT.slam, sn = g.sn;
        var pre = smooth(p / sw) * (1 - smooth((p - sw) / 0.12));
        if (pre > 0.02) {
            ctx.lineCap = 'round';
            speedLines(ctx, sn, p, 130, 120 + 520 * p, 240 + 760 * pre, [255, 255, 255], GOLD, 0.6 * pre * amp, 3);
        }
        var c = soft || ctx;
        var fl = clamp(1 - Math.abs(p - sw) / 0.11, 0, 1);
        fl = fl * fl * (3 - 2 * fl);
        if (fl > 0.01) {
            c.fillStyle = 'rgba(255,252,244,' + (0.92 * fl * amp).toFixed(3) + ')';
            c.fillRect(0, 0, W, H);
        }
        var q = clamp((p - sw) / 0.55, 0, 1);
        if (q > 0 && q < 1) {
            // The shockwave is a soft wave of light with a gold wave inside it, not two drawn
            // circles (2026-12-04).
            var e = 1 - Math.pow(1 - q, 3), fade = 1 - q, cx = W / 2, cy = H / 2;
            var R = 60 + e * Math.hypot(W, H) * 0.62;
            ringOfLight(c, cx, cy, R, 70 + 150 * e, [255, 240, 214], 0.62 * fade * amp);
            ringOfLight(c, cx, cy, R * 0.84, 50 + 110 * e, GOLD, 0.4 * fade * amp);
            ringOfLight(ctx, cx, cy, R, 10 + 14 * fade, [255, 250, 240], 0.5 * fade * fade * amp);
        }
        if (fl > 0.05) drawGrain(ctx, 0.3 * fl, Math.floor(p * 30), 1, [0, 0, W, H]);
    }
    function drawLiquid(ctx, fx, g) {
        var p = fx.p, b = bell(p);
        if (!g.blobs || !g.blobs.length || p > 0.985) return;
        g.blobs.forEach(function (bl, k) {
            // A dark meniscus outside the edge and a bright rim inside it.
            ctx.save();
            trace2(ctx, bl.pts);
            ctx.lineJoin = 'round';
            ctx.strokeStyle = 'rgba(4,10,24,' + (0.35 * b + 0.1).toFixed(3) + ')';
            ctx.lineWidth = 22;
            ctx.stroke();
            ctx.clip();
            ctx.strokeStyle = 'rgba(220,240,255,' + (0.55 * b + 0.15).toFixed(3) + ')';
            ctx.lineWidth = 7;
            trace2(ctx, bl.pts);
            ctx.stroke();
            ctx.restore();
            // A highlight on the upper left of each blob.
            var hx = bl.cx - bl.r * 0.45, hy = bl.cy - bl.r * 0.5, hr = Math.min(260, bl.r * 0.22);
            if (hr > 6 && k > 0) radial(ctx, hx, hy, hr, [[0, 'rgba(255,255,255,0.55)'], [1, 'rgba(255,255,255,0)']]);
        });
        drawGrain(ctx, 0.12 * b, Math.floor(p * 24), 1, [0, 0, W, H]);
    }
    // Split panels, over the pictures: what makes the slats read as a layer in front of the
    // new picture. Each slat's leading edge is a thin line of light with a soft glow on the
    // slat; beyond it the slat's shadow falls on the new picture and fades out; where an
    // open column stands beside a slat that has not gone yet, that slat shades it along the
    // seam; and a slat about to move shows a glint on its edge and its seams.
    function shade(ctx, x0, y0, x1, y1, bx, by, bw, bh, a0) {          // black, a0 at (x0, y0) fading to 0 at (x1, y1), over a box
        if (a0 < 0.01 || bw <= 0 || bh <= 0) return;
        var gr = ctx.createLinearGradient(x0, y0, x1, y1);
        gr.addColorStop(0, 'rgba(0,0,0,' + a0.toFixed(3) + ')');
        gr.addColorStop(0.35, 'rgba(0,0,0,' + (a0 * 0.42).toFixed(3) + ')');
        gr.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = gr;
        ctx.fillRect(bx, by, bw, bh);
    }
    function drawSplit(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, ps = g.panels;
        if (!ps || p > 0.985) return;
        ps.forEach(function (r, i) {
            var x = r.x, w = r.w;
            if (r.u > 0 && r.e < 0.002) {
                // The wait before it goes: a glint runs along the edge it will leave from,
                // and its seams show.
                var a = Math.sin(clamp(r.u / 0.12, 0, 1) * Math.PI) * amp, ey = r.top ? 0 : H - 3;
                ctx.fillStyle = 'rgba(255,255,255,' + (0.7 * a).toFixed(3) + ')';
                ctx.fillRect(x, ey, w, 3);
                var gl = ctx.createLinearGradient(0, r.top ? 0 : H, 0, r.top ? 70 : H - 70);
                gl.addColorStop(0, 'rgba(255,255,255,' + (0.07 * a).toFixed(3) + ')');
                gl.addColorStop(1, 'rgba(255,255,255,0)');
                ctx.fillStyle = gl;
                ctx.fillRect(x, r.top ? 0 : H - 70, w, 70);
                ctx.fillStyle = 'rgba(0,0,0,' + (0.3 * a).toFixed(3) + ')';
                ctx.fillRect(x, 0, 1, H);
                ctx.fillRect(x + w - 1, 0, 1, H);
                return;
            }
            if (r.e <= 0.002 || r.e >= 0.998) return;
            var k = Math.pow(Math.sin(r.e * Math.PI), 0.55) * amp;        // strong through the move, soft at both ends
            var y = r.top ? r.y1 : r.y0, s = r.top ? -1 : 1;              // the slat's edge; s points into the open part
            // The slat's shadow on the new picture.
            var reach = 30 + 46 * Math.sin(r.e * Math.PI);
            shade(ctx, 0, y, 0, y + s * reach, x, r.top ? Math.max(0, y - reach) : y, w, Math.min(reach, r.top ? y : H - y), 0.34 * k);
            // The neighbours that have not gone yet shade this column along the seams.
            [[i - 1, x, 1], [i + 1, x + w, -1]].forEach(function (nb) {
                var o = ps[nb[0]];
                if (!o) return;
                // The part of this column's opening that the neighbour's slat still stands beside.
                var segs = o.h <= 0 ? [[r.y0, r.y1]] : [[r.y0, Math.min(r.y1, o.y0)], [Math.max(r.y0, o.y1), r.y1]];
                segs.forEach(function (sg) {
                    if (sg[1] - sg[0] < 2) return;
                    shade(ctx, nb[1], 0, nb[1] + nb[2] * 22, 0, nb[2] > 0 ? nb[1] : nb[1] - 22, sg[0], 22, sg[1] - sg[0], 0.24 * amp);
                });
            });
            // The edge itself: a glow on the slat, then the line of light.
            var eg = ctx.createLinearGradient(0, y, 0, y - s * 18);
            eg.addColorStop(0, 'rgba(255,244,224,' + (0.17 * k).toFixed(3) + ')');
            eg.addColorStop(1, 'rgba(255,244,224,0)');
            ctx.fillStyle = eg;
            ctx.fillRect(x, r.top ? y : y - 18, w, 18);
            ctx.fillStyle = 'rgba(255,255,255,' + (0.85 * k).toFixed(3) + ')';
            ctx.fillRect(x, y - (r.top ? 0 : 1.5), w, 1.5);
            ctx.fillStyle = 'rgba(0,0,0,' + (0.5 * k).toFixed(3) + ')';
            ctx.fillRect(x, y + (r.top ? -1 : 0) + s, w, 1);            // a hairline of dark where the slat meets its shadow
        });
    }

    // ---- Lens flip (user, 2026-12-18: "a camera lens that is flipping"). An iris of dark blades
    // closes on the old picture until it is seen through a round lens; the lens flips over on
    // its upright axis (the picture turns with it); the new picture is behind it; the iris
    // opens to the whole frame. Everything around the opening is solid and flat (one dark
    // colour, hard lines): no soft dark gradient, which would band after YouTube re-encodes.
    var LENS = { r: 318, far: 1260, close: 0.33, open: 0.67, blades: 8, depth: 170 };
    function lensMove(p) {
        var r, deg = 0, tight;
        if (p < LENS.close) { tight = easeIO(p / LENS.close); deg = 0; }
        else if (p > LENS.open) { tight = 1 - easeIO((p - LENS.open) / (0.985 - LENS.open)); deg = 180; }
        else { tight = 1; deg = 180 * easeIO((p - LENS.close) / (LENS.open - LENS.close)); }
        // (the opening closes fast at first and eases onto the lens: a square of the ease)
        r = LENS.r + (LENS.far - LENS.r) * Math.pow(1 - tight, 1.7);
        var rad = deg * Math.PI / 180;
        return { r: r, deg: deg, c: Math.abs(Math.cos(rad)), side: Math.sin(rad), tight: tight,
                 twist: 0.9 * (1 - tight) + rad * 0.25 };
    }
    function irisPts(cx, cy, r, sx, twist, n) {
        var pts = [];
        for (var i = 0; i < n; i++) {
            var a = twist + i / n * TAU;
            pts.push([cx + Math.cos(a) * r * sx, cy + Math.sin(a) * r]);
        }
        return pts;
    }
    function ellipse(ctx, cx, cy, rx, ry) { ctx.beginPath(); ctx.ellipse(cx, cy, Math.max(0.01, rx), Math.max(0.01, ry), 0, 0, TAU); }
    function drawLens(ctx, fx, g) {
        var p = fx.p, m = lensMove(p), cx = W / 2, cy = H / 2, n = LENS.blades;
        var sx = Math.max(m.c, 0.0001), r = m.r;
        var pts = irisPts(cx, cy, r, sx, m.twist, n);
        // 1. The blades: everything but the opening.
        ctx.fillStyle = '#0a0d14';
        ctx.beginPath();
        ctx.rect(-4, -4, W + 8, H + 8);
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (var i = n - 1; i >= 0; i--) ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.closePath();
        ctx.fill('evenodd');
        // 2. Each blade's edge runs on past the corner of the opening (what makes it read as an iris).
        var reach = Math.min(1500, r * 1.25 + 160);
        ctx.lineCap = 'butt';
        for (i = 0; i < n; i++) {
            var a = pts[i], b = pts[(i + 1) % n];
            var dx = b[0] - a[0], dy = b[1] - a[1], l = Math.sqrt(dx * dx + dy * dy) || 1;
            ctx.strokeStyle = 'rgba(96,108,132,0.55)';
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.moveTo(a[0], a[1]);
            ctx.lineTo(b[0] + dx / l * reach * (0.3 + 0.7 * sx), b[1] + dy / l * reach);
            ctx.stroke();
        }
        // The rim of the opening itself: a hair of light on the blades' inner edges.
        ctx.strokeStyle = 'rgba(190,202,224,0.7)';
        ctx.lineWidth = 2.5;
        ctx.lineJoin = 'round';
        tracePoly(ctx, pts);
        ctx.stroke();
        // 3. The lens barrel: rings around the opening, seen whole when the opening is small.
        var k = smooth((m.tight - 0.55) / 0.45);
        if (k > 0.01) {
            var R0 = r / Math.cos(Math.PI / n) + 14, R1 = R0 + 74, off = LENS.depth * 0.5 * m.side;
            ctx.save();
            ctx.globalAlpha = k;
            // Nothing of the barrel may cover the opening: it is drawn only outside it.
            ctx.beginPath();
            ctx.rect(-4, -4, W + 8, H + 8);
            ctx.moveTo(pts[0][0], pts[0][1]);
            for (i = n - 1; i >= 0; i--) ctx.lineTo(pts[i][0], pts[i][1]);
            ctx.closePath();
            ctx.clip('evenodd');
            // The barrel's side comes into view as the lens turns: a flat band behind the front
            // rim, with the grip's ribs across it.
            var sgn = m.deg < 90 ? 1 : -1, fxo = 0;
            if (m.side > 0.02) {
                var far = cx + sgn * 2 * off;
                ctx.fillStyle = '#161c2a';
                ellipse(ctx, far, cy, R1 * sx, R1); ctx.fill();
                ctx.fillRect(Math.min(cx, far), cy - R1, Math.abs(far - cx), 2 * R1);
                ctx.fillStyle = '#222b3d';
                for (var q = 0; q < 6; q++) {
                    var qx = cx + (far - cx) * (q + 0.5) / 6, qw = Math.abs(far - cx) * 0.07;
                    ctx.fillRect(qx - qw / 2, cy - R1 * 0.97, qw, 2 * R1 * 0.97);
                }
                ctx.fillStyle = 'rgba(176,188,210,0.5)';
                ctx.fillRect(Math.min(cx, far), cy - R1 - 1, Math.abs(far - cx), 2);
                ctx.fillRect(Math.min(cx, far), cy + R1 - 1, Math.abs(far - cx), 2);
                // the front of the lens, over its side
                ctx.fillStyle = '#0a0d14';
                ellipse(ctx, cx, cy, R1 * sx, R1); ctx.fill();
            }
            ctx.strokeStyle = '#2a3346'; ctx.lineWidth = 26;
            ellipse(ctx, cx + fxo, cy, (R0 + 13) * sx, R0 + 13); ctx.stroke();
            ctx.strokeStyle = '#141925'; ctx.lineWidth = 34;
            ellipse(ctx, cx + fxo, cy, (R0 + 46) * sx, R0 + 46); ctx.stroke();
            ctx.strokeStyle = 'rgba(150,164,190,0.8)'; ctx.lineWidth = 2;
            ellipse(ctx, cx + fxo, cy, R0 * sx, R0); ctx.stroke();
            ellipse(ctx, cx + fxo, cy, R1 * sx, R1); ctx.stroke();
            ctx.strokeStyle = 'rgba(245,184,61,0.85)'; ctx.lineWidth = 3;          // the lens's gold ring
            ellipse(ctx, cx + fxo, cy, (R0 + 30) * sx, R0 + 30); ctx.stroke();
            // Marks around the ring (they turn with the iris).
            ctx.fillStyle = 'rgba(200,210,228,0.7)';
            for (i = 0; i < 36; i++) {
                var ma = m.twist * 0.5 + i / 36 * TAU, mr = R0 + 56, ml = i % 3 ? 5 : 11;
                ctx.save();
                ctx.translate(cx + fxo + Math.cos(ma) * mr * sx, cy + Math.sin(ma) * mr);
                ctx.rotate(Math.atan2(Math.sin(ma), Math.cos(ma) * sx));
                ctx.fillRect(-ml / 2, -1.2, ml, 2.4);
                ctx.restore();
            }
            ctx.restore();
            // 4. The glass catches the light: two short arcs that slide across as it turns.
            var gl = k * (0.22 + 0.5 * m.side);
            ctx.strokeStyle = 'rgba(255,255,255,' + gl.toFixed(3) + ')';
            ctx.lineWidth = 7; ctx.lineCap = 'round';
            var ga = -2.4 + 1.3 * (m.deg / 180);
            ctx.beginPath(); ctx.ellipse(cx, cy, Math.max(0.01, r * 0.8 * sx), r * 0.8, 0, ga, ga + 0.5); ctx.stroke();
            ctx.lineWidth = 3;
            ctx.beginPath(); ctx.ellipse(cx, cy, Math.max(0.01, r * 0.66 * sx), r * 0.66, 0, ga + 0.12, ga + 0.42); ctx.stroke();
            // Edge-on, the lens is only its barrel: a line of light down its rim.
            if (m.c < 0.12) {
                ctx.fillStyle = 'rgba(255,246,226,' + (0.8 * (1 - m.c / 0.12)).toFixed(3) + ')';
                ctx.fillRect(cx - 1.5, cy - R1 + 20, 3, 2 * R1 - 40);
            }
        }
        drawGrain(ctx, 0.1 * m.tight, Math.floor(p * 24), 1, [0, 0, W, H]);
    }

    // ---- Shutter snap: two curtains of flat slats meet in the middle and part again, fast, like
    // a camera's shutter. The new picture is behind them, a touch over-exposed for an instant.
    var SHUT = { a: 0.40, b: 0.60 };
    function shutterMove(p) {
        var close = easeIn(p / SHUT.a, 2.6), open = easeOut((p - SHUT.b) / (0.985 - SHUT.b), 2.6);
        return { close: clamp(close, 0, 1), open: clamp(open, 0, 1), gap: p < SHUT.a ? 1 - close : p < SHUT.b ? 0 : open };
    }
    function drawShutter(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, m = shutterMove(p), half = H / 2 + 6;
        var y = half * (1 - m.gap);          // how far each curtain has come in
        if (y > 0.5) {
            var slat = 96;
            [[0, 1], [H, -1]].forEach(function (c) {
                var edge = c[0] + c[1] * y;                       // the curtain's leading edge
                ctx.fillStyle = '#07090e';
                ctx.fillRect(0, c[1] > 0 ? 0 : edge, W, y);
                // the slats' seams ride with the curtain
                ctx.fillStyle = '#161b27';
                for (var s = slat; s < y; s += slat) ctx.fillRect(0, edge - c[1] * s - 1.5, W, 3);
                ctx.fillStyle = 'rgba(176,188,210,0.85)';
                ctx.fillRect(0, edge - (c[1] > 0 ? 3 : 0), W, 3);
            });
        }
        // The instant after it opens: one bright frame's worth of flash, gone in a few frames.
        var f = p >= SHUT.b ? Math.pow(1 - clamp((p - SHUT.b) / 0.2, 0, 1), 2) : 0;
        if (f > 0.01) {
            ctx.fillStyle = 'rgba(255,250,240,' + (0.34 * f * amp).toFixed(3) + ')';
            ctx.fillRect(0, half * (1 - m.gap), W, H - 2 * half * (1 - m.gap));
        }
    }

    // ---- Whip pan: the camera is thrown sideways. Both pictures travel the same way as one move
    // (see paint: the travel and the smear are in each picture's own filter); over them, fine
    // streaks of light along the move while it is fast.
    var WHIP = { travel: 1040, blur: 86 };
    function whipMove(p, amp) {
        // Out: from rest, faster and faster to the left. In: arrives fast from the right, stops softly.
        var eo = easeIn(clamp(p / 0.56, 0, 1), 2.4), ei = 1 - easeOut(clamp((p - 0.44) / 0.5, 0, 1), 3.2);
        var vo = clamp(p / 0.56, 0, 1), vi = clamp(1 - (p - 0.44) / 0.5, 0, 1);
        var settle = p > 0.9 ? Math.sin((p - 0.9) / 0.085 * Math.PI) * 7 * amp : 0;
        return { dxOut: -WHIP.travel * eo, dxIn: WHIP.travel * ei - settle,
                 blurOut: WHIP.blur * Math.pow(vo, 1.6) * (0.5 + 0.5 * amp), blurIn: WHIP.blur * Math.pow(vi, 2.2) * (0.5 + 0.5 * amp),
                 speed: Math.sin(clamp((p - 0.08) / 0.8, 0, 1) * Math.PI) };
    }
    function drawWhip(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, m = whipMove(p, amp), sp = Math.pow(m.speed, 1.4);
        if (sp < 0.03) return;
        var k = scaleOf(ctx), ta = streakTile('wpa', [255, 255, 255], [255, 226, 180]), tb = streakTile('wpb', [255, 255, 255], [170, 200, 255]);
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (var i = 0; i < 150; i++) {
            var y = ih(sn, i, 61) * H, len = (220 + 900 * ih(sn, i, 62)) * sp;
            var x = mod(ih(sn, i, 63) * (W + 1400) - p * 5200 * (0.6 + 0.8 * ih(sn, i, 64)), W + 1400) - 700;
            var al = (0.05 + 0.3 * Math.pow(ih(sn, i, 65), 2)) * sp * amp;
            streak(ctx, k, ih(sn, i, 66) > 0.6 ? tb : ta, x, y, x + len, y, 1 + 2.4 * Math.pow(ih(sn, i, 67), 3), al);
        }
        ctx.restore();
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.globalAlpha = 1;
        drawGrain(ctx, 0.1 * sp * amp, Math.floor(p * 24), 1, [0, 0, W, H]);
    }

    // ---- Christmas (user, 2026-12-18; only where it is picked): a red ribbon with gold edges sweeps
    // across on a slant and the new picture is behind it. Snow falls the whole time, thickest as the
    // ribbon passes the middle (with a short veil of white, like a flurry), and gold stars twinkle
    // in the ribbon's wake. Flat colours only: nothing that bands.
    var XMAS = { slant: 170, band: 132, flakes: 260, stars: 16 };
    function xmasX(p) { return -420 + (W + 840) * (0.3 * p + 0.7 * easeIO(p)); }
    function star(ctx, x, y, r, rot, n) {
        ctx.beginPath();
        for (var i = 0; i < n * 2; i++) {
            var a = rot + i * Math.PI / n, rr = i % 2 ? r * 0.42 : r;
            ctx[i ? 'lineTo' : 'moveTo'](x + Math.cos(a) * rr, y + Math.sin(a) * rr);
        }
        ctx.closePath();
    }
    function drawXmas(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, x = g.x, s = XMAS.slant, hb = XMAS.band / 2, i;
        var storm = Math.pow(bell(p), 0.7);
        // 1. A flurry's veil at the thick of it.
        var veil = 0.3 * Math.pow(bell(p), 3) * amp;
        if (veil > 0.01) { ctx.fillStyle = 'rgba(244,248,255,' + veil.toFixed(3) + ')'; ctx.fillRect(0, 0, W, H); }
        // 2. The ribbon: red, a darker fold line each side, gold edges, a fine gold stripe down the middle.
        var band = function (off, w, color) {
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.moveTo(x + s + off - w / 2, -8); ctx.lineTo(x + s + off + w / 2, -8);
            ctx.lineTo(x - s + off + w / 2, H + 8); ctx.lineTo(x - s + off - w / 2, H + 8);
            ctx.closePath(); ctx.fill();
        };
        band(0, XMAS.band, '#c8102e');
        band(-hb + 22, 10, '#a00d25'); band(hb - 22, 10, '#a00d25');
        band(-hb + 5, 10, '#f5b83d'); band(hb - 5, 10, '#f5b83d');
        band(0, 4, '#ffd98a');
        // 3. Gold stars in the ribbon's wake: each comes on as the ribbon passes it, twinkles and goes.
        for (i = 0; i < XMAS.stars; i++) {
            var sy = (i + 0.5) / XMAS.stars * H + (ih(sn, i, 81) - 0.5) * 50;
            var edge = x + s - 2 * s * (sy / H);                     // the ribbon's centre at this height
            var sx = edge - 90 - 330 * ih(sn, i, 82);
            var age = clamp((edge - sx - 80) / 520, 0, 1);
            var a = Math.sin(age * Math.PI) * (0.65 + 0.35 * Math.sin(p * 40 + i * 2.1));
            if (a < 0.03 || sx < -40 || sx > W + 40) continue;
            ctx.fillStyle = 'rgba(255,207,92,' + clamp(a, 0, 1).toFixed(3) + ')';
            star(ctx, sx, sy, (12 + 22 * ih(sn, i, 83)) * (0.6 + 0.4 * a), p * 2 + i, i % 3 ? 4 : 5);
            ctx.fill();
        }
        // 4. Snow, in front of everything: near flakes are larger and fall faster; each drifts a little.
        for (i = 0; i < XMAS.flakes; i++) {
            var depth = ih(sn, i, 91);
            if (ih(sn, i, 92) > 0.25 + 0.75 * storm) continue;       // fewer at the start and the end
            var r = 2.5 + 11 * depth * depth;
            var fy = mod(ih(sn, i, 93) * (H + 80) + p * (520 + 1500 * depth), H + 80) - 40;
            var fxp = mod(ih(sn, i, 94) * (W + 80) + Math.sin(p * 5 + i) * (14 + 30 * depth) + p * 120 * depth, W + 80) - 40;
            ctx.fillStyle = 'rgba(255,255,255,' + ((0.5 + 0.45 * depth) * Math.min(1, storm * 1.6)).toFixed(3) + ')';
            ctx.beginPath(); ctx.arc(fxp, fy, r, 0, TAU); ctx.fill();
        }
    }

    // ------------------------------------------------------------------
    // 2026-12-20: the transitions of the user's spec
    // ------------------------------------------------------------------
    function easeIO4(x) { x = clamp(x, 0, 1); return x < 0.5 ? 8 * x * x * x * x : 1 - 8 * Math.pow(1 - x, 4); }
    function solidEl(el) { return el.tagName === 'CANVAS' || el.tagName === 'VIDEO'; }
    // A soft edge all round an element (f: percent of its box), for a picture shown smaller than the frame.
    function boxMask(el, f) {
        var g = 'rgba(0,0,0,0) 0%, rgba(0,0,0,0.5) ' + (f / 2) + '%, #000 ' + f + '%, #000 ' + (100 - f) + '%, rgba(0,0,0,0.5) ' + (100 - f / 2) + '%, rgba(0,0,0,0) 100%';
        var m = 'linear-gradient(to right, ' + g + '), linear-gradient(to bottom, ' + g + ')';
        el.style.webkitMaskImage = m;
        el.style.maskImage = m;
        el.style.maskMode = '';
        el.style.webkitMaskComposite = 'source-in';
        el.style.maskComposite = 'intersect';
        el.__fxbox = true;
    }
    // The deck's own accent colour (a surface changes them), for the solid shapes.
    function deckColor(name, fallback) {
        var v = '';
        try { v = getComputedStyle(document.body).getPropertyValue(name).trim(); } catch (e) { v = ''; }
        return v || fallback;
    }
    // Zoom blur: a layer over the pictures that blurs what is under it, more the further from the
    // anchor (clear in the middle, soft at the rim), so a picture rushing at the camera smears
    // outward and stays readable where the eye is. One element, set each frame; off when a is 0.
    var zbEl = null;
    function zoomBlur(a, x, y) {
        if (!zbEl) {
            if (!(a > 0.3)) return;
            var stage = document.getElementById('stage');
            if (!stage) return;
            zbEl = document.createElement('div');
            zbEl.id = 'fx-zb';
            zbEl.style.cssText = 'position:absolute;left:0;top:0;width:' + W + 'px;height:' + H + 'px;z-index:939;pointer-events:none;display:none';
            stage.appendChild(zbEl);
        }
        if (!(a > 0.3)) { if (zbEl.style.display !== 'none') zbEl.style.display = 'none'; return; }
        var f = 'blur(' + a.toFixed(1) + 'px)';
        var m = 'radial-gradient(ellipse 80% 80% at ' + (x / W * 100).toFixed(2) + '% ' + (y / H * 100).toFixed(2)
            + '%, rgba(0,0,0,0) 8%, rgba(0,0,0,0.35) 30%, rgba(0,0,0,0.8) 58%, #000 88%)';
        zbEl.style.display = '';
        zbEl.style.webkitBackdropFilter = f;
        zbEl.style.backdropFilter = f;
        zbEl.style.webkitMaskImage = m;
        zbEl.style.maskImage = m;
    }
    // Fine streaks of light along the rays from (cx, cy): the speed of a move at the camera.
    function rayStreaks(ctx, sn, cx, cy, count, inner, len, alpha, width, run) {
        if (alpha < 0.01) return;
        var k = scaleOf(ctx), ta = streakTile('rsw', [255, 255, 255], [255, 232, 196]), tb = streakTile('rsc', [255, 255, 255], [176, 206, 255]);
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (var i = 0; i < count; i++) {
            var a = ih(sn, i, 351) * TAU, r0 = inner + ih(sn, i, 352) * 520 + run * (0.4 + ih(sn, i, 357));
            var l = len * (0.3 + ih(sn, i, 353)), ca = Math.cos(a), sa = Math.sin(a);
            streak(ctx, k, ih(sn, i, 354) > 0.6 ? tb : ta, cx + ca * r0, cy + sa * r0, cx + ca * (r0 + l), cy + sa * (r0 + l),
                width * (0.5 + 1.6 * Math.pow(ih(sn, i, 356), 2)), alpha * (0.3 + 0.7 * ih(sn, i, 355)));
        }
        ctx.restore();
        ctx.setTransform(k, 0, 0, k, 0, 0);
        ctx.globalAlpha = 1;
    }

    // ---- Data tear wipe: a wipe from the left whose edge is torn into rows (each row's edge is
    // somewhere else on every frame, a few of them far out), with split colours along it.
    var TEAR_ROWS = { sn: null, rows: null };
    function tearRows(sn) {
        if (TEAR_ROWS.sn === sn) return TEAR_ROWS.rows;
        var out = [], y = 0, i = 0;
        while (y < H) {
            var h = 12 + Math.round(ih(sn, i, 301) * ih(sn, i, 302) * 120);
            if (y + h > H - 12) h = H - y;
            out.push([y, h]);
            y += h; i++;
        }
        TEAR_ROWS = { sn: sn, rows: out };
        return out;
    }
    function tearShape(sn, p, dur) {
        var N = Math.max(4, Math.round((dur || 0.26) * 30)), step = Math.min(N - 1, Math.floor(p * N));
        var x0 = -140 + (W + 280) * p, env = Math.pow(bell(p), 0.5);
        var rows = tearRows(sn), parts = [], edges = [];
        for (var i = 0; i < rows.length; i++) {
            var big = ih(sn, i * 7 + step, 303) > 0.74;
            var off = (ih(sn, i * 7 + step, 304) - 0.5) * 2 * (big ? 330 : 80) * env;
            var x = clamp(Math.round(x0 + off), 0, W), y = rows[i][0], h = rows[i][1];
            edges.push([y, h, x, big]);
            if (x > 0) parts.push('M0 ' + y + 'H' + x + 'V' + (y + h) + 'H0Z');
        }
        return { d: parts.join(''), edges: edges, step: step, N: N, env: env, cov: clamp(x0 / W, 0, 1) };
    }
    function drawTear(ctx, fx, g) {
        var ts = g.tear, amp = fx.amp || 1, sn = g.sn, a = amp * (0.35 + 0.65 * ts.env);
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (var i = 0; i < ts.edges.length; i++) {
            var e = ts.edges[i], y = e[0], h = e[1], x = e[2];
            if (x <= 0 || x >= W) continue;
            var w = 8 + 30 * ih(sn, i, 311 + ts.step);
            ctx.fillStyle = 'rgba(255,36,72,' + (0.6 * a).toFixed(3) + ')';
            ctx.fillRect(x - w, y, w, h);
            ctx.fillStyle = 'rgba(40,226,255,' + (0.6 * a).toFixed(3) + ')';
            ctx.fillRect(x, y, w * 0.8, h);
            ctx.fillStyle = 'rgba(255,255,255,' + (0.9 * a).toFixed(3) + ')';
            ctx.fillRect(x - 1.5, y, 3, h);
            if (e[3]) staticBand(ctx, x, y, 90 + 260 * ih(sn, i, 312 + ts.step), h, 0.5 * a, ts.step + i);     // a block of noise ahead of a far tear
        }
        // a few thin lines of light right across, somewhere else each frame
        for (var j = 0; j < 5; j++) {
            if (ih(sn, j, 320 + ts.step) > 0.6) continue;
            ctx.fillStyle = 'rgba(255,255,255,' + (0.22 * a).toFixed(3) + ')';
            ctx.fillRect(0, Math.floor(ih(sn, j, 321 + ts.step) * H), W, 1 + Math.floor(ih(sn, j, 322 + ts.step) * 3));
        }
        ctx.restore();
        drawScanlines(ctx, 0.12 * ts.env * amp, ts.step);
    }

    // ---- Glitch cut: three or four frames. The cut is at the middle; each frame has its own tear.
    function glitchCutMove(sn, p, amp) {
        var step = Math.min(3, Math.floor(p * 4)), after = p >= 0.5;
        var k = (step === 0 ? 0.55 : step === 1 ? 1 : step === 2 ? 0.8 : 0.28) * amp;
        var side = ih(sn, step, 331) > 0.5 ? 1 : -1;
        return { step: step, after: after, k: k, tear: (70 + 120 * ih(sn, step, 332)) * k, jx: side * (20 + 70 * ih(sn, step, 333)) * (step === 3 ? 0 : k),
                 jy: (ih(sn, step, 334) - 0.5) * 50 * (step === 3 ? 0 : k), split: side * (8 + 16 * ih(sn, step, 335)) * k,
                 lit: 1 + 0.22 * k * (step === 2 ? 1 : 0.4) };
    }
    function drawGlitchCut(ctx, fx, g) {
        var p = fx.p, amp = fx.amp || 1, sn = g.sn, m = glitchCutMove(sn, p, amp), i;
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        // line tears: bright bars of the signal, wide and thin
        for (i = 0; i < 9; i++) {
            var y = Math.floor(ih(sn, i, 340 + m.step) * H), h = 2 + Math.floor(Math.pow(ih(sn, i, 341 + m.step), 3) * 46);
            var x = ih(sn, i, 342 + m.step) * W * 0.7, w = W * (0.2 + 0.8 * ih(sn, i, 343 + m.step));
            var tint = i % 3 === 0 ? '255,40,80' : i % 3 === 1 ? '40,226,255' : '255,255,255';
            ctx.fillStyle = 'rgba(' + tint + ',' + ((0.16 + 0.3 * ih(sn, i, 344 + m.step)) * m.k).toFixed(3) + ')';
            ctx.fillRect(x, y, w, h);
        }
        // pixel sort: runs of light dragged down from a row, each column its own length
        for (i = 0; i < 3; i++) {
            var sx = ih(sn, i, 345 + m.step) * (W - 500), sy = ih(sn, i, 346 + m.step) * (H - 380), sw = 180 + 320 * ih(sn, i, 347 + m.step);
            for (var c = 0; c < sw; c += 6) {
                var len = 30 + 300 * Math.pow(ih(sn, Math.floor(sx + c), 348 + m.step), 2);
                var gr = ctx.createLinearGradient(0, sy, 0, sy + len);
                gr.addColorStop(0, 'rgba(255,255,255,' + (0.28 * m.k).toFixed(3) + ')');
                gr.addColorStop(1, 'rgba(120,200,255,0)');
                ctx.fillStyle = gr;
                ctx.fillRect(sx + c, sy, 6, len);
            }
        }
        ctx.restore();
        staticBand(ctx, 0, Math.floor(ih(sn, 9, 349 + m.step) * (H - 120)), W, 20 + 90 * ih(sn, 8, 349 + m.step), 0.3 * m.k, m.step);
        drawScanlines(ctx, 0.14 * m.k, m.step);
    }

    // ---- Title fly-through push.
    function titleMove(p, amp) {
        var e = easeIn(p / 0.88, 1.8), u = easeOut((p - 0.48) / 0.52, 3);
        var late = Math.pow(1 - clamp((p - 0.66) / 0.34, 0, 1), 2);
        return { e: e, u: u, so: Math.pow(5.6, e), outShown: 1 - smooth((p - 0.68) / 0.24), inShown: smooth((p - 0.5) / 0.3),
                 bo: 14 * e * amp, bi: 9 * (1 - u) * amp, zb: 26 * amp * Math.min(Math.sqrt(e) * 1.3, late) };
    }

    // ---- Chevron wipe: an oversized solid chevron crosses the frame (its point leads), a thin
    // stripe of the second accent ahead of it and one behind. `x` is where its middle line's point is.
    var CHEV = { slant: 330, band: 430, thin: 34, gap: 66 };
    function chevronX(p) {
        var u = clamp(p / 0.97, 0, 1), from = -CHEV.band / 2 - CHEV.gap - CHEV.thin - 30, to = W + CHEV.slant + CHEV.band / 2 + CHEV.gap + CHEV.thin + 30;
        return from + (to - from) * (0.45 * u + 0.55 * easeOut(u, 2.2));
    }
    function drawChevron(ctx, fx, g) {
        var left = g.left, x = left ? W - g.x : g.x, s = left ? -CHEV.slant : CHEV.slant, dir = left ? -1 : 1;
        var band = function (off, w, color) {             // a chevron stripe `w` thick, its middle `off` ahead of the line
            var a = x + dir * (off - w / 2), b = x + dir * (off + w / 2);
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.moveTo(a - s, -8); ctx.lineTo(b - s, -8); ctx.lineTo(b, H / 2); ctx.lineTo(b - s, H + 8);
            ctx.lineTo(a - s, H + 8); ctx.lineTo(a, H / 2);
            ctx.closePath(); ctx.fill();
        };
        var main = left ? deckColor('--blue', '#4c8dff') : deckColor('--gold', '#f5b83d');
        var second = left ? deckColor('--gold', '#f5b83d') : deckColor('--blue', '#4c8dff');
        band(0, CHEV.band, main);
        band(CHEV.band / 2 + CHEV.gap + CHEV.thin / 2, CHEV.thin, second);
        band(-(CHEV.band / 2 + CHEV.gap + CHEV.thin / 2), CHEV.thin, second);
    }

    // ---- Dual-colour iris: a solid circle in the first accent grows from the centre, a second
    // in the other accent a few frames behind it, and the new picture opens inside that.
    var IRIS = { R: 1160 };
    function irisMove(p) {
        return { r1: IRIS.R * easeOut(p / 0.5, 2.6), r2: IRIS.R * easeOut((p - 0.1) / 0.56, 2.6), r3: IRIS.R * easeOut((p - 0.24) / 0.73, 2.2) };
    }
    function roundD(x, y, r) {          // a true circle as a path (two arcs)
        var a = (x - r).toFixed(1), b = (x + r).toFixed(1), q = r.toFixed(1), yy = y.toFixed(1);
        return 'M' + a + ' ' + yy + 'A' + q + ' ' + q + ' 0 1 0 ' + b + ' ' + yy + 'A' + q + ' ' + q + ' 0 1 0 ' + a + ' ' + yy + 'Z';
    }
    function drawIris(ctx, fx, g) {
        var m = g.iris, cx = W / 2, cy = H / 2;
        if (m.r1 > 0.5) { ctx.fillStyle = deckColor('--gold', '#f5b83d'); ctx.beginPath(); ctx.arc(cx, cy, m.r1, 0, TAU); ctx.fill(); }
        if (m.r2 > 0.5) { ctx.fillStyle = deckColor('--blue', '#4c8dff'); ctx.beginPath(); ctx.arc(cx, cy, m.r2, 0, TAU); ctx.fill(); }
        if (m.r3 > 1.5) {
            ctx.save();
            ctx.globalCompositeOperation = 'destination-out';
            ctx.fillStyle = '#000';
            ctx.beginPath(); ctx.arc(cx, cy, m.r3 - 2, 0, TAU); ctx.fill();
            ctx.restore();
        }
    }

    // ---- Burn flash: warm light pours across and whites out for one frame at the middle (the cut).
    function flashEnv(p) { return gauss(p - 0.5, 0.2) * smooth(p / 0.1) * (1 - smooth((p - 0.88) / 0.1)); }
    function drawFlash(main, soft, fx) {
        var p = fx.p, amp = fx.amp || 1, f = flashEnv(p) * amp, ctx = soft || main;
        if (f < 0.01) return;
        var lead = Math.pow(f, 0.6);
        softSpot(ctx, -300 + 1500 * p, 240 + 120 * Math.sin(p * 3.1), 1100, 1100, 0, [255, 104, 36], 0.9 * lead);
        softSpot(ctx, 2200 - 1300 * p, 900, 980, 980, 0, [255, 62, 40], 0.7 * lead);
        softSpot(ctx, 300 + 1300 * p, 560, 900, 620, -0.3, [255, 196, 96], 0.85 * lead);
        // the burn itself: the whole frame goes to warm white at the peak
        ctx.fillStyle = 'rgba(255,226,180,' + (0.92 * Math.pow(f, 1.6)).toFixed(3) + ')';
        ctx.fillRect(0, 0, W, H);
        softSpot(ctx, 960 + 500 * (p - 0.5), 540, 1500, 1100, 0, [255, 252, 240], 0.95 * Math.pow(f, 2.2));
    }

    // ---- Radial blur match cut.
    var RAD = { cut: 0.36 };
    function radialMove(p, amp) {
        var a = clamp(p / RAD.cut, 0, 1), u = clamp((p - RAD.cut) / (1 - RAD.cut), 0, 1), before = p < RAD.cut;
        return { before: before, so: 1 + 0.12 * a * a * amp, si: 1 + 0.2 * Math.pow(1 - u, 3) * amp,
                 zb: (before ? 30 * a * a : 40 * Math.pow(1 - u, 2)) * amp,
                 lit: 1 + (before ? 0.25 * a * a : 0.45 * Math.pow(1 - u, 2.5)) * amp };
    }
    function drawRadial(ctx, soft, fx, g) {
        var m = radialMove(fx.p, fx.amp || 1), k = m.zb / 40;
        rayStreaks(ctx, g.sn, W / 2, H / 2, 120, 150, 620 * k, 0.5 * k, 2.2, 900 * fx.p);
        if (soft && k > 0.02) softSpot(soft, W / 2, H / 2, 900, 640, 0, [255, 246, 228], 0.32 * k);
    }

    // ---- Infinite zoom push-through.
    var PUNCH = { zoom: 16 };
    function punchMove(p, amp) {
        var e = easeIn(p / 0.82, 2.2), u = easeOut((p - 0.6) / 0.4, 3);
        var late = Math.pow(1 - clamp((p - 0.64) / 0.36, 0, 1), 2);
        return { e: e, u: u, so: Math.pow(PUNCH.zoom, e), outShown: 1 - smooth((p - 0.64) / 0.2), inShown: smooth((p - 0.6) / 0.22),
                 si: 1 + 0.14 * (1 - u), bi: 8 * (1 - u) * amp, lit: 1 + 0.14 * e * amp,
                 zb: 30 * amp * Math.min(Math.sqrt(e) * 1.2, late) };
    }
    // Where the push goes: the middle of the largest panel, card or picture of the slide that is
    // between a twenty-fifth and three fifths of the frame, from the layout alone (offsets, not
    // what an animation has done to it this frame), in the element's own pixels. Else its centre.
    function zoomAnchor(el) {
        if (el.__fxza) return el.__fxza;
        var w = el.offsetWidth || W, h = el.offsetHeight || H, best = null, bestA = 0;
        var list = el.querySelectorAll ? el.querySelectorAll('.photo-spot, .pic-spot, .mockup, .skeleton, .card, .panel, .cut, .tile, .chatui, .quote-split, img, video, canvas, [class*="card"], [class*="panel"]') : [];
        for (var i = 0; i < list.length && i < 80; i++) {
            var n = list[i], x = 0, y = 0, q = n, ok = true;
            if (!(n.offsetWidth > 0) || !(n.offsetHeight > 0)) continue;
            while (q && q !== el) { x += q.offsetLeft || 0; y += q.offsetTop || 0; q = q.offsetParent; if (q && !el.contains(q)) { ok = false; break; } }
            if (!ok || q !== el) continue;
            var area = n.offsetWidth * n.offsetHeight / (w * h);
            if (area < 0.04 || area > 0.6 || x < -2 || y < -2 || x + n.offsetWidth > w + 2 || y + n.offsetHeight > h + 2) continue;
            if (area > bestA) { bestA = area; best = [x + n.offsetWidth / 2, y + n.offsetHeight / 2]; }
        }
        el.__fxza = best || [w / 2, h / 2];
        return el.__fxza;
    }
    function punchAnchor(fx) {          // the anchor in frame pixels, for the blur layer and the streaks
        var el = fx.out && fx.out.el;
        if (!el) return [W / 2, H / 2];
        var a = zoomAnchor(el), w = el.offsetWidth || W, h = el.offsetHeight || H;
        return [a[0] / w * W, a[1] / h * H];
    }
    function drawPunch(ctx, soft, fx, g) {
        var m = punchMove(fx.p, fx.amp || 1), k = m.zb / 30, a = punchAnchor(fx);
        rayStreaks(ctx, g.sn, a[0], a[1], 130, 160, 700 * k, 0.42 * k, 2.2, 1500 * m.e);
        if (soft && k > 0.02) softSpot(soft, a[0], a[1], 760, 560, 0, [255, 244, 224], 0.3 * k * (0.4 + 0.6 * smooth((fx.p - 0.4) / 0.3)));
    }
    // How much zoom blur this frame, and about where.
    function zoomBlurOf(fx) {
        var p = fx.p, amp = fx.amp || 1;
        if (fx.style === 'radial') return [radialMove(p, amp).zb, W / 2, H / 2];
        if (fx.style === 'titlepush') return [titleMove(p, amp).zb, W / 2, H / 2];
        if (fx.style === 'punch') { var a = punchAnchor(fx); return [punchMove(p, amp).zb, a[0], a[1]]; }
        return [0, W / 2, H / 2];
    }

    function roleOf(el, media, t, strict) {
        var fx = window.XVFx.current;
        if (!fx || !media) return '';
        var t0 = +media.t0, t1 = +media.t1;
        if (Math.abs(t0 - fx.inn.t0) < 0.06 && t < t1) return 'inn';
        if (Math.abs(t1 - fx.inn.t0) < 0.06 && t >= t1 - 0.02) return 'out';
        if (!strict && t >= t1) return 'out';
        return '';
    }

    var BLEND = { whipy: 'screen', flash: 'screen', radial: 'screen', punch: 'screen', titlepush: 'screen', whip: 'screen', lightleak: 'screen', shatter: 'screen', warp: 'screen', zoom: 'screen', lightspeed: 'screen', cube: 'screen', slam: 'screen' };
    var SOFT = { flash: 1, radial: 1, punch: 1, lightleak: 1, shatter: 1, warp: 1, burn: 1, zoom: 1, lightspeed: 1, slam: 1 };
    // Overlay resolution. Ink, burn and glitch marks are organic or noisy, so
    // half resolution looks the same at a quarter of the drawing cost.
    var RES = { paint: 0.5 };
    var OWN_LIGHT = { zoom: 1, lightspeed: 1 };
    // (2026-12-20) These cover or light their own swap: a chapter's flash and ring are not drawn over them.
    var OWN_SWAP = { whipy: 1, tear: 1, glitchcut: 1, flythrough: 1, titlepush: 1, chevron: 1, chevronl: 1, iris: 1,
                     softcut: 1, flash: 1, radial: 1, vanish: 1, punch: 1, dissolve: 1 };
    // These styles light their own swap: the thin flare line across the frame is left out.
    var NO_FLARE = { xmas: 1, lens: 1, shutter: 1, whip: 1, lightspeed: 1, slam: 1, zoom: 1, pixel: 1, glitch: 1, burn: 1, split: 1 };

    window.XVFx = {
        current: null,
        prepare: function (slides) {
            var known = { glitch: 1, paint: 1, warp: 1, pixel: 1, lightleak: 1, burn: 1, shatter: 1,
                          cube: 1, curl: 1, zoom: 1, liquid: 1, lightspeed: 1, split: 1, slam: 1,
                          lens: 1, shutter: 1, whip: 1, xmas: 1,
                          whipy: 1, tear: 1, glitchcut: 1, flythrough: 1, titlepush: 1, chevron: 1, chevronl: 1, iris: 1,
                          softcut: 1, flash: 1, radial: 1, vanish: 1, punch: 1, dissolve: 1 };
            // In a 3D look, into or out of a built 3D scene the camera flight is the
            // transition, unless the user picked one for that change (data-fx-why manual).
            var film = (window.__EXPLAINER || {}).film || {}, in3d = {}, keep = {};
            if (film.mode === 'stage') (film.scenes || []).forEach(function (sc) { in3d[sc.id] = 1; });
            // (between a 3D scene and a video that fills the frame there is no flight: that change keeps its
            // automatic effect; the page names those slides in fx_keep)
            ((window.__EXPLAINER || {}).fx_keep || []).forEach(function (id) { keep[id] = 1; });
            slides.forEach(function (s, i) {
                var name = (s.el.dataset.fx || '').toLowerCase();
                // The slide before only counts when this one starts as it ends: the
                // intro video (it has no section) can sit between them.
                var prev = i > 0 ? slides[i - 1] : null;
                var touching = !!(prev && prev.el && Math.abs((+prev.el.dataset.t1 || 0) - (+s.el.dataset.t0 || 0)) < 0.08);
                var near = in3d[s.el.id] || (touching && in3d[prev.el.id]);
                // A chapter's effect (data-fx-chapter) plays there too: it marks a new step.
                var chapter = s.el.dataset.fxChapter === '1';
                if (near && s.el.dataset.fxWhy !== 'manual' && !chapter && !keep[s.el.id]) name = '';
                s.fx = known[name] ? name : '';
                s.fxChapter = !!s.fx && chapter;
                s.fxDur = s.fx ? Math.max(0.1, +s.el.dataset.fxDur || 0.5) : 0;      // (a glitch cut is four frames)
                s.fxAmp = s.fx ? clamp(+s.el.dataset.fxAmp || 1, 0.15, 1) : 0;
            });
            ensureSvg();
            fxCanvas();
        },
        tail: function (slide, slides, tr) {
            var n = slides[slide.i + 1];
            if (n && n.fx) return n.fxDur;
            if (!n || n.trans === 'cut') return 0;
            return tr;
        },
        active: function (slides, t) {
            for (var i = 0; i < slides.length; i++) {
                var s = slides[i];
                if (!s.fx || (i === 0 && s.fx !== 'slam')) continue;   // only the opening's slam starts from the dark
                if (t >= s.t0 && t < s.t0 + s.fxDur - 1e-4) {
                    return { inn: s, out: i ? slides[i - 1] : null, p: (t - s.t0) / s.fxDur, style: s.fx, amp: s.fxAmp || 1,
                        dur: s.fxDur, seed: s.el.id || ('fx' + i), chapter: !!s.fxChapter };
                }
            }
            return null;
        },
        paint: paint,
        clear: function (slide) { clearEl(slide && slide.el); },
        clipExtra: function (clip, slides) {
            var t1 = +clip.t1;
            for (var i = 0; i < slides.length; i++) {
                var s = slides[i];
                if (s.fx && Math.abs(s.t0 - t1) < 0.05) return s.fxDur;
            }
            return 0;
        },
        clearMedia: clearEl,
        styleMedia: function (el, media, t, strict) {
            var fx = window.XVFx.current;
            var role = roleOf(el, media, t, strict);
            if (!fx || !role) { clearEl(el); return; }
            var fake = role === 'inn' ? fx.inn : fx.out;
            if (!fake) { clearEl(el); return; }
            var saved = fake.el;
            fake.el = el;
            paint(fake, fx);
            fake.el = saved;
        },
        overlay: function (fx) {
            var live = !!fx && fx.p <= 0.985;
            var ctx = overlayCtx(live ? BLEND[fx.style] : '', live, live ? RES[fx.style] || 1 : 1);
            var soft = softCtx(live ? BLEND[fx.style] : '', live && !!SOFT[fx.style]);
            var zb = live ? zoomBlurOf(fx) : [0, 0, 0];
            zoomBlur(zb[0], zb[1], zb[2]);
            if (!ctx || !live) return;
            if (!fx.seed) fx.seed = (fx.inn && fx.inn.el && fx.inn.el.id) || 'fx';
            var g = geometry(fx);
            if (SOFT[fx.style] && !soft) soft = ctx;     // no stage yet: draw it all on one canvas
            ctx.save();
            if (soft && soft !== ctx) soft.save();
            if (fx.style === 'glitch') drawGlitch(ctx, fx, g);
            else if (fx.style === 'paint') drawInk(ctx, fx, g);
            else if (fx.style === 'burn') drawBurn(ctx, soft, fx, g);
            else if (fx.style === 'pixel') drawPixel(ctx, fx, g);
            else if (fx.style === 'lightleak') drawLeak(ctx, soft, fx);
            else if (fx.style === 'shatter') drawStrobe(ctx, soft, fx, g);
            else if (fx.style === 'warp') drawWarp(ctx, soft, fx);
            else if (fx.style === 'cube') drawCube(ctx, fx);
            else if (fx.style === 'curl') drawCurl(ctx, fx, g);
            else if (fx.style === 'zoom') drawZoom(ctx, soft, fx, g);
            else if (fx.style === 'lightspeed') drawLightspeed(ctx, soft, fx, g);
            else if (fx.style === 'liquid') drawLiquid(ctx, fx, g);
            else if (fx.style === 'split') drawSplit(ctx, fx, g);
            else if (fx.style === 'slam') drawSlam(ctx, soft, fx, g);
            else if (fx.style === 'lens') drawLens(ctx, fx, g);
            else if (fx.style === 'shutter') drawShutter(ctx, fx, g);
            else if (fx.style === 'whip') drawWhip(ctx, fx, g);
            else if (fx.style === 'xmas') drawXmas(ctx, fx, g);
            else if (fx.style === 'whipy') drawWhip(ctx, fx, g);
            else if (fx.style === 'tear') drawTear(ctx, fx, g);
            else if (fx.style === 'glitchcut') drawGlitchCut(ctx, fx, g);
            else if (fx.style === 'chevron' || fx.style === 'chevronl') drawChevron(ctx, fx, g);
            else if (fx.style === 'iris') drawIris(ctx, fx, g);
            else if (fx.style === 'flash') drawFlash(ctx, soft, fx);
            else if (fx.style === 'radial') drawRadial(ctx, soft, fx, g);
            else if (fx.style === 'punch') drawPunch(ctx, soft, fx, g);
            if (fx.style === 'pixel') extraPixel(ctx, fx, g);
            else if (fx.style === 'glitch') extraGlitch(ctx, fx, g);
            else if (fx.style === 'paint') extraInk(ctx, fx, g);
            else if (fx.style === 'lightleak') extraLeak(ctx, soft, fx, g);
            else if (fx.style === 'warp') extraWarp(ctx, soft, fx, g);
            else if (fx.style === 'burn') extraBurn(ctx, soft, fx, g);
            else if (fx.style === 'shatter') extraStrobe(ctx, soft, fx, g);
            if (!NO_PUNCH[fx.style] && !NO_FLARE[fx.style]) swapFlare(soft || ctx, fx, g.sn);
            if (fx.chapter) chapterPunch(soft || ctx, fx);
            if (soft && soft !== ctx) soft.restore();
            ctx.restore();
        }
    };
})();
