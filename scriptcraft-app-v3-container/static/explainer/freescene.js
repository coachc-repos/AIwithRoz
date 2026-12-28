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
    var REG = {}, DATA = {}, LIVE = {}, FAILED = {}, ORDER = [], PICS = {}, MPICS = {};
    var GRADE = 'saturate(1.28) contrast(1.1)';        // laid over every free scene: richer colour, deeper darks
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
        back: function (p) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); },
        // How a thing comes up (user, 2026-12-27: "popping too fast -- they should have easing and a slight
        // bounce"): a soft start, about 8% past full size, then back to rest. 'back' started at full speed.
        pop: function (p) { var v = p * p * (3 - 2 * p); return 1 - Math.pow(1 - v, 4) * Math.cos(1.75 * Math.PI * v); }
    };
    var POP_MIN = 1.2;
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
            S.__sky = name;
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

        // ---- finer things (user, 2026-12-11: free scenes "MUCH more detailed with high fidelity and creativity").
        // Reflections: glossy and metal things mirror a soft studio (a bright ceiling panel, two side panels, a warm
        // floor), made once for the scene. Without it metal is black and gloss is only a white dot.
        (function () {
            try {
                var r = ensureRenderer();
                if (!r || !T.PMREMGenerator) return;
                var env = new T.Scene();
                env.background = new T.Color(0x4a515c).convertSRGBToLinear();
                var panel = function (w, h, d, x, y, z, c, power) {
                    var m = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(power) }));
                    m.position.set(x, y, z); env.add(m);
                };
                panel(30, 0.5, 30, 0, 18, 0, 0xffffff, 2.4);          // ceiling light
                panel(0.5, 14, 26, -22, 6, 0, 0xcfe0ff, 1.3);         // cool side
                panel(0.5, 14, 26, 22, 6, 0, 0xffe6c4, 1.3);          // warm side
                panel(26, 14, 0.5, 0, 6, -22, 0xffffff, 0.7);       // back
                panel(60, 0.5, 60, 0, -8, 0, 0x6b6257, 1);          // floor
                var gen = new T.PMREMGenerator(r);
                var rt = gen.fromScene(env, 0.04);
                scene.environment = rt.texture;
                textures.push(rt.texture);
                gen.dispose();
                env.traverse(function (o) { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
            } catch (e) { scene.environment = null; }
        })();
        var baseMat = S.mat, envK = 1;        // (how bright the room's reflections are: a night sky dims them)
        S.mat = function (c, opts) {
            opts = opts || {};
            var m = baseMat(c, opts);
            // (a matt thing takes a little of the room's light; a glossy or metal one mirrors it)
            m.envMapIntensity = envK * (0.18 + 0.82 * clamp(Math.max(+opts.metal || 0, ((opts.gloss || 0) - 0.3) / 0.6), 0, 1));
            if (opts.map) { m.map = opts.map; m.color = new T.Color(0xffffff); }
            if (opts.lights) { m.emissiveMap = opts.lights; m.emissive = new T.Color(0xffffff); m.emissiveIntensity = opts.glowPower == null ? 1.0 : +opts.glowPower; }
            if (opts.flat) m.flatShading = true;
            return m;
        };
        var baseSky = S.sky;
        S.sky = function (name, opts) { var r = baseSky(name, opts); envK = (name === 'night' || name === 'space' || name === 'dark') ? 0.3 : name === 'dusk' ? 0.6 : 1; return r; };
        S.glass = function (c, opts) { return S.mat(c || '#cfe6f5', { gloss: 0.96, metal: 0.1, opacity: (opts && opts.opacity) || 0.32 }); };
        // A surface you draw: g is a 2D drawing context w x h pixels (fillRect, arc, lines, gradients, text is NOT for
        // words the viewer reads: use S.plate / S.label for those). Returns a texture for S.mat(c, {map: tex}).
        S.texture = function (draw, opts) {
            opts = opts || {};
            var tex = canvasTex(Math.min(2048, opts.w || 512), Math.min(2048, opts.h || 512), function (g, w, h) { draw(g, w, h); });
            if (opts.repeat) { tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(+opts.repeat[0] || 1, +opts.repeat[1] || 1); }
            textures.push(tex);
            return tex;
        };
        // A box with rounded edges (a device, a block, a car body, furniture): it catches the light on its edges.
        S.rbox = function (w, h, d, c, at, opts) {
            var r = Math.min((opts && opts.r != null) ? +opts.r : Math.min(w, h, d) * 0.12, Math.min(w, h, d) / 2 - 0.001);
            var x = w / 2 - r, z = d / 2 - r, sh = new T.Shape();
            sh.moveTo(-x, -d / 2 + r - r); sh.absarc(x, -z, r, -Math.PI / 2, 0, false); sh.absarc(x, z, r, 0, Math.PI / 2, false);
            sh.absarc(-x, z, r, Math.PI / 2, Math.PI, false); sh.absarc(-x, -z, r, Math.PI, Math.PI * 1.5, false);
            var b = Math.min(r, h / 2 - 0.001);
            var geo = new T.ExtrudeGeometry(sh, { depth: Math.max(0.001, h - 2 * b), bevelEnabled: true, bevelThickness: b, bevelSize: b * 0.9,
                                                  bevelSegments: 3, curveSegments: 6 });
            geo.rotateX(-Math.PI / 2); geo.translate(0, b - h / 2, 0);
            return solid(geo, c, at, h / 2, opts);
        };
        // Any outline as a solid: points [[x, z], ...] on the ground, raised h (a country's shape, an arrow, a floor plan).
        S.extrude = function (points, h, c, at, opts) {
            var sh = new T.Shape();
            points.forEach(function (p, i) { if (i) sh.lineTo(p[0], -p[1]); else sh.moveTo(p[0], -p[1]); });
            var bevel = opts && opts.bevel ? Math.min(+opts.bevel, h / 2 - 0.001) : 0;
            var geo = new T.ExtrudeGeometry(sh, { depth: Math.max(0.001, h - 2 * bevel), bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 2 });
            geo.rotateX(-Math.PI / 2); geo.translate(0, bevel, 0);
            return solid(geo, c, at, 0, opts);
        };
        // Anything round, turned on a lathe: profile [[radius, height], ...] from the bottom up (a bottle, a tower, a dish, a vase).
        S.lathe = function (profile, c, at, opts) {
            var pts = profile.map(function (p) { return new T.Vector2(Math.max(0.0001, p[0]), p[1]); });
            return solid(new T.LatheGeometry(pts, (opts && opts.sides) || 40), c, at, 0, opts);
        };
        // A light in the scene (a lamp, a screen's glow, a fire): at most six. {power, reach, bulb: radius}
        var lamps = 0;
        S.light = function (c, at, opts) {
            opts = opts || {};
            var g = new T.Group();
            if (lamps++ < 6) { var L = new T.PointLight(color(c || '#ffffff'), opts.power == null ? 40 : +opts.power, +opts.reach || 18, 2); g.add(L); g.__light = L; }
            if (opts.bulb) g.add(new T.Mesh(new T.SphereGeometry(+opts.bulb, 20, 14), new T.MeshBasicMaterial({ color: color(c || '#ffffff') })));
            g.position.set(at[0], at[1], at[2]);
            return add(g, opts);
        };
        // A building with rows of windows, some lit: one mesh, so S.rows makes a city of it.
        S.building = function (w, h, d, c, at, opts) {
            opts = opts || {};
            var floors = Math.max(1, Math.round(h / (opts.floor || 3.2))), cols = Math.max(1, Math.round(Math.max(w, d) / (opts.bay || 2.4)));
            var lit = opts.lit == null ? 0.35 : +opts.lit, win = opts.windows || '#9fc3e6', glow = opts.glow || '#ffe2a0', rnd = seeded(hashOf(id + ':b:' + w + h + d + lamps));
            var draw = function (lights) {
                return function (g, W, H) {
                    g.fillStyle = lights ? '#000000' : (c || '#c9ced6'); g.fillRect(0, 0, W, H);
                    var cw = W / cols, fh = H / floors, r2 = seeded(hashOf(id + ':w:' + w + h + d));
                    for (var f = 0; f < floors; f++) for (var k = 0; k < cols; k++) {
                        var on = r2() < lit;
                        g.fillStyle = lights ? (on ? glow : '#000000') : (on ? glow : win);
                        g.fillRect(k * cw + cw * 0.16, f * fh + fh * 0.2, cw * 0.68, fh * 0.56);
                    }
                    if (!lights) { g.fillStyle = 'rgba(0,0,0,0.10)'; for (var f2 = 0; f2 <= floors; f2++) g.fillRect(0, f2 * fh - 1, W, 2); }
                };
            };
            var size = { w: Math.min(1024, cols * 48), h: Math.min(2048, floors * 48) };
            var m = S.mat('#ffffff', { map: S.texture(draw(false), size), lights: lit > 0 ? S.texture(draw(true), size) : null, gloss: 0.35, glowPower: opts.glowPower == null ? 0.9 : +opts.glowPower });
            var roof = S.mat(opts.roof || '#5d6470');
            var mesh = new T.Mesh(new T.BoxGeometry(w, h, d), [m, m, roof, roof, m, m]);
            mesh.castShadow = true; mesh.receiveShadow = true; mesh.__lift = h / 2; void rnd;
            return add(place(mesh, at), opts);
        };
        // A person (a simple figure with a head, a body, arms and legs): {h: 1.75, color: shirt, legs, skin, hair, turn, pose: 'stand' | 'sit' | 'walk' | 'point'}
        S.person = function (at, opts) {
            opts = opts || {};
            var g = S.group(at, opts), k = (+opts.h || 1.75) / 1.75, part = { parent: g };
            var shirt = opts.color || '#3f6fb5', legs = opts.legs || '#2a2f3a', skin = opts.skin || '#e0b592', hair = opts.hair || '#2b211b';
            var sit = opts.pose === 'sit', walk = opts.pose === 'walk', point = opts.pose === 'point';
            var hip = sit ? 0.5 * k : 0.9 * k;
            var leg = function (x, sw) {
                var m = S.cyl(0.085 * k, (sit ? 0.5 : 0.9) * k, legs, [x * k, 0, sit ? 0.42 * k : 0], part);
                if (walk) { m.rotation.x = sw * 0.35; m.position.z = -sw * 0.14 * k; }
                if (sit) { var th = S.cyl(0.09 * k, 0.45 * k, legs, [x * k, hip - 0.09 * k, 0.2 * k], part); th.rotation.x = Math.PI / 2; th.position.y = hip; th.position.z = 0.2 * k; }
                S.rbox(0.13 * k, 0.07 * k, 0.26 * k, '#1b1d22', [x * k, 0, (sit ? 0.46 : 0.04) * k], part);
            };
            leg(-0.1, 1); leg(0.1, -1);
            S.rbox(0.42 * k, 0.6 * k, 0.24 * k, shirt, [0, hip, 0], { parent: g, r: 0.09 * k });
            var arm = function (x, sw, up) {
                var a = S.cyl(0.06 * k, 0.56 * k, shirt, [x * k, hip + 0.02 * k, 0], part);
                a.geometry = a.geometry.clone(); a.geometry.translate(0, -0.28 * k, 0); a.position.y = hip + 0.56 * k;
                a.rotation.z = x < 0 ? -0.08 : 0.08;
                if (up) a.rotation.x = -1.35; else if (walk) a.rotation.x = -sw * 0.4; else if (sit) a.rotation.x = -0.6;
                var hand = S.ball(0.055 * k, skin, [0, 0, 0], { parent: a }); hand.position.set(0, -0.58 * k, 0);
            };
            arm(-0.27, 1, false); arm(0.27, -1, point);
            S.cyl(0.05 * k, 0.08 * k, skin, [0, hip + 0.6 * k, 0], part);
            var head = S.ball(0.125 * k, skin, [0, hip + 0.66 * k, 0], part); head.scale.set(0.92, 1.08, 0.98);
            var cap = S.ball(0.132 * k, hair, [0, hip + 0.7 * k, -0.012 * k], part); cap.scale.set(0.95, 0.82, 1.0);
            if (opts.turn) g.rotation.y = +opts.turn;
            return g;
        };
        // A tree: {h: 5, color: leaves, kind: 'round' | 'pine'}
        S.tree = function (at, opts) {
            opts = opts || {};
            var g = S.group(at, opts), h = +opts.h || 5, leaf = opts.color || '#4f8a4a', part = { parent: g };
            S.cyl(h * 0.035, h * 0.45, '#6b4e37', [0, 0, 0], { parent: g, top: h * 0.025, sides: 10 });
            if (opts.kind === 'pine') { for (var i = 0; i < 3; i++) S.cone(h * (0.26 - i * 0.06), h * 0.34, leaf, [0, h * (0.25 + i * 0.2), 0], part); }
            else { var c = [[0, 0.42, 0, 0.26], [0.14, 0.5, 0.06, 0.2], [-0.13, 0.52, -0.05, 0.19], [0.02, 0.62, 0.02, 0.18]];
                   c.forEach(function (q) { var b = S.ball(h * q[3], leaf, [h * q[0], h * q[1], h * q[2]], part); b.material.flatShading = false; }); }
            return g;
        };
        // A server rack with rows of small lights on its front: {h: 2.1, leds: '#39d98a'}. One mesh: S.rows makes a hall of them.
        S.rack = function (at, opts) {
            opts = opts || {};
            var h = +opts.h || 2.1, w = +opts.w || 0.7, d = +opts.d || 1.1, led = opts.leds || '#39d98a';
            var face = function (lights) {
                return function (g, W, H) {
                    g.fillStyle = lights ? '#000' : '#15181d'; g.fillRect(0, 0, W, H);
                    var r2 = seeded(hashOf(id + ':rack')), n = 18;
                    for (var u = 0; u < n; u++) {
                        var y = 10 + u * (H - 20) / n;
                        if (!lights) { g.fillStyle = '#262b33'; g.fillRect(12, y, W - 24, (H - 20) / n - 4); g.fillStyle = '#0c0e11'; for (var v = 0; v < 9; v++) g.fillRect(64 + v * 16, y + 4, 10, (H - 20) / n - 12); }
                        for (var q = 0; q < 3; q++) { g.fillStyle = r2() < 0.75 ? led : (lights ? '#000' : '#3a2a12'); g.fillRect(20 + q * 12, y + 5, 7, 5); }
                    }
                };
            };
            var front = S.mat('#ffffff', { map: S.texture(face(false), { w: 256, h: 512 }), lights: S.texture(face(true), { w: 256, h: 512 }), gloss: 0.5, glowPower: 1.6 });
            var body = S.mat(opts.color || '#1d2127', { gloss: 0.55, metal: 0.6 });
            var mesh = new T.Mesh(new T.BoxGeometry(w, h, d), [body, body, body, body, front, body]);
            mesh.castShadow = true; mesh.receiveShadow = true; mesh.__lift = h / 2;
            return add(place(mesh, at), opts);
        };
        // A thick arrow along the ground or through the air, from one point to another.
        S.arrow = function (from, to, c, opts) {
            var a = new T.Vector3(from[0], from[1], from[2]), b = new T.Vector3(to[0], to[1], to[2]);
            var len = Math.max(0.01, a.distanceTo(b)), r = (opts && +opts.r) || Math.max(0.05, len * 0.025), head = Math.min(len * 0.4, r * 5);
            var g = new T.Group(), m = c && c.isMaterial ? c : S.mat(c || '#e8962a', opts);
            var shaft = new T.Mesh(new T.CylinderGeometry(r, r, len - head, 16), m); shaft.position.y = (len - head) / 2;
            var tip = new T.Mesh(new T.ConeGeometry(r * 2.4, head, 20), m); tip.position.y = len - head / 2;
            shaft.castShadow = tip.castShadow = true; g.add(shaft); g.add(tip);
            g.position.copy(a); g.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), b.clone().sub(a).normalize());
            return add(g, opts);
        };
        // Small things in the air (dust in a light, snow, sparks, data): {count, box: [w, h, d], at, color, size, drift: [x, y, z] metres a second}
        S.particles = function (opts) {
            opts = opts || {};
            var n = Math.min(4000, Math.max(1, opts.count | 0 || 300)), box = opts.box || [20, 8, 20], at = opts.at || [0, 0, 0], drift = opts.drift || [0, 0.15, 0];
            var base = new Float32Array(n * 3), pos = new Float32Array(n * 3), r2 = seeded(hashOf(id + ':p' + n));
            for (var i = 0; i < n; i++) { base[i * 3] = r2() * box[0]; base[i * 3 + 1] = r2() * box[1]; base[i * 3 + 2] = r2() * box[2]; }
            var geo = new T.BufferGeometry(); geo.setAttribute('position', new T.BufferAttribute(pos, 3));
            var pts = new T.Points(geo, new T.PointsMaterial({ color: color(opts.color || '#ffffff'), size: +opts.size || 0.06, transparent: true, opacity: opts.opacity == null ? 0.8 : +opts.opacity, depthWrite: false }));
            pts.frustumCulled = false;
            var wrap = function (v, m) { return ((v % m) + m) % m; };
            anims.push(function (t) {
                for (var i = 0; i < n; i++) {
                    pos[i * 3] = at[0] - box[0] / 2 + wrap(base[i * 3] + drift[0] * t, box[0]);
                    pos[i * 3 + 1] = at[1] + wrap(base[i * 3 + 1] + drift[1] * t, box[1]);
                    pos[i * 3 + 2] = at[2] - box[2] / 2 + wrap(base[i * 3 + 2] + drift[2] * t, box[2]);
                }
                geo.attributes.position.needsUpdate = true;
            });
            return add(pts, opts);
        };
        // Small motions that keep a set alive (all from t): a thing that floats, breathes or blinks.
        S.bob = function (o, amount, seconds) { var y0 = null; anims.push(function (t) { if (y0 == null) y0 = o.position.y; o.position.y = y0 + Math.sin(t / (seconds || 3) * Math.PI * 2) * (amount == null ? 0.1 : amount); }); return o; };
        S.pulse = function (o, amount, seconds) { anims.push(function (t) { var k = 1 + Math.sin(t / (seconds || 2) * Math.PI * 2) * (amount == null ? 0.04 : amount); if (o.visible && o.scale.x > 0.5) o.scale.setScalar(k); }); return o; };
        S.blink = function (o, seconds, on) { anims.push(function (t) { var p = (t / (seconds || 1)) % 1; o.traverse(function (x) { if (x.material && x.material.emissive) x.material.emissiveIntensity = p < (on == null ? 0.5 : on) ? 1.4 : 0.1; }); }); return o; };

        // ---- real models (user, 2026-12-11, of a scene of stick figures: "basic models of people (which makes no
        // sense since we already had meshy models for people)"): the channel's library of Meshy models, each a
        // real textured mesh at its true size. S.model stands one in the scene; S.crowd fills a far crowd with
        // pictures of them (one flat card each, turned to the camera), so hundreds cost almost nothing.
        var MODELS = data.models || {}, modelGeo = {}, modelTex = {};
        function b64u8(str) { var bin = atob(str || ''), n = bin.length, u = new Uint8Array(n); for (var i = 0; i < n; i++) u[i] = bin.charCodeAt(i); return u; }
        function geoOf(key, i, p, box) {
            var gid = key + ':' + i;
            if (modelGeo[gid]) return modelGeo[gid];
            var n = p.n, k, q = new Int16Array(b64u8(p.pos).buffer), pos = new Float32Array(n * 3);
            var lo = [box[0], box[1], box[2]], ext = [box[3] - box[0], box[4] - box[1], box[5] - box[2]];
            for (k = 0; k < n * 3; k++) pos[k] = lo[k % 3] + ((q[k] + 32767) / 65534) * ext[k % 3];
            var geo = new T.BufferGeometry();
            geo.setAttribute('position', new T.BufferAttribute(pos, 3));
            if (p.nrm) { var qn = new Int8Array(b64u8(p.nrm).buffer), nr = new Float32Array(n * 3); for (k = 0; k < n * 3; k++) nr[k] = qn[k] / 127; geo.setAttribute('normal', new T.BufferAttribute(nr, 3)); }
            if (p.uv && p.uvbox) {
                var qu = new Uint16Array(b64u8(p.uv).buffer), ub = p.uvbox, uv = new Float32Array(n * 2);
                for (k = 0; k < n * 2; k++) uv[k] = k % 2 ? ub[1] + (qu[k] / 65535) * (ub[3] - ub[1]) : ub[0] + (qu[k] / 65535) * (ub[2] - ub[0]);
                geo.setAttribute('uv', new T.BufferAttribute(uv, 2));
            }
            var ib = b64u8(p.idx).buffer;
            geo.setIndex(new T.BufferAttribute(p.i32 ? new Uint32Array(ib) : new Uint16Array(ib), 1));
            if (!p.nrm) geo.computeVertexNormals();
            return (modelGeo[gid] = geo);
        }
        function texOf(key, i, normal) {
            var tid = key + ':' + i + (normal ? ':n' : '');
            if (modelTex[tid]) return modelTex[tid];
            var pic = ((MPICS[id] || {})[key] || {})[i + (normal ? 'n' : '')];
            if (!pic) return null;
            var tex = new T.Texture(pic.el);
            tex.flipY = false; tex.anisotropy = 8;
            if (!normal && T.sRGBEncoding) tex.encoding = T.sRGBEncoding;
            if (pic.ok) tex.needsUpdate = true;
            else pic.waiting.push(function () { tex.needsUpdate = true; S.__texStamp = (S.__texStamp || 0) + 1; if (window.__xvRepaint) window.__xvRepaint(); });
            textures.push(tex);
            return (modelTex[tid] = tex);
        }
        function modelBody(key) {                    // the model at its real size, standing on y 0, centred on x and z
            var m = MODELS[key];
            if (!m || !m.prims || !m.box) return null;
            var body = new T.Group(), box = m.box;
            m.prims.forEach(function (p, i) {
                var tex = p.tex && p.uv ? texOf(key, i, false) : null, nm = p.nmap && p.uv ? texOf(key, i, true) : null;
                var mat = new T.MeshStandardMaterial({ color: tex ? 0xffffff : color(p.color || '#cfcfcf'), map: tex, metalness: +p.metal || 0,
                                                       roughness: p.rough == null ? 0.7 : +p.rough, side: p.two ? T.DoubleSide : T.FrontSide });
                if (nm) mat.normalMap = nm;
                mat.envMapIntensity = 0.7 * envK;
                var mesh = new T.Mesh(geoOf(key, i, p, box), mat);
                mesh.castShadow = true; mesh.receiveShadow = true;
                body.add(mesh);
            });
            body.__box = box;
            return body;
        }
        function modelScale(m, opts) {               // metres: opts.h (its height), opts.size (its longest side), else its real size
            var b = m.box, w = b[3] - b[0], h = b[4] - b[1], d = b[5] - b[2], longest = Math.max(w, h, d, 1e-6);
            if (opts && opts.h) return +opts.h / Math.max(h, 1e-6);
            if (opts && opts.size) return +opts.size / longest;
            return (+m.meters || 1.6) / (m.person ? Math.max(h, 1e-6) : longest);
        }
        S.models = Object.keys(MODELS);
        S.hasModel = function (key) { return !!MODELS[key]; };
        S.model = function (key, opts) {
            opts = opts || {};
            var g = S.group(opts.at, opts), m = MODELS[key], body = modelBody(key);
            if (!body) {                             // not in the library: a plain block stands in, and the check says so
                S.misses.push('model:' + key);
                S.rbox(0.5, opts.h || 1.7, 0.35, '#9aa3b2', [0, 0, 0], { parent: g });
                return g;
            }
            var k = modelScale(m, opts), b = m.box;
            body.scale.setScalar(k);
            body.position.set(-(b[0] + b[3]) / 2 * k, -b[1] * k, -(b[2] + b[5]) / 2 * k);
            g.add(body);
            if (opts.turn) g.rotation.y = +opts.turn;
            g.__size = [(b[3] - b[0]) * k, (b[4] - b[1]) * k, (b[5] - b[2]) * k];
            return g;
        };
        // A far crowd of real people (or things): pictures of library models, one upright card each, always
        // turned to the camera. keys: one key or a list; spots: [[x, z], ...] or {count, box: [w, d], at: [x, 0, z]}.
        S.crowd = function (keys, spots, opts) {
            opts = opts || {};
            keys = (Array.isArray(keys) ? keys : [keys]).filter(function (k) { return !!MODELS[k]; });
            var holder = S.group([0, 0, 0], opts);
            if (!keys.length) { S.misses.push('model:crowd'); return holder; }
            if (!Array.isArray(spots)) {
                var c = spots || {}, n = Math.min(600, Math.max(1, c.count | 0 || 40)), bx = c.box || [20, 10], ca = c.at || [0, 0, 0], r3 = seeded(hashOf(id + ':crowd' + n));
                spots = [];
                for (var q = 0; q < n; q++) spots.push([ca[0] + (r3() - 0.5) * bx[0], ca[2] + (r3() - 0.5) * bx[1]]);
            }
            var r = ensureRenderer(), cards = [];
            keys.forEach(function (key, ki) {
                var m = MODELS[key], body = modelBody(key), b = m.box, k = modelScale(m, opts);
                var w = Math.max(b[3] - b[0], b[5] - b[2]) * k * 1.08, h = (b[4] - b[1]) * k * 1.04;
                var rt = new T.WebGLRenderTarget(256, Math.max(64, Math.min(1024, Math.round(256 * h / Math.max(w, 0.01)))));
                if (T.sRGBEncoding) rt.texture.encoding = T.sRGBEncoding;
                var sc = new T.Scene(), cam = new T.OrthographicCamera(-w / 2, w / 2, h, 0, 0.1, 50);
                cam.position.set(0, 0, 20); cam.lookAt(0, 0, 0); cam.position.y = 0; cam.updateProjectionMatrix();
                sc.add(new T.HemisphereLight(0xffffff, 0x777777, 1.0));
                var key1 = new T.DirectionalLight(0xffffff, 1.6); key1.position.set(4, 8, 10); sc.add(key1);
                body.scale.setScalar(k); body.position.set(-(b[0] + b[3]) / 2 * k, -b[1] * k, -(b[2] + b[5]) / 2 * k);
                body.traverse(function (x) { if (x.material) { x.material = x.material.clone(); x.material.envMapIntensity = 0; } });
                sc.add(body);
                var shot = function () {
                    if (!r) return;
                    var was = r.getRenderTarget(), col = new T.Color(); r.getClearColor(col); var al = r.getClearAlpha();
                    r.setRenderTarget(rt); r.setClearColor(0x000000, 0); r.clear(); r.render(sc, cam);
                    r.setRenderTarget(was); r.setClearColor(col, al);
                };
                shot();
                var mat = new T.MeshBasicMaterial({ map: rt.texture, transparent: true, alphaTest: 0.5, side: T.DoubleSide, toneMapped: true });
                var mine = spots.filter(function (_s, i) { return i % keys.length === ki; });
                var geo = new T.PlaneGeometry(w, h); geo.translate(0, h / 2, 0);
                var inst = new T.InstancedMesh(geo, mat, Math.max(1, mine.length));
                inst.count = mine.length; inst.frustumCulled = false;
                holder.add(inst);
                cards.push({ inst: inst, spots: mine, shot: shot, stamp: -1, sizes: mine.map(function () { return 0.92 + rand() * 0.16; }) });
                textures.push(rt.texture);
            });
            var m4 = new T.Matrix4(), qq = new T.Quaternion(), ee = new T.Euler(), pp = new T.Vector3(), ss = new T.Vector3();
            anims.push(function () {
                cards.forEach(function (cd) {
                    if (cd.stamp !== (S.__texStamp || 0)) { cd.stamp = S.__texStamp || 0; cd.shot(); }      // (its textures came in: take the picture again)
                    for (var i = 0; i < cd.spots.length; i++) {
                        var x = cd.spots[i][0], z = cd.spots[i][1];
                        ee.set(0, Math.atan2(camera.position.x - x, camera.position.z - z), 0); qq.setFromEuler(ee);
                        pp.set(x, 0, z); ss.setScalar(cd.sizes[i]); m4.compose(pp, qq, ss);
                        cd.inst.setMatrixAt(i, m4);
                    }
                    cd.inst.instanceMatrix.needsUpdate = true;
                });
            });
            return holder;
        };

        // ---- words and pictures (always typeset here)
        // The sheet under them is glass, as every text box over a 3D scene (user, 2026-12-27: "these graphics on the 3D
        // scenes still need to be semi-transparent"); a solid plaque only with 🪟 Glass panels off.
        var GLASS = (window.__EXPLAINER || {}).glass3d !== false;
        function sheet(g, x, y, w, h, rad, dark) {
            roundRect(g, x, y, w, h, rad);
            var a = g.createLinearGradient(0, y, 0, y + h);
            a.addColorStop(0, dark ? 'rgba(16,24,44,0.4)' : 'rgba(255,255,255,0.42)'); a.addColorStop(1, dark ? 'rgba(10,15,30,0.52)' : 'rgba(255,255,255,0.26)');
            g.fillStyle = a; g.fill();
            var b = g.createLinearGradient(x, y, x + w * 0.62, y + h);
            b.addColorStop(0, 'rgba(255,255,255,0.24)'); b.addColorStop(0.42, 'rgba(255,255,255,0.05)'); b.addColorStop(1, 'rgba(255,255,255,0)');
            g.fillStyle = b; g.fill();
            var c = g.createLinearGradient(x, y, x + w, y + h);
            c.addColorStop(0, 'rgba(255,255,255,0.85)'); c.addColorStop(1, 'rgba(255,255,255,0.28)');
            g.strokeStyle = c; g.lineWidth = 3; g.stroke();
        }
        function onGlass(g, dark, draw) {       // (letters on glass: a soft shadow keeps them clear of what is behind)
            g.save(); g.shadowColor = dark ? 'rgba(0,0,0,0.75)' : 'rgba(255,255,255,0.9)'; g.shadowBlur = 16; g.shadowOffsetY = dark ? 2 : 0; draw(); g.restore();
        }
        function plateTex(big, small, tone) {
            var dark = tone !== 'light';
            return canvasTex(900, small ? 380 : 260, function (g, w, h) {
                g.clearRect(0, 0, w, h);
                var put = function () {
                    fitText(g, String(big == null ? '' : big), w / 2, small ? h * 0.40 : h / 2, w * 0.86, small ? 170 : 150, 800, dark ? (GLASS ? '#ffffff' : '#f6f1e7') : '#16191d');
                    if (small) fitText(g, String(small).toUpperCase(), w / 2, h * 0.80, w * 0.84, 54, 700, dark ? (GLASS ? '#ffd98a' : '#e3c98f') : (GLASS ? '#3a3320' : '#6b5a33'));
                };
                if (GLASS) { sheet(g, 6, 6, w - 12, h - 12, 34, dark); onGlass(g, dark, put); return; }
                roundRect(g, 6, 6, w - 12, h - 12, 34);
                g.fillStyle = dark ? '#1f2328' : '#f6f1e7'; g.fill();
                put();
            });
        }
        // A number on a plaque: S.plate({big: '770,000', small: 'chips', w: 5, at: [x, y, z], face: true}). y is its lower edge.
        S.plate = function (opts) {
            opts = opts || {};
            var tex = plateTex(opts.big, opts.small, opts.tone);
            textures.push(tex);
            var w = +opts.w || 4, h = w * tex.__canvas.height / tex.__canvas.width;
            var m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, depthWrite: !GLASS }));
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
                var put = function () { fitText(g, String(text), w / 2, h / 2 + 3, tw - 50, 84, 700, opts.color || '#ffffff'); };
                if (GLASS && !opts.bg) { sheet(g, (w - tw) / 2, 8, tw, h - 16, 26, true); onGlass(g, true, put); return; }
                roundRect(g, (w - tw) / 2, 8, tw, h - 16, 26);
                g.fillStyle = opts.bg || 'rgba(22,25,29,0.92)'; g.fill();
                put();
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
            // Never shorter than POP_MIN (a saved scene asks for 0.5 to 0.7 s, which read as a snap), and in a
            // short scene of the opening never longer than 45% of the scene, so the thing stands still before the cut.
            var t0 = when(at, 0), d = Math.min(Math.max(dur0 || 1.0, POP_MIN), Math.max(0.45, dur * 0.45)), base = o.scale.clone();
            anims.push(function (t) { var p = clamp((t - t0) / d, 0, 1); o.visible = t >= t0; var k = Math.max(0.0001, EASE.pop(p)); o.scale.set(base.x * k, base.y * k, base.z * k); });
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
        var kit = { S: S, scene: scene, camera: camera, root: root, data: data, id: id, anims: anims, runCamera: runCamera, textures: textures, dur: dur,
                    canvasTex: canvasTex, seeded: seeded, hashOf: hashOf, EASE: EASE, when: when, renderer: renderer };
        // (the graphite look, freelook.js: its own materials, light, words and camera under the same names)
        return +data.look === 2 && window.XVLook ? window.XVLook.extend(kit) : kit;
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
            if (kit.look && !kit.warmed && window.XVLook.warm) { var w0 = performance.now(); window.XVLook.warm(renderer, kit); kit.warmMs = Math.round(performance.now() - w0); }
            if (Math.abs(kit.camera.aspect - w / h) > 0.0005) { kit.camera.aspect = w / h; kit.camera.updateProjectionMatrix(); }
            var local = clamp(t - DATA[id].t0, 0, kit.dur);
            for (var i = 0; i < kit.anims.length; i++) kit.anims[i](local);
            kit.runCamera(local);
            if (kit.update) kit.update(local, kit.S);
            if (kit.look) {
                if (kit.shake) kit.shake(local);
                kit.info = window.XVLook.render(renderer, kit, pw, ph);
            } else {
                renderer.render(kit.scene, kit.camera);
                kit.info = { tris: renderer.info.render.triangles, calls: renderer.info.render.calls };
            }
        } catch (e) {
            fail(id, e);
            return '';
        }
        return id;
    }
    function activeAt(t) {
        for (var i = 0; i < ORDER.length; i++) { var d = DATA[ORDER[i]]; if (d && REG[ORDER[i]] && t >= d.t0 - 1e-6 && t < d.t1 && (!d.parts || partAt(d, t))) return ORDER[i]; }
        return '';
    }
    // A film plays over several slides: parts [[t0, t1, box or null], ...] are the ones it has (a clip between two of them is not its own).
    function partAt(d, t) {
        for (var i = 0; i < d.parts.length; i++) if (t >= d.parts[i][0] - 1e-6 && t < d.parts[i][1]) return d.parts[i];
        return null;
    }

    window.XVFree = {
        // XVFree.register('s12', function (S, THREE, Math) { ... }) : one program per scene.
        register: function (id, program) { if (typeof program === 'function') { REG[id] = program; delete FAILED[id]; if (LIVE[id]) { free(LIVE[id]); delete LIVE[id]; } } },
        // XVFree.setData({s12: {t0, t1, words: [[word, seconds from the scene's start], ...], images: {key: {src, w, h}}}})
        // Each scene may have a `box` [x, y, w, h] (stage pixels): the part of the picture it is drawn in (beside a presenter).
        setData: function (map) {
            DATA = map || {};
            ORDER = Object.keys(DATA).sort(function (a, b) { return DATA[a].t0 - DATA[b].t0; });
            PICS = {}; MPICS = {};
            ORDER.forEach(function (id) {                       // a scene's models' textures load now too
                var models = DATA[id].models || {};
                Object.keys(models).forEach(function (key) {
                    ((models[key] || {}).prims || []).forEach(function (p, i) {
                        [['', p.tex], ['n', p.nmap]].forEach(function (pair) {
                            if (!pair[1] || !p.uv) return;
                            var pic = { el: new Image(), ok: false, waiting: [] };
                            pending++;
                            pic.el.onload = function () { pic.ok = true; pending--; pic.waiting.forEach(function (f) { try { f(); } catch (e) {} }); pic.waiting = []; };
                            pic.el.onerror = function () { pending--; pic.waiting = []; };
                            pic.el.src = pair[1];
                            ((MPICS[id] = MPICS[id] || {})[key] = MPICS[id][key] || {})[i + pair[0]] = pic;
                        });
                    });
                });
            });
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
            if (shownId !== id) { canvas.style.display = 'block'; shownId = id; try { canvas.style.filter = +(DATA[id] || {}).look === 2 ? 'none' : GRADE; } catch (e) {} }
            return id;
        },
        // Lay the free scene that plays at t into another picture (the video page's own 2D canvas, whose
        // transform is k page pixels to one stage pixel), in the scene's box. The page then cuts the presenter's
        // window out of that picture and lays its overlays over it, as over any scene. Returns the id or ''.
        draw: function (ctx, t, k) {
            var id = activeAt(t);
            if (!id || FAILED[id]) return '';
            var dd = DATA[id] || {}, b = dd.parts ? (partAt(dd, t) || [])[2] : dd.box, box = Array.isArray(b) && b.length === 4 && b[2] > 8 && b[3] > 8 ? b : [0, 0, 1920, 1080];
            if (!canvas) canvas = document.createElement('canvas');
            if (!renderAt(t, box[2], box[3], k || 1)) return '';
            // (user, 2026-12-11: "the colors are washed out": the film tone curve lifts shadows and dulls colour, so
            // the picture is laid in with more colour and contrast)
            var keep = ctx.filter;
            if (+(DATA[id] || {}).look !== 2) ctx.filter = GRADE;       // (the graphite look has its own film curve and grade)
            ctx.drawImage(canvas, box[0], box[1], box[2], box[3]);
            ctx.filter = keep || 'none';
            return id;
        },
        // The preview, while it is paused: the scene that plays next (and the one after it) is built and its shaders are
        // made before its first frame, so the picture does not stop when it comes. 'more': one was made; 'wait'; 'done'.
        warm: function (t, k) {
            if (pending) return 'wait';
            var n = 0;
            for (var i = 0; i < ORDER.length && n < 2; i++) {
                var id = ORDER[i], d = DATA[id];
                if (!d || +d.look !== 2 || !REG[id] || FAILED[id] || d.t1 <= t) continue;
                n++;
                if (LIVE[id]) continue;
                if (!canvas) canvas = document.createElement('canvas');
                var at = d.parts && d.parts.length ? d.parts[0] : [d.t0, d.t1, d.box], b = at[2];
                renderAt(at[0] + 0.01, b ? b[2] : 1920, b ? b[3] : 1080, k || 1);
                return LIVE[id] ? 'more' : 'done';
            }
            return 'done';
        },
        pending: function () { return pending; },                   // pictures still loading (the render waits for 0)
        errors: function () { var o = {}; Object.keys(FAILED).forEach(function (k) { o[k] = FAILED[k]; }); return o; },
        stats: function (id) { var k = LIVE[id]; return k ? { tris: (k.info || {}).tris || 0, calls: (k.info || {}).calls || 0, buildMs: k.buildMs || 0, warmMs: k.warmMs || 0, programs: ((renderer.info || {}).programs || []).length, misses: k.S.misses.slice(), dur: k.dur, moves: k.moves ? k.moves() : null, things: k.things ? k.things() : null,
            signs: k.badSigns ? k.badSigns(function (t) { for (var i = 0; i < k.anims.length; i++) k.anims[i](t); k.runCamera(t); if (k.update) k.update(t, k.S); k.camera.updateMatrixWorld(); }) : [] } : null; },
        ids: function () { return ORDER.slice(); }
    };
})();
