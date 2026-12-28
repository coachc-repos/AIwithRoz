/* Explainer video runtime. Every frame is a pure function of time t, so the
   live preview (driven by the dialog's audio over postMessage) and the
   renderer (headless Chrome calling __seek(t) per frame) show the same thing.
   Slides, cues and camera keys carry times the server resolved from the
   narration (data-t0/t1, data-t, data-tout, data-camt). Slides with
   data-host leave the presenter's area see-through: the renderer puts the
   footage under the frame, the preview plays a small copy of it there.
   An assigned clip (a YouTube cut or your own video) plays framed in the
   right or left half while its slide plays, shrunk to the same size, in
   the other half; a tall half uses that same column but much taller, and
   the slide still plays in the other half. Or the clip covers the slide
   (full screen); or it plays on the screen of a drawn computer or laptop
   in the corner (the slide stays full size; the layout check flags
   anything under the device). Zoom (above 1) scales into the picture
   inside that spot; the spot box does not change. A shorter clip
   holds its last frame until the slide ends (it does not loop). A longer
   clip stops when the slide ends. */
(function () {
    'use strict';
    var CFG = window.__EXPLAINER || {};
    var MODE = CFG.mode || 'preview';
    var DUR = +CFG.duration || 1;
    var SECTIONS = CFG.sections || [];
    var HOST = CFG.host || { on: false };
    var CLIPS = CFG.clips || [];
    // Framed clip places: {left, right, left-tall, right-tall, left-small, right-small,
    // center-large, center-medium, the corners, radius, ring,
    // slide: {place: the slide's pane, or null: the slide is hidden}}.
    var PANES = CFG.clip_panes || null;
    function paneOf(place) { return PANES && Array.isArray(PANES[place]) ? PANES[place] : null; }
    function slidePaneOf(place) { return PANES && PANES.slide ? PANES.slide[place] || null : null; }
    // A clip's pane: its own (a spot fits the clip's shape) or its older place's.
    function clipPane(c) { return c ? (Array.isArray(c.pane) ? c.pane : paneOf(c.place)) : null; }
    // Its corners: the pane's own (none for a half, which runs to the frame's edges).
    function clipRadius(c) { return c && c.radius != null && isFinite(+c.radius) ? +c.radius : (PANES ? PANES.radius : 18); }
    // Spots (user 2026-11-30): where each slide's parts sit. slides: {id: [x, y, w, h] the
    // slide is shrunk into, or "full"}; pictures: [{slide, spot, box}]; hud: {id: ["left"...]}.
    var SPOTS = CFG.spots || {};
    var SLIDE_SPOT = SPOTS.slides || {};
    // A slide TALL in a half (user, 2026-12-05: "make the right half tall for the slide or 2D scene"): it is not
    // shrunk; the half shows the slide's own side at full size (coverMeasure finds where its content is).
    var SLIDE_COVER = SPOTS.cover || {};
    var HUD_HIDE = SPOTS.hud || {};
    var SPOT_PIC = {};
    (SPOTS.pictures || []).forEach(function (p) { SPOT_PIC[p.slide] = p; });
    var CDEV = CFG.clip_devices || {};    // a clip on a computer or laptop: {x, y, w, h, sx, sy, sw, sh, sr, uri}
    function deviceOf(c) { return c && CDEV[c.place] ? CDEV[c.place] : null; }
    var CLIP_BY_SLIDE = {};
    CLIPS.forEach(function (c) { if (c.slide) CLIP_BY_SLIDE[c.slide] = c; });
    // The clip framed on slide `id` (null: none, full screen or on a device).
    function splitOf(id) {
        var c = CLIP_BY_SLIDE[id];
        return c && clipPane(c) ? c : null;
    }
    // Where a slide plays shrunk (its own spot, or beside its clip), or null when it fills the frame.
    // (scene3d.js asks: behind a slide in a pane the 3D world shows, not the flat stage.)
    window.__xvSlidePane = function (id) {
        var my = SLIDE_SPOT[id];
        if (Array.isArray(my)) return my;
        if (my) return null;
        var sp = splitOf(id);
        return sp && sp.place !== 'mockup' && sp.place !== 'tile' ? slidePaneOf(sp.place) : null;
    };
    var LAYOUTS = HOST.layouts || {};
    // On top of everything: the corner window, and a presenter in a small or tall spot.
    var HOST_TOP = {}, HOST_FOCUS = {}, HOST_FLOAT = {};
    (HOST.top || ['pip']).forEach(function (n) { HOST_TOP[n] = 1; if (n !== 'pip') HOST_FLOAT[n] = 1; });
    (HOST.focus_layouts || ['left', 'right']).forEach(function (n) { HOST_FOCUS[n] = 1; });
    var SECS = HOST.sections || [];      // presenter sections the user placed: {t0, t1, layout}
    var SFADE = +HOST.fade || 0.3;
    var PUNCH = (HOST.punch && HOST.punch.at) || [], PUNCH_Z = +(HOST.punch || {}).zoom || 1.14, PUNCH_R = +(HOST.punch || {}).ramp || 0.12,
        PUNCH_F = (HOST.punch || {}).focus || [0.5, 0.36];
    var TR = 0.4;          // slide transition (fade)
    // Layered slide changes (2026-11-25): an ordinary change moves the slide's
    // pieces one after another, in depth and with a little motion blur.
    var MOVES = CFG.moves !== false;
    var TR_IN = 0.85, TR_OUT = 0.5, STG = 0.075;
    var CAM = 1.6;         // camera move
    var DEF = { slap: 0.5, chalk: 0.34, rise: 0.6, words: 0.5, left: 0.6, right: 0.6, up: 0.6, down: 0.6, pop: 0.55, stamp: 0.35,
                fade: 0.5, wipe: 0.8, 'wipe-up': 0.8, draw: 1.2, count: 1.2, zoom: 0, ring: 0.9, type: 0,
                press: 0.32, glide: 0.7, shift: 0.8 };
    // A prompt typed into a chat window (data-anim="type", user 2026-11-28): letters
    // in order at TYPE_CPS, ending before the slide does; a cursor while typing.
    var TYPE_CPS = 22;
    var SHAPES = 'path,line,polyline,polygon,rect,circle,ellipse';

    var stage = document.getElementById('stage');
    var canvas = document.getElementById('bg');
    var ctx = canvas.getContext('2d');
    var hudL = document.getElementById('hud-left');
    var hudR = document.getElementById('hud-right');
    var hud = document.getElementById('hud');
    var bar = document.getElementById('progress');

    // YouTube clip for the slide on screen. Preview only: the renderer lays
    // the same file on with ffmpeg and holds the last frame the same way.
    var clipMask = null;    // the spot box. Overflow hidden, so a zoom stays inside it.
    var clipVid = null;
    var clipId = '';
    var clipLocal = 0;
    var clipPlaying = false;
    var userMuted = false;   // the dialog's mute button: the clip's own sound stays off too
    if (MODE === 'preview' && CLIPS.length) {
        clipMask = document.createElement('div');
        clipMask.style.cssText = 'position:absolute; left:0; top:0; width:1920px; height:1080px; overflow:hidden; z-index:800; visibility:hidden; pointer-events:none; background:#000;';
        clipVid = document.createElement('video');
        clipVid.playsInline = true;
        clipVid.preload = 'auto';
        clipVid.muted = true;
        clipVid.setAttribute('playsinline', '');
        clipVid.style.cssText = 'position:absolute; left:0; top:0; width:100%; height:100%; object-fit:contain; background:#000; pointer-events:none;';
        clipVid.onloadedmetadata = applyClip;
        clipVid.onloadeddata = applyClip;
        clipVid.oncanplay = applyClip;
        clipMask.appendChild(clipVid);
        stage.appendChild(clipMask);
    }
    // Scale the contained picture around its focus point. The mask is the spot,
    // so the box on the slide does not change. Zoom 1 (or missing) is a no-op.
    function applyClipZoom(c, bw, bh) {
        if (!clipVid) return;
        var vs = clipVid.style;
        // A tall or half spot, a demo window's screen: the picture covers the pane. The page
        // gives where the whole scaled picture sits from the pane's corner (clip_view in
        // explainer_video.py, the same numbers the render crops by) and the colour behind it.
        var F = c && c.fill && Array.isArray(c.fit) && c.fit.length === 4 ? c.fit : null;
        if (F) {
            vs.left = F[0] + 'px'; vs.top = F[1] + 'px'; vs.width = F[2] + 'px'; vs.height = F[3] + 'px';
            vs.objectFit = 'fill';
            vs.transform = '';
            vs.background = clipMask.style.background = c.bg || '#000';
            clipVid.__fill = true;
            return;
        }
        if (clipVid.__fill) {
            vs.left = '0'; vs.top = '0'; vs.width = '100%'; vs.height = '100%';
            vs.objectFit = 'contain';
            vs.background = clipMask.style.background = '#000';
            clipVid.__fill = false;
        }
        var z = c && +c.zoom;
        if (z > 0 && z < 0.999) {
            // Zoomed out: the whole picture, smaller, in the middle of its spot.
            clipVid.style.transformOrigin = '50% 50%';
            clipVid.style.transform = 'scale(' + z + ')';
            return;
        }
        if (!(z > 1) || !(bw > 0) || !(bh > 0)) {
            clipVid.style.transform = '';
            clipVid.style.transformOrigin = '50% 50%';
            return;
        }
        var sw = +c.w || bw, sh = +c.h || bh;
        if (!(sw > 1) || !(sh > 1)) { sw = bw; sh = bh; }
        var s = Math.min(bw / sw, bh / sh);
        var iw = sw * s, ih = sh * s;
        var fx = (c.focus && c.focus.length === 2 && isFinite(+c.focus[0])) ? +c.focus[0] : 0.5;
        var fy = (c.focus && c.focus.length === 2 && isFinite(+c.focus[1])) ? +c.focus[1] : 0.5;
        fx = fx < 0 ? 0 : fx > 1 ? 1 : fx;
        fy = fy < 0 ? 0 : fy > 1 ? 1 : fy;
        var ox = (bw - iw) / 2 + fx * iw, oy = (bh - ih) / 2 + fy * ih;
        clipVid.style.transformOrigin = ox.toFixed(2) + 'px ' + oy.toFixed(2) + 'px';
        clipVid.style.transform = 'scale(' + z + ')';
    }
    // 🔍 The zoom slider (user, 2026-12-08: "I need a more custom zoom (slider) for the very first video clip"):
    // the dialog sends a clip's new zoom (and focus) while the slider moves, and the clip takes it at once; the
    // page does not load again. A filled pane gets the same numbers as _clip_fill_layout in explainer_video.py
    // (the render crops by those). The fit the page came with at zoom 1 is kept: it may be a recorded web
    // page's zoom to its text, which only the server works out.
    CLIPS.forEach(function (c) {
        var f = c.focus || [];
        if (c.fill && Array.isArray(c.fit) && Math.abs((+c.zoom || 1) - 1) < 1e-6
            && Math.abs((+f[0] || 0.5) - 0.5) < 1e-6 && Math.abs((+f[1] || 0.5) - 0.5) < 1e-6) {
            c.fit0 = c.fit.slice();
            c.bg0 = c.bg;
        }
    });
    function fillFit(c, bw, bh, z, fx, fy) {
        bw = Math.max(2, Math.floor(bw / 2) * 2);
        bh = Math.max(2, Math.floor(bh / 2) * 2);
        var sw = Math.max(1, +c.w || 1920), sh = Math.max(1, +c.h || 1080);
        var k = Math.max(bw / sw, bh / sh) * z;
        var zw = Math.max(2, Math.floor(Math.round(sw * k) / 2) * 2), zh = Math.max(2, Math.floor(Math.round(sh * k) / 2) * 2);
        if (z >= 1) { zw = Math.max(zw, bw); zh = Math.max(zh, bh); }
        function edge(size, room, f) {
            if (size <= room) return Math.floor(Math.floor((room - size) / 2) / 2) * 2;
            return Math.floor(Math.round(Math.min(0, Math.max(room - size, room / 2 - f * size))) / 2) * 2;
        }
        var left = edge(zw, bw, fx), top = edge(zh, bh, fy);
        if (zw > bw) left = Math.max(left, bw - zw);
        if (zh > bh) top = Math.max(top, bh - zh);
        return [left, top, zw, zh];
    }
    // false: this picture needs the server (the page loads again once the change is saved).
    function setClipZoom(c, z, f) {
        if (!(z > 0)) return true;
        z = Math.round(Math.min(3.5, Math.max(0.5, z)) * 1000) / 1000;
        var fx = c.focus && c.focus.length === 2 ? +c.focus[0] : 0.5, fy = c.focus && c.focus.length === 2 ? +c.focus[1] : 0.5;
        if (f && f.length === 2 && isFinite(+f[0]) && isFinite(+f[1])) { fx = clamp(+f[0], 0, 1); fy = clamp(+f[1], 0, 1); }
        // (the same zoom and focus again, as the dialog sends them all when a page is ready: nothing to do)
        if (Math.abs((+c.zoom || 1) - z) < 1e-6 && c.focus && c.focus.length === 2
            && Math.abs(+c.focus[0] - fx) < 1e-6 && Math.abs(+c.focus[1] - fy) < 1e-6) return true;
        c.zoom = z;
        c.focus = [fx, fy];
        if (c.follow) return false;              // a recorded page's copy made for its spot: a new zoom is a new copy
        if (!c.fill) return true;                // contained (or on a device): applyClipZoom draws it from zoom and focus
        if (Math.abs(z - 1) < 1e-6 && Math.abs(fx - 0.5) < 1e-6 && Math.abs(fy - 0.5) < 1e-6) {
            if (c.fit0) { c.fit = c.fit0.slice(); c.bg = c.bg0; return true; }
        }
        var D = deviceOf(c), P = D ? [D.sx, D.sy, D.sw, D.sh] : clipPane(c);
        if (!P) return false;
        c.fit = fillFit(c, P[2], P[3], z, fx, fy);
        c.bg = '#000000';
        return !(Math.abs(z - 1) < 1e-6 && Math.abs(fx - 0.5) < 1e-6 && Math.abs(fy - 0.5) < 1e-6);
    }
    function applyClip() {
        if (!clipVid || !clipId) return;
        var dur = clipVid.duration;
        // A zero-length seekable range means the browser has not buffered a frame yet.
        var end = clipVid.seekable && clipVid.seekable.length ? clipVid.seekable.end(clipVid.seekable.length - 1) : 0;
        if (!dur || !isFinite(dur) || end < 0.05) return;
        var local = clipLocal;
        // A shorter clip holds its last frame. It does not loop.
        var hold = local >= dur - 0.05;
        var want = hold ? Math.max(0, Math.min(dur, end) - 0.04) : Math.min(local, Math.max(0, Math.min(dur, end) - 0.04));
        if (hold || !clipPlaying) {
            if (!clipVid.paused) clipVid.pause();
            if (Math.abs(clipVid.currentTime - want) > 0.05) clipVid.currentTime = want;
        } else if (clipVid.paused) {
            clipVid.currentTime = want;
            var pr = clipVid.play();
            if (pr && pr.catch) pr.catch(function () {});
        } else if (Math.abs(clipVid.currentTime - want) > 0.3) clipVid.currentTime = want;
    }
    function clipAt(t) {
        var best = null;
        for (var i = 0; i < CLIPS.length; i++) {
            var c = CLIPS[i];
            if (t >= +c.t0 && t < +c.t1) best = c;
        }
        return best;
    }
    function clipTail(t) {
        if (!window.XVFx) return null;
        var best = null;
        for (var i = 0; i < CLIPS.length; i++) {
            var c = CLIPS[i];
            if (c.place === 'tile') continue;           // (its last picture leaves in the frame: edit.js)
            var extra = XVFx.clipExtra(c, slides);
            if (extra > 0.02 && t >= +c.t1 && t < +c.t1 + extra) best = c;
        }
        return best;
    }
    // The clip's sound fades in and out, as in the render (CLIP_SOUND_FADE_IN / _OUT).
    var SFADE_CLIP = CFG.clip_sound_fade || [0.4, 0.7];
    // A video coming in rises into place out of a blur, fading in (CLIP_ENTER in
    // explainer_video.py, same curves as the render); a video slide goes back
    // into a blur and fades out in its last beat ("trail"). On a laptop or a
    // computer the screen stays put. {o: opacity, blur: px, dy: px below its place}.
    var ENTER = CFG.clip_enter || [0.7, 48, 18];
    function clipAnim(c, t) {
        // (✂️ a board's footage starts on the picture that is in its frame already: no entrance, no fade; edit.js)
        if (!c || c.place === 'tile') return { o: 1, blur: 0, dy: 0 };
        var quiet = c.place === 'mockup';
        var D = quiet ? 0.001 : (+ENTER[0] || 0.7), B = quiet ? 0 : (+ENTER[2] || 0);
        // (✂️ a board's footage cut-out is a print taped to the board: its picture comes up in its frame, in place)
        var rise = (quiet || deviceOf(c) || c.place === 'tile') ? 0 : (+ENTER[1] || 0);
        var p = clamp((t - (+c.t0)) / D, 0, 1), e = 1 - Math.pow(1 - p, 3);
        var o = p, sharp = e, tr = +c.trail || 0;
        if (tr > 0.02 && t > (+c.t1) - tr) {
            var q = clamp(((+c.t1) - t) / tr, 0, 1);
            o = Math.min(o, q);
            sharp = Math.min(sharp, 1 - Math.pow(1 - q, 3));
        }
        // A clip that ends before its slide does fades out over its last moments and is gone; it used to
        // stand on its last frame until the slide changed (user, 2026-12-06: "when it is done playing have
        // the clip fade out not just pause"). end_fade comes from clip_end_fade in explainer_video.py, which
        // gives the render the same number (0: the clip lasts to the cut, or it is a screen that keeps its picture).
        var ef = +c.end_fade || 0, secs = +c.seconds || 0;
        if (ef > 0.02 && secs > 0) o = Math.min(o, clamp((secs - (t - (+c.t0) - (+c.lead || 0))) / ef, 0, 1));
        return { o: o, blur: B * (1 - sharp), dy: rise * (1 - e) };
    }
    // On top of what a transition does to the clip this frame (XVFx sets or clears it each frame).
    function applyEnter(el, an) {
        var st = el.style;
        if (!window.XVFx) { st.filter = ''; st.opacity = ''; st.transform = ''; }
        if (an.blur > 0.05) st.filter = ((st.filter || '') + ' blur(' + an.blur.toFixed(2) + 'px)').trim();
        if (an.o < 0.999) st.opacity = ((st.opacity === '' ? 1 : +st.opacity) * an.o).toFixed(3);
        if (an.dy > 0.05) st.transform = ('translateY(' + an.dy.toFixed(2) + 'px) ' + (st.transform || '')).trim();
    }
    function soundFade(c, local) {
        var full = Math.max(0, (+c.t1) - (+c.t0) - (+c.lead || 0) - (+c.trail || 0)), secs = +c.seconds || full;
        var play = Math.min(full, secs);
        if (play <= 0.1) return 1;
        var fin = Math.min(+SFADE_CLIP[0] || 0, play / 3), fout = Math.min(+SFADE_CLIP[1] || 0, play / 3);
        var g = fin > 0 ? clamp(local / fin, 0, 1) : 1;
        if (fout > 0) g *= clamp((play - local) / fout, 0, 1);
        return clamp(g, 0, 1);
    }
    function placeClip(t, playing) {
        if (!clipVid || !clipMask) return null;
        var strict = clipAt(t);
        var c = strict || clipTail(t);
        if (!c) {
            clipMask.style.visibility = 'hidden';
            if (!clipVid.paused) clipVid.pause();
            clipId = '';
            if (window.XVFx) XVFx.clearMedia(clipMask);
            return null;
        }
        clipMask.style.visibility = '';
        var D = deviceOf(c);
        var P = D ? [D.sx, D.sy, D.sw, D.sh] : clipPane(c);
        var place = P ? c.place + ':' + P.join(',') : 'full';
        var bw = P ? P[2] : 1920, bh = P ? P[3] : 1080;
        if (clipMask.__place !== place) {
            clipMask.__place = place;
            var vs = clipMask.style;
            vs.left = (P ? P[0] : 0) + 'px'; vs.top = (P ? P[1] : 0) + 'px';
            vs.width = bw + 'px'; vs.height = bh + 'px';
            vs.borderRadius = D ? (D.sr || 0) + 'px' : P ? clipRadius(c) + 'px' : '';
        }
        applyClipZoom(c, bw, bh);
        // A video slide: its first frame while it comes in (the first beat), then it
        // plays; in the last beat it holds its last frame while it goes out.
        var lead = +c.lead || 0, trail = +c.trail || 0;
        clipLocal = Math.max(0, t - (+c.t0) - lead);
        // The overlap after the slide is picture only. Narration stays on the slide window.
        clipPlaying = !!playing && !!strict && t >= (+c.t0) + lead && t < (+c.t1) - trail;
        if (clipId !== c.id || clipVid.getAttribute('src') !== c.src) {
            clipId = c.id;
            if (clipVid.getAttribute('src') !== c.src) clipVid.src = c.src;
        }
        if (!strict || userMuted) clipVid.muted = true;
        else {
            clipVid.muted = c.audio === 'mute';
            clipVid.volume = (c.audio === 'mix' ? 0.2 : 1) * soundFade(c, clipLocal);
        }
        applyClip();
        if (window.XVFx && c.place !== 'tile') XVFx.styleMedia(clipMask, c, t, !!strict);
        else if (window.XVFx) XVFx.clearMedia(clipMask);
        applyEnter(clipMask, clipAnim(c, t));
        // The picture is turned with its frame (clipFrame turns the frame by c.tilt): in an angled frame it stood
        // straight, so its corners and the frame's did not meet (user, 2026-12-23: "the video player shape still
        // does not match the picture frame").
        if (+c.tilt) {
            clipMask.style.transformOrigin = '50% 50%';
            clipMask.style.transform = ((clipMask.style.transform || '') + ' rotate(' + (+c.tilt) + 'deg)').trim();
        }
        return strict;
    }

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    var E = {
        out: function (p) { return 1 - Math.pow(1 - p, 3); },
        inout: function (p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; },
        back: function (p) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); },
        // A little bounce (user, 2026-12-19: "the animations are too smooth - they need to ease with a bit of
        // bounce in 2D and slides"): a thing runs a little past its place, comes back a little short, and settles.
        bounce: function (p) {
            if (p <= 0) return 0;
            if (p >= 1) return 1;
            // (2026-12-21, the user again: "the animations are too smooth through the animation -- they should bounce
            // a bit with easing": the swing is larger and lasts longer. It runs about a fifth past its place, comes
            // back a little short, and settles: 1.21 at 29% of the way, 0.96 at 57%, 1.00 from 86%.)
            return 1 - Math.exp(-4.2 * p) * Math.cos(11 * p) * (1 - p);
        }
    };
    function hash(s) { var h = 2166136261; for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return ((h >>> 0) % 1000) / 1000; }

    // ---- particle background: rows of dots riding waves, packed toward the
    // bottom and fading out by mid-screen. Flat colors, no gradients.
    // WAVE_ROWS and WAVE_SPEED come from the page (explainer_imagery.py).
    // The old field was 20 rows at speed 1. Every style uses this field.
    // Dots are 3 px across at the bottom, about 2 px near the top (were 6 and 4).
    var _waves = (CFG.visual || {}).waves || {};
    var WAVE_ROWS = Math.max(8, Math.round(+_waves.rows || 34));
    var WAVE_SPEED = (+_waves.speed > 0) ? +_waves.speed : 1.4;
    var STYLE = ((CFG.visual || {}).style === 'cinematic' || (CFG.visual || {}).style === 'rich') ? 'cinematic' : 'classic';
    var HOOK_UNTIL = (CFG.visual || {}).hookUntil;
    var ROWS = [];
    (function () {
        for (var r = 0; r < WAVE_ROWS; r++) {
            var f = r / Math.max(1, WAVE_ROWS - 1);
            ROWS.push({
                y: 1068 - Math.pow(f, 1.55) * 500,
                amp: 6 + 10 * f, len: 220 + 160 * hash('l' + r),
                spd: (0.25 + 0.35 * hash('s' + r)) * WAVE_SPEED,
                drift: (hash('d' + r) - 0.5) * 14 * WAVE_SPEED,
                gap: 11 + Math.round(f * 7), rad: 1.55 - 0.6 * f,   // fine dots (the user asked for much smaller ones), a little denser
                alpha: 0.55 * Math.pow(1 - f, 1.35) + 0.04, phase: hash('p' + r) * 6.283,
                color: r % 5 === 2 ? '245,184,61' : '118,138,186'
            });
        }
    })();
    function roundRect(x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
    }
    var dpr = 0;
    var BOARD = !!(window.XVBoard && XVBoard.on);
    // The board draws the words itself (the demo board), or (skin) it paints
    // only the board and the video's own slides show and fade as usual.
    var BOARD_DRAWS = BOARD && !XVBoard.skin;
    // ---- Film grain on the slides it is turned on for (user, 2026-12-05: "a slightly grainy effect on those
    // slides ... optionally turn on those effects on certain slides"; then, of its first even speckle: "needs to
    // be dispersed and unequal in density across the scene ... It needs to look like an old movie"). The look is
    // made in grain.js (XVGrain: grain thick in places and thin in others, dust, scratches, darker corners, a
    // slight flicker), drawn on a layer of its own on top. A frame's marks depend on its number alone, so the
    // preview and every render worker draw the same ones; they are plain light and dark marks with a little
    // opacity (no blend mode), so they lie the same over a slide, a 3D scene and the presenter's area.
    var GRAIN = CFG.grain || [], grainCv = null, grainTiles = null, grainKey = '';
    var GRAIN_TILE = 256, GRAIN_TILES = 5, GRAIN_FADE = 0.2;
    function grainAmount(t) {
        if (window.XVGrain) return XVGrain.amount(GRAIN, t);
        var a = 0;
        for (var i = 0; i < GRAIN.length; i++) {
            var g = GRAIN[i];
            if (t < g.t0 - 0.001 || t >= g.t1) continue;
            var u = Math.min(1, (t - g.t0) / GRAIN_FADE + 0.35, (g.t1 - t) / GRAIN_FADE + 0.35);
            a = Math.max(a, (+g.amount || 0) * clamp(u, 0, 1));
        }
        return a;
    }
    function grainNoise(seed) {                 // a small steady random source (the same on every machine)
        var s = seed >>> 0;
        return function () { s = (s + 0x6D2B79F5) >>> 0; var q = Math.imul(s ^ (s >>> 15), 1 | s);
            q = (q + Math.imul(q ^ (q >>> 7), 61 | q)) ^ q; return ((q ^ (q >>> 14)) >>> 0) / 4294967296; };
    }
    function grainTile(n) {
        var c = document.createElement('canvas');
        c.width = c.height = GRAIN_TILE;
        var x = c.getContext('2d'), img = x.createImageData(GRAIN_TILE, GRAIN_TILE), d = img.data, rnd = grainNoise(9001 + n * 7919);
        for (var i = 0; i < d.length; i += 4) {
            var v = rnd() < 0.5 ? 255 : 0;                // a light or a dark dot
            d[i] = d[i + 1] = d[i + 2] = v;
            d[i + 3] = Math.round(255 * (0.35 + 0.65 * rnd()));
        }
        x.putImageData(img, 0, 0);
        return c;
    }
    function drawGrain(t) {
        var a = GRAIN.length ? grainAmount(t) : 0;
        if (a <= 0.001) {
            if (grainCv && grainKey) { grainCv.style.display = 'none'; grainKey = ''; }
            return;
        }
        if (!grainCv) {
            grainCv = document.createElement('canvas');
            grainCv.id = 'grain';
            grainCv.width = 1920;
            grainCv.height = 1080;
            grainCv.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;z-index:990;pointer-events:none;';
            stage.appendChild(grainCv);
            grainTiles = [];
            for (var k = 0; k < GRAIN_TILES; k++) grainTiles.push(grainTile(k));
        }
        var n = Math.round(t * 30), key = n + ':' + a.toFixed(3);
        if (key === grainKey) return;
        grainKey = key;
        if (window.XVGrain) {                    // the old-film look (grain.js)
            XVGrain.paint(grainCv, n, a);
            grainCv.style.display = 'block';
            return;
        }
        // (a page built without grain.js: the plain even speckle)
        var rnd = grainNoise(1 + n * 2654435761), g = grainCv.getContext('2d');
        var ox = Math.floor(rnd() * GRAIN_TILE), oy = Math.floor(rnd() * GRAIN_TILE);
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, 1920, 1080);
        g.globalAlpha = Math.min(1, a);
        g.fillStyle = g.createPattern(grainTiles[n % GRAIN_TILES], 'repeat');
        g.translate(-ox, -oy);
        g.fillRect(ox, oy, 1920, 1080);
        g.setTransform(1, 0, 0, 1, 0, 0);
        grainCv.style.display = 'block';
    }
    window.__xvGrain = function () { return { on: !!(grainCv && grainKey), key: grainKey }; };

    function punchHoles(holes, frame) {
        // Presenter areas: cut out, as far as the slide showing them is faded in.
        // A framed corner cuts the device's screen, not the whole corner.
        for (var name in holes || {}) {
            var L = LAYOUTS[name], o = holes[name];
            if (!L || !(o > 0)) continue;
            if (name === 'pip' && frame) L = { x: frame.sx, y: frame.sy, w: frame.sw, h: frame.sh, r: frame.sr || 0 };
            ctx.save();
            ctx.globalCompositeOperation = 'destination-out';
            ctx.globalAlpha = Math.min(1, o);
            ctx.fillStyle = '#000';      // opaque: the cut-out uses the fill's alpha too
            roundRect(L.x, L.y, L.w, L.h, L.r || 0);
            ctx.fill();
            ctx.restore();
        }
    }
    // 🎦 The movie screen in a flat look (a 3D look stands it in its own world, scene3d.js): the
    // screen stands on the video's own background, the same one the slides before and after it
    // have (user, 2026-12-04: "the big screen will be in the same scene type as its transitioning
    // from ... and the same color scheme. There will be only around 6 people standing and watching
    // from the sides a bit"; no row of cars). An outdoor movie screen in a truss frame on two legs, a
    // soft floor, and six people at its two sides, seen from behind, turned to it. None of them
    // reaches into the picture.
    var CINEMA = {};
    (CFG.cinema || []).forEach(function (c) { CINEMA[c.id] = c; });
    function cinemaAt(t) {
        var list = CFG.cinema || [];
        for (var i = 0; i < list.length; i++) if (t >= +list[i].t0 && t < +list[i].t1) return list[i];
        return null;
    }
    var SCR_SKIN = ['#f0c8a4', '#deab80', '#c48a55', '#8e5a30', '#5e3c24'], SCR_HAIR = ['#17120f', '#2a1c13', '#4b3421', '#8b7050', '#c4a06a', '#9ea2aa'],
        SCR_TOPS = ['#2f3e55', '#5a6148', '#8a4f38', '#d8d2c2', '#4f6a8a', '#6b2f3a', '#b08a3a'], SCR_LEGS = ['#28324a', '#1f2124', '#8d7f62', '#55585e'];
    function scrShade(hex, k) {
        var n = parseInt(hex.slice(1), 16), r = Math.round(((n >> 16) & 255) * k), g = Math.round(((n >> 8) & 255) * k), b2 = Math.round((n & 255) * k);
        return 'rgb(' + Math.min(255, r) + ',' + Math.min(255, g) + ',' + Math.min(255, b2) + ')';
    }
    // One person from behind: `x` the middle of their feet, `foot` the floor's row, `h` their height
    // in pixels, `turn` -1..1 how far they are turned (1: to the right, where the screen is).
    function scrPerson(x, foot, h, key, t, turn, long) {
        var q = function (sx) { return hash(key + sx); };
        var skin = SCR_SKIN[Math.floor(q('s') * 97) % SCR_SKIN.length], hair = SCR_HAIR[Math.floor(q('h') * 89) % SCR_HAIR.length],
            top = SCR_TOPS[Math.floor(q('t') * 83) % SCR_TOPS.length], leg = SCR_LEGS[Math.floor(q('l') * 79) % SCR_LEGS.length];
        var u = h / 7.5, sway = Math.sin(t * 0.29 + q('p') * 6.28) * 0.05 * u, cx = x + sway * 0.4, sh = u * (1.02 - 0.12 * Math.abs(turn));
        var headY = foot - h + u * 0.52, shY = foot - h + u * 1.42, waistY = foot - h + u * 3.0, hipY = foot - h + u * 3.75, tx = cx + sway + turn * u * 0.1;
        var body = function (hex, x0, x1) {                   // a tone that is lighter where the screen's light falls
            var g = ctx.createLinearGradient(x0, 0, x1, 0);
            g.addColorStop(0, scrShade(hex, turn > 0 ? 0.78 : 1.12)); g.addColorStop(1, scrShade(hex, turn > 0 ? 1.12 : 0.78));
            return g;
        };
        ctx.save();
        ctx.fillStyle = 'rgba(0,0,0,0.22)';                   // their shadow on the floor
        ctx.beginPath(); ctx.ellipse(cx, foot + u * 0.06, u * 1.15, u * 0.2, 0, 0, 6.283); ctx.fill();
        [-1, 1].forEach(function (sd) {                       // legs and shoes
            var hx = cx + sd * u * 0.36, fx = cx + sd * u * 0.44;
            ctx.fillStyle = body(leg, cx - u, cx + u);
            ctx.beginPath();
            ctx.moveTo(hx - u * 0.33, hipY); ctx.lineTo(hx + u * 0.33, hipY);
            ctx.quadraticCurveTo(hx + u * 0.3, (hipY + foot) / 2, fx + u * 0.19, foot - u * 0.2);
            ctx.lineTo(fx - u * 0.19, foot - u * 0.2);
            ctx.quadraticCurveTo(hx - u * 0.3, (hipY + foot) / 2, hx - u * 0.33, hipY);
            ctx.fill();
            ctx.fillStyle = '#1c1c1f';
            ctx.beginPath(); ctx.ellipse(fx + turn * u * 0.08, foot - u * 0.1, u * 0.27, u * 0.13, 0, 0, 6.283); ctx.fill();
        });
        [-1, 1].forEach(function (sd) {                       // arms, behind the torso's edge
            var ax = tx + sd * sh * 0.98;
            ctx.fillStyle = body(top, tx - sh, tx + sh);
            ctx.beginPath();
            ctx.moveTo(ax - u * 0.19, shY + u * 0.1);
            ctx.quadraticCurveTo(ax + sd * u * 0.32, shY + u * 1.2, ax + sd * u * 0.12, hipY + u * 0.2);
            ctx.lineTo(ax - sd * u * 0.2, hipY + u * 0.2);
            ctx.quadraticCurveTo(ax - sd * u * 0.1, shY + u * 1.2, ax + u * 0.19 * -sd, shY + u * 0.1);
            ctx.fill();
            ctx.fillStyle = skin;
            ctx.beginPath(); ctx.ellipse(ax + sd * u * -0.04, hipY + u * 0.36, u * 0.15, u * 0.2, 0, 0, 6.283); ctx.fill();
        });
        ctx.fillStyle = body(top, tx - sh, tx + sh);          // the torso: shoulders, a waist, a hem over the hips
        ctx.beginPath();
        ctx.moveTo(tx - u * 0.3, shY - u * 0.2);
        ctx.quadraticCurveTo(tx - sh * 0.9, shY - u * 0.16, tx - sh, shY + u * 0.2);
        ctx.quadraticCurveTo(tx - sh * 0.86, waistY - u * 0.3, tx - sh * 0.78, waistY);
        ctx.quadraticCurveTo(tx - sh * 0.84, hipY - u * 0.1, tx - sh * 0.82, hipY + u * 0.16);
        ctx.lineTo(tx + sh * 0.82, hipY + u * 0.16);
        ctx.quadraticCurveTo(tx + sh * 0.84, hipY - u * 0.1, tx + sh * 0.78, waistY);
        ctx.quadraticCurveTo(tx + sh * 0.86, waistY - u * 0.3, tx + sh, shY + u * 0.2);
        ctx.quadraticCurveTo(tx + sh * 0.9, shY - u * 0.16, tx + u * 0.3, shY - u * 0.2);
        ctx.fill();
        ctx.fillStyle = skin;                                 // the neck, the head, the ear on the screen's side
        ctx.fillRect(tx - u * 0.19, shY - u * 0.42, u * 0.38, u * 0.34);
        var hx2 = tx + turn * u * 0.07;
        ctx.beginPath(); ctx.ellipse(hx2, headY, u * 0.43, u * 0.52, 0, 0, 6.283); ctx.fill();
        ctx.beginPath(); ctx.ellipse(hx2 + (turn >= 0 ? 1 : -1) * u * 0.42, headY + u * 0.06, u * 0.07, u * 0.13, 0, 0, 6.283); ctx.fill();
        if (Math.abs(turn) > 0.25) {                          // the cheek and the nose show past the hair
            ctx.beginPath(); ctx.ellipse(hx2 + turn * u * 0.5, headY + u * 0.14, u * 0.1, u * 0.09, 0, 0, 6.283); ctx.fill();
        }
        ctx.fillStyle = hair;                                 // hair over the back of the head
        ctx.beginPath(); ctx.ellipse(hx2 - turn * u * 0.07, headY - u * 0.06, u * 0.45, u * 0.5, 0, 0, 6.283); ctx.fill();
        if (long) { ctx.beginPath(); ctx.ellipse(hx2 - turn * u * 0.1, headY + u * 0.42, u * 0.4, u * 0.62, 0, 0, 6.283); ctx.fill(); }
        ctx.restore();
    }
    function paintCinemaFlat(c, t) {
        var b = c.box, L = b[0], T0 = b[1], R = b[0] + b[2], B = b[1] + b[3], floor = B + 96;
        // A soft floor under the screen, in the background's own dark tone.
        var fl = ctx.createLinearGradient(0, floor - 40, 0, 1080);
        fl.addColorStop(0, 'rgba(20,26,38,0)'); fl.addColorStop(0.25, 'rgba(20,26,38,0.85)'); fl.addColorStop(1, 'rgba(12,16,24,0.95)');
        ctx.fillStyle = fl;
        ctx.fillRect(0, floor - 40, 1920, 1080 - floor + 40);
        // The screen's light on what is around it.
        var gl = ctx.createRadialGradient((L + R) / 2, (T0 + B) / 2, b[2] * 0.3, (L + R) / 2, (T0 + B) / 2, b[2] * 0.72);
        gl.addColorStop(0, 'rgba(150,175,235,' + (0.2 + 0.015 * Math.sin(t * 3.1)).toFixed(3) + ')'); gl.addColorStop(1, 'rgba(150,175,235,0)');
        ctx.fillStyle = gl;
        ctx.fillRect(0, 0, 1920, 1080);
        // An outdoor movie screen (user, 2026-12-04: "the movie screen looks like a monitor and it should be
        // more like those outdoor movie screens"): the sheet with its black border, laced into a frame of
        // truss that stands on two truss legs with a foot plate each. Its dark face is what shows before
        // the picture, and beside a narrow one.
        var TW = 30, gap = 22, x0 = L - gap - TW, x1 = R + gap, y0 = T0 - gap - TW, y1 = B + gap;
        var beam = function (ax, ay, len, across) {              // a truss from (ax, ay), `len` long: two chords and a zigzag
            var n = Math.max(2, Math.round(len / (TW * 1.35))), i, u0, u1;
            ctx.strokeStyle = '#aab0b8'; ctx.lineWidth = 3.2; ctx.lineCap = 'round';
            ctx.beginPath();
            if (across) { ctx.moveTo(ax, ay); ctx.lineTo(ax + len, ay); ctx.moveTo(ax, ay + TW); ctx.lineTo(ax + len, ay + TW); }
            else { ctx.moveTo(ax, ay); ctx.lineTo(ax, ay + len); ctx.moveTo(ax + TW, ay); ctx.lineTo(ax + TW, ay + len); }
            ctx.stroke();
            ctx.lineWidth = 1.7;
            ctx.beginPath();
            for (i = 0; i < n; i++) {
                u0 = len * i / n; u1 = len * (i + 1) / n;
                if (across) { ctx.moveTo(ax + u0, ay + (i % 2 ? TW : 0)); ctx.lineTo(ax + u1, ay + (i % 2 ? 0 : TW)); ctx.moveTo(ax + u0, ay); ctx.lineTo(ax + u0, ay + TW); }
                else { ctx.moveTo(ax + (i % 2 ? TW : 0), ay + u0); ctx.lineTo(ax + (i % 2 ? 0 : TW), ay + u1); ctx.moveTo(ax, ay + u0); ctx.lineTo(ax + TW, ay + u0); }
            }
            ctx.stroke();
        };
        [x0, x1].forEach(function (lx) {                         // the feet
            ctx.fillStyle = '#4a5058';
            ctx.beginPath(); ctx.ellipse(lx + TW / 2, floor + 10, 86, 11, 0, 0, 6.283); ctx.fill();
            ctx.fillStyle = '#a8987a';
            ctx.beginPath(); ctx.ellipse(lx + TW / 2 - 34, floor + 2, 30, 10, 0, 0, 6.283); ctx.fill();
            ctx.beginPath(); ctx.ellipse(lx + TW / 2 + 36, floor + 4, 30, 10, 0, 0, 6.283); ctx.fill();
        });
        beam(x0, y0, x1 + TW - x0, true);                        // the top beam, the bottom beam, the two legs
        beam(x0, y1, x1 + TW - x0, true);
        beam(x0, y0, floor + 6 - y0, false);
        beam(x1, y0, floor + 6 - y0, false);
        ctx.strokeStyle = 'rgba(232,228,218,0.75)'; ctx.lineWidth = 1.2;       // the cords that lace the sheet in
        ctx.beginPath();
        for (var cxi = L - 10; cxi <= R + 10; cxi += 62) { ctx.moveTo(cxi, T0 - 13); ctx.lineTo(cxi + 5, y0 + TW); ctx.moveTo(cxi, B + 13); ctx.lineTo(cxi + 5, y1); }
        for (var cyi = T0 - 10; cyi <= B + 10; cyi += 62) { ctx.moveTo(L - 13, cyi); ctx.lineTo(x0 + TW, cyi + 5); ctx.moveTo(R + 13, cyi); ctx.lineTo(x1, cyi + 5); }
        ctx.stroke();
        ctx.fillStyle = '#0b0c0f';
        ctx.fillRect(L - 13, T0 - 13, b[2] + 26, b[3] + 26);
        ctx.fillStyle = '#020308';
        ctx.fillRect(L, T0, b[2], b[3]);
        // Six people: three at the left with a child, two at the right, the nearer ones larger and lower.
        [[214, floor + 30, 430, 0.8, 1], [1806, floor + 34, 452, -0.8, 0], [136, floor + 92, 560, 0.6, 0], [246, floor + 70, 300, 0.7, 1],
         [44, floor + 176, 700, 0.45, 0], [1888, floor + 150, 640, -0.5, 1]].forEach(function (q, n) {
            scrPerson(q[0], q[1], q[2], 'viewer' + n, t, q[3], !!q[4]);
        });
    }
    // 📺 The living room TV, drawn flat, for the looks that are not 3D (user, 2026-12-04: "add a living
    // room scene to put the clips on as well like this but the screen being larger"). The same room as
    // the 3D one: a pale wall, a long low console with the TV on it, a canvas at its left and a marble
    // panel with candlesticks at its right; below the picture the sofa's back, a dark table, a leather
    // chair. A room has its own wall, so it covers the video's background. Nothing reaches into the picture.
    function paintLivingFlat(c, t) {
        var b = c.box, L = b[0], T0 = b[1], R = b[0] + b[2], B = b[1] + b[3], mid = (L + R) / 2;
        var box = function (x, y, w, h, r, fill) {
            r = Math.min(r, w / 2, h / 2);
            ctx.fillStyle = fill;
            ctx.beginPath();
            ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
            ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r);
            ctx.closePath(); ctx.fill();
        };
        var soft = function (blur, dx, dy, a, draw) {           // one thing with its soft shadow
            ctx.save();
            ctx.shadowColor = 'rgba(40,30,20,' + a + ')'; ctx.shadowBlur = blur; ctx.shadowOffsetX = dx; ctx.shadowOffsetY = dy;
            draw();
            ctx.restore();
        };
        var tone = function (x0, y0, x1, y1, a, b2) { var g = ctx.createLinearGradient(x0, y0, x1, y1); g.addColorStop(0, a); g.addColorStop(1, b2); return g; };
        ctx.save();
        // The wall, lighter where the window's light falls.
        ctx.fillStyle = '#d6cec1';
        ctx.fillRect(0, 0, 1920, 1080);
        var day = ctx.createRadialGradient(380, 160, 40, 380, 160, 1500);
        day.addColorStop(0, 'rgba(255,249,238,0.55)'); day.addColorStop(1, 'rgba(120,106,90,0.2)');
        ctx.fillStyle = day;
        ctx.fillRect(0, 0, 1920, 1080);
        // The marble panel at the right, floor to ceiling.
        var mx = R + 150;
        soft(26, -8, 0, 0.16, function () { box(mx, -20, 1920 - mx + 40, 1100, 0, '#efebe4'); });
        ctx.save();
        ctx.beginPath(); ctx.rect(mx, 0, 1920 - mx, 1080); ctx.clip();
        ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        for (var v = 0; v < 9; v++) {
            var vx = mx + hash('vein-x' + v) * (1920 - mx), vy = hash('vein-y' + v) * 900;
            ctx.strokeStyle = 'rgba(132,88,72,' + (0.22 + 0.4 * hash('vein-a' + v)).toFixed(2) + ')';
            ctx.lineWidth = 1 + 5 * hash('vein-w' + v);
            ctx.beginPath(); ctx.moveTo(vx, vy);
            for (var n = 0; n < 4; n++) { vx += (hash('vein-dx' + v + n) - 0.5) * 150; vy += (hash('vein-dy' + v + n) - 0.25) * 150; ctx.lineTo(vx, vy); }
            ctx.stroke();
        }
        ctx.restore();
        // The canvas at the left: pale, one dark brush stroke.
        var ax = L - 248, ay = T0 - 26, aw = 205, ah = 445;
        soft(18, 8, 10, 0.22, function () { box(ax, ay, aw, ah, 2, '#f0ebe1'); });
        ctx.strokeStyle = '#3a342e'; ctx.lineWidth = 6; ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(ax + aw * 0.56, ay + ah * 0.2);
        ctx.bezierCurveTo(ax + aw * 0.5, ay + ah * 0.4, ax + aw * 0.6, ay + ah * 0.55, ax + aw * 0.52, ay + ah * 0.72); ctx.stroke();
        // The console: its top, its front with five fine gaps between the drawers, the dark recess under it.
        var cTop = B + 40, cFront = cTop + 58, cEnd = 1052;
        ctx.fillStyle = '#b6a58e';                              // (the floor, where it shows)
        ctx.fillRect(0, cEnd, 1920, 1080 - cEnd);
        soft(20, 0, 8, 0.2, function () { ctx.fillStyle = tone(0, cFront, 0, cEnd, '#a89b8e', '#93867a'); ctx.fillRect(-40, cFront, 2000, cEnd - cFront - 14); });
        ctx.fillStyle = '#2a2420';
        ctx.fillRect(40, cEnd - 14, 1840, 14);
        ctx.fillStyle = tone(0, cTop, 0, cFront, '#e6dfd5', '#d9d1c5');
        ctx.fillRect(-40, cTop, 2000, cFront - cTop);
        ctx.fillStyle = 'rgba(70,60,50,0.55)';
        for (var d = 1; d < 6; d++) ctx.fillRect(-40 + 2000 * d / 6, cFront + 6, 2, cEnd - cFront - 26);
        // The vase with a bare branch; three black candlesticks.
        ctx.strokeStyle = '#2f2822'; ctx.lineCap = 'round';
        [[-58, -330, 5], [22, -390, 4], [-110, -250, 3.4]].forEach(function (q) {
            ctx.lineWidth = q[2];
            ctx.beginPath(); ctx.moveTo(L - 196, cTop - 40); ctx.quadraticCurveTo(L - 196 + q[0] * 0.3, cTop - 40 + q[1] * 0.6, L - 196 + q[0], cTop - 40 + q[1]); ctx.stroke();
        });
        soft(12, 6, 4, 0.2, function () {
            ctx.fillStyle = tone(L - 230, 0, L - 166, 0, '#ddd5c6', '#bfb5a4');
            ctx.beginPath(); ctx.moveTo(L - 222, cTop + 18); ctx.lineTo(L - 214, cTop - 64); ctx.lineTo(L - 180, cTop - 64); ctx.lineTo(L - 170, cTop + 18); ctx.closePath(); ctx.fill();
        });
        [[104, 96], [140, 150], [176, 116]].forEach(function (q) {
            var sx = R + q[0], base = cTop + 30;
            ctx.fillStyle = '#17181b';
            ctx.fillRect(sx - 2, base - q[1], 4, q[1]);
            ctx.beginPath(); ctx.ellipse(sx, base, 15, 4.5, 0, 0, 6.283); ctx.fill();
            ctx.fillStyle = '#f3efe6';
            ctx.fillRect(sx - 4.5, base - q[1] - 30, 9, 30);
        });
        // The TV: its shadow on the wall, a thin black bezel, its dark face, two feet on the console.
        soft(26, 12, 10, 0.3, function () { box(L - 7, T0 - 7, b[2] + 14, b[3] + 14, 3, '#0b0c0f'); });
        ctx.fillStyle = '#020308';
        ctx.fillRect(L, T0, b[2], b[3]);
        [-0.33, 0.33].forEach(function (u) {
            ctx.fillStyle = '#26272b';
            ctx.beginPath(); ctx.moveTo(mid + b[2] * u - 12, B + 7); ctx.lineTo(mid + b[2] * u + 12, B + 7);
            ctx.lineTo(mid + b[2] * u + 16, cTop + 22); ctx.lineTo(mid + b[2] * u - 16, cTop + 22); ctx.closePath(); ctx.fill();
        });
        // The TV's light on the wall around it.
        var gl = ctx.createRadialGradient(mid, (T0 + B) / 2, b[2] * 0.42, mid, (T0 + B) / 2, b[2] * 0.7);
        gl.addColorStop(0, 'rgba(223,232,255,' + (0.1 + 0.008 * Math.sin(t * 3.1)).toFixed(3) + ')'); gl.addColorStop(1, 'rgba(223,232,255,0)');
        ctx.fillStyle = gl;
        ctx.fillRect(0, 0, 1920, 1080);
        // In front, below the picture: a dark table with a tray, a carafe and two cups.
        soft(24, 0, 10, 0.3, function () { box(530, 962, 850, 140, 10, tone(0, 962, 0, 1080, '#3a2820', '#22160f')); });
        box(962, 980, 238, 52, 5, '#cfc5b4');
        soft(8, 4, 3, 0.25, function () {
            ctx.fillStyle = tone(1090, 0, 1148, 0, '#8a6038', '#5e3f22');
            ctx.beginPath(); ctx.moveTo(1092, 1004); ctx.lineTo(1092, 930); ctx.quadraticCurveTo(1094, 906, 1110, 898); ctx.lineTo(1110, 880); ctx.lineTo(1128, 880);
            ctx.lineTo(1128, 898); ctx.quadraticCurveTo(1146, 906, 1147, 930); ctx.lineTo(1147, 1004); ctx.closePath(); ctx.fill();
            box(970, 956, 28, 36, 5, '#ece6db'); box(1004, 972, 28, 34, 5, '#ece6db');
        });
        // At the left the sofa's back and one arm (a pale boucle); at the right a leather chair on a black frame.
        soft(30, 0, -6, 0.2, function () {
            box(-80, 946, 720, 220, 70, tone(0, 946, 0, 1080, '#e9dfcd', '#cfc2aa'));
            box(640, 894, 330, 260, 110, tone(640, 894, 970, 1080, '#ece3d2', '#cdbfa6'));
        });
        ctx.fillStyle = 'rgba(120,100,78,0.1)';                // (the cloth's nubs)
        for (var s2 = 0; s2 < 260; s2++) {
            var nx = hash('nub-x' + s2) * 980 - 60, ny = 905 + hash('nub-y' + s2) * 175;
            if (nx < 640 && ny < 956) continue;
            ctx.beginPath(); ctx.arc(nx, ny, 2 + 3 * hash('nub-r' + s2), 0, 6.283); ctx.fill();
        }
        ctx.strokeStyle = '#16171a'; ctx.lineWidth = 9; ctx.lineCap = 'butt';
        ctx.beginPath(); ctx.moveTo(1612, 904); ctx.lineTo(1612, 968); ctx.moveTo(1608, 904); ctx.lineTo(1920, 904);
        ctx.moveTo(1204, 968); ctx.lineTo(1204, 1080); ctx.moveTo(1420, 972); ctx.lineTo(1404, 1080); ctx.stroke();
        soft(20, 0, 6, 0.3, function () {
            ctx.strokeStyle = '#8a5c3c'; ctx.lineWidth = 26; ctx.lineCap = 'round';
            ctx.beginPath(); ctx.moveTo(1224, 972); ctx.lineTo(1352, 1052); ctx.moveTo(1650, 908); ctx.lineTo(1880, 950); ctx.stroke();
            box(1432, 978, 560, 160, 16, tone(1432, 978, 1920, 1080, '#9a6842', '#74492c'));
        });
        ctx.restore();
    }
    // 🎬 A free 3D scene is drawn into this same picture, in its slide's box, before the presenter's window is
    // cut out of it: so it lies under everything the page lays over a scene (her window, clips, grain, the HUD).
    function drawFree(t, k) {
        if (!window.XVFree || !(CFG.free || []).length) return;
        ctx.setTransform(k, 0, 0, k, 0, 0);
        try { XVFree.draw(ctx, t, k); } catch (e) { /* a scene that fails is not drawn: the page goes on */ }
    }
    function drawBg(t, holes, frame) {
        if (CHECKING) return;          // the layout check measures the slides' own boxes: no picture is drawn for it
        var k = window.devicePixelRatio || 1;
        if (k !== dpr) { dpr = k; canvas.width = 1920 * k; canvas.height = 1080 * k; canvas.style.width = '1920px'; canvas.style.height = '1080px'; }
        ctx.setTransform(k, 0, 0, k, 0, 0);
        if (BOARD && XVBoard.paint) {
            XVBoard.paint(ctx, canvas, t);
            drawFree(t, k);
            punchUnder(underNow);
            punchHoles(holes, frame);
            return;
        }
        var cin = cinemaAt(t);
        ctx.fillStyle = '#090c12';
        ctx.fillRect(0, 0, 1920, 1080);
        // 🧱 a 2D surface (surface.js): its texture is the background, in place of the navy face and its waves
        var SURF = window.XVSurface && window.XVSurface.canvas;
        if (SURF) ctx.drawImage(SURF, 0, 0, 1920, 1080);
        for (var r = 0; !SURF && r < ROWS.length; r++) {
            var row = ROWS[r];
            ctx.fillStyle = 'rgba(' + row.color + ',' + row.alpha.toFixed(3) + ')';
            var off = ((t * row.drift) % row.gap + row.gap) % row.gap;
            ctx.beginPath();
            for (var x = -row.gap + off; x < 1920 + row.gap; x += row.gap) {
                var y = row.y + Math.sin(x / row.len * 6.283 + t * row.spd + row.phase) * row.amp;
                ctx.moveTo(x + row.rad, y);
                ctx.arc(x, y, row.rad, 0, 6.283);
            }
            ctx.fill();
        }
        // The movie screen stands on this same background; the living room has its own wall.
        if (cin) { (cin.kind === 'living' ? paintLivingFlat : paintCinemaFlat)(cin, t); return; }
        drawFree(t, k);
        punchUnder(underNow);
        punchHoles(holes, frame);
    }

    // ---- presenter video in the preview (the renderer composites the real footage)
    // 🎥 B-roll backgrounds (user, 2026-12-09: "realistic video that looks like b-roll ... used as background
    // for some of the scenes using 'slide' style so the graphics and some text go on top of the video similar
    // to what you see in a documentary"). Under such a slide the frame is cut see-through and a dark veil is
    // laid over the cut, so the words read; the video itself lies under the page: a <video> under the canvas
    // in the preview, laid in by ffmpeg in a render (explainer_video._host_filter, plan.under). The file is
    // as long as its slide and has no jump, so it just plays from the slide's start.
    var BROLL = {}, BROLL_LIST = CFG.broll || [], BROLL_VEIL = 0.5, BROLL_VEIL_DEEP = 0.62, underNow = null;
    BROLL_LIST.forEach(function (b) { BROLL[b.slide] = b; });
    window.__xvBroll = function () { return BROLL_LIST.map(function (b) { return b.slide; }); };
    // Over b-roll the footage is the picture (user, 2026-12-16: "for scenes that have b-roll you don't need as
    // many graphics and the 2D graphics you are putting on those scene is terrible"): a slide that plays over
    // b-roll keeps its words, figures and small marks, and its drawings are left out: the app's icons, and
    // any drawing 110 px or larger that holds no words, with a box that held nothing else. No Claude call.
    var BROLL_ART = 110;
    function thinBroll(sec) {
        if (!sec || sec.__thin) return;
        sec.__thin = true;
        sec.classList.add('has-broll');
        var hide = function (el) { el.style.display = 'none'; el.setAttribute('data-broll-off', '1'); };
        var words = function (el) {
            var n = 0;
            Array.prototype.forEach.call(el.childNodes, function (c) {
                if (c.nodeType === 3) n += c.nodeValue.trim().length;
                else if (c.nodeType === 1 && c.tagName.toLowerCase() !== 'style' && !c.hasAttribute('data-broll-off')) n += words(c);
            });
            return n;
        };
        Array.prototype.forEach.call(sec.querySelectorAll('img.sc-ico, img[data-ico]'), hide);
        Array.prototype.forEach.call(sec.querySelectorAll('svg'), function (svg) {
            if (svg.ownerSVGElement || svg.querySelector('text')) return;
            var vb = svg.viewBox && svg.viewBox.baseVal;
            var w = parseFloat(svg.getAttribute('width')) || (vb && vb.width) || 0, h = parseFloat(svg.getAttribute('height')) || (vb && vb.height) || 0;
            if (Math.max(w, h) < BROLL_ART) return;                      // a small mark beside words stays
            // A mark drawn over the words (a strike, an arrow, an underline: lines only, nothing filled) stays too.
            var filled = Array.prototype.some.call(svg.querySelectorAll('rect, circle, ellipse, polygon, path, image, use'), function (n) {
                var tag = n.tagName.toLowerCase(), f = n.getAttribute('fill') || (n.parentNode && n.parentNode.getAttribute && n.parentNode.getAttribute('fill')) || '';
                return tag === 'image' || tag === 'use' || f !== 'none';
            });
            if (!filled) return;
            hide(svg);
            var box = svg.parentNode;
            while (box && box !== sec && !words(box)) { hide(box); box = box.parentNode; }
        });
    }
    BROLL_LIST.forEach(function (b) { thinBroll(document.getElementById(b.slide)); });
    var brollVid = null, brollFor = null;
    if (MODE === 'preview' && BROLL_LIST.some(function (b) { return b.src; })) {
        brollVid = document.createElement('video');
        brollVid.muted = true; brollVid.playsInline = true; brollVid.preload = 'auto';
        brollVid.style.cssText = 'position:absolute; left:0; top:0; width:1920px; height:1080px; object-fit:cover; visibility:hidden;';
        stage.insertBefore(brollVid, stage.firstChild);
    }
    function brollAt(t) {
        // (it stays a little past its slide: the next scene's effect plays over it)
        for (var i = 0; i < BROLL_LIST.length; i++) {
            var b = BROLL_LIST[i];
            if (t >= b.t0 - 0.05 && t < b.t1 + 1.2) return b;
        }
        return null;
    }
    function syncBroll(t, playing) {
        if (!brollVid) return;
        var b = brollAt(t);
        if (!b || !b.src) {
            if (brollFor) { brollVid.pause(); brollVid.style.visibility = 'hidden'; brollFor = null; }
            return;
        }
        if (brollFor !== b) {
            brollFor = b;
            brollVid.src = b.src;
            brollVid.load();
        }
        brollVid.style.visibility = 'visible';
        var dur = brollVid.duration, want = Math.max(0, t - b.t0);
        if (dur && isFinite(dur)) want = Math.min(want, Math.max(0, dur - 0.05));
        if (!playing || (dur && isFinite(dur) && want >= dur - 0.06)) {
            if (!brollVid.paused) brollVid.pause();
            if (Math.abs(brollVid.currentTime - want) > 0.05) { try { brollVid.currentTime = want; } catch (e) {} }
        } else if (brollVid.paused) {
            try { brollVid.currentTime = want; } catch (e) {}
            var pr = brollVid.play();
            if (pr && pr.catch) pr.catch(function () {});
        } else if (Math.abs(brollVid.currentTime - want) > 0.3) { try { brollVid.currentTime = want; } catch (e) {} }
    }
    // The cut and the veil: `u` = {o: how far the slide is in (0..1), deep: its words lie straight on the picture}.
    function punchUnder(u) {
        if (!u || !(u.o > 0)) return;
        var o = Math.min(1, u.o);
        ctx.save();
        ctx.globalCompositeOperation = 'destination-out';
        ctx.globalAlpha = o;
        ctx.fillStyle = '#000';
        ctx.fillRect(0, 0, 1920, 1080);
        ctx.globalCompositeOperation = 'source-over';
        ctx.globalAlpha = o * (u.veil != null ? u.veil : (u.deep ? BROLL_VEIL_DEEP : BROLL_VEIL));      // (an animated cartoon shot: no veil)
        ctx.fillStyle = '#080b11';
        if (ctx.globalAlpha > 0) ctx.fillRect(0, 0, 1920, 1080);
        ctx.restore();
    }
    var hostVid = null;
    if (HOST.on && HOST.video && MODE === 'preview') {
        hostVid = document.createElement('video');
        hostVid.muted = true; hostVid.playsInline = true; hostVid.preload = 'auto';
        hostVid.src = HOST.video;
        hostVid.style.cssText = 'position:absolute; left:0; top:0; width:1920px; height:1080px; object-fit:cover; visibility:hidden;';
        stage.insertBefore(hostVid, canvas);
    }
    // Where the presenter shows but no clip is made yet: a stand-in panel.
    var MISSING = HOST.on ? (HOST.missing || []) : [];
    var hostPh = null;
    if (MISSING.length) {
        hostPh = document.createElement('div');
        hostPh.style.cssText = 'position:absolute; visibility:hidden; overflow:hidden; display:flex; flex-direction:column; '
            + 'align-items:center; justify-content:center; gap:0.4em; background:linear-gradient(160deg, #243044, #121a28); '
            + 'color:#94a3b8; font-weight:650; letter-spacing:0.04em; text-align:center;';
        hostPh.innerHTML = '<svg viewBox="0 0 100 80" style="width:28%; max-width:220px; opacity:0.55;">'
            + '<circle cx="50" cy="26" r="16" fill="#64748b"/><path d="M14 80 C14 56 30 46 50 46 C70 46 86 56 86 80 Z" fill="#64748b"/></svg>'
            + '<div>Presenter</div><div style="font-size:0.62em; font-weight:500; color:#64748b;">HeyGen clip not made yet</div>';
        stage.insertBefore(hostPh, canvas);
    }
    function missingAt(t) {
        for (var i = 0; i < MISSING.length; i++) if (t >= MISSING[i][0] && t < MISSING[i][1]) return true;
        return false;
    }
    function placeHost(holes, t, frame) {
        if (!hostVid && !hostPh && !INS_HOST.length) return;
        var best = null, bo = 0;
        for (var n in holes) if (holes[n] > bo) { bo = holes[n]; best = n; }
        var L = best && LAYOUTS[best];
        if (best === 'pip' && frame) L = { x: frame.sx, y: frame.sy, w: frame.sw, h: frame.sh, r: frame.sr || 0 };
        // The corner presenter is on top of everything (clips too, user 2026-11-27):
        // lifted above the clip layer, it fades itself instead of showing through
        // the background's cut-out. The renderer lays the same corner back on top.
        var top = !!HOST_TOP[best], zTop = top ? String(HOST_TOP_Z) : '', oTop = top && bo < 1 ? bo.toFixed(3) : '';
        if (hostPh) {
            var ps = hostPh.style;
            if (L && missingAt(t)) {
                ps.visibility = ''; ps.left = L.x + 'px'; ps.top = L.y + 'px'; ps.width = L.w + 'px'; ps.height = L.h + 'px';
                ps.borderRadius = (L.r || 0) + 'px'; ps.fontSize = Math.max(16, Math.round(L.h * 0.06)) + 'px';
                ps.zIndex = zTop; ps.opacity = oTop;
            } else ps.visibility = 'hidden';
        }
        // On a new slide with a presenter, her own clip plays instead of the narration's.
        var ins = insHostAt(t);
        // A new slide whose presenter spot is picked but whose clip is not made yet: only the stand-in, never
        // the narration's footage (it belongs to other words).
        var waits = HOST.waits || [];
        for (var wi = 0; wi < waits.length; wi++) {
            if (t >= waits[wi][0] && t < waits[wi][1]) {
                if (hostVid) hostVid.style.visibility = 'hidden';
                INS_HOST.forEach(function (x) { if (x.el) x.el.style.visibility = 'hidden'; });
                return;
            }
        }
        INS_HOST.forEach(function (x) { if (x.el && x !== ins) x.el.style.visibility = 'hidden'; });
        if (ins && hostVid) hostVid.style.visibility = 'hidden';
        var vid = ins ? ins.el : hostVid;
        if (!vid) return;
        if (!L) { vid.style.visibility = 'hidden'; return; }
        // Past the end of the footage there is no presenter yet: show nothing
        // (or the stand-in panel), never the last frame held still.
        // (footage that ends a little before its slide does holds its last frame, as the render does: HOST_TAIL_HOLD)
        if (!ins && hostVid.duration && narrAt(t) > hostVid.duration + 3.0) { hostVid.style.visibility = 'hidden'; return; }
        var hostVidSaved = hostVid;
        hostVid = vid;
        var asp = hostVid.videoWidth && hostVid.videoHeight ? hostVid.videoWidth / hostVid.videoHeight : 16 / 9;
        var sw = Math.max(L.w, L.h * asp), over = sw - L.w;
        var focus = HOST_FOCUS[best] ? (+HOST.focus || 0.5) : 0.5;
        var pct = over > 0.5 ? clamp((focus * sw - L.w / 2) / over, 0, 1) * 100 : 50;
        var st = hostVid.style;
        st.visibility = ''; st.left = L.x + 'px'; st.top = L.y + 'px'; st.width = L.w + 'px'; st.height = L.h + 'px';
        st.objectPosition = pct.toFixed(2) + '% 50%';
        // 🔎 Zoom punch: full screen, the picture pushes in for the sentence that carries the point (the render does the same).
        var pz = 1;
        if (!ins && best === 'full' && PUNCH.length) {
            var nt = narrAt(t);
            for (var pi = 0; pi < PUNCH.length; pi++) {
                var pa = PUNCH[pi][0], pb = PUNCH[pi][1];
                if (nt > pa && nt < pb) { pz = 1 + (PUNCH_Z - 1) * Math.min(1, clamp((nt - pa) / PUNCH_R, 0, 1) * clamp((pb - nt) / PUNCH_R, 0, 1)); break; }
            }
        }
        st.transformOrigin = (PUNCH_F[0] * 100) + '% ' + (PUNCH_F[1] * 100) + '%';
        st.transform = pz > 1.0005 ? 'scale(' + pz.toFixed(4) + ')' : '';
        st.borderRadius = (L.r || 0) + 'px';
        st.zIndex = zTop; st.opacity = oTop;
        hostVid = hostVidSaved;
    }
    // 🪄 Words behind the presenter (explainer_behind.py; user, 2026-12-16: "put text that goes behind Roz's head and
    // body ... as an option I can set"). A render lays her cut-out over the caption with ffmpeg. The preview does
    // the same with a small see-through clip of her for the slide: it sits in the slide, over the caption's box
    // only, laid out exactly like the footage under the page and kept in step with it.
    var BEHIND = (HOST && HOST.behind) || {}, BEHIND_PAD = 14, behindOn = {};
    Object.keys(BEHIND).forEach(function (id) {
        var sec = document.getElementById(id), cap = sec && sec.querySelector('.host-say');
        if (cap) cap.classList.add('behind');
    });
    function placeBehind(t, playing) {
        if (MODE !== 'preview') return;
        for (var id in BEHIND) {
            var b = BEHIND[id], sec = document.getElementById(id);
            if (!sec || !b.src) continue;
            var on = sec.classList.contains('on') && hostVid && hostVid.style.visibility !== 'hidden';
            var st = behindOn[id];
            if (!on) { if (st) { st.box.style.display = 'none'; if (!st.vid.paused) st.vid.pause(); } continue; }
            if (!st) {
                var cap = sec.querySelector('.host-say');
                if (!cap) continue;
                var box = document.createElement('div'), inner = document.createElement('div'), vid = document.createElement('video');
                box.style.cssText = 'position:absolute; overflow:hidden; z-index:31; pointer-events:none;';
                inner.style.cssText = 'position:absolute; width:1920px; height:1080px;';
                vid.muted = true; vid.playsInline = true; vid.preload = 'auto'; vid.src = b.src;
                inner.appendChild(vid); box.appendChild(inner); sec.appendChild(box);
                st = behindOn[id] = { box: box, inner: inner, vid: vid, cap: cap };
            }
            // The caption's box, in the slide's own 1920 x 1080 units (the words hold their place while they paint on).
            var x0 = st.cap.offsetLeft - BEHIND_PAD, y0 = st.cap.offsetTop - BEHIND_PAD;
            var w = st.cap.offsetWidth + 2 * BEHIND_PAD, h = st.cap.offsetHeight + 2 * BEHIND_PAD;
            st.box.style.display = 'block';
            st.box.style.left = x0 + 'px'; st.box.style.top = y0 + 'px'; st.box.style.width = w + 'px'; st.box.style.height = h + 'px';
            st.inner.style.left = (-x0) + 'px'; st.inner.style.top = (-y0) + 'px';
            var hs = hostVid.style, vs = st.vid.style;
            vs.position = 'absolute'; vs.left = hs.left; vs.top = hs.top; vs.width = hs.width; vs.height = hs.height;
            vs.objectFit = 'cover'; vs.objectPosition = hs.objectPosition; vs.transformOrigin = hs.transformOrigin; vs.transform = hs.transform;
            if (st.vid.readyState < 1) continue;
            var want = clamp(narrAt(t) - b.n0, 0, st.vid.duration ? st.vid.duration - 0.04 : 1e9);
            if (playing) {
                if (st.vid.paused) { st.vid.currentTime = want; var pr = st.vid.play(); if (pr && pr.catch) pr.catch(function () {}); }
                else if (Math.abs(st.vid.currentTime - want) > 0.12) st.vid.currentTime = want;
            } else {
                if (!st.vid.paused) st.vid.pause();
                if (Math.abs(st.vid.currentTime - want) > 0.03) st.vid.currentTime = want;
            }
        }
    }
    window.__xvBehind = function () { return Object.keys(BEHIND); };
    var HOST_TOP_Z = 835;     // above clips (800), their devices and panes, and the intro / end clips (820)
    // Wall time to narration time: the narration waits during the intro and
    // each video slide, and the presenter's footage keeps the narration's time.
    var GAPS = CFG.gaps || [];
    function narrAt(t) {
        var lag = 0;
        for (var i = 0; i < GAPS.length; i++) {
            var g = GAPS[i];
            if (t >= +g.wall1) lag += +g.dur;
            else if (t > +g.wall0) lag += t - (+g.wall0);
        }
        return t - lag;
    }
    // The narration waits here (a video slide, the intro): the pause it is in, or null.
    function waitingAt(t) {
        for (var i = 0; i < GAPS.length; i++) if (t > +GAPS[i].wall0 && t < +GAPS[i].wall1) return GAPS[i];
        return null;
    }
    var HOST_EXIT = +CFG.host_exit || 0.45;
    // The presenter fades out over her last word before each pause (HOST_FADE_OUT,
    // ending where the narration stops: user, 2026-11-28 "fade out on the final
    // word"; she had started her next sentence before the slide changed). 1 = shown.
    var HOST_FADE = +CFG.host_fade_out || 0.35;
    function hostGapFade(t) {
        for (var i = 0; i < GAPS.length; i++) {
            var w0 = +GAPS[i].wall0, w1 = +GAPS[i].wall1;
            if (t >= w0 && t < w1) return 0;
            if (t >= w0 - HOST_FADE && t < w0) return clamp((w0 - t) / HOST_FADE, 0, 1);
        }
        return 1;
    }
    // New slides' presenter clips (preview): each its own video on its slide's clock
    // (footage time 0 at "at"); the renderer composites the same clip.
    var INS_HOST = (CFG.mode === 'preview' && CFG.host && CFG.host.on && CFG.host.inserts) || [];
    INS_HOST.forEach(function (x) {
        if (!x.src) return;
        var v = document.createElement('video');
        v.muted = true; v.playsInline = true; v.preload = 'auto'; v.src = x.src;
        v.style.cssText = 'position:absolute; left:0; top:0; width:1920px; height:1080px; object-fit:cover; visibility:hidden;';
        stage.insertBefore(v, canvas);
        x.el = v;
    });
    function insHostAt(t) {
        for (var i = 0; i < INS_HOST.length; i++) {
            var x = INS_HOST[i];
            if (x.el && t >= +x.t0 && t < +x.t1) return x;
        }
        return null;
    }
    function syncHost(t, playing) {
        var ins = insHostAt(t);
        INS_HOST.forEach(function (x) { if (x.el && x !== ins && !x.el.paused) x.el.pause(); });
        if (ins) {
            if (hostVid && !hostVid.paused) hostVid.pause();
            var iv = ins.el;
            if (iv.readyState < 1) return;
            var iw = clamp(t - (+ins.at), 0, iv.duration || 1e9);
            if (playing) {
                if (iv.paused) { iv.currentTime = iw; var ip = iv.play(); if (ip && ip.catch) ip.catch(function () {}); }
                else if (Math.abs(iv.currentTime - iw) > 0.3) iv.currentTime = iw;
            } else {
                if (!iv.paused) iv.pause();
                if (Math.abs(iv.currentTime - iw) > 0.04) iv.currentTime = iw;
            }
            return;
        }
        if (!hostVid || hostVid.readyState < 1) return;
        // While the narration waits, the presenter on the slide going out plays on
        // into the pause after her last word (the gap's "run", up to just before
        // her next word), then holds that frame, as in the render. Playing on and
        // seeking back every 0.3 s made her rock back and forth.
        var g = waitingAt(t), want;
        if (g) {
            var run = g.run === undefined || g.run === null ? HOST_EXIT : clamp(+g.run, 0, HOST_EXIT);
            var into = t - (+g.wall0);
            want = narrAt(+g.wall0) + Math.min(into, run);
            if (into >= run) playing = false;
        } else want = narrAt(t);
        want = clamp(want, 0, hostVid.duration ? hostVid.duration - 0.04 : want);
        if (hostVid.duration && want >= hostVid.duration - 0.05) playing = false;      // (her last frame holds)
        if (playing) {
            if (hostVid.paused) {
                hostVid.currentTime = want;
                var pr = hostVid.play();
                if (pr && pr.catch) pr.catch(function () {});
            } else if (Math.abs(hostVid.currentTime - want) > 0.3) hostVid.currentTime = want;
        } else {
            if (!hostVid.paused) hostVid.pause();
            if (Math.abs(hostVid.currentTime - want) > 0.04) hostVid.currentTime = want;
        }
    }

    // Device frames (a laptop or a computer screen around a corner window) are
    // images drawn by the server (local, no extra service). They are in the
    // page from the start so the renderer has decoded them before the first
    // captured frame.
    var slidesEl = document.getElementById('slides');
    // A 3D look lays the slides on a surface in its world: #slides then sits
    // in #surface, and overlays in frame coordinates go next to that instead.
    var slidesTop = slidesEl.parentNode === stage ? slidesEl : slidesEl.parentNode;
    var frameEls = {};
    Object.keys(HOST.frames || {}).forEach(function (name) {
        var g = HOST.frames[name];
        var im = document.createElement('img');
        im.alt = '';
        im.src = g.uri;
        im.style.cssText = 'position:absolute; pointer-events:none; z-index:1; display:none; left:' + g.x
            + 'px; top:' + g.y + 'px; width:' + g.w + 'px; height:' + g.h + 'px;';
        stage.insertBefore(im, slidesTop);
        frameEls[name] = im;
    });
    // A split slide: two framed panes, the slide's behind the slides (it gives
    // the shrunk slide its backing), the clip's above them (the preview plays
    // the clip inside it; the renderer lays the clip into it with ffmpeg).
    function paneEl(z) {
        var d = document.createElement('div');
        d.style.cssText = 'position:absolute; display:none; pointer-events:none; box-sizing:border-box; z-index:' + z + ';';
        return d;
    }
    var paneSlide = paneEl(0), paneClip = paneEl(799);
    // A clip in the middle: the slide's graphics fade out and the background is darkened.
    var paneDim = paneEl(797);
    paneDim.style.cssText += 'left:0; top:0; width:1920px; height:1080px; background:rgba(8, 11, 17, 0.78);';
    if (PANES) { stage.insertBefore(paneSlide, slidesTop); stage.appendChild(paneDim); stage.appendChild(paneClip); }
    // 🎞️ A clip's own frame (explainer_video.CLIP_FRAMES; user, 2026-12-15: "an angled square, different frames"):
    // drawn round the pane the footage fills, turned with it when it is angled.
    function clipFrame(d, c, P) {
        var fr = c && c.frame, turn = c && +c.tilt ? 'rotate(' + (+c.tilt) + 'deg)' : '';
        if (d.__fr !== (fr || '') + turn) { d.__fr = (fr || '') + turn; d.style.transform = turn; d.style.transformOrigin = '50% 50%'; }
        if (!fr) return;
        var r = fr === 'tilt' ? 14 : fr === 'polaroid' ? 16 : fr === 'glow' ? 4 : 0;
        d.style.left = (P[0] - r) + 'px'; d.style.top = (P[1] - r) + 'px';
        d.style.width = (P[2] + 2 * r) + 'px';
        d.style.height = (P[3] + 2 * r + (fr === 'polaroid' ? Math.round(Math.max(54, P[3] * 0.16)) - r : 0)) + 'px';
        d.style.borderRadius = fr === 'glow' ? '20px' : fr === 'bare' ? clipRadius(c) + 'px' : '8px';
        // (✂️ a board's footage cut-out lies on torn paper, edit.js: its white border is that paper's, square and with no shadow of its own)
        if (fr === 'tilt' && c.place === 'tile') { d.style.border = r + 'px solid #f4f5f7'; d.style.borderRadius = '2px'; d.style.boxShadow = 'none'; }
        else if (fr === 'tilt') { d.style.border = r + 'px solid #ffffff'; d.style.boxShadow = '0 26px 60px rgba(0, 0, 0, 0.55), 0 4px 10px rgba(0, 0, 0, 0.35)'; }
        else if (fr === 'polaroid') {
            d.style.border = r + 'px solid #fbfaf6';
            d.style.borderBottomWidth = Math.round(Math.max(54, P[3] * 0.16)) + 'px';
            d.style.boxShadow = '0 22px 50px rgba(0, 0, 0, 0.5), 0 3px 8px rgba(0, 0, 0, 0.3)';
        } else if (fr === 'glow') {
            d.style.border = r + 'px solid var(--gold)';
            d.style.boxShadow = '0 0 34px 6px color-mix(in srgb, var(--gold) 55%, transparent), 0 0 90px 12px color-mix(in srgb, var(--gold) 26%, transparent)';
        } else { d.style.border = 'none'; d.style.boxShadow = '0 24px 60px rgba(0, 0, 0, 0.5)'; }
    }
    function boxPane(d, P, fill, o, flat) {
        // flat: a clip in a half runs to the frame's edges (no ring, no corners, no shadow).
        var r = flat ? 0 : PANES.ring;
        d.style.left = (P[0] - r) + 'px'; d.style.top = (P[1] - r) + 'px';
        d.style.width = (P[2] + 2 * r) + 'px'; d.style.height = (P[3] + 2 * r) + 'px';
        d.style.border = flat ? 'none' : r + 'px solid #3a4862';
        d.style.borderRadius = flat ? '0' : (PANES.radius + r) + 'px';
        d.style.background = fill;
        d.style.boxShadow = flat ? 'none' : '8px 10px 0 rgba(0, 0, 0, 0.38)';     // the deck's hard edge of depth
        d.style.opacity = o >= 1 ? '' : o.toFixed(3);
        d.style.display = 'block';
    }
    // Pictures in a spot of their own: framed like a clip's pane, whole (the
    // box has the picture's shape), coming in with their slide (a rise out of
    // a blur, as a clip does) and going with it. Under the clips (800).
    var picLayer = document.createElement('div');
    picLayer.style.cssText = 'position:absolute; left:0; top:0; width:1920px; height:1080px; pointer-events:none; z-index:790;';
    stage.appendChild(picLayer);
    var PIC_EL = {};
    Object.keys(SPOT_PIC).forEach(function (sid) {
        var p = SPOT_PIC[sid], uri = ((CFG.photos || {})[sid] || {}).pic, B = p.box;
        if (!uri || !Array.isArray(B)) return;
        var full = p.spot === 'full', r = PANES ? PANES.ring : 4, rad = PANES ? PANES.radius : 18;
        var d = document.createElement('div');
        d.className = 'spot-pic';
        d.style.cssText = 'position:absolute; display:none; box-sizing:border-box; overflow:hidden; background:#000; '
            + (full ? 'left:' + B[0] + 'px; top:' + B[1] + 'px; width:' + B[2] + 'px; height:' + B[3] + 'px;'
                : 'left:' + (B[0] - r) + 'px; top:' + (B[1] - r) + 'px; width:' + (B[2] + 2 * r) + 'px; height:' + (B[3] + 2 * r)
                  + 'px; border:' + r + 'px solid #3a4862; border-radius:' + (rad + r) + 'px; box-shadow:8px 10px 0 rgba(0, 0, 0, 0.38);');
        var img = document.createElement('img');
        img.alt = '';
        img.decoding = 'sync';
        img.src = uri;
        img.style.cssText = 'display:block; width:100%; height:100%; object-fit:contain;' + (full ? '' : ' border-radius:' + rad + 'px;');
        // 🖼️ Its frame (user, 2026-12-15: "an angled square, different frames"). The picture stays whole in each.
        var FR = !full && p.frame ? p.frame : '', left = B[0] + B[2] / 2 < 960, turn = 0;
        if (FR) {
            var base = 'position:absolute; display:none; box-sizing:border-box; overflow:hidden; left:' + B[0] + 'px; top:' + B[1] + 'px; width:' + B[2] + 'px; height:' + B[3] + 'px; ';
            img.style.borderRadius = '0';
            d.className = 'spot-pic spot-pic-' + FR;
            if (FR === 'tilt') {
                turn = left ? -4 : 4;
                d.style.cssText = base + 'background:#ffffff; border:14px solid #ffffff; border-radius:10px; box-shadow:0 26px 60px rgba(0, 0, 0, 0.55), 0 4px 10px rgba(0, 0, 0, 0.35);';
            } else if (FR === 'polaroid') {
                turn = left ? -2.5 : 2.5;
                d.style.cssText = base + 'background:#fbfaf6; border:16px solid #fbfaf6; border-bottom-width:' + Math.round(Math.max(54, B[3] * 0.16)) + 'px; border-radius:6px; box-shadow:0 22px 50px rgba(0, 0, 0, 0.5), 0 3px 8px rgba(0, 0, 0, 0.3);';
            } else if (FR === 'taped') {
                turn = left ? 2 : -2;
                d.style.cssText = base + 'overflow:visible; background:#ffffff; border:12px solid #ffffff; border-radius:4px; box-shadow:0 18px 44px rgba(0, 0, 0, 0.5);';
                [['left:-30px; top:-22px; transform:rotate(-38deg);'], ['right:-30px; top:-22px; transform:rotate(38deg);']].forEach(function (pos) {
                    var tape = document.createElement('i');
                    tape.style.cssText = 'position:absolute; width:120px; height:38px; background:rgba(245, 232, 180, 0.86); box-shadow:0 2px 6px rgba(0, 0, 0, 0.3); z-index:2; ' + pos[0];
                    d.appendChild(tape);
                });
            } else if (FR === 'glow') {
                d.style.cssText = base + 'background:#000; border:4px solid var(--gold); border-radius:20px; box-shadow:0 0 34px 6px color-mix(in srgb, var(--gold) 55%, transparent), 0 0 90px 12px color-mix(in srgb, var(--gold) 26%, transparent);';
                img.style.borderRadius = '15px';
            } else if (FR === 'bare') {
                d.style.cssText = base + 'background:transparent; border-radius:18px; box-shadow:0 24px 60px rgba(0, 0, 0, 0.5);';
            } else if (FR === 'circle') {
                var side = Math.min(B[2], B[3]);
                d.style.cssText = 'position:absolute; display:none; box-sizing:border-box; overflow:hidden; left:' + (B[0] + (B[2] - side) / 2) + 'px; top:' + (B[1] + (B[3] - side) / 2)
                    + 'px; width:' + side + 'px; height:' + side + 'px; background:#000; border:10px solid #ffffff; border-radius:50%; box-shadow:0 22px 54px rgba(0, 0, 0, 0.5);';
                img.style.objectFit = 'cover';
            }
            if (turn) d.__turn = 'rotate(' + turn + 'deg)';
        }
        var dev = p.device && Array.isArray(p.outer) ? (CFG.pic_devices || {})[p.device] : null;
        if (dev) {
            // On the corner laptop or computer (user, 2026-12-15): the picture whole on the device's screen,
            // the device drawn around it (its screen area is see-through, so it goes on top).
            var O = p.outer;
            d.style.cssText = 'position:absolute; display:none; left:' + O[0] + 'px; top:' + O[1] + 'px; width:' + O[2] + 'px; height:' + O[3] + 'px;';
            var scr = document.createElement('div');
            scr.className = 'spot-pic-screen';
            scr.style.cssText = 'position:absolute; overflow:hidden; background:#05070b; left:' + (B[0] - O[0]) + 'px; top:' + (B[1] - O[1])
                + 'px; width:' + B[2] + 'px; height:' + B[3] + 'px; border-radius:' + (p.radius || 0) + 'px;';
            img.style.cssText = 'display:block; width:100%; height:100%; object-fit:contain;';
            scr.appendChild(img);
            d.appendChild(scr);
            var frame = document.createElement('img');
            frame.alt = '';
            frame.decoding = 'sync';
            frame.src = dev.uri;
            frame.style.cssText = 'position:absolute; left:0; top:0; width:100%; height:100%;';
            d.appendChild(frame);
        } else d.appendChild(img);
        picLayer.appendChild(d);
        PIC_EL[sid] = d;
    });
    function placePicture(s, o, t, on) {
        var d = PIC_EL[s.el.id];
        if (!d) return;
        if (!(o > 0.001)) return;
        on[s.el.id] = 1;
        var e = clamp((t - s.t0) / (+ENTER[0] || 0.7), 0, 1), k = 1 - Math.pow(1 - e, 3);
        var dy = (1 - k) * (+ENTER[1] || 0), blur = (1 - k) * (+ENTER[2] || 0);
        d.style.display = 'block';
        d.style.opacity = o * k >= 0.999 ? '' : (o * k).toFixed(3);
        var grow = driftOf(s, t);          // (zero dead frames: the picture comes slowly closer while it is up)
        d.style.transform = ((dy > 0.05 ? 'translateY(' + dy.toFixed(2) + 'px) ' : '') + (d.__turn || '')
            + (grow > 1.0002 ? ' scale(' + grow.toFixed(4) + ')' : '')).trim();
        d.style.filter = blur > 0.05 ? 'blur(' + blur.toFixed(2) + 'px)' : '';
    }
    // A presenter in a small or tall spot is on top of the slide too: the slides
    // and the pictures leave her window open (the renderer lays her under the page).
    function holePath(L) {
        var x = L.x, y = L.y, w = L.w, h = L.h, r = Math.min(L.r || 0, w / 2, h / 2);
        return "path(evenodd, 'M0 0H1920V1080H0Z M" + (x + r) + ' ' + y + 'H' + (x + w - r)
            + (r ? 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w) + ' ' + (y + r) : '') + 'V' + (y + h - r)
            + (r ? 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w - r) + ' ' + (y + h) : '') + 'H' + (x + r)
            + (r ? 'A' + r + ' ' + r + ' 0 0 1 ' + x + ' ' + (y + h - r) : '') + 'V' + (y + r)
            + (r ? 'A' + r + ' ' + r + ' 0 0 1 ' + (x + r) + ' ' + y : '') + "Z')";
    }
    function cutFloatingHost(holes) {
        var best = null, bo = 0.02;
        for (var n in holes) if (HOST_FLOAT[n] && holes[n] > bo) { bo = holes[n]; best = n; }
        var cp = best && LAYOUTS[best] ? holePath(LAYOUTS[best]) : '';
        if (slidesTop.__cp === cp) return;
        slidesTop.__cp = cp;
        slidesTop.style.clipPath = cp;
        picLayer.style.clipPath = cp;
        if (artRoot) artRoot.style.clipPath = cp;
    }
    // A clip on a computer or laptop: the device shows while the clip plays.
    var clipDevEls = {};
    Object.keys(CDEV).forEach(function (name) {
        var g = CDEV[name], im = document.createElement('img');
        im.alt = '';
        im.src = g.uri;
        im.style.cssText = 'position:absolute; pointer-events:none; z-index:798; display:none; left:' + g.x
            + 'px; top:' + g.y + 'px; width:' + g.w + 'px; height:' + g.h + 'px;';
        stage.appendChild(im);
        clipDevEls[name] = im;
    });
    // 1 on the clip's slide; after it, fading out across a stylized transition
    // into the next slide (the renderer's fade=out over the same stretch).
    function clipFade(c, t) {
        if (!c || t < +c.t1) return 1;
        var extra = window.XVFx ? XVFx.clipExtra(c, slides) : 0;
        return extra > 0.02 ? clamp(1 - (t - +c.t1) / extra, 0, 1) : 0;
    }
    function placeClipDevice(t) {
        var c = clipAt(t) || clipTail(t), on = deviceOf(c) ? c.place : '', o = clipFade(c, t) * clipAnim(c, t).o;
        Object.keys(clipDevEls).forEach(function (name) {
            var im = clipDevEls[name], show = name === on && o > 0;
            im.style.display = show ? 'block' : 'none';
            im.style.opacity = show && o < 1 ? o.toFixed(3) : '';
        });
    }
    // SP: the pane the most visible shrunk slide is in (so: its backing), at opacity so.
    // The slides that play as 3D scenes (scene3d.js draws them in their boxes).
    var SCENE3D = {};
    (((CFG.film || {}).scenes) || []).forEach(function (sc) { if (sc && sc.id) SCENE3D[sc.id] = 1; });
    // 🎬 A free 3D scene (freescene.js) stands in for its slide the same way: no pane behind it, no layout check of its flat drawing.
    (CFG.free || []).forEach(function (f) { if (f && f.id) (f.slides || [f.id]).forEach(function (id) { SCENE3D[id] = 1; }); });
    function placePanes(c, o, t, SP, so) {
        if (!PANES) return;
        if (SP && so > 0) boxPane(paneSlide, SP, 'var(--bg)', so);
        else paneSlide.style.display = 'none';
        if (!c || o <= 0) { paneClip.style.display = 'none'; paneDim.style.display = 'none'; return; }
        var an = clipAnim(c, t), f = t >= +c.t0 ? clipFade(c, t) * an.o : 0;
        var CP = clipPane(c);
        // The clip's frame rises into place with it (the render lays the clip into it the same way).
        if (f > 0 && CP) {
            boxPane(paneClip, an.dy > 0.05 ? [CP[0], CP[1] + an.dy, CP[2], CP[3]] : CP, (c.fill && c.bg) || '#000', f, clipRadius(c) === 0);
            clipFrame(paneClip, c, an.dy > 0.05 ? [CP[0], CP[1] + an.dy, CP[2], CP[3]] : CP);
        }
        else paneClip.style.display = 'none';
        // Large or medium in the middle: the background darkens behind it.
        var mid = !SLIDE_SPOT[c.slide] && PANES.slide && PANES.slide[c.place] === null;
        var dim = mid ? Math.min(o, f) : 0;
        paneDim.style.display = dim > 0 ? 'block' : 'none';
        paneDim.style.opacity = dim >= 1 ? '' : dim.toFixed(3);
    }
    function placeFrame(frame, opacity) {
        Object.keys(frameEls).forEach(function (name) {
            var im = frameEls[name];
            var on = !!(frame && HOST.frames[name] === frame && opacity > 0);
            im.style.display = on ? 'block' : 'none';
            if (on) im.style.opacity = opacity >= 1 ? '' : (+opacity).toFixed(3);
            im.style.zIndex = on ? String(HOST_TOP_Z - 1) : '1';     // the device sits on top with its presenter
        });
    }

    // ---- slides
    var slides = Array.prototype.map.call(document.querySelectorAll('#slides > section.slide'), function (el, i) {
        return { el: el, i: i, t0: +el.dataset.t0, t1: +el.dataset.t1, kind: el.dataset.kind || 'slide',
                 hud: el.dataset.hud !== 'off', sidx: +el.dataset.sidx, label: el.dataset.slabel || '',
                 tracker: el.dataset.tracker || '',
                 // A 3D look moves its world on this change (scene3d.js) and the slide simply swaps.
                 trans: window.XVBoard && XVBoard.worldMoves && XVBoard.worldMoves[el.id] ? 'cut' : (el.dataset.transition || 'push'),
                 host: HOST.on && LAYOUTS[el.dataset.host] ? el.dataset.host : '', frame: el.dataset.frame || '',
                 newSlide: el.dataset.newslide === '1',      // a new slide: its presenter speaks in the pause
                 items: [], cams: [], prepped: false };
    });
    if (window.XVFx) XVFx.prepare(slides);
    // Hidden scenes in a render (CFG.joins: each hidden stretch [from, to] on the video's clock). The last slide
    // before a stretch is the old picture of the effect the scene after it comes in with: it stays, as it stood
    // at its end, while that effect plays (s.jn: where the stretch ends). Without it the effect played over the
    // bare backdrop or over black, and its grain showed there as static (user, 2026-12-09, of a 4K final).
    (CFG.joins || []).forEach(function (j) {
        slides.forEach(function (s) { if (Math.abs(s.t1 - (+j[0])) < 0.08) s.jn = +j[1]; });
    });
    function endsAt(s, x) { return Math.abs(s.t1 - x) < 0.08 || (s.jn != null && Math.abs(s.jn - x) < 0.08); }
    // The channel's photo in the channel card of the subscribe slide (in place of its initials).
    if (CFG.channel_photo) Array.prototype.forEach.call(document.querySelectorAll('#slides .sub-av'), function (e) {
        e.style.backgroundImage = 'url("' + CFG.channel_photo + '")';
        e.classList.add('has-photo');
    });
    // ---- The flat slide on screen at t, for the 3D world's backdrop behind it (scene3d.js backdropAt): null
    // when the frame is a 3D scene, the movie screen, a full-frame presenter or no slide at all. `deep` says
    // the slide fills the frame and some of its words lie straight on the background (no card behind them):
    // the backdrop is then much darker, so those words read as they did on the dark face.
    // 🪟 Glass panels (user, 2026-12-10): on a dark deck the panel colours are see-through (design.css
    // body.glass) and each outermost panel of a slide frosts what is behind it. A panel is anything whose
    // background is one of the two panel colours: the app's cards and chips, and a slide's own boxes.
    var GLASS = false, GLASS_BG = null, GLASSED = {};
    (function () {
        var m = String(CFG.surface || '#090c12').match(/^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
        var lum = m ? (0.299 * parseInt(m[1], 16) + 0.587 * parseInt(m[2], 16) + 0.114 * parseInt(m[3], 16)) / 255 : 0;
        GLASS = CFG.glass !== false && lum < 0.4 && !!document.body;     // (a light deck keeps its solid cards)
        if (GLASS) document.body.classList.add('glass');
        // The cards over a 3D scene are glass whatever the slides lie on (explainer_styles.py, glass3d).
        if (CFG.glass3d !== false && document.body) document.body.classList.add('glass3d');
        if (CFG.hud_label === false && document.body) document.body.classList.add('no-hud-label');   // no section label on top
    })();
    function glassMark(s) {
        if (!GLASS || GLASSED[s.el.id]) return;
        GLASSED[s.el.id] = 1;
        if (!GLASS_BG) {
            GLASS_BG = {};
            ['--panel', '--panel-2'].forEach(function (v) {
                var probe = document.createElement('div');
                probe.style.cssText = 'position:absolute; visibility:hidden; background:var(' + v + ')';
                document.body.appendChild(probe);
                GLASS_BG[getComputedStyle(probe).backgroundColor] = 1;
                document.body.removeChild(probe);
            });
        }
        var all = s.el.querySelectorAll('*');
        for (var i = 0; i < all.length; i++) {
            var e = all[i];
            if (e.ownerSVGElement || /^(svg|style|script)$/i.test(e.tagName)) continue;
            if (!GLASS_BG[getComputedStyle(e).backgroundColor]) continue;
            if (e.parentElement && e.parentElement.closest('.xv-glass')) continue;       // inside a panel: its blur serves
            e.classList.add('xv-glass');
        }
    }
    window.__xvGlass = function () { return GLASS; };
    var BARE = {};
    function slideBare(s) {
        var id = s.el.id;
        if (BARE[id] != null) return BARE[id];
        glassMark(s);
        var bare = false, n = 0;
        var walker = document.createTreeWalker(s.el, NodeFilter.SHOW_TEXT, null);
        while (!bare && n < 400 && walker.nextNode()) {
            var node = walker.currentNode, e = node.parentElement;
            if (!/\S/.test(node.nodeValue || '') || !e || /^(style|script|title|desc)$/i.test(e.tagName)) continue;
            n++;
            var backed = false;
            for (var a = e; a && a !== s.el; a = a.parentElement) {
                var cs = getComputedStyle(a);
                if (cs.display === 'none' || cs.visibility === 'hidden') { backed = true; break; }      // (not shown: it does not count)
                var m = (cs.backgroundColor || '').match(/rgba?\(([^)]+)\)/);
                var alpha = m ? (m[1].split(',')[3] === undefined ? 1 : +m[1].split(',')[3]) : 0;
                if (alpha > 0.5 || (cs.backgroundImage && cs.backgroundImage !== 'none')) { backed = true; break; }
                if (a.classList.contains('xv-glass')) { backed = true; break; }      // (words on a glass panel are on a panel)
            }
            if (!backed) bare = true;
        }
        return (BARE[id] = bare);
    }
    window.__xvBackdropFor = function (t) {
        var on = null;
        for (var i = 0; i < slides.length; i++) {
            var s = slides[i];
            if (s.t0 > t + 0.001) break;
            if (t < s.t1) on = s;
        }
        if (!on || SCENE3D[on.el.id] || CINEMA[on.el.id] || on.host === 'full' || BROLL[on.el.id]) return null;
        var pane = window.__xvSlidePane(on.el.id);
        if (SLIDE_COVER[on.el.id]) pane = null;     // (tall in a half: no card behind it, the faded scene as behind a full slide)
        // (a slide made for the faded scene, class scene-back: its words are on its own panels)
        return { id: on.el.id, pane: pane, deep: runDeep(on) };
    };
    // How dark the backdrop is under a slide is one answer for the whole run of flat slides that share it
    // (the slides between two 3D scenes): it went darker in the middle of a list when the list's next slide
    // had bare words and the one before had not (user, 2026-12-09: "the first image background goes darker
    // as in the second image"). Much darker for all of them when one of them needs it.
    function flatBack(s) { return !!s && !SCENE3D[s.el.id] && !CINEMA[s.el.id] && s.host !== 'full' && !BROLL[s.el.id]; }
    function deepAlone(s) {
        var pane = window.__xvSlidePane(s.el.id);
        if (SLIDE_COVER[s.el.id]) pane = null;
        return !pane && !s.el.classList.contains('scene-back') && slideBare(s);
    }
    var RUN_DEEP = {};
    function runDeep(on) {
        if (RUN_DEEP[on.el.id] != null) return RUN_DEEP[on.el.id];
        var a = on.i, b = on.i, k, deep = false;
        while (a > 0 && flatBack(slides[a - 1]) && Math.abs(slides[a - 1].t1 - slides[a].t0) < 0.08) a--;
        while (b < slides.length - 1 && flatBack(slides[b + 1]) && Math.abs(slides[b + 1].t0 - slides[b].t1) < 0.08) b++;
        for (k = a; k <= b && !deep; k++) deep = deepAlone(slides[k]);
        for (k = a; k <= b; k++) RUN_DEEP[slides[k].el.id] = deep;
        return deep;
    }

    // Photos the user uploaded for a slide's photo spots. Each fills its spot
    // (cropped to the spot, never squashed), comes into focus over about a
    // second, then pushes in slowly for as long as the slide is up.
    var PHOTOS = CFG.photos || {};
    slides.forEach(function (s) {
        s.photos = [];
        s.pics = [];
        var mine = PHOTOS[s.el.id];
        if (!mine) return;
        // A picture the user added (a screenshot, a chart): its spot has its
        // shape, so it shows whole and sharp, never cropped or blurred.
        // In a spot of its own it shows over the slide instead (placePictures), and the slide's spot is hidden.
        if (mine.pic && SPOT_PIC[s.el.id]) Array.prototype.forEach.call(s.el.querySelectorAll('.pic-spot'), function (spot) {
            spot.style.visibility = 'hidden';
        });
        else if (mine.pic) Array.prototype.forEach.call(s.el.querySelectorAll('.pic-spot'), function (spot) {
            var fill = document.createElement('div');
            fill.className = 'pic-fill';
            var img = document.createElement('img');
            img.alt = '';
            img.decoding = 'sync';
            img.src = mine.pic;
            fill.appendChild(img);
            spot.insertBefore(fill, spot.firstChild);
            spot.classList.add('has-pic');
            s.pics.push(img);
        });
        Array.prototype.forEach.call(s.el.querySelectorAll('.photo-spot'), function (spot, n) {
            var uri = mine[String(n)];
            if (!uri) return;
            var fill = document.createElement('div');
            fill.className = 'photo-fill';
            var img = document.createElement('img');
            img.alt = '';
            img.decoding = 'sync';
            img.src = uri;
            fill.appendChild(img);
            spot.insertBefore(fill, spot.firstChild);
            spot.classList.add('has-photo');
            s.photos.push(img);
        });
    });
    // ---- ✂️ Quote slides with the speaker cut out of their photo (explainer_cutout.py; user, 2026-12-15: "have
    // more style with the quotes and pictures of those quoting", with a frame of a cut-out speaker beside a
    // quote in big capitals). The cut-out, with its white outline, slides up from the bottom right; the quote
    // is on the left in big capitals; each word comes on as it is spoken; the words that carry the point are
    // in the accent colour (the writer's <em>, else the longest words). Every frame is a function of t.
    var CUTS = CFG.cutouts || {}, CUT_SLIDES = [];
    var CUT_STOP = /^(the|and|that|this|with|from|have|will|they|them|their|there|what|when|were|been|would|could|should|about|which|because|into|than|then|your|our|you|for|are|was|not|but|all|can|its|his|her|she|him|has|had|who|how|why|just|very|really|actually|going|being|those|these|some|more|most|also|over|only|even|much|many|such|does|did|done|here|every|other)$/;
    function cutNorm(w) { return String(w || '').toLowerCase().replace(/[^a-z0-9]+/g, ''); }
    slides.forEach(function (s) {
        var c = CUTS[s.el.id], split = s.el.querySelector('.quote-split'), bq = split && split.querySelector('blockquote');
        if (!c || !c.src || !split || !bq) return;
        s.el.classList.add('qs-cutout');
        var k = Math.min(830 / c.h, 760 / c.w), w = Math.round(c.w * k), h = Math.round(c.h * k);
        var im = document.createElement('img');
        im.className = 'qs-person';
        im.alt = '';
        im.decoding = 'sync';
        im.src = c.src;
        im.style.width = w + 'px';
        im.style.height = h + 'px';
        split.appendChild(im);
        // The quote, word by word (the writer's <em> words are the key ones).
        var words = [], marked = false;
        (function walk(node, key) {
            Array.prototype.slice.call(node.childNodes).forEach(function (ch) {
                if (ch.nodeType === 3) {
                    var frag = document.createDocumentFragment();
                    String(ch.nodeValue).split(/(\s+)/).forEach(function (piece) {
                        if (!piece) return;
                        if (/^\s+$/.test(piece)) { frag.appendChild(document.createTextNode(' ')); return; }
                        var sp = document.createElement('span');
                        sp.className = 'qw' + (key ? ' key' : '');
                        sp.textContent = piece;
                        frag.appendChild(sp);
                        words.push({ el: sp, n: cutNorm(piece), key: key, t: null });
                        if (key) marked = true;
                    });
                    node.replaceChild(frag, ch);
                } else if (ch.nodeType === 1) walk(ch, key || /^(EM|STRONG|B|MARK)$/.test(ch.tagName));
            });
        })(bq, false);
        if (!words.length) return;
        if (!marked) {
            var pick = words.filter(function (x) { return x.n.length >= 4 && !CUT_STOP.test(x.n); })
                .sort(function (a, b) { return b.n.length - a.n.length; }).slice(0, Math.max(1, Math.min(4, Math.round(words.length * 0.2))));
            pick.forEach(function (x) { x.key = true; x.el.className = 'qw key'; });
        }
        var n = words.length;
        bq.classList.add(n <= 9 ? 'q-xl' : n <= 16 ? 'q-l' : n <= 26 ? 'q-m' : n <= 36 ? 'q-s' : 'q-xs');
        // When each word is spoken: the quote's words found in order in the slide's narration.
        var tq = parseFloat(bq.getAttribute('data-t'));
        if (!isFinite(tq)) tq = s.t0 + 0.4;
        bq.removeAttribute('data-anim');                // (the words bring the quote on, not one move of the whole block)
        var said = (c.words || []).map(function (x) { return [cutNorm(x[0]), +x[1]]; }).filter(function (x) { return x[0]; });
        var from = 0;
        for (var a = 0; a < said.length; a++) { if (said[a][1] >= tq - 0.6 && said[a][0] === words[0].n) { from = a; break; } }
        words.forEach(function (x) {
            for (var j = from; j < Math.min(said.length, from + 7); j++) {
                if (said[j][0] === x.n) { x.t = said[j][1]; from = j + 1; return; }
            }
        });
        var found = words.filter(function (x) { return x.t != null; }).length;
        if (found < Math.max(2, n * 0.5)) {              // the narration reads other words: spread them over the slide
            var span = Math.max(1, s.t1 - 0.5 - tq);
            words.forEach(function (x, i) { x.t = tq + span * i / n; });
        } else {
            words.forEach(function (x, i) {              // a word that was not found comes on between its neighbours
                if (x.t != null) return;
                var p = i - 1, q = i + 1;
                while (q < n && words[q].t == null) q++;
                var ta = p >= 0 ? words[p].t : tq, tb = q < n ? words[q].t : ta + 0.3 * (q - p);
                x.t = ta + (tb - ta) / (q - p);
            });
        }
        CUT_SLIDES.push({ s: s, im: im, h: h, words: words });
    });
    var PLAY_RATE = 1;              // ⏩ the preview's speed (1, 1.25, 1.5, 2): set by the page that plays it
    var CUT_RISE = 0.5;             // seconds the speaker takes to come up (user, 2026-12-23: "faster and snappier on the bounce"; was 0.95)
    function placeCutouts(t) {
        for (var i = 0; i < CUT_SLIDES.length; i++) {
            var q = CUT_SLIDES[i], s = q.s;
            if (t < s.t0 - 1.5 || t > s.t1 + 1.5) continue;
            // (no overshoot: a cut-out that rises past its place shows its cut lower edge)
            // Eased at both ends (user, 2026-12-16: "have the animation that comes up use easing"): it starts
            // slowly, gathers pace, and settles into place with a small turn upright; it never jumps into motion
            // and never stops dead.
            var u = clamp((t - s.t0 - 0.1) / CUT_RISE, 0, 1), e = u * u * u * (u * (u * 6 - 15) + 10);
            var settle = 1 - Math.pow(1 - clamp((t - s.t0 - 0.1) / (CUT_RISE * 1.25), 0, 1), 3);
            q.im.style.transformOrigin = '50% 100%';
            // (and grows a little from its foot while the slide is up: zero dead frames, 2026-12-20)
            // A slight bounce as it lands (user, 2026-12-23: "needs to slide up with a slight bounce and ease like the
            // other animations"). It cannot rise past its place (its cut lower edge would show), so the bounce is a
            // stretch from its foot: it lands a little tall, dips a little short, and settles. Two small swings.
            var v = (t - s.t0 - 0.1 - CUT_RISE * 0.8) / 0.3, b = v > 0 && v < 1.8 ? 0.07 * Math.exp(-3.0 * v) * Math.sin(v * Math.PI * 2.2) : 0;
            var dr = driftOf(s, t);
            q.im.style.transform = 'translateY(' + ((1 - e) * (q.h + 60)).toFixed(1) + 'px) rotate(' + ((1 - settle) * -3.2).toFixed(2) + 'deg) scale('
                + (dr * (1 - b * 0.35)).toFixed(4) + ',' + (dr * (1 + b)).toFixed(4) + ')';
            for (var j = 0; j < q.words.length; j++) {
                var w = q.words[j], a = clamp((t - w.t + 0.05) / 0.16, 0, 1);
                w.el.style.opacity = (0.16 + 0.84 * a).toFixed(3);
            }
        }
    }
    // ---- ⚡ Punch lines (explainer_punchline.py; user, 2026-12-15: "if there is not a visual being animated or drawn
    // you can just have the caption of the scripts being read in stylized words on the screen from time to
    // time ... Not very often but when there is a punchy dialog to read"). A line plays only where nothing on
    // its slide comes in while it is spoken, and not on a slide that plays a clip, a picture in a spot or a
    // quote. The frame dims a little; the sentence stands in big capitals, each word on as it is said.
    var PUNCH = [], punchEl = null, punchNow = -1;
    (function () {
        var raw = CFG.punch_lines || [];
        if (!raw.length) return;
        var scenes3d = {};
        (((CFG.film || {}).scenes) || []).forEach(function (sc) { scenes3d[sc.id] = sc; });
        raw.forEach(function (p) {
            var s = null;
            for (var i = 0; i < slides.length; i++) { if (slides[i].el.id === p.slide) { s = slides[i]; break; } }
            if (!s || !p.words || !p.words.length) return;
            if (CLIP_BY_SLIDE[p.slide] || SPOT_PIC[p.slide] || s.el.querySelector('.quote-split, .quote, blockquote, video, .chatui')) return;
            // Busy: something comes in (or goes out) on the slide while the line is being spoken. A thing that
            // is already there, and one still settling from just before, do not count.
            var a = +p.t0 - 0.3, b = +p.t1 - 0.25, busy = false;
            try { prep(s); } catch (e) { return; }
            if (!scenes3d[p.slide]) {
                (s.items || []).forEach(function (it) {
                    if (!it.loop && +it.t > a && +it.t < b) busy = true;
                    if (it.tout != null && +it.tout > a && +it.tout < b) busy = true;
                });
            } else {
                (scenes3d[p.slide].objects || []).forEach(function (o) {
                    if (+o.t > a && +o.t < b) busy = true;
                    (o.moves || []).forEach(function (mv) { if (+mv.t > a && +mv.t < b) busy = true; });
                });
            }
            if (busy) return;
            var words = p.words.map(function (w) { return { text: String(w[0]), n: cutNorm(w[0]), t: +w[1], key: false }; });
            words.filter(function (x) { return (x.n.length >= 4 && !CUT_STOP.test(x.n)) || /\d/.test(x.n); })
                .sort(function (x, y) { return (/\d/.test(y.n) ? 99 : y.n.length) - (/\d/.test(x.n) ? 99 : x.n.length); })
                .slice(0, Math.max(1, Math.min(3, Math.round(words.length * 0.3)))).forEach(function (x) { x.key = true; });
            PUNCH.push({ t0: +p.t0, t1: +p.t1, words: words, slide: p.slide, score: +p.score || 0 });
        });
        // Not often: the punchiest of the lines that may play, far apart (explainer_punchline.pick does the same).
        var lim = CFG.punch_limits || { most: 4, gap: 38 }, kept = [];
        PUNCH.slice().sort(function (x, y) { return (y.score - x.score) || (x.t0 - y.t0); }).forEach(function (c) {
            if (kept.length >= lim.most) return;
            if (kept.every(function (q) { return Math.abs(c.t0 - q.t0) >= lim.gap; })) kept.push(c);
        });
        PUNCH = kept.sort(function (x, y) { return x.t0 - y.t0; });
        if (!PUNCH.length) return;
        punchEl = document.createElement('div');
        punchEl.id = 'xv-punch';
        punchEl.innerHTML = '<div class="pl-veil"></div><div class="pl-line"></div>';
        stage.appendChild(punchEl);
    })();
    window.__xvPunch = function () { return PUNCH.map(function (p) { return { slide: p.slide, t0: p.t0, t1: p.t1, text: p.words.map(function (w) { return w.text; }).join(' ') }; }); };
    // 🖌️ Words over the presenter paint on as she says them (explainer_hostsay.py gives each word its second):
    // a wipe from the left with a small rise, one word after the other; a message bubble pops in first, then
    // its words paint the same way. Every frame is set from t alone.
    // ---- 🔢 A countdown's numbers (CFG.countdown, explainer_countdown.payload; user, 2026-12-27: "a large number
    // that is put on top of the whole scene that is animated when the narration says the number for each
    // item"). The number comes down to its size with a slight bounce as "Number ten" is said, holds, and leaves.
    // Over everything on the stage, whatever the scene is. Every frame is a function of t.
    var COUNT = (CFG.countdown || []).map(function (c) { return { n: +c.n, t: +c.t }; }).filter(function (c) { return c.n > 0 && isFinite(c.t); });
    var countCv = null, countDy = 0;
    var countEl = null, countNow = -1, COUNT_LEAD = 0.1, COUNT_IN = 0.6, COUNT_HOLD = 1.55, COUNT_OUT = 0.42;
    function placeCount(t) {
        if (!COUNT.length || !stage) return;
        if (!countEl) {
            countEl = document.createElement('div');
            countEl.id = 'xv-count';
            countEl.innerHTML = '<div class="cn-veil"></div><div class="cn-num"><span class="cn-hash">#</span><span class="cn-n"></span></div>';
            stage.appendChild(countEl);
        }
        var k = -1;
        for (var i = 0; i < COUNT.length; i++) { if (t >= COUNT[i].t - COUNT_LEAD && t < COUNT[i].t + COUNT_HOLD + COUNT_OUT) { k = i; break; } }
        if (k < 0) { if (countNow !== -1) { countEl.style.display = 'none'; countNow = -1; } return; }
        var c = COUNT[k], num = countEl.lastChild;
        if (countNow !== k) {
            countNow = k;
            num.lastChild.textContent = String(c.n);
            num.className = 'cn-num' + (c.n >= 10 ? ' two' : '');
            countEl.style.display = 'block';
            // The digits' own ink goes on the middle of the frame (user, 2026-12-27: "too high up on screen"):
            // a font sets its digits above the middle of the line, more so in a condensed face. Measured, not guessed.
            countDy = 0;
            try {
                var cs = window.getComputedStyle(num), fs = parseFloat(cs.fontSize) || 0, lh = parseFloat(cs.lineHeight) || fs;
                var cx = (countCv || (countCv = document.createElement('canvas'))).getContext('2d');
                cx.font = cs.fontStyle + ' ' + cs.fontWeight + ' ' + fs + 'px ' + cs.fontFamily;
                var mt = cx.measureText(String(c.n));
                var fa = mt.fontBoundingBoxAscent, fd = mt.fontBoundingBoxDescent;
                if (isFinite(fa) && isFinite(fd) && isFinite(mt.actualBoundingBoxAscent)) {
                    var base = (lh - (fa + fd)) / 2 + fa;                                   // the baseline, from the top of the line
                    var ink = base - (mt.actualBoundingBoxAscent - mt.actualBoundingBoxDescent) / 2;   // the middle of the digits
                    countDy = lh / 2 - ink;
                }
            } catch (e) { countDy = 0; }
            num.style.transformOrigin = '50% calc(50% - ' + countDy.toFixed(1) + 'px)';
        }
        var a = clamp((t - (c.t - COUNT_LEAD)) / COUNT_IN, 0, 1), out = clamp((t - (c.t + COUNT_HOLD)) / COUNT_OUT, 0, 1);
        var oe = out * out * (3 - 2 * out);
        var sc = (1 + (1 - popCurve(a)) * 1.7) * (1 + 0.22 * oe);
        var op = Math.min(clamp(a / 0.22, 0, 1), 1 - oe);
        num.style.transform = 'translate(-50%, calc(-50% + ' + countDy.toFixed(1) + 'px)) scale(' + sc.toFixed(4) + ')';
        num.style.opacity = op.toFixed(3);
        countEl.firstChild.style.opacity = (Math.min(clamp(a / 0.3, 0, 1), 1 - oe)).toFixed(3);
    }
    window.__xvCount = function () { return COUNT.slice(); };
    // (user, 2026-12-27: "each word should be popped on with a size animation as the narrator speaks": a word
    // grows from small to a little past its size and settles, where it used to be wiped on from the left.)
    // (user, 2026-12-27, of that: "still too smooth -- it should be punchier": a word is there at once, too big, and
    // slams down onto the picture as it is said, kicks back past its size and stands. The soft start is gone. The key
    // word hits harder and shoves the whole line.)
    var HOSTSAY = null, SAY_HIT = 0.075, SAY_KICK = 0.075, SAY_REST = 0.1, SAY_PAINT = SAY_HIT + SAY_KICK + SAY_REST;
    // The size of a word `s` seconds after it appears: big -> pressed small at the hit -> past full -> 1.
    function slamSize(s, key) {
        var big = key ? 2.15 : 1.75, low = key ? 0.84 : 0.88, over = key ? 1.14 : 1.08, p;
        if (s < SAY_HIT) { p = s / SAY_HIT; return big + (low - big) * p * p; }
        if (s < SAY_HIT + SAY_KICK) { p = (s - SAY_HIT) / SAY_KICK; return low + (over - low) * (1 - (1 - p) * (1 - p)); }
        p = clamp((s - SAY_HIT - SAY_KICK) / SAY_REST, 0, 1);
        return over + (1 - over) * p * p * (3 - 2 * p);
    }
    // A soft start, about 8% past full, then back to rest (the same curve as a 3D thing's pop).
    function popCurve(p) { var v = p * p * (3 - 2 * p); return 1 - Math.pow(1 - v, 4) * Math.cos(1.75 * Math.PI * v); }
    function placeHostSay(t) {
        if (HOSTSAY === null) {
            HOSTSAY = [];
            Array.prototype.forEach.call(document.querySelectorAll('.host-say, .host-bubble'), function (el) {
                var sec = el.closest('section'), s0 = sec ? (+sec.dataset.t0 || 0) : 0;
                var words = Array.prototype.map.call(el.querySelectorAll('.hw'), function (w) { return { el: w, t: s0 + (+w.dataset.wr || 0), key: w.classList.contains('key') }; });
                if (words.length && sec) HOSTSAY.push({ el: el, sec: sec, words: words, first: s0 + (+el.dataset.first || 0), bubble: el.classList.contains('host-bubble') });
            });
        }
        for (var i = 0; i < HOSTSAY.length; i++) {
            var h = HOSTSAY[i];
            if (!h.sec.classList.contains('on')) continue;
            if (h.bubble) {
                var b = clamp((t - (h.first - 0.3)) / 0.3, 0, 1), be = 1 - Math.pow(1 - b, 3);
                h.el.style.opacity = b.toFixed(3);
                h.el.style.transform = b >= 1 ? '' : 'scale(' + (0.7 + 0.3 * be).toFixed(4) + ')';
            }
            var shove = 0;
            for (var j = 0; j < h.words.length; j++) {
                var w = h.words[j], s = t - (w.t - SAY_HIT);              // (the hit lands on the word itself)
                if (s < 0) { w.el.style.opacity = '0'; continue; }
                w.el.style.opacity = s >= 0.03 ? '1' : '0.75';
                w.el.style.clipPath = '';
                w.el.style.transform = s >= SAY_PAINT ? '' : 'scale(' + slamSize(s, w.key).toFixed(4) + ')' + (s < SAY_HIT ? ' rotate(' + ((j % 2 ? 1 : -1) * 3 * (1 - s / SAY_HIT)).toFixed(2) + 'deg)' : '');
                w.el.style.zIndex = s < SAY_PAINT ? '2' : '';
                var after = s - SAY_HIT;                                  // the line takes the blow, then stands still
                if (after >= 0 && after < 0.2) shove = Math.max(shove, (w.key ? 16 : 6) * Math.pow(1 - after / 0.2, 2));
            }
            if (!h.bubble) h.el.style.translate = shove > 0.1 ? '0 ' + shove.toFixed(1) + 'px' : '';
        }
    }
    // ---- 💬 A quote read out on a flat scene added later (CFG.slide_reads, explainer_scenes3d.flat_reads; user,
    // 2026-12-23: an added post scene must "get the post screenshot and quote like the others"). The same card as
    // over a 3D scene (scene3d.js updateRead): low in the frame, each word lit as it is spoken. A function of the time.
    var FREADS = null, freadEl = null;
    function placeSlideReads(t) {
        if (FREADS === null) {
            FREADS = [];
            var raw = CFG.slide_reads || [];
            if (raw.length && stage) {
                freadEl = document.createElement('div');
                freadEl.id = 'xv-read';
                stage.appendChild(freadEl);
                raw.forEach(function (sc) {
                    (sc.reads || []).forEach(function (r, ri, all) {
                        if (!r || !r.words || !r.words.length) return;
                        var el = document.createElement('div'), who = document.createElement('div'), q = document.createElement('div');
                        el.className = 'rd' + (r.x ? ' x' : ''); who.className = 'rw'; q.className = 'rq';
                        who.textContent = r.who || '';
                        var n = r.words.length;
                        q.style.fontSize = (n <= 14 ? 50 : n <= 26 ? 42 : n <= 42 ? 36 : n <= 60 ? 31 : 27) + 'px';
                        var spans = r.words.map(function (w, i) {
                            var sp = document.createElement('span');
                            sp.textContent = (i === 0 ? '\u201c' : '') + w[0] + (i === n - 1 ? '\u201d' : '');
                            q.appendChild(sp);
                            if (i < n - 1) q.appendChild(document.createTextNode(' '));
                            return sp;
                        });
                        el.appendChild(who); el.appendChild(q); freadEl.appendChild(el);
                        el.style.width = '1380px';
                        var nextT = all[ri + 1] ? +all[ri + 1].t - 0.5 : 1e9;
                        FREADS.push({ r: r, el: el, spans: spans, lit: -2, id: sc.id,
                                      t0: Math.max(+sc.t0, +r.t - 0.5), t1: Math.min(+sc.t1 - 0.05, +r.t1 + 1.1, nextT) });
                    });
                });
            }
        }
        for (var i = 0; i < FREADS.length; i++) {
            var R = FREADS[i], el = R.el, a = 0;
            if (t >= R.t0 && t < R.t1) a = Math.min(clamp((t - R.t0) / 0.35, 0, 1), clamp((R.t1 - 0.02 - t) / 0.33, 0, 1));
            a = a * a * (3 - 2 * a);
            R.a = a;
            el.style.opacity = a.toFixed(3);
            if (a <= 0.001) { el.style.visibility = 'hidden'; continue; }
            el.style.visibility = 'visible';
            var x = (1920 - 1380) / 2, y = 1080 - el.offsetHeight - 96;
            el.style.transform = 'translate(' + x.toFixed(1) + 'px,' + (y + 26 * (1 - a)).toFixed(1) + 'px)';
            var now = -1, words = R.r.words;
            for (var k = 0; k < words.length; k++) { if (t >= +words[k][1] - 0.04) now = k; else break; }
            if (t > +R.r.t1 + 0.25) now = words.length;
            if (now !== R.lit) {
                for (k = 0; k < R.spans.length; k++) R.spans[k].className = k < now ? 'on' : k === now ? 'now' : '';
                R.lit = now;
            }
        }
    }
    // For the checks: every flat quote card as it is now.
    window.__slideReads = function () {
        return (FREADS || []).map(function (R) { return { scene: R.id, who: R.r.who || '', a: Math.round((R.a || 0) * 1000) / 1000, lit: R.lit, n: R.spans.length, t0: R.t0, t1: R.t1 }; });
    };
    // ---- 🏷️ The post a commentary scene is about, in a top corner (CFG.post_tags, explainer_postshots.post_tags; user,
    // 2026-12-23: "WE NEED TO MAKE SURE WE LINK THE POST TO THE COMMENTARY OR THE VIEWER WILL GET LOST"). One small
    // card: who posted and the post's first words. It comes up as the scene starts, stays while scenes about the
    // same post follow each other, and goes as the last one ends. A function of the time alone.
    var PTAGS = null, ptagEl = null, ptagKey = '';
    function placePostTag(t) {
        if (PTAGS === null) {
            PTAGS = (CFG.post_tags || []).slice().sort(function (a, b) { return a.t0 - b.t0; });
            if (PTAGS.length && stage) {
                ptagEl = document.createElement('div');
                ptagEl.id = 'xv-ptag';
                ptagEl.innerHTML = '<div class="pw"></div><div class="pt"></div>';
                stage.appendChild(ptagEl);
            }
        }
        if (!ptagEl) return;
        var k = -1;
        for (var i = 0; i < PTAGS.length; i++) { if (t >= PTAGS[i].t0 && t < PTAGS[i].t1) { k = i; break; } }
        if (k < 0) { if (ptagKey !== '') { ptagEl.style.opacity = '0'; ptagEl.style.visibility = 'hidden'; ptagKey = ''; } return; }
        var p = PTAGS[k], same = function (q) { return q && q.handle === p.handle && q.text === p.text && q.side === p.side && (q.corner || '') === (p.corner || ''); };
        var a = k, b = k;                                    // the run of scenes about this same post
        while (a > 0 && same(PTAGS[a - 1]) && PTAGS[a].t0 - PTAGS[a - 1].t1 < 0.25) a--;
        while (b + 1 < PTAGS.length && same(PTAGS[b + 1]) && PTAGS[b + 1].t0 - PTAGS[b].t1 < 0.25) b++;
        var key = p.handle + '|' + p.text + '|' + p.side + '|' + p.id + '|' + (p.corner || '');
        if (key !== ptagKey) {
            ptagKey = key;
            ptagEl.className = '';
            ptagEl.firstChild.textContent = (p.who || (p.handle ? '@' + p.handle : 'Post')) + (p.who && p.handle ? ' · @' + p.handle : '');
            ptagEl.lastChild.textContent = '\u201c' + p.text + '\u201d';
            ptagEl.style.visibility = 'visible';
            // In a corner of the frame that is free on this scene (user, 2026-12-23, of the tag lying on a footage
            // picture, then of an icon lying on the tag: "make sure the glyph is above any graphic"): the first of
            // top right, top left, bottom right, bottom left that no box, picture or clip of the scene is in.
            var spot = ptagSpot(p, ptagEl.offsetWidth || 420, ptagEl.offsetHeight || 84);
            ptagEl.style.right = 'auto'; ptagEl.style.left = spot[0] + 'px'; ptagEl.style.top = spot[1] + 'px';
        }
        var o = Math.min(clamp((t - PTAGS[a].t0 - 0.25) / 0.35, 0, 1), clamp((PTAGS[b].t1 - 0.05 - t) / 0.3, 0, 1));
        o = o * o * (3 - 2 * o);
        ptagEl.style.opacity = o.toFixed(3);
        ptagEl.style.transform = o >= 1 ? '' : 'translateY(' + ((1 - o) * -10).toFixed(1) + 'px)';
    }
    function ptagSpot(p, w, h) {
        var MX = 56, corners = [[1920 - MX - w, 88], [MX, 96], [1920 - MX - w, 1080 - 76 - h], [MX, 1080 - 76 - h]];
        var mine = { tr: 0, tl: 1, br: 2, bl: 3 }[p.corner];          // the user's own corner for this scene
        if (mine !== undefined) return corners[mine];
        if (p.side === 'left') corners = [corners[1], corners[0], corners[3], corners[2]];
        var boxes = [], sec = document.getElementById(p.id);
        if (sec && !SCENE3D[p.id]) {
            var was = sec.classList.contains('on'), vis = sec.style.visibility;
            if (!was) { sec.style.visibility = 'hidden'; sec.classList.add('on'); }
            // (every box, picture and line of words of the scene, wherever it is nested, where the slide's own layout
            // puts it: offsets, not the picture on screen, so a scene that is still sliding in measures the same)
            var parts = sec.querySelectorAll('.cut, .card, .g-plate, .chip, .badge, .kicker, .h1, .h2, .h3, .huge, .stat, .lead, .body, .small, blockquote, figcaption, img, video, .skeleton, .photo-spot, .post-pane, li, p, td');
            for (var i = 0; i < parts.length; i++) {
                var el2 = parts[i], bx2 = 0, by2 = 0, bw2 = el2.offsetWidth, bh2 = el2.offsetHeight, up = el2, ok = true;
                if (!(bw2 >= 24 && bh2 >= 16) || (bw2 > 1700 && bh2 > 900)) continue;
                while (up && up !== sec) { bx2 += up.offsetLeft; by2 += up.offsetTop; up = up.offsetParent; if (up && !sec.contains(up) && up !== sec) { ok = false; break; } }
                if (ok) boxes.push([bx2, by2, bw2, bh2]);
            }
            if (!was) { sec.classList.remove('on'); sec.style.visibility = vis; }
        }
        (CFG.clips || []).forEach(function (c) { if (c && c.slide === p.id && c.pane) boxes.push([c.pane[0] - 20, c.pane[1] - 20, c.pane[2] + 40, c.pane[3] + 40]); });
        var best = corners[0], least = 1e12;
        window.__ptagDbg = { id: p.id, boxes: boxes.length, w: w, h: h, side: p.side, is3d: !!SCENE3D[p.id], sec: !!sec };
        for (var q = 0; q < corners.length; q++) {
            var x = corners[q][0], y = corners[q][1], hit = 0;
            for (var b = 0; b < boxes.length; b++) {
                var ox = Math.min(x + w + 12, boxes[b][0] + boxes[b][2]) - Math.max(x - 12, boxes[b][0]);
                var oy = Math.min(y + h + 12, boxes[b][1] + boxes[b][3]) - Math.max(y - 12, boxes[b][1]);
                if (ox > 0 && oy > 0) hit += ox * oy;
            }
            if (hit <= 0) return corners[q];
            if (hit < least) { least = hit; best = corners[q]; }
        }
        return best;
    }
    window.__postTag = function () { return ptagEl ? { text: ptagEl.lastChild.textContent, who: ptagEl.firstChild.textContent, a: +ptagEl.style.opacity || 0, side: ptagEl.className } : null; };
    function placePunch(t) {
        placeCount(t);
        placeHostSay(t);
        placeSlideReads(t);
        placePostTag(t);
        if (!punchEl) return;
        var k = -1;
        for (var i = 0; i < PUNCH.length; i++) { if (t >= PUNCH[i].t0 - 0.3 && t < PUNCH[i].t1 + 0.35) { k = i; break; } }
        if (k < 0) { if (punchNow !== -1) { punchEl.style.display = 'none'; punchNow = -1; } return; }
        var p = PUNCH[k], line = punchEl.lastChild;
        if (punchNow !== k) {
            punchNow = k;
            var n = p.words.length;
            line.className = 'pl-line ' + (n <= 4 ? 'pl-xl' : n <= 6 ? 'pl-l' : 'pl-m');
            line.innerHTML = p.words.map(function (w) {
                return '<span class="pw' + (w.key ? ' key' : '') + '">' + String(w.text).replace(/&/g, '&amp;').replace(/\x3c/g, '&lt;') + '</span>';
            }).join(' ');
            punchEl.style.display = 'block';
        }
        var o = Math.min(clamp((t - (p.t0 - 0.3)) / 0.3, 0, 1), clamp((p.t1 + 0.35 - t) / 0.35, 0, 1));
        punchEl.style.opacity = o.toFixed(3);
        var spans = line.children;
        for (var j = 0; j < spans.length; j++) {
            var a = clamp((t - p.words[j].t + 0.06) / 0.16, 0, 1), e = 1 - Math.pow(1 - a, 3);
            spans[j].style.opacity = (0.14 + 0.86 * a).toFixed(3);
            spans[j].style.transform = a >= 1 ? '' : 'translateY(' + ((1 - e) * 22).toFixed(1) + 'px) scale(' + (0.94 + 0.06 * e).toFixed(4) + ')';
        }
    }
    var PHOTO_FOCUS = 1.1, PHOTO_BLUR = 5, PHOTO_PUSH = 0.12;
    function photoMotion(s, t) {
        if (!s.photos || !s.photos.length) return;
        var u = Math.max(0, t - s.t0), span = Math.max(1, s.t1 - s.t0);
        var f = clamp(u / PHOTO_FOCUS, 0, 1), focus = f * f * (3 - 2 * f);
        var push = 1 - Math.pow(1 - clamp(u / span, 0, 1), 1.6);      // eases out
        // Starts a little large, so the soft edges of the blur stay outside the spot.
        var sc = 1.05 + PHOTO_PUSH * push, blur = PHOTO_BLUR * (1 - focus);
        for (var i = 0; i < s.photos.length; i++) {
            var ph = s.photos[i];
            ph.style.transform = 'scale(' + sc.toFixed(4) + ')';
            // The surface prints a photo in one tint (design.css: html.surf-slate .photo-fill > img). The blur
            // goes in front of that tint and never in its place (user, 2026-12-27: the mask on the photo must
            // "stay one color -- it is swapping colors": the photo came in with its own colours, then turned).
            if (ph._tint == null) {
                ph.style.filter = '';
                var own = (window.getComputedStyle(ph).filter || '');
                ph._tint = own === 'none' ? '' : own;
            }
            ph.style.filter = blur > 0.05 ? ('blur(' + blur.toFixed(2) + 'px) ' + ph._tint).trim() : '';
        }
    }

    // The picture eases in with the slide, then drifts a little closer.
    var PIC_IN = 0.55, PIC_PUSH = 0.035;
    function picMotion(s, t) {
        if (!s.pics || !s.pics.length) return;
        var u = Math.max(0, t - s.t0), span = Math.max(1, s.t1 - s.t0);
        var a = clamp(u / PIC_IN, 0, 1), e = a * a * (3 - 2 * a);
        var sc = (0.94 + 0.06 * e) * (1 + PIC_PUSH * clamp(u / span, 0, 1));
        for (var i = 0; i < s.pics.length; i++) {
            s.pics[i].style.transform = 'scale(' + sc.toFixed(4) + ')';
            s.pics[i].style.opacity = e >= 0.999 ? '' : e.toFixed(3);
        }
    }

    // "Zero dead frames" (the user's transition spec, 2026-12-20): a picture never sits still. A photo in a spot
    // pushes in (photoMotion), a picture in a slide's own spot drifts closer (picMotion), an article sheet, an
    // excerpt board, a cut-out board and a drawn shot each have their own slow move. These stood still and now
    // grow by DRIFT over the time their slide is up, at a constant rate, from the time alone: a post's
    // screenshot beside its quote, a post's screenshot on a card, a picture in a spot of its own
    // (placePicture) and the speaker cut out beside a quote (placeCutouts). Text blocks and cards with words
    // are left alone (drifting type shimmers), and so are 3D scenes.
    var DRIFT = 0.045;
    function driftOf(s, t) { return 1 + DRIFT * clamp((t - s.t0) / Math.max(1, s.t1 - s.t0), 0, 1); }
    function stillDrift(s, t) {
        if (s.drift === undefined) {
            s.drift = Array.prototype.slice.call(s.el.querySelectorAll('.post-fill > img'));
            s.driftBg = Array.prototype.slice.call(s.el.querySelectorAll('.skeleton.xpost.shot:not(.cut)'));
        }
        if (!s.drift.length && !s.driftBg.length) return;
        var k = driftOf(s, t), i;
        for (i = 0; i < s.drift.length; i++) s.drift[i].style.transform = 'scale(' + k.toFixed(4) + ')';
        // (a card's screenshot is its background: it grows inside the card, whose own entrance keeps its transform)
        for (i = 0; i < s.driftBg.length; i++) s.driftBg[i].style.backgroundSize = (100 * k).toFixed(2) + '% auto';
    }

    function baseTransform(e) {
        var b = e.style.transform || '';
        e.__base = b && b !== 'none' ? b + ' ' : '';
    }

    // An SVG element with its own transform attribute moves inside a new <g>,
    // so animating the CSS transform does not wipe out its placement.
    function wrapSvg(e) {
        if (!(e instanceof SVGElement) || e.tagName.toLowerCase() === 'svg' || !e.hasAttribute('transform')) return e;
        var g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        e.parentNode.insertBefore(g, e);
        g.appendChild(e);
        ['data-anim', 'data-t', 'data-delay', 'data-dur', 'data-loop', 'data-speed', 'data-tout', 'data-out'].forEach(function (a) {
            if (e.hasAttribute(a)) { g.setAttribute(a, e.getAttribute(a)); e.removeAttribute(a); }
        });
        return g;
    }

    // The letters of a typed element, in order: [{node, full, owner}] (owner: the
    // inline element holding that text, hidden until its first letter is typed).
    // A chat window a prompt types into comes up front and center, larger, over a
    // dimmed and blurred background (user, 2026-11-28: "so you can see it
    // better"): it rises from its place on the slide as it appears, stays while
    // the prompt types and FOCUS_READ after, then flies back into its place and
    // the slide holds there FOCUS_PLACE before the next one (the user asked for
    // that pause). A copy of it is shown up front; it types along with the one
    // on the slide.
    var FOCUS_IN = 0.55, FOCUS_OUT = 0.7, FOCUS_READ = 1.2, FOCUS_PLACE = 1.4, FOCUS_W = 1500, FOCUS_BLUR = 14;
    var focusEl = null, focusFor = null, focusCopy = null;
    function chatOf(s) {
        if (s.chatSeen) return s.chat;
        s.chatSeen = true;
        s.chat = s.el.querySelector('.chatui');
        if (!s.chat) return null;
        prep(s);
        var t = null, typed = null;
        s.items.forEach(function (it) {
            if (it.e === s.chat || it.e.contains(s.chat) || s.chat.contains(it.e)) t = t === null ? it.t : Math.min(t, it.t);
            if (it.main === 'type' && s.chat.contains(it.e)) typed = Math.max(typed === null ? 0 : typed, it.t + it.dur);
        });
        s.chatT = t === null ? s.t0 + 0.15 : t;
        // Back into place after the typing and a moment to read it, leaving FOCUS_PLACE on the slide.
        var out = Math.min(s.t1 - FOCUS_PLACE - FOCUS_OUT, (typed === null ? s.t1 : typed) + FOCUS_READ);
        s.chatOut = Math.max(out, s.chatT + FOCUS_IN + 0.2);
        return s.chat;
    }
    // Where the chat window sits on the slide, in stage pixels (its centre and width).
    function placeOf(el) {
        var st = stage.getBoundingClientRect(), r = el.getBoundingClientRect(), k = st.width / 1920 || 1;
        return { x: (r.left + r.width / 2 - st.left) / k, y: (r.top + r.height / 2 - st.top) / k, w: r.width / k };
    }
    function chatFocus(t) {
        var on = null;
        for (var i = 0; i < slides.length; i++) {
            var s = slides[i];
            if (t < s.t0 || t >= s.t1 || !chatOf(s)) continue;
            if (t >= s.chatT && t < s.chatOut + FOCUS_OUT) { on = s; break; }
        }
        if (focusFor && focusFor !== on) { focusFor.chat.style.visibility = ''; focusFor = null; }
        if (!on) { if (focusEl) focusEl.style.display = 'none'; return; }
        if (!focusEl) {
            focusEl = document.createElement('div');
            focusEl.id = 'xv-focus';
            focusEl.innerHTML = '<div class="xv-focus-dim"></div><div class="xv-focus-card"></div>';
            stage.appendChild(focusEl);
        }
        var card = focusEl.lastChild, dim = focusEl.firstChild;
        if (focusFor !== on) {
            var w = on.chat.offsetWidth || parseFloat(on.chat.style.width) || 1240;
            focusCopy = on.chat.cloneNode(true);
            focusCopy.removeAttribute('data-anim');
            focusCopy.style.cssText = 'position:relative; left:auto; top:auto; flex:none; width:' + w + 'px; opacity:1; transform-origin:50% 50%; visibility:visible;';
            card.innerHTML = '';
            card.appendChild(focusCopy);
            card.__w = w;
            card.__k = Math.min(1.4, FOCUS_W / w);
            focusFor = on;
        }
        // It types along with the one on the slide (its letters and cursor).
        var src = on.chat.querySelector('.chat-text'), dst = focusCopy.querySelector('.chat-text');
        if (src && dst && dst.innerHTML !== src.innerHTML) dst.innerHTML = src.innerHTML;
        // up: 0 in its place on the slide, 1 up front.
        var pin = clamp((t - on.chatT) / FOCUS_IN, 0, 1), pout = clamp((t - on.chatOut) / FOCUS_OUT, 0, 1);
        var up = t < on.chatOut ? E.inout(pin) : 1 - E.inout(pout);
        var home = placeOf(on.chat), K = card.__k, tk = home.w / (card.__w || 1);
        var x = (home.x - 960) * (1 - up), y = (home.y - 540) * (1 - up), sc = tk + (K - tk) * up;
        focusEl.style.display = 'block';
        dim.style.opacity = up.toFixed(3);
        var blur = 'blur(' + (FOCUS_BLUR * up).toFixed(2) + 'px)';
        dim.style.backdropFilter = blur;
        dim.style.webkitBackdropFilter = blur;
        focusCopy.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px) scale(' + sc.toFixed(4) + ')';
        // Handed back to the one on the slide as it lands (and taken from it as it rises).
        var hand = t < on.chatOut ? clamp(pin / 0.15, 0, 1) : clamp((1 - pout) / 0.15, 0, 1);
        card.style.opacity = hand.toFixed(3);
        on.chat.style.visibility = hand >= 0.999 ? 'hidden' : '';
    }
    function prepType(e) {
        var walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT, null), n, nodes = [], total = 0;
        while ((n = walker.nextNode())) {
            var full = n.nodeValue;
            nodes.push({ node: n, full: full, start: total, owner: n.parentNode !== e ? n.parentNode : null });
            total += full.length;
        }
        var caret = document.createElement('span');
        caret.className = 'chat-caret';
        caret.style.display = 'none';
        return { nodes: nodes, total: total, caret: caret, shown: -1 };
    }
    function showTyped(it, s, t, r) {
        var ty = it.typing;
        var k = t < it.t ? 0 : Math.round(r * ty.total);
        if (k !== ty.shown) {
            ty.shown = k;
            var at = null;
            ty.nodes.forEach(function (x) {
                var m = Math.max(0, Math.min(x.full.length, k - x.start));
                x.node.nodeValue = x.full.slice(0, m);
                if (x.owner) x.owner.style.display = m > 0 ? '' : 'none';
                if (m > 0) at = x;
            });
            // The cursor goes right after the last letter typed.
            if (at) at.node.parentNode.insertBefore(ty.caret, at.node.nextSibling);
            else if (ty.nodes.length) it.e.insertBefore(ty.caret, it.e.firstChild);
        }
        var typing = t >= it.t && r < 1, after = r >= 1 && it.lastType && t < s.t1;
        ty.caret.style.display = typing || (after && Math.floor((t - it.t - it.dur) * 2) % 2 === 0) ? '' : 'none';
    }
    function splitWords(e) {
        var walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT, null);
        var nodes = [], n;
        while ((n = walker.nextNode())) nodes.push(n);
        var spans = [];
        nodes.forEach(function (node) {
            var parts = node.nodeValue.split(/(\s+)/);
            var frag = document.createDocumentFragment();
            parts.forEach(function (p) {
                if (!p) return;
                if (/^\s+$/.test(p)) { frag.appendChild(document.createTextNode(p)); return; }
                var s = document.createElement('span');
                s.className = 'w';
                s.textContent = p;
                frag.appendChild(s);
                spans.push(s);
            });
            node.parentNode.replaceChild(frag, node);
        });
        return spans;
    }

    function fmtNum(v, it) {
        var s = v.toFixed(it.decimals);
        if (it.comma) { var p = s.split('.'); p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ','); s = p.join('.'); }
        return it.prefix + s + it.suffix;
    }

    // A slide the user took the presenter off (data-refit) was laid out
    // around the presenter, all of it in one half. Its content goes in one
    // box; on the slide's first frame the runtime measures what is drawn
    // (text, shapes, pictures, cards) and scales that up, centred in the
    // safe area, so the slide fills the frame. A slide that already fills
    // the frame is left as it is.
    var FIT = { x0: 120, y0: 110, x1: 1800, y1: 990, max: 1.7 };
    var FIT_SKIP = /^(style|script|title|defs|clippath|mask|symbol|pattern|filter|marker|metadata)$|gradient$/i;   // and the SVG gradients
    // A slide that is only words sits in the middle of the frame (user, 2026-12-18: "make sure all scenes that have
    // just words is centered", of a heading and a typed prompt in the top half with the bottom half empty). Only
    // words: no drawing, icon, picture, photo, clip, presenter, scene, demo or board on it. Its content is moved
    // as one piece (the CSS `translate` property, so each part's own animation still plays), by its layout boxes.
    function centerWords(s) {
        s.centered = true;
        var el = s.el, kind = el.dataset.kind || 'slide';
        if (['slide', 'asset', 'chapter'].indexOf(kind) < 0 || el.classList.contains('style-board') || el.getAttribute('data-host')) return;
        if (SCENE3D[el.id] || CINEMA[el.id] || CLIP_BY_SLIDE[el.id] || SLIDE_SPOT[el.id] || SPOT_PIC[el.id] || s.fitBox) return;
        if (el.querySelector('.scene, .camera, .photo-spot, .pic-spot, .quote-split, .toon-shot, .sub-card, .sc, .mockup, .skeleton, video, canvas, img:not(.logo), [data-ico]')) return;
        for (var q = 0; q < SECS.length; q++) if (SECS[q].t0 < s.t1 && SECS[q].t1 > s.t0) return;
        var svgs = el.querySelectorAll('svg');
        for (var i = 0; i < svgs.length; i++) {
            if (svgs[i].ownerSVGElement) continue;
            var vb = svgs[i].viewBox && svgs[i].viewBox.baseVal;
            if (Math.max(parseFloat(svgs[i].getAttribute('width')) || (vb && vb.width) || svgs[i].clientWidth || 0,
                         parseFloat(svgs[i].getAttribute('height')) || (vb && vb.height) || svgs[i].clientHeight || 0) >= 110) return;
        }
        var b = [1e9, 1e9, -1e9, -1e9], all = el.querySelectorAll('*');
        for (var j = 0; j < all.length; j++) {
            var n = all[j], tag = n.tagName;
            if (tag === 'STYLE' || n instanceof SVGElement || !n.offsetWidth || !n.offsetHeight) continue;
            var words = false;
            for (var c = n.firstChild; c; c = c.nextSibling) if (c.nodeType === 3 && c.nodeValue.trim()) { words = true; break; }
            if (!words && !/\b(card|chatui|chip|badge|stat|logo|bar|overlay-card)\b/.test(n.getAttribute('class') || '')) continue;
            var x = 0, y = 0, m = n;
            while (m && m !== el) { x += m.offsetLeft; y += m.offsetTop; m = m.offsetParent; }
            if (m !== el) continue;
            b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y); b[2] = Math.max(b[2], x + n.offsetWidth); b[3] = Math.max(b[3], y + n.offsetHeight);
        }
        if (b[2] <= b[0] || b[3] <= b[1]) { s.centered = el.offsetWidth > 0; return; }        // (not laid out yet: looked at again)
        var dx = 960 - (b[0] + b[2]) / 2, dy = 540 - (b[1] + b[3]) / 2;
        // (it stays inside the frame's safe area, clear of the HUD)
        dx = clamp(dx, 120 - b[0], 1800 - b[2]); dy = clamp(dy, 120 - b[1], 980 - b[3]);
        if (b[2] - b[0] > 1680) dx = 0;
        if (b[3] - b[1] > 860) dy = 0;
        if (Math.abs(dx) < 12 && Math.abs(dy) < 12) return;
        Array.prototype.forEach.call(el.children, function (k) {
            if (k.tagName !== 'STYLE') k.style.translate = dx.toFixed(1) + 'px ' + dy.toFixed(1) + 'px';
        });
    }
    function refitWrap(s) {
        var el = s.el;
        if (el.getAttribute('data-refit') !== '1' || el.getAttribute('data-host')) return;
        if (deviceOf(CLIP_BY_SLIDE[el.id])) return;          // keep the corner clear for the device
        for (var q = 0; q < SECS.length; q++)                  // a presenter section you placed covers it
            if (SECS[q].t0 < s.t1 && SECS[q].t1 > s.t0 && SECS[q].layout !== 'pip') return;
        var box = document.createElement('div');
        box.className = 'xv-refit';
        box.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0;';
        Array.prototype.slice.call(el.childNodes).forEach(function (n) {
            if (n.nodeType === 1 && n.tagName === 'STYLE') return;
            box.appendChild(n);
        });
        el.appendChild(box);
        s.fitBox = box;
    }
    function paintedBox(root, r0, k0, each) {
        var b = [1e9, 1e9, -1e9, -1e9];
        function add(r) {
            if (!r || (r.width < 0.5 && r.height < 0.5)) return;
            var x = (r.left - r0.left) / k0, y = (r.top - r0.top) / k0, w = r.width / k0, h = r.height / k0;
            if (w >= 1700 && h >= 900) return;          // a backdrop
            b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y);
            b[2] = Math.max(b[2], x + w); b[3] = Math.max(b[3], y + h);
            if (each) each(x, y, w, h);
        }
        var walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
            acceptNode: function (n) { return n.nodeType === 1 && FIT_SKIP.test(n.nodeName) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT; }
        });
        var range = document.createRange();
        for (var n = walker.nextNode(); n; n = walker.nextNode()) {
            if (n.nodeType === 3) {
                if (!n.nodeValue.trim() || (n.parentNode && n.parentNode.namespaceURI === 'http://www.w3.org/2000/svg')) continue;
                range.selectNodeContents(n);
                add(range.getBoundingClientRect());
                continue;
            }
            var tag = n.nodeName.toLowerCase();
            if (n.namespaceURI === 'http://www.w3.org/2000/svg') {
                if (tag !== 'svg' && tag !== 'g' && tag !== 'tspan') add(n.getBoundingClientRect());
                continue;
            }
            if (tag === 'img' || tag === 'video' || tag === 'canvas') { add(n.getBoundingClientRect()); continue; }
            var cs = getComputedStyle(n);
            if (cs.display === 'none' || cs.visibility === 'hidden') continue;
            var bg = cs.backgroundColor, painted = (bg && bg !== 'transparent' && !/rgba\([^)]*,\s*0\)$/.test(bg))
                || (cs.backgroundImage && cs.backgroundImage !== 'none')
                || parseFloat(cs.borderTopWidth) > 0 || parseFloat(cs.borderLeftWidth) > 0
                || parseFloat(cs.borderBottomWidth) > 0 || parseFloat(cs.borderRightWidth) > 0
                || (cs.boxShadow && cs.boxShadow !== 'none');
            if (painted) add(n.getBoundingClientRect());
        }
        return b[2] > b[0] && b[3] > b[1] ? b : null;
    }
    function refitMeasure(s) {
        if (!s.fitBox || s.fitDone) return;
        var r0 = s.el.getBoundingClientRect(), k0 = r0.width / 1920;
        if (!(k0 > 0)) return;
        s.fitDone = true;
        var b = paintedBox(s.fitBox, r0, k0);
        if (!b) return;
        var W = FIT.x1 - FIT.x0, H = FIT.y1 - FIT.y0;
        var k = Math.min(FIT.max, W / (b[2] - b[0]), H / (b[3] - b[1]));
        var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
        var mx = (FIT.x0 + FIT.x1) / 2, my = (FIT.y0 + FIT.y1) / 2;
        if (k < 1.08 && Math.abs(mx - cx) < 140) return;   // it already fills the frame
        var ty;
        if (k < 1) { k = 1; ty = 0; } else ty = my - cy * k;
        var tx = mx - cx * k;
        s.fitBox.style.transform = 'translate(' + tx.toFixed(1) + 'px,' + ty.toFixed(1) + 'px) scale(' + k.toFixed(4) + ')';
        s.fit = { k: k, tx: tx, ty: ty, box: b };
    }
    // A slide tall in a half: which part of the slide the half shows. `win` is the half's width in the slide's own
    // pixels. The part with the most of what is drawn on the slide in it (its words, shapes and pictures; a
    // backdrop across the frame and a line from edge to edge do not count): a slide laid out beside the presenter
    // has all of it on one side, and that side is shown whole. Measured once, on the slide's first frame.
    // Is everything the slide draws clear of its presenter's box? Measured once, where the slide lies.
    function hostClear(s) {
        if (s.hostClear != null) return s.hostClear;
        var boxes = (SPOTS.taken || {})[s.el.id];            // the spots her window and the other parts take
        if (!Array.isArray(boxes) || !boxes.length) return (s.hostClear = false);
        var keep = s.el.style.transform;
        s.el.style.transform = 'none';
        var r0 = s.el.getBoundingClientRect(), k0 = r0.width / 1920;
        if (!(k0 > 0)) { s.el.style.transform = keep; return false; }          // (not on the page yet: asked again)
        var hit = false, any = false, pad = 16;
        paintedBox(s.el, r0, k0, function (x, y, w, h) {
            any = true;
            boxes.forEach(function (box) {
                if (x < box[0] + box[2] + pad && x + w > box[0] - pad && y < box[1] + box[3] + pad && y + h > box[1] - pad) hit = true;
            });
        });
        s.el.style.transform = keep;
        return (s.hostClear = any && !hit);
    }
    var COVER_MIN = 0.62, COVER_PAD = 24;
    function coverMeasure(s, win) {
        var keep = s.el.style.transform;
        s.el.style.transform = 'none';              // (measured where it lies, not mid-way through a transition)
        var r0 = s.el.getBoundingClientRect(), k0 = r0.width / 1920;
        if (!(k0 > 0)) { s.el.style.transform = keep; return; }
        var rects = [];
        var b = paintedBox(s.el, r0, k0, function (x, y, w, h) { if (w < 1500) rects.push([x, w, Math.max(1, w * h)]); });
        s.el.style.transform = keep;
        var best = (1920 - win) / 2;
        // Wider than the half, but not by much: the whole of it, a little smaller, so no word is cut off at
        // the half's edge (user, 2026-12-14, of a slide laid out 1280 wide beside a tall presenter: "it is not
        // formatting correctly around the presenter area"; its headline lost its first letters). Down to
        // COVER_MIN of its size; a slide wider than that keeps its size and shows its fullest part, as before.
        s.coverK = 1;
        // ("fit": the half beside a clip. All of the slide's contents show in it, as large as they fit: never cut
        // off, never in a small window. The user, 2026-12-21.)
        var minK = SLIDE_COVER[s.el.id] === 'fit' ? 0.3 : COVER_MIN;
        if (b && b[2] - b[0] > win && win / (b[2] - b[0] + 2 * COVER_PAD) >= minK) {
            s.coverK = win / (b[2] - b[0] + 2 * COVER_PAD);
            s.coverX = clamp(b[0] - COVER_PAD, 0, Math.max(0, 1920 - win / s.coverK));
            return;
        }
        if (b && rects.length) {
            if (b[2] - b[0] <= win) best = (b[0] + b[2]) / 2 - win / 2;       // all of it fits: centred on it
            else {
                // The part with the most in it. Where a run of parts holds as much (the things on one side fit
                // with room to spare), the middle of that run: they sit in the middle of the half, not on its edge.
                var top = -1, lo = 0, hi = 0, open = false;
                for (var x0 = 0; x0 <= 1920 - win + 0.5; x0 += 10) {
                    var sum = 0;
                    for (var i = 0; i < rects.length; i++) {
                        var q = rects[i], a = Math.max(q[0], x0), e = Math.min(q[0] + q[1], x0 + win);
                        if (e > a) sum += q[2] * (e - a) / q[1];
                    }
                    if (sum > top * 1.002 + 1) { top = sum; lo = hi = x0; open = true; }
                    else if (open && sum >= top * 0.998 - 1) hi = x0;
                    else open = false;
                }
                best = (lo + hi) / 2;
            }
        }
        s.coverX = clamp(best, 0, 1920 - win);
    }
    // A long quote fits its card (user, 2026-12-05, of a quote slide: "the quotes are cutting off"). The card has
    // one size; a quote of 40 words with a two-line source under it is taller than the card at the long quote's
    // type size, and what did not fit was cut off at the card's edges. The words get a little smaller until the
    // quote, its closing mark and its source all fit: never cut, never under 30 px. Measured once, on the
    // slide's first frame (it has to be on the page to be measured).
    function fitQuotes(s) {
        s.quoteDone = true;
        var figs = s.el.querySelectorAll('.quote-split .qs-quote');
        for (var i = 0; i < figs.length; i++) {
            var f = figs[i], q = f.querySelector('blockquote');
            if (!q) continue;
            if (!f.clientHeight) { s.quoteDone = false; continue; }         // (not laid out yet: next frame)
            var cs = getComputedStyle(f), room = f.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
            var size = parseFloat(getComputedStyle(q).fontSize) || 48, tries = 0;
            var need = function () {
                var h = 0;
                for (var c = 0; c < f.children.length; c++) {
                    var k = f.children[c], m = getComputedStyle(k);
                    h += k.offsetHeight + (parseFloat(m.marginTop) || 0) + (parseFloat(m.marginBottom) || 0);
                }
                return h;
            };
            while (need() > room + 1 && size > 30 && tries++ < 16) {
                size = Math.max(30, size * 0.95);
                q.style.fontSize = size.toFixed(1) + 'px';
            }
        }
    }
    var SETTLE = 0.6;           // seconds a scene's last part is in, whole, before the scene ends
    function prep(s) {
        if (s.prepped) return;
        s.prepped = true;
        var el = s.el;
        glassMark(s);
        refitWrap(s);
        s.pieces = piecesOf(el);
        // Staggered containers hand their animation to their children.
        el.querySelectorAll('[data-stagger]').forEach(function (c) {
            var gap = +c.dataset.stagger || 0.12;
            var anim = c.dataset.anim || 'rise';
            var t = c.dataset.t !== undefined ? +c.dataset.t : s.t0 + 0.15;
            var delay = +c.dataset.delay || 0;
            Array.prototype.forEach.call(c.children, function (k, j) {
                if (k.tagName === 'STYLE') return;
                k.dataset.sfxList = '1';         // a list's items, one after another: a tick each (__xvSfx)
                if (!k.dataset.anim) k.dataset.anim = anim.replace(/\bring\b/, '').trim() || 'rise';
                if (k.dataset.t === undefined) k.dataset.t = (t + delay + j * gap).toFixed(3);
            });
            c.removeAttribute('data-anim');
        });
        var seen = new Set();
        el.querySelectorAll('[data-anim],[data-loop],[data-tout]').forEach(function (e0) {
            var e = wrapSvg(e0);
            if (seen.has(e)) return;
            seen.add(e);
            baseTransform(e);
            var kinds = (e.dataset.anim || '').split(/\s+/).filter(Boolean);
            var main = kinds.filter(function (k) { return k !== 'ring'; })[0] || '';
            var t = e.dataset.t !== undefined ? +e.dataset.t : s.t0 + 0.15;
            t += +e.dataset.delay || 0;
            var it = { e: e, main: main, t: t, dur: e.dataset.dur ? +e.dataset.dur : (main === 'zoom' ? Math.max(1, s.t1 - t) : (DEF[main] || 0.6)),
                       ring: kinds.indexOf('ring') >= 0, loop: e.dataset.loop || '', speed: +e.dataset.speed || 1,
                       ph: hash(e.textContent.slice(0, 20) + (e.getAttribute('class') || '') + s.i + seen.size),
                       tout: e.dataset.tout !== undefined ? +e.dataset.tout : null, out: e.dataset.out || 'fade' };
            // Every part is in, whole, before its scene ends (user, 2026-12-23, of the opening's bar chart: "the scene
            // end[s] right after while there is animation starting but not finished for the other categories"). A part
            // whose words come in the last moment of a short scene starts early enough to finish SETTLE before the cut.
            if (main && main !== 'zoom' && main !== 'type' && it.tout === null && !it.loop) {
                var latest = s.t1 - SETTLE - it.dur;
                if (it.t > latest) it.t = Math.max(s.t0 + 0.1, latest);
            }
            if (main === 'words') it.words = splitWords(e);
            if (main === 'glide' || main === 'shift') {          // data-move="dx,dy" in slide pixels
                var mv = String(e.dataset.move || '0,0').split(',');
                it.move = [parseFloat(mv[0]) || 0, parseFloat(mv[1]) || 0];
            }
            if (main === 'type') {
                it.typing = prepType(e);
                var cps = +e.dataset.cps || TYPE_CPS;
                it.dur = Math.max(0.3, Math.min(it.typing.total / cps, s.t1 - 0.6 - it.t));
            }
            if (main === 'draw') {
                var shapes = e.matches(SHAPES) ? [e] : Array.prototype.slice.call(e.querySelectorAll(SHAPES));
                it.shapes = shapes.map(function (sh) {
                    sh.setAttribute('pathLength', '1');
                    sh.style.strokeDasharray = '1 1';
                    var fill = sh.getAttribute('fill') || getComputedStyle(sh).fill;
                    return { sh: sh, fill: fill && fill !== 'none' };
                });
            }
            if (main === 'count') {
                var txt = e.textContent.trim();
                var m = txt.match(/-?\d[\d,]*(?:\.\d+)?/);
                var to = e.dataset.to !== undefined ? +e.dataset.to : (m ? +m[0].replace(/,/g, '') : 0);
                var dec = e.dataset.decimals !== undefined ? +e.dataset.decimals : (m && m[0].indexOf('.') >= 0 ? m[0].split('.')[1].length : 0);
                it.count = { from: +(e.dataset.from || 0), to: to, decimals: dec,
                             prefix: e.dataset.prefix !== undefined ? e.dataset.prefix : (m ? txt.slice(0, m.index) : ''),
                             suffix: e.dataset.suffix !== undefined ? e.dataset.suffix : (m ? txt.slice(m.index + m[0].length) : ''),
                             comma: e.dataset.comma === '1' || (m && m[0].indexOf(',') >= 0) };
            }
            quickItem(s, el, it);
            s.items.push(it);
        });
        var typed = s.items.filter(function (x) { return x.main === 'type'; });
        if (typed.length) typed.reduce(function (a, b) { return b.t >= a.t ? b : a; }).lastType = true;
        el.querySelectorAll('[data-camt]').forEach(function (c) {
            var keys = c.dataset.camt.split(';').map(function (k) { var v = k.split(',').map(Number); return { t: v[0], x: v[1], y: v[2], z: v[3] || 1 }; })
                .filter(function (k) { return !isNaN(k.t); }).sort(function (a, b) { return a.t - b.t; });
            if (keys.length) s.cams.push({ e: c, keys: keys });
        });
        try { arrowsAfter(s); } catch (e) { /* the arrows keep the times they were given */ }
        markLive(s);
    }

    // ---- ➡️ An arrow comes after what it points at (user, 2026-12-27: "make sure on any scene with a drawn arrow that
    // the arrow comes after the picture/video/graphic (whatever it is pointing to). ... the item needs to be added THEN
    // the arrow gets drawn"). An arrow is timed on its own words, and those can be said before the words that bring in
    // the thing it points at. Whatever times a scene gives, the page draws the arrow when that thing has landed:
    // a chalk note's arrow (its lettering stays on its words), a chalk ring, an arrow or a dotted link drawn in a
    // slide (with its head), an arrow icon. An arrow that comes later anyway keeps its time.
    var ARROW_GAP = 0.08, ARROW_REACH = 90;
    var THINGS = '.cut, .photo-spot, .pic-spot, .card, .plate, .g-plate, .skeleton, .logo, figure, img, video, [data-ico], [data-broll]';
    function arrowsAfter(s) {
        var el = s.el, notes = el.querySelectorAll('.chalk[data-point]'), lines = [];
        s.items.forEach(function (it) {
            if (it.main === 'draw' || /arrow/i.test((it.e.getAttribute('data-ico') || '') + ' ' + (it.e.getAttribute('class') || ''))) lines.push(it);
        });
        var rings = s.items.filter(function (it) { return it.e.classList.contains('chalk-ring'); });
        if (!notes.length && !lines.length && !rings.length) return;
        // The slide is laid out, unseen, to read where things are (every part at rest, before any frame is drawn).
        var shown = el.style.display, seen = el.style.visibility;
        el.style.display = 'block'; el.style.visibility = 'hidden';
        try {
            var sr = el.getBoundingClientRect(), k = sr.width / 1920;
            if (!(k > 0)) return;
            var boxOf = function (e) { var r = e.getBoundingClientRect(); return { x: (r.left - sr.left) / k, y: (r.top - sr.top) / k, w: r.width / k, h: r.height / k }; };
            // A note that lies partly over a footage cut-out moves clear of it: the footage plays over the page and
            // would cover the end of the lettering.
            var films = Array.prototype.map.call(el.querySelectorAll('.cut.footage'), boxOf);
            Array.prototype.forEach.call(notes, function (n) {
                var b = boxOf(n);
                films.forEach(function (f) {
                    var gap = 34;
                    if (b.x + b.w < f.x - gap || b.x > f.x + f.w + gap || b.y + b.h < f.y - gap || b.y > f.y + f.h + gap) return;
                    var left = f.x - gap - (b.x + b.w), right = f.x + f.w + gap - b.x, dx = Math.abs(left) <= right ? left : right;
                    if (Math.abs(dx) > 170 || b.x + dx < 40 || b.x + b.w + dx > 1880) return;
                    n.style.marginLeft = dx.toFixed(0) + 'px';
                });
            });
            var itemOf = new Map();
            s.items.forEach(function (it) { itemOf.set(it.e, it); });
            var marks = new Set(rings.map(function (it) { return it.e; }));
            Array.prototype.forEach.call(el.querySelectorAll('.chalk, .chalk-ring'), function (e) { marks.add(e); });
            var showing = s.t0 + (s.fx && s.fx !== 'cut' && s.fx !== 'none' && s.fxDur > 0 ? s.fxDur * 0.8 : 0);
            // When a thing is there: it and whatever it lies in have come in.
            var landed = function (e) {
                var t = showing;
                for (var n = e; n && n !== el; n = n.parentNode) { var it = itemOf.get(n); if (it && it.main && it.main !== 'zoom' && it.main !== 'press') t = Math.max(t, it.t + Math.min(it.dur || 0, 0.8)); }
                return t;
            };
            var things = [], add = function (e) {
                if (things.indexOf(e) >= 0 || marks.has(e) || e.matches(SHAPES)) return;
                for (var n = e.parentNode; n && n !== el; n = n.parentNode) if (marks.has(n)) return;
                things.push(e);
            };
            s.items.forEach(function (it) { if (it.main && it.main !== 'draw') add(it.e); });
            Array.prototype.forEach.call(el.querySelectorAll(THINGS), add);
            var boxes = things.map(function (e) { return { e: e, b: boxOf(e) }; }).filter(function (x) { return x.b.w > 4 && x.b.h > 4 && x.b.w * x.b.h < 1920 * 1080 * 0.8; });
            var away = function (b, p) { var dx = Math.max(b.x - p[0], 0, p[0] - b.x - b.w), dy = Math.max(b.y - p[1], 0, p[1] - b.y - b.h); return Math.sqrt(dx * dx + dy * dy); };
            // The time the thing at a point is there: every thing the point is on; else the nearest one close by.
            var thereAt = function (p, not) {
                var on = null, near = null, best = ARROW_REACH;
                boxes.forEach(function (x) {
                    if (not && (x.e === not || x.e.contains(not) || not.contains(x.e))) return;
                    var d = away(x.b, p);
                    if (d <= 12) on = Math.max(on === null ? -1e9 : on, landed(x.e));
                    else if (d < best) { best = d; near = landed(x.e); }
                });
                return on !== null ? on : near;
            };
            // The new start: after the thing, with time to be drawn before the slide ends.
            var after = function (t, there, dur) { return there === null || t >= there + ARROW_GAP ? t : Math.max(there, Math.min(there + ARROW_GAP, s.t1 - dur - 0.25)); };
            Array.prototype.forEach.call(notes, function (n) {
                var m = String(n.getAttribute('data-point') || '').trim().split(/[\s,]+/).map(Number);
                if (m.length < 2 || !isFinite(m[0]) || !isFinite(m[1])) return;
                var it = itemOf.get(n), t = it ? it.t : s.t0, at = after(t, thereAt(m, n), 0.3);
                if (at > t) n.__arrowT = at;
            });
            rings.forEach(function (it) {
                var b = boxOf(it.e), there = null;
                boxes.forEach(function (x) {
                    var cx = x.b.x + x.b.w / 2, cy = x.b.y + x.b.h / 2;
                    if (cx > b.x && cx < b.x + b.w && cy > b.y && cy < b.y + b.h) there = Math.max(there === null ? -1e9 : there, landed(x.e));
                });
                it.t = after(it.t, there, it.dur);
            });
            lines.forEach(function (it) {
                var tips = [], heads = [], e = it.e;
                if (it.main !== 'draw') {                       // an arrow icon: its tip is the side it is named for
                    var b = boxOf(e), nm = (e.getAttribute('data-ico') || '') + ' ' + (e.getAttribute('class') || '');
                    if (!e.hasAttribute('data-ico')) return;
                    tips.push(/left/i.test(nm) ? [b.x, b.y + b.h / 2] : /up/i.test(nm) ? [b.x + b.w / 2, b.y] : /down/i.test(nm) ? [b.x + b.w / 2, b.y + b.h] : [b.x + b.w, b.y + b.h / 2]);
                } else it.shapes.forEach(function (x) {
                    var sh = x.sh, len = 0, mtx = null;
                    if (!/^(path|line|polyline)$/i.test(sh.tagName) || !sh.getPointAtLength) return;
                    try { sh.removeAttribute('pathLength'); len = sh.getTotalLength(); mtx = sh.getScreenCTM(); } catch (er) {}
                    if (!(len > 0) || !mtx) { sh.setAttribute('pathLength', '1'); return; }
                    var ends = [0, len].map(function (l) { var q = sh.getPointAtLength(l).matrixTransform(mtx); return [(q.x - sr.left) / k, (q.y - sr.top) / k]; });
                    sh.setAttribute('pathLength', '1');
                    if (sh.getAttribute('marker-end')) tips.push(ends[1]);
                    if (sh.getAttribute('marker-start')) tips.push(ends[0]);
                    // a dotted link joins two things: it waits for both
                    if (/^\s*[01](\.\d+)?[\s,]+\d/.test(sh.getAttribute('stroke-dasharray') || '')) tips.push(ends[0], ends[1]);
                    // a head drawn as a shape of its own, at one of the ends
                    Array.prototype.forEach.call((sh.closest('svg') || el).querySelectorAll('polygon, path, polyline'), function (h) {
                        if (h === sh) return;
                        var hb = boxOf(h);
                        if (hb.w > 130 || hb.h > 130 || hb.w < 6 || hb.h < 6) return;
                        ends.forEach(function (p) {
                            if (away(hb, p) > 14) return;
                            tips.push(p);
                            for (var n = h; n && n !== el; n = n.parentNode) if (itemOf.has(n) && itemOf.get(n) !== it) { heads.push(itemOf.get(n)); break; }
                        });
                    });
                });
                var there = null;
                tips.forEach(function (p) { var w = thereAt(p, e); if (w !== null) there = Math.max(there === null ? -1e9 : there, w); });
                var was = it.t, at = after(was, there, Math.min(it.dur, 0.5));
                if (!(at > was)) return;
                it.t = at;
                it.dur = Math.max(0.25, Math.min(it.dur, s.t1 - 0.2 - at));
                heads.filter(function (h, i) { return heads.indexOf(h) === i; }).forEach(function (h) { h.t = Math.max(h.t, Math.min(h.t + at - was, at + it.dur)); });
            });
        } finally { el.style.display = shown; el.style.visibility = seen; }
    }
    // For the tests: when each arrow of a slide starts.
    window.__xvArrows = function (id) {
        var s = slides.filter(function (x) { return x.el.id === id; })[0];
        if (!s) return null;
        prep(s);
        return s.items.filter(function (it) { return it.main === 'chalk' || it.main === 'draw'; }).map(function (it) {
            return { text: (it.e.textContent || '').trim().slice(0, 30), kind: it.main, t: +it.t.toFixed(3), arrow: +(it.e.__arrowT || it.t).toFixed(3) };
        });
    };

    // The opening plays fast (user, 2026-12-14: "during the hook the animations of each slide can't even
    // finish before the next slide is showing - animation NEED to be faster during the hook phase"). A reveal
    // took its usual 0.5-1.2 s on a card that is up for two seconds, and one cued late was cut off by the
    // next card. On a slide of the opening (data-beat="hook") a reveal takes at most 0.4 s; on any slide
    // shorter than 3 s it takes at most a fifth of the slide, and starts early enough to be still for the
    // last third of it. (A zoom runs the whole slide and typing has its own pace: both keep theirs.)
    function quickItem(s, el, it) {
        var len = s.t1 - s.t0, hook = el.dataset.beat === 'hook', short = len < 3.0;
        if ((!hook && !short) || it.main === 'zoom' || it.main === 'type' || !it.main) return;
        var cap = short ? Math.max(0.18, Math.min(0.4, len * 0.2)) : 0.4;
        if (it.dur > cap) it.dur = cap;
        if (short) {
            var latest = s.t0 + len * 0.66 - it.dur;
            if (it.t > latest) it.t = Math.max(s.t0 + 0.06, latest);
        }
    }

    function ringFor(s, it) {
        if (it.ringEl) return it.ringEl;
        var r = document.createElement('div');
        r.className = 'ring-fx';
        s.el.appendChild(r);
        it.ringEl = r;
        return r;
    }

    function placeRing(s, it) {
        var r = ringFor(s, it);
        var k = stageScale();
        var sr = s.el.getBoundingClientRect(), er = it.e.getBoundingClientRect();
        var cx = (er.left + er.width / 2 - sr.left) / k, cy = (er.top + er.height / 2 - sr.top) / k;
        var d = Math.max(140, Math.max(er.width, er.height) / k * 0.9);
        r.style.left = (cx - d / 2) + 'px'; r.style.top = (cy - d / 2) + 'px';
        r.style.width = d + 'px'; r.style.height = d + 'px';
        it.ringPlaced = true;
    }

    function apply(s, it, t) {
        var e = it.e, o = 1, tf = '', clip = '';
        var r = clamp((t - it.t) / (it.dur || 0.001), 0, 1), p = E.out(r), pb = E.bounce(r), ob = clamp(r * 2.6, 0, 1);
        switch (it.main) {
            case 'rise': o = ob; tf = 'translateY(' + ((1 - pb) * 40).toFixed(2) + 'px)'; break;
            case 'fade': o = p; break;
            case 'left': o = ob; tf = 'translateX(' + (-(1 - pb) * 120).toFixed(2) + 'px)'; break;
            case 'right': o = ob; tf = 'translateX(' + ((1 - pb) * 120).toFixed(2) + 'px)'; break;
            case 'up': o = ob; tf = 'translateY(' + ((1 - pb) * 120).toFixed(2) + 'px)'; break;
            case 'down': o = ob; tf = 'translateY(' + (-(1 - pb) * 120).toFixed(2) + 'px)'; break;
            case 'pop': o = clamp(r * 3, 0, 1); tf = 'scale(' + (0.5 + 0.5 * pb).toFixed(4) + ')'; break;
            case 'stamp': o = clamp(r * 4, 0, 1); tf = 'scale(' + (1 + 0.7 * (1 - pb)).toFixed(4) + ')'; break;
            case 'zoom': o = clamp((t - it.t) / 0.3 + 1, 0, 1); tf = 'scale(' + (1 + 0.07 * E.inout(r)).toFixed(4) + ')'; break;
            // A button pressed (user, 2026-12-04: "show animation of the subscribe button and like button being
            // clicked"): it is there all along, dips as the pointer presses it and comes back.
            case 'press': tf = r > 0 && r < 1 ? 'scale(' + (1 - 0.1 * Math.sin(r * Math.PI)).toFixed(4) + ')' : ''; break;
            // A pointer: glide comes in from its data-move offset to its place; shift stays in its place until
            // its time, then goes on by its data-move offset (its second stop).
            case 'glide': { var qg = E.inout(r); o = clamp(r * 3.3, 0, 1);
                tf = 'translate(' + (it.move[0] * (1 - qg)).toFixed(2) + 'px,' + (it.move[1] * (1 - qg)).toFixed(2) + 'px)'; break; }
            case 'shift': { var qs = E.inout(r);
                tf = qs > 0 ? 'translate(' + (it.move[0] * qs).toFixed(2) + 'px,' + (it.move[1] * qs).toFixed(2) + 'px)' : ''; break; }
            // ✂️ A paper cut-out dropped onto the desk (cut-out boards): it comes down turned and large, and lands.
            // (it lands with a bounce: it is pressed a little flat and past its place, springs back, and settles)
            case 'slap': { var ps = pb; o = clamp(r * 5, 0, 1);
                tf = 'translateY(' + (-(1 - ps) * 90).toFixed(2) + 'px) scale(' + (1 + 0.34 * (1 - ps)).toFixed(4)
                    + ') rotate(' + (-(1 - ps) * 7).toFixed(2) + 'deg)'; break; }
            // ✂️ A chalk note: the lettering is written on from the left, then its arrow is drawn (edit.js).
            case 'chalk': o = t >= it.t ? 1 : 0;
                // (user, 2026-12-21: "the arrows needs to draw faster": the whole mark takes a third of a second, and
                // the arrow starts while the lettering is still coming on, not after it)
                if (!e.classList.contains('chalk-ring')) clip = r >= 0.45 ? 'none' : 'inset(-30% ' + ((1 - E.out(r / 0.45)) * 104).toFixed(2) + '% -30% -4%)';
                // (its arrow waits for the thing it points at: arrowsAfter)
                if (e.__chalk && e.__arrowT) e.__chalk(clamp((t - e.__arrowT) / 0.3, 0, 1), t >= e.__arrowT);
                else if (e.__chalk) e.__chalk(e.classList.contains('chalk-ring') ? r : clamp((r - 0.15) / 0.85, 0, 1), t >= it.t);
                break;
            case 'wipe': clip = r >= 1 ? 'none' : 'inset(-2% ' + ((1 - p) * 102).toFixed(2) + '% -2% -2%)'; break;
            case 'wipe-up': clip = r >= 1 ? 'none' : 'inset(' + ((1 - p) * 102).toFixed(2) + '% -2% -2% -2%)'; break;
            case 'draw':
                it.shapes.forEach(function (x) {
                    x.sh.style.strokeDashoffset = (1 - E.inout(r)).toFixed(4);
                    if (x.fill) x.sh.style.fillOpacity = clamp((r - 0.6) / 0.4, 0, 1).toFixed(3);
                });
                o = t >= it.t ? 1 : 0;
                break;
            case 'count':
                o = clamp(r * 5, 0, 1);
                e.textContent = fmtNum(it.count.from + (it.count.to - it.count.from) * E.inout(r), it.count);
                break;
            case 'type':
                showTyped(it, s, t, r);
                break;
            case 'words':
                it.words.forEach(function (w, j) {
                    var q = E.out(clamp((t - it.t - j * 0.07) / it.dur, 0, 1));
                    w.style.opacity = q.toFixed(3);
                    w.style.transform = 'translateY(' + ((1 - q) * 0.42).toFixed(3) + 'em)';
                });
                break;
        }
        if (it.loop) {
            var w = it.speed, ph = it.ph * 6.283;
            switch (it.loop) {
                case 'float': tf += ' translateY(' + (Math.sin(t * 1.57 * w + ph) * 8).toFixed(2) + 'px)'; break;
                case 'drift': tf += ' translateX(' + (Math.sin(t * 0.45 * w + ph) * 24).toFixed(2) + 'px)'; break;
                case 'spin': tf += ' rotate(' + ((t * 24 * w + ph * 57) % 360).toFixed(2) + 'deg)'; break;
                case 'pulse': tf += ' scale(' + (1 + 0.045 * Math.sin(t * 3.9 * w + ph)).toFixed(4) + ')'; break;
                case 'blink': o *= Math.sin(t * 5.2 * w + ph) > -0.2 ? 1 : 0.25; break;
                case 'twinkle': o *= 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * (1.4 + it.ph) * w + ph * 3)); break;
            }
        }
        if (it.tout !== null && t >= it.tout) {
            var q = E.out(clamp((t - it.tout) / 0.35, 0, 1));
            o *= 1 - q;
            if (it.out === 'down') tf += ' translateY(' + (q * 60).toFixed(2) + 'px)';
            else if (it.out === 'shrink') tf += ' scale(' + (1 - 0.4 * q).toFixed(4) + ')';
        }
        e.style.opacity = o >= 1 ? '' : o.toFixed(3);
        var full = (e.__base + tf).trim();
        e.style.transform = full;
        if (clip) e.style.clipPath = clip === 'none' ? '' : clip;
        if (it.ring) {
            var rr = (t - it.t) / 0.9;
            var ring = ringFor(s, it);
            if (rr >= 0 && rr <= 1) {
                if (!it.ringPlaced) placeRing(s, it);
                var q2 = E.out(rr);
                ring.style.opacity = ((1 - q2) * 0.9).toFixed(3);
                ring.style.transform = 'scale(' + (0.35 + 1.25 * q2).toFixed(4) + ')';
            } else ring.style.opacity = '0';
        }
    }

    function camera(c, t) {
        var k = c.keys, x = k[0].x, y = k[0].y, z = k[0].z;
        for (var i = 1; i < k.length; i++) {
            if (t <= k[i].t) break;
            var q = E.inout(clamp((t - k[i].t) / CAM, 0, 1));
            x += (k[i].x - x) * q; y += (k[i].y - y) * q; z += (k[i].z - z) * q;
        }
        c.e.style.transform = 'translate(' + (960 - x * z).toFixed(2) + 'px,' + (540 - y * z).toFixed(2) + 'px) scale(' + z.toFixed(4) + ')';
    }

    // Scene objects. Text, cards and numbers are not touched. Cinematic swaps
    // in the detailed symbol (already in the page) and moves its parts.
    // Classic leaves the flat symbol still. A hook scene, before the first
    // chapter card, moves a little more.
    var SVGNS = 'http://www.w3.org/2000/svg';
    function sceneHook(node) {
        var sec = node.closest ? node.closest('section') : null;
        if (!sec || HOOK_UNTIL === null || HOOK_UNTIL === undefined || HOOK_UNTIL === '') return false;
        return (+sec.dataset.t0 || 0) < +HOOK_UNTIL - 0.02;
    }
    function mountScene(svg) {
        if (svg.__live) return svg.__live;
        var use = svg.querySelector('use');
        var g = document.createElementNS(SVGNS, 'g');
        if (use) {
            var id = (use.getAttribute('href') || use.getAttribute('xlink:href') || '').replace('#', '');
            var sym = id && document.getElementById(id);
            if (!sym) { svg.__live = null; return null; }
            Array.prototype.forEach.call(sym.childNodes, function (n) { g.appendChild(n.cloneNode(true)); });
            svg.replaceChild(g, use);
        } else if (svg.childNodes.length) {
            while (svg.firstChild) g.appendChild(svg.firstChild);
            svg.appendChild(g);
        } else {
            svg.__live = null;
            return null;
        }
        svg.__live = g;
        return g;
    }
    function slideT0(node) {
        var sec = node.closest ? node.closest('section') : null;
        return sec ? (+sec.dataset.t0 || 0) : 0;
    }
    function botMotion(svg, g, t, i) {
        var phase = i * 0.9;
        var wave = Math.sin(t * 1.25 + phase);
        var bob = wave * 7;
        var sway = Math.sin(t * 0.65 + phase) * 2.2;
        var sy = 1 + wave * 0.035;
        var sx = 1 - wave * 0.028;
        var hop = 0;
        if (svg.dataset.hop && svg.dataset.hop.charAt(0) === '+') {
            var at = slideT0(svg) + parseFloat(svg.dataset.hop.slice(1));
            var dt = t - at;
            if (dt > 0 && dt < 0.42) hop = -Math.sin(dt / 0.42 * Math.PI) * 18;
        }
        g.setAttribute('transform',
            'translate(80 ' + (80 + bob + hop).toFixed(2) + ') rotate(' + sway.toFixed(2) +
            ') scale(' + sx.toFixed(3) + ' ' + sy.toFixed(3) + ') translate(-80 -80)');
        var period = 3.6;
        var closed = ((t + phase) % period) > period - 0.12;
        var eyes = g.querySelectorAll('.sc-eye');
        for (var e = 0; e < eyes.length; e++) {
            eyes[e].setAttribute('ry', closed ? '1.4' : '12');
            eyes[e].setAttribute('opacity', '1');
        }
        var look = g.querySelector('.sc-eyes');
        if (look) {
            var glance = Math.sin(t * 0.5 + phase);
            var gx = 0, gy = 0;
            if (svg.dataset.look === 'hub') {
                if (glance > 0.35) gy = -5;
            } else if (glance > 0.78) gx = 5;
            else if (glance < -0.78) gx = -5;
            look.setAttribute('transform', 'translate(' + gx + ' ' + gy + ')');
        }
    }
    function brandMotion(svg, g, t, i) {
        var phase = i * 1.1;
        var bob = Math.sin(t * 0.85 + phase) * 8;
        var rot = Math.sin(t * 0.38 + phase) * 3.5;
        var age = t - slideT0(svg);
        var tilt = age >= 0 && age < 0.75 ? (1 - age / 0.75) * 16 : 0;
        svg.style.transform = 'perspective(900px) rotateX(' + tilt.toFixed(2) + 'deg)';
        g.setAttribute('transform',
            'translate(260 ' + (260 + bob).toFixed(2) + ') rotate(' + rot.toFixed(2) + ') translate(-260 -260)');
        var glow = g.querySelector('.sc-glow');
        if (glow) glow.setAttribute('opacity', (0.16 + 0.08 * (0.5 + 0.5 * Math.sin(t * 1.1 + phase))).toFixed(3));
        var glint = g.querySelector('.sc-glint');
        if (glint) {
            var u = (t * 0.18 + phase) % 1;
            var on = u > 0.12 && u < 0.72;
            glint.setAttribute('opacity', on ? '0.7' : '0');
            glint.setAttribute('transform', 'translate(' + ((-40 + u * 560).toFixed(1)) + ' 0)');
        }
    }
    // 🧑‍🎨 Cartoon people (user, 2026-12-16: "another scene style called cartoon that we will use symbolize
    // people as cartoons to get the point across"; "the characters don't move and the color scheme breaks from
    // the colors we are using"; then "it still looks pretty primitive and amateur -- this needs to look
    // professionally done"). A scene places <svg data-toon="woman" data-pose="wave" data-mood="happy">. The page
    // builds a jointed figure in the deck's own colours, drawn as flat shapes with no outline: tapered limbs,
    // hands, shoes, a neckline, cut hair with a light streak, and a second tone on every part for depth. It
    // moves by the clock: every pose is a motion, the eyes look about and blink, the mouth moves while that
    // person speaks, and data-enter walks them in. Every frame is set from t alone.
    var TOONS = (window.__EXPLAINER || {}).toons || null;
    var TOON_BUILD = {
        adult: { rx: 45, ry: 49, hy: 90, sy: 164, waist: 226, hip: 262, sw: 45, ww: 35, hw: 37, a1: 50, a2: 46, ar: [13, 11, 9], l1: 58, l2: 52, lr: [16, 13, 10], hand: 11 },
        child: { rx: 45, ry: 47, hy: 184, sy: 246, waist: 284, hip: 310, sw: 35, ww: 30, hw: 31, a1: 35, a2: 32, ar: [10.5, 9, 7.5], l1: 32, l2: 30, lr: [13, 11, 9], hand: 9.5 }
    };
    // Per pose: the arm angles in degrees [left shoulder, left elbow, right shoulder, right elbow]. 0 hangs
    // straight down; a shoulder angle lifts the arm out from the body; an elbow angle carries on the same way.
    var TOON_POSE = {
        stand: [8, 10, 8, 10], wave: [8, 10, 150, -16], point: [8, 10, 86, 4], think: [16, 86, 30, 166],
        cheer: [148, 18, 148, 18], slump: [3, 3, 3, 3], shrug: [30, 96, 30, 96], phone: [8, 10, 26, 140],
        sit: [22, -60, 22, -60], walk: [10, 16, 10, 16], talk: [24, 86, 24, 86]
    };
    function toonHex(v) { return /^#[0-9a-fA-F]{6}$/.test(v || '') ? v : ''; }
    function toonMix(a, b, k) {
        var pa = parseInt(a.slice(1), 16), pb = parseInt(b.slice(1), 16), out = 0;
        for (var s = 16; s >= 0; s -= 8) out = out * 256 + Math.round(((pa >> s) & 255) * (1 - k) + ((pb >> s) & 255) * k);
        return '#' + ('000000' + out.toString(16)).slice(-6);
    }
    function toonEl(tag, attrs, parent) {
        var e = document.createElementNS(SVGNS, tag);
        for (var k in attrs) e.setAttribute(k, attrs[k]);
        if (parent) parent.appendChild(e);
        return e;
    }
    function toonRand(n, phase) { var x = Math.sin(n * 127.1 + phase * 311.7) * 43758.5453; return x - Math.floor(x); }
    // One tapered part of a limb, hanging from (0, 0) to (0, len): round at both ends, with a darker inner side.
    function toonSeg(parent, len, r1, r2, fill, shade, side) {
        toonEl('circle', { r: r1, fill: fill }, parent);
        toonEl('path', { d: 'M' + (-r1) + ' 0 L' + r1 + ' 0 L' + r2 + ' ' + len + ' L' + (-r2) + ' ' + len + ' Z', fill: fill }, parent);
        toonEl('circle', { cy: len, r: r2, fill: fill }, parent);
        toonEl('path', { d: 'M0 ' + (-r1 * 0.2) + ' L' + (-side * r1) + ' 0 L' + (-side * r2) + ' ' + len + ' L0 ' + (len + r2 * 0.2) + ' Z', fill: shade, opacity: 0.55 }, parent);
    }
    function toonHair(who, front, parent, col, lite, band) {
        var p = function (d, fill) { return toonEl('path', { d: d, fill: fill || col }, parent); };
        var streak = function (d) { toonEl('path', { d: d, fill: 'none', stroke: lite, 'stroke-width': 5, 'stroke-linecap': 'round', opacity: 0.7 }, parent); };
        if (!front) {
            if (who === 'woman') p('M-51 -10 C-58 -70 58 -70 51 -10 L55 40 C44 60 22 56 18 36 L-18 36 C-22 56 -44 60 -55 40 Z');
            return null;
        }
        if (who === 'woman') { p('M-47 -4 C-52 -60 26 -72 47 -18 C30 -36 6 -42 -12 -38 C-30 -32 -42 -20 -47 -4 Z'); streak('M-30 -34 C-14 -48 8 -50 24 -42'); }
        else if (who === 'man') { p('M-47 -12 C-54 -64 50 -68 47 -10 C42 -28 28 -40 4 -40 C-20 -42 -40 -32 -47 -12 Z'); p('M-47 -14 L-47 6 C-43 2 -42 -6 -42 -14 Z'); p('M47 -14 L47 6 C43 2 42 -6 42 -14 Z'); streak('M-26 -40 C-8 -52 14 -52 30 -42'); }
        else if (who === 'girl') { p('M-47 -2 C-52 -60 52 -60 47 -2 C36 -28 16 -36 0 -24 C-16 -36 -36 -28 -47 -2 Z'); streak('M-28 -32 C-18 -44 -4 -46 6 -40'); }
        else { p('M-47 -8 C-52 -62 46 -68 47 -14 C38 -30 26 -28 16 -40 C6 -26 -8 -28 -18 -38 C-28 -26 -40 -22 -47 -8 Z'); streak('M-24 -38 C-10 -50 10 -52 26 -44'); }
        return null;
    }
    function toonFace(mood, head, skinShade, hair, child) {
        var dark = '#1b2233', face = toonEl('g', {}, head);
        var line = { fill: 'none', stroke: dark, 'stroke-width': 3.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
        if (mood === 'happy' || child) [-1, 1].forEach(function (s) { toonEl('ellipse', { cx: s * 28, cy: 17, rx: 8.5, ry: 5.5, fill: '#ff8f8f', opacity: 0.3 }, face); });
        var brows = { happy: 'M-25 -13 Q-17 -18 -9 -14 M9 -14 Q17 -18 25 -13', neutral: 'M-25 -13 L-9 -13 M9 -13 L25 -13',
                      sad: 'M-25 -10 L-9 -15 M9 -15 L25 -10', angry: 'M-25 -17 L-8 -10 M8 -10 L25 -17',
                      surprised: 'M-25 -19 Q-17 -24 -9 -20 M9 -20 Q17 -24 25 -19', thinking: 'M-25 -12 L-9 -13 M9 -18 Q17 -23 25 -18' }[mood];
        var browG = toonEl('g', {}, face);
        toonEl('path', { d: brows, fill: 'none', stroke: toonMix(hair, '#1b2233', 0.35), 'stroke-width': 3.8, 'stroke-linecap': 'round' }, browG);
        var big = mood === 'surprised' ? 1.18 : 1, eyes = [];
        [-1, 1].forEach(function (s) {
            var g = toonEl('g', {}, face);
            toonEl('ellipse', { rx: 5.2 * big, ry: 7 * big, fill: dark }, g);
            toonEl('circle', { cx: 1.7, cy: -2.6, r: 1.9, fill: '#ffffff' }, g);
            eyes.push({ g: g, s: s });
        });
        toonEl('path', { d: 'M1 11 q5 6 -3 8', fill: 'none', stroke: skinShade, 'stroke-width': 3.2, 'stroke-linecap': 'round' }, face);
        var mouthG = toonEl('g', {}, face);
        if (mood === 'happy') {
            toonEl('path', { d: 'M-14 24 Q0 28 14 24 Q10 41 0 41 Q-10 41 -14 24 Z', fill: '#5e1f2b' }, mouthG);
            toonEl('path', { d: 'M-12 25 Q0 28.5 12 25 L11 29 Q0 32 -11 29 Z', fill: '#ffffff' }, mouthG);
            toonEl('ellipse', { cx: 0, cy: 37, rx: 6.5, ry: 3.4, fill: '#e8727f' }, mouthG);
        }
        else if (mood === 'sad') toonEl('path', Object.assign({ d: 'M-10 32 Q0 25 10 32' }, line), mouthG);
        else if (mood === 'angry') toonEl('path', Object.assign({ d: 'M-11 32 Q0 24 11 32' }, line), mouthG);
        else if (mood === 'surprised') toonEl('ellipse', { cx: 0, cy: 31, rx: 6, ry: 8.5, fill: '#5e1f2b' }, mouthG);
        else if (mood === 'thinking') toonEl('path', Object.assign({ d: 'M-3 30 Q6 27 12 31' }, line), mouthG);
        else toonEl('path', Object.assign({ d: 'M-9 28 Q0 33 9 28' }, line), mouthG);
        var talk = toonEl('g', {}, face);
        var talkLip = toonEl('ellipse', { cx: 0, cy: 30, rx: 9, ry: 6, fill: '#5e1f2b' }, talk);
        var talkTongue = toonEl('ellipse', { cx: 0, cy: 33, rx: 5, ry: 2.6, fill: '#e8727f' }, talk);
        talk.style.display = 'none';
        return { eyes: eyes, mouth: mouthG, talk: talk, talkLip: talkLip, talkTongue: talkTongue, brows: browG, big: big };
    }
    function toonInkFilter() {
        if (!document.getElementById('toonInk')) {
            var host = toonEl('svg', { width: 0, height: 0, style: 'position:absolute' }, document.body);
            var f = toonEl('filter', { id: 'toonInk', x: '-12%', y: '-12%', width: '124%', height: '124%', 'color-interpolation-filters': 'sRGB' }, toonEl('defs', {}, host));
            toonEl('feMorphology', { 'in': 'SourceAlpha', operator: 'dilate', radius: 2.3, result: 'fat' }, f);
            toonEl('feFlood', { 'flood-color': '#070b16', result: 'ink' }, f);
            toonEl('feComposite', { 'in': 'ink', in2: 'fat', operator: 'in', result: 'edge' }, f);
            var m = toonEl('feMerge', {}, f);
            toonEl('feMergeNode', { 'in': 'edge' }, m); toonEl('feMergeNode', { 'in': 'SourceGraphic' }, m);
        }
        return 'toonInk';
    }
    function toonMount(svg, n) {
        if (svg.__toon !== undefined) return svg.__toon;
        svg.__toon = null;
        if (!TOONS) return null;
        var d = svg.dataset;
        var who = TOONS.who.indexOf(d.toon) >= 0 ? d.toon : 'woman';
        var pose = TOON_POSE[d.pose] ? d.pose : 'stand';
        var mood = TOONS.moods.indexOf(d.mood) >= 0 ? d.mood : 'neutral';
        var child = who === 'girl' || who === 'boy';
        var b = TOON_BUILD[child ? 'child' : 'adult'], cx = TOONS.w / 2;
        while (svg.firstChild) svg.removeChild(svg.firstChild);
        svg.setAttribute('viewBox', '0 0 ' + TOONS.w + ' ' + TOONS.h);
        svg.setAttribute('preserveAspectRatio', 'xMidYMax meet');      // (they stand on the bottom of their box)
        svg.setAttribute('overflow', 'visible');
        svg.style.overflow = 'visible';
        var shirt = toonHex(d.shirt) || TOONS.shirts[n % TOONS.shirts.length], shirtShade = toonMix(shirt, '#0c1526', 0.26), shirtLite = toonMix(shirt, '#ffffff', 0.22);
        var skin = TOONS.skins[d.skin] || toonHex(d.skin) || TOONS.skins.light, skinShade = toonMix(skin, '#7a3b2e', 0.28);
        var hair = TOONS.hairs[d.hair] || toonHex(d.hair) || TOONS.hairs.brown, hairLite = toonMix(hair, '#ffffff', 0.3);
        var legs = TOONS.legs, legShade = toonMix(legs, '#0c1526', 0.3);
        var sit = pose === 'sit', drop = sit ? b.l1 * 0.72 : 0, sw = b.sw + (who === 'man' ? 4 : 0);
        var root = toonEl('g', {}, svg);                                 // comes in, leaves
        var flip = toonEl('g', d.flip === '1' ? { transform: 'translate(' + TOONS.w + ' 0) scale(-1 1)' } : {}, root);
        var foot = b.hip + b.l1 + b.l2;
        toonEl('ellipse', { cx: cx, cy: foot + 16, rx: sw + 40, ry: 9, fill: '#05080f', opacity: 0.45 }, flip);
        if (sit) {
            toonEl('rect', { x: cx - b.hw - 26, y: b.hip + drop + 4, width: 2 * b.hw + 52, height: 16, rx: 8, fill: '#6f7fa6' }, flip);
            toonEl('rect', { x: cx - b.hw - 26, y: b.hip + drop + 12, width: 2 * b.hw + 52, height: 8, rx: 4, fill: '#46557a' }, flip);
            toonEl('path', { d: 'M' + (cx - b.hw - 12) + ' ' + (b.hip + drop + 20) + ' L' + (cx - b.hw - 20) + ' ' + (foot + 12) + ' M' + (cx + b.hw + 12) + ' ' + (b.hip + drop + 20) + ' L' + (cx + b.hw + 20) + ' ' + (foot + 12), fill: 'none', stroke: '#46557a', 'stroke-width': 9, 'stroke-linecap': 'round' }, flip);
        }
        var body = toonEl('g', { filter: 'url(#' + toonInkFilter() + ')' }, flip);     // hops, sways, sits lower; ✒️ one ink edge round the whole figure
        var hairBack = toonEl('g', {}, body);
        toonHair(who, false, hairBack, toonMix(hair, '#0c1526', 0.2), hairLite);
        var tails = [];
        if (who === 'girl') [-1, 1].forEach(function (s) {
            var g = toonEl('g', {}, hairBack);
            toonEl('ellipse', { cx: s * 14, cy: 20, rx: 15, ry: 25, fill: hair }, g);
            toonEl('ellipse', { cx: s * 17, cy: 14, rx: 5, ry: 12, fill: hairLite, opacity: 0.5 }, g);
            toonEl('rect', { x: s * 2 - 6, y: -7, width: 12, height: 10, rx: 4, fill: '#f5b83d' }, g);
            tails.push({ g: g, s: s });
        });
        // Legs: a thigh and a shin each, then the shoe.
        var legArr = [], legLayer = toonEl('g', {}, body), thigh = sit ? b.l1 * 0.3 : b.l1;
        [-1, 1].forEach(function (s) {
            var g1 = toonEl('g', {}, legLayer);
            toonSeg(g1, thigh, b.lr[0], b.lr[1], legs, legShade, s);
            var g2 = toonEl('g', {}, g1);
            toonSeg(g2, b.l2, b.lr[1], b.lr[2], legs, legShade, s);
            var shoe = toonEl('g', { transform: 'translate(0 ' + b.l2 + ') scale(' + s + ' 1)' }, g2), k = b.lr[2] / 10;
            toonEl('path', { d: 'M' + (-11 * k) + ' ' + (-3 * k) + ' L' + (9 * k) + ' ' + (-3 * k) + ' Q' + (25 * k) + ' ' + (1 * k) + ' ' + (25 * k) + ' ' + (11 * k) + ' Q' + (25 * k) + ' ' + (15 * k) + ' ' + (20 * k) + ' ' + (15 * k) + ' L' + (-11 * k) + ' ' + (15 * k) + ' Q' + (-15 * k) + ' ' + (15 * k) + ' ' + (-15 * k) + ' ' + (10 * k) + ' L' + (-15 * k) + ' ' + (1 * k) + ' Q' + (-15 * k) + ' ' + (-3 * k) + ' ' + (-11 * k) + ' ' + (-3 * k) + ' Z', fill: '#eef1f8' }, shoe);
            toonEl('rect', { x: -15 * k, y: 11 * k, width: 40 * k, height: 4 * k, rx: 2 * k, fill: '#9aa6c2' }, shoe);
            legArr.push({ s: s, g1: g1, g2: g2 });
        });
        toonEl('rect', { x: cx - b.hw + 2, y: b.hip - 14, width: 2 * b.hw - 4, height: 26, rx: 11, fill: legs }, legLayer);
        // The torso: shoulders, a waist, a hem (a flared dress for the girl), a neckline, and a darker side.
        var dress = who === 'girl' && !sit, hem = b.hip + (dress ? 28 : 12), hw = b.hw + (dress ? 17 : 0), top = b.sy - 13, ww = who === 'woman' ? b.ww - 3 : b.ww;
        var edgeR = ' L' + (cx + sw - 22) + ' ' + top + ' Q' + (cx + sw) + ' ' + (top + 1) + ' ' + (cx + sw) + ' ' + (b.sy + 12) + ' L' + (cx + ww) + ' ' + b.waist + ' L' + (cx + hw) + ' ' + (hem - 12) + ' Q' + (cx + hw) + ' ' + hem + ' ' + (cx + hw - 12) + ' ' + hem;
        var torso = toonEl('g', {}, body);
        toonEl('path', { d: 'M' + (cx - sw) + ' ' + (b.sy + 12) + ' Q' + (cx - sw) + ' ' + (top + 1) + ' ' + (cx - sw + 22) + ' ' + top + edgeR + ' L' + (cx - hw + 12) + ' ' + hem + ' Q' + (cx - hw) + ' ' + hem + ' ' + (cx - hw) + ' ' + (hem - 12) + ' L' + (cx - ww) + ' ' + b.waist + ' Z', fill: shirt }, torso);
        toonEl('path', { d: 'M' + (cx + sw * 0.3) + ' ' + top + edgeR + ' L' + (cx + hw * 0.3) + ' ' + hem + ' Z', fill: shirtShade, opacity: 0.5 }, torso);
        if (dress) toonEl('path', { d: 'M' + (cx - hw + 3) + ' ' + (hem - 13) + ' L' + (cx + hw - 3) + ' ' + (hem - 13) + ' L' + (cx + hw) + ' ' + (hem - 12) + ' Q' + (cx + hw) + ' ' + hem + ' ' + (cx + hw - 12) + ' ' + hem + ' L' + (cx - hw + 12) + ' ' + hem + ' Q' + (cx - hw) + ' ' + hem + ' ' + (cx - hw) + ' ' + (hem - 12) + ' Z', fill: shirtLite }, torso);
        // Neck and neckline.
        var nw = child ? 10 : 12, neckY = b.hy + b.ry - 10;
        toonEl('rect', { x: cx - nw, y: neckY, width: 2 * nw, height: top - neckY + 12, rx: nw * 0.7, fill: skin }, torso);
        toonEl('rect', { x: cx - nw, y: neckY, width: 2 * nw, height: 12, fill: skinShade, opacity: 0.55 }, torso);
        if (who === 'woman') toonEl('path', { d: 'M' + (cx - 20) + ' ' + top + ' Q' + cx + ' ' + (top + 26) + ' ' + (cx + 20) + ' ' + top + ' Z', fill: skin }, torso);
        else {
            toonEl('path', { d: 'M' + (cx - nw - 6) + ' ' + top + ' Q' + cx + ' ' + (top + 17) + ' ' + (cx + nw + 6) + ' ' + top + ' Z', fill: skin }, torso);
            toonEl('path', { d: 'M' + (cx - nw - 7) + ' ' + (top - 0.5) + ' Q' + cx + ' ' + (top + 19) + ' ' + (cx + nw + 7) + ' ' + (top - 0.5), fill: 'none', stroke: shirtLite, 'stroke-width': 4.5, 'stroke-linecap': 'round' }, torso);
        }
        // The head: ears, the face's own shape with a shadow side, the hair, then the features.
        var head = toonEl('g', {}, body);
        [-1, 1].forEach(function (s) { toonEl('ellipse', { cx: s * (b.rx - 1), cy: 6, rx: 7.5, ry: 9.5, fill: s > 0 ? skinShade : skin }, head); });
        toonEl('ellipse', { rx: b.rx, ry: b.ry, fill: skin }, head);
        toonEl('path', { d: 'M0 ' + (-b.ry) + ' A' + b.rx + ' ' + b.ry + ' 0 0 1 0 ' + b.ry + ' A' + (b.rx * 0.66) + ' ' + b.ry + ' 0 0 0 0 ' + (-b.ry) + ' Z', fill: skinShade, opacity: 0.42 }, head);
        toonHair(who, true, head, hair, hairLite);
        var face = toonFace(mood, head, skinShade, hair, child);
        // Arms last: they pass in front. A sleeve, a forearm (bare for a child), a cuff, a hand with a thumb.
        var arms = [], armLayer = toonEl('g', {}, body);
        [-1, 1].forEach(function (s) {
            var g1 = toonEl('g', {}, armLayer);
            toonSeg(g1, b.a1, b.ar[0], b.ar[1], shirt, shirtShade, s);
            var g2 = toonEl('g', {}, g1);
            toonSeg(g2, b.a2, b.ar[1], b.ar[2], child ? skin : shirt, child ? skinShade : shirtShade, s);
            if (!child) toonEl('rect', { x: -b.ar[2] - 1, y: b.a2 - 8, width: 2 * b.ar[2] + 2, height: 8, rx: 3, fill: shirtLite }, g2);
            else toonEl('rect', { x: -b.ar[1] - 1.5, y: -5, width: 2 * b.ar[1] + 3, height: 9, rx: 4, fill: shirtLite }, g2);
            var hand = toonEl('g', { transform: 'translate(0 ' + (b.a2 + b.hand * 0.55) + ')' }, g2);
            if (pose === 'phone' && s === 1) {
                toonEl('rect', { x: -15, y: -8, width: 30, height: 50, rx: 7, fill: '#1c2438' }, hand);
                toonEl('rect', { x: -11, y: -3, width: 22, height: 38, rx: 3, fill: '#4c8dff' }, hand);
                toonEl('rect', { x: -7, y: 3, width: 14, height: 4, rx: 2, fill: '#cfe0ff' }, hand);
            }
            if (pose === 'point' && s === 1) toonEl('rect', { x: -4.2, y: 2, width: 8.4, height: b.hand * 2.1, rx: 4.2, fill: skin }, hand);
            toonEl('ellipse', { rx: b.hand * 0.92, ry: b.hand, fill: skin }, hand);
            toonEl('ellipse', { cx: s * b.hand * 0.82, cy: -b.hand * 0.1, rx: b.hand * 0.36, ry: b.hand * 0.56, transform: 'rotate(' + (s * -24) + ')', fill: skin }, hand);
            toonEl('path', { d: 'M' + (-s * b.hand * 0.9) + ' 0 A' + (b.hand * 0.92) + ' ' + b.hand + ' 0 0 ' + (s > 0 ? 0 : 1) + ' 0 ' + b.hand + ' L0 0 Z', fill: skinShade, opacity: 0.3 }, hand);
            arms.push({ s: s, g1: g1, g2: g2 });
        });
        svg.__toon = { root: root, body: body, head: head, hairBack: hairBack, tails: tails, torso: torso, arms: arms, legs: legArr, face: face, b: b, cx: cx, sw: sw,
                       pose: pose, mood: mood, sit: sit, drop: drop, thigh: thigh, phase: n * 1.37 + 0.4,
                       t0: d.t !== undefined ? +d.t : null, enter: d.enter === 'left' ? -1 : d.enter === 'right' ? 1 : 0,
                       sayR: d.sayR !== undefined ? +d.sayR : null, flipped: d.flip === '1', sec: svg.closest('section') };
        return svg.__toon;
    }
    var TOON_WALK_IN = 0.95, TOON_RISE = 0.34;
    function toonMotion(t) {
        if (!TOONS) return;
        var nodes = document.querySelectorAll('svg[data-toon]');
        for (var i = 0; i < nodes.length; i++) {
            var m = toonMount(nodes[i], i);
            if (!m || (m.sec && !m.sec.classList.contains('on'))) continue;
            var b = m.b, ph = m.phase, sin = Math.sin, pose = m.pose;
            var s0 = m.sec ? (+m.sec.dataset.t0 || 0) : 0, born = m.t0 !== null ? m.t0 : s0;
            // Coming in: a walk from the side, or a quick rise.
            var alpha = 1, walking = pose === 'walk' ? 1 : 0;
            if (m.enter) {
                var a = clamp((t - born) / TOON_WALK_IN, 0, 1), e = 1 - Math.pow(1 - a, 2);
                alpha = t < born ? 0 : 1;
                if (a < 1) walking = Math.max(walking, 1 - a * a);
                m.root.setAttribute('transform', 'translate(' + (m.enter * (1 - e) * 460).toFixed(1) + ' 0)');
            } else {
                var r = clamp((t - born) / TOON_RISE, 0, 1), re = 1 - Math.pow(1 - r, 3);
                alpha = m.t0 !== null ? r : 1;
                m.root.setAttribute('transform', 'translate(0 ' + (m.t0 !== null ? (1 - re) * 46 : 0).toFixed(1) + ')');
            }
            m.root.style.opacity = alpha >= 1 ? '' : alpha.toFixed(3);
            if (alpha <= 0) continue;
            var P = TOON_POSE[pose], sl = P[0], el = P[1], sr = P[2], er = P[3];
            var hop = 0, lean = 0, headTilt = sin(t * 0.9 + ph) * 1.8, headDrop = 0, look = [0, 0];
            var hip = [4, 4], knee = [0, 0], bob = sin(t * 1.9 + ph);
            // Speaking: the mouth, and for "talk" the hands.
            var saying = m.sayR !== null && t >= s0 + m.sayR - 0.05 && t < s0 + m.sayR + TOONS.say;
            if (pose === 'talk' && m.sayR === null) saying = true;
            if (pose === 'stand') { lean = sin(t * 0.7 + ph) * 1.6; sl += sin(t * 1.1 + ph) * 3; sr += sin(t * 1.1 + ph + 2) * 3; }
            else if (pose === 'wave') { er += sin(t * 9 + ph) * 24; sr += sin(t * 4.5 + ph) * 5; headTilt += 4; lean = 1.5; }
            else if (pose === 'point') { var jab = Math.max(0, sin(t * 3.2 + ph)); sr += jab * 5; er += jab * 4; lean = -2; look = [2, 0]; }
            else if (pose === 'think') { headTilt = -7 + sin(t * 0.8 + ph) * 3; er += sin(t * 2.4 + ph) * 3; look = [1.6, -1.8]; }
            else if (pose === 'cheer') { var pump = sin(t * 8 + ph); sl += pump * 9; sr -= pump * 9; el += pump * 10; er -= pump * 10; hop = -Math.abs(sin(t * 4 + ph)) * 16; knee = [hop < -8 ? 0 : 6, hop < -8 ? 0 : 6]; }
            else if (pose === 'slump') { headDrop = 13 + bob * 2.5; headTilt = 9; lean = 3; look = [0, 2]; sl += bob; sr -= bob; }
            else if (pose === 'shrug') { var up = Math.max(0, sin(t * 2.3 + ph)); sl += up * 12; sr += up * 12; el -= up * 8; er -= up * 8; headTilt = up * 6 * (i % 2 ? 1 : -1); headDrop = up * 3; }
            else if (pose === 'phone') { headDrop = 6; headTilt = 5; look = [1.2, 2.4]; er += sin(t * 7 + ph) * 2.2; sr += sin(t * 1.3 + ph) * 2; }
            else if (pose === 'sit') { el += sin(t * 13 + ph) * 5; er += sin(t * 13 + ph + 1.9) * 5; look = [0, 2]; headDrop = 3; hip = [10, 10]; }
            else if (pose === 'talk') { sl += sin(t * 3.1 + ph) * 9; sr += sin(t * 3.1 + ph + 1.7) * 9; el += sin(t * 4.3 + ph) * 12; er += sin(t * 4.3 + ph + 2.2) * 12; headTilt += sin(t * 2.6 + ph) * 3; }
            if (walking > 0) {
                var w = sin(t * 7.5 + ph), w2 = Math.cos(t * 7.5 + ph);
                hip = [4 + Math.max(0, w) * 15 * walking, 4 + Math.max(0, -w) * 15 * walking];
                knee = [-Math.max(0, w) * 26 * walking, -Math.max(0, -w) * 26 * walking];
                sl += w2 * 14 * walking; sr -= w2 * 14 * walking;
                hop += -Math.abs(w) * 5 * walking; lean += w * 2.4 * walking;
            }
            // The body: breathing from the feet up, a lean, a hop.
            var foot = b.hip + b.l1 + b.l2, breathe = 1 + 0.012 * bob;
            m.body.setAttribute('transform', 'translate(' + m.cx + ' ' + foot + ') rotate(' + lean.toFixed(2) + ') translate(' + (-m.cx) + ' ' + (-foot + hop + m.drop).toFixed(2) + ')');
            m.torso.setAttribute('transform', 'translate(0 ' + b.hip + ') scale(1 ' + breathe.toFixed(4) + ') translate(0 ' + (-b.hip) + ')');
            var hy = b.hy + headDrop - (breathe - 1) * (b.hip - b.hy);
            var ht = 'translate(' + m.cx + ' ' + (hy + b.ry).toFixed(2) + ') rotate(' + headTilt.toFixed(2) + ') translate(0 ' + (-b.ry) + ')';
            m.head.setAttribute('transform', ht);
            m.hairBack.setAttribute('transform', ht);
            for (var z = 0; z < m.tails.length; z++) {      // a girl's bunches swing a beat behind her head
                var T2 = m.tails[z];
                T2.g.setAttribute('transform', 'translate(' + (T2.s * (b.rx + 2)) + ' -4) rotate(' + (T2.s * -14 + sin(t * 2.2 + ph - 0.6) * 5 - headTilt * 0.6 - hop * 0.5).toFixed(2) + ')');
            }
            var sy = b.sy + 3 - (breathe - 1) * (b.hip - b.sy);
            for (var k = 0; k < 2; k++) {
                var A = m.arms[k], S = k ? sr : sl, E = k ? er : el;
                A.g1.setAttribute('transform', 'translate(' + (m.cx + A.s * (m.sw - b.ar[0] * 0.75)) + ' ' + sy.toFixed(2) + ') rotate(' + (-A.s * S).toFixed(2) + ')');
                A.g2.setAttribute('transform', 'translate(0 ' + b.a1 + ') rotate(' + (-A.s * E).toFixed(2) + ')');
                var L = m.legs[k];
                L.g1.setAttribute('transform', 'translate(' + (m.cx + L.s * (b.hw - b.lr[0] + 1)) + ' ' + (b.hip - 4) + ') rotate(' + (-L.s * hip[k]).toFixed(2) + ')');
                L.g2.setAttribute('transform', 'translate(0 ' + m.thigh.toFixed(1) + ') rotate(' + (L.s * hip[k] + knee[k] * (m.sit ? 0 : 1)).toFixed(2) + ')');
            }
            // The face: a glance now and then, a blink, the mouth while speaking.
            var beat = Math.floor((t + ph) / 2.1), part = ((t + ph) / 2.1) - beat, gl = toonRand(beat, ph);
            var gx = look[0] + (gl > 0.55 ? (toonRand(beat + 9, ph) - 0.5) * 5 : 0) * Math.min(1, part * 6);
            var gy = look[1] + (gl > 0.8 ? -1.2 : 0);
            var period = 3.3, closed = ((t + ph * 2) % period) > period - 0.13;
            for (var q = 0; q < 2; q++) {
                var E2 = m.face.eyes[q];
                E2.g.setAttribute('transform', 'translate(' + (E2.s * 17 + clamp(gx, -3, 3)).toFixed(2) + ' ' + (2 + clamp(gy, -3, 3)).toFixed(2) + ') scale(1 ' + (closed ? 0.12 : 1) + ')');
            }
            if (saying) {
                var open = 0.25 + 0.75 * Math.abs(sin(t * 11.5 + ph) * sin(t * 3.7 + ph * 2));
                m.face.talkLip.setAttribute('ry', (2.5 + 8 * open).toFixed(2));
                m.face.talkLip.setAttribute('rx', (10 - 2.5 * open).toFixed(2));
                m.face.talkTongue.setAttribute('opacity', open > 0.5 ? '1' : '0');
            }
            m.face.talk.style.display = saying ? '' : 'none';
            m.face.mouth.style.display = saying ? 'none' : '';
        }
    }
    // 🎭 Cartoon sets (user, 2026-12-17: "the cartoon style still needs a lot of work -- it isn't as rich ... with
    // backgrounds and depth", with screenshots of staged rooms, a skyline through a window, lamps, light rays and
    // small people far back; "have my own style spin to it ... I dont' want an exact copy cat"). A cartoon scene
    // names a place (data-set on its section) and the page draws that place in layers, in the deck's own navy and
    // gold: the view through the window, the back wall, the furniture, the floor the people stand on, things close
    // to the camera (out of focus), then light: lamp glow, rays, dust, dark corners. The layers slide against each
    // other as the camera drifts, lamps flicker, clouds move, lights blink. Our own look: a place at blue hour,
    // lit by warm lamps, with thin light-ink edges and no black outline. Every frame is set from t alone.
    var TS_FLOOR = 800, TS_NAVY = '#0c1526';
    var TSC = { wall: '#1f2f52', wallTop: '#15213c', trim: '#2f4470', floor: '#2b3557', floorFar: '#1c2440', wood: '#46406a', woodLite: '#5a5484',
                dark: '#111a30', glass: '#274172', gold: '#f5b83d', ink: '#f2f4f8', soft: '#33497a', softLite: '#415a92' };
    var TS_OL = { stroke: '#f2f4f8', 'stroke-opacity': 0.24, 'stroke-width': 3, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' };
    function tsMerge(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in (b || {})) o[k] = b[k]; return o; }
    // ✒️ The ink line (user, 2026-12-17, of the reference video: "this is the referenc model for my cartoon look
    // and feel"): every solid thing in a place has a dark drawn edge, as a pen would leave. Soft light, tints
    // and tiny details have none.
    var TS_INK = '#070b16';
    function tsInk(fill, o, big) {
        if (!big || typeof fill !== 'string' || fill.charAt(0) !== '#' || (o && (o.stroke || o.style || (o.opacity !== undefined && o.opacity < 0.6)))) return o;
        return tsMerge({ stroke: TS_INK, 'stroke-width': 3.6, 'stroke-linejoin': 'round', 'paint-order': 'stroke' }, o);
    }
    function tsR(p, x, y, w, h, fill, o) { return toonEl('rect', tsMerge({ x: x, y: y, width: w, height: h, fill: fill }, tsInk(fill, o, w * h > 1400 && w > 9 && h > 9)), p); }
    function tsP(p, d, fill, o) { return toonEl('path', tsMerge({ d: d, fill: fill }, tsInk(fill, o, true)), p); }
    function tsC(p, cx, cy, r, fill, o) { return toonEl('circle', tsMerge({ cx: cx, cy: cy, r: r, fill: fill }, tsInk(fill, o, r > 9)), p); }
    function tsE(p, cx, cy, rx, ry, fill, o) { return toonEl('ellipse', tsMerge({ cx: cx, cy: cy, rx: rx, ry: ry, fill: fill }, tsInk(fill, o, rx > 12 && ry > 8)), p); }
    function tsTint(c, k) { return toonMix(c, TS_NAVY, k === undefined ? 0.4 : k); }
    function tsGrad(st, kind, attrs, stops) {
        var id = 'tsg' + st.n + '_' + (st.gid++), el = toonEl(kind, tsMerge({ id: id }, attrs), st.defs);
        stops.forEach(function (s) { toonEl('stop', { offset: s[0], 'stop-color': s[1], 'stop-opacity': s[2] === undefined ? 1 : s[2] }, el); });
        return 'url(#' + id + ')';
    }
    function tsLayer(st, f, parent, rel) {             // a depth layer: f = 1 is where the people stand
        var g = toonEl('g', {}, parent || st.back);
        st.layers.push({ g: g, k: f - (rel === undefined ? 1 : rel) });
        return g;
    }
    function tsSky(st, g, dusk) {
        var top = dusk ? '#141d3d' : '#0a1222', mid = dusk ? toonMix('#a78bfa', TS_NAVY, 0.6) : '#1b2c4a';
        var low = dusk ? toonMix('#f08fc0', '#33265a', 0.35) : '#2c4a86', rim = dusk ? toonMix('#f5b83d', '#f08fc0', 0.45) : '#4c79c9';
        tsR(g, -300, -200, 2520, 1200, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, top], [0.42, mid], [0.7, low], [0.86, rim]]));
        for (var i = 0; i < 46; i++) {
            var c = tsC(g, -200 + toonRand(i, 3.1) * 2320, -60 + toonRand(i, 5.7) * (dusk ? 330 : 520), 1.2 + toonRand(i, 8.3) * 1.8, '#f2f4f8', { opacity: 0.7 });
            st.blink.push({ el: c, sp: 0.7 + toonRand(i, 1.9) * 1.6, ph: i * 2.3, lo: 0.25, hi: 0.9 });
        }
        var mx = 1380, my = 190;
        tsC(g, mx, my, 150, tsGrad(st, 'radialGradient', {}, [[0, '#f2f4f8', 0.3], [1, '#f2f4f8', 0]]));
        tsC(g, mx, my, 52, '#f6f1dc');
        tsC(g, mx - 16, my - 12, 9, '#dcd6bd', { opacity: 0.7 }); tsC(g, mx + 14, my + 14, 13, '#dcd6bd', { opacity: 0.55 });
        for (var k = 0; k < 4; k++) {                  // long flat clouds, stacked in two tones
            var cg = toonEl('g', {}, g), cy = 150 + k * 105 + toonRand(k, 2.2) * 40, w = 260 + toonRand(k, 4.4) * 240;
            tsE(cg, 0, 0, w, 22, dusk ? toonMix('#a78bfa', '#33265a', 0.3) : '#31497c', { opacity: 0.7 });
            tsE(cg, w * 0.18, 13, w * 0.72, 15, dusk ? toonMix('#f08fc0', '#33265a', 0.2) : '#3f5c98', { opacity: 0.6 });
            st.drift.push({ g: cg, x: -300 + toonRand(k, 9.9) * 2400, y: cy, v: 5 + toonRand(k, 6.1) * 7 });
        }
    }
    function tsSkyline(st, g, base, seed, fill, lo, hi, lit) {
        for (var x = -260, i = 0; x < 2200; i++) {
            var w = 80 + toonRand(i, seed) * 110, h = lo + toonRand(i, seed + 3) * (hi - lo);
            tsR(g, x, base - h, w, h + 400, fill);
            if (toonRand(i, seed + 5) > 0.6) tsR(g, x + w * 0.3, base - h - 26, w * 0.4, 28, fill);
            if (lit) for (var r = 0; r < Math.floor(h / 46); r++) for (var c = 0; c < Math.floor(w / 34); c++) {
                var v = toonRand(i * 37 + r * 7 + c, seed + 9);
                if (v < 0.36) continue;
                var win = tsR(g, x + 12 + c * 34, base - h + 16 + r * 46, 16, 24, v > 0.86 ? '#f2f4f8' : '#f5b83d', { opacity: v > 0.86 ? 0.5 : 0.72, rx: 2 });
                if (v > 0.93) st.blink.push({ el: win, sp: 0.35, ph: v * 40, lo: 0.08, hi: 0.72 });
            }
            x += w + 6 + toonRand(i, seed + 7) * 30;
        }
    }
    // A window in the back wall: the view sits further away and slides behind the frame.
    function tsWindow(st, wall, x, y, w, h, panes, view, curtains) {
        var id = 'tsc' + st.n + '_' + (st.gid++), cp = toonEl('clipPath', { id: id }, st.defs);
        tsR(cp, x, y, w, h, '#fff', { rx: 6 });
        var hole = toonEl('g', { 'clip-path': 'url(#' + id + ')' }, wall), far = tsLayer(st, 0.3, hole, st.wallF);
        view(far);
        tsP(hole, 'M' + (x + w * 0.16) + ' ' + y + ' l' + (w * 0.13) + ' 0 l' + (-h * 0.42) + ' ' + h + ' l' + (-w * 0.13) + ' 0 Z M' + (x + w * 0.62) + ' ' + y + ' l' + (w * 0.05) + ' 0 l' + (-h * 0.42) + ' ' + h + ' l' + (-w * 0.05) + ' 0 Z', '#ffffff', { opacity: 0.07 });
        tsR(wall, x, y, w, h, 'none', { stroke: '#3d5486', 'stroke-width': 16, rx: 6 });
        tsR(wall, x, y, w, h, 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.22, 'stroke-width': 3, rx: 6 });
        for (var i = 1; i < panes; i++) tsR(wall, x + w * i / panes - 5, y, 10, h, '#3d5486');
        tsR(wall, x, y + h * 0.36, w, 8, '#3d5486');
        tsR(wall, x - 26, y + h + 4, w + 52, 22, '#4a639a', { rx: 5 });
        tsR(wall, x - 26, y + h + 4, w + 52, 5, '#f2f4f8', { opacity: 0.22, rx: 2 });
        if (curtains) [-1, 1].forEach(function (s) {
            var cx = s < 0 ? x - 46 : x + w + 46, cw = 110, col = tsTint(curtains, 0.42), g = toonEl('g', {}, wall);
            tsP(g, 'M' + (cx - cw / 2) + ' ' + (y - 44) + ' L' + (cx + cw / 2) + ' ' + (y - 44) + ' Q' + (cx + cw / 2 - s * 22) + ' ' + (y + h * 0.5) + ' ' + (cx + cw / 2 + s * 6) + ' ' + (y + h + 70) + ' L' + (cx - cw / 2 + s * 6) + ' ' + (y + h + 70) + ' Q' + (cx - cw / 2 - s * 22) + ' ' + (y + h * 0.5) + ' ' + (cx - cw / 2) + ' ' + (y - 44) + ' Z', col);
            for (var f = 0; f < 3; f++) tsP(g, 'M' + (cx - 30 + f * 30) + ' ' + (y - 40) + ' q' + (-s * 14) + ' ' + (h * 0.5) + ' ' + (s * 4) + ' ' + (h + 104), 'none', { stroke: toonMix(col, '#000814', 0.35), 'stroke-width': 7, opacity: 0.6 });
        });
        if (curtains) tsR(wall, x - 130, y - 58, w + 260, 14, '#5a5484', { rx: 7 });
        // Its light on the floor.
        tsP(st.floor, 'M' + (x + w * 0.1) + ' ' + TS_FLOOR + ' L' + (x + w * 0.9) + ' ' + TS_FLOOR + ' L' + (x + w * 1.25 + 260) + ' 1100 L' + (x - w * 0.05 + 260) + ' 1100 Z', '#8fb4ff', { opacity: 0.07 });
    }
    function tsRoom(st, opt) {                          // wall, floor and the join between them
        opt = opt || {};
        var wall = st.wall;
        tsR(wall, -300, -200, 2520, TS_FLOOR + 200, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, opt.wallTop || TSC.wallTop], [1, opt.wall || TSC.wall]]));
        if (opt.panels !== false) {
            for (var x = -200; x < 2200; x += 260) tsR(wall, x, 70, 220, TS_FLOOR - 260, 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.06, 'stroke-width': 3, rx: 8 });
            tsR(wall, -300, TS_FLOOR - 150, 2520, 6, '#f2f4f8', { opacity: 0.07 });
        }
        var fl = st.floor;
        tsR(fl, -300, TS_FLOOR, 2520, 400, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, opt.floorFar || TSC.floorFar], [1, opt.floor || TSC.floor]]));
        var vy = TS_FLOOR - 300;
        for (var i = -16; i <= 16; i++) {
            var xb = 960 + i * 200, xt = 960 + (xb - 960) * (TS_FLOOR - vy) / (1100 - vy);
            tsP(fl, 'M' + xt.toFixed(1) + ' ' + TS_FLOOR + ' L' + xb + ' 1100', 'none', { stroke: '#0c1526', 'stroke-opacity': 0.42, 'stroke-width': 3 });
        }
        if (opt.tiles) for (var k = 1; k < 6; k++) { var yy = TS_FLOOR + k * k * 11 + 8; tsR(fl, -300, yy, 2520, 2.5, '#0c1526', { opacity: 0.42 }); }
        tsR(fl, -300, TS_FLOOR - 24, 2520, 26, TSC.trim);
        tsR(fl, -300, TS_FLOOR - 24, 2520, 4, '#f2f4f8', { opacity: 0.2 });
        tsR(fl, -300, TS_FLOOR, 2520, 40, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#060a14', 0.5], [1, '#060a14', 0]]));
    }
    function tsGlow(st, g, x, y, r, col, k) {
        var c = tsC(g, x, y, r, tsGrad(st, 'radialGradient', {}, [[0, col, k], [0.45, col, k * 0.36], [1, col, 0]]), { style: 'mix-blend-mode:screen' });
        st.flick.push({ el: c, ph: x * 0.013 });
        return c;
    }
    function tsPool(st, x, rx) { tsE(st.floor, x, 930, rx, rx * 0.19, tsGrad(st, 'radialGradient', {}, [[0, '#f5b83d', 0.2], [1, '#f5b83d', 0]])); }
    function tsPendant(st, g, x, len, glow) {
        tsR(g, x - 2, -100, 4, len + 100, '#5a6c9a');
        tsP(g, 'M' + (x - 26) + ' ' + len + ' L' + (x + 26) + ' ' + len + ' L' + (x + 62) + ' ' + (len + 44) + ' L' + (x - 62) + ' ' + (len + 44) + ' Z', '#f5b83d');
        tsP(g, 'M' + x + ' ' + len + ' L' + (x + 26) + ' ' + len + ' L' + (x + 62) + ' ' + (len + 44) + ' L' + (x + 16) + ' ' + (len + 44) + ' Z', '#c98a1c', { opacity: 0.6 });
        tsE(g, x, len + 46, 50, 9, '#fff3d0');
        if (glow !== false) { tsGlow(st, st.glow, x, len + 60, 330, '#ffd27a', 0.5); tsPool(st, x, 360); }
        st.rays.push(tsP(st.glow, 'M' + (x - 52) + ' ' + (len + 48) + ' L' + (x + 52) + ' ' + (len + 48) + ' L' + (x + 330) + ' 1000 L' + (x - 330) + ' 1000 Z',
            tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#ffd27a', 0.2], [1, '#ffd27a', 0]]), { style: 'mix-blend-mode:screen' }));
    }
    function tsFloorLamp(st, g, x, base) {
        tsR(g, x - 4, base - 330, 8, 330, '#6c7ca6'); tsE(g, x, base, 46, 10, '#6c7ca6');
        tsP(g, 'M' + (x - 38) + ' ' + (base - 420) + ' L' + (x + 38) + ' ' + (base - 420) + ' L' + (x + 66) + ' ' + (base - 320) + ' L' + (x - 66) + ' ' + (base - 320) + ' Z', '#f5b83d');
        tsP(g, 'M' + (x + 4) + ' ' + (base - 420) + ' L' + (x + 38) + ' ' + (base - 420) + ' L' + (x + 66) + ' ' + (base - 320) + ' L' + (x + 20) + ' ' + (base - 320) + ' Z', '#c98a1c', { opacity: 0.55 });
        tsGlow(st, st.glow, x, base - 350, 380, '#ffd27a', 0.55); tsPool(st, x, 330);
    }
    function tsPlant(g, x, base, s, col) {
        var leaf = tsTint(col || '#6bcb77', 0.28), dark = tsTint(col || '#6bcb77', 0.5), pot = tsTint('#f05252', 0.38);
        [[-52, -150, -1], [-22, -220, -1], [8, -250, 1], [36, -200, 1], [60, -130, 1]].forEach(function (L, i) {
            tsP(g, 'M' + x + ' ' + (base - 60 * s) + ' Q' + (x + L[0] * s * 0.2) + ' ' + (base + L[1] * s * 0.7) + ' ' + (x + L[0] * s) + ' ' + (base + L[1] * s) + ' Q' + (x + L[0] * s * 0.75 + L[2] * 16 * s) + ' ' + (base + L[1] * s * 0.5) + ' ' + x + ' ' + (base - 60 * s) + ' Z', i % 2 ? dark : leaf);
        });
        tsP(g, 'M' + (x - 44 * s) + ' ' + (base - 70 * s) + ' L' + (x + 44 * s) + ' ' + (base - 70 * s) + ' L' + (x + 34 * s) + ' ' + base + ' L' + (x - 34 * s) + ' ' + base + ' Z', pot);
        tsP(g, 'M' + (x + 6 * s) + ' ' + (base - 70 * s) + ' L' + (x + 44 * s) + ' ' + (base - 70 * s) + ' L' + (x + 34 * s) + ' ' + base + ' L' + (x + 4 * s) + ' ' + base + ' Z', '#0c1526', { opacity: 0.25 });
        tsR(g, x - 50 * s, base - 80 * s, 100 * s, 16 * s, toonMix(pot, '#ffffff', 0.12), { rx: 5 });
    }
    function tsShelf(g, x, y, w, seed) {
        var cols = ['#f05252', '#4c8dff', '#f5b83d', '#5dbea3', '#a78bfa', '#f08fc0', '#6bcb77'];
        for (var bx = x + 14, i = 0; bx < x + w - 40; i++) {
            var bw = 20 + toonRand(i, seed) * 20, bh = 70 + toonRand(i, seed + 2) * 60, lean = toonRand(i, seed + 4) > 0.86;
            if (toonRand(i, seed + 6) > 0.84) { bx += 40; continue; }
            var c = tsTint(cols[Math.floor(toonRand(i, seed + 8) * cols.length)], 0.36);
            var b = tsR(g, bx, y - bh, bw, bh, c, { rx: 3 });
            if (lean) b.setAttribute('transform', 'rotate(-12 ' + bx + ' ' + y + ')');
            tsR(g, bx + 4, y - bh + 12, bw - 8, 5, '#f2f4f8', { opacity: 0.3, transform: lean ? 'rotate(-12 ' + bx + ' ' + y + ')' : '' });
            bx += bw + 3 + (lean ? 16 : 0);
        }
        tsR(g, x, y, w, 16, TSC.wood, { rx: 4 }); tsR(g, x, y, w, 4, '#f2f4f8', { opacity: 0.2 });
        tsR(g, x + 24, y + 16, 10, 26, TSC.dark); tsR(g, x + w - 34, y + 16, 10, 26, TSC.dark);
    }
    function tsFrame(g, x, y, w, h, col) {
        tsR(g, x, y, w, h, TSC.wood, { rx: 6 }); tsR(g, x + 12, y + 12, w - 24, h - 24, tsTint(col, 0.55));
        tsP(g, 'M' + (x + 12) + ' ' + (y + h - 12) + ' l' + (w * 0.3) + ' ' + (-h * 0.4) + ' l' + (w * 0.2) + ' ' + (h * 0.22) + ' l' + (w * 0.14) + ' ' + (-h * 0.16) + ' L' + (x + w - 12) + ' ' + (y + h - 12) + ' Z', tsTint(col, 0.3));
        tsC(g, x + w * 0.72, y + h * 0.32, h * 0.09, '#f5b83d', { opacity: 0.8 });
    }
    function tsMonitor(st, g, x, base, w, col, wave) {
        var h = w * 0.6;
        tsR(g, x - 8, base - 34, 16, 34, '#6c7ca6'); tsR(g, x - w * 0.22, base - 8, w * 0.44, 8, '#6c7ca6', { rx: 4 });
        tsR(g, x - w / 2, base - 34 - h, w, h, '#0a101f', { rx: 8 });
        tsR(g, x - w / 2 + 8, base - 26 - h, w - 16, h - 16, tsTint(col, 0.72), { rx: 4 });
        var d = '', n = 9;
        for (var i = 0; i <= n; i++) d += (i ? ' L' : 'M') + (x - w / 2 + 18 + (w - 36) * i / n).toFixed(1) + ' ' + (base - 34 - h / 2 + (toonRand(i, wave) - 0.5) * h * 0.5).toFixed(1);
        tsP(g, d, 'none', { stroke: col, 'stroke-width': 4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
        st.blink.push({ el: tsGlow(st, st.glow, x, base - 34 - h / 2, w * 0.9, col, 0.22), sp: 0.9, ph: wave, lo: 0.75, hi: 1 });
    }
    function tsDesk(g, x, base, w, h) {
        tsR(g, x + 16, base - h + 14, 14, h - 14, TSC.dark); tsR(g, x + w - 30, base - h + 14, 14, h - 14, TSC.dark);
        tsR(g, x, base - h, w, 18, TSC.woodLite, { rx: 5 }); tsR(g, x, base - h, w, 4, '#f2f4f8', { opacity: 0.25, rx: 2 });
        tsR(g, x + 8, base - h + 18, w - 16, 10, '#0c1526', { opacity: 0.35 });
    }
    function tsBench(g, x, base, w) {
        [x + 26, x + w - 40].forEach(function (lx) { tsR(g, lx, base - 150, 14, 150, '#111a30'); });
        for (var i = 0; i < 3; i++) tsR(g, x, base - 190 + i * 34, w, 22, tsTint('#f5b83d', 0.5 + i * 0.05), { rx: 6 });
        tsR(g, x - 8, base - 84, w + 16, 24, tsTint('#f5b83d', 0.42), { rx: 7 });
    }
    function tsPost(st, g, x, base, h) {                // a street lamp
        tsR(g, x - 7, base - h, 14, h, '#2b3a5e'); tsR(g, x - 18, base - 16, 36, 16, '#2b3a5e', { rx: 4 });
        tsP(g, 'M' + x + ' ' + (base - h) + ' q0 -40 60 -40 l40 0', 'none', { stroke: '#2b3a5e', 'stroke-width': 12, 'stroke-linecap': 'round' });
        tsP(g, 'M' + (x + 76) + ' ' + (base - h - 44) + ' l60 0 l-10 22 l-40 0 Z', '#f5b83d');
        tsGlow(st, st.glow, x + 106, base - h - 16, 300, '#ffd27a', 0.5);
        st.rays.push(tsP(st.glow, 'M' + (x + 82) + ' ' + (base - h - 22) + ' l48 0 L' + (x + 400) + ' ' + (base + 60) + ' L' + (x - 190) + ' ' + (base + 60) + ' Z',
            tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#ffd27a', 0.22], [1, '#ffd27a', 0]]), { style: 'mix-blend-mode:screen' }));
        tsE(st.floor, x + 106, base + 70, 330, 62, tsGrad(st, 'radialGradient', {}, [[0, '#f5b83d', 0.2], [1, '#f5b83d', 0]]));
    }
    function tsTree(g, x, base, s, col) {
        tsP(g, 'M' + (x - 12 * s) + ' ' + base + ' L' + (x - 7 * s) + ' ' + (base - 170 * s) + ' L' + (x + 7 * s) + ' ' + (base - 170 * s) + ' L' + (x + 12 * s) + ' ' + base + ' Z', '#2a2f4d');
        var a = tsTint(col, 0.45), b = tsTint(col, 0.6);
        tsC(g, x, base - 250 * s, 110 * s, b); tsC(g, x - 70 * s, base - 200 * s, 74 * s, b); tsC(g, x + 76 * s, base - 196 * s, 70 * s, b);
        tsC(g, x - 20 * s, base - 270 * s, 80 * s, a); tsC(g, x + 40 * s, base - 226 * s, 56 * s, a);
    }
    function tsFore(st, d, o) { return tsP(st.fore, d, '#070c18', tsMerge({ opacity: 0.94 }, o)); }

    var TS_SETS = {
        home: function (st) {
            tsRoom(st);
            tsWindow(st, st.wall, 210, 130, 640, 430, 2, function (far) { tsSky(st, far, false); tsSkyline(st, far, 640, 4.2, '#16223f', 120, 330, true); }, '#a78bfa');
            tsFrame(st.wall, 1040, 170, 190, 150, '#5dbea3'); tsFrame(st.wall, 1270, 210, 130, 110, '#f08fc0');
            tsShelf(st.wall, 1470, 330, 360, 7.7); tsShelf(st.wall, 1470, 500, 360, 3.3);
            var m = st.mid;
            tsE(st.floor, 960, 950, 700, 92, tsTint('#a78bfa', 0.62)); tsE(st.floor, 960, 950, 640, 78, 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.16, 'stroke-width': 4 });
            // A sofa against the wall.
            tsR(m, 930, 560, 600, 190, TSC.soft, { rx: 36 }); tsR(m, 930, 560, 600, 40, TSC.softLite, { rx: 20, opacity: 0.6 });
            tsR(m, 900, 640, 90, 190, TSC.softLite, { rx: 30 }); tsR(m, 1470, 640, 90, 190, TSC.softLite, { rx: 30 });
            tsR(m, 975, 700, 510, 110, '#3c5489', { rx: 26 }); tsR(m, 1228, 704, 4, 100, '#0c1526', { opacity: 0.3 });
            tsR(m, 1000, 640, 120, 92, tsTint('#f5b83d', 0.3), { rx: 18, transform: 'rotate(-8 1060 690)' });
            tsR(m, 950, 808, 20, 26, TSC.dark); tsR(m, 1490, 808, 20, 26, TSC.dark);
            tsFloorLamp(st, m, 1660, 836); tsPlant(m, 130, 836, 1.5);
            tsFore(st, 'M-80 1100 L-80 900 Q130 850 330 930 Q420 990 400 1100 Z');
            tsFore(st, 'M1500 1100 L1520 1010 L2000 980 L2000 1100 Z');
            tsFore(st, 'M1660 1000 q-50 -160 -130 -210 q120 30 150 190 Z M1700 990 q20 -190 120 -260 q-40 130 -80 262 Z');
        },
        kitchen: function (st) {
            tsRoom(st, { panels: false, tiles: true });
            for (var x = -260; x < 2200; x += 90) tsR(st.wall, x, 330, 2.5, 320, '#f2f4f8', { opacity: 0.07 });
            for (var y = 330; y < 660; y += 64) tsR(st.wall, -300, y, 2520, 2.5, '#f2f4f8', { opacity: 0.07 });
            tsWindow(st, st.wall, 700, 150, 520, 360, 2, function (far) { tsSky(st, far, true); tsSkyline(st, far, 560, 9.1, '#1c1d47', 80, 240, true); });
            [[120, 440], [1340, 300]].forEach(function (c) {       // wall cabinets
                tsR(st.wall, c[0], 90, c[1], 220, TSC.trim, { rx: 8 }); tsR(st.wall, c[0], 90, c[1], 6, '#f2f4f8', { opacity: 0.2 });
                for (var i = 1; i < Math.round(c[1] / 150); i++) tsR(st.wall, c[0] + i * c[1] / Math.round(c[1] / 150) - 2, 100, 4, 200, '#0c1526', { opacity: 0.4 });
                for (var j = 0; j < Math.round(c[1] / 150); j++) tsR(st.wall, c[0] + (j + 0.5) * c[1] / Math.round(c[1] / 150) - 16, 270, 32, 7, '#f5b83d', { rx: 3, opacity: 0.85 });
            });
            var m = st.mid;
            tsR(m, 1680, 170, 300, 666, '#3c5489', { rx: 14 }); tsR(m, 1680, 440, 300, 6, '#0c1526', { opacity: 0.45 });   // fridge
            tsR(m, 1706, 250, 12, 130, '#f2f4f8', { opacity: 0.5, rx: 6 }); tsR(m, 1706, 480, 12, 180, '#f2f4f8', { opacity: 0.5, rx: 6 });
            tsR(m, -100, 620, 1740, 216, TSC.wood); tsR(m, -120, 596, 1780, 30, '#6a6596', { rx: 8 }); tsR(m, -120, 596, 1780, 6, '#f2f4f8', { opacity: 0.28 });
            for (var d = 0; d < 7; d++) { tsR(m, -60 + d * 240, 650, 210, 160, TSC.woodLite, { rx: 8, opacity: 0.75 }); tsR(m, 20 + d * 240, 668, 50, 8, '#f5b83d', { rx: 4, opacity: 0.85 }); }
            tsR(m, 330, 520, 90, 78, '#f05252', { rx: 14, opacity: 0.8 }); tsR(m, 356, 500, 38, 24, '#f2f4f8', { opacity: 0.6, rx: 6 });     // a pot
            tsR(m, 480, 470, 60, 128, '#5dbea3', { rx: 12, opacity: 0.75 }); tsR(m, 1330, 540, 150, 58, '#f2f4f8', { rx: 10, opacity: 0.55 });
            tsPlant(m, 1560, 598, 0.8);
            tsPendant(st, m, 600, 120); tsPendant(st, m, 1320, 120);
            tsFore(st, 'M-80 1100 L-80 980 L760 960 L800 1100 Z');
            tsE(st.fore, 320, 962, 150, 44, '#070c18', { opacity: 0.94 }); tsC(st.fore, 260, 920, 44, '#070c18', { opacity: 0.94 }); tsC(st.fore, 340, 906, 50, '#070c18', { opacity: 0.94 }); tsC(st.fore, 410, 926, 40, '#070c18', { opacity: 0.94 });
        },
        office: function (st) {
            tsRoom(st, { panels: false, tiles: true, floor: '#2a3050', floorFar: '#1a2038' });
            tsWindow(st, st.wall, 140, 90, 1640, 520, 4, function (far) { tsSky(st, far, true); tsSkyline(st, far, 640, 2.6, '#1c1d47', 160, 470, true); });
            var m = st.mid;
            tsDesk(m, 250, 836, 470, 170); tsMonitor(st, m, 400, 666, 200, '#6bcb77', 1.3); tsMonitor(st, m, 600, 666, 170, '#4c8dff', 2.9);
            tsDesk(m, 1200, 836, 470, 170); tsMonitor(st, m, 1350, 666, 170, '#f08fc0', 4.1); tsMonitor(st, m, 1540, 666, 200, '#5dbea3', 5.5);
            tsR(m, 860, 606, 200, 230, TSC.trim, { rx: 10 }); tsR(m, 880, 630, 160, 60, '#0c1526', { opacity: 0.35, rx: 6 }); tsR(m, 880, 706, 160, 60, '#0c1526', { opacity: 0.35, rx: 6 });
            tsPlant(m, 960, 606, 0.7); tsPlant(m, 60, 836, 1.6); tsPlant(m, 1850, 836, 1.6);
            tsPendant(st, m, 480, 70); tsPendant(st, m, 960, 70); tsPendant(st, m, 1440, 70);
            tsFore(st, 'M-80 1100 L-80 850 Q-80 820 -50 820 L330 820 Q360 820 360 850 L360 1100 Z'); tsFore(st, 'M120 1100 L150 1040 L230 1040 L260 1100 Z');
            tsFore(st, 'M1560 1100 L1560 1000 Q1700 960 1990 990 L1990 1100 Z');
        },
        classroom: function (st) {
            tsRoom(st);
            tsWindow(st, st.wall, 90, 150, 330, 420, 2, function (far) { tsSky(st, far, false); tsSkyline(st, far, 660, 6.4, '#16223f', 60, 200, true); });
            var w = st.wall, board = tsTint('#5dbea3', 0.72);
            tsR(w, 520, 150, 900, 430, TSC.woodLite, { rx: 10 }); tsR(w, 538, 168, 864, 394, board, { rx: 4 });
            tsP(w, 'M600 250 q60 -40 120 0 t120 0 t120 0 M600 330 l380 0 M600 390 l260 0 M1100 470 l60 -150 l60 150 M1126 410 l68 0 M1240 250 a44 44 0 1 0 0.1 0', 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.5, 'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
            tsR(w, 520, 580, 900, 16, TSC.wood, { rx: 5 }); tsR(w, 590, 570, 44, 10, '#f2f4f8', { opacity: 0.8, rx: 3 }); tsR(w, 660, 570, 44, 10, '#f5b83d', { rx: 3 });
            tsC(w, 1560, 210, 62, '#f2f4f8', { opacity: 0.9 }); tsC(w, 1560, 210, 62, 'none', { stroke: '#3d5486', 'stroke-width': 10 });
            st.hands = [tsR(w, 1557, 168, 6, 44, '#0c1526', { rx: 3 }), tsR(w, 1558, 178, 4, 34, '#f05252', { rx: 2 })]; st.clock = [1560, 210];
            tsShelf(w, 1500, 420, 330, 5.2); tsShelf(w, 1500, 580, 330, 8.8);
            var m = st.mid;
            [200, 800, 1400].forEach(function (x, i) { tsDesk(m, x, 836, 380, 130); tsR(m, x + 60 + i * 30, 690, 90, 16, tsTint(['#4c8dff', '#f05252', '#a78bfa'][i], 0.3), { rx: 4 }); });
            tsPendant(st, m, 520, 60); tsPendant(st, m, 1400, 60);
            tsFore(st, 'M-80 1100 L-80 990 L620 960 L680 1100 Z'); tsFore(st, 'M80 962 l230 -12 l10 -44 l-230 10 Z M120 908 l200 -10 l6 -36 l-200 8 Z');
            tsFore(st, 'M1500 1100 L1540 1000 L2000 980 L2000 1100 Z');
        },
        street: function (st) {
            var sky = tsLayer(st, 0.12), far = tsLayer(st, 0.35), near = tsLayer(st, 0.65);
            tsSky(st, sky, true);
            tsSkyline(st, far, 700, 3.7, '#231f4d', 150, 420, true);
            // Nearer shop fronts.
            for (var i = 0, x = -240; x < 2200; i++) {
                var w = 300 + toonRand(i, 2.4) * 160, h = 300 + toonRand(i, 4.6) * 160, col = ['#27325a', '#2d2a5c', '#233a5c'][i % 3];
                tsR(near, x, TS_FLOOR - h, w, h + 20, col); tsR(near, x, TS_FLOOR - h, w, 10, '#f2f4f8', { opacity: 0.14 });
                var aw = tsTint(['#f05252', '#5dbea3', '#f5b83d', '#a78bfa'][i % 4], 0.3);
                tsP(near, 'M' + (x + 20) + ' ' + (TS_FLOOR - 190) + ' L' + (x + w - 20) + ' ' + (TS_FLOOR - 190) + ' L' + (x + w - 4) + ' ' + (TS_FLOOR - 146) + ' L' + (x + 4) + ' ' + (TS_FLOOR - 146) + ' Z', aw);
                tsR(near, x + 36, TS_FLOOR - 134, w * 0.5, 104, '#f5b83d', { opacity: 0.5, rx: 4 }); tsR(near, x + w * 0.68, TS_FLOOR - 134, w * 0.2, 134, '#151d36', { rx: 4 });
                for (var r = 0; r < 2; r++) for (var c = 0; c < 3; c++) if (toonRand(i * 9 + r * 3 + c, 7.7) > 0.3)
                    tsR(near, x + 36 + c * (w - 72) / 3, TS_FLOOR - h + 34 + r * 74, (w - 72) / 3 - 22, 46, toonRand(i * 5 + r + c, 1.1) > 0.5 ? '#f5b83d' : '#31497c', { opacity: 0.6, rx: 3 });
                x += w + 8;
            }
            var fl = st.floor;
            tsR(fl, -300, TS_FLOOR, 2520, 400, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#272c50'], [1, '#343a63']]));
            tsR(fl, -300, TS_FLOOR, 2520, 5, '#f2f4f8', { opacity: 0.18 });
            for (var s = -3; s < 14; s++) tsP(fl, 'M' + (s * 190 + 60) + ' ' + TS_FLOOR + ' L' + (s * 190 - 30) + ' 990', 'none', { stroke: '#0c1526', 'stroke-opacity': 0.35, 'stroke-width': 3 });
            tsR(fl, -300, 990, 2520, 16, '#4a5486'); tsR(fl, -300, 1006, 2520, 100, '#161b33');
            for (var q = -2; q < 12; q++) tsR(fl, q * 200, 1040, 110, 12, '#f5b83d', { opacity: 0.85, rx: 3 });
            var m = st.mid;
            tsPost(st, m, 330, 840, 520); tsPost(st, m, 1500, 840, 520);
            tsBench(m, 760, 846, 360); tsTree(m, 1800, 840, 1.25, '#6bcb77'); tsTree(m, 60, 840, 1.1, '#5dbea3');
            st.birds = [toonEl('g', {}, sky), toonEl('g', {}, sky)];
            st.birds.forEach(function (g) { tsP(g, 'M-16 0 q8 -12 16 0 q8 -12 16 0', 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.7, 'stroke-width': 4, 'stroke-linecap': 'round' }); });
            tsFore(st, 'M-80 1100 L-80 760 q80 -40 150 10 q110 -30 160 60 q90 30 70 130 q60 70 -20 140 Z');
            tsFore(st, 'M1700 1100 q-40 -130 60 -170 q20 -90 130 -80 q70 -40 130 10 L2020 1100 Z');
        },
        park: function (st) {
            var sky = tsLayer(st, 0.12), far = tsLayer(st, 0.35), near = tsLayer(st, 0.65);
            tsSky(st, sky, false);
            tsSkyline(st, far, 720, 8.2, '#15213c', 60, 220, true);
            tsP(far, 'M-300 760 Q200 560 700 700 T1500 660 T2300 700 L2300 900 L-300 900 Z', '#1a3350');
            tsP(near, 'M-300 800 Q300 660 900 760 T2300 720 L2300 900 L-300 900 Z', '#1d3f52');
            [[240, 1.5], [620, 1.1], [1360, 1.3], [1760, 1.7]].forEach(function (T, i) { tsTree(near, T[0], 800, T[1], i % 2 ? '#5dbea3' : '#6bcb77'); });
            var fl = st.floor;
            tsR(fl, -300, TS_FLOOR, 2520, 400, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#1d3f52'], [1, '#27506a']]));
            tsP(fl, 'M-300 900 Q600 850 1200 900 T2300 880 L2300 1010 Q1300 1040 -300 1000 Z', '#3a416a'); tsP(fl, 'M-300 900 Q600 850 1200 900 T2300 880', 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.16, 'stroke-width': 4 });
            for (var i = 0; i < 46; i++) { var gx = -200 + i * 52 + toonRand(i, 3.3) * 30, gy = 812 + toonRand(i, 5.5) * 36; tsP(fl, 'M' + gx + ' ' + gy + ' l-8 -26 M' + gx + ' ' + gy + ' l2 -34 M' + gx + ' ' + gy + ' l10 -24', 'none', { stroke: tsTint('#6bcb77', 0.3), 'stroke-width': 4, 'stroke-linecap': 'round' }); }
            var m = st.mid;
            tsPost(st, m, 1130, 846, 500); tsBench(m, 420, 850, 380);
            st.birds = [toonEl('g', {}, sky)];
            tsP(st.birds[0], 'M-16 0 q8 -12 16 0 q8 -12 16 0', 'none', { stroke: '#f2f4f8', 'stroke-opacity': 0.7, 'stroke-width': 4, 'stroke-linecap': 'round' });
            tsFore(st, 'M-80 -80 L620 -80 q-40 110 -170 100 q-30 90 -150 60 q-90 80 -200 10 q-60 40 -80 -20 Z');
            tsFore(st, 'M-80 1100 L-80 940 q120 -60 220 20 q120 -20 160 140 Z'); tsFore(st, 'M1640 1100 q40 -150 180 -130 q110 -60 200 30 L2020 1100 Z');
        },
        stage: function (st) {
            tsRoom(st, { panels: false, wall: '#231d4a', wallTop: '#120f2a', floor: '#3a3358', floorFar: '#221d3c' });
            var w = st.wall, cur = tsTint('#a78bfa', 0.66);
            for (var x = -260; x < 2200; x += 120) { tsR(w, x, -100, 120, TS_FLOOR + 80, cur); tsR(w, x + 70, -100, 50, TS_FLOOR + 80, '#0c1526', { opacity: 0.3 }); tsR(w, x + 8, -100, 8, TS_FLOOR + 80, '#f2f4f8', { opacity: 0.05 }); }
            tsR(w, 500, 130, 920, 500, '#0a101f', { rx: 14 });
            tsR(w, 516, 146, 888, 468, tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 1, y2: 1 }, [[0, '#27477f'], [1, '#1b2c4a']]), { rx: 6 });
            tsR(w, 580, 220, 360, 30, '#f2f4f8', { opacity: 0.55, rx: 8 }); tsR(w, 580, 280, 520, 16, '#f2f4f8', { opacity: 0.25, rx: 8 }); tsR(w, 580, 316, 440, 16, '#f2f4f8', { opacity: 0.25, rx: 8 });
            [0, 1, 2, 3].forEach(function (i) { tsR(w, 600 + i * 110, 540 - (60 + i * 38), 76, 60 + i * 38, i === 3 ? '#f5b83d' : '#4c8dff', { opacity: 0.85, rx: 6 }); });
            st.blink.push({ el: tsGlow(st, st.glow, 960, 380, 760, '#4c8dff', 0.3), sp: 0.5, ph: 1, lo: 0.8, hi: 1 });
            var m = st.mid;
            tsP(m, 'M1540 836 L1560 610 L1720 610 L1740 836 Z', TSC.woodLite); tsR(m, 1540, 596, 200, 22, '#6a6596', { rx: 6 }); tsR(m, 1600, 680, 80, 60, '#f5b83d', { opacity: 0.8, rx: 8 });
            [[380, 0.2], [960, 0.24], [1540, 0.2]].forEach(function (S) {
                st.rays.push(tsP(st.glow, 'M' + (S[0] - 40) + ' -100 L' + (S[0] + 40) + ' -100 L' + (S[0] + 330) + ' 1000 L' + (S[0] - 330) + ' 1000 Z', tsGrad(st, 'linearGradient', { x1: 0, y1: 0, x2: 0, y2: 1 }, [[0, '#ffe2a6', S[1]], [1, '#ffe2a6', 0.02]]), { style: 'mix-blend-mode:screen' }));
                tsPool(st, S[0], 380);
            });
            for (var h = 0; h < 9; h++) {                  // the audience, close to the camera
                var hx = -40 + h * 250 + toonRand(h, 3.9) * 60, hy = 1010 + toonRand(h, 5.1) * 40;
                tsC(st.fore, hx, hy, 62, '#070c18', { opacity: 0.95 }); tsP(st.fore, 'M' + (hx - 130) + ' 1100 q10 -80 130 -74 q120 -6 130 74 Z', '#070c18', { opacity: 0.95 });
            }
        },
        servers: function (st) {
            tsRoom(st, { panels: false, tiles: true, wall: '#182744', wallTop: '#0d1629', floor: '#24304f', floorFar: '#141c33' });
            var w = st.wall, m = st.mid, cols = ['#6bcb77', '#4c8dff', '#f5b83d', '#5dbea3', '#f05252'];
            tsR(w, -300, 60, 2520, 30, '#2b3a5e'); for (var c = -260; c < 2200; c += 46) tsR(w, c, 60, 4, 30, '#0c1526', { opacity: 0.5 });
            [300, 960, 1620].forEach(function (x) { tsR(w, x - 150, 20, 300, 14, '#cfe0ff', { rx: 7, opacity: 0.85 }); tsGlow(st, st.glow, x, 30, 420, '#8fb4ff', 0.34); });
            for (var r = 0; r < 7; r++) {
                var x = 30 + r * 268, tall = 560, top = 836 - tall;
                if (r === 3) continue;                   // an aisle in the middle
                tsR(m, x, top, 220, tall, '#101a31', { rx: 8 }); tsR(m, x, top, 220, 8, '#f2f4f8', { opacity: 0.2, rx: 4 });
                tsR(m, x + 150, top + 8, 70, tall - 8, '#0c1526', { opacity: 0.3 });
                for (var u = 0; u < 11; u++) {
                    var uy = top + 26 + u * 48;
                    tsR(m, x + 16, uy, 188, 36, '#1d2b4b', { rx: 4 });
                    for (var l = 0; l < 5; l++) {
                        var v = toonRand(r * 131 + u * 17 + l, 6.6);
                        var led = tsC(m, x + 34 + l * 18, uy + 18, 4.5, cols[Math.floor(v * 4.99)], { opacity: 0.9 });
                        if (v > 0.35) st.blink.push({ el: led, sp: 1.5 + v * 5, ph: v * 90, lo: 0.12, hi: 1 });
                    }
                    tsR(m, x + 130, uy + 13, 62, 10, '#0c1526', { opacity: 0.55, rx: 3 });
                }
            }
            tsDesk(m, 800, 846, 330, 150); tsMonitor(st, m, 900, 696, 170, '#6bcb77', 2.2); tsMonitor(st, m, 1050, 696, 150, '#4c8dff', 6.1);
            for (var k = 0; k < 4; k++) tsR(st.floor, -300, 860 + k * 58, 2520, 4, '#4c8dff', { opacity: 0.16 });
            tsFore(st, 'M-80 -80 L210 -80 L250 1100 L-80 1100 Z'); tsFore(st, 'M1760 -80 L2000 -80 L2000 1100 L1720 1100 Z');
            for (var f = 0; f < 9; f++) st.blink.push({ el: tsC(st.fore, 150, 120 + f * 100, 9, cols[f % 5]), sp: 2 + f * 0.37, ph: f * 3.1, lo: 0.1, hi: 1 });
        }
    };
    function tsMount(sec, n) {
        if (sec.__tset !== undefined) return sec.__tset;
        sec.__tset = null;
        var scene = sec.querySelector('.scene'), draw = TS_SETS[sec.dataset.set];
        if (!scene || !draw) return null;
        var mk = function (cls) { return toonEl('svg', { 'class': 'ts ' + cls, viewBox: '0 0 1920 1080', preserveAspectRatio: 'xMidYMid slice' }, null); };
        var back = mk('ts-back'), fore = mk('ts-fore'), light = mk('ts-light');
        var st = { n: n, gid: 0, layers: [], blink: [], drift: [], flick: [], rays: [], motes: [], back: back, defs: toonEl('defs', {}, back), wallF: 0.6,
                   t0: +sec.dataset.t0 || 0, t1: +sec.dataset.t1 || 0, sec: sec };
        st.wall = tsLayer(st, st.wallF); st.floor = tsLayer(st, 1); st.mid = tsLayer(st, 0.88); st.glow = tsLayer(st, 0.88);
        st.fore = toonEl('g', {}, fore); st.layers.push({ g: st.fore, k: 0.7 });
        draw(st);
        back.appendChild(st.floor); back.appendChild(st.mid); back.appendChild(st.glow);   // the floor, then furniture and its light, over everything further away
        // Light over everything: slanting rays, dust in the air, dark corners.
        var ldefs = toonEl('defs', {}, light), keep = st.defs; st.defs = ldefs;
        for (var r = 0; r < 3; r++) {
            var x = 520 + r * 430, wd = 150 + r * 60;
            st.rays.push(tsP(light, 'M' + x + ' -60 L' + (x + wd) + ' -60 L' + (x + wd - 640) + ' 1140 L' + (x - 640) + ' 1140 Z', '#fff0d2', { 'fill-opacity': 0.055, style: 'mix-blend-mode:screen' }));
        }
        for (var i = 0; i < 30; i++) st.motes.push({ el: tsC(light, 0, 0, 1.4 + toonRand(i, 4.4) * 2.4, '#fff3d6'), x: toonRand(i, 1.7) * 1920, y: toonRand(i, 2.9) * 1000, vx: 5 + toonRand(i, 6.3) * 9, vy: 2 + toonRand(i, 7.1) * 4, ph: i * 1.9 });
        tsR(light, 0, 0, 1920, 1080, tsGrad(st, 'radialGradient', { cx: 0.5, cy: 0.46, r: 0.78 }, [[0.52, '#05080f', 0], [1, '#05080f', 0.66]]));
        st.defs = keep;
        scene.insertBefore(back, scene.firstChild);
        scene.appendChild(fore); scene.appendChild(light);
        scene.classList.add('has-set');
        sec.__tset = st;
        return st;
    }
    var TS_PAN = 34;
    function toonSets(t) {
        var secs = document.querySelectorAll('section.style-cartoon[data-set]');
        for (var i = 0; i < secs.length; i++) {
            var sec = secs[i];
            if (!sec.classList.contains('on') || sec.classList.contains('toon-drawn-full')) continue;     // (its drawings cover the place)
            var st = tsMount(sec, i);
            if (!st) continue;
            // The camera: one slow move across the scene, with a little float.
            var u = t - st.t0, p = clamp(u / Math.max(4, st.t1 - st.t0), 0, 1), e = p * p * (3 - 2 * p);
            var cam = (i % 2 ? 1 : -1) * (TS_PAN * (2 * e - 1)) + Math.sin(u * 0.31 + i) * 5;
            for (var a = 0; a < st.layers.length; a++) { var L = st.layers[a]; if (L.k) L.g.setAttribute('transform', 'translate(' + (L.k * cam).toFixed(2) + ' 0)'); }
            for (var b = 0; b < st.blink.length; b++) { var B = st.blink[b], on = 0.5 + 0.5 * Math.sin(u * B.sp + B.ph); B.el.setAttribute('opacity', (B.lo + (B.hi - B.lo) * (B.sp > 1.4 ? (on > 0.45 ? 1 : 0) : on)).toFixed(2)); }
            for (var c = 0; c < st.drift.length; c++) { var D = st.drift[c]; D.g.setAttribute('transform', 'translate(' + (((D.x + u * D.v + 600) % 3000) - 600).toFixed(1) + ' ' + D.y.toFixed(1) + ')'); }
            for (var f = 0; f < st.flick.length; f++) { var F = st.flick[f]; F.el.style.opacity = (0.9 + 0.06 * Math.sin(u * 2.3 + F.ph) + 0.04 * Math.sin(u * 7.9 + F.ph * 3)).toFixed(3); }
            for (var r = 0; r < st.rays.length; r++) st.rays[r].style.opacity = (0.72 + 0.28 * Math.sin(u * 0.45 + r * 1.7)).toFixed(3);
            for (var m = 0; m < st.motes.length; m++) {
                var M = st.motes[m], mx = (M.x + u * M.vx + Math.sin(u * 0.5 + M.ph) * 26) % 1920, my = (M.y - u * M.vy + 4000) % 1000;
                M.el.setAttribute('cx', mx.toFixed(1)); M.el.setAttribute('cy', my.toFixed(1));
                M.el.setAttribute('opacity', (0.1 + 0.34 * (0.5 + 0.5 * Math.sin(u * 0.9 + M.ph))).toFixed(2));
            }
            if (st.birds) for (var q = 0; q < st.birds.length; q++) {
                var bx = ((u * (46 + q * 17) + q * 900 + 300) % 2600) - 300, by = 150 + q * 90 + Math.sin(u * 0.8 + q) * 22, flap = 0.55 + 0.45 * Math.sin(u * 9 + q * 2);
                st.birds[q].setAttribute('transform', 'translate(' + bx.toFixed(1) + ' ' + by.toFixed(1) + ') scale(1 ' + flap.toFixed(2) + ')');
            }
            if (st.hands) {
                st.hands[0].setAttribute('transform', 'rotate(' + (300 + u * 0.1).toFixed(2) + ' ' + st.clock[0] + ' ' + st.clock[1] + ')');
                st.hands[1].setAttribute('transform', 'rotate(' + (40 + u * 6).toFixed(2) + ' ' + st.clock[0] + ' ' + st.clock[1] + ')');
            }
        }
    }
    // 🖍️ Drawn cartoon (user, 2026-12-17: "work until the fidelity is the same as the video I had you reference"):
    // a cartoon scene's shots. Each .toon-shot is one drawing (Grok drew it; explainer_toondraw) or one lettered
    // card, shown from its words to the next shot's words: a cut, as in the reference, with one slow camera move
    // so the picture is never dead still. Bubbles and captions inside a shot are the app's own lettering.
    var TOON_IMGS = CFG.toon_imgs || {};
    // 🎞️ Animated shots (user, 2026-12-18: "full animation on the new stick arm style with mouth moving ... walking"):
    // a shot whose clip is made (explainer_toondraw.animate) plays it in place of its still, a little faster or
    // slower so it fills the shot. In the preview the clip is a <video> in the shot; in a render the shot is cut
    // see-through and ffmpeg lays the clip under the page (plan.under), as it does for b-roll.
    var TOON_CLIPS = CFG.toon_clips || {}, TOON_UNDER = !!CFG.toon_under, toonPlay = false, toonHold = false, toonSecs = null;
    function toonIndex(sec) {
        if (!toonSecs) toonSecs = Array.prototype.slice.call(document.querySelectorAll('section.style-cartoon'));
        return Math.max(0, toonSecs.indexOf(sec));
    }
    function toonUnderAt(sec, t) {
        if (!TOON_UNDER) return false;
        var list = toonShotMount(sec, toonIndex(sec));
        if (!list.length || t < (+sec.dataset.t0 || 0) - 0.001 || t >= (+sec.dataset.t1 || 0)) return false;
        var cur = 0;
        for (var k = 0; k < list.length; k++) if (t >= list[k].t - 0.001) cur = k;
        return !!list[cur].under;
    }
    var TOON_MOVES = ['push', 'left', 'pull', 'right', 'push', 'up', 'pull', 'down'];
    function toonShotMount(sec, n) {
        if (sec.__shots !== undefined) return sec.__shots;
        var els = sec.querySelectorAll('.toon-shot'), list = [], full = els.length > 0;
        for (var i = 0; i < els.length; i++) {
            var el = els[i], key = el.dataset.key || '', src = TOON_IMGS[key] || '', card = el.classList.contains('card');
            var rec = { el: el, t: el.dataset.t !== undefined ? +el.dataset.t : (+sec.dataset.t0 || 0), card: card, img: null,
                        move: el.dataset.move || TOON_MOVES[(n * 3 + i) % TOON_MOVES.length] };
            if (card) {
                var words = el.textContent.replace(/\s+/g, ' ').trim();
                el.textContent = '';
                rec.words = words; rec.line = document.createElement('div'); rec.line.className = 'toon-card-line';
                el.appendChild(rec.line);
            } else if (src) {
                rec.img = document.createElement('div'); rec.img.className = 'toon-img';
                rec.img.style.backgroundImage = 'url("' + src + '")';
                el.insertBefore(rec.img, el.firstChild);
                // 👄 Someone says a line in this shot (user, 2026-12-18: "the mouth needs to move less and when it is
                // speaking words needs to match those words"): the drawing stays, and a small drawn mouth over the
                // speaker's own opens on each word of the line (its syllables) and is shut between words and after.
                var mo = (el.dataset.mouth || '').split(','), bub = el.querySelector('.toon-bubble[data-talk]');
                if (mo.length === 4 && bub) {
                    var mx = +mo[0], my = +mo[1], mw = Math.max(0.012, +mo[2]), wpx = mw * 1920;
                    var box = document.createElement('div');
                    box.className = 'toon-mouth';
                    box.style.cssText = 'left:' + (mx * 100).toFixed(3) + '%; top:' + (my * 100).toFixed(3) + '%; width:' + (wpx * 1.9).toFixed(1) + 'px; height:' + (wpx * 1.5).toFixed(1) + 'px; background:' + mo[3] + ';';
                    var lip = document.createElement('div');
                    lip.className = 'toon-lip';
                    box.appendChild(lip);
                    rec.img.appendChild(box);
                    rec.mouth = { lip: lip, w: wpx, t: bub.dataset.t !== undefined ? +bub.dataset.t : rec.t,
                                  words: bub.dataset.talk.split(';').map(function (x) { var q = x.split(','); return [+q[0], +q[1], Math.max(1, +q[2] || 1)]; }) };
                }
                var clip = rec.mouth ? null : TOON_CLIPS[key];
                if (clip && TOON_UNDER) { rec.clip = clip; rec.under = true; rec.img.style.display = 'none'; }
                else if (clip && clip.src && CFG.mode === 'preview') {
                    rec.clip = clip;
                    rec.vid = document.createElement('video');
                    rec.vid.className = 'toon-vid'; rec.vid.muted = true; rec.vid.playsInline = true; rec.vid.preload = list.length || n ? 'none' : 'auto';
                    rec.vid.src = clip.src;
                    rec.vid.style.visibility = 'hidden';
                    el.insertBefore(rec.vid, rec.img.nextSibling);
                }
            } else {
                full = false;
                el.classList.add('undrawn');
                if (CFG.mode === 'preview') {
                    var note = document.createElement('div'); note.className = 'toon-todo';
                    note.textContent = '🖍️ to draw: ' + (el.dataset.draw || '').slice(0, 220);
                    el.appendChild(note);
                }
            }
            list.push(rec);
        }
        list.sort(function (a, b) { return a.t - b.t; });
        // What each shot is, shown in the paused preview only (user, 2026-12-18: "it is hard to debug to see which
        // animations and images are working"): its number, and animation / moving mouth / still / card / not drawn.
        if (CFG.mode === 'preview') {
            for (var q = 0; q < list.length; q++) {
                var R = list[q], tag = document.createElement('div');
                tag.className = 'toon-dbg';
                R.what = R.card ? '🔤 lettered card' : !R.img ? '⬜ not drawn yet' : R.vid ? '🎞️ animation' : R.mouth ? '👄 still picture, moving mouth' : '🖼️ still picture, no animation';
                tag.textContent = 'Shot ' + (q + 1) + ' of ' + list.length + ' · ' + R.what;
                R.el.appendChild(tag);
                R.tag = tag; R.n = q + 1; R.of = list.length;
            }
        }
        if (list.length) { sec.classList.add('toon-drawn'); if (full) sec.classList.add('toon-drawn-full'); }
        sec.__shots = list;
        return list;
    }
    var lastSeekT = 0;
    // The lettering of a drawn shot (a caption, a bubble) keeps clear of the frame's edges (user, 2026-12-20, of a
    // caption whose last letter touched the right edge: "the text in upper right doesn't hug the right side of the
    // screen so much - there should be enough padding on the right"). The writer places it by its left corner and
    // cannot know how wide the words come out; so once a scene is on screen and its lettering has a size, each
    // piece is moved back inside a margin (its layout box: an entrance animation does not change it). A caption
    // wider than the frame less its margins is made narrower and wraps.
    var TOON_PAD_X = 160, TOON_PAD_TOP = 70, TOON_PAD_BOTTOM = 96;       // (the slanted, outlined letters reach about 40 px past their box)
    // (user, 2026-12-21, of a caption whose date was filled in after it was placed: "these lables are still hugging
    // the right side of the scene too much (fix them permanently)". A caption was measured once; a value put into
    // it later, or a font that loaded later, made it wider and it ran to the edge again. Now it is measured on
    // every frame its scene shows and moved again whenever its size has changed, from the place it was given.)
    function toonLetteringFit(sec) {
        var els = sec.querySelectorAll('.toon-cap, .toon-bubble');
        for (var i = 0; i < els.length; i++) {
            var e = els[i];
            var w0 = e.offsetWidth, h0 = e.offsetHeight;
            if (!w0) continue;                                      // (its shot is not laid out yet)
            if (e.__fitW === w0 && e.__fitH === h0) continue;       // (as it was when it was placed)
            if (e.__x0 == null) { e.__x0 = e.offsetLeft; e.__y0 = e.offsetTop; }
            var maxW = 1920 - 2 * TOON_PAD_X;
            if (w0 > maxW) { e.style.maxWidth = maxW + 'px'; e.style.whiteSpace = 'normal'; }
            var w = e.offsetWidth, h = e.offsetHeight, x = e.__x0, y = e.__y0;
            if (e.classList.contains('on')) { x -= w / 2; y -= h / 2; }          // (placed by its middle)
            var nx = Math.max(TOON_PAD_X, Math.min(x, 1920 - TOON_PAD_X - w)), ny = Math.max(TOON_PAD_TOP, Math.min(y, 1080 - TOON_PAD_BOTTOM - h));
            if (e.classList.contains('on')) { nx += w / 2; ny += h / 2; }
            e.style.left = nx + 'px'; e.style.right = 'auto';
            e.style.top = ny + 'px'; e.style.bottom = 'auto';
            e.__fitW = e.offsetWidth; e.__fitH = e.offsetHeight;
        }
    }
    // ⏳ A shot's clip that is not loaded yet makes the preview wait for it (user, 2026-12-23: "when I move back and
    // forth from a cartoon scene it sometimes freezes and doesn't play animation for a few seconds which skips some of
    // the scene"): the still stood there while the clip loaded and the clock ran on past the start of the shot. The
    // page tells the dialog (xv: 'buffer'), which holds the clock and the sound until the clip has its first frames
    // (a few seconds at most). And the clips near the playhead are fetched before they are needed: of the scene on
    // screen, the one before it and the one after it.
    var toonBuf = false, TOON_NEAR = 12, TOON_DRIFT = 1.5, toonJump = false;
    function toonWarm(secs, t) {
        for (var i = 0; i < secs.length; i++) {
            var a = +secs[i].dataset.t0 || 0, b = +secs[i].dataset.t1 || 0;
            if (b < t - TOON_NEAR || a > t + TOON_NEAR) continue;
            var list = toonShotMount(secs[i], i);
            for (var j = 0; j < list.length; j++) {
                var v = list[j].vid;
                if (v && v.preload !== 'auto') { v.preload = 'auto'; try { v.load(); } catch (e) {} }
                toonWake(list[j], j === 0 ? Math.min(list[j].t, a || list[j].t) : list[j].t, t);
            }
        }
    }
    // The browser puts a paused video to sleep after about 15 seconds (measured 2026-12-27: told to play, a clip that
    // had slept stood still for 0.4 s and more while the clock ran on; the user: "the animation is still freezing when
    // I go back to replay!"). A clip is woken shortly before its shot: it plays a moment out of sight and goes back
    // to its start.
    var TOON_SLEEP = 8000;
    function toonWake(S, start, t) {
        var v = S.vid, lead = start - t, now = performance.now();
        if (!v || v.error || CFG.mode !== 'preview') return;
        if (v._xvWaking) {
            if (v.currentTime > 0.02 || lead < 0.12 || !toonPlay || now - v._xvWaking > 3000) {
                v._xvWaking = 0; v._xvMoved = now;
                v.pause();
                try { v.currentTime = 0; } catch (e) {}
            }
            return;
        }
        if (!toonPlay || lead > 2.5 || lead < 0.3 || !v.paused || v.seeking || v.readyState < 1 || now - (v._xvMoved || 0) < TOON_SLEEP) return;
        v._xvWaking = now;
        var p = v.play();
        if (p && p.catch) p.catch(function () { v._xvWaking = 0; });
    }
    function toonShots(t) {
        lastSeekT = t;
        document.body.classList.toggle('toon-paused', CFG.mode === 'preview' && !toonPlay);
        var secs = document.querySelectorAll('section.style-cartoon');
        var waitFor = false;
        if (CFG.mode === 'preview') toonWarm(secs, t);
        for (var i = 0; i < secs.length; i++) {
            var sec = secs[i];
            if (!sec.classList.contains('on')) {
                if (sec.__shots) for (var h = 0; h < sec.__shots.length; h++) { sec.__shots[h].live = false; var hv = sec.__shots[h].vid; if (hv && !hv.paused && !hv._xvWaking) hv.pause(); toonRewind(hv); }
                continue;
            }
            var list = toonShotMount(sec, i);
            if (!list.length) continue;
            toonLetteringFit(sec);
            var cur = 0, end = +sec.dataset.t1 || 0;
            for (var k = 0; k < list.length; k++) if (t >= list[k].t - 0.001) cur = k;
            for (var j = 0; j < list.length; j++) {
                var S = list[j], on = j === cur;
                S.el.style.visibility = on ? 'visible' : 'hidden';
                if (!on) { S.live = false; if (S.vid && !S.vid.paused && !S.vid._xvWaking) S.vid.pause(); toonRewind(S.vid); continue; }
                var t0 = j === 0 ? Math.min(S.t, +sec.dataset.t0 || S.t) : S.t, t1 = j + 1 < list.length ? list[j + 1].t : end;
                var u = Math.max(0, t - t0), p = clamp(u / Math.max(2.5, t1 - t0), 0, 1);
                if (S.mouth) {
                    // How far the mouth is open now: once per syllable inside a word, shut outside the words.
                    var mt = t - S.mouth.t, open = 0, ws = S.mouth.words;
                    for (var wi = 0; wi < ws.length; wi++) {
                        if (mt >= ws[wi][0] && mt <= ws[wi][1]) {
                            var f = (mt - ws[wi][0]) / Math.max(0.05, ws[wi][1] - ws[wi][0]);
                            open = 0.3 + 0.7 * Math.abs(Math.sin(Math.PI * ws[wi][2] * f));
                            open *= Math.min(1, f * 6, (1 - f) * 6);
                            break;
                        }
                    }
                    var lw = S.mouth.w * (1 - 0.18 * open), lh = Math.max(S.mouth.w * 0.09, S.mouth.w * 0.62 * open);
                    S.mouth.lip.style.width = lw.toFixed(1) + 'px';
                    S.mouth.lip.style.height = lh.toFixed(1) + 'px';
                    S.mouth.lip.style.borderRadius = open > 0.05 ? '50%' : (lh / 2).toFixed(1) + 'px';
                }
                // The next shot's clip is fetched while this one plays (user, 2026-12-18: "some of the scenes will freeze
                // then begin playing": a clip that starts loading when its shot starts shows a held picture first).
                if (!S.ahead) {
                    S.ahead = true;
                    var nx = list[j + 1] || (function () { var ns = toonSecs && toonSecs[toonIndex(sec) + 1]; var nl = ns ? toonShotMount(ns, toonIndex(ns)) : []; return nl[0]; })();
                    if (nx && nx.vid && nx.vid.preload !== 'auto') { nx.vid.preload = 'auto'; try { nx.vid.load(); } catch (e) {} }
                }
                if (S.vid) {
                    // The clip on the shot's clock: it shows once its first frame is there (the still shows till then).
                    var V = S.vid, len = S.clip.seconds, rate = clamp(len / Math.max(0.3, t1 - t0), 0.6, 1.15);      // (a longer clip is cut at its end, not rushed)
                    var want = Math.min(u * rate, Math.max(0, len - 0.05));
                    V._xvOwnRate = true;
                    if (toonPlay) rate *= PLAY_RATE;                 // ⏩ (the preview's speed; `want` is from the time given, so it is right already)
                    // A clip that is still going to its place (user, 2026-12-27: on a replay the shots "are still until
                    // the animation catches up ... I can't see the animation animating when it starts"). The clip had
                    // played to its end, so a replay sent it back to its start; the clock ran on while it went there,
                    // and each time it fell 0.35 s behind it was sent again. Now the clock waits for it like for a clip
                    // that is loading, it is sent once, and a shot that is off screen goes back to its start by itself.
                    // (Measured 2026-12-27 on a real preview: while a shot played, its clip was sent to a new place
                    // about twice a second. A clip runs a little behind the clock; at 0.35 s behind it was sent on,
                    // the sending took longer than that, and so it was sent again, for the whole shot. A clip that is
                    // playing is now left to play: it is sent on only when it is more than TOON_DRIFT behind or ahead.)
                    var busy = !!V.seeking;
                    V.style.visibility = V.readyState >= 2 || V._xvShown ? 'visible' : 'hidden';
                    if (V.readyState >= 2) V._xvShown = true;          // (once it has shown a frame it stays: a seek holds the last frame)
                    if (S.tag) {
                        var note = V.error ? ' · ⚠️ the clip did not load' : V.readyState >= 2 ? (toonPlay || toonHold ? '' : ' (playing in a loop)') : ' · loading the clip…';
                        var txt = 'Shot ' + S.n + ' of ' + S.of + ' · ' + S.what + note;
                        if (S.tag.textContent !== txt) S.tag.textContent = txt;
                        if (!S.watch) { S.watch = true; ['loadeddata', 'error'].forEach(function (evn) { V.addEventListener(evn, function () { if (!toonPlay) seek(lastSeekT); }); }); }
                    }
                    if (!toonPlay && toonHold) {
                        V.loop = false; S.idle = null;
                        if (!V.paused) V.pause();
                        if (Math.abs(V.currentTime - want) > 0.05) { try { V.currentTime = want; } catch (e) {} }
                    } else if (!toonPlay) {
                        // Paused on this shot (the user clicked a scene): its clip plays in a loop from here, so the
                        // animation is seen without pressing play. A new place in the video starts it from there.
                        S.live = false;
                        V.loop = true;
                        if (V.playbackRate !== rate) V.playbackRate = rate;
                        if (S.idle !== want || V.paused) {
                            if (S.idle !== want) { S.idle = want; try { V.currentTime = Math.min(want, Math.max(0, len - 0.4)); } catch (e) {} }
                            var ip = V.play(); if (ip && ip.catch) ip.catch(function () {});
                        }
                    } else if (want >= len - 0.06) {
                        V.loop = false; S.idle = null;
                        if (!V.paused) V.pause();
                        if (Math.abs(V.currentTime - want) > 0.05) { try { V.currentTime = want; } catch (e) {} }
                    } else {
                        // The clip plays with the clock. On the FIRST frame of a play, of a jump, or of this shot (user,
                        // 2026-12-27: "the animation is still freezing when I go back to replay"; measured in a browser:
                        // after a click on a scene the clip was left where its paused loop was, up to 1.5 s from the
                        // clock; ahead of it, it reached its end early, stood on its last frame and was sent back, so
                        // its end played twice; behind it, its end was cut) the clip is stopped and sent to the clock's
                        // place, the clock waits while it goes there, and then it plays. After that it is left to play.
                        var off = V.currentTime - want, fresh = toonJump || !S.live || V.loop || S.idle != null;
                        if (fresh) S.went = 0;
                        S.live = true;
                        V.loop = false; S.idle = null;
                        if (S.went && V.currentTime > S.wentAt + 0.005) S.went = 0;           // (it moves)
                        if (!V.paused && !S.went) V._xvMoved = performance.now();
                        // a small difference is made good by its speed, never by a jump
                        var speed = !fresh && !V.paused && !S.went && Math.abs(off) > 0.1 ? rate * clamp(1 - 0.6 * off, 0.8, 1.25) : rate;
                        if (Math.abs(V.playbackRate - speed) > 0.02) V.playbackRate = speed;
                        if (busy) { /* going to its place: it starts when it is there */ }
                        else if (fresh && Math.abs(off) > 0.12) {
                            if (!V.paused) V.pause();
                            try { V.currentTime = want; } catch (e) {}
                        } else if (V.paused) {
                            // (a clip that ran a little ahead and is at its end stays on its last frame: it is not sent back)
                            if (V.currentTime >= len - 0.05 && off >= -0.12) { /* at its end */ }
                            else if (Math.abs(off) > 0.12) { try { V.currentTime = want; } catch (e) {} }
                            else {
                                S.went = performance.now(); S.wentAt = V.currentTime;
                                var pr = V.play(); if (pr && pr.catch) pr.catch(function () {});
                            }
                        }
                        else if (Math.abs(off) > TOON_DRIFT) { V.pause(); try { V.currentTime = want; } catch (e) {} }
                    }
                    // The clock waits only for a clip that is starting: loading, going to its place before it plays, or
                    // told to play and not moving yet (it slept, see toonWake).
                    if (CFG.mode === 'preview' && toonPlay && !V.error && want < len - 0.3
                        && (V.readyState < 2 || (V.seeking && V.paused) || (S.went && performance.now() - S.went > 160))) waitFor = true;
                }
                if (S.img) {
                    // One slow move a shot: 6% of the frame over the shot, on a picture drawn a little larger than the frame.
                    var z = 1.09, dx = 0, dy = 0, m = S.move, a = 2 * p - 1;
                    if (m === 'push') z = 1.03 + 0.085 * p;
                    else if (m === 'pull') z = 1.115 - 0.085 * p;
                    else if (m === 'left') dx = -2.6 * a;
                    else if (m === 'right') dx = 2.6 * a;
                    else if (m === 'up') dy = -2.2 * a;
                    else if (m === 'down') dy = 2.2 * a;
                    dx += Math.sin(u * 0.7 + j) * 0.12; dy += Math.cos(u * 0.53 + j * 2) * 0.1;      // a hand-held float
                    S.img.style.transform = 'translate(' + dx.toFixed(3) + '%,' + dy.toFixed(3) + '%) scale(' + z.toFixed(4) + ')';
                }
                if (S.card) {
                    // A lettered card writes itself on as it is said.
                    var cps = Math.max(18, S.words.length / Math.max(0.6, Math.min(2.2, (t1 - t0) * 0.5)));
                    var show = S.words.slice(0, Math.max(0, Math.round((u - 0.1) * cps)));
                    if (S.line.textContent !== show) S.line.textContent = show;
                }
            }
        }
        toonBuffer(waitFor);
    }
    // A clip that is not on screen waits at its start, so its shot begins on a frame that is there already.
    function toonRewind(v) {
        if (CFG.mode !== 'preview' || !v || v.readyState < 1 || v.seeking || !v.paused) return;
        if (v.currentTime > 0.05) { try { v.currentTime = 0; } catch (e) {} }
    }
    function toonBuffer(on) {
        if (on === toonBuf || CFG.mode !== 'preview') return;
        toonBuf = on;
        try { parent.postMessage({ xv: 'buffer', on: on }, '*'); } catch (e) {}
    }
    function sceneMotion(t) {
        toonShots(t);
        toonSets(t);
        toonMotion(t);
        if (STYLE !== 'cinematic') return;
        var nodes = document.querySelectorAll('svg.sc');
        for (var i = 0; i < nodes.length; i++) {
            var svg = nodes[i];
            var g = mountScene(svg);
            if (!g) continue;
            if (svg.dataset.sc === 'bot' || svg.classList.contains('sc-bot')) {
                botMotion(svg, g, t, i);
                continue;
            }
            if (svg.dataset.sc === 'brand' || svg.classList.contains('sc-brand')) {
                brandMotion(svg, g, t, i);
                continue;
            }
            var hook = sceneHook(svg);
            var depth = +svg.dataset.depth || 1;
            var amp = (hook ? 22 : 12) * depth;
            var dx = Math.sin(t * 0.33 + i) * amp;
            var dy = Math.cos(t * 0.21 + i) * amp * 0.18;
            // Move inside the SVG, in its own units, so the edges stay anti-aliased.
            var bw = (svg.width && svg.width.baseVal && svg.width.baseVal.value) || 200;
            var vw = (svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width) || bw;
            var ku = vw / (bw || 1);
            var drive = 0;
            if (svg.dataset.drive === '1') drive = Math.max(0, t - slideT0(svg)) * 48;
            g.setAttribute('transform', 'translate(' + (dx * ku + drive).toFixed(2) + ' ' + (dy * ku).toFixed(2) + ')');
            // SVG angles grow clockwise. The nose is to the right, so forward is clockwise.
            var rate = svg.dataset.drive === '1' ? 320 : (hook ? 240 : 150);
            var spin = (t * rate) % 360;
            var wheels = g.querySelectorAll('.sc-wheel');
            for (var w = 0; w < wheels.length; w++) {
                var cx = wheels[w].dataset.cx, cy = wheels[w].dataset.cy;
                wheels[w].setAttribute('transform', 'rotate(' + spin.toFixed(2) + ' ' + cx + ' ' + cy + ')');
            }
            var glows = g.querySelectorAll('.sc-glow');
            for (var k = 0; k < glows.length; k++) {
                var flick = Math.sin(t * (hook ? 4.2 : 2.4) + k * 1.7);
                glows[k].setAttribute('opacity', flick > 0.82 ? '0.45' : '1');
            }
            var smoke = g.querySelectorAll('.sc-smoke');
            for (var s = 0; s < smoke.length; s++) {
                var rise = ((t * (hook ? 10 : 6) + s * 5) % 12);
                smoke[s].setAttribute('transform', 'translate(0 ' + (-rise).toFixed(2) + ')');
                smoke[s].setAttribute('opacity', (0.2 + 0.45 * (1 - rise / 12)).toFixed(3));
            }
        }
        var flows = document.querySelectorAll('.sc-flow');
        for (var f = 0; f < flows.length; f++) {
            flows[f].setAttribute('stroke-dashoffset', (-t * 36).toFixed(2));
        }
        var rings = document.querySelectorAll('.sc-orbit');
        for (var r = 0; r < rings.length; r++) {
            var orbs = rings[r].querySelectorAll('.sc-orb');
            var n = orbs.length || 1;
            for (var o = 0; o < orbs.length; o++) {
                var ang = t * 0.35 + o * Math.PI * 2 / n;
                orbs[o].style.left = (960 + Math.cos(ang) * 420 - 90).toFixed(1) + 'px';
                orbs[o].style.top = (580 + Math.sin(ang) * 190 - 90).toFixed(1) + 'px';
            }
        }
    }

    var DEMOS = CFG.demos || [];
    DEMOS.forEach(function (d) {
        var el = document.createElement('div');
        el.className = 'sc-demo';
        el.innerHTML = '<div class="k">Demo video</div><div class="t"></div><div class="n"></div>';
        el.querySelector('.t').textContent = d.label || 'Demo video';
        el.querySelector('.n').textContent = d.note || 'Upload a screen recording in Clips. Narration keeps playing.';
        stage.appendChild(el);
        d.el = el;
    });
    function placeDemos(t) {
        for (var i = 0; i < DEMOS.length; i++) {
            var d = DEMOS[i];
            var extra = window.XVFx ? XVFx.clipExtra(d, slides) : 0;
            var strict = t >= +d.t0 && t < +d.t1;
            var on = strict || (extra > 0.02 && t >= +d.t1 && t < +d.t1 + extra);
            // Never behind a clip (user, 2026-12-04: "no demo placeholders behind any clips"): while any
            // clip is on screen, on this slide or running over from the one before, the placeholder is off.
            if (on && (clipAt(t) || clipTail(t))) on = false;
            d.el.style.display = on ? 'block' : 'none';
            if (!on) { if (window.XVFx) XVFx.clearMedia(d.el); continue; }
            if (window.XVFx) XVFx.styleMedia(d.el, d, t, strict);
        }
    }

    // Illustrated demo window: traffic lights, a title, grey bars, one live
    // element, one short label, and a cursor that glides to a click. The same
    // picture is drawn in the preview and in the final render.
    var MOCKS = CFG.mockups || [];
    function mockSvg() {
        return '<svg class="mk-cur" viewBox="0 0 48 48"><polygon points="3,3 3,40 16,28 26,44 33,40 22,24 40,24" fill="#f2f4f8" stroke="#090c12" stroke-width="2"></polygon></svg>';
    }
    MOCKS.forEach(function (m) {
        var el = document.createElement('div');
        el.className = 'sc-mockup';
        var w = m.window || [720, 128, 1080, 820];
        var s = m.screen || [744, 200, 1032, 716];
        el.innerHTML = '<div class="mk-win"><div class="mk-bar"><span class="mk-dots"><i></i><i></i><i></i></span><span class="mk-tab"></span></div></div>'
            + '<div class="mk-screen"><div class="mk-draw"></div></div><div class="mk-lab"></div>' + mockSvg() + '<div class="mk-pulse"></div>';
        var win = el.querySelector('.mk-win');
        win.style.left = w[0] + 'px'; win.style.top = w[1] + 'px';
        win.style.width = w[2] + 'px'; win.style.height = w[3] + 'px';
        var sc = el.querySelector('.mk-screen');
        sc.style.left = s[0] + 'px'; sc.style.top = s[1] + 'px';
        sc.style.width = s[2] + 'px'; sc.style.height = s[3] + 'px';
        el.querySelector('.mk-tab').textContent = m.title || 'Demo';
        var lb = m.label_box || [120, 148, 540, 96];
        var lab = el.querySelector('.mk-lab');
        lab.style.left = lb[0] + 'px'; lab.style.top = lb[1] + 'px'; lab.style.width = lb[2] + 'px';
        stage.appendChild(el);
        m.el = el;
    });
    // The label's left edge: where the slide's own words start (user, 2026-12-03: "text should be
    // left aligned"), so the label, the logo, the title and the chip share one edge.
    function mockLeft(m) {
        if (m.__left != null) return m.__left;
        var sec = document.getElementById(m.slide), left = null, lim = (m.window || [720])[0] - 160;
        if (sec) for (var i = 0; i < sec.children.length; i++) {
            var ch = sec.children[i];
            if (!ch.offsetWidth || !ch.offsetHeight) continue;
            var x = ch.offsetLeft;
            if (x >= 40 && x <= lim && (left === null || x < left)) left = x;
        }
        if (left !== null) m.__left = left;
        return left;
    }
    function mockBeat(m, local) {
        var beats = m.beats || [];
        var b = beats[0] || null;
        for (var i = 0; i < beats.length; i++) if (local + 0.001 >= +beats[i].t) b = beats[i];
        return b;
    }
    function mockSmooth(u) { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); }
    // Where the cursor lands: the live element, which sits on the capture's click.
    function mockAim(b, box) {
        var w = box[2], h = box[3], kind = b.kind || 'bars';
        if (kind === 'nodes') {
            return [clamp((+b.to[0]) * w, w * 0.28, w * 0.72) / w, clamp((+b.to[1]) * h, 80, h - 80) / h];
        }
        if (kind === 'ring') {
            var d = Math.min(w, h) * 0.42;
            return [clamp((+b.to[0]) * w, d / 2 + 8, w - d / 2 - 8) / w,
                    clamp((+b.to[1]) * h, d / 2 + 8, h - d / 2 - 8) / h];
        }
        if (kind === 'text') return [0.42, Math.min(0.85, 140 / Math.max(1, h))];
        var top = 48 + (+b.live % 4) * 78 + 14;
        return [Math.min(0.9, 0.2 + (+b.value || 0.5) * 0.5), top / Math.max(1, h)];
    }
    function placeMockups(t) {
        for (var i = 0; i < MOCKS.length; i++) {
            var m = MOCKS[i];
            var on = t >= +m.t0 && t < +m.t1;
            m.el.style.display = on ? 'block' : 'none';
            if (!on) continue;
            var local = t - (+m.t0);
            var b = mockBeat(m, local);
            if (!b) continue;
            var filmed = !!CLIP_BY_SLIDE[m.slide];
            var sc = m.el.querySelector('.mk-screen');
            sc.style.background = filmed ? 'transparent' : 'var(--panel)';
            var draw = m.el.querySelector('.mk-draw');
            draw.style.display = filmed ? 'none' : 'block';
            if (!filmed && draw.dataset.beat !== String(b.t)) {
                draw.dataset.beat = String(b.t);
                draw.innerHTML = mockDraw(b, m.screen || [0, 0, 1032, 716]);
            }
            if (!filmed) mockProgress(draw, b, local);
            var labEl = m.el.querySelector('.mk-lab'), labLeft = mockLeft(m);
            labEl.textContent = b.label || '';
            if (labLeft !== null) labEl.style.left = labLeft + 'px';
            var span = Math.max(0.05, (+b.move1) - (+b.move0));
            var u = mockSmooth((local - (+b.move0)) / span);
            var box = m.screen || [0, 0, 100, 100];
            var aim = mockAim(b, box);
            var x = box[0] + ((+b.from[0]) + (aim[0] - (+b.from[0])) * u) * box[2];
            var y = box[1] + ((+b.from[1]) + (aim[1] - (+b.from[1])) * u) * box[3];
            var cur = m.el.querySelector('.mk-cur');
            cur.style.left = x.toFixed(1) + 'px';
            cur.style.top = y.toFixed(1) + 'px';
            var age = local - (+b.click);
            var pulse = m.el.querySelector('.mk-pulse');
            // A recording in the window has its own cursor and its own clicks: the drawn arrow and its pulse are
            // not laid over it (user, 2026-12-04, of an arrow that clicked on plain text beside the recording's own
            // cursor: "there are two cursors here and there should not be a special effect if one of the cursors
            // is not clicking an object like a button"). In the drawn window the arrow shows only for its click:
            // from the start of its glide until a moment after it.
            var shown = !filmed && local >= (+b.move0) - 0.02 && age < 0.45;
            cur.style.display = shown ? 'block' : 'none';
            var hot = !filmed && age >= 0 && age < 0.32;
            pulse.style.display = hot ? 'block' : 'none';
            if (hot) {
                var tip = box[0] + aim[0] * box[2];
                var tipy = box[1] + aim[1] * box[3];
                pulse.style.left = tip.toFixed(1) + 'px';
                pulse.style.top = tipy.toFixed(1) + 'px';
                var g = age / 0.32;
                pulse.style.transform = 'scale(' + (0.45 + 0.7 * g).toFixed(3) + ')';
                pulse.style.opacity = (1 - g).toFixed(3);
            }
        }
    }
    function mockDraw(b, box) {
        var w = box[2], h = box[3], kind = b.kind || 'bars';
        if (kind === 'ring') {
            var d = Math.min(w, h) * 0.42;
            var cx = clamp((+b.to[0]) * w, d / 2 + 8, w - d / 2 - 8);
            var cy = clamp((+b.to[1]) * h, d / 2 + 8, h - d / 2 - 8);
            return '<div class="mk-ring" data-live="ring" style="left:' + (cx - d / 2).toFixed(0) + 'px;top:' + (cy - d / 2).toFixed(0)
                + 'px;width:' + d.toFixed(0) + 'px;height:' + d.toFixed(0) + 'px"><b>0</b></div>';
        }
        if (kind === 'nodes') {
            var html = '<svg class="mk-nodes" data-live="nodes" viewBox="0 0 ' + w.toFixed(0) + ' ' + h.toFixed(0) + '">';
            var ax = clamp((+b.to[0]) * w, w * 0.28, w * 0.72);
            var y = clamp((+b.to[1]) * h, 80, h - 80);
            var xs = [ax - w * 0.26, ax, ax + w * 0.26];
            html += '<line data-wire="1" x1="' + xs[0] + '" y1="' + y + '" x2="' + xs[1] + '" y2="' + y + '" stroke="#8a94a6" stroke-width="6" stroke-linecap="round"/>';
            html += '<line data-wire="2" x1="' + xs[1] + '" y1="' + y + '" x2="' + xs[2] + '" y2="' + y + '" stroke="#8a94a6" stroke-width="6" stroke-linecap="round"/>';
            html += '</svg>';
            for (var n = 0; n < 3; n++) {
                html += '<div class="mk-node' + (n === 1 ? ' on' : '') + '" style="left:' + xs[n].toFixed(0) + 'px;top:' + y.toFixed(0) + 'px">' + (n + 1) + '</div>';
            }
            return html;
        }
        if (kind === 'text') {
            return '<div class="mk-sk" style="top:48px"></div><div class="mk-phrase" data-live="text" style="top:120px"></div>'
                + '<div class="mk-sk" style="top:220px"></div><div class="mk-sk" style="top:280px;width:60%"></div>';
        }
        var bars = '';
        for (var i = 0; i < 4; i++) {
            var top = 48 + i * 78;
            if (i === (+b.live % 4)) bars += '<div class="mk-livebar" data-live="bar" style="top:' + top + 'px"></div>';
            else bars += '<div class="mk-sk" style="top:' + top + 'px"></div>';
        }
        return bars;
    }
    function mockProgress(draw, b, local) {
        var p = mockSmooth((local - (+b.t)) / Math.max(0.2, +b.dur));
        var v = Math.max(0.08, Math.min(1, +b.value || 0.5));
        var live = draw.querySelector('[data-live]');
        if (!live) return;
        var which = live.getAttribute('data-live');
        if (which === 'bar') live.style.width = (36 + p * v * ((draw.parentNode.offsetWidth || 800) - 96)).toFixed(0) + 'px';
        else if (which === 'text') live.textContent = b.text || b.label || '';
        else if (which === 'ring') {
            var n = Math.round(p * v * 100);
            var num = live.querySelector('b');
            if (num) num.textContent = String(n);
            live.style.borderTopColor = 'var(--gold)';
            live.style.borderRightColor = p > 0.25 ? 'var(--gold)' : 'var(--line)';
            live.style.borderBottomColor = p > 0.5 ? 'var(--gold)' : 'var(--line)';
            live.style.borderLeftColor = p > 0.75 ? 'var(--gold)' : 'var(--line)';
        }
        var wires = draw.querySelectorAll('[data-wire]');
        for (var i = 0; i < wires.length; i++) {
            var len = wires[i].getTotalLength ? wires[i].getTotalLength() : 400;
            wires[i].style.strokeDasharray = len;
            wires[i].style.strokeDashoffset = String(len * (1 - mockSmooth(p * (i === 0 ? 1.4 : 0.9))));
        }
    }

    function transitionOf(s) { var n = slides[s.i + 1]; return n ? n.trans : 'cut'; }
    var BOOKS = CFG.bookends || {};
    var bookPlaying = false;
    function bookendVideo(key) {
        var b = BOOKS[key];
        if (!b || !b.src || MODE !== 'preview') return null;
        if (b.el) return b.el;
        var v = document.createElement('video');
        v.playsInline = true;
        v.preload = 'auto';
        v.setAttribute('playsinline', '');
        v.src = b.src;
        v.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:contain;background:#000;z-index:820;visibility:hidden;pointer-events:none;';
        v.style.background = b.bg || '#000';
        stage.appendChild(v);
        b.el = v;
        return v;
    }
    // While the intro or the end clip is on, the page has no slide of its own
    // and showed its bare white sheet; a dark end clip fading in over it
    // flashed white (and the warp's open corners showed it) before the end
    // clip (user, 2026-11-28). A cover in the colour of the clip's first
    // frame (b.bg) lies under it, so the clip fades in over itself: black
    // under the end clip, white under a white intro. Its fade out (after t1)
    // still shows the next slide.
    var bookCover = null;
    function ensureBookCover() {
        if (!bookCover) {
            bookCover = document.createElement('div');
            bookCover.className = 'xv-bookend-cover';
            bookCover.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;z-index:819;pointer-events:none;display:none;';   // just under the clip (820)
            stage.appendChild(bookCover);
        }
        return bookCover;
    }
    // ---- The change INTO the intro, the end clip or the credibility line. They have no section of
    // their own, so no slide carried the effect picked for them: the frame cut to the cover and the
    // clip faded in (user, 2026-12-04: "the transition BEFORE the intro clip (Roz intro) is still
    // not playing"). Each one with an effect now has a stand-in that the effect treats as the
    // incoming slide: the slide before it (or the 3D scene's last picture) is the outgoing one, the
    // effect's light is drawn over both, and the incoming picture is the clip itself in the preview
    // and its cover in the render (where the clip is laid on afterwards).
    var BOOK_IN = [];
    ['credibility', 'intro', 'end'].forEach(function (key) {
        var b = BOOKS[key], e = b && b.enter;
        if (!window.XVFx || !b || !e || !e.style || !(+e.dur > 0.05)) return;
        BOOK_IN.push({ key: key, book: b, el: ensureBookCover(), i: -1, t0: +b.t0, t1: +b.t1,
                       fx: String(e.style).toLowerCase(), fxDur: +e.dur, fxAmp: clamp(+e.amp || 1, 0.15, 1), items: [], cams: [] });
    });
    function bookFx(t) {
        for (var k = 0; k < BOOK_IN.length; k++) {
            var v = BOOK_IN[k];
            if (t < v.t0 || t >= v.t0 + v.fxDur - 1e-4) continue;
            var out = null;
            for (var i = 0; i < slides.length; i++) if (endsAt(slides[i], v.t0)) out = slides[i];
            if (!out) return null;                  // (nothing before it: it comes in from the dark as before)
            return { inn: v, out: out, p: (t - v.t0) / v.fxDur, style: v.fx, amp: v.fxAmp, dur: v.fxDur, seed: 'xv-' + v.key,
                     chapter: false, book: v.book };
        }
        return null;
    }
    function placeBookendCover(t) {
        var on = null;
        ['credibility', 'intro', 'end'].forEach(function (key) {
            var b = BOOKS[key];
            if (b && t >= +b.t0 - 0.001 && t < +b.t1) on = b;
        });
        if (on) ensureBookCover();
        if (!bookCover) return;
        var fx = window.XVFx ? XVFx.current : null;
        var coming = !!(fx && fx.book && fx.book === on);
        // While its effect plays the cover is the incoming picture only where there is no clip to be it
        // (the render); in the preview the clip is, and a cover under a half-shown clip would darken it.
        var hide = coming && !!(on.el);
        bookCover.style.display = on && !hide ? 'block' : 'none';
        if (on) bookCover.style.background = on.bg || '#000';
        if (window.XVFx) {
            if (coming && !hide) XVFx.paint(fx.inn, fx);
            else if (bookCover.__fx) XVFx.clearMedia(bookCover);
            bookCover.__fx = coming && !hide;
        }
    }
    // The last scene before the end clip fades out, its presenter and everything on it together
    // (BOOKS.end.fade), and the frame stays empty until the end clip starts (user, 2026-12-14).
    // A veil in the end clip's own first colour over the whole frame: the presenter lies under the
    // page in the render, so the page's veil takes her out at the same rate.
    var endVeil = null;
    function placeEndVeil(t) {
        var b = BOOKS.end, f = b && b.fade;
        var o = f && t >= +f.t0 && t < +b.t0 ? clamp((t - (+f.t0)) / Math.max(0.05, +f.t1 - (+f.t0)), 0, 1) : 0;
        if (!endVeil) {
            if (o <= 0) return;
            endVeil = document.createElement('div');
            endVeil.className = 'xv-end-veil';
            endVeil.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;z-index:1001;pointer-events:none;display:none;';
            stage.appendChild(endVeil);
        }
        endVeil.style.display = o > 0 ? 'block' : 'none';
        if (o > 0) {
            endVeil.style.background = b.bg || '#000';
            endVeil.style.opacity = (o * o * (3 - 2 * o)).toFixed(3);
        }
    }
    function placeBookends(t) {
        placeEndVeil(t);
        ['credibility', 'intro', 'end'].forEach(bookendVideo);      // (the cover asks whether its clip is on the page)
        placeBookendCover(t);
        ['credibility', 'intro', 'end'].forEach(function (key) {
            var b = BOOKS[key];
            var v = bookendVideo(key);
            if (!b || !v) return;
            var extra = (b.exit && +b.exit.dur) || 0;
            var on = t >= +b.t0 - 0.001 && t < +b.t1 + extra;
            v.style.visibility = on ? '' : 'hidden';
            if (!on) { if (!v.paused) v.pause(); return; }
            var local = Math.max(0, t - (+b.t0));
            var o = 1;
            if (b.enter && b.enter.style && local < +b.enter.dur) o = local / Math.max(0.05, +b.enter.dur);
            var remain = (+b.t1 + extra) - t;
            if (b.exit && b.exit.style && remain < +b.exit.dur) o = Math.min(o, Math.max(0, remain) / Math.max(0.05, +b.exit.dur));
            v.style.opacity = o >= 0.999 ? '' : Math.max(0, o).toFixed(3);
            // The change into the next slide (pixel, glitch…) on the video itself, as the render does.
            if (window.XVFx) XVFx.styleMedia(v, { t0: +b.t0, t1: +b.t1 }, t, false);
            // The sound plays in the dialog (the page with the Play button): a
            // browser does not let this frame start a video with sound itself.
            v.muted = true;
            var hold = v.duration && local >= v.duration - 0.05;
            var want = hold ? Math.max(0, v.duration - 0.04) : local;
            if (bookPlaying && !hold) {
                if (v.paused) { v.currentTime = want; var pr = v.play(); if (pr && pr.catch) pr.catch(function () {}); }
                else if (Math.abs(v.currentTime - want) > 0.35) v.currentTime = want;
            } else {
                if (!v.paused) v.pause();
                if (Math.abs((v.currentTime || 0) - want) > 0.08) v.currentTime = want;
            }
        });
    }
    function slideTail(s) {
        if (BOOKS.credibility && endsAt(s, +BOOKS.credibility.t0)) return (BOOKS.credibility.enter && +BOOKS.credibility.enter.dur) || 0;
        if (BOOKS.intro && endsAt(s, +BOOKS.intro.t0)) return (BOOKS.intro.enter && +BOOKS.intro.enter.dur) || 0;
        if (BOOKS.end && endsAt(s, +BOOKS.end.t0)) return (BOOKS.end.enter && +BOOKS.end.enter.dur) || 0;
        var tr = MOVES && transitionOf(s) === 'push' ? TR_OUT : TR;
        return window.XVFx ? XVFx.tail(s, slides, tr) : (transitionOf(s) === 'cut' ? 0 : tr);
    }

    // ---- Layered slide changes. A slide's pieces are its top-level parts (one
    // wrapper is looked through). The move depends on the incoming slide:
    // depth (pieces arrive from in front of the camera, blur clearing), sweep
    // (from the side, skewed), zoom (a chapter card: the old slide zooms
    // through the camera, the card rises), parallax (a scene: its background
    // slower than its foreground) and drop (the asset slide). The old slide's
    // pieces leave to match. A pure function of time.
    function piecesOf(el) {
        var keep = function (k) { return k.tagName !== 'STYLE' && k.tagName !== 'SCRIPT'; };
        var kids = Array.prototype.filter.call(el.children, keep);
        if (kids.length === 1 && kids[0].tagName !== 'svg') {
            var cls = kids[0].getAttribute('class') || '';
            var inner = Array.prototype.filter.call(kids[0].children, keep);
            if (inner.length >= 2 && !/\b(scene|camera)\b/.test(cls)) kids = inner;
        }
        return kids.slice(0, 16).map(function (e) {
            var cls = e.getAttribute('class') || '';
            return { e: e, base: e.style.transform || '', baseO: e.style.opacity || '', baseF: e.style.filter || '',
                     bg: /\b(scene|fill)\b/.test(cls) || e.tagName === 'svg', live: false };
        });
    }
    function markLive(s) {
        var set = new Set(s.items.map(function (it) { return it.e; }));
        s.cams.forEach(function (c) { set.add(c.e); });
        (s.pieces || []).forEach(function (pc) { pc.live = set.has(pc.e); });
    }
    function moveOf(s) {
        if (!s) return 'depth';
        if (s.kind === 'chapter') return 'zoom';
        if (s.kind === 'scene') return 'parallax';
        if (s.kind === 'asset') return 'drop';
        return s.i % 3 === 1 ? 'sweep' : 'depth';
    }
    function inLen(s) { return TR_IN + STG * Math.max(0, (s.pieces || []).length - 1); }
    function resetPieces(s) {
        (s.pieces || []).forEach(function (pc) {
            if (!pc.live) {
                pc.e.style.transform = pc.base;
                pc.e.style.opacity = pc.baseO;
            }
            pc.e.style.filter = pc.baseF;
        });
        s.layered = false;
    }
    function setPieces(s, t, inP, outP) {
        var mvIn = moveOf(s), nx = slides[s.i + 1], mvOut = moveOf(nx);
        var dir = s.i % 2 ? 1 : -1, ndir = nx && nx.i % 2 ? 1 : -1;
        for (var k = 0; k < s.pieces.length; k++) {
            var pc = s.pieces[k], e = pc.e, tf = '', o = 1, blur = 0;
            if (inP >= 0) {
                var u = clamp((inP - k * STG) / TR_IN, 0, 1), eo = E.out(u), w = 1 - eo;
                if (mvIn === 'sweep') {
                    tf = 'translateX(' + (dir * 300 * w).toFixed(1) + 'px) skewX(' + (-dir * 10 * w).toFixed(2) + 'deg)';
                    blur = 12 * w * w; o = clamp(u * 2.4, 0, 1);
                } else if (mvIn === 'zoom') {
                    tf = 'translateY(' + (110 * w).toFixed(1) + 'px) scale(' + (0.84 + 0.16 * eo).toFixed(4) + ')';
                    blur = 10 * w; o = clamp(u * 2, 0, 1);
                } else if (mvIn === 'parallax') {
                    tf = 'translateX(' + ((pc.bg ? 380 : 620 + 90 * k) * w).toFixed(1) + 'px)';
                    blur = (pc.bg ? 4 : 12) * w; o = clamp(u * 2.2, 0, 1);
                } else if (mvIn === 'drop') {
                    tf = 'translateY(' + (-180 * (1 - E.back(u))).toFixed(1) + 'px) rotate(' + ((k % 2 ? 4 : -4) * w).toFixed(2) + 'deg)';
                    o = clamp(u * 3, 0, 1);
                } else {
                    tf = 'translateY(' + (40 * w).toFixed(1) + 'px) scale(' + (1 + 0.18 * w).toFixed(4) + ')';
                    blur = 16 * w; o = clamp(u * 2.2, 0, 1);
                }
            }
            if (outP >= 0 && mvOut !== 'zoom') {
                var v = clamp((outP - k * STG * 0.5) / TR_OUT, 0, 1), f = v * v * (3 - 2 * v), tf2;
                if (mvOut === 'sweep') tf2 = 'translateX(' + (-ndir * 360 * f).toFixed(1) + 'px) skewX(' + (ndir * 10 * f).toFixed(2) + 'deg)';
                else if (mvOut === 'parallax') tf2 = 'translateX(' + (-(pc.bg ? 200 : 300 + 140 * k) * f).toFixed(1) + 'px)';
                else if (mvOut === 'drop') tf2 = 'translateY(' + (150 * f).toFixed(1) + 'px) rotate(' + ((k % 2 ? -3 : 3) * f).toFixed(2) + 'deg)';
                else tf2 = 'translateY(' + (-50 * f).toFixed(1) + 'px) scale(' + (1 - 0.12 * f).toFixed(4) + ')';
                tf = (tf2 + ' ' + tf).trim();
                blur = Math.max(blur, 12 * f);
                o *= 1 - f;
            }
            var cur = pc.live ? (e.style.transform || '') : pc.base;
            var curO = pc.live ? (e.style.opacity === '' ? 1 : +e.style.opacity) : (pc.baseO === '' ? 1 : +pc.baseO);
            e.style.transform = (tf + ' ' + cur).trim();
            var oo = curO * o;
            e.style.opacity = oo >= 0.999 ? (pc.live ? e.style.opacity : pc.baseO) : Math.max(0, oo).toFixed(3);
            e.style.filter = blur > 0.3 ? ('blur(' + blur.toFixed(1) + 'px) ' + pc.baseF).trim() : pc.baseF;
        }
        s.layered = true;
    }
    // The slide's own state during a layered change, or null when none is playing.
    function layerSlide(s, t) {
        var pcs = s.pieces || [];
        var nx = slides[s.i + 1];
        // (a slide that came in on a stylized transition is at rest when that ends: with a short one, a glitch
        // cut or a soft cut, the pieces' own entrance took over part way and the slide jumped out of focus, 2026-12-20)
        var inP = s.i > 0 && s.trans === 'push' && !s.fx && t < s.t0 + inLen(s) ? t - s.t0 : -1;
        var outP = t >= s.t1 && nx && nx.trans === 'push' ? t - s.t1 : -1;
        if (!pcs.length || (inP < 0 && outP < 0)) {
            if (s.layered) resetPieces(s);
            return null;
        }
        setPieces(s, t, inP, outP);
        var o = inP >= 0 ? E.out(clamp(inP / 0.45, 0, 1)) : 1;
        var r = { o: o, so: 1, tf: '', f: '' };
        if (outP >= 0) {
            var q = clamp(outP / TR_OUT, 0, 1), f = q * q * (3 - 2 * q);
            r.o = o * (1 - f);
            if (moveOf(nx) === 'zoom') {
                // Into a chapter card: the old slide zooms through the camera.
                r.tf = 'scale(' + (1 + 0.75 * f * f).toFixed(4) + ')';
                r.f = f > 0.02 ? 'blur(' + (18 * f).toFixed(1) + 'px)' : '';
                r.so = 1 - f;
            }
        }
        return r;
    }

    // The opening's camera: one slow, steady push in across the whole opening (user,
    // 2026-12-03: "the animations are pulsing which is distraction"). It used to push in over
    // each 1.5-3 s card, ease back before every cut and punch 2.5% on each reveal: a zoom
    // in and out every two seconds once the cuts were no longer slams. Now it eases back
    // once, before the first slide after the opening.
    var HOOK_PUSH = 0.05, HOOK_BACK_S = 0.45;
    var HOOK_SPAN = null;
    window.__xvHookPush = 1 + HOOK_PUSH;     // the slam starts the old slide from here (no jump)
    // The opening's camera moves only a plain full-frame slide: a slide in a spot, or
    // with a clip, a picture, an article or the presenter on it keeps its geometry.
    function plainHookSlide(s) {
        var id = s.el.id;
        if (CLIP_BY_SLIDE[id] || SLIDE_SPOT[id] || SPOT_PIC[id] || (typeof PIC_EL !== 'undefined' && PIC_EL[id])) return false;
        if (s.el.getAttribute('data-host') || s.el.querySelector('.photo-spot, video, iframe')) return false;
        if ((typeof ARTICLES !== 'undefined' ? ARTICLES : []).some(function (a) { return a.slide === id; })) return false;
        return !SECS.some(function (x) { return +x.t0 < s.t1 && +x.t1 > s.t0; });
    }
    // The slam lands on something: when nothing on an opening slide shows by the
    // middle of its slam, its first reveal (cued in the slide's first second) moves
    // up to the slam; the others keep their timing (a staggered list stays staggered).
    function hookPrep(s) {
        if (s.hook !== undefined) return;
        s.hook = s.el.dataset.beat === 'hook';
        s.hookCam = s.hook && plainHookSlide(s);
        if (s.hookCam) s.el.dataset.hookCam = '1';
        var items = s.items || [];
        if (!s.hook || s.fx !== 'slam' || !items.length) return;
        var land = s.t0 + s.fxDur * 0.5;
        if (items.some(function (it) { return it.t <= land; })) return;
        var first = items.reduce(function (m, it) { return it.t < m.t ? it : m; });
        if (first.t - s.t0 < 1.0) first.t = s.t0 + 0.06;
    }
    // From the first moving card of the opening to the end of its last one.
    function hookSpan() {
        if (HOOK_SPAN) return HOOK_SPAN;
        var a = null, b = null;
        for (var i = 0; i < slides.length; i++) {
            hookPrep(slides[i]);
            if (!slides[i].hookCam) continue;
            var s0 = slides[i].t0 + (slides[i].fx === 'slam' ? slides[i].fxDur : 0);
            if (a === null || s0 < a) a = s0;
            if (b === null || slides[i].t1 > b) b = slides[i].t1;
        }
        HOOK_SPAN = { a: a || 0, b: b || 0 };
        return HOOK_SPAN;
    }
    function hookCam(s, t) {
        hookPrep(s);
        if (!s.hookCam) return '';
        var H = hookSpan();
        var k = clamp((t - H.a) / Math.max(0.5, H.b - H.a), 0, 1);
        // The cards in the opening share one push (the same size on both sides of a cut).
        // Out of the opening (into the chapter card) it eases back to full size first.
        var nx = slides[s.i + 1];
        if (nx) hookPrep(nx);
        var last = !(nx && nx.hookCam);
        var back = last && nx && nx.fx !== 'slam' ? E.inout(clamp((t - (s.t1 - HOOK_BACK_S)) / HOOK_BACK_S, 0, 1)) : 0;
        var sc = 1 + HOOK_PUSH * k * (1 - back);
        return sc > 1.0005 ? 'scale(' + sc.toFixed(4) + ')' : '';
    }

    var active = [];
    var lastSeek = 0;
    function seek(t) {
        t = clamp(+t || 0, 0, DUR);
        lastSeek = t;
        // 🧱 This scene's surface, or the video's when the scene has none. Before the frame is measured, so type
        // and cards use that surface. Thumbs (pages/thumbs.html) and the video render both come through __seek.
        if (window.XVSurface && window.XVSurface.sync) window.XVSurface.sync(slides, t);
        // A 3D look: the surface is flat while this frame measures the slides
        // (fits, underlines); XVBoard.place lays it into the world at the end.
        if (BOARD && XVBoard.unplace) XVBoard.unplace();
        var fx = window.XVFx ? (XVFx.active(slides, t) || bookFx(t)) : null;
        if (window.XVFx) XVFx.current = fx;
        var vis = [], holes = {};
        underNow = null;
        for (var i = 0; i < slides.length; i++) {
            var s = slides[i];
            var tail = slideTail(s);
            if (t >= s.t0 && t < s.t1 + tail) vis.push(s);
            else if (fx && s === fx.out && s.jn != null && t >= s.jn - 0.06) vis.push(s);     // (after a hidden stretch)
            else if (s.t0 > t + 1) break;
        }
        active.forEach(function (s) {
            if (vis.indexOf(s) < 0) { s.el.classList.remove('on'); s.el.classList.remove('has-article'); }
        });
        var hudW = 0, labelS = null, labelW = -1, splitC = null, splitO = 0, paneP = null, paneO = 0, picsOn = {};
        // A board look moves the camera instead of pushing the slide.
        // A hand-picked transition still plays on the slides themselves.
        var manualBoard = BOARD_DRAWS && !!fx;
        document.body.classList.toggle('film-show-slides', manualBoard);
        vis.forEach(function (s) {
            prep(s);
            hookPrep(s);
            s.el.classList.add('on');
            if (s.fitBox && !s.fitDone) refitMeasure(s);
            if (!s.centered) centerWords(s);
            if (!s.quoteDone) fitQuotes(s);
            var o = 1, ty = 0;
            var inFx = fx && (s === fx.inn || s === fx.out);
            if (inFx) {
                o = XVFx.paint(s, fx);
            } else {
                if (window.XVFx) XVFx.clear(s);
                var L = null;
                if (!BOARD_DRAWS || manualBoard) {
                    L = MOVES ? layerSlide(s, t) : null;
                    if (!L && t < s.t0 + TR && s.i > 0 && s.trans !== 'cut' && !s.fx) {      // (not after its stylized transition)
                        var q = E.out(clamp((t - s.t0) / TR, 0, 1));
                        o = q; ty = s.trans === 'push' ? (1 - q) * 70 : 0;
                    }
                    if (!L && t >= s.t1) {
                        var q2 = E.inout(clamp((t - s.t1) / TR, 0, 1));
                        o *= 1 - q2; ty -= transitionOf(s) === 'push' ? q2 * 90 : 0;
                    }
                }
                if (L) {
                    o = L.o;
                    s.el.style.opacity = L.so >= 1 ? '' : Math.max(0, L.so).toFixed(3);
                    s.el.style.transform = L.tf;
                    s.el.style.filter = L.f;
                    s.secF = !!L.f;
                } else {
                    s.el.style.opacity = o >= 1 ? '' : o.toFixed(3);
                    s.el.style.transform = ty ? 'translateY(' + ty.toFixed(2) + 'px)' : '';
                    if (s.secF) { s.el.style.filter = ''; s.secF = false; }
                }
                // The opening (data-beat="hook"): the camera keeps pushing in and each
                // reveal lands with a small punch (user 2026-12-02: faster, more motion).
                if (!BOARD_DRAWS) {
                    var hk = hookCam(s, t);
                    if (hk) s.el.style.transform = ((s.el.style.transform || '') + ' ' + hk).trim();
                }
            }
            var sp = splitOf(s.el.id);
            // The slide's own spot (or where it goes beside its parts) wins over the clip's older place.
            var mySpot = SLIDE_SPOT[s.el.id];
            var mockupClip = sp && (sp.place === 'mockup' || sp.place === 'tile');     // (✂️ a board's footage cut-out: the board stays, like a demo window)
            var SPn = Array.isArray(mySpot) ? mySpot : mySpot ? null : (sp && !mockupClip) ? slidePaneOf(sp.place) : null;
            // A slide that is already laid out around its presenter plays at full size (user, 2026-12-14, of a
            // slide Claude wrote 1280 wide beside a tall presenter at the right: "it is not formatting correctly
            // around the presenter area"). Claude is told the presenter's box and keeps it clear; the app then
            // shrank the whole slide into the room beside her as well, so it was small with an empty third.
            if (SPn && s.host && !sp && !SLIDE_COVER[s.el.id] && hostClear(s)) SPn = null;
            // A slide playing as a 3D scene has no backing pane: the scene fills its own box.
            // (Nor has a slide tall in a half: the scene shows behind its words, as behind a full slide.)
            var coverS = !!SLIDE_COVER[s.el.id] && Array.isArray(mySpot);
            if (SPn && o > paneO && !SCENE3D[s.el.id] && !coverS) { paneO = o; paneP = SPn; }
            if (sp && !SPn && mySpot && o > splitO) { splitO = o; splitC = sp; }
            placePicture(s, o, t, picsOn);
            // A demo recording sits in the window's screen. The slide (the label,
            // the chrome) stays full size; it is not faded out and not shrunk.
            if (mockupClip) {
                if (o > splitO) { splitO = o; splitC = sp; }
            } else if (sp && !SPn && !mySpot) {   // a clip in the middle: only the clip shows (the user asked, 2026-11-23)
                if (o > splitO) { splitO = o; splitC = sp; }
                if (s.el.__pane) {
                    s.el.style.transformOrigin = ''; s.el.style.borderRadius = '';
                    if (s.el.__cover) { s.el.style.clipPath = ''; s.el.__cover = false; }
                    s.el.__pane = false;
                }
                // The slide's graphics fade out as the clip fades in, so the
                // viewer looks at the video; the darkened background stays.
                var gone = t >= +sp.t0 ? clipFade(sp, t) : 0;
                if (gone > 0) {
                    var left = o * (1 - gone);
                    s.el.style.opacity = left >= 1 ? '' : left.toFixed(3);
                }
            } else if (SPn && coverS) {     // tall in a half: full size, the half shows the slide's own side
                var PC = SPn, kc = PC[3] / 1080, winC = PC[2] / kc, tfc = s.el.style.transform;
                if (s.coverX == null) coverMeasure(s, winC);
                var x0c = s.coverX == null ? (1920 - winC) / 2 : s.coverX;
                var kq = s.coverK || 1, kz = kc * kq, winQ = winC / kq;        // (a little smaller when it is wider than the half)
                s.el.style.transform = 'translate(' + (PC[0] - x0c * kz).toFixed(2) + 'px,' + (PC[1] + (PC[3] - 1080 * kz) / 2).toFixed(2) + 'px) scale(' + kz.toFixed(5) + ')' + (tfc ? ' ' + tfc : '');
                s.el.style.transformOrigin = '0 0';
                s.el.style.clipPath = 'inset(0px ' + Math.max(0, 1920 - x0c - winQ).toFixed(1) + 'px 0px ' + x0c.toFixed(1) + 'px)';
                s.el.__pane = true;
                s.el.__cover = true;
                if (sp && o > splitO) { splitO = o; splitC = sp; }
            } else if (SPn) {     // the slide plays shrunk in its pane (a transition's own move stays inside it)
                var P = SPn, kk = P[2] / 1920, tf = s.el.style.transform;
                s.el.style.transform = 'translate(' + P[0] + 'px,' + P[1] + 'px) scale(' + kk.toFixed(5) + ')' + (tf ? ' ' + tf : '');
                s.el.style.transformOrigin = '0 0';
                s.el.style.borderRadius = (PANES.radius / kk).toFixed(1) + 'px';
                s.el.__pane = true;
                if (sp && o > splitO) { splitO = o; splitC = sp; }
            } else if (s.el.__pane) {
                // Only the pane's own origin is undone (a 3D transition sets its own).
                s.el.style.transformOrigin = '';
                s.el.style.borderRadius = '';
                if (s.el.__cover) { s.el.style.clipPath = ''; s.el.__cover = false; }
                s.el.__pane = false;
            }
            // Before a pause her area closes over her last word (hostGapFade); a new
            // slide's own presenter is the one speaking in that pause.
            if (BROLL[s.el.id] && (!underNow || o > underNow.o)) underNow = { o: o, deep: slideBare(s) };
            if (TOON_UNDER && s.el.classList.contains('style-cartoon') && toonUnderAt(s.el, t)) underNow = { o: 1, deep: false, veil: 0 };
            if (s.host) holes[s.host] = Math.max(holes[s.host] || 0, o * (s.newSlide || (s.jn != null && t >= s.jn - 0.06) ? 1 : hostGapFade(t)));
            s.el.style.zIndex = String(s.i + 1);
            for (var j = 0; j < s.items.length; j++) apply(s, s.items[j], t);
            photoMotion(s, t);
            picMotion(s, t);
            stillDrift(s, t);
            for (var c = 0; c < s.cams.length; c++) camera(s.cams[c], t);
            if (s.hud) hudW = Math.max(hudW, o);
            if (o > labelW) { labelW = o; labelS = s; }
        });
        active = vis;
        for (var pk in PIC_EL) if (!picsOn[pk] && PIC_EL[pk].style.display !== 'none') PIC_EL[pk].style.display = 'none';
        placePanes(splitC, splitO, t, paneP, paneO);
        placeClipDevice(t);
        // Sections the user placed win over a slide's own presenter layout
        // (the two cross-fade at the section's edges).
        var sh = {}, smax = 0;
        for (var q = 0; q < SECS.length; q++) {
            var x = SECS[q];
            if (t <= x.t0 || t >= x.t1) continue;
            var oq = clamp(Math.min((t - x.t0) / SFADE, (x.t1 - t) / SFADE), 0, 1);
            sh[x.layout] = Math.max(sh[x.layout] || 0, oq * hostGapFade(t));
            smax = Math.max(smax, oq);
        }
        if (smax > 0) {
            for (var hn in holes) holes[hn] *= 1 - smax;
            for (var sn in sh) holes[sn] = Math.max(holes[sn] || 0, sh[sn]);
        }
        var frame = null;
        if ((holes.pip || 0) > 0) {
            var wins = HOST.windows || [];
            for (var wi = 0; wi < wins.length; wi++) {
                var fw = wins[wi];
                if (fw.layout === 'pip' && fw.frame && t >= fw.t0 && t < fw.t1) {
                    frame = (HOST.frames || {})[fw.frame] || null;
                    break;
                }
            }
        }
        sceneMotion(t);
        placeDemos(t);
        placeMockups(t);
        placeCutouts(t);
        placePunch(t);
        if (window.XVApp) XVApp.seek(t);       // 🖥️ simulated demos (appdemo.js): the drawn app window at this time
        if (window.XVFx) XVFx.overlay(fx);
        drawGrain(t);
        placeBookends(t);
        chatFocus(t);
        if (window.XVSurface && window.XVSurface.tick) window.XVSurface.tick(t);        // 🧱 the surface's grain moves
        drawBg(t, holes, frame);
        placeHost(holes, t, frame);
        cutFloatingHost(holes);
        placeFrame(frame, frame ? (holes.pip || 0) : 0);
        // The HUD gets a dark backing where it sits over the presenter.
        hud.classList.toggle('over-left', (holes.full || holes.left || 0) > 0.5);
        hud.classList.toggle('over-right', (holes.full || holes.right || 0) > 0.5);
        // A part in a top corner's spot: that corner's label is hidden on the slide.
        var hh = labelS ? HUD_HIDE[labelS.el.id] || [] : [];
        hud.classList.toggle('hide-left', hh.indexOf('left') >= 0);
        hud.classList.toggle('hide-right', hh.indexOf('right') >= 0);
        hud.style.opacity = hudW.toFixed(3);
        if (labelS) {
            if (hudL.textContent !== labelS.label) hudL.textContent = labelS.label;
            var key = labelS.tracker ? 't:' + labelS.tracker : 'd:' + labelS.sidx;
            if (hudR.__key !== key) {
                hudR.__key = key;
                if (labelS.tracker) hudR.textContent = labelS.tracker;
                else {
                    hudR.innerHTML = '';
                    if (SECTIONS.length > 1) SECTIONS.forEach(function (_n, k) {
                        var d = document.createElement('span');
                        d.className = 'dot' + (k < labelS.sidx ? ' done' : k === labelS.sidx ? ' cur' : '');
                        hudR.appendChild(d);
                    });
                }
            }
        }
        bar.style.width = (t / DUR * 1920).toFixed(2) + 'px';
        placeArticle(t);
        placeEmphasis(t);
        if (BOARD && XVBoard.place) XVBoard.place(t);
        if (window.XVEdit) XVEdit.place(t);          // ✂️ cut-out boards: a person in their surroundings, still chalk notes
        return t;
    }

    // Article screenshot over the waves, then marker strokes under chosen lines.
    // Emphasis strokes use the same pen on words that are already on the slide.
    var ARTICLES = CFG.articles || [];
    var EMPHASIS = (CFG.emphasis || {}).marks || [];
    var INK = (CFG.emphasis && CFG.emphasis.accent) || '#f5b83d';
    var artRoot = document.createElement('div');
    artRoot.id = 'article-layer';
    stage.appendChild(artRoot);
    var artSheet = document.createElement('div');
    artSheet.className = 'sheet';
    var artImg = document.createElement('img');
    artImg.alt = '';
    var artSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    artSvg.setAttribute('class', 'ink');
    artSheet.appendChild(artImg);
    artSheet.appendChild(artSvg);
    artRoot.appendChild(artSheet);
    var empSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    empSvg.id = 'emphasis-ink';
    empSvg.setAttribute('viewBox', '0 0 1920 1080');
    stage.appendChild(empSvg);
    var artId = '';

    function easeOut(p) { return 1 - Math.pow(1 - clamp(p, 0, 1), 3); }
    function articleAt(t) {
        for (var i = 0; i < ARTICLES.length; i++) {
            var a = ARTICLES[i];
            // (in3d: it stands in its 3D scene as a thing, with its highlights on it: scene3d.js)
            if (!a.in3d && t >= +a.t0 && t < +a.t1) return a;
        }
        return null;
    }
    // A 3D look lays this layer on the slide board with the slides. Over a 3D scene the board is
    // away in the world (the sheet hung off to one side, tilted and cut off, 2026-12-04): an
    // article marked free lies in the frame instead, in its spot, in front of the 3D picture.
    function articleHome(free) {
        var surf = document.getElementById('surface');
        if (!surf) return;
        if (free && artRoot.parentNode === surf) { artRoot.__lifted = true; stage.appendChild(artRoot); }
        else if (!free && artRoot.__lifted && artRoot.parentNode === stage) { artRoot.__lifted = false; surf.appendChild(artRoot); }
    }
    function containBox(iw, ih, bw, bh) {
        if (!(iw > 0) || !(ih > 0)) return { x: 0, y: 0, w: bw, h: bh };
        var s = Math.min(bw / iw, bh / ih);
        var w = iw * s, h = ih * s;
        return { x: (bw - w) / 2, y: (bh - h) / 2, w: w, h: h };
    }
    function markerPath(x, y, w, h, seed, drop) {
        // drop is how far below the line box the stroke sits. The article
        // passes a larger drop so the thick stroke clears descenders.
        var base = y + h + (drop == null ? Math.max(4, h * 0.16) : drop);
        var amp = Math.max(1.3, Math.min(7, h * 0.1));
        var d = '', n = 8;
        for (var i = 0; i <= n; i++) {
            var f = i / n;
            var yy = base + Math.sin(f * 5.4 + seed * 6.283) * amp + (i % 2 ? 0.7 : -0.45);
            var xx = x + w * f;
            if (i > 0 && i < n) xx += Math.sin(seed * 11 + i) * 1.2;
            d += (i ? 'L' : 'M') + xx.toFixed(1) + ' ' + yy.toFixed(1);
        }
        return d;
    }
    function strokePen(path, p, color, width, linear) {
        var len = 0;
        try { len = path.getTotalLength(); } catch (e) { len = 0; }
        if (!(len > 0)) len = 100;
        var e = linear ? clamp(p, 0, 1) : easeOut(p);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', color);
        path.setAttribute('stroke-width', String(width));
        path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('stroke-linejoin', 'round');
        path.setAttribute('stroke-dasharray', len.toFixed(2));
        path.setAttribute('stroke-dashoffset', (len * (1 - e)).toFixed(2));
    }
    function placeArticle(t) {
        var a = articleAt(t);
        // In a spot of its own (📐 Arrange) the article sits there whole and the slide stays beside it;
        // in the middle (no spot) the slide's own parts hide while it shows.
        var B = a && Array.isArray(a.box) ? a.box : null;
        // (carried past its own slide to be read, it covers the next one the same way)
        var carried = !!(a && a.own1 != null && t >= +a.own1);
        for (var i = 0; i < slides.length; i++) {
            slides[i].el.classList.toggle('has-article', !!(a && !B && !a.peek && (slides[i].el.id === a.slide || carried) && slides[i].el.classList.contains('on')));
        }
        if (!a) { artRoot.style.display = 'none'; artId = ''; if (window.XVExcerpts) window.XVExcerpts.hide(); return; }
        articleHome(!!a.free);
        artRoot.style.display = 'block';
        // 👀 The post peeks up from the bottom edge as its scene starts (its top in view), and sinks again.
        if (a.peek) {
            if (window.XVExcerpts) window.XVExcerpts.hide();
            artSheet.style.display = '';
            var pw = 880, ph = (+a.w > 0 && +a.h > 0) ? pw * (+a.h) / (+a.w) : 600, show = Math.min(ph, 480);
            artSheet.style.left = ((1920 - pw) / 2) + 'px';
            artSheet.style.top = (1080 - show) + 'px';
            artSheet.style.width = pw + 'px';
            artSheet.style.height = ph + 'px';
            if (artId !== a.id) { artId = a.id; artImg.src = a.src || ''; }
            var pd = clamp(((+a.t1) - t) / 0.6, 0, 1);
            var pk = Math.min(easeOut((t - (+a.t0)) / 0.75), pd * pd * (3 - 2 * pd));
            artSheet.style.transformOrigin = '50% 0';
            artSheet.style.opacity = '1';
            artSheet.style.transform = 'translate3d(0,' + ((1 - pk) * (show + 60)).toFixed(1) + 'px,0) rotateZ(' + (-1.4 * (1 - pk)).toFixed(2) + 'deg)';
            artSheet.style.filter = 'drop-shadow(0 -12px 34px rgba(0,0,0,0.55))';
            artSvg.innerHTML = '';
            return;
        }
        // ✂️ Excerpt strips over the blurred page, or a post on black (excerpts.js), in place of the sheet.
        if (window.XVExcerpts) {
            if (a.style && !B) { artSheet.style.display = 'none'; artId = ''; window.XVExcerpts.place(a, t, artRoot); return; }
            artSheet.style.display = '';
            window.XVExcerpts.hide();
        }
        var bw = B ? B[2] : 1320, bh = B ? B[3] : 900, left = B ? B[0] : (1920 - bw) / 2, top = B ? B[1] : 90;
        artSheet.style.left = left + 'px';
        artSheet.style.top = top + 'px';
        artSheet.style.width = bw + 'px';
        artSheet.style.height = bh + 'px';
        if (artId !== a.id) {
            artId = a.id;
            artImg.src = a.src || '';
        }
        var u = easeOut((t - (+a.t0)) / 0.85);
        var x = (1 - u) * 280;
        var y = (1 - u) * 36;
        var ry = -16 + u * 12;
        var rz = -2.6 * (1 - u) - 0.35 * u;
        var sc = 0.9 + u * 0.1;
        var lines = a.lines || [];
        var active = null;
        for (var k = 0; k < lines.length; k++) if (t >= +lines[k].t) active = lines[k];
        var fit = containBox(+a.w, +a.h, bw, bh);
        if (active && u > 0.98) {
            var zx = fit.x + ((+active.x) + (+active.w) / 2) * fit.w;
            var zy = fit.y + ((+active.y) + (+active.h) / 2) * fit.h;
            artSheet.style.transformOrigin = zx.toFixed(1) + 'px ' + zy.toFixed(1) + 'px';
            sc *= 1 + 0.045 * easeOut((t - (+active.t)) / 0.55);
        } else {
            artSheet.style.transformOrigin = '50% 55%';
        }
        // In over its entrance; out softly at its end.
        artSheet.style.opacity = (Math.min(1, u * 1.35) * clamp(((+a.t1) - t) / 0.4, 0, 1)).toFixed(3);
        artSheet.style.transform = 'perspective(1500px) translate3d(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px,0) rotateY(' + ry.toFixed(2) + 'deg) rotateZ(' + rz.toFixed(2) + 'deg) scale(' + sc.toFixed(4) + ')';
        var shadow = 14 + (1 - u) * 18;
        artSheet.style.filter = 'drop-shadow(' + (8 + shadow * 0.3).toFixed(1) + 'px ' + shadow.toFixed(1) + 'px 22px rgba(0,0,0,' + (0.28 + 0.16 * u).toFixed(3) + '))';
        var color = a.accent || INK;
        var svg = '';
        if (active) {
            var hx = fit.x + (+active.x) * fit.w - 12;
            var hy = fit.y + (+active.y) * fit.h - 10;
            var hw = (+active.w) * fit.w + 24;
            var hh = (+active.h) * fit.h + 28;
            svg += '<defs><mask id="artHole" maskUnits="userSpaceOnUse" x="0" y="0" width="' + bw + '" height="' + bh + '">' +
                '<rect x="0" y="0" width="' + bw + '" height="' + bh + '" fill="#ffffff"/>' +
                '<rect x="' + hx.toFixed(1) + '" y="' + hy.toFixed(1) + '" width="' + Math.max(8, hw).toFixed(1) + '" height="' + Math.max(8, hh).toFixed(1) + '" rx="10" fill="#000000"/></mask></defs>';
            // (the page itself is dimmed around the line, not the empty room beside a narrow page in its spot)
            svg += '<rect x="' + fit.x.toFixed(1) + '" y="' + fit.y.toFixed(1) + '" width="' + fit.w.toFixed(1) + '" height="' + fit.h.toFixed(1)
                + '" fill="rgba(8,10,16,0.18)" mask="url(#artHole)"/>';
        }
        for (var n = 0; n < lines.length; n++) {
            var ln = lines[n];
            if (t < +ln.t) continue;
            var lx = fit.x + (+ln.x) * fit.w;
            var ly = fit.y + (+ln.y) * fit.h;
            var lw = (+ln.w) * fit.w;
            var lh = Math.max(8, (+ln.h) * fit.h);
            var seed = hash(String(ln.id || n));
            // A highlighter over the words (user, 2026-12-04: "less opaque as you can't see the letters
            // behind them", "slower"): a see-through band the height of the line, drawn across it.
            var swLine = Math.max(14, Math.min(72, lh * 0.94));
            var drop = -lh * 0.5;
            svg += '<path data-pen="1" data-soft="1" d="' + markerPath(lx + swLine * 0.3, ly, Math.max(4, lw - swLine * 0.6), lh, seed, drop) + '" data-p="'
                + clamp((t - (+ln.t)) / (+a.stroke || 1.15), 0, 1).toFixed(4) + '" data-sw="' + swLine.toFixed(1) + '"/>';
        }
        artSvg.setAttribute('viewBox', '0 0 ' + bw + ' ' + bh);
        artSvg.innerHTML = svg;
        var pens = artSvg.querySelectorAll('[data-pen]');
        for (var p = 0; p < pens.length; p++) {
            // An even hand: it starts and ends gently (not a flick), and the ink lets the letters through.
            var pp = +pens[p].getAttribute('data-p');
            strokePen(pens[p], pp * pp * (3 - 2 * pp), color, +pens[p].getAttribute('data-sw'), true);
            pens[p].setAttribute('stroke-opacity', '0.36');
            pens[p].setAttribute('stroke-linecap', 'butt');
            pens[p].style.mixBlendMode = 'multiply';
        }
    }
    function phraseRects(section, phrase) {
        var want = String(phrase || '').toLowerCase().replace(/[^a-z0-9']+/g, '');
        if (!want) return [];
        var walker = document.createTreeWalker(section, NodeFilter.SHOW_TEXT, null);
        var parts = [], node;
        while ((node = walker.nextNode())) {
            var raw = node.nodeValue || '';
            for (var i = 0; i < raw.length; i++) {
                var ch = raw.charAt(i).toLowerCase();
                if (!/[a-z0-9']/.test(ch)) continue;
                parts.push({ node: node, offset: i, ch: ch });
            }
        }
        var at = parts.map(function (p) { return p.ch; }).join('').indexOf(want);
        if (at < 0) return [];
        var start = parts[at], end = parts[at + want.length - 1];
        var range = document.createRange();
        try {
            range.setStart(start.node, start.offset);
            range.setEnd(end.node, end.offset + 1);
        } catch (err) { return []; }
        return range.getClientRects();
    }
    function placeEmphasis(t) {
        var svg = '';
        var sr = stage.getBoundingClientRect();
        var k = stageScale();
        for (var i = 0; i < EMPHASIS.length; i++) {
            var m = EMPHASIS[i];
            if (t < +m.t || t >= +m.t1) continue;
            var section = document.getElementById(m.slide);
            if (!section || !section.classList.contains('on') || section.classList.contains('has-article')) continue;
            var rects = phraseRects(section, m.phrase);
            var prog = clamp((t - (+m.t)) / 0.4, 0, 1);
            for (var r = 0; r < rects.length; r++) {
                var box = rects[r];
                if (box.width < 2 || box.height < 2) continue;
                var x = (box.left - sr.left) / k;
                var y = (box.top - sr.top) / k;
                var w = box.width / k;
                var h = box.height / k;
                var sw = Math.max(7, Math.min(18, h * 0.16));
                svg += '<path data-pen="1" d="' + markerPath(x, y, w, h, hash(m.phrase + r)) + '" data-p="' + prog.toFixed(4) + '" data-sw="' + sw.toFixed(1) + '"/>';
            }
        }
        empSvg.innerHTML = svg;
        var pens = empSvg.querySelectorAll('[data-pen]');
        var penInk = (BOARD && window.XVBoard && XVBoard.ink) ? XVBoard.ink : INK;
        for (var p = 0; p < pens.length; p++) strokePen(pens[p], +pens[p].getAttribute('data-p'), penInk, +pens[p].getAttribute('data-sw'));
    }

    function stageScale() { return MODE === 'preview' ? (stage.__k || 1) : 1; }

    // ---- layout checks: run on each slide fully built (just before it ends).
    function rectOf(e, k, sr) {
        var r = e.getBoundingClientRect();
        return { x: (r.left - sr.left) / k, y: (r.top - sr.top) / k, w: r.width / k, h: r.height / k };
    }
    // The element's own text, line by line, trimmed to the middle of each line
    // (roughly the glyphs), so padding and loose line boxes don't count as overlaps.
    function textRect(e, k, sr) {
        var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        Array.prototype.forEach.call(e.childNodes, function (n) {
            if (n.nodeType !== 3 || !n.nodeValue.trim()) return;
            var range = document.createRange();
            range.selectNodeContents(n);
            Array.prototype.forEach.call(range.getClientRects(), function (q) {
                if (q.width < 1 || q.height < 1) return;
                x0 = Math.min(x0, q.left); x1 = Math.max(x1, q.right);
                y0 = Math.min(y0, q.top + q.height * 0.2); y1 = Math.max(y1, q.bottom - q.height * 0.2);
            });
        });
        if (x0 === Infinity) return rectOf(e, k, sr);
        return { x: (x0 - sr.left) / k, y: (y0 - sr.top) / k, w: (x1 - x0) / k, h: (y1 - y0) / k };
    }
    function inter(a, b) {
        var w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        return w > 0 && h > 0 ? w * h : 0;
    }
    function label(e) { return (e.textContent || e.getAttribute('alt') || e.tagName).trim().replace(/\s+/g, ' ').slice(0, 40); }
    function visible(e) {
        for (var x = e; x && x.tagName !== 'SECTION'; x = x.parentElement) {
            var cs = getComputedStyle(x);
            if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity < 0.05) return false;
        }
        return true;
    }
    // Text, images and illustrations of slide s as they are on screen now.
    function boxesOf(s, k, sr) {
        var texts = [], imgs = [];
        s.el.querySelectorAll('*').forEach(function (e) {
            if (e.closest('.camera')) return;
            var tag = e.tagName.toLowerCase();
            if (tag === 'img' || tag === 'image') { if (visible(e)) imgs.push(e); return; }
            if (tag === 'style' || e.classList.contains('ring-fx')) return;
            var own = Array.prototype.some.call(e.childNodes, function (n) { return n.nodeType === 3 && n.nodeValue.trim(); });
            if (own && visible(e)) texts.push(e);
        });
        return texts.map(function (e) { return { e: e, r: textRect(e, k, sr), text: true }; })
            .concat(imgs.map(function (e) { return { e: e, r: rectOf(e, k, sr), text: false }; }));
    }
    // Crowding: text that almost touches other text (a stacked line with no
    // gap, two words run together on one line), and text that is tight
    // against, or runs out of, the card or pill it sits in.
    var GAP_STACK = 4, GAP_LINE = 3, CARD_PAD = 6;
    function alphaOf(c) {
        var m = (c || '').match(/rgba?\(([^)]+)\)/);
        if (!m) return 0;
        var p = m[1].split(',');
        return p[3] === undefined ? 1 : +p[3];
    }
    function cardOf(e, sec) {
        for (var x = e.parentElement; x && x !== sec; x = x.parentElement) {
            if (x instanceof SVGElement) continue;
            var cs = getComputedStyle(x);
            if (cs.display === 'inline' || cs.display === 'contents') continue;
            var edged = parseFloat(cs.borderTopWidth) > 0 && parseFloat(cs.borderBottomWidth) > 0
                && parseFloat(cs.borderLeftWidth) > 0 && parseFloat(cs.borderRightWidth) > 0;
            if (alphaOf(cs.backgroundColor) > 0.3 || edged) return x;
        }
        return null;
    }
    function spacingIssues(s, boxes, k, sr, issues) {
        var T = boxes.filter(function (b) { return b.text && b.r.w >= 2 && b.r.h >= 2; });
        for (var i = 0; i < T.length; i++) for (var j = i + 1; j < T.length; j++) {
            var A = T[i], B = T[j];
            if (A.e.contains(B.e) || B.e.contains(A.e) || label(A.e) === label(B.e)) continue;
            var area = inter(A.r, B.r), small = Math.min(A.r.w * A.r.h, B.r.w * B.r.h);
            if (small > 40 && area > 0.15 * small) continue;          // reported as an overlap
            var ox = Math.min(A.r.x + A.r.w, B.r.x + B.r.w) - Math.max(A.r.x, B.r.x);
            var oy = Math.min(A.r.y + A.r.h, B.r.y + B.r.h) - Math.max(A.r.y, B.r.y);
            // Stacked: they share columns and the lines touch, or overlap a little.
            var stacked = ox > 0.3 * Math.min(A.r.w, B.r.w) && oy > -GAP_STACK && oy < 0.5 * Math.min(A.r.h, B.r.h);
            // On one line: no space between them.
            var inline = !stacked && oy > 0.5 * Math.min(A.r.h, B.r.h) && ox > -GAP_LINE && ox < 0.5 * Math.min(A.r.w, B.r.w);
            if (inline) {        // punctuation that belongs to the word beside it ("down?", "feature,", "$200")
                var L = A.r.x <= B.r.x ? A : B, R = L === A ? B : A;
                if (/^[.,;:!?)\]}%…’”'"-]/.test(label(R.e)) || /[(\[{$£€‘“'"-]$/.test(label(L.e))) inline = false;
            }
            if (stacked || inline) issues.push('“' + label(A.e) + '” almost touches “' + label(B.e) + '”');
        }
        T.forEach(function (b) {
            var c = cardOf(b.e, s.el);
            if (!c) return;
            var cr = rectOf(c, k, sr), r = b.r;
            if (cr.w >= 1700 && cr.h >= 900) return;
            var room = Math.min(r.x - cr.x, r.y - cr.y, cr.x + cr.w - (r.x + r.w), cr.y + cr.h - (r.y + r.h));
            if (room < -2) issues.push('“' + label(b.e) + '” runs outside its box');
            else if (room < CARD_PAD) issues.push('“' + label(b.e) + '” is tight against the edge of its box');
        });
    }
    // Nothing may cover the presenter: text, logos or illustrations in its
    // area (for full frame, around the face; for a corner on a laptop or a
    // computer screen, the whole device), or an opaque block over it.
    function presenterIssues(s, layout, frame, boxes, k, sr, issues) {
        var L = LAYOUTS[layout];
        if (!L) return;
        var dev = layout === 'pip' && frame ? (HOST.frames || {})[frame] : null;
        if (dev) L = { x: dev.x, y: dev.y, w: dev.w, h: dev.h };
        var zone = layout === 'full' ? { x: (+HOST.focus || 0.5) * 1920 - 330, y: 40, w: 660, h: 760 } : L;
        boxes.forEach(function (b) {
            var r = b.r;
            if (r.w >= 2 && r.h >= 2 && inter(r, zone) > 0.2 * Math.min(r.w * r.h, zone.w * zone.h))
                issues.push('“' + label(b.e) + '” covers the presenter');
        });
        s.el.querySelectorAll('svg').forEach(function (e) {
            if (e.parentElement.closest('svg') || e.classList.contains('fill') || !visible(e)) return;
            var r = rectOf(e, k, sr);
            if (r.w >= 8 && r.h >= 8 && inter(r, zone) > 0.2 * Math.min(r.w * r.h, zone.w * zone.h))
                issues.push('an illustration covers the presenter');
        });
        s.el.querySelectorAll('div, svg, img, section > *').forEach(function (e) {
            if (!visible(e)) return;
            var cs = getComputedStyle(e), bg = cs.backgroundColor || '';
            var m = bg.match(/rgba?\(([^)]+)\)/), alpha = m ? (m[1].split(',')[3] === undefined ? 1 : +m[1].split(',')[3]) : 0;
            var solid = alpha > 0.5 || e.classList.contains('scene') || (e.tagName.toLowerCase() === 'svg' && e.classList.contains('fill'));
            if (!solid) return;
            var r = rectOf(e, k, sr);
            if (inter(r, L) > 0.3 * L.w * L.h) issues.push('a ' + (e.classList.contains('scene') ? 'scene' : 'background') + ' covers the presenter');
        });
    }
    // The check visits every slide. In a 3D look each visit drew the whole 3D world, and the page stood
    // still for seconds after every change that reloads the preview: press Play then and the picture
    // froze until the check was done (user, 2026-12-04, after trimming a clip: "it gets updated but
    // freezes for a few seconds before continuing on"). Now no picture is drawn while it measures, and a
    // slide whose own content is not on screen (it plays as a 3D scene, or on the movie screen) is not
    // visited: there is nothing of it to overlap.
    var CHECKING = false;
    function check() {
        var out = [];
        if (window.XVBoard) XVBoard.hold = true;      // a 3D look measures its slides flat
        var k = stageScale();
        CHECKING = true;
        try { checkSlides(out, k); } finally { CHECKING = false; }
        if (window.XVBoard) XVBoard.hold = false;
        return out;
    }
    function checkSlides(out, k) {
        slides.forEach(function (s) {
            if (SCENE3D[s.el.id] || CINEMA[s.el.id]) return;
            var tt = Math.max(s.t0 + 0.45, s.t1 - 0.05);
            seek(tt);
            var sr = stage.getBoundingClientRect();
            var issues = [];
            var boxes = boxesOf(s, k, sr);
            boxes.forEach(function (b) {
                var r = b.r;
                if (r.w < 2 || r.h < 2) return;
                if (r.x < -2 || r.y < -2 || r.x + r.w > 1922 || r.y + r.h > 1082)
                    issues.push('“' + label(b.e) + '” runs off the frame');
                else if (s.hud && b.text && ((r.y < 96 && (r.x < 720 || r.x + r.w > 1300)) || r.y + r.h > 1066))
                    issues.push('“' + label(b.e) + '” sits under the HUD');
            });
            if (s.host) presenterIssues(s, s.host, s.frame, boxes, k, sr, issues);
            // A clip on a computer or laptop covers that corner of the slide.
            var cc = CLIP_BY_SLIDE[s.el.id], cd = deviceOf(cc);
            if (cd) {
                var dz = { x: cd.x, y: cd.y, w: cd.w, h: cd.h };
                boxes.forEach(function (b) {
                    var r = b.r;
                    if (r.w >= 2 && r.h >= 2 && inter(r, dz) > 0.2 * Math.min(r.w * r.h, dz.w * dz.h))
                        issues.push('“' + label(b.e) + '” is under the clip’s ' + (cc.place === 'laptop' ? 'laptop' : 'computer screen')
                            + ' (keep x ' + dz.x + '–' + (dz.x + dz.w) + ', y ' + dz.y + '–' + (dz.y + dz.h) + ' clear)');
                });
            }
            for (var a = 0; a < boxes.length; a++) for (var b = a + 1; b < boxes.length; b++) {
                var A = boxes[a], B = boxes[b];
                if (!A.text && !B.text) continue;
                if (A.e.contains(B.e) || B.e.contains(A.e)) continue;
                var area = inter(A.r, B.r), small = Math.min(A.r.w * A.r.h, B.r.w * B.r.h);
                // The same words drawn again in the same place is a highlight
                // (a lit copy over a dim one), not two things colliding.
                if (A.text && B.text && label(A.e) === label(B.e) && area > 0.8 * Math.max(A.r.w * A.r.h, B.r.w * B.r.h)) continue;
                if (small > 40 && area > 0.15 * small)
                    issues.push('“' + label(A.e) + '” overlaps “' + label(B.e) + '”');
            }
            spacingIssues(s, boxes, k, sr, issues);
            // The user's presenter sections on this slide, checked halfway through each overlap.
            SECS.forEach(function (x) {
                var a0 = Math.max(s.t0 + 0.45, x.t0), a1 = Math.min(s.t1, x.t1);
                if (a1 - a0 < 0.2) return;
                seek((a0 + a1) / 2);
                presenterIssues(s, x.layout, x.frame, boxesOf(s, k, sr), k, sr, issues);
            });
            if (issues.length) out.push({ id: s.el.id, issues: issues.filter(function (v, i, arr) { return arr.indexOf(v) === i; }).slice(0, 8) });
        });
    }

    // ---- fit the stage to the window in preview mode
    function fit() {
        if (MODE !== 'preview') return;
        var k = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
        stage.__k = k;
        stage.style.transform = 'translate(' + ((window.innerWidth - 1920 * k) / 2).toFixed(1) + 'px,' + ((window.innerHeight - 1080 * k) / 2).toFixed(1) + 'px) scale(' + k + ')';
    }

    // 🎦 A slide whose part is on the movie screen shows the theatre, not its own content.
    slides.forEach(function (s) { if (CINEMA[s.el.id]) s.el.style.visibility = 'hidden'; });
    window.__seek = seek;
    // A 3D model's picture can finish loading after the frame was drawn (a paused preview showed
    // plain pale boxes, 2026-12-03): the 3D scene asks for the same frame once more.
    var repaintAt = 0;
    window.__xvRepaint = function () {
        if (MODE !== 'preview' || repaintAt) return;
        repaintAt = requestAnimationFrame(function () { repaintAt = 0; try { seek(lastSeek); } catch (e) {} });
    };
    // Click sounds (user, 2026-11-28): a crisp click as a checkmark pops in and a
    // soft tick as each item of a list comes in. [{t, kind: "check" | "item"}] in
    // the video's time; the render mixes them in (explainer_video.sfx_track) and the
    // preview's dialog plays them. A slide shown as a 3D scene has no flat items.
    var SFX_CHECK_RE = /(^|[\s_-])(ck|check|checks|checkmark|checked|tick|done)([\s_-]|$)/i;
    function sfxIsCheck(e) {
        var txt = (e.textContent || '').trim();
        if (/^[✓✔☑✅]$/.test(txt)) return true;
        if (txt.length > 2) return false;          // a row with words in it is a list item, not the tick
        var svg = /^svg$/i.test(e.tagName) ? e
            : (e.children.length === 1 && /^svg$/i.test(e.firstElementChild.tagName) ? e.firstElementChild : null);
        var cls = (e.getAttribute('class') || '') + ' ' + (svg ? svg.getAttribute('class') || '' : '');
        if (SFX_CHECK_RE.test(cls)) return true;
        if (!svg) return false;
        if (svg.querySelector('use[href*="check"]')) return true;
        // A small, squarish drawing whose stroke goes down a little, then up further: a tick.
        var w = +svg.getAttribute('width') || svg.getBoundingClientRect().width, h = +svg.getAttribute('height') || svg.getBoundingClientRect().height;
        if (!(w > 0 && h > 0 && w <= 160 && h <= 160 && w / h > 0.7 && w / h < 1.4)) return false;
        var paths = svg.querySelectorAll('path, polyline');
        for (var i = 0; i < paths.length && paths.length <= 2; i++) {
            var d = paths[i].getAttribute('d') || paths[i].getAttribute('points') || '';
            var n = (d.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
            if (n.length !== 6 || !(n[0] < n[2] && n[2] < n[4] && n[3] > n[1] && n[3] > n[5])) continue;
            var a = Math.hypot(n[2] - n[0], n[3] - n[1]), b = Math.hypot(n[4] - n[2], n[5] - n[3]);
            if (a < b) return true;
        }
        return false;
    }
    function sfxIsListItem(e) {
        if (e.dataset && e.dataset.sfxList) return true;
        if (e.tagName === 'LI') return true;
        var par = e.parentElement;
        return !!par && /(^|\s)(list|items|checklist|steps|bullets)(\s|$)/i.test(par.getAttribute('class') || '');
    }
    // A sound for each kind of content (user, 2026-12-10: "other sounds for slides other than the default
    // pong sound eg sub lists ... not random just different sounds for different slide content types").
    // What the thing IS picks the sound, so the same content sounds the same in every video:
    //   check  a checkmark                         item  a row of a list
    //   sub    a row under a row (a sub list)      step  a numbered row
    //   part   a piece of a drawing, in a run      bar   a bar of a chart growing
    //   stat   a big figure landing                chip  a label or a badge popping in
    //   quote  a quoted line                       (card: a swish, only where data-sfx names it)
    // data-sfx="<kind>" on an element names its sound; data-sfx="none" keeps it quiet.
    var SFX_NAMED = { click: 1, check: 1, item: 1, sub: 1, step: 1, part: 1, bar: 1, stat: 1, chip: 1, card: 1, quote: 1 };
    var SFX_SUB_RE = /(^|\s)(sub|subs|sublist|sub-list|subitem|sub-item|child|nested|detail)(\s|$)/i;
    var SFX_NUM_RE = /(^|\s)(nb|no|idx|index|step-n|stepnum|step-num|number|numeral|order)(\s|$)/i;
    function sfxCls(e) { return (e && e.getAttribute && e.getAttribute('class')) || ''; }
    function sfxIsStep(e) {
        if (e.tagName === 'LI' && e.parentElement && e.parentElement.tagName === 'OL') return true;
        var par = e.parentElement;
        if (par && /(^|\s)steps(\s|$)/i.test(sfxCls(par))) return true;
        var k = e.firstElementChild;                         // a number badge leads the row: (1) Forecast
        if (k && !/^svg$/i.test(k.tagName)) {
            var txt = (k.textContent || '').trim();
            if (/^\d{1,2}[.)]?$/.test(txt) && (SFX_NUM_RE.test(sfxCls(k)) || k !== e.lastElementChild)) return true;
        }
        return /^\s*\d{1,2}[.)]\s+\S/.test(e.textContent || '');
    }
    function sfxIsSub(e, sec) {
        if (SFX_SUB_RE.test(sfxCls(e))) return true;
        var listy = sfxIsListItem(e) || sfxIsStep(e);
        for (var p = e.parentElement; p && p !== sec; p = p.parentElement) {
            if (SFX_SUB_RE.test(sfxCls(p))) return true;
            // a row inside a row: a list in a list item, a run of rows inside a row of a run
            if (listy && (p.tagName === 'LI' || (p.dataset && p.dataset.sfxList))) return true;
        }
        return false;
    }
    function sfxKindOf(it, s) {
        var e = it.e, named = (e.dataset && e.dataset.sfx) || '';
        if (named === 'none' || named === 'off') return '';
        if (SFX_NAMED[named]) return named;
        if (sfxIsCheck(e)) return 'check';
        var cls = sfxCls(e), anim = ' ' + ((e.dataset && e.dataset.anim) || '') + ' ', main = it.main || '';
        var svgPart = !!e.ownerSVGElement;                   // a piece inside a drawing (not the <svg> itself)
        var list = sfxIsListItem(e), step = !svgPart && sfxIsStep(e);
        if ((list || step) && sfxIsSub(e, s.el)) return 'sub';
        if (step) return 'step';
        if (/(^|\s)bar(\s|$)/i.test(cls) || main === 'wipe-up') return 'bar';
        if (list) return svgPart ? 'part' : 'item';
        if (svgPart) return '';                              // one piece of a drawing on its own: quiet
        if (main === 'stamp' || main === 'count' || / (stamp|count) /.test(anim) ||
            /(^|\s)(stat|huge|big)(\s|$)/i.test(cls)) return 'stat';
        if (e.tagName === 'BLOCKQUOTE' || /(^|\s)quote(\s|$)/i.test(cls)) return 'quote';
        if (/(^|\s)(chip|badge|sc-pill|pill|tag)(\s|$)/i.test(cls) && /^(pop|stamp|wipe)$/.test(main)) return 'chip';
        // (a card sliding in has no sound of its own: it is a move, not a point. data-sfx="card" still names one.)
        return '';
    }
    // When two fall within 80 ms one plays: the one that says most (a check, then a figure, then a row).
    var SFX_RANK = { check: 9, click: 9, stat: 8, step: 7, item: 6, sub: 5, bar: 4, quote: 4, chip: 3, card: 2, part: 1 };
    window.__xvSfxKindOf = sfxKindOf;
    // Few sounds on a slide (user, 2026-12-11: "when sounds are on for a slide there are too many things being
    // added as sounds and there should be different sounds per object type per slide"): at most SFX_PER_SLIDE,
    // SFX_GAP seconds apart, a run of drawing pieces sounds twice at most, and each kind of thing on the slide is
    // heard before any kind is heard again (so a list, a figure and a label each keep their own sound).
    var SFX_PER_SLIDE = 5, SFX_GAP = 0.4, SFX_PARTS = 2;
    function sfxThin(list) {
        list = list.slice().sort(function (a, b) { return a.t - b.t; });
        var spaced = [], parts = 0;
        list.forEach(function (x) {
            var last = spaced[spaced.length - 1];
            if (last && x.t - last.t < SFX_GAP) {
                if ((SFX_RANK[x.kind] || 0) > (SFX_RANK[last.kind] || 0)) last.kind = x.kind;
                return;
            }
            spaced.push({ t: x.t, kind: x.kind });
        });
        spaced = spaced.filter(function (x) { return x.kind !== 'part' || ++parts <= SFX_PARTS; });
        if (spaced.length <= SFX_PER_SLIDE) return spaced;
        // Too many still: the first of each kind (the kinds that say most first), then the earliest of the rest.
        var keep = [], firsts = {}, rest = [];
        spaced.forEach(function (x) { if (!firsts[x.kind]) { firsts[x.kind] = x; } else rest.push(x); });
        Object.keys(firsts).sort(function (a, b) { return (SFX_RANK[b] || 0) - (SFX_RANK[a] || 0); })
            .forEach(function (k) { if (keep.length < SFX_PER_SLIDE) keep.push(firsts[k]); });
        rest.forEach(function (x) { if (keep.length < SFX_PER_SLIDE) keep.push(x); });
        return keep.sort(function (a, b) { return a.t - b.t; });
    }
    window.__xvSfxThin = sfxThin;
    window.__xvSfx = function () {
        var in3d = {}, out = [], keys = [];
        (((CFG.film || {}).scenes) || []).forEach(function (sc) { in3d[sc.id] = 1; });
        // (a slide whose simulated demo plays is hidden: its own things make no sound, the demo's clicks and keys do)
        (CFG.sims || []).forEach(function (d) { in3d[d.id] = 1; });
        // (nor a slide whose free 3D scene plays: its counts and cards are not seen)
        (CFG.free || []).forEach(function (f) { if (f && f.id) (f.slides || [f.id]).forEach(function (id) { in3d[id] = 1; }); });
        slides.forEach(function (s) {
            if (in3d[s.el.id]) return;
            try { prep(s); } catch (e) { return; }
            var showing = s.t0 + (s.fx && s.fx !== 'cut' && s.fx !== 'none' && s.fxDur > 0 ? s.fxDur : 0);
            var mine = [];
            s.items.forEach(function (it) {
                if (!(it.t >= s.t0 - 0.05 && it.t < s.t1)) return;
                if (it.main === 'type' && it.typing) {
                    // The whole stretch (a typing recording plays across it, when the channel
                    // has one) and a keystroke for every letter (a space bar for spaces).
                    keys.push({ t: +it.t.toFixed(3), kind: 'typing', dur: +Math.max(0.05, Math.min(it.dur, s.t1 - it.t)).toFixed(3) });
                    var full = it.typing.nodes.map(function (x) { return x.full; }).join('');
                    for (var i = 0; i < full.length; i++) {
                        var kt = it.t + (i + 0.5) / Math.max(1, full.length) * it.dur;
                        if (kt >= s.t1) break;
                        var ch = full.charAt(i);
                        if (ch === '\n' || ch === '\r' || ch === '\t') continue;
                        keys.push({ t: +kt.toFixed(3), kind: ch === ' ' ? 'space' : 'key' + (1 + Math.floor(hash(it.ph + ':' + i) * 3)) });
                    }
                    return;
                }
                // (a thing that says it is clicked, data-sfx="click": a recorded mouse click, the button going
                // down and coming up; a checkmark keeps its crisp made click)
                // Nothing sounds while the slide is still coming in (user, 2026-12-10: "I don't want sounds on
                // transitions just points and special effects once the slides are showing"): a thing that
                // arrives with the slide, under its entrance effect, is part of the transition.
                if (it.t < showing - 0.02) return;
                var kind = sfxKindOf(it, s);
                if (kind) mine.push({ t: +it.t.toFixed(3), kind: kind });
            });
            sfxThin(mine).forEach(function (x) { out.push(x); });
        });
        // A 3D scene's corner graphics tick and click too (scene3d.js __s3dSfx): a count as it runs and lands,
        // bars as they grow, dates as they come on (user, 2026-12-04).
        try { (window.__s3dSfx ? window.__s3dSfx() : []).forEach(function (x) { out.push(x); }); } catch (e) {}
        out.sort(function (a, b) { return a.t - b.t; });
        // Two within 80 ms are one sound (a check wins). Keystrokes are their own.
        var merged = [];
        out.forEach(function (x) {
            var last = merged[merged.length - 1];
            if (last && x.t - last.t < 0.08) { if ((SFX_RANK[x.kind] || 0) > (SFX_RANK[last.kind] || 0)) last.kind = x.kind; return; }
            merged.push(x);
        });
        // Slides with their click sounds turned off (CFG.sfx_off, 2026-12-09): none of their moments are listed.
        var quiet = CFG.sfx_off || [];
        try { (window.XVApp ? XVApp.sfx() : []).forEach(function (x) { (/^(key\d|space|typing)$/.test(x.kind) ? keys : merged).push(x); }); } catch (e) {}
        // 🔉 Transition sounds (an option, 2026-12-18; CFG.fx_sfx = {style: sound kind}): one sound as each
        // stylized transition starts. They are not a slide's click sounds, so a slide set quiet keeps them.
        var fxs = [];
        if (CFG.fx_sfx) slides.forEach(function (s) {
            var k = s.fx && s.fxDur > 0 && (s.i > 0 || s.fx === 'slam') ? CFG.fx_sfx[s.fx] : '';
            if (k) fxs.push({ t: +s.t0.toFixed(3), kind: k });
        });
        return merged.concat(keys).filter(function (x) {
            return !quiet.some(function (q) { return x.t >= q.t0 - 0.06 && x.t < q.t1; });
        }).concat(fxs).sort(function (a, b) { return a.t - b.t; });
    };
    window.__check = check;
    // One-colour logos and icons (user 2026-12-01: "color the icons black if using a white
    // background and white on dark background"). A logo was made off-white for the dark
    // deck; on a light card, a board look or a 3D look's paper it would vanish. Each
    // one-colour logo is inked once, from what is behind it: black on light, near-white
    // on dark. Brand colours and two-tone marks (text in a disc) are left as they are.
    function rgbOf(c) {
        var m = String(c || '').match(/^#?([0-9a-f]{6})$/i);
        if (m) return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4), 16), 1];
        m = String(c || '').match(/rgba?\(([^)]+)\)/);
        if (!m) return null;
        var v = m[1].split(',').map(parseFloat);
        return [v[0], v[1], v[2], v.length > 3 ? v[3] : 1];
    }
    function lumOf(rgb) { return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255; }
    function lumBehind(el) {
        for (var e = el.parentElement; e && e !== document.body; e = e.parentElement) {
            var c = rgbOf(getComputedStyle(e).backgroundColor);
            if (c && c[3] >= 0.5) return lumOf(c);
        }
        return lumOf(rgbOf(CFG.surface) || [9, 12, 18, 1]);
    }
    // 'mono' (one ink, not counting its soft edges), or '' (colours, or two tones).
    function monoTone(img) {
        var c = document.createElement('canvas'), W = 64, H = 64;
        c.width = W; c.height = H;
        var g = c.getContext('2d');
        try {
            g.drawImage(img, 0, 0, W, H);
            var d = g.getImageData(0, 0, W, H).data;
        } catch (e) { return ''; }
        var n = 0, sat = 0, light = 0, dark = 0;
        for (var i = 0; i < d.length; i += 4) {
            if (d[i + 3] < 128) continue;
            n++;
            var mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]);
            sat += (mx - mn) / 255;
            var l = (0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]) / 255;
            if (l > 0.7) light++; else if (l < 0.3) dark++;
        }
        if (n < 12 || sat / n > 0.12) return '';
        return (light / n > 0.85 || dark / n > 0.85) ? 'mono' : '';
    }
    window.__xvMonoTone = monoTone;
    function inkLogos() {
        var jobs = [];
        Array.prototype.forEach.call(document.querySelectorAll('img.logo, img[data-logo]'), function (img) {
            if (img.hasAttribute('data-logo-missing') || !img.complete || !(img.naturalWidth > 0)) return;
            if (monoTone(img) !== 'mono') return;
            var light = lumBehind(img) > 0.55;
            var k = Math.max(1, 600 / Math.max(img.naturalWidth, img.naturalHeight));
            var c = document.createElement('canvas');
            c.width = Math.round(img.naturalWidth * k);
            c.height = Math.round(img.naturalHeight * k);
            var g = c.getContext('2d');
            g.drawImage(img, 0, 0, c.width, c.height);
            g.globalCompositeOperation = 'source-in';
            g.fillStyle = light ? '#111418' : '#f2f4f8';
            g.fillRect(0, 0, c.width, c.height);
            img.style.filter = '';              // the inked picture replaces a white-SVG filter
            img.setAttribute('data-ink', light ? 'dark' : 'light');
            img.src = c.toDataURL('image/png');
            if (img.decode) jobs.push(img.decode().catch(function () {}));
        });
        return Promise.all(jobs);
    }
    // ---- Stacked boxes do not lie on each other (user, 2026-12-23, of a number card sitting on the last line of
    // the chart card above it: "the graphic with the numbers is overlapping it"). A slide places its boxes at fixed
    // tops, written for the plain look's type sizes; a board surface sets larger type, a box grows, and the box
    // under it, still at its written top, covers its last lines. Once the fonts are in: in each column, a box that
    // starts in the lower part of the box above it and overlaps it moves down to clear it; when that pushes the
    // column out of the frame, the column moves up as far as its top margin allows. A box that sits ON another by
    // design (a stamp, a badge on a corner) starts higher up in it or is narrow, and is left alone.
    var STACK_GAP = 18, STACK_FLOOR = 1044, STACK_TOP = 56;
    // A box that holds a picture or a clip keeps its size and its place: the clip is laid over the box the slide
    // gave it, and a box that grew or moved showed its own inside round the clip (user, 2026-12-23, of a footage
    // cut-out: "the video window does not fit correctly in this tilted frame you can see the video edges").
    function stackFixed(bx) {
        var c = bx.classList;
        return c.contains('footage') || c.contains('photo') || c.contains('logo-tile') || c.contains('skeleton') || c.contains('photo-spot')
            || c.contains('quote-split') || bx.hasAttribute('data-broll') || bx.hasAttribute('data-host') || !!bx.querySelector('video, .photo-spot, [data-broll]');
    }
    // 🖼️ A post with a picture in it shows more of itself when its slide has the room (user, 2026-12-23, of a post
    // card that showed the top of a chart: "there is more room for more of the post image ... it would be nice to
    // see it fully without overlapping any graphic"). The card (explainer_postshots: data-full = the post's whole
    // height at 760 wide) grows downward: first into the empty room under it, then the parts under it move down as
    // far as the slide's lower margin allows. It never covers a part, and a part beside it is not touched.
    var POST_FLOOR = 1030, POST_GAP = 22, POST_TOP = 80;
    function growPost(el) {
        var cards = el.querySelectorAll(':scope > .skeleton.xpost.shot[data-full]:not(.cut)');
        for (var c = 0; c < cards.length; c++) {
            var card = cards[c], full = +card.getAttribute('data-full') || 0;
            if (!full || !/px$/.test(card.style.top || '') || card.style.height) continue;
            var W = card.offsetWidth, cur = card.offsetHeight, top = card.offsetTop, left = card.offsetLeft;
            var want = full * W / 760 - cur;
            if (!(W > 200 && cur > 80) || want < 24) continue;
            var below = [], fixed = false, first = 1e9, low = 0, above = POST_TOP - POST_GAP, all = [], highest = 1e9;
            var er = el.getBoundingClientRect(), sc = er.width > 0 ? el.offsetWidth / er.width : 1;
            for (var i = 0; i < el.children.length; i++) {
                var k = el.children[i], bx;
                if (k === card || getComputedStyle(k).position !== 'absolute') continue;
                if (k.offsetWidth != null) bx = [k.offsetLeft, k.offsetTop, k.offsetWidth, k.offsetHeight];
                else { var r = k.getBoundingClientRect(); bx = [(r.left - er.left) * sc, (r.top - er.top) * sc, r.width * sc, r.height * sc]; }   // (an svg has no offsets)
                if (!(bx[2] >= 8 && bx[3] >= 8)) continue;
                if (bx[2] >= 1500 && bx[3] >= 840) continue;                                  // (a layer over the whole slide)
                all.push(k); highest = Math.min(highest, bx[1]);
                if (!/px$/.test(k.style.top || '')) highest = -1;                              // (a part that cannot be moved: the slide stays where it is)
                if (Math.min(left + W, bx[0] + bx[2]) - Math.max(left, bx[0]) < 20) continue; // beside it
                if (bx[1] + bx[3] <= top + 12) { above = Math.max(above, bx[1] + bx[3]); continue; }   // above it
                if (bx[1] < top + cur * 0.6) continue;                                        // on it by design (a part that starts in its lower end is under it: written for a shorter card)
                below.push(k);
                if (!/px$/.test(k.style.top || '')) fixed = true;
                first = Math.min(first, bx[1]); low = Math.max(low, bx[1] + bx[3]);
            }
            var gap = below.length ? Math.max(0, first - (top + cur) - POST_GAP) : Math.max(0, POST_FLOOR - (top + cur));
            var room = below.length && !fixed ? Math.max(0, POST_FLOOR - low) : 0;
            // The room over it counts too (user, 2026-12-23, of a card that grew only downward: "this slide has the
            // post and text group too low with too much space at the top"). When nothing on the slide stands higher
            // than the card, the WHOLE slide moves up with it (the label beside it stays level with it); when
            // something stands over it, only the card rises, as far as that part.
            // (the whole slide moves up whenever every part of it can be moved, also with a label over the card: user,
            // same day, of a card under its label: "it happened on this scene as well")
            if (highest > top) highest = top;
            var whole = highest >= 0, lo = whole ? POST_TOP : above + POST_GAP;
            var upRoom = Math.max(0, (whole ? highest : top) - lo);
            var grow = Math.floor(Math.min(want, gap + room + upRoom));
            if (!(grow >= 24)) continue;                     // (also when a number could not be worked out)
            var down = Math.min(grow, gap + room), up = grow - down, shift = Math.max(0, down - gap);
            // Not bottom-heavy: with room left over it, the card sits in the middle of its free stretch.
            var hi = top + cur + down + (below.length ? 0 : Math.max(0, POST_FLOOR - (top + cur + down)));
            var mid = lo + (whole ? top - highest : 0) + Math.max(0, (hi - (lo + (whole ? top - highest : 0)) - (cur + grow)) / 2);
            up = Math.min(upRoom, Math.max(up, top - mid));
            if (whole) shift = Math.max(0, grow - gap);      // (the parts under it rise with the slide: all of its new height pushes them)
            if (shift > 0) below.forEach(function (k) { k.style.top = Math.round(parseFloat(k.style.top) + shift) + 'px'; });
            if (up > 0.5) {
                if (whole) all.forEach(function (k) { k.style.top = Math.round(parseFloat(k.style.top) - up) + 'px'; });
                card.style.top = Math.round(top - up) + 'px';
            }
            card.style.aspectRatio = 'auto';
            card.style.height = (cur + grow) + 'px';
        }
    }
    function unstack(s) {
        var el = s && s.el;
        if (!el || el.getAttribute('data-kind') === 'scene') return;
        var was = el.classList.contains('on'), vis = el.style.visibility;
        if (!was) { el.style.visibility = 'hidden'; el.classList.add('on'); }
        try { growPost(el); } catch (e) { /* the card shows the post's head */ }
        try {
            // A box with a fixed height whose content does not fit (user, 2026-12-23, of a bar's labels lying on the
            // bar: "the text overlap with the graphics got worse"): its rows were squeezed, a row with its own height
            // (the bar) gave way, and the row under it slid up onto it. The rows keep their heights and the box grows
            // to hold them.
            var grown = {};
            for (var gi = 0; gi < el.children.length; gi++) {
                var bx = el.children[gi];
                if (!/px/.test(bx.style.height || '') || !bx.children.length || bx.tagName.toLowerCase() === 'svg') continue;
                if (stackFixed(bx)) continue;
                var cs = getComputedStyle(bx);
                if (cs.display.indexOf('flex') >= 0 && cs.flexDirection.indexOf('column') === 0) {
                    for (var ci = 0; ci < bx.children.length; ci++) bx.children[ci].style.flexShrink = '0';
                }
                if (bx.scrollHeight > bx.clientHeight + 3) {
                    bx.style.height = Math.ceil(bx.scrollHeight + (bx.offsetHeight - bx.clientHeight) + 6) + 'px';
                    grown[gi] = true;
                }
            }
            var kids = [];
            for (var i = 0; i < el.children.length; i++) {
                var k = el.children[i], st = k.style;
                if (getComputedStyle(k).position !== 'absolute' || !/px$/.test(st.top || '') || (st.height && !grown[i]) || st.bottom || k.tagName === 'svg' || k.tagName === 'SVG') continue;
                if (stackFixed(k)) continue;
                if (k.offsetWidth < 240 || k.offsetHeight < 40) continue;
                kids.push({ k: k, top: k.offsetTop, h: k.offsetHeight, l: k.offsetLeft, w: k.offsetWidth, moved: 0 });
            }
            kids.sort(function (a, b) { return a.top - b.top; });
            var touched = [];
            for (var b = 1; b < kids.length; b++) {
                var B = kids[b], need = 0;
                for (var a = 0; a < b; a++) {
                    var A = kids[a], over = Math.min(A.l + A.w, B.l + B.w) - Math.max(A.l, B.l);
                    if (over < 0.5 * Math.min(A.w, B.w)) continue;                     // not the same column
                    var bottom = A.top + A.h;
                    if (B.top >= bottom + STACK_GAP - 0.5 || B.top < A.top + 0.55 * A.h) continue;
                    if (B.top < bottom + STACK_GAP - 8) need = Math.max(need, bottom + STACK_GAP - B.top);
                }
                if (need > 0) { B.top += need; B.moved += need; touched.push(B); }
            }
            if (touched.length) {
                var low = 0, first = 1e9;
                kids.forEach(function (q) { low = Math.max(low, q.top + q.h); first = Math.min(first, q.top); });
                var up = Math.max(0, Math.min(low - STACK_FLOOR, first - STACK_TOP));
                kids.forEach(function (q) {
                    if (up > 0) { q.top -= up; q.moved -= up; }
                    if (Math.abs(q.moved) > 0.5) q.k.style.top = Math.round(q.top) + 'px';
                });
            }
        } catch (e) { /* the slide stays as written */ }
        if (!was) { el.classList.remove('on'); el.style.visibility = vis; }
    }
    window.__ready = (document.fonts ? document.fonts.ready : Promise.resolve()).then(function () {
        var pending = Array.prototype.map.call(document.images, function (img) {
            return img.decode ? img.decode().catch(function () {}) : null;
        });
        ARTICLES.forEach(function (a) {
            if (!a.src) return;
            var img = new Image();
            img.src = a.src;
            pending.push(img.decode ? img.decode().catch(function () {}) : null);
        });
        return Promise.all(pending);
    }).then(inkLogos).then(function () { slides.forEach(unstack); slides.forEach(prep); seek(0); return true; });

    if (MODE === 'preview') {
        fit();
        window.addEventListener('resize', function () { fit(); seek(lastT); });
        var lastT = 0;
        var PLAY_RATE_SET = 0;
        function rateVideos() {
            if (PLAY_RATE === PLAY_RATE_SET && PLAY_RATE === 1) return;
            PLAY_RATE_SET = PLAY_RATE;
            var vs = document.getElementsByTagName('video');
            for (var i = 0; i < vs.length; i++) {
                if (vs[i]._xvOwnRate) continue;                     // (a cartoon shot's clip: its own speed times this one, where it is set)
                if (Math.abs(vs[i].playbackRate - PLAY_RATE) > 0.001) { try { vs[i].defaultPlaybackRate = PLAY_RATE; vs[i].playbackRate = PLAY_RATE; } catch (e) {} }
            }
        }
        window.addEventListener('message', function (ev) {
            var d = ev.data || {};
            if (d.xv === 'mute') {
                userMuted = !!d.on;
                if (clipVid && userMuted) clipVid.muted = true;   // the next seek sets it back when unmuted
            }
            else if (d.xv === 'seek') {
                // Pause holds the frame it stopped on (user, 2026-12-18: "when I pause it it just puts that one scene
                // on loop"); going to another place while paused (a click on a scene) loops that shot's clip.
                var nt = +d.t || 0;
                if (!d.playing) { if (toonPlay) toonHold = true; else if (Math.abs(nt - lastT) > 0.12) toonHold = false; }
                // (play pressed, or the clock went to another place: a cartoon clip is put in step once, see toonShots)
                toonJump = !!d.playing !== toonPlay || nt < lastT - 0.05 || nt > lastT + 0.5;
                lastT = nt;
                bookPlaying = !!d.playing;
                toonPlay = !!d.playing;
                if (d.muted !== undefined) userMuted = !!d.muted;
                // ⏩ The preview at 1.25, 1.5 or 2 times its speed (user, 2026-12-23): the page is drawn from the time it
                // is given, so only what plays by itself needs the speed: every video on the page.
                if (d.rate) { PLAY_RATE = Math.max(0.5, Math.min(4, +d.rate || 1)); rateVideos(); }
                seek(lastT);
                toonJump = false;
                syncHost(lastT, !!d.playing);
                placeBehind(lastT, !!d.playing);
                syncBroll(lastT, !!d.playing);
                var shown = placeClip(lastT, !!d.playing);
                rateVideos();                                       // (a video that began on this seek gets the speed too)
                parent.postMessage({ xv: 'narration', mute: !!(shown && shown.audio === 'clip') }, '*');
                if (!d.playing) warmLater();
            }
            else if (d.xv === 'clipzoom') {
                // 🔍 A clip's zoom (and focus) from the dialog's slider: every place this clip plays takes it.
                var hit = 0, stale = false;
                for (var ci = 0; ci < CLIPS.length; ci++) {
                    if ((CLIPS[ci].cid || CLIPS[ci].id) !== d.id) continue;
                    hit++;
                    if (!setClipZoom(CLIPS[ci], +d.zoom, d.focus)) stale = true;
                }
                if (hit && clipMask) placeClip(lastT, bookPlaying);
                if (stale) parent.postMessage({ xv: 'clipzoom-stale', id: d.id }, '*');
            }
            else if (d.xv === 'check') {
                var issues = check();
                seek(lastT);
                parent.postMessage({ xv: 'checks', issues: issues }, '*');
                warmLater();
            }
        });
        // While the preview is paused the 3D scenes are drawn once each, off screen, one per short wait
        // (scene3d.js __s3dWarm), so a scene's first frame does not stop the picture when it plays. It
        // stops as soon as the video plays and goes on at the next pause.
        var warmTimer = 0;
        function warmLater() {
            if (warmTimer || !(window.__s3dWarm || (window.XVFree && XVFree.warm))) return;
            warmTimer = setTimeout(function () {
                warmTimer = 0;
                if (bookPlaying) return;
                var r = 'done';
                try { r = window.__s3dWarm ? window.__s3dWarm(lastT) : 'done'; } catch (e) { r = 'done'; }
                if (r === 'done' && window.XVFree && XVFree.warm && !CHECKING) { try { r = XVFree.warm(lastT, window.devicePixelRatio || 1); } catch (e) { r = 'done'; } }
                if (r === 'done') return;
                if (r === 'more') { try { seek(lastT); } catch (e) {} }
                warmLater();
            }, 80);
        }
        window.__ready.then(function () {
            var sfx = [];
            try { sfx = window.__xvSfx(); } catch (e) { sfx = []; }
            parent.postMessage({ xv: 'ready', duration: DUR, start: +CFG.start || 0, end: CFG.end !== undefined ? +CFG.end : DUR,
                                 slides: slides.map(function (s) { return { id: s.el.id, t0: s.t0, t1: s.t1 }; }), sfx: sfx }, '*');
        });
    }
})();
