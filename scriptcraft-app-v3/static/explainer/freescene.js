/* Free 3D scenes (2026-12-06). One small program per scene, written only for that sentence: the set, the
   things in it, the numbers on plates, the camera. (The user, of a video whose every scene is a set built
   for its sentence: "How are they producing this videos scenes that so closely resemble the script?")

   A program is a function (S) { ... } registered under its slide's id. It builds its set with the kit S
   (below) or with THREE itself, and may return a function (t) that changes things at time t (seconds from
   the scene's start). The kit keeps a program honest:
     - every frame is drawn from t alone (no clock, no Math.random: S.rand is seeded by the scene's id), so
       the preview and every render worker draw the same picture;
     - it has no window, document, timers or network (they are not passed in; the page's own security
       policy blocks the network for every script anyway);
     - a program that throws is marked failed and its scene is simply not drawn (XVFree.errors()).
   The app runs every new program in a locked browser first (explainer_freescene.py check_scene), so one
   that fails, shows nothing or is too heavy never reaches the preview or a render.

   Units: metres, y up. A thing's position is the middle of its BASE (it stands on the ground at y 0).
   Words on screen are always typeset here (plates, labels, floor words, screens): never modelled. */
(function () {
    'use strict';
    var T = window.THREE;
    if (!T) return;
    var REG = {}, DATA = {}, LIVE = {}, FAILED = {}, ORDER = [], PICS = {};
    var canvas = null, renderer = null, pending = 0, shownId = '';
    var W = 1920, H = 1080, VIEW = 1920 / 1080;        // VIEW: the shape of the picture the scene being built plays in
    var FONT = 'Inter, "Helvetica Neue", Arial, sans-serif';

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function lerp(a, b, p) { return a + (b - a) * p; }
    var EASE = {
        lin: function (p) { return p; },
        out: function (p) { return 1 - Math.pow(1 - p, 3); },
        inn: function (p) { return p * p * p; },
        inout: function (p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; },
        back: function (p) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); }
    };
    function hashOf(s) { var h = 2166136261; for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
    function seeded(seed) {             // mulberry32
        var a = seed >>> 0;
        var f = function () { a = (a + 0x6D2B79F5) | 0; var t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
        f.range = function (lo, hi) { return lo + (hi - lo) * f(); };
        f.pick = function (list) { return list[Math.floor(f() * list.length) % list.length]; };
        f.int = function (lo, hi) { return Math.floor(f.range(lo, hi + 1)); };
        return f;
    }
    function norm(s) {
        return String(s || '').toLowerCase().replace(/[’']/g, '').split(/\s+/).map(function (w) {
            return w.replace(/^[^a-z0-9$]+|[^a-z0-9%]+$/g, '');
        }).filter(Boolean).join(' ');
    }

    function ensureRenderer() {
        if (renderer || !canvas) return renderer;
        renderer = new T.WebGLRenderer({ canvas: canvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
        renderer.setPixelRatio(1);                       // (the size it draws at is set for each frame's picture)
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = T.PCFSoftShadowMap;
        if (T.sRGBEncoding) renderer.outputEncoding = T.sRGBEncoding;      // (r149 reads outputEncoding)
        renderer.toneMapping = T.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 0.95;
        return renderer;
    }
    function canvasTex(w, h, draw) {
        var c = document.createElement('canvas');
        c.width = w; c.height = h;
        var g = c.getContext('2d');
        draw(g, w, h);
        var tex = new T.CanvasTexture(c);
        if (T.sRGBEncoding) tex.encoding = T.sRGBEncoding;
        tex.anisotropy = renderer ? renderer.capabilities.getMaxAnisotropy() : 4;
        tex.__canvas = c; tex.__draw = draw;
        return tex;
    }
    // One line of words as large as fits the width (never cut: it shrinks).
    function fitText(g, text, cx, cy, maxW, size, weight, color, align) {
        var px = size;
        g.font = weight + ' ' + px + 'px ' + FONT;
        while (px > 12 && g.measureText(text).width > maxW) { px -= 2; g.font = weight + ' ' + px + 'px ' + FONT; }
        g.fillStyle = color; g.textAlign = align || 'center'; g.textBaseline = 'middle';
        g.fillText(text, cx, cy);
        return px;
    }
    function roundRect(g, x, y, w, h, r) {
        g.beginPath(); g.moveTo(x + r, y);
        g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
        g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
    }

    // ---- the kit a program gets
    function makeKit(id, data) {
        var scene = new T.Scene();
        var camera = new T.PerspectiveCamera(32, VIEW, 0.1, 4000);
        camera.position.set(0, 6, 22); camera.lookAt(0, 1.5, 0);
        scene.add(camera);
        var root = new T.Group();
        scene.add(root);
        var words = (data.words || []).map(function (w) { return [norm(w[0]), +w[1]]; });
        var dur = Math.max(0.5, (+data.t1 || 0) - (+data.t0 || 0));
        var anims = [], shots = null, textures = [], S = {};
        var rand = seeded(hashOf(String(id)));

        function color(c) { var k = new T.Color(c == null ? '#9aa3b2' : c); return k.convertSRGBToLinear ? k.convertSRGBToLinear() : k; }
        function place(o, at) { if (at) o.position.set(+at[0] || 0, (+at[1] || 0) + (o.__lift || 0), +at[2] || 0); else if (o.__lift) o.position.y = o.__lift; return o; }
        function add(o, opts) { if (!opts || opts.add !== false) (opts && opts.parent ? opts.parent : root).add(o); return o; }
        function solid(geo, c, at, lift, opts) {
            var m = new T.Mesh(geo, c && c.isMaterial ? c : S.mat(c, opts));
            m.castShadow = true; m.receiveShadow = true;
            m.__lift = lift;
            return add(place(m, at), opts);
        }
        // The time a phrase of the scene's own words is said (seconds from the scene's start).
        S.at = function (phrase, fallback) {
            if (typeof phrase === 'number') return phrase;
            var want = norm(phrase).split(' ').filter(Boolean);
            if (want.length) {
                for (var i = 0; i + want.length <= words.length; i++) {
                    var ok = true;
                    for (var k = 0; k < want.length && ok; k++) if (words[i + k][0] !== want[k]) ok = false;
                    if (ok) return clamp(words[i][1], 0, dur);
                }
                // one word of it, when the whole phrase is not there word for word
                for (var j = 0; j < words.length; j++) if (words[j][0] === want[0]) return clamp(words[j][1], 0, dur);
            }
            S.misses.push(String(phrase));
            return fallback == null ? dur * 0.5 : +fallback;
        };
        S.misses = [];
        S.id = id; S.dur = dur; S.THREE = T; S.scene = scene; S.camera = camera; S.root = root;
        S.rand = rand; S.ease = EASE; S.clamp = clamp; S.lerp = lerp;
        S.words = (data.words || []).map(function (w) { return { text: String(w[0]), t: +w[1] }; });

        // ---- the place
        var SKIES = { day: ['#7fb2e8', '#dcebf7'], noon: ['#4f93dd', '#cfe3f5'], dusk: ['#2b3a67', '#f0a868'], night: ['#05070f', '#1b2440'],
                      studio: ['#e9edf2', '#f7f8fa'], dark: ['#0b0e14', '#1a1f2b'], space: ['#000004', '#060912'], desert: ['#8fbbe6', '#f2e3c4'] };
        var hemi = new T.HemisphereLight(0xffffff, 0x8d8474, 0.5);
        var sun = new T.DirectionalLight(0xfff1dc, 2.1);
        scene.add(hemi); scene.add(sun); scene.add(sun.target);
        S.sun = function (opts) {
            opts = opts || {};
            var from = opts.from || [30, 55, 25], reach = +opts.reach || 60;
            sun.position.set(from[0], from[1], from[2]);
            sun.intensity = opts.power == null ? 2.1 : +opts.power;
            sun.castShadow = opts.shadows !== false;
            var c = sun.shadow.camera;
            c.left = -reach; c.right = reach; c.top = reach; c.bottom = -reach; c.near = 1; c.far = 400;
            c.updateProjectionMatrix();
            sun.shadow.mapSize.set(2048, 2048);
            sun.shadow.bias = -0.0004;
            sun.shadow.radius = 3;
            if (opts.sky != null) hemi.intensity = +opts.sky;
            return sun;
        };
        S.sun();
        S.sky = function (name, opts) {
            var pair = Array.isArray(name) ? name : (SKIES[name] || SKIES.day);
            var tex = canvasTex(8, 512, function (g, w, h) {
                var grad = g.createLinearGradient(0, 0, 0, h);
                grad.addColorStop(0, pair[0]); grad.addColorStop(1, pair[1]);
                g.fillStyle = grad; g.fillRect(0, 0, w, h);
            });
            scene.background = tex; textures.push(tex);
            var far = opts && opts.haze === false ? 0 : (opts && +opts.haze) || 0;
            scene.fog = far > 0 ? new T.Fog(color(pair[1]), far * 0.35, far) : null;
            if (name === 'night' || name === 'space' || name === 'dark') { hemi.intensity = 0.22; sun.intensity = Math.min(sun.intensity, 1.1); }
            return S;
        };
        S.sky('day');
        S.ground = function (opts) {
            opts = opts || {};
            var size = +opts.size || 600;
            var mat = S.mat(opts.color || '#cfd4da', { gloss: opts.gloss || 0 });
            if (opts.grid) {
                var cell = +opts.grid, line = opts.line || 'rgba(0,0,0,0.18)';
                var tex = canvasTex(256, 256, function (g, w, h) {
                    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
                    g.strokeStyle = line; g.lineWidth = 3; g.strokeRect(0, 0, w, h);
                });
                tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(size / cell, size / cell);
                mat.map = tex; textures.push(tex);
            }
            var m = new T.Mesh(new T.PlaneGeometry(size, size), mat);
            m.rotation.x = -Math.PI / 2; m.position.y = +opts.y || 0; m.receiveShadow = true;
            return add(m, opts);
        };

        // ---- shapes (a position is the middle of the thing's base)
        S.mat = function (c, opts) {
            opts = opts || {};
            var m = new T.MeshStandardMaterial({ color: color(c), roughness: opts.gloss != null ? clamp(1 - opts.gloss, 0.05, 1) : 0.86,
                                                 metalness: opts.metal ? clamp(+opts.metal, 0, 1) : 0.0 });
            if (opts.glow) { m.emissive = color(opts.glow === true ? c : opts.glow); m.emissiveIntensity = opts.glowPower == null ? 0.9 : +opts.glowPower; }
            if (opts.opacity != null && opts.opacity < 1) { m.transparent = true; m.opacity = +opts.opacity; }
            return m;
        };
        S.group = function (at, opts) { var g = new T.Group(); return add(place(g, at), opts); };
        S.box = function (w, h, d, c, at, opts) { return solid(new T.BoxGeometry(w, h, d), c, at, h / 2, opts); };
        S.cyl = function (r, h, c, at, opts) { return solid(new T.CylinderGeometry((opts && opts.top != null) ? opts.top : r, r, h, (opts && opts.sides) || 32), c, at, h / 2, opts); };
        S.cone = function (r, h, c, at, opts) { return solid(new T.ConeGeometry(r, h, (opts && opts.sides) || 32), c, at, h / 2, opts); };
        S.ball = function (r, c, at, opts) { return solid(new T.SphereGeometry(r, 32, 20), c, at, r, opts); };
        S.slab = function (w, d, c, at, opts) {            // a flat mark on the ground (a road, a pad, a painted line)
            var m = new T.Mesh(new T.PlaneGeometry(w, d), c && c.isMaterial ? c : S.mat(c, opts));
            m.rotation.x = -Math.PI / 2; m.receiveShadow = true; m.__lift = 0.02;
            return add(place(m, at), opts);
        };
        S.tube = function (points, r, c, opts) {           // a pipe or a cable through points [[x, y, z], ...] (y is real height here)
            var curve = new T.CatmullRomCurve3(points.map(function (p) { return new T.Vector3(p[0], p[1], p[2]); }));
            var m = new T.Mesh(new T.TubeGeometry(curve, Math.max(8, points.length * 12), r, 10, false), c && c.isMaterial ? c : S.mat(c, opts));
            m.castShadow = true;
            return add(m, opts);
        };
        // Many copies of one mesh in a grid, drawn as one thing (hundreds of racks, houses, panels, seats).
        // opts: nx, nz (and ny), dx, dz (dy), at (the grid's middle, on the ground), each(i, ix, iy, iz, m) to nudge a copy.
        S.rows = function (mesh, opts) {
            opts = opts || {};
            var nx = Math.max(1, opts.nx | 0), ny = Math.max(1, opts.ny | 0), nz = Math.max(1, opts.nz | 0);
            var dx = +opts.dx || 2, dy = +opts.dy || 2, dz = +opts.dz || 2, at = opts.at || [0, 0, 0];
            if (mesh.parent) mesh.parent.remove(mesh);
            var inst = new T.InstancedMesh(mesh.geometry, mesh.material, nx * ny * nz);
            var m4 = new T.Matrix4(), q = new T.Quaternion(), s = new T.Vector3(1, 1, 1), p = new T.Vector3(), e = new T.Euler();
            var lift = mesh.__lift || 0, i = 0;
            for (var ix = 0; ix < nx; ix++) for (var iy = 0; iy < ny; iy++) for (var iz = 0; iz < nz; iz++) {
                p.set(at[0] + (ix - (nx - 1) / 2) * dx, (at[1] || 0) + lift + iy * dy, at[2] + (iz - (nz - 1) / 2) * dz);
                e.set(0, 0, 0); s.set(1, 1, 1);
                var keep = true;
                if (opts.each) {
                    var t = { x: p.x, y: p.y, z: p.z, turn: 0, scale: 1, skip: false };
                    opts.each(t, ix, iy, iz, i);
                    p.set(t.x, t.y, t.z); e.set(0, t.turn || 0, 0); s.setScalar(t.skip ? 0.0001 : (t.scale == null ? 1 : t.scale));
                    keep = !t.skip;
                }
                q.setFromEuler(e); m4.compose(p, q, s);
                inst.setMatrixAt(i++, m4);
            }
            inst.instanceMatrix.needsUpdate = true;
            inst.castShadow = opts.shadows !== false; inst.receiveShadow = true;
            inst.count = i;
            return add(inst, opts);
        };

        // ---- words and pictures (always typeset here)
        function plateTex(big, small, tone) {
            var dark = tone !== 'light';
            return canvasTex(900, small ? 380 : 260, function (g, w, h) {
                g.clearRect(0, 0, w, h);
                roundRect(g, 6, 6, w - 12, h - 12, 34);
                g.fillStyle = dark ? '#1f2328' : '#f6f1e7'; g.fill();
                fitText(g, String(big == null ? '' : big), w / 2, small ? h * 0.40 : h / 2, w * 0.86, small ? 170 : 150, 800, dark ? '#f6f1e7' : '#16191d');
                if (small) fitText(g, String(small).toUpperCase(), w / 2, h * 0.80, w * 0.84, 54, 700, dark ? '#e3c98f' : '#6b5a33');
            });
        }
        // A number on a plaque: S.plate({big: '770,000', small: 'chips', w: 5, at: [x, y, z], face: true}). y is its lower edge.
        S.plate = function (opts) {
            opts = opts || {};
            var tex = plateTex(opts.big, opts.small, opts.tone);
            textures.push(tex);
            var w = +opts.w || 4, h = w * tex.__canvas.height / tex.__canvas.width;
            var m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false }));
            m.__lift = h / 2; m.__plate = { tex: tex, small: opts.small, tone: opts.tone, big: opts.big };
            m.renderOrder = 5;
            if (opts.face) anims.push(function () { m.quaternion.copy(camera.quaternion); });
            if (opts.turn) m.rotation.y = +opts.turn;
            return add(place(m, opts.at), opts);
        };
        // The same plaque fixed in a corner of the picture ('tl', 'tr', 'bl', 'br'), whatever the camera does.
        S.hud = function (opts) {
            opts = opts || {};
            var p = S.plate({ big: opts.big, small: opts.small, tone: opts.tone, w: 1, add: false });
            var corner = opts.corner || 'tr', size = +opts.size || 0.26;       // share of the picture's width
            var d = 10, vh = 2 * Math.tan(camera.fov * Math.PI / 360) * d, vw = vh * camera.aspect;
            var w = vw * size, h = w * p.geometry.parameters.height / p.geometry.parameters.width, pad = vw * 0.03;
            p.scale.set(w, w, 1);
            p.position.set((corner.indexOf('l') >= 0 ? -1 : 1) * (vw / 2 - w / 2 - pad), (corner.indexOf('b') >= 0 ? -1 : 1) * (vh / 2 - h / 2 - pad), -d);
            p.material.depthTest = false; p.renderOrder = 20;
            camera.add(p);
            return p;
        };
        S.setPlate = function (plate, big, small) {       // change a plaque's words (a counter)
            var k = plate.__plate; if (!k) return;
            if (k.big === big && (small === undefined || k.small === small)) return;
            k.big = big; if (small !== undefined) k.small = small;
            var fresh = plateTex(k.big, k.small, k.tone);
            plate.material.map.dispose(); plate.material.map = fresh; plate.material.needsUpdate = true; k.tex = fresh;
            textures.push(fresh);
        };
        // A small tag for a thing: S.label('Colossus 2', {at: [x, y, z]}); it faces the camera.
        S.label = function (text, opts) {
            opts = opts || {};
            var tex = canvasTex(1024, 150, function (g, w, h) {
                g.clearRect(0, 0, w, h);
                g.font = '700 84px ' + FONT;
                var tw = Math.min(w - 40, g.measureText(text).width + 70);
                roundRect(g, (w - tw) / 2, 8, tw, h - 16, 26);
                g.fillStyle = opts.bg || 'rgba(22,25,29,0.92)'; g.fill();
                fitText(g, String(text), w / 2, h / 2 + 3, tw - 50, 84, 700, opts.color || '#ffffff');
            });
            textures.push(tex);
            var w = (+opts.w || 4), m = new T.Mesh(new T.PlaneGeometry(w, w * 150 / 1024), new T.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, depthWrite: false }));
            m.renderOrder = 6;
            anims.push(function () { m.quaternion.copy(camera.quaternion); });
            return add(place(m, opts.at), opts);
        };
        // Words painted flat on the ground: S.floorText('TRAINING', {size: 4, at: [x, 0, z], turn: 0}).
        S.floorText = function (text, opts) {
            opts = opts || {};
            var tex = canvasTex(2048, 360, function (g, w, h) {
                g.clearRect(0, 0, w, h);
                fitText(g, String(text), w / 2, h / 2, w * 0.96, 300, 900, opts.color || '#16191d');
            });
            textures.push(tex);
            var size = +opts.size || 4, ww = size * 2048 / 360;
            var m = new T.Mesh(new T.PlaneGeometry(ww, size), new T.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, depthWrite: false }));
            m.rotation.x = -Math.PI / 2; m.rotation.z = +opts.turn || 0; m.__lift = 0.04; m.renderOrder = 3;
            return add(place(m, opts.at), opts);
        };
        // A real capture (an article, a post, a chart the app holds for this scene) on a screen or a board.
        // S.screen('a1', {w: 6, at: [x, y, z], turn: 0, frame: '#16191d'}); y is its lower edge. No picture: a plain panel.
        S.screen = function (key, opts) {
            opts = opts || {};
            var img = (data.images || {})[key];
            var ratio = img && img.w && img.h ? img.h / img.w : (+opts.ratio || 0.5625);
            var w = +opts.w || 6, h = w * ratio;
            var mat = new T.MeshBasicMaterial({ color: 0xdfe3e8, toneMapped: false });
            var pic = (PICS[id] || {})[key];
            if (pic) {
                var wear = function () { var tex = new T.Texture(pic.el); if (T.sRGBEncoding) tex.encoding = T.sRGBEncoding; tex.anisotropy = 8; tex.needsUpdate = true;
                    mat.map = tex; mat.color.set(0xffffff); mat.needsUpdate = true; textures.push(tex); };
                if (pic.ok) wear();                               // loaded with the page: there from the first frame
                else pic.waiting.push(function () { wear(); if (window.__xvRepaint) window.__xvRepaint(); });
            }
            var g = new T.Group();
            var face = new T.Mesh(new T.PlaneGeometry(w, h), mat);
            face.position.set(0, h / 2, 0.06);
            g.add(face);
            if (opts.frame !== false) {
                var back = new T.Mesh(new T.BoxGeometry(w + 0.24, h + 0.24, 0.1), S.mat(opts.frame || '#16191d'));
                back.position.set(0, h / 2, 0); back.castShadow = true;
                g.add(back);
            }
            if (opts.turn) g.rotation.y = +opts.turn;
            g.__size = [w, h];
            return add(place(g, opts.at), opts);
        };
        S.hasPicture = function (key) { return !!((data.images || {})[key] || {}).src; };
        S.pictures = Object.keys(data.images || {});

        // ---- change over time (each is worked out from t alone)
        function when(v, fb) { return typeof v === 'string' ? S.at(v, fb) : (v == null ? fb : +v); }
        // A thing comes up as a word is said: S.pop(thing, 'word' or seconds, 0.7).
        S.pop = function (o, at, dur0) {
            var t0 = when(at, 0), d = dur0 || 0.7, base = o.scale.clone();
            anims.push(function (t) { var p = clamp((t - t0) / d, 0, 1); o.visible = t >= t0; var k = Math.max(0.0001, EASE.back(p)); o.scale.set(base.x * k, base.y * k, base.z * k); });
            return o;
        };
        S.show = function (o, at, until) { var t0 = when(at, 0), t1 = until == null ? Infinity : when(until, dur); anims.push(function (t) { o.visible = t >= t0 && t < t1; }); return o; };
        S.move = function (o, opts) {
            var t0 = when(opts.t0, 0), t1 = when(opts.t1, dur), e = EASE[opts.ease || 'inout'] || EASE.inout;
            var a = opts.from ? new T.Vector3(opts.from[0], opts.from[1], opts.from[2]) : o.position.clone();
            var b = new T.Vector3(opts.to[0], opts.to[1], opts.to[2]);
            anims.push(function (t) { o.position.lerpVectors(a, b, e(clamp((t - t0) / Math.max(0.001, t1 - t0), 0, 1))); });
            return o;
        };
        S.spin = function (o, turnsPerSecond, axis) { anims.push(function (t) { o.rotation[axis || 'y'] = t * turnsPerSecond * Math.PI * 2; }); return o; };
        S.fade = function (o, opts) {
            var t0 = when(opts.t0, 0), t1 = when(opts.t1, dur), from = opts.from == null ? 0 : +opts.from, to = opts.to == null ? 1 : +opts.to;
            anims.push(function (t) {
                var v = lerp(from, to, clamp((t - t0) / Math.max(0.001, t1 - t0), 0, 1));
                o.traverse(function (x) { if (x.material) { x.material.transparent = true; x.material.opacity = v; } });
                o.visible = v > 0.002;
            });
            return o;
        };
        // A number that runs: S.count(plate, {from: 0, to: 770000, t0: 'seven hundred', t1: +1.5, fmt: n => n.toLocaleString('en-US')}).
        S.count = function (plate, opts) {
            var t0 = when(opts.t0, 0), t1 = typeof opts.t1 === 'number' && opts.rel !== false && opts.t1 < 0 ? dur : when(opts.t1, t0 + 1.4);
            var fmt = opts.fmt || function (n) { return Math.round(n).toLocaleString('en-US'); };
            anims.push(function (t) { var p = EASE.out(clamp((t - t0) / Math.max(0.001, t1 - t0), 0, 1)); S.setPlate(plate, fmt(lerp(+opts.from || 0, +opts.to, p))); });
            return plate;
        };
        // The camera: S.shot({t: 0, pos: [x, y, z], look: [x, y, z]}, {t: 'word', pos: [...], look: [...]}, ...). It eases from one to the next.
        S.shot = function () {
            shots = Array.prototype.slice.call(arguments).map(function (k, i) {
                return { t: when(k.t, i === 0 ? 0 : dur), pos: new T.Vector3(k.pos[0], k.pos[1], k.pos[2]),
                         look: new T.Vector3(k.look[0], k.look[1], k.look[2]), fov: k.fov || 0, ease: EASE[k.ease || 'inout'] || EASE.inout };
            }).sort(function (a, b) { return a.t - b.t; });
            return S;
        };
        var lookV = new T.Vector3();
        function runCamera(t) {
            if (!shots || !shots.length) return;
            var a = shots[0], b = shots[0];
            for (var i = 0; i < shots.length; i++) { if (shots[i].t <= t) { a = shots[i]; b = shots[Math.min(shots.length - 1, i + 1)]; } }
            var p = b === a ? 0 : b.ease(clamp((t - a.t) / Math.max(0.001, b.t - a.t), 0, 1));
            camera.position.lerpVectors(a.pos, b.pos, p);
            lookV.lerpVectors(a.look, b.look, p);
            camera.lookAt(lookV);
            var fov = lerp(a.fov || 32, b.fov || 32, p);
            if (Math.abs(fov - camera.fov) > 0.01) { camera.fov = fov; camera.updateProjectionMatrix(); }
        }
        return { S: S, scene: scene, camera: camera, anims: anims, runCamera: runCamera, textures: textures, dur: dur };
    }

    function safeMath(rand) {
        var M = {};
        Object.getOwnPropertyNames(Math).forEach(function (k) { M[k] = Math[k]; });
        M.random = rand;
        return M;
    }
    function build(id) {
        var kit = makeKit(id, DATA[id] || {});
        var t0 = performance.now(), update = null;
        // The program gets the kit, THREE and a Math whose random is seeded; the names after that are
        // deliberately empty inside it (no clock, no page, no timers, no network).
        update = REG[id].call(null, kit.S, T, safeMath(kit.S.rand));
        kit.update = typeof update === 'function' ? update : null;
        kit.buildMs = Math.round(performance.now() - t0);
        return kit;
    }
    function fail(id, e) {
        FAILED[id] = String((e && e.message) || e).slice(0, 300);
        if (LIVE[id]) { try { free(LIVE[id]); } catch (x) {} delete LIVE[id]; }
    }
    function free(kit) {
        kit.scene.traverse(function (o) {
            if (o.geometry && o.geometry.dispose) o.geometry.dispose();
            if (o.material) { (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) { if (m.map && m.map.dispose) m.map.dispose(); if (m.dispose) m.dispose(); }); }
        });
        (kit.textures || []).forEach(function (t) { if (t && t.dispose) t.dispose(); });
    }
    // The scene at t drawn on the kit's canvas, w x h stage pixels at `ratio` canvas pixels each.
    function renderAt(t, w, h, ratio) {
        var id = activeAt(t);
        if (id && FAILED[id]) id = '';
        if (!id || !ensureRenderer()) return '';
        var kit = LIVE[id];
        try {
            var pw = Math.max(2, Math.round(w * ratio)), ph = Math.max(2, Math.round(h * ratio));
            if (canvas.width !== pw || canvas.height !== ph) { renderer.setPixelRatio(1); renderer.setSize(pw, ph, false); }
            if (!kit) {
                VIEW = w / h;
                kit = LIVE[id] = build(id);
                Object.keys(LIVE).forEach(function (k) {              // keep the one playing and its neighbour only
                    if (k !== id && Math.abs(ORDER.indexOf(k) - ORDER.indexOf(id)) > 1) { free(LIVE[k]); delete LIVE[k]; }
                });
            }
            if (Math.abs(kit.camera.aspect - w / h) > 0.0005) { kit.camera.aspect = w / h; kit.camera.updateProjectionMatrix(); }
            var local = clamp(t - DATA[id].t0, 0, kit.dur);
            for (var i = 0; i < kit.anims.length; i++) kit.anims[i](local);
            kit.runCamera(local);
            if (kit.update) kit.update(local, kit.S);
            renderer.render(kit.scene, kit.camera);
            kit.info = { tris: renderer.info.render.triangles, calls: renderer.info.render.calls };
        } catch (e) {
            fail(id, e);
            return '';
        }
        return id;
    }
    function activeAt(t) {
        for (var i = 0; i < ORDER.length; i++) { var d = DATA[ORDER[i]]; if (d && REG[ORDER[i]] && t >= d.t0 - 1e-6 && t < d.t1) return ORDER[i]; }
        return '';
    }

    window.XVFree = {
        // XVFree.register('s12', function (S, THREE, Math) { ... }) : one program per scene.
        register: function (id, program) { if (typeof program === 'function') { REG[id] = program; delete FAILED[id]; if (LIVE[id]) { free(LIVE[id]); delete LIVE[id]; } } },
        // XVFree.setData({s12: {t0, t1, words: [[word, seconds from the scene's start], ...], images: {key: {src, w, h}}}})
        // Each scene may have a `box` [x, y, w, h] (stage pixels): the part of the picture it is drawn in (beside a presenter).
        setData: function (map) {
            DATA = map || {};
            ORDER = Object.keys(DATA).sort(function (a, b) { return DATA[a].t0 - DATA[b].t0; });
            PICS = {};
            ORDER.forEach(function (id) {                       // a scene's pictures load now, not at its first frame
                var imgs = DATA[id].images || {};
                Object.keys(imgs).forEach(function (key) {
                    if (!imgs[key] || !imgs[key].src) return;
                    var pic = { el: new Image(), ok: false, waiting: [] };
                    pending++;
                    pic.el.onload = function () { pic.ok = true; pending--; pic.waiting.forEach(function (f) { try { f(); } catch (e) {} }); pic.waiting = []; };
                    pic.el.onerror = function () { pending--; pic.waiting = []; };
                    pic.el.src = imgs[key].src;
                    (PICS[id] = PICS[id] || {})[key] = pic;
                });
            });
        },
        mount: function (el, w, h) { canvas = el; W = w || 1920; H = h || 1080; VIEW = W / H; return !!ensureRenderer(); },
        has: function (id) { return !!REG[id] && !FAILED[id]; },
        activeAt: activeAt,
        // Draw the free scene that plays at t (the video's clock) on the kit's own canvas and show it.
        // Returns its id, or '' when none plays (the canvas is hidden). The check page uses this.
        paint: function (t) {
            var id = renderAt(t, W, H, window.devicePixelRatio || 1);
            if (!id) { if (canvas && shownId) { canvas.style.display = 'none'; shownId = ''; } return ''; }
            if (shownId !== id) { canvas.style.display = 'block'; shownId = id; }
            return id;
        },
        // Lay the free scene that plays at t into another picture (the video page's own 2D canvas, whose
        // transform is k page pixels to one stage pixel), in the scene's box. The page then cuts the presenter's
        // window out of that picture and lays its overlays over it, as over any scene. Returns the id or ''.
        draw: function (ctx, t, k) {
            var id = activeAt(t);
            if (!id || FAILED[id]) return '';
            var b = (DATA[id] || {}).box, box = Array.isArray(b) && b.length === 4 && b[2] > 8 && b[3] > 8 ? b : [0, 0, 1920, 1080];
            if (!canvas) canvas = document.createElement('canvas');
            if (!renderAt(t, box[2], box[3], k || 1)) return '';
            ctx.drawImage(canvas, box[0], box[1], box[2], box[3]);
            return id;
        },
        pending: function () { return pending; },                   // pictures still loading (the render waits for 0)
        errors: function () { var o = {}; Object.keys(FAILED).forEach(function (k) { o[k] = FAILED[k]; }); return o; },
        stats: function (id) { var k = LIVE[id]; return k ? { tris: (k.info || {}).tris || 0, calls: (k.info || {}).calls || 0, buildMs: k.buildMs || 0, misses: k.S.misses.slice(), dur: k.dur } : null; },
        ids: function () { return ORDER.slice(); }
    };
})();
