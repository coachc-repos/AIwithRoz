/* Original 3D looks for this frame pipeline. Three.js r149 (MIT).
   tilt, island, tabletop, popup and model-world are original scenes
   (model-world: a calm architectural model, user 2026-12-02).
   brick-toy, glass-product, memphis-diorama, isometric-picture-book and
   crayon-world follow the published STYLE.md descriptions in Lemo-Opuscar
   (https://github.com/lemomo-ai/lemo-opuscar), station "3D & Miniature".
   Those style documents are CC BY-NC 4.0. Lemo-Opuscar's code is MIT.
   Only the published descriptions were used as a paint recipe. No Lemo
   code, fonts, films or demo assets are copied. The drawing code here is
   original. Scene meshes stand in for the catalog in explainer_scenes.py
   (house, building, car, tree, phone, chart).
   Headings are drawn at 92px and body type at 52px in the 1920 canvas,
   which is 61px and 35px on a 1280x720 frame. */
(function () {
    'use strict';
    var T = window.THREE;
    var CFG = window.__EXPLAINER || {};
    var film = CFG.film || {};
    var LOOK = film.look || '';
    var ON = LOOK === 'tilt' || LOOK === 'island' || LOOK === 'tabletop' || LOOK === 'popup'
        || LOOK === 'brick-toy' || LOOK === 'glass-product' || LOOK === 'memphis-diorama'
        || LOOK === 'isometric-picture-book' || LOOK === 'crayon-world' || LOOK === 'model-world';
    window.XVBoard = window.XVBoard || { on: false };
    if (!ON || !T) {
        if (ON) window.__err = 'THREE missing';
        return;
    }
    window.XVBoard.on = true;
    window.XVBoard.mode = '3d';
    window.XVBoard.ink = '#e23b2e';
    // A real video (film.mode "stage"): its own slides on a surface in this
    // world. The bundled demo lesson (mode "3d") draws its props and words.
    var STAGE = film.mode === 'stage';
    if (STAGE) {
        window.XVBoard.mode = 'stage';
        window.XVBoard.skin = true;          // the runtime shows and fades the slides as usual
        window.XVBoard.ink = film.ink || '';
    }

    var pack = null;
    var bars = [];
    var wheels = [];
    var car = null;
    var phone = null;
    var chart = null;
    var chips = null;
    var hinges = [];
    var drops = [];
    var hero = null;
    var glassParts = [];
    var lids = [];
    var sway = [];
    var walkers = [];
    var sweepLight = null;
    var causticRing = null;
    var crayonFaces = [];

    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function ease(t, a, b) {
        var u = clamp((t - a) / Math.max(0.001, b - a), 0, 1);
        return u * u * (3 - 2 * u);
    }
    function arrive(t, a, b) {
        var u = clamp((t - a) / Math.max(0.001, b - a), 0, 1);
        if (u <= 0) return 0;
        if (u >= 1) return 1;
        var s = u < 0.72 ? u / 0.72 : 1;
        s = s * s * (3 - 2 * s);
        if (u > 0.72) {
            var w = (u - 0.72) / 0.28;
            s = 1 + Math.sin(w * Math.PI) * 0.1 * (1 - w);
        }
        return s;
    }
    function lerp(a, b, u) { return a + (b - a) * u; }
    // Model world (user 2026-12-02, after JoshSullivanSpace's videos): the kit's colours
    // (the scenes' objects and the props) are calmed toward its sand palette: less saturated
    // and a little lighter; near-blacks stay dark accents (a rocket, posts, plates). The
    // world itself is drawn in its own colours (MUTE is off while it is built).
    var MUTE = LOOK === 'model-world';
    function muted(c) {
        var hsl = {};
        c.getHSL(hsl);
        if (hsl.l < 0.22) return c;
        c.setHSL(hsl.h, hsl.s * 0.62, 0.28 + hsl.l * 0.66);
        return c;
    }
    function srgb(hex) {
        var c = new T.Color(hex);
        if (MUTE) muted(c);
        if (c.convertSRGBToLinear) c.convertSRGBToLinear();
        return c;
    }
    function mat(color, rough, metal, flat) {
        return new T.MeshStandardMaterial({
            color: srgb(color), roughness: rough == null ? 0.46 : rough,
            metalness: metal || 0, flatShading: !!flat
        });
    }
    function markSRGB(tex) {
        if (T.sRGBEncoding) tex.encoding = T.sRGBEncoding;
        if (T.SRGBColorSpace && Object.prototype.hasOwnProperty.call(tex, 'colorSpace')) tex.colorSpace = T.SRGBColorSpace;
        tex.needsUpdate = true;
        return tex;
    }
    function texCanvas(w, h, draw) {
        var c = document.createElement('canvas');
        c.width = w; c.height = h;
        draw(c.getContext('2d'), w, h);
        return markSRGB(new T.CanvasTexture(c));
    }
    // Seeded random numbers: every render worker draws the same wood.
    function seeded(seed) {
        var st = seed >>> 0;
        return function () {
            st = (st + 0x6D2B79F5) >>> 0;
            var t = st;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }
    // A dark walnut desk (user, 2026-11-28: darker, higher fidelity than the old
    // orange stripes): four boards per tile, each its own tone, fine wavy grain,
    // a knot or two, pores and seams. It tiles across the table (grain waves
    // repeat a whole number of times across the tile, so the edges meet).
    var _wood = null;
    function woodTex() {
        if (_wood) return _wood;
        var W = 1024, H = 1024;
        _wood = texCanvas(W, H, function (g) {
            var r = seeded(20261128), TAU = Math.PI * 2;
            var tones = [[47, 50, 56], [38, 40, 45], [53, 56, 63], [43, 45, 51]];
            var boards = 4, bh = H / boards;
            for (var b = 0; b < boards; b++) {
                var y0 = b * bh, base = tones[b];
                g.fillStyle = 'rgb(' + base.join(',') + ')';
                g.fillRect(0, y0, W, bh);
                // A soft lighter streak along the board.
                var grad = g.createLinearGradient(0, y0, 0, y0 + bh);
                grad.addColorStop(0, 'rgba(80,84,94,0)');
                grad.addColorStop(0.35 + r() * 0.3, 'rgba(80,84,94,0.22)');
                grad.addColorStop(1, 'rgba(80,84,94,0)');
                g.fillStyle = grad;
                g.fillRect(0, y0, W, bh);
                var k1 = 1 + Math.floor(r() * 3), k2 = 4 + Math.floor(r() * 5), ph = r() * TAU;
                for (var i = 0; i < 170; i++) {
                    var yy = y0 + 4 + r() * (bh - 8), amp = 1.5 + r() * 6, dark = r() < 0.62;
                    var a = 0.05 + r() * 0.17;
                    g.strokeStyle = dark ? 'rgba(14,14,16,' + a.toFixed(3) + ')' : 'rgba(102,107,120,' + (a * 0.75).toFixed(3) + ')';
                    g.lineWidth = 0.5 + r() * 2.4;
                    g.beginPath();
                    for (var x = 0; x <= W; x += 8) {
                        var yv = yy + Math.sin(x / W * TAU * k1 + ph + i * 0.21) * amp
                            + Math.sin(x / W * TAU * k2 + i) * 1.1;
                        if (x === 0) g.moveTo(x, yv); else g.lineTo(x, yv);
                    }
                    g.stroke();
                }
                // A knot now and then: a small dark eye, the grain drawn long around it, kept off the tile's edges.
                if (r() < 0.55) {
                    var cx = 140 + r() * (W - 280), cy = y0 + bh * (0.3 + r() * 0.4), rx = 10 + r() * 12, ry = rx * 0.32;
                    for (var ring = 0; ring < 4; ring++) {
                        g.strokeStyle = 'rgba(17,18,20,' + (0.22 - ring * 0.045).toFixed(3) + ')';
                        g.lineWidth = 1.2;
                        g.beginPath();
                        g.ellipse(cx, cy, rx * (1.6 + ring * 1.1), ry * (1.4 + ring * 0.8), 0, 0, TAU);
                        g.stroke();
                    }
                    g.fillStyle = 'rgba(14,15,17,0.55)';
                    g.beginPath();
                    g.ellipse(cx, cy, rx, ry, 0, 0, TAU);
                    g.fill();
                }
                // The seam between boards.
                g.fillStyle = 'rgba(16,8,3,0.7)';
                g.fillRect(0, y0, W, 3);
                g.fillStyle = 'rgba(95,100,112,0.25)';
                g.fillRect(0, y0 + 3, W, 1);
            }
            // Pores.
            for (var p = 0; p < 14000; p++) {
                g.fillStyle = 'rgba(18,9,4,' + (0.06 + r() * 0.14).toFixed(3) + ')';
                g.fillRect(r() * W, r() * H, 1 + r() * 4, 1);
            }
        });
        _wood.wrapS = _wood.wrapT = T.RepeatWrapping;
        _wood.repeat.set(3, 2);
        _wood.anisotropy = 8;
        return _wood;
    }
    // A soft dark rectangle with blurred edges: the mat's contact shadow on the desk.
    function matShadowTex() {
        return texCanvas(256, 160, function (g, w, h) {
            g.clearRect(0, 0, w, h);
            g.shadowColor = 'rgba(0,0,0,0.6)';
            g.shadowBlur = 14;
            g.fillStyle = 'rgba(0,0,0,0.42)';
            g.fillRect(16, 14, w - 32, h - 28);
        });
    }
    function paperTex(hex) {
        return texCanvas(128, 128, function (g) {
            g.fillStyle = hex;
            g.fillRect(0, 0, 128, 128);
            g.fillStyle = 'rgba(90,40,12,0.22)';
            for (var i = 0; i < 700; i++) g.fillRect((i * 19) % 128, (i * 47) % 128, 1, 2);
        });
    }
    function screenTex() {
        return texCanvas(256, 526, function (g) {
            g.fillStyle = '#14233f';
            g.fillRect(0, 0, 256, 526);
            g.fillStyle = '#2f6fed';
            g.fillRect(0, 0, 256, 78);
            g.fillStyle = '#f4f7fb';
            g.font = '700 32px sans-serif';
            g.fillText('Chat', 18, 50);
            g.fillStyle = '#d5e4f7';
            g.fillRect(18, 110, 200, 18);
            g.fillRect(18, 146, 160, 18);
            g.fillRect(18, 182, 180, 18);
            g.fillStyle = '#e07a5f';
            g.fillRect(22, 250, 48, 150);
            g.fillStyle = '#7eb8a2';
            g.fillRect(84, 300, 48, 100);
            g.fillStyle = '#f2cc8f';
            g.fillRect(146, 220, 48, 180);
            g.fillStyle = '#3a4e72';
            g.fillRect(18, 440, 220, 52);
            g.fillStyle = '#f4f7fb';
            g.font = '600 22px sans-serif';
            g.fillText('Send', 92, 474);
        });
    }
    function addMesh(geo, material, x, y, z, parent) {
        var m = new T.Mesh(geo, material);
        m.position.set(x, y, z);
        m.castShadow = true;
        m.receiveShadow = true;
        (parent || pack && pack.scene).add(m);
        return m;
    }
    function box(w, h, d, color, x, y, z, parent, flat) {
        return addMesh(new T.BoxGeometry(w, h, d), mat(color, flat ? 0.86 : 0.55, 0, flat), x, y, z, parent);
    }

    function makePhone(parent) {
        var g = new T.Group();
        box(0.82, 1.68, 0.11, 0x2a3038, 0, 0, 0, g);
        var screen = new T.Mesh(new T.BoxGeometry(0.68, 1.4, 0.02), new T.MeshStandardMaterial({
            color: srgb(0xffffff), map: screenTex(), emissive: srgb(0xffffff),
            emissiveMap: screenTex(), emissiveIntensity: 0.72, roughness: 0.32, metalness: 0.02
        }));
        screen.position.set(0, 0.02, 0.065);
        screen.castShadow = true;
        g.add(screen);
        box(0.26, 0.07, 0.025, 0x1a1e24, 0, 0.58, 0.08, g);
        parent.add(g);
        return g;
    }

    function makeSedan(color, parent) {
        var s = 0.0082;
        function P(x, y) { return [(x - 8) * s, (130 - y) * s]; }
        var outline = [[8, 96], [8, 64], [30, 52], [95, 52], [150, 16], [245, 16], [300, 50], [340, 54], [372, 64], [392, 80], [376, 96], [349, 96], [334, 70], [315, 62], [296, 70], [281, 96], [119, 96], [104, 70], [85, 62], [66, 70], [51, 96]];
        var shape = new T.Shape();
        var p0 = P(outline[0][0], outline[0][1]);
        shape.moveTo(p0[0], p0[1]);
        for (var i = 1; i < outline.length; i++) {
            var p = P(outline[i][0], outline[i][1]);
            shape.lineTo(p[0], p[1]);
        }
        shape.closePath();
        var bodyGeo = new T.ExtrudeGeometry(shape, {
            depth: 1.12, bevelEnabled: true, bevelThickness: 0.018, bevelSize: 0.02, bevelSegments: 1
        });
        bodyGeo.translate(0, 0, -0.56);
        var body = new T.Mesh(bodyGeo, mat(color, 0.45, 0.08));
        body.castShadow = true;
        body.receiveShadow = true;
        var g = new T.Group();
        g.add(body);
        var glassPts = [[100, 52], [155, 21], [240, 21], [290, 52]];
        var glass = new T.Shape();
        var gp = P(glassPts[0][0], glassPts[0][1]);
        glass.moveTo(gp[0], gp[1]);
        for (var j = 1; j < glassPts.length; j++) {
            var q = P(glassPts[j][0], glassPts[j][1]);
            glass.lineTo(q[0], q[1]);
        }
        glass.closePath();
        var gGeo = new T.ExtrudeGeometry(glass, { depth: 0.04, bevelEnabled: false });
        var glassMat = new T.MeshStandardMaterial({
            color: srgb(0x7ec8ea), roughness: 0.08, metalness: 0.15, transparent: true, opacity: 0.88
        });
        [-0.60, 0.56].forEach(function (z) {
            var band = new T.Mesh(gGeo, glassMat);
            band.position.z = z;
            g.add(band);
        });
        box(0.12, 0.08, 0.9, 0xffe7a8, P(374, 70)[0], P(374, 70)[1], 0, g);
        box(0.1, 0.07, 0.7, 0xe45a5a, P(22, 64)[0], P(22, 64)[1], 0, g);
        var local = [];
        [[85, 96], [315, 96]].forEach(function (wp) {
            [-1, 1].forEach(function (side) {
                var wheel = new T.Mesh(new T.CylinderGeometry(34 * s, 34 * s, 0.18, 20), mat(0x1a1f28, 0.7, 0.05));
                wheel.geometry.rotateX(Math.PI / 2);
                var at = P(wp[0], wp[1]);
                wheel.position.set(at[0], at[1], side * 0.64);
                wheel.castShadow = true;
                g.add(wheel);
                local.push(wheel);
                var hub = new T.Mesh(new T.CylinderGeometry(18 * s, 18 * s, 0.19, 12), mat(0xd5dde6, 0.35, 0.4));
                hub.geometry.rotateX(Math.PI / 2);
                hub.position.copy(wheel.position);
                g.add(hub);
            });
        });
        parent.add(g);
        g.userData.len = (392 - 8) * s;
        return { group: g, wheels: local };
    }

    function makeHouse(wall, roof, parent, flat) {
        var g = new T.Group();
        box(1.35, 1.05, 1.15, wall, 0, 0.52, 0, g, flat);
        var top = new T.Mesh(new T.ConeGeometry(1.05, 0.62, 4), mat(roof, 0.75, 0, flat));
        top.position.y = 1.22;
        top.rotation.y = Math.PI / 4;
        top.castShadow = true;
        g.add(top);
        box(0.28, 0.46, 0.04, 0xf2cc8f, 0, 0.38, 0.58, g, flat);
        [[-0.38, 0.72], [0.38, 0.72]].forEach(function (w) {
            var win = box(0.22, 0.22, 0.04, 0xffe1a8, w[0], w[1], 0.58, g, flat);
            win.material = win.material.clone();
            win.material.emissive = srgb(0xffb703);
            win.material.emissiveIntensity = 0.85;
        });
        parent.add(g);
        return g;
    }
    function makeTree(parent, x, z, flat) {
        var g = new T.Group();
        box(0.12, 0.45, 0.12, 0x6b4630, 0, 0.22, 0, g, flat);
        var leaf = new T.Mesh(new T.ConeGeometry(0.38, 0.85, flat ? 5 : 8), mat(0x168a32, 0.72, 0, flat));
        leaf.position.y = 0.78;
        leaf.castShadow = true;
        g.add(leaf);
        g.position.set(x, 0, z);
        parent.add(g);
        return g;
    }
    function makePerson(parent, x, z, shirt) {
        var g = new T.Group();
        box(0.22, 0.36, 0.14, shirt, 0, 0.34, 0, g);
        var head = new T.Mesh(new T.SphereGeometry(0.11, 10, 8), mat(0xf0c9a0, 0.55, 0));
        head.position.y = 0.62;
        head.castShadow = true;
        g.add(head);
        box(0.07, 0.26, 0.07, 0x243044, -0.06, 0.13, 0, g);
        box(0.07, 0.26, 0.07, 0x243044, 0.06, 0.13, 0, g);
        g.position.set(x, 0, z);
        parent.add(g);
        return g;
    }
    function makeCity(parent, flat, a, b) {
        var g = new T.Group();
        var colors = [a || 0xf4efe6, b || 0x8d8a9a];
        [0.8, 1.35, 1.05, 1.7, 0.95].forEach(function (h, i) {
            var bld = box(0.42, h, 0.42, i % 2 ? colors[0] : colors[1], i * 0.52, h / 2, 0, g, flat);
            bld.material = bld.material.clone();
            bld.material.emissive = srgb(0xffb703);
            bld.material.emissiveIntensity = LOOK === 'island' ? 0.45 : 0.1;
        });
        parent.add(g);
        return g;
    }
    function makeChart(barColor, win, parent, flat) {
        var g = new T.Group();
        box(3.2, 0.08, 1.05, 0xfff6ea, 0, 0.04, 0, g, flat);
        var heights = [0.85, 1.35, 0.62, 2.05];
        var names = ['a', 'the', 'on', 'mat'];
        var made = heights.map(function (h, i) {
            var b = box(0.46, h, 0.46, i === 3 ? win : barColor, -1.05 + i * 0.72, h / 2 + 0.08, 0, g, flat);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            b.position.y = 0.12;
            return b;
        });
        parent.add(g);
        return { group: g, bars: made };
    }
    function makeChips(parent, flat, color) {
        var g = new T.Group();
        ['The', 'cat', 'sat', 'on'].forEach(function (word, i) {
            var chip = box(0.78, 0.42, 0.28, color || 0xffd15c, i * 0.92, 0.21, 0, g, flat);
            chip.userData.label = word;
        });
        parent.add(g);
        return g;
    }

    function trackDrop(obj, restY, delay, dur, lift) {
        obj.userData.restY = restY;
        obj.userData.lift = lift || 1.6;
        obj.position.y = restY + obj.userData.lift;
        drops.push({ obj: obj, delay: delay, dur: dur || 0.95 });
    }

    function cssHex(hex) {
        if (typeof hex === 'string') return hex.charAt(0) === '#' ? hex : '#' + hex;
        return '#' + ('000000' + ((hex >>> 0) & 0xffffff).toString(16)).slice(-6);
    }
    function hash01(n) {
        var x = Math.sin(n * 127.1 + 311.7) * 43758.5453;
        return x - Math.floor(x);
    }
    function roundBox(ctx, x, y, w, h, r) {
        var rr = Math.min(r, w / 2, h / 2);
        ctx.beginPath();
        ctx.moveTo(x + rr, y);
        ctx.arcTo(x + w, y, x + w, y + h, rr);
        ctx.arcTo(x + w, y + h, x, y + h, rr);
        ctx.arcTo(x, y + h, x, y, rr);
        ctx.arcTo(x, y, x + w, y, rr);
        ctx.closePath();
    }
    var brickCache = {};
    var studGeo = null;
    function brickTex(hex) {
        var css = cssHex(hex);
        return texCanvas(160, 96, function (g) {
            g.fillStyle = css;
            g.fillRect(0, 0, 160, 96);
            g.strokeStyle = 'rgba(0,0,0,0.42)';
            g.lineWidth = 4;
            g.strokeRect(2, 2, 156, 44);
            g.strokeRect(2, 50, 76, 44);
            g.strokeRect(82, 50, 76, 44);
            g.fillStyle = 'rgba(255,255,255,0.42)';
            [[40, 24], [120, 24], [40, 72], [120, 72]].forEach(function (p) {
                g.beginPath();
                g.arc(p[0], p[1], 11, 0, Math.PI * 2);
                g.fill();
                g.lineWidth = 2;
                g.strokeStyle = 'rgba(0,0,0,0.28)';
                g.stroke();
            });
        });
    }
    function brickMat(hex) {
        var key = cssHex(hex);
        if (brickCache[key]) return brickCache[key];
        var opt = { color: srgb(0xffffff), map: brickTex(hex), roughness: 0.2, metalness: 0.02 };
        if (T.MeshPhysicalMaterial) {
            opt.clearcoat = 0.85;
            opt.clearcoatRoughness = 0.08;
            brickCache[key] = new T.MeshPhysicalMaterial(opt);
        } else {
            brickCache[key] = new T.MeshStandardMaterial(opt);
        }
        return brickCache[key];
    }
    function brickBox(w, h, d, color, x, y, z, parent, studs) {
        var m = new T.Mesh(new T.BoxGeometry(w, h, d), brickMat(color));
        m.position.set(x, y, z);
        m.castShadow = true;
        m.receiveShadow = true;
        parent.add(m);
        if (studs === false) return m;
        var nx = Math.max(1, Math.round(w / 0.28));
        var nz = Math.max(1, Math.round(d / 0.28));
        if (nx * nz > 12) return m;
        if (!studGeo) studGeo = new T.CylinderGeometry(0.055, 0.06, 0.05, 8);
        for (var i = 0; i < nx; i++) {
            for (var k = 0; k < nz; k++) {
                var s = new T.Mesh(studGeo, brickMat(color));
                s.position.set(-w / 2 + (i + 0.5) * (w / nx), h / 2 + 0.025, -d / 2 + (k + 0.5) * (d / nz));
                s.castShadow = true;
                m.add(s);
            }
        }
        return m;
    }
    function deskTex() {
        return texCanvas(256, 256, function (g) {
            g.fillStyle = '#d7c6ad';
            g.fillRect(0, 0, 256, 256);
            for (var y = 0; y < 256; y += 12) {
                g.fillStyle = (y / 12) % 2 ? '#c9b598' : '#e6d7c2';
                g.fillRect(0, y, 256, 10);
                g.strokeStyle = 'rgba(80,52,28,0.2)';
                g.beginPath();
                for (var x = 0; x < 260; x += 8) g.lineTo(x, y + 5 + Math.sin(x * 0.07 + y) * 1.6);
                g.stroke();
            }
        });
    }
    function contactBlob(parent, x, z, rx, rz, y) {
        var geo = new T.CircleGeometry(1, 18);
        geo.rotateX(-Math.PI / 2);
        var m = new T.Mesh(geo, new T.MeshBasicMaterial({
            color: 0x000000, transparent: true, opacity: 0.28, depthWrite: false
        }));
        m.position.set(x, y == null ? 0.03 : y, z);
        m.scale.set(rx, 1, rz);
        parent.add(m);
    }
    function toneMaterials(hex, paperHex, shadeMix) {
        var base = srgb(hex);
        var paper = srgb(paperHex);
        var top = base.clone().lerp(paper, 0.38);
        var shade = base.clone().lerp(srgb(0x5c4030), shadeMix);
        function basic(c) { return new T.MeshBasicMaterial({ color: c }); }
        return [basic(shade), basic(base), basic(top), basic(shade), basic(base), basic(base)];
    }
    function flatBox(w, h, d, hex, x, y, z, parent, paperHex, shadeMix) {
        var m = new T.Mesh(new T.BoxGeometry(w, h, d), toneMaterials(hex, paperHex, shadeMix));
        m.position.set(x, y, z);
        parent.add(m);
        return m;
    }
    function glassMaterial(tint, rough, thick) {
        var Phys = T.MeshPhysicalMaterial || T.MeshStandardMaterial;
        var opt = { color: srgb(tint), roughness: rough, metalness: 0, transparent: true, opacity: 1 };
        if (T.MeshPhysicalMaterial) {
            opt.transmission = 1;
            opt.thickness = thick;
            opt.ior = 1.45;
            opt.side = T.DoubleSide;
        }
        return new Phys(opt);
    }
    function frostedMaterial(tint) {
        var Phys = T.MeshPhysicalMaterial || T.MeshStandardMaterial;
        var opt = { color: srgb(tint), roughness: 0.42, metalness: 0, transparent: true, opacity: 0.95 };
        if (T.MeshPhysicalMaterial) {
            opt.transmission = 0.86;
            opt.thickness = 0.8;
            opt.ior = 1.45;
            opt.side = T.DoubleSide;
        }
        return new Phys(opt);
    }
    function metalMaterial(hex, rough) {
        var Phys = T.MeshPhysicalMaterial || T.MeshStandardMaterial;
        return new Phys({ color: srgb(hex), roughness: rough, metalness: 0.92 });
    }
    function bakeGlassEnv(renderer) {
        try {
            if (!T.PMREMGenerator) return null;
            var env = new T.Scene();
            function pane(w, h, x, y, z, hex) {
                var m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: hex }));
                m.position.set(x, y, z);
                m.lookAt(0, 0.8, 0);
                env.add(m);
            }
            pane(0.45, 3.2, -2.2, 1.4, -2.6, 0xf7f9ff);
            pane(0.45, 3.2, 2.2, 1.4, -2.6, 0xf7f9ff);
            pane(4.2, 0.35, 0, 2.8, -3.1, 0xffffff);
            pane(1.6, 0.8, 0, 3.2, 0.2, 0xe7eeff);
            pane(0.55, 1.4, 1.2, 1.1, 2.4, 0x9ec9ff);
            var pm = new T.PMREMGenerator(renderer);
            var target = pm.fromScene(env, 0.04);
            pm.dispose();
            return target && target.texture;
        } catch (err) {
            return null;
        }
    }
    function basicMat(hex) {
        return new T.MeshBasicMaterial({ color: srgb(hex) });
    }
    function buildBrick(scene) {
        scene.background = new T.Color(0xc5ced6);
        var desk = new T.Mesh(new T.BoxGeometry(16, 0.32, 10), new T.MeshStandardMaterial({
            map: deskTex(), roughness: 0.78, metalness: 0, color: srgb(0xffffff)
        }));
        desk.position.y = -0.16;
        desk.receiveShadow = true;
        scene.add(desk);
        var rim = new T.DirectionalLight(0xd5e6ff, 0.9);
        rim.position.set(6, 4, -5);
        scene.add(rim);
        phone = brickBox(0.86, 1.62, 0.28, 0x0055bf, 0, 0.81, 0, new T.Group());
        var shell = phone.parent;
        scene.add(shell);
        phone = shell;
        shell.position.set(-1.85, 0, 0.05);
        brickBox(0.62, 1.28, 0.04, 0x1b2a34, 0, 0.84, 0.15, shell, false);
        trackDrop(shell, 0, 0.2, 0.9);
        contactBlob(scene, -1.85, 0.05, 0.55, 0.36);
        chips = new T.Group();
        ['The', 'cat', 'sat', 'on'].forEach(function (word, i) {
            var chip = brickBox(0.72, 0.28, 0.36, 0xf2cd37, i * 0.86, 0.14, 0, chips);
            chip.userData.label = word;
            trackDrop(chip, 0.14, 0.7 + i * 0.22, 0.7);
        });
        chips.position.set(-3.3, 0, 1.45);
        scene.add(chips);
        car = new T.Group();
        brickBox(1.7, 0.36, 0.72, 0xc91a09, 0, 0.34, 0, car);
        brickBox(0.78, 0.28, 0.62, 0xf2f2ee, -0.05, 0.62, 0, car);
        [[-0.48, -0.34], [-0.48, 0.34], [0.5, -0.34], [0.5, 0.34]].forEach(function (p) {
            var wheel = new T.Mesh(new T.CylinderGeometry(0.16, 0.16, 0.14, 12), brickMat(0x1b2a34));
            wheel.geometry.rotateX(Math.PI / 2);
            wheel.position.set(p[0], 0.16, p[1]);
            wheel.castShadow = true;
            car.add(wheel);
            wheels.push(wheel);
        });
        car.position.set(0.15, 0, 1.05);
        scene.add(car);
        trackDrop(car, 0, 1.15, 0.85);
        contactBlob(scene, 0.15, 1.05, 0.9, 0.42);
        var house = new T.Group();
        brickBox(1.45, 0.9, 1.15, 0xf2f2ee, 0, 0.45, 0, house);
        brickBox(1.6, 0.22, 1.3, 0xc91a09, 0, 1.02, 0, house);
        brickBox(0.28, 0.42, 0.08, 0x1b2a34, 0, 0.24, 0.6, house, false);
        brickBox(0.22, 0.2, 0.06, 0xf2cd37, -0.38, 0.62, 0.6, house, false);
        brickBox(0.22, 0.2, 0.06, 0xf2cd37, 0.38, 0.62, 0.6, house, false);
        house.position.set(1.55, 0, -1.55);
        scene.add(house);
        trackDrop(house, 0, 0.45, 0.8);
        var tower = new T.Group();
        brickBox(0.72, 1.7, 0.72, 0x0055bf, 0, 0.85, 0, tower);
        brickBox(0.5, 0.4, 0.5, 0xf2f2ee, 0, 1.85, 0, tower);
        for (var wi = 0; wi < 3; wi++) brickBox(0.16, 0.14, 0.06, 0xf2cd37, 0, 0.45 + wi * 0.42, 0.38, tower, false);
        tower.position.set(-3.05, 0, -1.45);
        scene.add(tower);
        [[-2.4, -2.3], [2.7, -0.4], [0.4, -2.5]].forEach(function (p, i) {
            var tree = new T.Group();
            brickBox(0.18, 0.4, 0.18, 0x6b4630, 0, 0.2, 0, tree, false);
            var leaf = new T.Mesh(new T.SphereGeometry(0.32, 10, 8), brickMat(i % 2 ? 0x237841 : 0x1f9d55));
            leaf.position.y = 0.62;
            leaf.castShadow = true;
            tree.add(leaf);
            tree.position.set(p[0], 0, p[1]);
            scene.add(tree);
        });
        [[-0.8, 1.7, 0xc91a09], [2.2, 1.55, 0x0055bf], [-3.6, 1.2, 0xf2cd37]].forEach(function (p) {
            var person = new T.Group();
            brickBox(0.12, 0.32, 0.12, 0x1b2a34, -0.08, 0.16, 0, person, false);
            brickBox(0.12, 0.32, 0.12, 0x1b2a34, 0.08, 0.16, 0, person, false);
            brickBox(0.34, 0.3, 0.2, p[2], 0, 0.46, 0, person);
            var head = new T.Mesh(new T.CylinderGeometry(0.12, 0.12, 0.16, 10), brickMat(0xf2cd37));
            head.position.y = 0.72;
            person.add(head);
            person.position.set(p[0], 0, p[1]);
            scene.add(person);
        });
        var ch = new T.Group();
        brickBox(2.6, 0.12, 0.9, 0xf2f2ee, 0, 0.06, 0, ch, false);
        var heights = [0.7, 1.15, 0.48, 1.65];
        var colors = [0x0055bf, 0x237841, 0xf2cd37, 0xc91a09];
        var names = ['a', 'the', 'on', 'mat'];
        bars = heights.map(function (h, i) {
            var b = brickBox(0.36, h, 0.36, colors[i], -0.9 + i * 0.6, h / 2 + 0.12, 0, ch);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            b.position.y = 0.16;
            return b;
        });
        chart = ch;
        ch.position.set(1.85, 0, 0.45);
        scene.add(ch);
        trackDrop(ch, 0, 2.4, 0.9);
        hero = phone;
    }
    function buildGlass(scene, renderer) {
        scene.background = new T.Color(0x07080d);
        if (T.NoToneMapping != null) renderer.toneMapping = T.NoToneMapping;
        renderer.toneMappingExposure = 1;
        var env = bakeGlassEnv(renderer);
        if (env) scene.environment = env;
        var floor = new T.Mesh(new T.CircleGeometry(7.2, 48), new T.MeshStandardMaterial({
            color: srgb(0x090b10), metalness: 1, roughness: 0.2, envMap: env || null
        }));
        floor.rotation.x = -Math.PI / 2;
        floor.receiveShadow = true;
        scene.add(floor);
        function pane(w, h, x, y, z, hex) {
            var m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: hex }));
            m.position.set(x, y, z);
            m.lookAt(0, 0.8, 0);
            scene.add(m);
            return m;
        }
        pane(0.14, 2.5, -2.5, 1.45, -1.5, 0xf4f7ff);
        pane(0.14, 2.5, 2.5, 1.45, -1.5, 0xf4f7ff);
        pane(3.3, 0.12, 0, 2.65, -2.3, 0xffffff);
        sweepLight = pane(0.18, 2.3, 0, 1.55, 3.1, 0xfff4e4);
        causticRing = new T.Mesh(new T.RingGeometry(0.32, 0.46, 40), new T.MeshBasicMaterial({
            color: 0x8ec8ff, transparent: true, opacity: 0.5, side: T.DoubleSide, depthWrite: false
        }));
        causticRing.rotation.x = -Math.PI / 2;
        causticRing.position.y = 0.02;
        scene.add(causticRing);
        function part(obj, x, y, z, ex, ey, ez, spin) {
            obj.position.set(x, y, z);
            scene.add(obj);
            glassParts.push({ obj: obj, home: { x: x, y: y, z: z }, explode: { x: ex, y: ey, z: ez }, spin: spin || 0 });
            return obj;
        }
        var shell = new T.Mesh(new T.BoxGeometry(1.05, 1.85, 0.38), glassMaterial(0xd5e8ff, 0.03, 0.55));
        part(shell, 0, 1.15, 0.2, 0, 0.4, 0.85, 0.25);
        phone = shell;
        part(new T.Mesh(new T.BoxGeometry(1.7, 0.14, 1.05), frostedMaterial(0xe6eef6)), 0, 0.1, 0, 0, -0.2, 0, 0);
        part(new T.Mesh(new T.BoxGeometry(0.2, 0.85, 0.08), new T.MeshStandardMaterial({
            color: srgb(0xd5e8ff), emissive: srgb(0x8ec5ff), emissiveIntensity: 1.7, roughness: 0.3
        })), 0, 1.15, 0.02, 0, 0.15, -0.4, 0);
        var house = new T.Group();
        var hw = new T.Mesh(new T.BoxGeometry(0.72, 0.48, 0.52), glassMaterial(0xffffff, 0.04, 0.35));
        hw.position.y = 0.24;
        house.add(hw);
        var hr = new T.Mesh(new T.ConeGeometry(0.46, 0.28, 4), glassMaterial(0xffe4cc, 0.05, 0.25));
        hr.position.y = 0.58;
        hr.rotation.y = Math.PI / 4;
        house.add(hr);
        part(house, -1.4, 0.16, -0.15, -1.15, 0.75, -0.45, 0.4);
        car = new T.Group();
        var body = new T.Mesh(new T.BoxGeometry(1.15, 0.28, 0.46), metalMaterial(0xd5dee8, 0.16));
        body.position.y = 0.24;
        car.add(body);
        var cab = new T.Mesh(new T.BoxGeometry(0.52, 0.24, 0.38), glassMaterial(0xffffff, 0.02, 0.22));
        cab.position.set(-0.05, 0.46, 0);
        car.add(cab);
        part(car, 1.35, 0.12, 0.1, 1.2, 0.6, 0.4, -0.35);
        part(new T.Mesh(new T.BoxGeometry(0.42, 1.25, 0.42), glassMaterial(0xe4eefc, 0.05, 0.4)), 0.15, 0.7, -1.2, 0.25, 1.05, -0.95, 0.3);
        var tree = new T.Group();
        var trunk = new T.Mesh(new T.CylinderGeometry(0.06, 0.08, 0.36, 6), metalMaterial(0x8d7862, 0.4));
        trunk.position.y = 0.18;
        tree.add(trunk);
        var leaf = new T.Mesh(new T.ConeGeometry(0.22, 0.42, 6), glassMaterial(0xb6f0c6, 0.08, 0.28));
        leaf.position.y = 0.52;
        tree.add(leaf);
        part(tree, -0.15, 0.02, 1.15, -0.25, 0.45, 0.95, 0.2);
        var ch = new T.Group();
        var heights = [0.42, 0.68, 0.32, 1.02];
        var names = ['a', 'the', 'on', 'mat'];
        bars = heights.map(function (h, i) {
            var b = new T.Mesh(new T.BoxGeometry(0.16, h, 0.16), new T.MeshStandardMaterial({
                color: srgb(i === 3 ? 0xf0c2a4 : 0xd5dee8),
                metalness: 0.86,
                roughness: 0.16,
                emissive: srgb(i === 3 ? 0x7eb6ff : 0x111111),
                emissiveIntensity: i === 3 ? 0.7 : 0.04
            }));
            b.position.set(-0.3 + i * 0.2, 0.04, 0);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            ch.add(b);
            return b;
        });
        chart = ch;
        part(ch, 0.9, 0.16, 0.85, 0.75, 0.9, 0.5, 0.2);
        hero = phone;
    }
    function memphisShadow(parent, x, z, rx, rz) {
        var tex = texCanvas(64, 64, function (g) {
            g.clearRect(0, 0, 64, 64);
            g.fillStyle = 'rgba(78, 52, 130, 0.9)';
            for (var y = 2; y < 64; y += 8) {
                for (var x0 = (y / 8 % 2) * 4; x0 < 64; x0 += 8) {
                    g.beginPath();
                    g.arc(x0 + 2, y, 2.1, 0, Math.PI * 2);
                    g.fill();
                }
            }
        });
        var geo = new T.CircleGeometry(1, 18);
        geo.rotateX(-Math.PI / 2);
        var m = new T.Mesh(geo, new T.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }));
        m.position.set(x + 0.22, 0.16, z + 0.14);
        m.scale.set(rx, 1, rz);
        parent.add(m);
    }
    function memphisBox(w, h, d, hex, x, y, z, parent) {
        var m = flatBox(w, h, d, hex, x, y, z, parent, 0xfffcf6, 0.28);
        var o = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshBasicMaterial({ color: srgb(0x25214a), side: T.BackSide }));
        o.scale.set(1.045, 1.045, 1.045);
        m.add(o);
        return m;
    }
    function buildMemphis(scene) {
        scene.background = new T.Color(0x5edfb0);
        var ground = new T.Mesh(new T.BoxGeometry(12, 0.16, 8.2), new T.MeshBasicMaterial({
            map: texCanvas(256, 256, function (g) {
                g.fillStyle = '#5EDFB0';
                g.fillRect(0, 0, 256, 256);
                g.fillStyle = '#FFD234';
                g.fillRect(78, 78, 100, 100);
                g.fillStyle = '#FF7EB3';
                for (var i = 0; i < 18; i++) {
                    g.beginPath();
                    g.arc(90 + (i * 19) % 80, 90 + (i * 23) % 80, 4, 0, Math.PI * 2);
                    g.fill();
                }
                g.fillStyle = '#5CC8FF';
                g.fillRect(0, 188, 256, 68);
                g.strokeStyle = '#25214A';
                g.lineWidth = 3;
                g.beginPath();
                for (var x = 0; x < 256; x += 10) g.lineTo(x, 188 + (x / 10 % 2) * 8);
                g.stroke();
            })
        }));
        ground.position.y = 0.08;
        scene.add(ground);
        function tree(x, z, hex) {
            var g = new T.Group();
            memphisBox(0.16, 0.46, 0.16, 0x6b4630, 0, 0.38, 0, g);
            var lobe = new T.Mesh(new T.SphereGeometry(0.36, 8, 6), basicMat(hex));
            lobe.position.y = 0.78;
            g.add(lobe);
            var sun = new T.Mesh(new T.SphereGeometry(0.18, 8, 6), basicMat(0xd8f7a4));
            sun.position.set(0.16, 0.92, 0.08);
            g.add(sun);
            var o = new T.Mesh(new T.SphereGeometry(0.36, 8, 6), new T.MeshBasicMaterial({ color: srgb(0x25214a), side: T.BackSide }));
            o.scale.setScalar(1.06);
            o.position.copy(lobe.position);
            g.add(o);
            g.position.set(x, 0.16, z);
            scene.add(g);
            sway.push({ obj: g, phase: x + z, amt: 0.05 });
            memphisShadow(scene, x, z, 0.42, 0.32);
        }
        var house = new T.Group();
        memphisBox(1.35, 0.85, 1.1, 0xff9c6b, 0, 0.58, 0, house);
        memphisBox(1.5, 0.16, 1.25, 0xff5a5f, 0, 1.08, 0, house);
        memphisBox(0.26, 0.4, 0.08, 0x25214a, 0, 0.36, 0.58, house);
        memphisBox(0.22, 0.2, 0.06, 0xffd36e, -0.36, 0.7, 0.58, house);
        memphisBox(0.22, 0.2, 0.06, 0xffd36e, 0.36, 0.7, 0.58, house);
        house.position.set(-1.7, 0.16, -0.8);
        scene.add(house);
        memphisShadow(scene, -1.7, -0.8, 0.8, 0.6);
        var tower = new T.Group();
        memphisBox(0.7, 1.55, 0.7, 0x2f5bff, 0, 0.94, 0, tower);
        memphisBox(0.5, 0.28, 0.5, 0xb9a0ff, 0, 1.8, 0, tower);
        for (var wi = 0; wi < 3; wi++) memphisBox(0.16, 0.16, 0.06, 0xffd36e, 0, 0.5 + wi * 0.38, 0.38, tower);
        tower.position.set(1.7, 0.16, -1.3);
        scene.add(tower);
        memphisShadow(scene, 1.7, -1.3, 0.45, 0.4);
        car = new T.Group();
        memphisBox(1.35, 0.32, 0.55, 0xff7eb3, 0, 0.32, 0, car);
        memphisBox(0.62, 0.26, 0.48, 0xfffcf6, -0.05, 0.56, 0, car);
        car.position.set(-0.2, 0.16, 1.15);
        scene.add(car);
        memphisShadow(scene, -0.2, 1.15, 0.7, 0.35);
        tree(-3.1, 0.4, 0x2fcb7a);
        tree(2.8, 0.2, 0x5edfb0);
        tree(0.3, -2.2, 0x2fcb7a);
        phone = new T.Group();
        memphisBox(0.55, 1.15, 0.16, 0x25214a, 0, 0.74, 0, phone);
        memphisBox(0.4, 0.82, 0.06, 0x5cc8ff, 0, 0.78, 0.1, phone);
        phone.position.set(-3.15, 0.16, 1.35);
        scene.add(phone);
        [[1.4, 1.5, 0xff5a5f], [2.2, 1.35, 0x2f5bff], [-1.1, 1.85, 0xffd234]].forEach(function (p, i) {
            var person = new T.Group();
            memphisBox(0.16, 0.28, 0.1, p[2], 0, 0.3, 0, person);
            var head = new T.Mesh(new T.SphereGeometry(0.08, 8, 6), basicMat(0xf0c9a0));
            head.position.y = 0.52;
            person.add(head);
            person.position.set(p[0], 0.16, p[1]);
            person.scale.setScalar(0.85);
            scene.add(person);
            walkers.push({ obj: person, baseX: p[0], phase: i * 1.3 });
        });
        var ch = new T.Group();
        memphisBox(2.4, 0.1, 0.7, 0xfffcf6, 0, 0.2, 0, ch);
        var heights = [0.55, 0.9, 0.4, 1.35];
        var cols = [0x5cc8ff, 0x2fcb7a, 0xffd234, 0xff5a5f];
        var names = ['a', 'the', 'on', 'mat'];
        bars = heights.map(function (h, i) {
            var b = memphisBox(0.32, h, 0.32, cols[i], -0.8 + i * 0.52, h / 2 + 0.25, 0, ch);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            b.position.y = 0.28;
            return b;
        });
        chart = ch;
        ch.position.set(1.15, 0.16, 0.35);
        scene.add(ch);
        hero = phone;
    }
    function buildIso(scene) {
        scene.background = new T.Color(0xf1e8d8);
        var ground = new T.Mesh(new T.BoxGeometry(28, 0.12, 28), new T.MeshBasicMaterial({
            color: srgb(0xf1e8d8),
            map: texCanvas(256, 256, function (g) {
                g.fillStyle = '#F1E8D8';
                g.fillRect(0, 0, 256, 256);
                g.strokeStyle = 'rgba(90,70,50,0.18)';
                g.lineWidth = 2;
                for (var i = 0; i <= 256; i += 32) {
                    g.beginPath(); g.moveTo(i, 0); g.lineTo(i, 256); g.stroke();
                    g.beginPath(); g.moveTo(0, i); g.lineTo(256, i); g.stroke();
                }
                g.strokeStyle = '#D0573A';
                g.lineWidth = 8;
                g.beginPath(); g.moveTo(20, 150); g.lineTo(230, 150); g.stroke();
            })
        }));
        ground.position.y = -0.06;
        scene.add(ground);
        function isoBox(w, h, d, hex, x, y, z, parent) {
            return flatBox(w, h, d, hex, x, y, z, parent, 0xf1e8d8, 0.35);
        }
        var house = new T.Group();
        isoBox(1.5, 0.9, 1.2, 0xf2e5ce, 0, 0.45, 0, house);
        var lid = new T.Group();
        lid.position.set(0, 0.9, -0.6);
        var roof = isoBox(1.62, 0.1, 1.28, 0xd0573a, 0, 0.05, 0.64, lid);
        house.add(lid);
        lids.push({ obj: lid, delay: 2.1, dur: 3.4 });
        isoBox(0.28, 0.42, 0.06, 0x2a2e29, 0, 0.28, 0.62, house);
        isoBox(0.24, 0.2, 0.05, 0xe2ae3a, -0.4, 0.62, 0.62, house);
        isoBox(0.24, 0.2, 0.05, 0xe2ae3a, 0.4, 0.62, 0.62, house);
        house.position.set(-1.8, 0, -0.6);
        scene.add(house);
        var tower = new T.Group();
        isoBox(0.85, 1.7, 0.85, 0x3d6b59, 0, 0.85, 0, tower);
        isoBox(0.95, 0.1, 0.95, 0xa7c2b2, 0, 1.72, 0, tower);
        for (var wi = 0; wi < 3; wi++) isoBox(0.16, 0.18, 0.05, 0xe2ae3a, 0, 0.45 + wi * 0.4, 0.45, tower);
        tower.position.set(2.0, 0, -1.4);
        scene.add(tower);
        car = new T.Group();
        isoBox(1.45, 0.32, 0.58, 0x3d6b59, 0, 0.28, 0, car);
        isoBox(0.62, 0.24, 0.5, 0xa7c2b2, -0.05, 0.52, 0, car);
        [[-0.42, -0.24], [-0.42, 0.24], [0.46, -0.24], [0.46, 0.24]].forEach(function (p) {
            isoBox(0.18, 0.18, 0.1, 0x2a2e29, p[0], 0.1, p[1], car);
        });
        car.position.set(0.2, 0, 1.35);
        scene.add(car);
        [[-3.2, 0.8], [3.1, 0.4], [-0.4, -2.4]].forEach(function (p, i) {
            var tree = new T.Group();
            isoBox(0.16, 0.5, 0.16, 0x6b4b32, 0, 0.25, 0, tree);
            var crown = new T.Mesh(new T.CylinderGeometry(0.34, 0.4, 0.55, 6), new T.MeshBasicMaterial({ color: srgb(i % 2 ? 0x3d6b59 : 0x6a8f55) }));
            crown.position.y = 0.72;
            tree.add(crown);
            tree.position.set(p[0], 0, p[1]);
            scene.add(tree);
        });
        phone = new T.Group();
        isoBox(0.5, 1.2, 0.14, 0x2a2e29, 0, 0.6, 0, phone);
        isoBox(0.36, 0.86, 0.05, 0xe2ae3a, 0, 0.66, 0.08, phone);
        phone.position.set(-3.3, 0, 1.5);
        scene.add(phone);
        var tops = [0xc4a15a, 0x8aa0b2, 0x9a8eaa, 0xd8c7a4];
        tops.forEach(function (shirt, i) {
            var person = new T.Group();
            isoBox(0.28, 0.4, 0.14, shirt, 0, 0.62, 0, person);
            var head = new T.Mesh(new T.SphereGeometry(0.11, 10, 8), basicMat(0x2a2e29));
            head.position.y = 0.92;
            person.add(head);
            var legGeo = new T.BoxGeometry(0.08, 0.34, 0.08);
            legGeo.translate(0, -0.17, 0);
            var legMat = toneMaterials(0x3a403c, 0xf1e8d8, 0.35);
            var legL = new T.Mesh(legGeo, legMat);
            var legR = new T.Mesh(legGeo, legMat);
            legL.position.set(-0.07, 0.4, 0);
            legR.position.set(0.07, 0.4, 0);
            person.add(legL);
            person.add(legR);
            var bx = -0.4 + i * 0.7;
            person.position.set(bx, 0, 2.35);
            scene.add(person);
            walkers.push({ obj: person, baseX: bx, phase: i * 0.8, legL: legL, legR: legR });
        });
        var ch = new T.Group();
        var heights = [0.45, 0.75, 0.32, 1.15];
        var names = ['a', 'the', 'on', 'mat'];
        bars = heights.map(function (h, i) {
            var color = i === 3 ? 0xd0573a : 0x3d6b59;
            var b = isoBox(0.32, h, 0.32, color, -0.7 + i * 0.5, h / 2, 0, ch);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            b.position.y = 0.04;
            return b;
        });
        chart = ch;
        ch.position.set(1.3, 0, 2.5);
        scene.add(ch);
        hero = house;
    }
    function crayonHouse(parent, x, z, wall, roof) {
        var g = new T.Group();
        var body = new T.Mesh(new T.BoxGeometry(1.45, 1.0, 1.15), basicMat(wall));
        body.position.y = 0.5;
        g.add(body);
        var shape = new T.Shape();
        shape.moveTo(-0.82, 0);
        shape.lineTo(0.82, 0);
        shape.lineTo(0, 0.72);
        shape.closePath();
        var geo = new T.ExtrudeGeometry(shape, { depth: 1.25, bevelEnabled: false });
        geo.translate(0, 0, -0.62);
        var top = new T.Mesh(geo, basicMat(roof));
        top.position.y = 1.0;
        g.add(top);
        var door = new T.Mesh(new T.BoxGeometry(0.28, 0.46, 0.08), basicMat(0x6b4630));
        door.position.set(0, 0.28, 0.6);
        g.add(door);
        g.position.set(x, 0, z);
        parent.add(g);
        return g;
    }
    function buildCrayon(scene) {
        scene.background = new T.Color(0xd7ecff);
        var ground = new T.Mesh(new T.BoxGeometry(28, 0.2, 28), basicMat(0xb7e38a));
        ground.position.y = -0.1;
        scene.add(ground);
        var hill = new T.Mesh(new T.SphereGeometry(2.4, 12, 8), basicMat(0x8ecf6a));
        hill.scale.y = 0.35;
        hill.position.set(-5.2, -0.3, -7);
        scene.add(hill);
        crayonHouse(scene, -2.2, -1.6, 0xf2d7b0, 0xd05a48);
        crayonHouse(scene, 2.4, -3.2, 0xf6efe2, 0x7a4e8a);
        var tower = new T.Mesh(new T.BoxGeometry(0.9, 2.1, 0.9), basicMat(0xe0a15a));
        tower.position.set(0.2, 1.05, -6.4);
        scene.add(tower);
        for (var wi = 0; wi < 3; wi++) {
            var win = new T.Mesh(new T.BoxGeometry(0.22, 0.22, 0.06), basicMat(0xf2d34a));
            win.position.set(0.2, 0.5 + wi * 0.5, -5.92);
            scene.add(win);
        }
        car = new T.Group();
        var body = new T.Mesh(new T.BoxGeometry(1.5, 0.4, 0.7), basicMat(0xd05a48));
        body.position.y = 0.32;
        car.add(body);
        var cab = new T.Mesh(new T.BoxGeometry(0.7, 0.32, 0.6), basicMat(0xf6efe2));
        cab.position.set(-0.05, 0.62, 0);
        car.add(cab);
        car.position.set(1.6, 0, -0.4);
        scene.add(car);
        [[-3.4, 0.6], [3.3, -1.1], [-1.2, -4.4], [2.8, -5.5]].forEach(function (p, i) {
            var tree = new T.Group();
            var trunk = new T.Mesh(new T.CylinderGeometry(0.08, 0.1, 0.7, 6), basicMat(0xb07a4a));
            trunk.position.y = 0.35;
            tree.add(trunk);
            var crown = new T.Mesh(new T.SphereGeometry(0.46, 10, 8), basicMat(i % 2 ? 0x5ea344 : 0x6a8f3a));
            crown.position.y = 0.95;
            crown.scale.y = 0.82;
            tree.add(crown);
            tree.position.set(p[0], 0, p[1]);
            scene.add(tree);
            sway.push({ obj: tree, phase: i, amt: 0.06 });
        });
        phone = new T.Group();
        var slab = new T.Mesh(new T.BoxGeometry(0.7, 1.35, 0.16), basicMat(0x3a2a6a));
        slab.position.y = 0.7;
        phone.add(slab);
        var screen = new T.Mesh(new T.BoxGeometry(0.5, 0.9, 0.04), basicMat(0xf2d34a));
        screen.position.set(0, 0.74, 0.09);
        phone.add(screen);
        phone.position.set(-3.6, 0, -3.4);
        scene.add(phone);
        var person = new T.Group();
        var torso = new T.Mesh(new T.BoxGeometry(0.4, 0.5, 0.24), basicMat(0xe57aa0));
        torso.position.y = 0.55;
        person.add(torso);
        var head = new T.Mesh(new T.SphereGeometry(0.28, 12, 10), basicMat(0xf2c7a5));
        head.position.y = 1.12;
        person.add(head);
        crayonFaces.push(head);
        var armGeo = new T.CylinderGeometry(0.06, 0.06, 0.4, 6);
        var armL = new T.Mesh(armGeo, basicMat(0xf2c7a5));
        var armR = new T.Mesh(armGeo, basicMat(0xf2c7a5));
        armL.position.set(-0.28, 0.55, 0);
        armR.position.set(0.28, 0.55, 0);
        armL.rotation.z = 0.4;
        armR.rotation.z = -0.4;
        person.add(armL);
        person.add(armR);
        person.position.set(2.2, 0, 1.4);
        scene.add(person);
        var ch = new T.Group();
        var heights = [0.6, 1.0, 0.45, 1.45];
        var cols = [0x7a4e8a, 0x5ea344, 0xf2d34a, 0xd05a48];
        var names = ['a', 'the', 'on', 'mat'];
        bars = heights.map(function (h, i) {
            var b = new T.Mesh(new T.BoxGeometry(0.36, h, 0.36), basicMat(cols[i]));
            b.position.set(-0.7 + i * 0.5, h / 2, 0);
            b.userData.full = h;
            b.userData.label = names[i];
            b.scale.y = 0.04;
            b.position.y = 0.04;
            ch.add(b);
            return b;
        });
        chart = ch;
        ch.position.set(-0.4, 0, 1.8);
        scene.add(ch);
        hero = phone;
    }
    function organicPath(ctx, grow) {
        var cx = 960, cy = 410;
        var rx = 860 * Math.max(0.05, grow);
        var ry = 350 * Math.max(0.05, grow);
        ctx.beginPath();
        var n = 72;
        for (var i = 0; i <= n; i++) {
            var a = (i / n) * Math.PI * 2;
            var wob = 1 + 0.04 * Math.sin(a * 3) + 0.025 * Math.sin(a * 5 + 0.7);
            var x = cx + Math.cos(a) * rx * wob;
            var y = cy + Math.sin(a) * ry * wob;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.closePath();
        return { cx: cx, cy: cy, rx: rx, ry: ry };
    }
    function memphisComposite(ctx, gl, t) {
        var grow = ease(t, 0.15, 1.7);
        var frame = null;
        ctx.save();
        frame = organicPath(ctx, grow);
        ctx.save();
        ctx.clip();
        ctx.drawImage(gl, 0, 0, 1920, 1080);
        ctx.restore();
        organicPath(ctx, grow);
        ctx.strokeStyle = 'rgba(37,33,74,0.45)';
        ctx.lineWidth = 10;
        ctx.stroke();
        ctx.fillStyle = 'rgba(70,48,24,0.55)';
        for (var k = 0; k < 220; k++) {
            var a2 = hash01(k + 1.5) * Math.PI * 2;
            var rad = 0.9 + hash01(k + 4) * 0.12;
            ctx.fillRect(frame.cx + Math.cos(a2) * frame.rx * rad, frame.cy + Math.sin(a2) * frame.ry * rad, 2, 2);
        }
        ctx.restore();
    }
    function crayonPass(ctx, gl, t) {
        var slot = Math.floor(t * 12);
        if (!pack.crayonCanvas || pack.crayonSlot !== slot) {
            pack.crayonSlot = slot;
            var c = pack.crayonCanvas || document.createElement('canvas');
            pack.crayonCanvas = c;
            c.width = 1920;
            c.height = 1080;
            var g = c.getContext('2d');
            g.fillStyle = '#f6efe2';
            g.fillRect(0, 0, 1920, 1080);
            g.fillStyle = 'rgba(90,60,30,0.06)';
            for (var i = 0; i < 1600; i++) g.fillRect(Math.floor(hash01(i + 3) * 1920), Math.floor(hash01(i + 8) * 1080), 2, 2);
            var sw = 240, sh = 135;
            var sample = document.createElement('canvas');
            sample.width = sw;
            sample.height = sh;
            var sg = sample.getContext('2d');
            sg.drawImage(gl, 0, 0, sw, sh);
            var img = sg.getImageData(0, 0, sw, sh).data;
            function pix(x, y) {
                var k = (y * sw + x) * 4;
                return [img[k], img[k + 1], img[k + 2]];
            }
            var step = 3;
            for (var y = 1; y < sh - 1; y += step) {
                for (var x = 1; x < sw - 1; x += step) {
                    var col = pix(x, y);
                    var cx = (x + 0.5) / sw * 1920;
                    var cy = (y + 0.5) / sh * 1080;
                    if (cx < 1000 && cy < 300) continue;
                    var sky = col[2] > col[0] + 8 && col[0] > 165 && col[1] > 185;
                    if (hash01(x * 5 + y * 11) < 0.1) continue;
                    var ang = (hash01(x * 13 + y * 7) - 0.5) * 0.9 + 0.35;
                    var len = 14 + hash01(x * 3 + y) * 20;
                    g.strokeStyle = 'rgba(' + col[0] + ',' + col[1] + ',' + col[2] + ',' + (sky ? 0.28 : 0.78) + ')';
                    g.lineWidth = sky ? 2.2 : 5.5;
                    g.lineCap = 'round';
                    g.beginPath();
                    var dx = Math.cos(ang) * len;
                    var dy = Math.sin(ang) * len;
                    var bow = (hash01(x + y * 17) - 0.5) * 10;
                    g.moveTo(cx - dx, cy - dy);
                    g.quadraticCurveTo(cx + bow, cy - bow, cx + dx * 1.05, cy + dy);
                    g.stroke();
                    var n = pix(Math.min(sw - 1, x + step), y);
                    var d = (col[0] - n[0]) * (col[0] - n[0]) + (col[1] - n[1]) * (col[1] - n[1]) + (col[2] - n[2]) * (col[2] - n[2]);
                    if (d > 2600) {
                        g.strokeStyle = 'rgba(58,42,106,0.9)';
                        g.lineWidth = 3.2;
                        g.beginPath();
                        var jx = (hash01(x * 19 + y) - 0.5) * 7;
                        g.moveTo(cx - 9 + jx, cy - 6);
                        g.quadraticCurveTo(cx + jx, cy, cx + 8, cy + 8 - jx);
                        g.stroke();
                    }
                }
            }
            if (pack.aimCam) {
                crayonFaces.forEach(function (head) {
                    var p = new T.Vector3();
                    head.getWorldPosition(p);
                    p.project(pack.aimCam);
                    if (p.z > 1) return;
                    var sx = (p.x * 0.5 + 0.5) * 1920;
                    var sy = (-p.y * 0.5 + 0.5) * 1080;
                    g.fillStyle = '#3a2a6a';
                    g.beginPath(); g.arc(sx - 10, sy - 4, 4, 0, Math.PI * 2); g.fill();
                    g.beginPath(); g.arc(sx + 12, sy - 4, 4, 0, Math.PI * 2); g.fill();
                    g.strokeStyle = '#3a2a6a';
                    g.lineWidth = 2;
                    g.beginPath();
                    g.arc(sx + 1, sy + 8, 8, 0.2, Math.PI - 0.2);
                    g.stroke();
                });
            }
        }
        ctx.drawImage(pack.crayonCanvas, 0, 0, 1920, 1080);
    }
    function drawMiniatureType(ctx, t) {
        var f = focusAt(t);
        var head = 92;
        var body = 52;
        var mx = 1920 * 0.06;
        var my = 1080 * 0.06;
        var ink = '#2a2e29';
        var shadow = 'rgba(241,232,216,0.94)';
        if (LOOK === 'glass-product') { ink = '#f4f7fb'; shadow = 'rgba(0,0,0,0.8)'; }
        else if (LOOK === 'brick-toy') { ink = '#f7f4ee'; shadow = 'rgba(0,0,0,0.35)'; }
        else if (LOOK === 'crayon-world') { ink = '#3a2a6a'; shadow = 'rgba(246,239,226,0)'; }
        else if (LOOK === 'memphis-diorama') { ink = '#25214a'; shadow = 'rgba(255,252,246,0.95)'; }
        var yTop = LOOK === 'memphis-diorama' ? (1080 - my - head - body - 28) : my;
        ctx.save();
        ctx.textBaseline = 'top';
        ctx.textAlign = 'left';
        ctx.fillStyle = ink;
        ctx.shadowColor = shadow;
        ctx.shadowBlur = LOOK === 'crayon-world' ? 0 : 8;
        if (LOOK === 'glass-product' && pack && pack.gl) {
            ctx.save();
            ctx.shadowBlur = 0;
            try { ctx.filter = 'blur(18px) brightness(1.35)'; } catch (e) { ctx.filter = 'none'; }
            ctx.drawImage(pack.gl, 70, 36, 980, 250, 70, 36, 980, 250);
            ctx.filter = 'none';
            ctx.fillStyle = 'rgba(236,240,246,0.3)';
            roundBox(ctx, 86, 48, 900, 220, 18);
            ctx.fill();
            ctx.strokeStyle = 'rgba(142,200,255,0.9)';
            ctx.lineWidth = 3;
            ctx.beginPath();
            ctx.moveTo(100, 52);
            ctx.lineTo(960, 52);
            ctx.stroke();
            ctx.restore();
            ctx.fillStyle = ink;
        }
        if (LOOK === 'memphis-diorama') {
            ctx.save();
            ctx.shadowBlur = 0;
            ctx.fillStyle = '#FFD234';
            ctx.beginPath(); ctx.arc(mx + 12, yTop - 26, 8, 0, Math.PI * 2); ctx.fill();
            ctx.fillStyle = '#FF7EB3';
            ctx.beginPath();
            ctx.moveTo(mx + 40, yTop - 40);
            ctx.lineTo(mx + 54, yTop - 16);
            ctx.lineTo(mx + 26, yTop - 16);
            ctx.fill();
            ctx.strokeStyle = '#2F5BFF';
            ctx.lineWidth = 3;
            ctx.beginPath();
            ctx.moveTo(mx + 66, yTop - 18);
            ctx.lineTo(mx + 76, yTop - 36);
            ctx.lineTo(mx + 86, yTop - 18);
            ctx.lineTo(mx + 96, yTop - 36);
            ctx.stroke();
            ctx.restore();
            ctx.fillStyle = ink;
        }
        function title(text, x, y, size) {
            ctx.font = '700 ' + size + 'px Kalam, cursive';
            if ('letterSpacing' in ctx) ctx.letterSpacing = LOOK === 'glass-product' ? '0.12em' : '0px';
            if (x < mx) x = mx;
            if (y < my) y = my;
            var width = ctx.measureText(text).width;
            var bottom = 1080 - my;
            if (y + size > bottom) y = bottom - size;
            if (LOOK === 'brick-toy') {
                ctx.save();
                ctx.shadowBlur = 0;
                if ('letterSpacing' in ctx) ctx.letterSpacing = '0px';
                ctx.fillStyle = 'rgba(27,42,52,0.92)';
                var pw = ctx.measureText(text).width;
                roundBox(ctx, x - 16, y - 8, pw + 32, size + 16, 16);
                ctx.fill();
                ctx.restore();
                ctx.fillStyle = ink;
                ctx.font = '700 ' + size + 'px Kalam, cursive';
                if ('letterSpacing' in ctx) ctx.letterSpacing = '0px';
            }
            if (LOOK === 'crayon-world') {
                ctx.save();
                ctx.shadowBlur = 0;
                ctx.fillStyle = '#f6efe2';
                ctx.fillRect(x - 14, y - 8, width + 28, size + 14);
                ctx.restore();
                ctx.fillStyle = ink;
                ctx.font = '700 ' + size + 'px Kalam, cursive';
            }
            ctx.fillText(text, x, y);
        }
        var stackWords = LOOK !== 'memphis-diorama' && LOOK !== 'crayon-world';
        if (f.reveal > 0.55) {
            title('Next token', mx, yTop, head);
            if (LOOK === 'memphis-diorama') title('The scores', mx, yTop + head + 8, body);
            else title('The scores', 1160, yTop, head);
        } else if (f.travel < 0.45) {
            title('Next token', mx, yTop, head);
            title('Reads the prompt', mx, yTop + 108, body);
            if (stackWords) {
                ['The', 'cat', 'sat', 'on'].forEach(function (word, i) {
                    title(word, mx, yTop + 186 + i * 58, body);
                });
            }
        } else {
            title('The scores', mx, yTop, head);
            title('Taller bar wins', mx, yTop + 108, body);
        }
        if ((f.travel >= 0.45 || f.reveal > 0.5) && LOOK !== 'crayon-world') labelUnderBars(ctx, pack.aimCam);
        if (LOOK === 'isometric-picture-book' && pack && pack.aimCam) floorPhrase(ctx, pack.aimCam, f);
        ctx.restore();
    }
    function floorPhrase(ctx, cam, f) {
        var word = f.travel < 0.45 ? 'token' : 'score';
        var p = new T.Vector3(-2.35, 0.08, 2.15).project(cam);
        if (p.z > 1) return;
        var x = (p.x * 0.5 + 0.5) * 1920;
        var y = (-p.y * 0.5 + 0.5) * 1080;
        ctx.save();
        ctx.font = '700 64px Kalam, cursive';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'top';
        ctx.shadowBlur = 0;
        var width = ctx.measureText(word).width;
        var mx = 1920 * 0.06, my = 1080 * 0.06;
        if (x < mx) x = mx;
        if (y < my) y = my;
        if (x + width > 1920 - mx) x = 1920 - mx - width;
        if (y + 64 > 1080 - my) y = 1080 - my - 64;
        ctx.lineWidth = 8;
        ctx.strokeStyle = 'rgba(241,232,216,0.96)';
        ctx.strokeText(word, x, y);
        var leadText = word.slice(0, -1);
        ctx.fillStyle = '#2a2e29';
        ctx.fillText(leadText, x, y);
        ctx.fillStyle = '#d0573a';
        ctx.fillText(word.slice(-1), x + ctx.measureText(leadText).width, y);
        ctx.restore();
    }

    function makeRenderer() {
        var renderer = new T.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true });
        renderer.setSize(1920, 1080, false);
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = T.PCFSoftShadowMap;
        // r149 reads outputEncoding. SRGBColorSpace exists, outputColorSpace does not.
        if (T.sRGBEncoding) renderer.outputEncoding = T.sRGBEncoding;
        if (T.ACESFilmicToneMapping != null) {
            renderer.toneMapping = T.ACESFilmicToneMapping;
            renderer.toneMappingExposure = LOOK === 'model-world' ? 0.95 : 1.1;
        }
        return renderer;
    }
    function addLights(scene) {
        var key = new T.DirectionalLight(0xfff1dc, 2.7);
        key.position.set(-6, 12, 7);
        key.castShadow = true;
        key.shadow.mapSize.set(2048, 2048);
        key.shadow.camera.near = 0.4;
        key.shadow.camera.far = 36;
        key.shadow.camera.left = -12;
        key.shadow.camera.right = 12;
        key.shadow.camera.top = 12;
        key.shadow.camera.bottom = -12;
        key.shadow.bias = -0.0008;
        if ('normalBias' in key.shadow) key.shadow.normalBias = 0.02;
        scene.add(key);
        if (LOOK === 'model-world') {
            // A soft warm key from the upper left and a bright sky fill: an architect's model
            // under studio light, shadows soft and light.
            key.color = new T.Color(0xfff3e2);
            key.intensity = 2.5;
            key.position.set(-7, 14, 9);
            scene.add(new T.HemisphereLight(0xfffaf0, 0xb9a47e, 0.55));
            scene.add(new T.AmbientLight(0xffffff, 0.05));
            return key;
        }
        var hemiSky = LOOK === 'island' ? 0x8eb4ff : (LOOK === 'popup' ? 0xffd7a8 : 0xb7e6ff);
        scene.add(new T.HemisphereLight(hemiSky, 0x1a120c, 0.2));
        scene.add(new T.AmbientLight(0xffffff, 0.045));
        return key;
    }

    function build() {
        glassParts = [];
        lids = [];
        sway = [];
        walkers = [];
        sweepLight = null;
        causticRing = null;
        crayonFaces = [];
        var scene = new T.Scene();
        var persp = new T.PerspectiveCamera(30, 1920 / 1080, 0.08, 80);
        var ortho = new T.OrthographicCamera(-7.2, 7.2, 4.05, -4.05, 0.1, 80);
        var renderer = makeRenderer();
        addLights(scene);
        function groundShadow(x, y, z, rx, rz) {
            var geo = new T.CircleGeometry(1, 24);
            geo.rotateX(-Math.PI / 2);
            var m = new T.Mesh(geo, new T.MeshBasicMaterial({
                color: 0x000000, transparent: true, opacity: 0.4, depthWrite: false
            }));
            m.position.set(x, y, z);
            m.scale.set(rx, 1, rz);
            m.renderOrder = 2;
            scene.add(m);
        }

        if (LOOK === 'tilt') {
            scene.background = new T.Color(0x1aa7e6);
            var ground = box(20, 0.3, 14, 0x18b84a, 0, -0.15, 0, scene);
            ground.receiveShadow = true;
            box(18, 0.05, 1.7, 0x3d4452, 0, 0.03, 0.9, scene);
            for (var dash = -6; dash <= 6; dash += 1.1) box(0.55, 0.02, 0.08, 0xfff6ea, dash, 0.07, 0.9, scene);
            phone = makePhone(scene);
            phone.position.set(-2.4, 0.84, -0.55);
            trackDrop(phone, 0.84, 0.15);
            groundShadow(-2.4, 0.035, -0.55, 0.55, 0.38);
            chips = makeChips(scene);
            chips.position.set(-3.5, 0, 1.55);
            chips.children.forEach(function (chip, i) { trackDrop(chip, 0.21, 0.8 + i * 0.28); });
            var built = makeSedan(0x1d6bff, scene);
            car = built.group;
            wheels = built.wheels;
            car.position.set(-2.6, 0, 0.85);
            trackDrop(car, 0, 1.1);
            groundShadow(-1.8, 0.035, 0.85, 1.15, 0.55);
            var house = makeHouse(0xfff3d0, 0xff3b30, scene);
            house.position.set(1.6, 0, -2.15);
            trackDrop(house, 0, 0.4);
            makeHouse(0xfff3d0, 0x1f9d55, scene).position.set(-4.2, 0, -2.0);
            makeCity(scene, false, 0xfff6ea, 0x6d7a90).position.set(4.0, 0, -2.3);
            [-3.2, -0.4, 3.2].forEach(function (x, i) { makeTree(scene, x, -2.6 + (i % 2) * 0.3); });
            [[-1.2, 1.7, 0xff3b30], [2.4, 1.8, 0x1f9d55], [3.6, 2.0, 0xffc107], [-4.6, 1.5, 0x2456d6]].forEach(function (p) {
                makePerson(scene, p[0], p[1], p[2]);
            });
            var ch = makeChart(0x14d2c8, 0xff4d1a, scene);
            chart = ch.group;
            bars = ch.bars;
            chart.position.set(3.1, 0, 0.15);
            hero = phone;
        } else if (LOOK === 'island') {
            scene.background = new T.Color(0x0c1428);
            var water = new T.Mesh(new T.CylinderGeometry(9.2, 9.2, 0.25, 28), mat(0x0b7f86, 0.28, 0.08));
            water.position.y = -0.55;
            water.receiveShadow = true;
            scene.add(water);
            [[0.2, -1.8, 0.85, 1.35], [-2.4, -1.2, 0.6, 1.05], [2.1, -1.4, 0.7, 1.2], [1.6, 1.6, 0.5, 0.85], [-2.2, 1.4, 0.45, 0.8], [-3.6, -2.3, 0.4, 0.55], [3.6, -2.0, 0.48, 0.62], [0.15, -2.9, 0.36, 0.48]].forEach(function (h) {
                var hex = new T.Mesh(new T.CylinderGeometry(h[2], h[2] + 0.18, h[3], 6), mat(h[3] > 1.05 ? 0x2f9e44 : 0x1b7a3a, 0.82, 0, true));
                hex.position.set(h[0], h[3] / 2 - 0.85, h[1]);
                hex.castShadow = true;
                hex.receiveShadow = true;
                scene.add(hex);
            });
            var pad = box(4.6, 0.12, 3.6, 0xe0a84a, 0.1, 0.42, 0.15, scene, true);
            pad.receiveShadow = true;
            phone = makePhone(scene);
            phone.position.set(-1.55, 1.35, 0.15);
            chips = makeChips(scene, true, 0xf0c14a);
            groundShadow(-1.55, 0.5, 0.15, 0.5, 0.36);
            chips.position.set(-2.85, 0.48, -1.15);
            var builtI = makeSedan(0x3d8bfd, scene);
            car = builtI.group;
            wheels = builtI.wheels;
            car.position.set(0.85, 0.48, -0.35);
            car.scale.set(0.5, 0.5, 0.5);
            makeHouse(0xfff3d0, 0xe25b2a, scene, true).position.set(2.15, 0.48, 0.85);
            var cityI = makeCity(scene, true, 0xffe8b0, 0xd08a45);
            cityI.scale.set(0.62, 0.62, 0.62);
            cityI.position.set(0.7, 0.48, -1.45);
            makeTree(scene, -2.6, -0.2, true);
            makeTree(scene, 2.4, -1.5, true);
            var warm = new T.PointLight(0xffb703, 2.4, 12, 2);
            warm.position.set(0.2, 2.2, 0.2);
            scene.add(warm);
            var chI = makeChart(0x2fbf71, 0xff5a36, scene, true);
            chart = chI.group;
            bars = chI.bars;
            chart.position.set(0.05, 0.48, 1.55);
            hero = phone;
        } else if (LOOK === 'tabletop') {
            scene.background = new T.Color(0x3b2a20);
            var table = new T.Mesh(new T.BoxGeometry(16, 0.28, 10), new T.MeshStandardMaterial({
                map: woodTex(), roughness: 0.5, metalness: 0.02, color: srgb(0xffffff)
            }));
            table.position.y = -0.14;
            table.receiveShadow = true;
            scene.add(table);
            phone = makePhone(scene);
            phone.position.set(-1.15, 0.84, 0.1);
            trackDrop(phone, 0.84, 0.2, 2.7);
            groundShadow(-1.15, 0.04, 0.1, 0.5, 0.36);
            chips = makeChips(scene, false, 0xffd56a);
            chips.position.set(-3.35, 0, 1.5);
            chips.children.forEach(function (chip, i) { trackDrop(chip, 0.21, 2.55 + i * 0.32, 1.35); });
            var builtT = makeSedan(0x2f6fe0, scene);
            car = builtT.group;
            wheels = builtT.wheels;
            car.scale.set(0.42, 0.42, 0.42);
            car.position.set(0.4, 0, -1.35);
            trackDrop(car, 0, 3.15, 1.55);
            makeHouse(0xfff8ee, 0xe25b2a, scene).position.set(-2.6, 0, -1.2);
            makeCity(scene, false, 0xfff3d6, 0xc47a3a).position.set(2.6, 0, -1.45);
            var chT = makeChart(0x2f6fe0, 0xff5a36, scene);
            chart = chT.group;
            bars = chT.bars;
            chart.position.set(1.7, 0, 0.35);
            trackDrop(chart, 0, 7.5, 2.6, 7);
            hero = phone;
        } else if (LOOK === 'popup') {
            scene.background = new T.Color(0xc47a3a);
            var sheet = new T.MeshStandardMaterial({ map: paperTex('#fff6e4'), roughness: 0.84, metalness: 0, color: srgb(0xffffff) });
            var left = addMesh(new T.BoxGeometry(3.7, 0.07, 5.0), sheet, -1.95, 0.04, 0, scene);
            var right = addMesh(new T.BoxGeometry(3.7, 0.07, 5.0), sheet, 1.95, 0.04, 0, scene);
            left.receiveShadow = true;
            right.receiveShadow = true;
            box(0.1, 0.06, 5.05, 0x3e2a1c, 0, 0.08, 0, scene);
            [[-3.78, 0], [3.78, 0]].forEach(function (edge) {
                box(0.07, 0.1, 4.55, 0xe4d7c4, edge[0], 0.02, 0, scene);
            });
            [[-3.62, -1], [3.62, 1]].forEach(function (edge) {
                var curl = new T.Mesh(new T.CylinderGeometry(0.12, 0.12, 1.4, 12, 1, false, 0, Math.PI), sheet);
                curl.rotation.z = Math.PI / 2;
                curl.rotation.y = edge[1] > 0 ? 0.75 : -0.75;
                curl.position.set(edge[0], 0.16, 0);
                curl.castShadow = true;
                scene.add(curl);
            });
            function pop(mesh, x, z, delay, scale, dur) {
                if (scale) mesh.scale.set(scale, scale, scale);
                var h = new T.Group();
                h.position.set(x, 0.08, z);
                h.add(mesh);
                var box3 = new T.Box3().setFromObject(mesh);
                mesh.position.y -= box3.min.y;
                scene.add(h);
                hinges.push({ h: h, delay: delay, dur: dur || 1.15 });
                return mesh;
            }
            phone = pop(makePhone(new T.Group()), -2.05, -0.15, 0.2, 0.92, 6.8);
            chips = pop(makeChips(new T.Group(), false, 0xffd15c), -2.35, 1.45, 2.15, 0.72, 2.3);
            var builtP = makeSedan(0xe23b2e, new T.Group());
            car = pop(builtP.group, -0.45, 0.15, 2.5, 0.4, 2.2);
            wheels = builtP.wheels;
            pop(makeHouse(0xfff6e8, 0xf0a202, new T.Group()), 1.15, -1.25, 6.9, 0.62, 3.4);
            pop(makeCity(new T.Group(), false, 0xffe08a, 0xf08a24), 2.7, -0.7, 8.2, 0.46, 2.8);
            var chP = makeChart(0x1f9d6a, 0xe23b2e, new T.Group());
            chart = pop(chP.group, 1.7, 1.05, 7.5, 0.58, 3.6);
            bars = chP.bars;
            hero = phone;
        } else if (LOOK === 'brick-toy') {
            buildBrick(scene);
        } else if (LOOK === 'glass-product') {
            buildGlass(scene, renderer);
        } else if (LOOK === 'memphis-diorama') {
            buildMemphis(scene);
        } else if (LOOK === 'isometric-picture-book') {
            buildIso(scene);
        } else if (LOOK === 'crayon-world') {
            buildCrayon(scene);
        }

        pack = { scene: scene, persp: persp, ortho: ortho, renderer: renderer, gl: renderer.domElement };
    }

    function focusAt(t) {
        var travel = ease(t, 5.2, 7.6);
        var reveal = ease(t, 16.2, 18.4);
        var spin = 0;
        var miniature = LOOK === 'brick-toy' || LOOK === 'glass-product' || LOOK === 'memphis-diorama' || LOOK === 'isometric-picture-book' || LOOK === 'crayon-world';
        if (!miniature && travel < 0.08) spin = ease(t, 0.8, 5.0) * 0.9;
        else if (!miniature && travel > 0.92 && reveal < 0.08) spin = ease(t, 8.4, 15.2) * 0.62;
        return { travel: travel, reveal: reveal, spin: spin };
    }
    function swing(eye, at, ang) {
        var dx = eye.x - at.x, dz = eye.z - at.z;
        var c = Math.cos(ang), s = Math.sin(ang);
        return { x: at.x + dx * c - dz * s, y: eye.y, z: at.z + dx * s + dz * c };
    }

    function placeCamera(t) {
        var f = focusAt(t);
        var u = f.travel;
        var r = f.reveal;
        var cam = (LOOK === 'island' || LOOK === 'isometric-picture-book') ? pack.ortho : pack.persp;
        function mix(a, b, c, k) {
            var p = { x: lerp(lerp(a.x, b.x, u), c.x, k), y: lerp(lerp(a.y, b.y, u), c.y, k), z: lerp(lerp(a.z, b.z, u), c.z, k) };
            return p;
        }
        var eye, at, zoom;
        if (LOOK === 'tilt') {
            eye = mix({ x: -2.2, y: 1.7, z: 5.15 }, { x: 3.15, y: 2.5, z: 6.5 }, { x: 0.3, y: 3.8, z: 6.4 }, r);
            at = mix({ x: -2.3, y: 0.75, z: -0.3 }, { x: 3.15, y: 0.85, z: 0.05 }, { x: 0.5, y: 0.4, z: 0.1 }, r);
        } else if (LOOK === 'island') {
            eye = mix({ x: 3.4, y: 5.6, z: 4.8 }, { x: 5.6, y: 5.4, z: 6.2 }, { x: 6.6, y: 7.6, z: 6.6 }, r);
            at = mix({ x: -1.45, y: 1.0, z: 0.15 }, { x: 0.35, y: 0.85, z: 1.15 }, { x: 0.2, y: 1.05, z: 0.15 }, r);
            zoom = lerp(lerp(2.0, 1.62, u), 1.72, r);
        } else if (LOOK === 'tabletop') {
            eye = mix({ x: -1.05, y: 1.35, z: 4.35 }, { x: 2.05, y: 2.55, z: 7.3 }, { x: 0.35, y: 2.7, z: 7.2 }, r);
            at = mix({ x: -1.1, y: 0.72, z: 0.05 }, { x: 1.65, y: 0.65, z: 0.2 }, { x: 0.45, y: 0.5, z: 0.05 }, r);
        } else if (LOOK === 'popup') {
            eye = mix({ x: -1.7, y: 1.7, z: 3.7 }, { x: 1.7, y: 2.15, z: 4.7 }, { x: 0.1, y: 3.9, z: 6.9 }, r);
            at = mix({ x: -1.85, y: 0.7, z: -0.05 }, { x: 1.65, y: 0.55, z: 0.55 }, { x: 0.0, y: 0.25, z: 0.0 }, r);
        } else if (LOOK === 'brick-toy') {
            eye = mix({ x: -1.9, y: 1.15, z: 3.35 }, { x: 2.15, y: 1.7, z: 4.4 }, { x: 0.15, y: 5.2, z: 7.1 }, r);
            at = mix({ x: -1.7, y: 0.7, z: 0.05 }, { x: 1.7, y: 0.55, z: 0.3 }, { x: 0.15, y: 0.35, z: 0.05 }, r);
        } else if (LOOK === 'glass-product') {
            var gang = -0.55 + t * 0.18;
            var radg = lerp(lerp(3.5, 4.2, u), 6.3, r);
            eye = { x: Math.sin(gang) * radg, y: lerp(lerp(1.35, 1.85, u), 2.55, r), z: Math.cos(gang) * radg };
            at = { x: 0, y: lerp(0.8, 0.45, r), z: 0 };
        } else if (LOOK === 'memphis-diorama') {
            var mang = 0.45 + t * 0.07;
            var mrad = lerp(7.4, 8.1, u);
            eye = { x: Math.sin(mang) * mrad, y: lerp(6.2, 7.4, r), z: Math.cos(mang) * mrad };
            at = mix({ x: -0.6, y: 0.45, z: 0.05 }, { x: 1.15, y: 0.4, z: 0.25 }, { x: 0.1, y: 0.35, z: 0.05 }, r);
        } else if (LOOK === 'isometric-picture-book') {
            at = mix({ x: -1.5, y: 0.2, z: 0.2 }, { x: 1.45, y: 0.2, z: 0.7 }, { x: 0.1, y: 0.15, z: 0.25 }, r);
            var idist = 16;
            eye = { x: at.x + idist, y: at.y + idist, z: at.z + idist };
            zoom = lerp(lerp(1.85, 1.42, u), 1.02, r);
        } else if (LOOK === 'crayon-world') {
            var walk = ease(t, 0.4, 14.2);
            eye = { x: lerp(-0.2, 0.35, walk), y: lerp(1.35, 1.15, walk), z: lerp(4.6, 0.4, walk) };
            at = { x: lerp(0.05, 0.45, walk), y: lerp(1.0, 0.85, walk), z: eye.z - 3.6 };
            eye.y = lerp(eye.y, 5.4, r);
            eye.z = lerp(eye.z, 6.2, r);
            at = { x: lerp(at.x, 0.15, r), y: lerp(at.y, 0.35, r), z: lerp(at.z, -1.6, r) };
        }
        eye = swing(eye, at, f.spin);
        cam.position.set(eye.x, eye.y, eye.z);
        cam.lookAt(at.x, at.y, at.z);
        if (zoom && cam.isOrthographicCamera) {
            cam.zoom = zoom;
            cam.updateProjectionMatrix();
        }
        pack.aim = at;
        pack.aimCam = cam;
        return cam;
    }

    function animate(t) {
        bars.forEach(function (b, i) {
            var a0 = 9.0 + i * 0.28;
            var a1 = 14.2 + i * 0.2;
            if (LOOK === 'popup') { a0 = 12.0 + i * 0.22; a1 = 15.6 + i * 0.12; }
            var u = arrive(t, a0, a1);
            if (LOOK === 'brick-toy') u = Math.round(arrive(Math.floor(t * 12) / 12, a0, a1) * 5) / 5;
            b.scale.y = Math.max(0.04, u);
            b.position.y = (b.userData.full * b.scale.y) / 2 + 0.08;
        });
        var spin = (LOOK === 'brick-toy' ? Math.floor(t * 12) / 12 : t) * 2.6;
        wheels.forEach(function (w) { w.rotation.z = spin; });
            if (car && LOOK === 'tilt') car.position.x = -3.1 + ease(t, 3.2, 13) * 1.7;
        drops.forEach(function (item) {
            var dropT = LOOK === 'brick-toy' ? Math.floor(t * 12) / 12 : t;
            var u = arrive(dropT, item.delay, item.delay + (item.dur || 0.95));
            if (LOOK === 'brick-toy') u = Math.round(u * 5) / 5;
            item.obj.visible = u > 0.001;
            var rest = item.obj.userData.restY;
            if (rest == null) rest = item.obj.position.y;
            item.obj.position.y = rest + (1 - u) * (item.obj.userData.lift || 1.6);
        });
        if (LOOK === 'island') {
            var rp = arrive(t, 0.25, 4.3);
            if (phone) phone.position.y = 0.48 + 0.84 * rp + (1 - rp) * 1.45;
            var rc = arrive(t, 7.7, 11.4);
            if (chart) chart.position.y = 0.48 + (rc - 1) * 1.7;
            if (car) {
                var ru = arrive(t, 1.8, 4.5);
                car.position.y = 0.48 * ru + (1 - ru) * 1.5;
            }
            chips.children.forEach(function (chip, i) {
                var cu = arrive(t, 1.1 + i * 0.35, 4.0 + i * 0.2);
                chip.position.y = 0.21 * cu + (1 - cu) * 1.2;
            });
        }
        hinges.forEach(function (item) {
            var u = arrive(t, item.delay, item.delay + (item.dur || 1.15));
            item.h.rotation.x = -1.25 * (1 - u);
        });
        if (LOOK === 'glass-product') {
            var open = ease(t, 7.6, 11.2);
            var shut = ease(t, 14.2, 15.3);
            var k = open * (1 - shut);
            glassParts.forEach(function (part) {
                var h = part.home, e = part.explode;
                part.obj.position.set(h.x + e.x * k, h.y + e.y * k, h.z + e.z * k);
                part.obj.rotation.y = (part.spin || 0) * k;
            });
            if (sweepLight) {
                var a = t * 0.45;
                sweepLight.position.set(Math.sin(a) * 3.4, 1.7, Math.cos(a) * 3.4);
                sweepLight.lookAt(0, 0.7, 0);
            }
            if (causticRing) {
                var pulse = (t % 2.2) / 2.2;
                var s = 0.7 + pulse * 2.4;
                causticRing.scale.set(s, s, s);
                causticRing.material.opacity = 0.5 * (1 - pulse);
            }
        }
        if (LOOK === 'memphis-diorama' && car) car.position.x = -0.7 + Math.sin(t * 0.45) * 0.65;
        sway.forEach(function (item) {
            item.obj.rotation.z = Math.sin(t * 1.3 + item.phase) * item.amt;
        });
        walkers.forEach(function (w) {
            var cycle = Math.sin(t * 3.2 + w.phase);
            if (w.legL) {
                w.legL.rotation.x = cycle * 0.5;
                w.legR.rotation.x = -cycle * 0.5;
            }
            if (LOOK === 'isometric-picture-book') w.obj.position.x = w.baseX - ((t * 0.22 + w.phase) % 1) * 1.3;
            else if (LOOK === 'memphis-diorama') w.obj.position.x = w.baseX + Math.sin(t * 0.45 + w.phase) * 0.35;
        });
        lids.forEach(function (lid) {
            var u = arrive(t, lid.delay || 2, (lid.delay || 2) + (lid.dur || 3));
            lid.obj.rotation.x = -1.15 * u;
        });
    }

    function heroSpan(obj, cam) {
        if (!obj) return 0;
        var box = new T.Box3().setFromObject(obj);
        if (!isFinite(box.min.x)) return 0;
        var xs = [], ys = [];
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]].forEach(function (c) {
            var p = new T.Vector3(
                box.min.x + (box.max.x - box.min.x) * c[0],
                box.min.y + (box.max.y - box.min.y) * c[1],
                box.min.z + (box.max.z - box.min.z) * c[2]
            );
            p.project(cam);
            if (p.z > 1) return;
            xs.push((p.x * 0.5 + 0.5) * 1920);
            ys.push((-p.y * 0.5 + 0.5) * 1080);
        });
        if (xs.length < 2) return 0;
        var w = (Math.max.apply(null, xs) - Math.min.apply(null, xs)) / 1920;
        var h = (Math.max.apply(null, ys) - Math.min.apply(null, ys)) / 1080;
        return Math.max(w, h);
    }

    function drawType(ctx, t) {
        if (LOOK === 'brick-toy' || LOOK === 'glass-product' || LOOK === 'memphis-diorama' || LOOK === 'isometric-picture-book' || LOOK === 'crayon-world') {
            drawMiniatureType(ctx, t);
            return;
        }
        var f = focusAt(t);
        var ink = (LOOK === 'island' || LOOK === 'tabletop') ? '#fff6e8' : '#1a120c';
        var head = 92;
        var body = 52;
        ctx.save();
        ctx.textBaseline = 'top';
        ctx.textAlign = 'left';
        ctx.fillStyle = ink;
        ctx.shadowColor = (LOOK === 'island' || LOOK === 'tabletop') ? 'rgba(0,0,0,0.65)' : 'rgba(255,255,255,0.72)';
        ctx.shadowBlur = 6;
        var mx = 1920 * 0.06;
        var my = 1080 * 0.06;
        function title(text, x, y, size) {
            ctx.font = '700 ' + size + 'px Kalam, cursive';
            if (x < mx) x = mx;
            if (y < my) y = my;
            ctx.fillText(text, x, y);
        }
        if (f.reveal > 0.55) {
            title('Next token', mx, my, head);
            title('The scores', 1160, my, head);
        } else if (f.travel < 0.45) {
            title('Next token', mx, my, head);
            title('Reads the prompt', mx, my + 108, body);
            ['The', 'cat', 'sat', 'on'].forEach(function (word, i) {
                title(word, mx, my + 186 + i * 58, body);
            });
        } else {
            title('The scores', mx, my, head);
            title('Taller bar wins', mx, my + 108, body);
        }
        if (f.travel >= 0.45 || f.reveal > 0.5) labelUnderBars(ctx, pack.aimCam);
        ctx.restore();
    }

    function labelUnderBars(ctx, cam) {
        if (!cam) return;
        var size = 48;
        var mx = 1920 * 0.06, my = 1080 * 0.06;
        var right = 1920 - mx, bottom = 1080 - my;
        ctx.font = '700 ' + size + 'px Kalam, cursive';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        var placed = [];
        bars.forEach(function (b) {
            var center = new T.Vector3();
            b.getWorldPosition(center);
            if (center.y < 0.05) return;
            var half = (b.userData.full * Math.abs(b.scale.y)) / 2;
            var foot = b.localToWorld(new T.Vector3(0, -half, 0.24));
            var p = foot.clone().project(cam);
            if (p.z > 1) return;
            var text = b.userData.label || '';
            var w = Math.ceil(ctx.measureText(text).width);
            var x = (p.x * 0.5 + 0.5) * 1920;
            var y = (-p.y * 0.5 + 0.5) * 1080 + 28;
            if (LOOK === 'tilt' && y > 752) y = 752;
            if (x - w / 2 < mx) x = mx + w / 2;
            if (x + w / 2 > right) x = right - w / 2;
            if (y < my) y = my;
            if (y + size > bottom) y = bottom - size;
            var box = { x: x - w / 2, y: y, w: w, h: size };
            for (var i = 0; i < placed.length; i++) {
                var o = placed[i];
                var overlap = box.x < o.x + o.w + 6 && box.x + box.w + 6 > o.x && box.y < o.y + o.h + 4 && box.y + box.h + 4 > o.y;
                if (overlap && LOOK !== 'tilt' && box.y + size + 4 <= bottom) {
                    box.y = o.y + o.h + 6;
                    y = box.y;
                }
            }
            if (box.x < mx - 1 || box.x + box.w > right + 1 || box.y + box.h > bottom + 1) return;
            placed.push(box);
            ctx.lineWidth = 7;
            ctx.strokeStyle = 'rgba(255,255,255,0.94)';
            ctx.strokeText(text, x, y);
            ctx.fillStyle = '#1a120c';
            ctx.fillText(text, x, y);
        });
    }

    function blurBands(ctx, gl, strong) {
        var bands = strong
            ? [[0, 150, 22], [790, 290, 34]]
            : [[0, 80, 10], [960, 120, 14]];
        bands.forEach(function (b) {
            ctx.save();
            ctx.filter = 'blur(' + b[2] + 'px)';
            ctx.beginPath();
            ctx.rect(0, b[0], 1920, b[1]);
            ctx.clip();
            ctx.drawImage(gl, 0, 0, 1920, 1080);
            ctx.restore();
        });
    }

    // ======================================================================
    // Stage: a real video's slides on a surface in the 3D world.
    // tilt: a screen standing in a miniature town (tilt-shift blur).
    // island: a glowing panel floating over a low-poly island at night.
    // tabletop: a sheet of paper on a wooden desk.
    // popup: a card that folds up out of an open book (again at each chapter).
    // The DOM slides are laid on the surface's face with a CSS matrix3d (a
    // homography from the 1920x1080 slide to the face's four projected
    // corners), so text stays real text. Where the presenter, a clip or an
    // intro/end video is on screen the camera moves in until the face fills
    // the frame: those are laid on in frame coordinates.
    // ======================================================================
    var FLAT = film.flat || [];
    var BEATS = film.beats || [];
    // ---- The narration's clock (user, 2026-12-08: "after I added a video after scene 'Video Slide After' it changed
    // the rendered 3D scene and now it does not look good"). A video slide (or a new slide, a credibility line)
    // holds the narration; a 3D place's run of scenes, its stops and its camera count time without those holds,
    // so the scenes on either side of one stay one run with the camera they had before it was added. Only the
    // holds that are not 3D scenes themselves are taken out.
    var HOLDS = (CFG.gaps || []).map(function (g) { return [+g.wall0, +g.wall1]; }).filter(function (h) {
        return isFinite(h[0]) && isFinite(h[1]) && h[1] > h[0] + 0.05
            && !(film.scenes || []).some(function (sc) { return +sc.t0 < h[1] - 0.05 && +sc.t1 > h[0] + 0.05; });
    }).sort(function (a, b) { return a[0] - b[0]; });
    function storyT(t) {
        var s = t;
        for (var i = 0; i < HOLDS.length; i++) {
            var h = HOLDS[i];
            if (t >= h[1]) s -= h[1] - h[0];
            else { if (t > h[0]) s -= t - h[0]; break; }
        }
        return s;
    }
    // Back from the narration's clock to the video's (a time on a hold's edge is its start).
    function wallT(s) {
        var t = s;
        for (var i = 0; i < HOLDS.length; i++) {
            if (storyT(HOLDS[i][0]) < s - 1e-6) t += HOLDS[i][1] - HOLDS[i][0];
            else break;
        }
        return t;
    }
    var SW = 0, SH = 0;                 // the face's size in world units (16:9)
    var stage = null;                   // { cam, at, el, yaw0, dist, face, ... }
    var surfaceEl = null, surfaceT = '', surfaceShow = true, surfaceBlur = 0;
    var STAGE_BG = { tilt: '#1aa7e6', island: '#0c1428', tabletop: '#6e5344', popup: '#c47a3a',
                     'brick-toy': '#c5ced6', 'glass-product': '#07080d', 'memphis-diorama': '#5edfb0',
                     'isometric-picture-book': '#f1e8d8', 'crayon-world': '#d7ecff', 'model-world': '#ece6da' };
    var SWAY = [0, -0.11, 0.09, -0.05, 0.12, -0.08, 0.05, -0.12];
    var NOD = [0, 0.035, -0.025, 0.045, -0.015, 0.03, -0.035, 0.02];

    function faceMesh(w, h, color, lit) {
        var m;
        if (lit) {
            // Paper: the sheet's colour with a fine, faint grain (repeated, so it stays small).
            var tex = texCanvas(256, 256, function (g) {
                g.fillStyle = color;
                g.fillRect(0, 0, 256, 256);
                g.fillStyle = 'rgba(90,60,30,0.07)';
                for (var i = 0; i < 900; i++) g.fillRect((i * 37) % 256, (i * 101) % 256, 1, 1);
            });
            tex.wrapS = tex.wrapT = T.RepeatWrapping;
            tex.repeat.set(6, 3.375);
            m = new T.MeshStandardMaterial({ color: srgb(0xffffff), map: tex, roughness: 0.92, metalness: 0 });
        } else {
            m = new T.MeshBasicMaterial({ color: srgb(color), toneMapped: false });
        }
        var mesh = new T.Mesh(new T.PlaneGeometry(w, h), m);
        mesh.receiveShadow = !!lit;
        return mesh;
    }
    function stageShadow(scene, x, y, z, rx, rz, a) {
        var geo = new T.CircleGeometry(1, 24);
        geo.rotateX(-Math.PI / 2);
        var m = new T.Mesh(geo, new T.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: a || 0.3, depthWrite: false }));
        m.position.set(x, y, z);
        m.scale.set(rx, 1, rz);
        m.renderOrder = 2;
        scene.add(m);
        return m;
    }
    // Model world: the chapter number in the top right corner and a small credit line
    // (JoshSullivanSpace's "1 ... Original 3D animation · Artist's concept"), hidden while a
    // slide fills the frame.
    var mwChap = null, mwCredit = null;
    function modelCorner() {
        var st = document.getElementById('stage');
        if (!st || mwChap) return;
        var hud = document.getElementById('hud');
        mwChap = document.createElement('div');
        mwChap.id = 'mw-chap';
        mwChap.style.cssText = 'position:absolute; right:64px; top:46px; z-index:32; font:800 48px ' + FONT
            + '; color:#c4603e; opacity:0; pointer-events:none;';
        // (No credit line in the corner any more: user, 2026-12-04, of "AI with Roz \u00b7 original 3D animation \u00b7
        // artist's concept" at the lower right: "make sure this is removed".)
        st.insertBefore(mwChap, hud);
    }
    function updateModelCorner(t, dive) {
        if (!mwChap) return;
        // No chapter number in the corner (user, 2026-12-11: "why is the explainer putting chapter titles --
        // PLEASE STOP IT"): the viewer never sees the script's chapters.
        var n = 0;
        var a = 1 - clamp(dive, 0, 1);
        mwChap.textContent = n ? String(n) : '';
        mwChap.style.opacity = (n ? a : 0).toFixed(3);
        if (mwCredit) mwCredit.style.opacity = (0.9 * a).toFixed(3);
    }
    function statTex(big, small, clear, ink) {
        return texCanvas(768, 330, function (g, W, H) {
            if (clear && ink) { g.shadowColor = 'rgba(255,255,255,0.7)'; g.shadowBlur = 12; }               // (black letters on clear glass)
            else if (clear) { g.shadowColor = 'rgba(0,0,0,0.6)'; g.shadowBlur = 14; g.shadowOffsetY = 3; }     // (letters on glass)
            else { g.fillStyle = '#23272c'; g.fillRect(0, 0, W, H); }
            fit(g, big || '', W / 2, small ? H * 0.42 : H / 2, W * 0.9, 150, 800, ink || (clear ? '#ffffff' : '#f6f1e7'));
            if (small) fit(g, small.toUpperCase(), W / 2, H * 0.8, W * 0.86, 46, 700, ink || (clear ? '#e3e8f2' : '#d9c8a8'));
        });
    }
    // The boards of the model world are glass (user, 2026-12-27: "text boxes on 3D scenes should be glassier and
    // semi -transparent"): a rounded slab of smoked glass the scene shows through, a thin bright rim, a shine from
    // its top left corner, on slim metal legs. With 🪟 Glass panels off: the dark slab and the wooden sign.
    var GLASS3D = LOOK === 'model-world' && CFG.glass3d !== false, SHINE = null;
    // On a light place the glass is clear and its letters black, on a dark one smoked and its letters white: the boards,
    // the caption, the corner graphics and the labels alike. BOARD_INK is set as a place's things are built.
    var LIGHT_PLACE = { studio: 1, city: 1, site: 1, notebook: 1, map: 1 }, BOARD_INK = '';
    function lightPlace(d) { return LOOK === 'model-world' && !!d && !!d.place && !!LIGHT_PLACE[d.place.setting]; }
    function roundPath(p, w, h, r) {
        var x = -w / 2, y = -h / 2;
        p.moveTo(x + r, y); p.lineTo(x + w - r, y); p.absarc(x + w - r, y + r, r, -Math.PI / 2, 0, false);
        p.lineTo(x + w, y + h - r); p.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2, false);
        p.lineTo(x + r, y + h); p.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI, false);
        p.lineTo(x, y + r); p.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5, false);
        return p;
    }
    function glassBoard(g, w, h, y) {
        var slab = new T.Mesh(new T.ExtrudeGeometry(roundPath(new T.Shape(), w, h, 0.09), { depth: 0.05, bevelEnabled: false, curveSegments: 10 }),
                              new T.MeshStandardMaterial({ color: srgb(BOARD_INK ? 0xffffff : 0x18223a), roughness: 0.12, metalness: BOARD_INK ? 0 : 0.1, transparent: true, opacity: BOARD_INK ? 0.4 : 0.5 }));
        slab.position.set(0, y, 0);
        slab.renderOrder = 1;
        slab.castShadow = false;                                  // (glass throws no black shadow)
        g.add(slab);
        if (!SHINE) SHINE = texCanvas(256, 128, function (c, W, H) {
            var q = c.createLinearGradient(0, 0, W * 0.62, H * 1.1);
            q.addColorStop(0, 'rgba(255,255,255,0.34)'); q.addColorStop(0.42, 'rgba(255,255,255,0.09)'); q.addColorStop(0.66, 'rgba(255,255,255,0)');
            c.fillStyle = q; c.fillRect(0, 0, W, H);
        });
        var shine = clearPlate(w - 0.05, h - 0.05, SHINE, 0, y, 0.053, g);
        shine.renderOrder = 2;
        var ring = roundPath(new T.Shape(), w, h, 0.09);
        ring.holes.push(roundPath(new T.Path(), w - 0.03, h - 0.03, 0.075));
        var rim = new T.Mesh(new T.ShapeGeometry(ring, 10), new T.MeshBasicMaterial({ color: srgb(BOARD_INK ? 0x64748b : 0xffffff), transparent: true, opacity: 0.72, toneMapped: false, depthWrite: false }));      // (a white rim is lost on white paper)
        rim.position.set(0, y, 0.054);
        rim.renderOrder = 3;
        g.add(rim);
    }
    function glassLeg(g, x, h) { cyl(0.018, 0.018, h, 0xaab4c2, x, h / 2, 0.02, g, 12); cyl(0.07, 0.08, 0.025, 0xaab4c2, x, 0.0125, 0.02, g, 20); }
    function popPiece(scene, mesh, x, z, delay, scale) {
        if (scale) mesh.scale.set(scale, scale, scale);
        var h = new T.Group();
        h.position.set(x, 0.08, z);
        h.add(mesh);
        var b = new T.Box3().setFromObject(mesh);
        mesh.position.y -= b.min.y;
        scene.add(h);
        hinges.push({ h: h, delay: delay, dur: 1.1 });
    }

    function buildStage() {
        var scene = new T.Scene();
        var renderer = makeRenderer();
        var keyLight = addLights(scene);
        var cam = new T.PerspectiveCamera(LOOK === 'island' ? 22 : 30, 1920 / 1080, 0.05, 140);
        stage = { cam: cam, yaw0: 0, el: 0.38, fill: 0.72 };
        var faceColor = film.face || '#090c12';
        var i;
        if (LOOK === 'tilt') {
            scene.background = new T.Color(0x1aa7e6);
            box(44, 0.3, 30, 0x18b84a, 0, -0.15, -4, scene).receiveShadow = true;
            box(40, 0.05, 1.6, 0x3d4452, 0, 0.03, 2.5, scene);
            for (var dx = -18; dx <= 18; dx += 1.1) box(0.55, 0.02, 0.08, 0xfff6ea, dx, 0.07, 2.5, scene);
            SW = 4.8; SH = 2.7;
            var lift = 0.95;
            [-1.5, 1.5].forEach(function (x) { box(0.16, lift + 0.4, 0.16, 0x5b6578, x, (lift + 0.4) / 2, -0.16, scene); });
            var tiltG = new T.Group();
            tiltG.position.set(0, lift + SH / 2, 0);
            tiltG.rotation.x = -0.1;
            scene.add(tiltG);
            stage.board = tiltG;
            stage.boardY = tiltG.position.y;
            box(SW + 0.22, SH + 0.22, 0.14, 0x232a36, 0, 0, -0.08, tiltG);
            stage.face = faceMesh(SW, SH, faceColor, false);
            stage.face.position.z = -0.004;
            tiltG.add(stage.face);
            stageShadow(scene, 0, 0.035, 0.1, 2.8, 0.5, 0.25);
            if (PROPS.length) {
                // The video's own things stand around the board (Claude picked them from the script).
                [[-3.7, -1.2, 1.25, 0.45], [3.8, -1.0, 1.25, -0.45], [-2.7, -3.6, 1.5, 0.25], [2.9, -3.5, 1.5, -0.25],
                 [-5.8, -2.4, 1.4, 0.4], [6.0, -2.2, 1.4, -0.4]].forEach(function (sl, k) {
                    makeProp(k, scene, sl[0], 0, sl[1], sl[2], sl[3]);
                });
                makeHouse(0xfff3d0, 0x2456d6, scene).position.set(-7.6, 0, -4.4);
            } else {
                makeHouse(0xfff3d0, 0xff3b30, scene).position.set(-5.4, 0, -2.6);
                makeHouse(0xfff3d0, 0x1f9d55, scene).position.set(5.6, 0, -2.2);
                makeHouse(0xfff3d0, 0x2456d6, scene).position.set(-7.6, 0, -4.4);
            }
            makeCity(scene, false, 0xfff6ea, 0x6d7a90).position.set(3.2, 0, -5.2);
            makeCity(scene, false, 0xfff6ea, 0x8d8a9a).position.set(-4.6, 0, -6.4);
            (PROPS.length ? [[-6.6, -1.2], [7.4, -4.6], [5.2, -4.4], [-7.4, 0.4]]
                : [[-3.3, -1.6], [3.4, -1.4], [-6.6, -1.2], [7.4, -4.6], [-2.4, -4.2], [5.2, -4.4], [-7.4, 0.4]]).forEach(function (p) {
                makeTree(scene, p[0], p[1]);
            });
            [[-4.6, 1.3, 0xff3b30], [-3.4, 3.7, 0x1f9d55], [4.0, 1.5, 0xffc107], [5.6, 3.8, 0x2456d6], [-6.2, 3.6, 0xe25b2a]].forEach(function (p) {
                makePerson(scene, p[0], p[1], p[2]);
            });
            var car1 = makeSedan(0x1d6bff, scene);
            var car2 = makeSedan(0xff3b30, scene);
            car2.group.rotation.y = Math.PI;
            stage.cars = [{ g: car1.group, z: 2.15, speed: 1.4, off: 0 }, { g: car2.group, z: 2.85, speed: -1.1, off: 9 }];
            wheels = car1.wheels.concat(car2.wheels);
            stage.at = new T.Vector3(0, lift + SH / 2 - 0.25, 0);
            stage.el = 0.44;
            stage.fill = 0.6;
            // The town square, right of the board: where 3D scenes are built.
            if (SCENES.length) {
                var tiles = texCanvas(256, 256, function (gx) {
                    gx.fillStyle = '#e9dcc4';
                    gx.fillRect(0, 0, 256, 256);
                    gx.fillStyle = '#d6c6a8';
                    for (var ty = 0; ty < 8; ty++) for (var tx = 0; tx < 8; tx++) {
                        if ((tx + ty) % 2) gx.fillRect(tx * 32, ty * 32, 32, 32);
                    }
                    gx.strokeStyle = 'rgba(120,96,60,0.35)';
                    gx.lineWidth = 2;
                    for (var tl = 0; tl <= 256; tl += 32) {
                        gx.beginPath(); gx.moveTo(tl, 0); gx.lineTo(tl, 256); gx.stroke();
                        gx.beginPath(); gx.moveTo(0, tl); gx.lineTo(256, tl); gx.stroke();
                    }
                });
                tiles.wrapS = tiles.wrapT = T.RepeatWrapping;
                tiles.repeat.set(3, 3);
                var plaza = new T.Mesh(new T.CylinderGeometry(3.7, 3.7, 0.05, 56), [mat(0xc9b896, 0.8),
                    new T.MeshStandardMaterial({ map: tiles, roughness: 0.85, color: srgb(0xffffff) }), mat(0xc9b896, 0.8)]);
                plaza.position.set(10.2, 0.025, -2.0);
                plaza.receiveShadow = true;
                scene.add(plaza);
                cyl(3.9, 3.9, 0.03, 0x9c8f78, 10.2, 0.012, -2.0, scene, 56).receiveShadow = true;
                makeHouse(0xfff3d0, 0xe25b2a, scene).position.set(8.2, 0, -6.6);
                makeHouse(0xfff3d0, 0x2456d6, scene).position.set(12.6, 0, -6.9);
                makeCity(scene, false, 0xfff6ea, 0x7d8aa0).position.set(15.2, 0, -5.2);
                [[14.6, -0.6], [14.9, 1.2], [5.8, 0.9], [10.3, -6.4], [16.0, -2.6]].forEach(function (tp) { makeTree(scene, tp[0], tp[1]); });
                stage.spot = { at: new T.Vector3(10.2, 0.05, -2.0), s: 0.6, el: 0.5, yaw: 0, swoop: 1.6 };
                ['left', 'right', 'top', 'bottom'].forEach(function (k) { keyLight.shadow.camera[k] = k === 'left' || k === 'bottom' ? -17 : 17; });
                keyLight.shadow.camera.updateProjectionMatrix();
            }
        } else if (LOOK === 'island') {
            scene.background = new T.Color(0x0c1428);
            var water = new T.Mesh(new T.CylinderGeometry(14, 14, 0.25, 32), mat(0x0b7f86, 0.28, 0.08));
            water.position.y = -0.55;
            water.receiveShadow = true;
            scene.add(water);
            [[0.2, -1.8, 0.85, 1.35], [-2.4, -1.2, 0.6, 1.05], [2.1, -1.4, 0.7, 1.2], [1.6, 1.6, 0.5, 0.85], [-2.2, 1.4, 0.45, 0.8], [-3.6, -2.3, 0.4, 0.55], [3.6, -2.0, 0.48, 0.62], [0.15, -2.9, 0.36, 0.48]].forEach(function (h) {
                var hex = new T.Mesh(new T.CylinderGeometry(h[2], h[2] + 0.18, h[3], 6), mat(h[3] > 1.05 ? 0x2f9e44 : 0x1b7a3a, 0.82, 0, true));
                hex.position.set(h[0], h[3] / 2 - 0.85, h[1]);
                hex.castShadow = true;
                hex.receiveShadow = true;
                scene.add(hex);
            });
            box(4.6, 0.12, 3.6, 0xe0a84a, 0.1, 0.42, 0.15, scene, true).receiveShadow = true;
            var deco = [];
            if (PROPS.length) {
                [[1.85, 0.95, 0.8, -0.5], [-1.5, 1.0, 0.7, 0.5], [-0.6, -1.25, 0.95, 0.2], [1.1, -1.2, 0.8, -0.2],
                 [-1.9, -0.6, 0.7, 0.6], [2.0, -0.2, 0.7, -0.6]].forEach(function (sl, k) {
                    var pg = makeProp(k, scene, sl[0], 0.48, sl[1], sl[2], sl[3]);
                    if (pg) deco.push(pg);
                });
            } else {
                var h1 = makeHouse(0xfff3d0, 0xe25b2a, scene, true);
                h1.position.set(1.9, 0.48, 0.95);
                var hs = makeHouse(0xfff3d0, 0x2456d6, scene, true);
                hs.position.set(-1.5, 0.48, 1.0);
                hs.scale.set(0.8, 0.8, 0.8);
                var cityI = makeCity(scene, true, 0xffe8b0, 0xd08a45);
                cityI.scale.set(0.62, 0.62, 0.62);
                cityI.position.set(-0.6, 0.48, -1.25);
                deco.push(h1, hs, cityI);
            }
            makeTree(scene, -2.6, -0.2, true);
            makeTree(scene, 2.4, -1.5, true);
            deco.push(makeTree(scene, 0.4, 1.3, true));
            stage.decor = deco.map(function (o) { return { o: o, s: o.scale.x }; });
            if (SCENES.length) stage.spot = { at: new T.Vector3(0.1, 0.48, 0.15), s: 0.4, el: 0.6, yaw: 0.35, swoop: 0.4 };
            var warm = new T.PointLight(0xffb703, 2.4, 12, 2);
            warm.position.set(0.2, 2.2, 0.2);
            scene.add(warm);
            var stars = new T.BufferGeometry(), pos = [];
            for (i = 0; i < 240; i++) {
                var a = i * 2.39996, r = 26 + (i % 7) * 2.2, y = 6 + ((i * 37) % 23);
                pos.push(Math.cos(a) * r, y, Math.sin(a) * r);
            }
            stars.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
            scene.add(new T.Points(stars, new T.PointsMaterial({ color: 0xdfe8ff, size: 2, sizeAttenuation: false, toneMapped: false })));
            SW = 4.0; SH = 2.25;
            stage.yaw0 = 0.5;
            stage.el = 0.5;
            stage.fill = 0.56;
            var floatG = new T.Group();
            floatG.rotation.order = 'YXZ';      // turn toward the camera, then lean back
            floatG.position.set(0.1, 2.75, 0.2);
            floatG.rotation.y = 0.34;
            floatG.rotation.x = -0.16;
            scene.add(floatG);
            var rim = new T.Mesh(new T.BoxGeometry(SW + 0.16, SH + 0.16, 0.08), new T.MeshStandardMaterial({
                color: srgb(0x3a2a08), emissive: srgb(0xf5b83d), emissiveIntensity: 0.9, roughness: 0.4
            }));
            rim.position.z = -0.05;
            rim.castShadow = true;
            floatG.add(rim);
            stage.face = faceMesh(SW, SH, faceColor, false);
            stage.face.position.z = -0.006;
            floatG.add(stage.face);
            var glow = new T.PointLight(0x9cc0ff, 1.6, 7, 2);
            glow.position.set(0, -1.2, 0.6);
            floatG.add(glow);
            stage.float = floatG;
            stage.floatY = 2.75;
            var spk = new T.BufferGeometry(), sp = [];
            for (i = 0; i < 90; i++) {
                var sa = i * 2.39996, sr = 1.0 + (i % 5) * 0.12;
                sp.push(Math.cos(sa) * sr * 2.3, Math.sin(sa * 1.7) * 1.3, Math.sin(sa) * sr * 0.6);
            }
            spk.setAttribute('position', new T.Float32BufferAttribute(sp, 3));
            stage.sparks = new T.Points(spk, new T.PointsMaterial({ color: 0xffe7a8, size: 5, sizeAttenuation: false,
                transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
            stage.sparks.visible = false;
            scene.add(stage.sparks);
            stage.at = new T.Vector3(0.1, 2.2, 0.2);
        } else if (LOOK === 'model-world') {
            // Model world: sand terrain with darker patches on a seamless warm studio, a strip
            // of water at the back, dune grass, white massing blocks like an architect's model;
            // the slides on a dark plaque in a white frame between two posts; the 3D scenes on
            // a sand pad with a red dashed site boundary.
            var MW_BG = 0xece6da, MW_SAND = 0xdccca8, MW_SAND_D = 0xcdb993;
            MUTE = false;                                  // the world in its own colours
            scene.background = new T.Color(MW_BG);
            scene.fog = new T.Fog(MW_BG, 26, 60);
            box(52, 0.3, 40, MW_SAND, 0, -0.15, -6, scene).receiveShadow = true;
            var rnd = seeded(77);
            for (i = 0; i < 26; i++) {
                var px = -20 + rnd() * 40, pz = -18 + rnd() * 20, sx = 0.6 + rnd() * 1.8, sz = 0.4 + rnd() * 1.1, rz = rnd() * Math.PI;
                if (Math.abs(px) < 3.4 && pz > -1.6) continue;          // not under the board
                var patch = new T.Mesh(new T.CircleGeometry(1, 20), mat(MW_SAND_D, 0.95));
                patch.rotation.x = -Math.PI / 2;
                patch.rotation.z = rz;
                patch.position.set(px, 0.004 + i * 0.0002, pz);
                patch.scale.set(sx, sz, 1);
                patch.receiveShadow = true;
                scene.add(patch);
            }
            box(52, 0.02, 7, 0xc9d9d4, 0, 0.012, -20, scene).receiveShadow = true;     // water
            box(52, 0.024, 0.25, 0xf2ece0, 0, 0.012, -16.4, scene);                       // the shore line
            var grassMat = mat(0xb5ae86, 0.9);
            for (i = 0; i < 46; i++) {
                var gx = -18 + rnd() * 36, gz = -15 + rnd() * 17;
                var clump = new T.Group();
                for (var bl = 0; bl < 5; bl++) {
                    var blade = new T.Mesh(new T.ConeGeometry(0.03, 0.28 + rnd() * 0.22, 4), grassMat);
                    blade.position.set((rnd() - 0.5) * 0.22, 0.15, (rnd() - 0.5) * 0.22);
                    blade.rotation.z = (rnd() - 0.5) * 0.7;
                    blade.rotation.x = (rnd() - 0.5) * 0.5;
                    blade.castShadow = true;
                    clump.add(blade);
                }
                if ((Math.abs(gx) < 3.6 && gz > -1.4) || (SCENES.length && Math.hypot(gx - 10.2, gz + 2) < 4.5)) continue;
                clump.position.set(gx, 0, gz);
                scene.add(clump);
            }
            [[-6.4, -5.2, 1.4, 0.9, 1.1], [-8.2, -6.6, 1.0, 1.6, 1.0], [-5.0, -7.6, 2.2, 0.7, 1.2], [6.2, -7.8, 1.6, 1.2, 1.3],
             [7.9, -8.6, 1.1, 2.0, 1.0]].forEach(function (b) {
                var mb = box(b[2], b[3], b[4], 0xf3eee4, b[0], b[3] / 2, b[1], scene);
                mb.castShadow = true;
                mb.receiveShadow = true;
            });
            SW = 4.8; SH = 2.7;
            var mwLift = 0.9;
            [-1.62, 1.62].forEach(function (x) { box(0.12, mwLift + 0.5, 0.12, 0x3a3f45, x, (mwLift + 0.5) / 2, -0.14, scene).castShadow = true; });
            var plaqueG = new T.Group();
            plaqueG.position.set(0, mwLift + SH / 2, 0);
            plaqueG.rotation.x = -0.06;
            scene.add(plaqueG);
            stage.board = plaqueG;
            stage.boardY = plaqueG.position.y;
            box(SW + 0.2, SH + 0.2, 0.12, 0xf4efe6, 0, 0, -0.07, plaqueG).castShadow = true;
            stage.face = faceMesh(SW, SH, faceColor, false);
            stage.face.position.z = -0.004;
            plaqueG.add(stage.face);
            stageShadow(scene, 0, 0.03, 0.1, 2.9, 0.45, 0.1);
            MUTE = true;                                   // the props and the scenes: calmed
            if (PROPS.length) {
                [[-3.8, -1.2, 1.2, 0.45], [3.9, -1.0, 1.2, -0.45], [-2.8, -3.6, 1.4, 0.25], [3.0, -3.5, 1.4, -0.25],
                 [-5.9, -2.4, 1.3, 0.4], [6.1, -2.2, 1.3, -0.4]].forEach(function (sl, k) {
                    makeProp(k, scene, sl[0], 0, sl[1], sl[2], sl[3]);
                });
            }
            stage.at = new T.Vector3(0, mwLift + SH / 2 - 0.25, 0);
            stage.el = 0.42;
            stage.fill = 0.6;
            if (SCENES.length) {
                MUTE = false;
                // The marked site (sand, a red dashed line, two white blocks): a scene with a set of
                // its own (studio, lab, city, night) hides it (MW_SITE).
                MW_SITE = new T.Group();
                scene.add(MW_SITE);
                cyl(3.7, 3.7, 0.05, 0xd3c29d, 10.2, 0.025, -2.0, MW_SITE, 56).receiveShadow = true;
                for (i = 0; i < 44; i += 2) {
                    var a0 = (i / 44) * Math.PI * 2;
                    var dash = box(0.38, 0.02, 0.07, 0xd0533c, 10.2 + Math.cos(a0) * 3.95, 0.06, -2.0 + Math.sin(a0) * 3.95, MW_SITE);
                    dash.rotation.y = -(a0 + Math.PI / 2);
                }
                box(1.2, 1.4, 1.0, 0xf3eee4, 13.8, 0.7, -6.2, MW_SITE).castShadow = true;
                box(1.6, 0.8, 1.2, 0xf3eee4, 7.4, 0.4, -6.6, MW_SITE).castShadow = true;
                MUTE = true;
                stage.spot = { at: new T.Vector3(10.2, 0.05, -2.0), s: 0.5, el: 0.32, yaw: 0, swoop: 1.6 };   // lower and closer: cinematic
                ['left', 'right', 'top', 'bottom'].forEach(function (k) { keyLight.shadow.camera[k] = k === 'left' || k === 'bottom' ? -17 : 17; });
                keyLight.shadow.camera.updateProjectionMatrix();
            }
            modelCorner();
        } else if (LOOK === 'tabletop') {
            scene.background = new T.Color(0x3b2a20);
            var table = new T.Mesh(new T.BoxGeometry(24, 0.28, 16), new T.MeshStandardMaterial({
                map: woodTex(), roughness: 0.5, metalness: 0.02, color: srgb(0xffffff)
            }));
            table.position.y = -0.14;
            table.receiveShadow = true;
            scene.add(table);
            SW = 3.2; SH = 1.8;
            var sheetG = new T.Group();
            scene.add(sheetG);
            // The mat has a thickness (user, 2026-11-28: "a thicker edge ... a thin shadow"):
            // its sides a shade darker than its top, a shadow cast on the wood, and a soft
            // contact shadow just around its edges.
            // (0.042 looked like a board, user 2026-11-28: thinner, still a visible edge.)
            var MAT_T = 0.016, matTop = MAT_T + 0.0015;
            var contact = new T.Mesh(new T.PlaneGeometry(SW + 0.3, SH + 0.3), new T.MeshBasicMaterial({
                map: matShadowTex(), transparent: true, depthWrite: false, toneMapped: false }));
            contact.rotation.x = -Math.PI / 2;
            contact.position.set(0.04, 0.0012, 0.15);
            sheetG.add(contact);
            var side = mat(0xcbc2b0, 0.7), top = mat(0xe9e4d8, 0.62);
            var matBox = addMesh(new T.BoxGeometry(SW + 0.06, MAT_T, SH + 0.06), [side, side, top, side, side, side],
                                 0, MAT_T / 2, 0.1, sheetG);
            matBox.castShadow = true;
            matBox.receiveShadow = true;
            stage.face = faceMesh(SW, SH, faceColor, true);
            stage.face.rotation.x = -Math.PI / 2;
            stage.face.position.set(0, matTop, 0.1);
            sheetG.add(stage.face);
            stage.sheet = sheetG;
            // a mug, pencils, a plant and notebooks around the sheet
            var mug = addMesh(new T.CylinderGeometry(0.27, 0.24, 0.5, 24), mat(0xd9573b, 0.5), 2.6, 0.25, -0.55, scene);
            var coffee = new T.Mesh(new T.CircleGeometry(0.23, 24), mat(0x3b2416, 0.3));
            coffee.rotation.x = -Math.PI / 2;
            coffee.position.set(2.6, 0.47, -0.55);
            scene.add(coffee);
            var handle = addMesh(new T.TorusGeometry(0.13, 0.04, 8, 16), mat(0xd9573b, 0.5), 2.9, 0.26, -0.55, scene);
            handle.rotation.y = 0;
            // A yellow pencil and a blue ballpoint pen lying on the desk (user, 2026-11-29:
            // "more realistic, like a real pen, pencil").
            [[makePencil(0xf2b705), -2.3, 0.55, 0.5, 0.037], [makePen(0x2f6fe0), -2.15, 0.85, 0.32, 0.046]].forEach(function (pc) {
                var g = new T.Group();
                pc[0].position.y = -0.45;
                g.add(pc[0]);
                g.rotation.z = Math.PI / 2;
                g.rotation.y = pc[3];
                g.position.set(pc[1], pc[4], pc[2]);
                scene.add(g);
            });
            if (PROPS.length) {
                [[-2.1, -0.55, 0.85, 0.35], [2.1, 0.7, 0.8, -0.35], [1.75, -1.28, 0.7, -0.3], [-0.6, -1.32, 0.66, 0.2]].forEach(function (sl, k) {
                    makeProp(k, scene, sl[0], 0, sl[1], sl[2], sl[3]);
                });
            } else {
                addMesh(new T.CylinderGeometry(0.24, 0.18, 0.36, 16), mat(0xc0623a, 0.8), -2.55, 0.18, -0.75, scene);
                [[0, 0.62, 0], [0.12, 0.5, 0.1], [-0.12, 0.52, -0.06], [0.04, 0.48, -0.14]].forEach(function (lf) {
                    var leaf = addMesh(new T.SphereGeometry(0.17, 10, 8), mat(0x2f9e44, 0.7), -2.55 + lf[0], lf[1], -0.75 + lf[2], scene);
                    leaf.scale.set(1, 1.3, 1);
                });
                var nb1 = box(1.05, 0.08, 1.35, 0x2a4d8f, 2.55, 0.04, 0.95, scene);
                nb1.rotation.y = 0.22;
                var nb2 = box(0.95, 0.06, 1.25, 0xe0a84a, 2.5, 0.11, 0.92, scene);
                nb2.rotation.y = 0.12;
            }
            // Whatever stands where the mat is (a laptop's corner, a pencil) sits on top
            // of it, not sunk into its edge (user, 2026-11-28).
            var matX = (SW + 0.06) / 2, matZ0 = 0.1 - (SH + 0.06) / 2, matZ1 = 0.1 + (SH + 0.06) / 2;
            scene.children.slice().forEach(function (o) {
                if (o === sheetG || o === table || !o.isObject3D || o.isLight || o.isCamera) return;
                var bb = new T.Box3().setFromObject(o);
                if (bb.isEmpty() || bb.min.y > 0.2) return;
                if (bb.max.x <= -matX || bb.min.x >= matX || bb.max.z <= matZ0 || bb.min.z >= matZ1) return;
                o.position.y += MAT_T;
                propItems.forEach(function (pi) { if (pi.g === o) pi.y += MAT_T; });
            });
            stage.at = new T.Vector3(0, matTop, 0.1);
            stage.el = 0.93;
            stage.fill = 0.68;
            if (SCENES.length) stage.spot = { at: new T.Vector3(0, matTop, 0.1), s: 0.27, el: 0.66, yaw: 0, swoop: 0.25 };
        } else {
            scene.background = new T.Color(0xc47a3a);
            box(8.3, 0.1, 5.7, 0x7a2e1f, 0, -0.05, 0, scene).receiveShadow = true;
            var sheet = new T.MeshStandardMaterial({ map: paperTex('#fff6e4'), roughness: 0.84, metalness: 0, color: srgb(0xffffff) });
            var left = addMesh(new T.BoxGeometry(3.7, 0.07, 5.0), sheet, -1.95, 0.04, 0, scene);
            var right = addMesh(new T.BoxGeometry(3.7, 0.07, 5.0), sheet, 1.95, 0.04, 0, scene);
            left.receiveShadow = true;
            right.receiveShadow = true;
            box(0.2, 0.06, 5.0, 0xe6dccb, 0, 0.03, 0, scene).receiveShadow = true;   // the gutter: a soft crease
            SW = 3.2; SH = 1.8;
            var hinge = new T.Group();
            hinge.position.set(0, 0.08, -0.35);
            scene.add(hinge);
            var card = new T.Group();
            card.position.y = SH / 2;
            hinge.add(card);
            box(SW + 0.06, SH + 0.06, 0.03, 0xe8dcc6, 0, 0, -0.018, card);
            stage.face = faceMesh(SW, SH, faceColor, true);
            stage.face.position.z = 0.0005;
            card.add(stage.face);
            stage.hinge = hinge;
            stage.lean = 0.12;
            var pageG = new T.Group();
            pageG.position.set(0, 0.085, 0);
            var leaf = new T.Mesh(new T.BoxGeometry(3.7, 0.012, 4.9), new T.MeshStandardMaterial({
                map: paperTex('#fff6e4'), roughness: 0.84, color: srgb(0xffffff) }));
            leaf.position.x = 1.85;
            leaf.castShadow = true;
            pageG.add(leaf);
            pageG.visible = false;
            scene.add(pageG);
            stage.page = pageG;
            popPiece(scene, makeTree(new T.Group(), 0, 0), -3.0, 1.5, 0.5, 0.75);
            popPiece(scene, makeTree(new T.Group(), 0, 0), 3.1, 1.3, 0.8, 0.7);
            if (PROPS.length) {
                [[-2.55, -1.6, 1.0, 1.0], [2.2, -1.7, 1.2, 1.0], [-3.2, -0.2, 0.7, 0.8], [3.3, -0.1, 0.9, 0.8]].forEach(function (sl, k) {
                    var pg = makeProp(k, null, 0, 0, 0, sl[3], 0);
                    if (pg) popPiece(scene, pg, sl[0], sl[1], sl[2], 0);
                });
            } else {
                popPiece(scene, makeHouse(0xfff6e8, 0xf0a202, new T.Group()), -2.55, -1.6, 1.0, 0.5);
                popPiece(scene, makeCity(new T.Group(), false, 0xffe08a, 0xf08a24), 2.2, -1.7, 1.2, 0.36);
            }
            popPiece(scene, makePerson(new T.Group(), 0, 0, 0xe23b2e), 2.5, 1.9, 1.4, 1.0);
            stage.at = new T.Vector3(0, (SH / 2) * Math.cos(0.12) - 0.1, -0.35 - (SH / 2) * Math.sin(0.12));
            stage.el = 0.4;
            stage.fill = 0.6;
            hinges.forEach(function (hg) { hg.decor = true; });
            if (SCENES.length) stage.spot = { at: new T.Vector3(0, 0.08, 1.0), s: 0.42, el: 0.55, yaw: 0, swoop: 0.5 };
        }
        // Distance where the face spans `fill` of the frame width.
        var halfW = Math.tan(cam.fov * Math.PI / 360) * cam.aspect;
        stage.fov = cam.fov;
        stage.aspect = cam.aspect;
        stage.dist = SW / (stage.fill * 2 * halfW);
        pack = { scene: scene, renderer: renderer, gl: renderer.domElement, key: keyLight };
        if (stage.spot) {
            // The scene spot spans 11 x 6.6 stage units; frame it with a little room.
            stage.spot.dist = (12.4 * stage.spot.s / 0.9) / (2 * halfW);
            buildDioramas();
        }
    }

    // ======================================================================
    // 3D scenes (film.scenes, from explainer_scenes3d). Each is a diorama of
    // kit objects at this world's scene spot (stage.spot): they come in on
    // their words, labels ride over them, and the camera flies down to them
    // and moves between them. The scene's flat drawing stays hidden on the
    // surface. Sizes are stage units: a bot is 1 tall.
    // ======================================================================
    var SCENES = film.scenes || [];
    var PROPS = (film.props || []).slice(0, 6);
    var dioramas = [];
    var MW_SITE = null, PLACES = [];
    // A scene on a set of its own hides the whole shared world (terrain, blocks, the board,
    // props) and takes the set's sky; the world comes back for the next slide.
    var WORLD = null, WORLD_BG = undefined;
    var SET_SKY = { lab: '#12171e', night: '#070b18', studio: '#e7e3dc', city: '#e9e4d8', site: '#ebe5d8',
                    desk: '#6c717f', notebook: '#e9e5dc', map: '#cfd6c4' };
    // One world (user, 2026-12-03: "these are all part of the same video with different scene
    // setups and animations that connect"): each place is a model base plate on one shared
    // ground, the plates side by side along a diagonal path. The camera glides the short way to
    // the next plate; the place before and the place after stay standing, so the next one peeks
    // into the frame (user, same day: the scenes were "moving WAY too far"; they "should be WAY
    // more dense and move along tightly with each scene being seen a bit off of camera").
    var PLATE_W = 9.2, PLATE_D = 6.4;            // a place's base plate, in the scene's units
    var PLACE_DZ = 1.6;                          // the next place starts where this one ends, a step back
    var DENSE_X = 0.8, DENSE_Z = 0.85;           // the things stand closer together than Claude placed them
    var MW_THING = 1.3, MW_GRAPHIC = 0.78;       // and larger, so a place is full (user: "small, hard to read, barren")
    var MW_WIDE = 2.6;                           // but none wider than this on its plate
    var ART3D = {}, ART_TEX = {}, ART_INK = 0.55;      // (how strong the highlighter's tint is)
    (CFG.articles || []).forEach(function (a) { if (a && a.in3d) ART3D[a.id] = a; });
    // Each band is laid along its line from the left, easing in and easing out (user, 2026-12-04:
    // "there should be an animated of the hightlighter being drawn on"; then, of a pen that drew it:
    // "take the pencil away from the article highlight animation -- just animate it being
    // highlighted as before just add easing to it").
    // `top`: the camera is reading the page. It is then drawn over everything else in the frame
    // (user, same day: "When an article is shown it should be on top"), so a thing that stands
    // nearer the camera never covers its words.
    function setMarks(made, t, top) {
        made.marks.forEach(function (k) {
            var p = clamp((t - k.t) / made.stroke, 0, 1);
            p = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
            k.drawn = p;
            k.m.visible = p > 0.001;
            k.m.scale.x = Math.max(0.0001, k.w * p);
            k.m.renderOrder = top ? 1010 : 2;
        });
        (made.tops || []).forEach(function (m, i) {
            m.material.transparent = !!top;                 // (drawn with what is see-through: after every solid thing)
            m.material.depthFunc = top ? T.AlwaysDepth : T.LessEqualDepth;
            m.renderOrder = top ? 1000 + i : 0;
        });
        // For the checks: what the page shows now.
        window.__s3dArticle = { t: t, top: !!top, drawn: made.marks.map(function (k) { return k.m.visible ? k.drawn : 0; }) };
    }
    var MW_PRINT = { sheet: 1, newspaper: 1, calendar: 1, whiteboard: 1, chart: 1, scoreboard: 1, article: 1, weights: 1 };   // printed and drawn things read as things
    var MW_EL = 0.56;                            // the camera looks down on the plate: things in depth fill the frame
    // The places are furniture in a room (user, 2026-12-04: "If this is going to be a desk, it should have
    // like an edge or a shadow or a chair that kind of moves by, or legs of the desk itself, or some
    // drawers, something to make it look more like the desk from the front"). The floor lies FLOOR_DROP
    // under every plate; a desk has pedestals with drawers and chairs at its knee spaces, the other
    // places a plain base. On a desk the camera sits a little lower and frames lower, so its front shows.
    var FLOOR_DROP = 3.0;
    var SET_CAM = { desk: { el: 0.45, drop: 0.11, far: 1.1 } }, CAM_PLAIN = { el: MW_EL, drop: 0.045, far: 1 };
    var SET_FAR = { studio: '#cfcbc3', lab: '#3b424c', city: '#c9c2b4', night: '#161d31', site: '#dccdaa',
                    desk: '#31333a', notebook: '#b99a78', map: '#8c9a6c' };
    var GROUND = null;
    // How long the camera takes to the scene `d` from the one before it.
    function travelOf(d) {
        if (LOOK !== 'model-world') return 1.6;
        if (d.samePlace) return BEAT_S;
        return clamp(0.45 * (d.sc.t1 - d.sc.t0), 0.6, TRAVEL_S);
    }
    // Between which places the camera is: {a: the place it leaves (or null), b: the place it is
    // going to or on, u: 0..1 how far}.
    function placeMix(cur, t) {
        var d = cur.d, tr = travelOf(d);
        if (d.joinIn && !d.samePlace && d.cutIn != null && d.joinIn.place && t < d.cutIn + tr)
            return { a: d.joinIn.place, b: d.place, u: ease(t, d.cutIn, d.cutIn + tr) };
        return { a: null, b: d.place, u: 1 };
    }
    function setWorld(cur, t) {
        if (LOOK !== 'model-world' || !pack || !dioramas.length) return;
        if (WORLD === null) {
            WORLD = new T.Group();
            var roots = dioramas.map(function (d) { return d.root; });
            pack.scene.children.slice().forEach(function (c) {
                if (c.isLight || c.isCamera || roots.indexOf(c) >= 0 || c.userData.placeSet) return;
                WORLD.add(c);
            });
            pack.scene.add(WORLD);
            WORLD_BG = pack.scene.background;
            // The ground every plate stands on; it takes the tone of the place the camera is on.
            GROUND = setMesh(new T.CircleGeometry(260, 64), '#808080', 0.95);
            GROUND.rotation.x = -Math.PI / 2;
            GROUND.userData.placeSet = true;
            pack.scene.add(GROUND);
        }
        var own = !!(cur && cur.w > 0.5 && cur.d.place);
        WORLD.visible = !own;
        GROUND.visible = own;
        PLACES.forEach(function (pl) { pl.presence = 0; });
        if (!own) { pack.scene.background = WORLD_BG; return; }
        var mix = placeMix(cur, t), sky = setColor(SET_SKY[mix.b.setting] || SET_SKY.site),
            far = setColor(SET_FAR[mix.b.setting] || SET_FAR.site);
        mix.b.presence = mix.u;
        if (mix.a) {
            mix.a.presence = 1 - mix.u;
            sky = setColor(SET_SKY[mix.a.setting] || SET_SKY.site).lerp(sky, mix.u);
            far = setColor(SET_FAR[mix.a.setting] || SET_FAR.site).lerp(far, mix.u);
        }
        pack.scene.background = sky;
        GROUND.material.color.copy(far);
        var at = mix.a ? mix.a.pos.clone().lerp(mix.b.pos, mix.u) : mix.b.pos;
        GROUND.position.set(at.x, mix.b.pos.y - FLOOR_DROP * stage.spot.s, at.z);
        // A place's far backdrop (the night sky) fades in as the camera arrives and out as it leaves.
        PLACES.forEach(function (pl) {
            (pl.fade || []).forEach(function (f) {
                f.m.opacity = f.k * pl.presence;
                f.m.visible = pl.presence > 0.01;
            });
        });
    }
    // ---- Story scenes (user, 2026-12-03: "I want the whole scene to shift and move like it is
    // telling a story"): each scene its own set, objects that move and leave on the narration's
    // words, and a camera that changes shot every beat.
    var MOVE_S = 1.15, LEAVE_S = 0.6;
    function setColor(hex) {
        var keep = MUTE;
        MUTE = false;
        var c = srgb(hex);
        MUTE = keep;
        return c;
    }
    function setMesh(geo, hex, rough, metal, emissive) {
        var m = new T.MeshStandardMaterial({ color: setColor(hex), roughness: rough == null ? 0.85 : rough,
                                             metalness: metal || 0 });
        if (emissive) { m.emissive = setColor(emissive); m.emissiveIntensity = 1.4; }
        var mesh = new T.Mesh(geo, m);
        mesh.receiveShadow = true;
        return mesh;
    }
    // A place's set, in the scene's own units: a base plate PLATE_W x PLATE_D (the things stand
    // within x -4..4, z -2.6..2.6) with the setting's own surface and a few pieces on and behind it.
    function buildSet(setting, wide) {
        var g = new T.Group(), k, mesh, PW = Math.max(PLATE_W, wide || PLATE_W);
        var floor = { studio: '#d8d4cc', lab: '#ffffff', city: '#d2cbbd', night: '#1a2238', site: '#e3d4b2',
                      desk: '#ffffff', notebook: '#ffffff', map: '#ffffff' }[setting];
        if (!floor) return null;
        g.userData.fade = [];
        var thick = setting === 'notebook' || setting === 'map' ? 0.06 : 0.2;
        mesh = setMesh(new T.BoxGeometry(PW, thick, PLATE_D), floor, setting === 'lab' ? 0.35 : 0.9, setting === 'lab' ? 0.25 : 0);
        mesh.position.y = 0.004 - thick / 2;
        mesh.castShadow = true;
        var tex = setting === 'desk' ? woodTex() : setting === 'notebook' ? notebookTex() : setting === 'map' ? mapTex()
            : setting === 'lab' ? tileTex() : null;
        if (tex) {
            // The same grain, grid and terrain size as before, on a plate this size.
            tex = tex.clone();
            tex.wrapS = tex.wrapT = T.RepeatWrapping;
            var per = setting === 'desk' ? 17 : setting === 'notebook' ? 9.6 : setting === 'lab' ? 3 : 14;       // scene units per tile
            tex.repeat.set(PW / per, PLATE_D / per);
            tex.needsUpdate = true;
            // Only the top carries the picture; the sides are the plate's own tone.
            var side = new T.MeshStandardMaterial({ color: setColor(setting === 'desk' ? '#26282d' : setting === 'map' ? '#6f7c50'
                : setting === 'lab' ? '#59616c' : '#e9e5da'), roughness: 0.9 });
            var top = mesh.material;
            top.map = tex;
            if (setting === 'desk') top.roughness = 0.5;
            top.needsUpdate = true;
            mesh.material = [side, side, top, side, side, side];
        }
        g.add(mesh);
        // The wall behind the plate (user, 2026-12-03: "no blank backgrounds"): a painted backdrop
        // for the setting, as wide as the plate, so the top of the frame is never an empty colour.
        var bt = backdropTex(setting, PW);
        if (bt) {
            var bw = new T.Mesh(new T.PlaneGeometry(PW, BACK_H), new T.MeshStandardMaterial({ map: bt, roughness: 1, metalness: 0 }));
            bw.position.set(0, BACK_H / 2 - 0.2, -PLATE_D / 2 - 0.06);
            bw.receiveShadow = true;
            g.add(bw);
            var low = setMesh(new T.PlaneGeometry(PW, FLOOR_DROP), { desk: '#464a53', notebook: '#d6cebd', map: '#a3b085', site: '#ded4bc',
                                                                     city: '#d2cfc6', studio: '#d0ccc3', lab: '#161b22' }[setting] || '#b9b2a4', 1);
            low.position.set(0, -0.2 - FLOOR_DROP / 2 + 0.1, -PLATE_D / 2 - 0.06);
            g.add(low);
        }
        if (setting !== 'desk') {
            // What the plate stands on, down to the floor: a plain base in the setting's tone, with a toe kick.
            var baseTone = { notebook: '#b79877', map: '#8c6d50', lab: '#4c535e', night: '#141a2c', site: '#cdbe9e', city: '#bcb5a7',
                             studio: '#c0bcb4' }[setting] || '#a39a8c';
            var baseH = FLOOR_DROP - thick;
            var base = setMesh(new T.BoxGeometry(PW - 0.5, baseH - 0.3, PLATE_D - 0.5), baseTone, 0.85);
            base.position.set(0, -thick - (baseH - 0.3) / 2, 0);
            base.castShadow = true;
            g.add(base);
            var kick = setMesh(new T.BoxGeometry(PW - 0.9, 0.3, PLATE_D - 0.9), '#1d2126', 0.9);
            kick.position.set(0, -FLOOR_DROP + 0.15, 0);
            g.add(kick);
        }
        if (setting === 'site') {
            // Sand with a red dashed site line and two white blocks, like an architect's model.
            // (a dashed line all round the plate, a hand in from its edge)
            var dashAt = function (x, z, turn) {
                var dsh = setMesh(new T.BoxGeometry(0.42, 0.03, 0.08), '#d0533c', 0.8);
                dsh.position.set(x, 0.02, z);
                dsh.rotation.y = turn;
                g.add(dsh);
            };
            for (var dx = -PW / 2 + 0.6; dx <= PW / 2 - 0.6; dx += 0.84) { dashAt(dx, -PLATE_D / 2 + 0.4, 0); dashAt(dx, PLATE_D / 2 - 0.4, 0); }
            for (var dz = -PLATE_D / 2 + 0.9; dz <= PLATE_D / 2 - 0.9; dz += 0.84) { dashAt(-PW / 2 + 0.4, dz, Math.PI / 2); dashAt(PW / 2 - 0.4, dz, Math.PI / 2); }
            [[PW / 2 - 0.9, -2.5, 1.0, 1.2, 0.9], [-PW / 2 + 0.8, -2.4, 1.3, 0.7, 1.0]].forEach(function (b) {
                var bm = setMesh(new T.BoxGeometry(b[2], b[3], b[4]), '#f3eee4', 0.9);
                bm.position.set(b[0], b[3] / 2, b[1]);
                bm.castShadow = true;
                g.add(bm);
            });
        } else if (setting === 'desk') {
            // The desk seen from the front: a lighter edge along its top, then pedestals with three
            // drawers each and knee spaces between them, a chair at every knee space.
            var edge = setMesh(new T.BoxGeometry(PW, 0.055, 0.05), '#6c7280', 0.45);
            edge.position.set(0, -0.03, PLATE_D / 2 + 0.02);
            g.add(edge);
            var PED = 2.4, nKnee = Math.max(1, Math.round((PW - PED) / 6.9)), KNEE = (PW - (nKnee + 1) * PED) / nKnee;
            var zFront = PLATE_D / 2 - 0.45, pedH = FLOOR_DROP - 0.2, rc = seeded(5150);
            for (k = 0; k <= nKnee; k++) {
                var xp = -PW / 2 + PED / 2 + k * (PED + KNEE);
                var ped = setMesh(new T.BoxGeometry(PED, pedH, PLATE_D - 1.1), '#33363c', 0.6);
                ped.position.set(xp, -0.2 - pedH / 2, zFront - (PLATE_D - 1.1) / 2);
                ped.castShadow = true;
                g.add(ped);
                for (var dk = 0; dk < 3; dk++) {
                    var dy = -0.2 - 0.52 - dk * 0.86;
                    var drawer = setMesh(new T.BoxGeometry(PED - 0.32, 0.74, 0.06), '#3f434b', 0.55);
                    drawer.position.set(xp, dy, zFront + 0.03);
                    g.add(drawer);
                    var handle = setMesh(new T.BoxGeometry(0.62, 0.07, 0.07), '#a5adc3', 0.35, 0.7);
                    handle.position.set(xp, dy + 0.02, zFront + 0.1);
                    g.add(handle);
                }
                if (k === nKnee) break;
                // The knee space: an apron under the top, a dark back, and a chair pulled up to it.
                var xk = xp + PED / 2 + KNEE / 2;
                var apron = setMesh(new T.BoxGeometry(KNEE, 0.42, 0.1), '#292b30', 0.6);
                apron.position.set(xk, -0.2 - 0.21, zFront - 0.3);
                g.add(apron);
                var back = setMesh(new T.BoxGeometry(KNEE, pedH, 0.1), '#17191c', 0.9);
                back.position.set(xk, -0.2 - pedH / 2, -1.4);
                g.add(back);
                var chair = new T.Group(), fabric = ['#2b3038', '#3a2f2a', '#28343a'][Math.floor(rc() * 3) % 3];
                for (var sp5 = 0; sp5 < 5; sp5++) {
                    var foot = setMesh(new T.BoxGeometry(0.95, 0.08, 0.13), '#1d2126', 0.5, 0.4);
                    foot.rotation.y = sp5 * Math.PI * 2 / 5;
                    foot.position.set(Math.cos(sp5 * Math.PI * 2 / 5) * 0.42, 0.08, -Math.sin(sp5 * Math.PI * 2 / 5) * 0.42);
                    chair.add(foot);
                }
                var post = setMesh(new T.CylinderGeometry(0.07, 0.07, 1.25, 10), '#8d95a0', 0.35, 0.8);
                post.position.y = 0.72;
                chair.add(post);
                var seat = setMesh(new T.BoxGeometry(1.5, 0.22, 1.4), fabric, 0.9);
                seat.position.y = 1.42;
                seat.castShadow = true;
                chair.add(seat);
                var rest = setMesh(new T.BoxGeometry(1.42, 1.55, 0.17), fabric, 0.9);
                rest.position.set(0, 2.42, 0.66);
                rest.rotation.x = 0.1;
                rest.castShadow = true;
                chair.add(rest);
                chair.position.set(xk + (rc() - 0.5) * 0.9, -FLOOR_DROP, PLATE_D / 2 + 0.55 + rc() * 0.5);
                chair.rotation.y = (rc() - 0.5) * 0.7;
                g.add(chair);
            }
            // A sheet of paper at the back, a ruler and a pencil at the edges: the things stand on the walnut.
            var sheet = setMesh(new T.BoxGeometry(2.6, 0.02, 1.9), '#f4f1ea', 0.95);
            sheet.position.set(-PW / 2 + 1.6, 0.015, -2.1);
            sheet.rotation.y = 0.22;
            g.add(sheet);
            var ruler = setMesh(new T.BoxGeometry(4.2, 0.05, 0.4), '#aab3c8', 0.6);
            ruler.position.set(PW / 2 - 2.6, 0.03, PLATE_D / 2 - 0.4);
            ruler.rotation.y = 0.03;
            g.add(ruler);
            var note = setMesh(new T.BoxGeometry(1.5, 0.02, 1.1), '#d5e1fc', 0.95);
            note.position.set(PW / 2 - 1.3, 0.015, -2.4);
            note.rotation.y = -0.18;
            g.add(note);
        } else if (setting === 'notebook') {
            // Spiral rings along the top of the page.
            var nr = Math.floor((PW / 2 - 0.3) / 0.54);
            for (k = -nr; k <= nr; k++) {
                var ring = setMesh(new T.TorusGeometry(0.13, 0.025, 8, 18), '#8e959c', 0.35, 0.8);
                ring.rotation.y = Math.PI / 2;               // through the page's edge, not flat against it
                ring.position.set(k * 0.54, 0.02, -PLATE_D / 2 + 0.06);
                g.add(ring);
            }
        }
        if (setting === 'studio') {
            // A seamless backdrop behind: a paper sweep with a slight curve, along the BACK of the plate only
            // (user, 2026-12-14: "the 3D render background is overlapping the pathway"). The sweep was a
            // half-round of radius 5 whose two ends came forward to the middle of the plate, across the path
            // that now runs from place to place. Its ends stay 0.8 in front of its middle, behind everything.
            var SWEEP_R = 14, sweepHalf = Math.asin(Math.min(0.99, (PLATE_W / 2) / SWEEP_R));
            var wall = setMesh(new T.CylinderGeometry(SWEEP_R, SWEEP_R, 4.6, 48, 1, true, Math.PI - sweepHalf, 2 * sweepHalf), '#e6e2da', 0.95);
            wall.material.side = T.DoubleSide;
            wall.position.set(0, 2.3, -PLATE_D / 2 + 0.05 + SWEEP_R);
            wall.scale.x = PW / PLATE_W;
            g.add(wall);
        } else if (setting === 'lab') {
            // A data center hall (user, 2026-12-04: "It should look more like a data center with ... data
            // center walls and floor"): raised-floor tiles underfoot (the plate's own surface), the wall
            // of rack cabinets behind (the painted backdrop), and yellow safety lines along the aisle.
            [-PLATE_D / 2 + 0.34, PLATE_D / 2 - 0.34].forEach(function (z) {
                var lineM = setMesh(new T.BoxGeometry(PW - 0.5, 0.012, 0.09), '#e0b324', 0.7);
                lineM.position.set(0, 0.01, z);
                g.add(lineM);
            });
        } else if (setting === 'city') {
            // White model buildings along the back, like an architect's massing model.
            var rb = seeded(4117), bx = -PW / 2 + 0.6;
            while (bx < PW / 2 - 0.5) {
                var bw = 0.8 + 0.5 * rb(), bh = 1.3 + 2.4 * rb();
                var bm = setMesh(new T.BoxGeometry(bw, bh, 0.8 + 0.3 * rb()), '#f2eee6', 0.9);
                bm.position.set(bx + bw / 2, bh / 2, -2.6 - 0.2 * rb());
                bm.castShadow = true;
                g.add(bm);
                bx += bw + 0.25 + 0.3 * rb();
            }
        } else if (setting === 'night') {
            // The sky behind: deep navy overhead down to a blue glow on the horizon, stars and a pale
            // moon (an arc at the back only). It fades in as the camera arrives at this place.
            var skyTex = texCanvas(16, 256, function (cg, W, H) {
                var gr = cg.createLinearGradient(0, 0, 0, H);
                gr.addColorStop(0, '#04060f'); gr.addColorStop(0.55, '#0c1330'); gr.addColorStop(0.86, '#27356e'); gr.addColorStop(1, '#5a6bb0');
                cg.fillStyle = gr;
                cg.fillRect(0, 0, W, H);
            });
            var skyMat = new T.MeshBasicMaterial({ map: skyTex, side: T.BackSide, transparent: true, depthWrite: false });
            var sky = new T.Mesh(new T.CylinderGeometry(58, 58, 60, 48, 1, true, Math.PI * 0.6, Math.PI * 0.8), skyMat);
            sky.position.set(0, 29.5, 0);
            sky.renderOrder = -3;
            g.add(sky);
            var starMat = new T.MeshBasicMaterial({ color: 0xe8eeff, transparent: true, depthWrite: false });
            var rs = seeded(2027);
            for (k = 0; k < 220; k++) {
                var a = Math.PI * (0.62 + 0.76 * rs()), hgt = 4 + 46 * Math.pow(rs(), 0.8);
                var st = new T.Mesh(new T.SphereGeometry(0.07 + 0.16 * rs() * rs(), 6, 4), starMat);
                st.position.set(Math.sin(a) * 55, hgt, Math.cos(a) * 55);       // on the arc behind the scene
                st.renderOrder = -2;
                g.add(st);
            }
            var moonMat = new T.MeshBasicMaterial({ color: 0xf3ecd6, transparent: true, depthWrite: false });
            var moon = new T.Mesh(new T.SphereGeometry(0.9, 24, 16), moonMat);
            moon.position.set(16, 20, -44);
            moon.scale.set(3.4, 3.4, 3.4);
            moon.renderOrder = -1;
            g.add(moon);
            var haloMat = new T.MeshBasicMaterial({ color: 0xbfc8ff, transparent: true, opacity: 0.16, depthWrite: false });
            var halo = new T.Mesh(new T.SphereGeometry(0.9, 24, 16), haloMat);
            halo.position.copy(moon.position);
            halo.scale.set(5.6, 5.6, 5.6);
            halo.renderOrder = -2;
            g.add(halo);
            g.userData.fade = [{ m: skyMat, k: 1 }, { m: starMat, k: 1 }, { m: moonMat, k: 1 }, { m: haloMat, k: 0.16 }];
        }
        return g;
    }
    // ---- Backdrops: one painted wall per setting, drawn in bays about three units wide.
    var BACK_H = 4.6;
    function backdropTex(setting, PW) {
        if (setting === 'night') return null;                             // its own sky
        var H = 512, W = Math.min(4096, Math.max(512, Math.round(PW / BACK_H * H)));
        return texCanvas(W, H, function (g) {
            var r = seeded(setting.length * 7919 + Math.round(PW * 10)), u = H / BACK_H;      // u: pixels per unit
            var grad = function (a, b) { var q = g.createLinearGradient(0, 0, 0, H); q.addColorStop(0, a); q.addColorStop(1, b); g.fillStyle = q; g.fillRect(0, 0, W, H); };
            var pick = function (list) { return list[Math.floor(r() * list.length) % list.length]; };
            var frame = function (x, y, w, h, edge, inner) { g.fillStyle = edge; g.fillRect(x, y, w, h); g.fillStyle = inner; g.fillRect(x + 8, y + 8, w - 16, h - 16); };
            var chart = function (x, y, w, h, ink) {
                g.strokeStyle = ink; g.lineWidth = 4; g.lineJoin = 'round'; g.beginPath();
                for (var k = 0; k <= 6; k++) { var px = x + w * k / 6, py = y + h * (0.85 - 0.7 * Math.pow(k / 6, 1.6) + (r() - 0.5) * 0.14); if (k) g.lineTo(px, py); else g.moveTo(px, py); }
                g.stroke();
            };
            var bay = 3.0 * u, n = Math.max(1, Math.round(W / bay)), bw = W / n, i, k;
            if (setting === 'lab') {
                // A data hall's wall: rack cabinets side by side with rows of servers and status lights,
                // a cable tray with its cables overhead, and the cold aisle's light strip under it.
                grad('#1b222b', '#262e39');
                g.fillStyle = '#0f1318';
                g.fillRect(0, 0, W, H * 0.07);
                g.fillStyle = '#8f98a4';                                       // the tray: two rails and rungs
                g.fillRect(0, H * 0.085, W, 5);
                g.fillRect(0, H * 0.135, W, 5);
                for (var tx = 0; tx < W; tx += 26) g.fillRect(tx, H * 0.085, 4, H * 0.05);
                [['#e0b324', 0.098], ['#3b82f6', 0.108], ['#e2e8f0', 0.118], ['#f97316', 0.126]].forEach(function (c) {
                    g.fillStyle = c[0];
                    g.fillRect(0, H * c[1], W, 3);
                });
                var glowY = H * 0.175, gl = g.createLinearGradient(0, glowY - 26, 0, glowY + 40);
                gl.addColorStop(0, 'rgba(160,200,255,0)'); gl.addColorStop(0.4, 'rgba(190,220,255,0.75)'); gl.addColorStop(1, 'rgba(160,200,255,0)');
                g.fillStyle = gl;
                g.fillRect(0, glowY - 26, W, 66);
                g.fillStyle = '#e8f2ff';
                g.fillRect(0, glowY, W, 5);
                var cw = 0.66 * u, top = H * 0.24, bot = H * 0.955, cx = 6;
                while (cx < W - cw * 0.5) {
                    g.fillStyle = '#2f3741';                                   // the cabinet's frame
                    g.fillRect(cx, top, cw - 6, bot - top);
                    g.fillStyle = '#10141a';                                   // its mesh door
                    g.fillRect(cx + 7, top + 8, cw - 20, bot - top - 16);
                    if (r() < 0.14) {
                        // A blanked cabinet: vent slots, no servers.
                        g.fillStyle = '#232a33';
                        for (var vy = top + 22; vy < bot - 20; vy += 14) g.fillRect(cx + 14, vy, cw - 34, 5);
                    } else {
                        for (var sy = top + 16; sy < bot - 18; sy += 13) {
                            g.fillStyle = '#1b222b';                           // a server
                            g.fillRect(cx + 11, sy, cw - 28, 9);
                            var lit = r();
                            g.fillStyle = lit < 0.62 ? '#45c6ff' : lit < 0.86 ? '#3cc878' : lit < 0.95 ? '#f5b83d' : '#1b222b';
                            g.fillRect(cx + 14, sy + 3, 5, 3);
                            if (r() < 0.55) { g.fillStyle = '#45c6ff'; g.fillRect(cx + 22, sy + 3, 4, 3); }
                            g.fillStyle = 'rgba(120,140,165,0.35)';
                            g.fillRect(cx + 32, sy + 4, cw - 56, 1.5);
                        }
                    }
                    g.fillStyle = '#9aa4b1';                                   // the door's handle
                    g.fillRect(cx + cw - 17, (top + bot) / 2 - 18, 3, 36);
                    cx += cw;
                }
                g.fillStyle = '#0f1318';                                       // the kick plate along the floor
                g.fillRect(0, bot, W, H - bot);
            } else if (setting === 'desk') {
                // A study wall: bookshelves, a window, a pinboard, framed charts.
                grad('#5d626e', '#6c7280');
                g.fillStyle = 'rgba(26, 27, 30, 0.25)';
                g.fillRect(0, H * 0.74, W, 6);
                for (i = 0; i < n; i++) {
                    var x0 = i * bw + bw * 0.1, w0 = bw * 0.8, kind = (i + (PW > 12 ? 0 : 1)) % 4;
                    if (kind === 0 || kind === 2) {
                        for (var row = 0; row < 2; row++) {
                            var sy = H * (0.26 + row * 0.24);
                            g.fillStyle = '#32343b';
                            g.fillRect(x0, sy, w0, 10);
                            var bx = x0 + 6;
                            while (bx < x0 + w0 - 26) {
                                var bwid = 12 + r() * 16, bh = 46 + r() * 44;
                                g.fillStyle = pick(['#585c68', '#3f5f7a', '#a9b2c8', '#5d7a55', '#bfcae2', '#7a4f6a', '#c98a3a', '#2f3e52']);
                                g.fillRect(bx, sy - bh, bwid, bh);
                                g.fillStyle = 'rgba(255,255,255,0.25)';
                                g.fillRect(bx + bwid * 0.3, sy - bh + 8, bwid * 0.4, 5);
                                bx += bwid + 2 + (r() < 0.12 ? 22 : 0);
                            }
                        }
                    } else if (kind === 1) {
                        // A window with the day outside.
                        frame(x0 + w0 * 0.12, H * 0.08, w0 * 0.76, H * 0.52, '#d3def9', '#bfd6e6');
                        g.fillStyle = '#d9e8f2'; g.fillRect(x0 + w0 * 0.12 + 8, H * 0.08 + 8, w0 * 0.76 - 16, H * 0.2);
                        g.fillStyle = '#d3def9';
                        g.fillRect(x0 + w0 * 0.5 - 4, H * 0.08, 8, H * 0.52);
                        g.fillRect(x0 + w0 * 0.12, H * 0.33, w0 * 0.76, 8);
                    } else {
                        // A pinboard of notes.
                        frame(x0 + w0 * 0.08, H * 0.1, w0 * 0.84, H * 0.5, '#3d4149', '#8991a2');
                        for (k = 0; k < 6; k++) {
                            var nx = x0 + w0 * (0.14 + 0.25 * (k % 3)) + r() * 10, ny = H * (0.15 + 0.22 * Math.floor(k / 3)) + r() * 12;
                            g.fillStyle = pick(['#fbf7ea', '#d0dbf6', '#fbf7ea', '#cfe3f2']);
                            g.fillRect(nx, ny, w0 * 0.2, H * 0.17);
                            g.fillStyle = 'rgba(40,40,50,0.35)';
                            for (var ln = 0; ln < 4; ln++) g.fillRect(nx + 8, ny + 14 + ln * 14, w0 * 0.2 - 16 - (ln % 2) * 14, 4);
                            g.fillStyle = '#595e69'; g.beginPath(); g.arc(nx + w0 * 0.1, ny + 6, 5, 0, TAU2); g.fill();
                        }
                    }
                }
            } else if (setting === 'notebook') {
                // A planning wall: big sheets of graph paper with curves, cards and notes pinned up.
                grad('#e6dfd0', '#efe9dc');
                for (i = 0; i < n; i++) {
                    var px0 = i * bw + bw * 0.08, pw0 = bw * 0.84;
                    if (i % 2 === 0) {
                        g.fillStyle = '#fbfaf5'; g.fillRect(px0, H * 0.07, pw0, H * 0.56);
                        g.strokeStyle = 'rgba(80, 130, 200, 0.28)'; g.lineWidth = 2;
                        for (k = 1; k < 9; k++) { g.beginPath(); g.moveTo(px0 + pw0 * k / 9, H * 0.07); g.lineTo(px0 + pw0 * k / 9, H * 0.63); g.stroke(); }
                        for (k = 1; k < 6; k++) { g.beginPath(); g.moveTo(px0, H * (0.07 + 0.56 * k / 6)); g.lineTo(px0 + pw0, H * (0.07 + 0.56 * k / 6)); g.stroke(); }
                        chart(px0 + pw0 * 0.08, H * 0.14, pw0 * 0.84, H * 0.42, pick(['#e23b2e', '#2f6fde', '#1f8a5b']));
                    } else {
                        for (k = 0; k < 7; k++) {
                            var cx0 = px0 + pw0 * (0.04 + 0.33 * (k % 3)) + r() * 8, cy0 = H * (0.08 + 0.2 * Math.floor(k / 3)) + r() * 10;
                            g.fillStyle = pick(['#f6e58a', '#f9c9a0', '#cfe3f2', '#fbfaf5', '#d8ecc8']);
                            g.fillRect(cx0, cy0, pw0 * 0.27, H * 0.16);
                            g.fillStyle = 'rgba(40,40,50,0.4)';
                            for (var l2 = 0; l2 < 3; l2++) g.fillRect(cx0 + 8, cy0 + 14 + l2 * 15, pw0 * 0.27 - 16 - l2 * 10, 5);
                        }
                    }
                }
            } else if (setting === 'map') {
                // A wall map: land, contour lines, rivers, a dotted route and pins.
                grad('#b4c294', '#c3cfa6');
                g.strokeStyle = 'rgba(70, 90, 50, 0.3)'; g.lineWidth = 3;
                for (k = 0; k < 14; k++) {
                    g.beginPath();
                    var yy = H * (0.04 + 0.72 * r());
                    g.moveTo(0, yy);
                    for (var xx = 0; xx <= W; xx += 40) g.lineTo(xx, yy + Math.sin(xx / 110 + k * 1.7) * 26);
                    g.stroke();
                }
                g.strokeStyle = '#6f9fc0'; g.lineWidth = 9;
                g.beginPath(); g.moveTo(0, H * 0.3);
                for (xx = 0; xx <= W; xx += 30) g.lineTo(xx, H * 0.34 + Math.sin(xx / 170) * 60);
                g.stroke();
                g.setLineDash([16, 14]); g.strokeStyle = '#c0392b'; g.lineWidth = 5;
                g.beginPath(); g.moveTo(0, H * 0.55);
                for (xx = 0; xx <= W; xx += 50) g.lineTo(xx, H * 0.5 + Math.cos(xx / 230) * 50);
                g.stroke(); g.setLineDash([]);
                for (i = 0; i < n * 2; i++) {
                    var mx = (i + 0.3 + 0.4 * r()) * bw / 2, my = H * (0.12 + 0.5 * r());
                    g.fillStyle = '#c0392b'; g.beginPath(); g.arc(mx, my, 9, 0, TAU2); g.fill();
                    g.fillStyle = '#fbfaf5'; g.beginPath(); g.arc(mx, my, 3.5, 0, TAU2); g.fill();
                }
            } else {
                // Open air (site, city) or a studio sweep: a soft sky down to a pale horizon, far blocks.
                if (setting === 'studio') grad('#f3f0ea', '#dedad1'); else grad('#cfdfea', setting === 'site' ? '#efe6d0' : '#e6e3da');
                var far = setting === 'studio' ? null : (setting === 'site' ? '#ddd2b6' : '#cfd5da');
                if (far) {
                    var fx = 0;
                    while (fx < W) {
                        var fw = 30 + r() * 70, fh = H * (0.08 + 0.3 * r() * (setting === 'city' ? 1.3 : 0.5));
                        g.fillStyle = far;
                        g.fillRect(fx, H * 0.7 - fh, fw, fh);
                        fx += fw + 6 + r() * 30;
                    }
                    g.fillStyle = far; g.fillRect(0, H * 0.7, W, H * 0.3);
                    if (setting === 'site') {
                        // Two cranes on the skyline.
                        g.strokeStyle = '#c0392b'; g.lineWidth = 5;
                        for (i = 0; i < Math.max(1, n / 2); i++) {
                            var kx = (i * 2 + 0.6) * bw;
                            g.beginPath(); g.moveTo(kx, H * 0.7); g.lineTo(kx, H * 0.2); g.lineTo(kx + bw * 0.5, H * 0.2); g.moveTo(kx, H * 0.2); g.lineTo(kx - bw * 0.15, H * 0.2); g.stroke();
                        }
                    }
                } else {
                    // Studio lights on stands at each end.
                    [W * 0.06, W * 0.94].forEach(function (lx) {
                        g.fillStyle = '#3a3f45'; g.fillRect(lx - 3, H * 0.3, 6, H * 0.5);
                        g.fillStyle = '#fbfaf5'; g.fillRect(lx - 46, H * 0.12, 92, 96);
                        g.strokeStyle = '#3a3f45'; g.lineWidth = 5; g.strokeRect(lx - 46, H * 0.12, 92, 96);
                    });
                }
            }
        });
    }
    // A data hall's raised floor: square tiles with seams and corner pins, a perforated one here and there.
    function tileTex() {
        return texCanvas(512, 512, function (g, W, H) {
            var r = seeded(60204), n = 4, t = W / n;
            for (var ty = 0; ty < n; ty++) {
                for (var tx = 0; tx < n; tx++) {
                    var v = Math.round(196 + (r() - 0.5) * 12), x = tx * t, y = ty * t;
                    g.fillStyle = 'rgb(' + v + ',' + (v + 5) + ',' + (v + 12) + ')';
                    g.fillRect(x, y, t, t);
                    if (r() < 0.22) {
                        g.fillStyle = 'rgba(70, 80, 95, 0.55)';               // an airflow tile: rows of holes
                        for (var hy = 0; hy < 7; hy++) for (var hx = 0; hx < 7; hx++) {
                            g.beginPath();
                            g.arc(x + 20 + hx * 15, y + 20 + hy * 15, 3.4, 0, Math.PI * 2);
                            g.fill();
                        }
                    }
                    g.fillStyle = 'rgba(90, 100, 115, 0.6)';                  // the pins at its corners
                    [[10, 10], [t - 10, 10], [10, t - 10], [t - 10, t - 10]].forEach(function (c) {
                        g.beginPath();
                        g.arc(x + c[0], y + c[1], 2.4, 0, Math.PI * 2);
                        g.fill();
                    });
                }
            }
            g.strokeStyle = 'rgba(105, 115, 130, 0.85)';
            g.lineWidth = 3;
            for (var k = 0; k <= n; k++) {
                g.beginPath(); g.moveTo(k * t, 0); g.lineTo(k * t, H); g.stroke();
                g.beginPath(); g.moveTo(0, k * t); g.lineTo(W, k * t); g.stroke();
            }
        });
    }
    // A notebook page: blue grid, a red margin.
    function notebookTex() {
        return texCanvas(512, 512, function (g, W, H) {
            g.fillStyle = '#fbf9f3';
            g.fillRect(0, 0, W, H);
            g.strokeStyle = 'rgba(80, 130, 200, 0.35)';
            g.lineWidth = 2;
            for (var i = 0; i <= W; i += 32) { g.beginPath(); g.moveTo(i, 0); g.lineTo(i, H); g.stroke(); g.beginPath(); g.moveTo(0, i); g.lineTo(W, i); g.stroke(); }
            g.strokeStyle = 'rgba(210, 70, 70, 0.55)';
            g.lineWidth = 3;
            g.beginPath(); g.moveTo(64, 0); g.lineTo(64, H); g.stroke();
        });
    }
    // A terrain map: green land with soft contours and blue rivers (after JoshSullivanSpace's map).
    function mapTex() {
        return texCanvas(1024, 1024, function (g, W, H) {
            var r = seeded(20261203);
            g.fillStyle = '#7d8a5a';
            g.fillRect(0, 0, W, H);
            for (var i = 0; i < 260; i++) {
                g.fillStyle = 'rgba(' + (95 + r() * 40 | 0) + ',' + (110 + r() * 40 | 0) + ',' + (60 + r() * 30 | 0) + ',0.35)';
                g.beginPath();
                g.arc(r() * W, r() * H, 20 + r() * 90, 0, Math.PI * 2);
                g.fill();
            }
            g.strokeStyle = 'rgba(60, 70, 40, 0.35)';
            g.lineWidth = 2;
            for (i = 0; i < 26; i++) {
                g.beginPath();
                var y = r() * H;
                g.moveTo(0, y);
                for (var x = 0; x <= W; x += 32) g.lineTo(x, y + Math.sin(x / 90 + i) * 26 + (r() - 0.5) * 10);
                g.stroke();
            }
            g.strokeStyle = '#5b8fb0';
            for (i = 0; i < 4; i++) {
                g.lineWidth = 4 + r() * 5;
                g.beginPath();
                var yy = r() * H;
                g.moveTo(0, yy);
                for (x = 0; x <= W; x += 24) g.lineTo(x, yy + Math.sin(x / 140 + i * 2) * 60);
                g.stroke();
            }
        });
    }
    // Where an object is at time t: where it came in, then each of its moves in turn.
    function poseAt(it, t) {
        var P = it.p0, x = P.x, z = P.z, lift = P.lift, size = P.size, turn = P.turn;
        (it.moves || []).forEach(function (m) {
            var u = ease(t, m.t, m.t + MOVE_S);
            if (u <= 0) return;
            x += (+m.x - x) * u; z += (+m.z - z) * u; lift += (+m.lift - lift) * u;
            size += (Math.max(0.3, +m.size || 1) * (it.gk || 1) - size) * u; turn += (+m.turn - turn) * u;
        });
        return { x: x, z: z, lift: lift, size: size, turn: turn };
    }
    var propItems = [];
    // One of the video's props (film.props), standing `size` tall at x, y, z,
    // turned `turn` radians; parent null leaves it unattached (pop-up pieces).
    function makeProp(k, parent, x, y, z, size, turn) {
        var o = PROPS[k];
        if (!o) return null;
        var made = (KIT[o.kind] || KIT.box)({ kind: o.kind, color: o.color || '', text: o.text || '', logo: o.logo || '',
                                              shape: o.shape || '', label: '' }, 20 + k);
        var g = new T.Group();
        g.add(made.g);
        var bb = new T.Box3().setFromObject(made.g);
        var h = Math.max(0.2, bb.max.y - Math.min(0, bb.min.y));
        var wd = Math.max(0.2, bb.max.x - bb.min.x, bb.max.z - bb.min.z);
        var sc = Math.min(size / h, (size * 1.4) / wd);
        g.scale.set(sc, sc, sc);
        g.position.set(x, y + (FLOATS[o.kind] ? 0.35 * size : 0), z);
        g.rotation.y = turn || 0;
        g.traverse(function (m) { if (m.isMesh) m.castShadow = true; });
        if (parent) parent.add(g);
        propItems.push({ g: g, made: made, y: g.position.y, k: k, float: !!FLOATS[o.kind] });
        return g;
    }
    function animateProps(t) {
        propItems.forEach(function (p) {
            if (p.made.spin) p.made.spin.rotation.z = -t * 1.1;
            if (p.float) p.g.position.y = p.y + 0.05 * Math.sin(t * 1.5 + p.k);
        });
    }
    var labelsEl = null, capEl = null, capFor = '';
    var FONT = 'Inter, "Helvetica Neue", Arial, sans-serif';
    var BOT_COLORS = [0xa78bfa, 0x4c8dff, 0x5dbea3, 0x6bcb77, 0xa07858];
    var SHIRTS = [0xe25b2a, 0x2456d6, 0x1f9d55, 0xf2b705, 0x9b5de5];
    var FLOATS = { cloud: 2.0, browser: 0.9, bubble: 1.7, check: 1.2, cross: 1.2, question: 1.2, star: 1.2, brand: 0.3, shield: 0.35 };

    function hexOr(c, d) {
        return (typeof c === 'string' && /^#[0-9a-fA-F]{6}$/.test(c)) ? parseInt(c.slice(1), 16) : d;
    }
    function basic(color) { return new T.MeshBasicMaterial({ color: srgb(color), toneMapped: false }); }
    function glowMat(color, k) {
        var m = mat(color, 0.4);
        m.emissive = srgb(color);
        m.emissiveIntensity = k == null ? 0.9 : k;
        return m;
    }
    function cyl(rt, rb, h, color, x, y, z, parent, seg) {
        return addMesh(new T.CylinderGeometry(rt, rb, h, seg || 24), mat(color, 0.5), x, y, z, parent);
    }
    function ball(r, color, x, y, z, parent) {
        return addMesh(new T.SphereGeometry(r, 20, 14), mat(color, 0.45), x, y, z, parent);
    }
    function fit(g, text, x, y, maxW, size, weight, color, align) {
        text = String(text || '');
        g.font = weight + ' ' + size + 'px ' + FONT;
        while (size > 10 && g.measureText(text).width > maxW) {
            size -= 2;
            g.font = weight + ' ' + size + 'px ' + FONT;
        }
        g.fillStyle = color;
        g.textAlign = align || 'center';
        g.textBaseline = 'middle';
        g.fillText(text, x, y);
    }
    // Words wrapped to at most `maxLines` lines no wider than maxW, the largest size from `size`
    // down that fits; drawn from (x, y) down, left aligned (or centred). Returns the height used.
    function wrapFit(g, text, x, y, maxW, size, weight, color, maxLines, align, minSize) {
        var words = String(text || '').split(/\s+/).filter(Boolean), lines = [], px = size;
        for (; px >= (minSize || 16); px -= 2) {
            g.font = weight + ' ' + px + 'px ' + FONT;
            lines = [];
            var cur = '';
            for (var i = 0; i < words.length; i++) {
                var trial = cur ? cur + ' ' + words[i] : words[i];
                if (cur && g.measureText(trial).width > maxW) { lines.push(cur); cur = words[i]; } else cur = trial;
            }
            if (cur) lines.push(cur);
            var widest = 0;
            lines.forEach(function (ln) { widest = Math.max(widest, g.measureText(ln).width); });
            if (lines.length <= maxLines && widest <= maxW) break;
        }
        g.fillStyle = color;
        g.textAlign = align || 'left';
        g.textBaseline = 'top';
        lines.slice(0, maxLines).forEach(function (ln, i) { g.fillText(ln, x, y + i * px * 1.16); });
        return { h: Math.min(lines.length, maxLines) * px * 1.16, px: px, lines: lines.length };
    }
    function rrect(g, x, y, w, h, r) {
        g.beginPath();
        g.moveTo(x + r, y);
        g.arcTo(x + w, y, x + w, y + h, r);
        g.arcTo(x + w, y + h, x, y + h, r);
        g.arcTo(x, y + h, x, y, r);
        g.arcTo(x, y, x + w, y, r);
        g.closePath();
    }
    // A flat screen or page (always lit, so it reads like a display).
    // A texture from a data-URI picture. It is drawn as soon as the image is
    // decoded (a few milliseconds); until then the board shows plain white.
    // Pictures still decoding: the renderer waits for 0 before its first frame.
    var TEX_PENDING = 0;
    window.__s3dTexPending = function () { return TEX_PENDING; };
    function picTex(uri, linear) {
        var c = document.createElement('canvas');
        c.width = 64; c.height = 64;
        var g = c.getContext('2d');
        g.fillStyle = linear ? '#8080ff' : '#ffffff';       // a flat normal map until it loads
        g.fillRect(0, 0, 64, 64);
        var tex = linear ? new T.CanvasTexture(c) : markSRGB(new T.CanvasTexture(c));
        if (!uri) return tex;
        var img = new Image();
        img.decoding = 'sync';
        TEX_PENDING++;
        img.onerror = function () { TEX_PENDING = Math.max(0, TEX_PENDING - 1); };
        img.onload = function () {
            TEX_PENDING = Math.max(0, TEX_PENDING - 1);
            var k = Math.min(1, 2048 / Math.max(img.naturalWidth, img.naturalHeight));
            c.width = Math.max(2, Math.round(img.naturalWidth * k));
            c.height = Math.max(2, Math.round(img.naturalHeight * k));
            c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
            // The card may already hold the 64 px placeholder (the object was drawn before its
            // picture decoded) and cannot grow it: drop it, so the real picture is uploaded whole.
            // Without this a model on screen in the first frames stayed plain white (2026-12-03).
            tex.dispose();
            tex.needsUpdate = true;
            if (window.__xvRepaint) window.__xvRepaint();      // a paused preview draws the frame again
        };
        img.src = uri;
        return tex;
    }
    // A texture printed on a curved front: a plane of w x h, bent so each point
    // sits on surf(x, y) (the front's depth there) plus a hair, at (x, y) in parent.
    function printOn(tex, w, h, surf, x, y, parent) {
        var geo = new T.PlaneGeometry(w, h, 36, 12), pos = geo.attributes.position;
        for (var i = 0; i < pos.count; i++) pos.setZ(i, surf(pos.getX(i), pos.getY(i)) + 0.006);
        pos.needsUpdate = true;
        var m = new T.Mesh(geo, new T.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false }));
        m.position.set(x, y, 0);
        m.renderOrder = 2;
        parent.add(m);
        return m;
    }
    // Letters only (a clear canvas): see-through around them.
    function clearPlate(w, h, tex, x, y, z, parent, round) {
        var geo = round ? new T.CircleGeometry(w / 2, 40) : new T.PlaneGeometry(w, h);
        var m = new T.Mesh(geo, new T.MeshBasicMaterial({ map: tex, toneMapped: false, transparent: true, depthWrite: false }));
        m.position.set(x, y, z);
        m.renderOrder = 3;
        parent.add(m);
        return m;
    }
    function plate(w, h, tex, x, y, z, parent) {
        var m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: tex, toneMapped: false }));
        m.position.set(x, y, z);
        parent.add(m);
        return m;
    }
    function browserTex(text, dark) {
        return texCanvas(512, 320, function (g) {
            g.fillStyle = dark ? '#121a2b' : '#f8fafc';
            g.fillRect(0, 0, 512, 320);
            g.fillStyle = dark ? '#1f2a40' : '#e2e8f0';
            g.fillRect(0, 0, 512, 46);
            ['#f05252', '#f5b83d', '#3cc878'].forEach(function (c, i) {
                g.fillStyle = c;
                g.beginPath();
                g.arc(24 + i * 22, 23, 7, 0, TAU2);
                g.fill();
            });
            g.fillStyle = dark ? '#0c1322' : '#ffffff';
            rrect(g, 96, 10, 396, 26, 13);
            g.fill();
            if (text) fit(g, text, 112, 24, 370, 17, 600, dark ? '#c7d2e3' : '#475569', 'left');
            g.fillStyle = dark ? '#3b4a66' : '#1e293b';
            rrect(g, 28, 70, 300, 30, 8);
            g.fill();
            g.fillStyle = dark ? '#26324a' : '#cbd5e1';
            [118, 146, 174].forEach(function (y, i) { rrect(g, 28, y, [440, 400, 330][i], 14, 7); g.fill(); });
            g.fillStyle = '#4c8dff';
            rrect(g, 28, 214, 150, 74, 10);
            g.fill();
            g.fillStyle = dark ? '#26324a' : '#cbd5e1';
            [222, 248, 274].forEach(function (y, i) { rrect(g, 200, y, [270, 230, 190][i], 12, 6); g.fill(); });
        });
    }
    var TAU2 = Math.PI * 2;
    var windowTexCache = {};
    function windowTex(wall) {
        if (windowTexCache[wall]) return windowTexCache[wall];
        var tex = texCanvas(128, 256, function (g) {
            g.fillStyle = '#' + ('000000' + wall.toString(16)).slice(-6);
            g.fillRect(0, 0, 128, 256);
            for (var r = 0; r < 9; r++) {
                for (var c = 0; c < 4; c++) {
                    var lit = ((r * 7 + c * 3) % 5) < 3;
                    g.fillStyle = lit ? '#ffe1a8' : '#3b4658';
                    g.fillRect(12 + c * 28, 14 + r * 27, 18, 16);
                }
            }
        });
        windowTexCache[wall] = tex;
        return tex;
    }
    // A board's words, whole (user, 2026-12-03: a board read "no substantial deliberate" with its
    // last word cut off): the letters get smaller until every word fits, on up to five lines.
    function boardTex(text, bg, fg, w, h, size) {
        return texCanvas(w || 512, h || 256, function (g, W, H) {
            if (bg) {                     // no bg: the letters only, on a clear canvas
                g.fillStyle = bg;
                g.fillRect(0, 0, W, H);
            }
            // An emoji answer fills its bubble or screen (user, 2026-12-23, of a laughing face that was a dot in its
            // bubble: "if there are emoticons in the 3D style they need to be larger").
            var raw = String(text || '').trim();
            if (raw && raw.length <= 12 && !/[A-Za-z0-9]/.test(raw) && /[\u203C-\u3299\uD83C-\uDBFF]/.test(raw)) {
                var count = Math.max(1, Array.from(raw.replace(/[\s\uFE0F\u200D]/g, '')).length);
                var epx = Math.floor(Math.min(H * 0.78, W * 0.84 / count));
                g.font = epx + 'px "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif';
                g.textAlign = 'center';
                g.textBaseline = 'middle';
                g.fillStyle = fg || '#121824';
                g.fillText(raw, W / 2, H / 2 + epx * 0.06);
                return;
            }
            var words = String(text || '').split(/\s+/).filter(Boolean), px = size || 64, lines = [];
            for (; px >= 18; px -= 4) {
                g.font = '700 ' + px + 'px ' + FONT;
                lines = [];
                var cur = '';
                words.forEach(function (wd) {
                    var trial = cur ? cur + ' ' + wd : wd;
                    if (cur && g.measureText(trial).width > W * 0.86) { lines.push(cur); cur = wd; } else cur = trial;
                });
                if (cur) lines.push(cur);
                if (lines.length <= 5 && lines.length * px * 1.16 <= H * 0.9) break;
            }
            var step = px * 1.16, top = H / 2 - step * (lines.length - 1) / 2;
            lines.forEach(function (ln, i) { fit(g, ln, W / 2, top + step * i, W * 0.9, px, 700, fg); });
        });
    }
    // A disc that faces the camera, with a picture on its front.
    function badge(r, rim, tex, parent) {
        var geo = new T.CylinderGeometry(r, r, 0.12, 40);
        geo.rotateX(Math.PI / 2);
        geo.rotateZ(Math.PI / 2);
        var side = mat(rim, 0.4, 0.2);
        var front = new T.MeshBasicMaterial({ map: tex, toneMapped: false });
        var m = new T.Mesh(geo, [side, front, side]);
        m.castShadow = true;
        parent.add(m);
        return m;
    }
    function symbolTex(sym, bg) {
        return texCanvas(256, 256, function (g) {
            g.fillStyle = bg;
            g.fillRect(0, 0, 256, 256);
            g.strokeStyle = '#ffffff';
            g.fillStyle = '#ffffff';
            g.lineWidth = 26;
            g.lineCap = 'round';
            g.lineJoin = 'round';
            g.beginPath();
            if (sym === 'check') { g.moveTo(70, 132); g.lineTo(112, 172); g.lineTo(188, 88); g.stroke(); }
            else if (sym === 'cross') { g.moveTo(80, 80); g.lineTo(176, 176); g.moveTo(176, 80); g.lineTo(80, 176); g.stroke(); }
            else if (sym === 'star') {
                for (var si = 0; si < 10; si++) {
                    var sr = si % 2 ? 38 : 92, sa = -Math.PI / 2 + si * Math.PI / 5;
                    g[si ? 'lineTo' : 'moveTo'](128 + sr * Math.cos(sa), 134 + sr * Math.sin(sa));
                }
                g.closePath(); g.fill();
            }
            else fit(g, '?', 128, 136, 200, 170, 800, '#ffffff');
        });
    }
    var LOGO_SRC = null;        // logos that come with a 3D thing (a product the user named: no slide has its picture)
    function logoSource(key) {
        if (!key) return null;
        var el = document.querySelector('img[data-logo="' + key + '"]');
        if (el && el.getAttribute('src')) return el.getAttribute('src');
        var im = document.querySelector('image[data-logo="' + key + '"]');
        if (im) return im.getAttribute('href') || im.getAttributeNS('http://www.w3.org/1999/xlink', 'href');
        if (!LOGO_SRC) {
            LOGO_SRC = {};
            (film.scenes || []).forEach(function (sc) {
                (sc.objects || []).forEach(function (o) { var lk = o.logo || o.screen_logo; if (lk && o.logo_src) LOGO_SRC[lk] = o.logo_src; });
            });
        }
        return LOGO_SRC[key] || null;
    }
    function brandTex(key, name) {
        var canvas = document.createElement('canvas');
        canvas.width = canvas.height = 256;
        var g = canvas.getContext('2d');
        function base() {
            g.fillStyle = '#ffffff';
            g.fillRect(0, 0, 256, 256);
        }
        base();
        var initials = String(name || key || '?').replace(/[^A-Za-z0-9 ]/g, '').split(' ').filter(Boolean)
            .map(function (w) { return w[0]; }).join('').slice(0, 2).toUpperCase() || '?';
        fit(g, initials, 128, 132, 190, 120, 800, '#121824');
        var tex = markSRGB(new T.CanvasTexture(canvas));
        var src = logoSource(key);
        if (src) {
            var img = new Image();
            img.onload = function () {
                base();
                var k = Math.min(170 / img.naturalWidth, 170 / img.naturalHeight);
                var w = img.naturalWidth * k, h = img.naturalHeight * k;
                // A one-colour logo on the white coin is drawn black (an off-white mark would vanish).
                var mono = window.__xvMonoTone ? window.__xvMonoTone(img) === 'mono' : false;
                if (mono) {
                    var c = document.createElement('canvas');
                    c.width = Math.max(2, Math.round(w)); c.height = Math.max(2, Math.round(h));
                    var cg = c.getContext('2d');
                    cg.drawImage(img, 0, 0, c.width, c.height);
                    cg.globalCompositeOperation = 'source-in';
                    cg.fillStyle = '#111418';
                    cg.fillRect(0, 0, c.width, c.height);
                    g.drawImage(c, 128 - w / 2, 128 - h / 2, w, h);
                } else g.drawImage(img, 128 - w / 2, 128 - h / 2, w, h);
                tex.needsUpdate = true;
            };
            img.src = src;
        }
        return tex;
    }
    // A flat slab with rounded corners and softly bevelled edges, lying on its
    // bottom at y = 0 (a laptop's base and lid).
    function roundSlab(w, d, h, r, material, parent) {
        var x = -w / 2, y = -d / 2, bev = Math.min(0.012, h / 3), s = new T.Shape();
        s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
        s.lineTo(x + w, y + d - r); s.quadraticCurveTo(x + w, y + d, x + w - r, y + d);
        s.lineTo(x + r, y + d); s.quadraticCurveTo(x, y + d, x, y + d - r);
        s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
        var geo = new T.ExtrudeGeometry(s, { depth: Math.max(0.001, h - 2 * bev), bevelEnabled: true, bevelThickness: bev,
                                             bevelSize: bev, bevelSegments: 3, curveSegments: 10 });
        geo.rotateX(-Math.PI / 2);
        geo.translate(0, bev, 0);
        return addMesh(geo, material, 0, 0, 0, parent);
    }
    // A laptop keyboard seen from above: dark keys in rows, a wide space bar.
    function keysTex() {
        return texCanvas(640, 256, function (g, W, H) {
            g.fillStyle = '#2a2e35';
            g.fillRect(0, 0, W, H);
            var rows = [14, 14, 13, 12, 11], pad = 10, kh = (H - pad * 2) / 6 - 4;
            rows.forEach(function (n, r) {
                var kw = (W - pad * 2) / n - 5, y = pad + r * (kh + 4);
                for (var i = 0; i < n; i++) {
                    g.fillStyle = '#111318';
                    rrect(g, pad + i * (kw + 5), y, kw, kh, 5);
                    g.fill();
                }
            });
            var y5 = pad + 5 * (kh + 4), sw = (W - pad * 2);
            [[0, 0.11], [0.12, 0.11], [0.24, 0.13], [0.38, 0.36], [0.75, 0.12], [0.88, 0.12]].forEach(function (k) {
                g.fillStyle = '#111318';
                rrect(g, pad + k[0] * sw, y5, k[1] * sw - 5, kh, 5);
                g.fill();
            });
        });
    }
    // A wooden pencil along +y, its point up: a painted six-sided body, a metal
    // ferrule with ridges, a pink eraser, a sharpened cone of bare wood and a graphite tip.
    function makePencil(paint) {
        var g = new T.Group(), L = 1.0, R = 0.036;
        var body = addMesh(new T.CylinderGeometry(R, R, L, 6), mat(paint, 0.42, 0, true), 0, L / 2, 0, g);
        body.rotation.y = Math.PI / 6;
        addMesh(new T.CylinderGeometry(R * 1.02, R * 1.02, 0.11, 20), mat(0xc9ced6, 0.28, 0.5), 0, -0.055, 0, g);
        [-0.02, -0.055, -0.09].forEach(function (y) {
            addMesh(new T.TorusGeometry(R * 1.04, 0.004, 6, 20), mat(0xaeb4bd, 0.3, 0.5), 0, y, 0, g).rotation.x = Math.PI / 2;
        });
        var er = addMesh(new T.CylinderGeometry(R * 0.98, R * 0.98, 0.07, 20), mat(0xf28b9b, 0.75), 0, -0.145, 0, g);
        er.scale.set(1, 1, 1);
        addMesh(new T.SphereGeometry(R * 0.98, 20, 10, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2), mat(0xf28b9b, 0.75), 0, -0.18, 0, g);
        addMesh(new T.CylinderGeometry(0.009, R, 0.15, 24), mat(0xe8c99c, 0.8), 0, L + 0.075, 0, g);
        addMesh(new T.ConeGeometry(0.009, 0.03, 16), mat(0x2b2b2e, 0.35, 0.2), 0, L + 0.165, 0, g);
        return g;
    }
    // A ballpoint pen along +y, its point up: a glossy barrel, a rubber grip,
    // a chrome cone and tip, and a cap at the back with a pocket clip.
    function makePen(barrel) {
        var g = new T.Group(), R = 0.04, gloss = mat(barrel, 0.22, 0.05), chrome = mat(0xdfe3ea, 0.18, 0.55);
        addMesh(new T.CylinderGeometry(R, R * 0.96, 0.72, 28), gloss, 0, 0.36, 0, g);
        addMesh(new T.CylinderGeometry(R * 1.04, R * 1.04, 0.22, 28), mat(0x23262c, 0.85), 0, 0.83, 0, g);
        addMesh(new T.CylinderGeometry(R * 0.5, R * 1.0, 0.1, 28), chrome, 0, 0.99, 0, g);
        addMesh(new T.SphereGeometry(0.008, 12, 8), mat(0x9aa0a8, 0.2, 0.6), 0, 1.045, 0, g);
        addMesh(new T.CylinderGeometry(R * 1.1, R * 1.1, 0.3, 28), gloss, 0, -0.14, 0, g);
        addMesh(new T.SphereGeometry(R * 1.1, 24, 10, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2), gloss, 0, -0.29, 0, g);
        box(0.018, 0.26, 0.012, 0xdfe3ea, 0, -0.12, R * 1.1 + 0.012, g).material = chrome;
        addMesh(new T.SphereGeometry(0.014, 12, 8), chrome, 0, -0.005, R * 1.1 + 0.016, g);
        return g;
    }
    function extrude(shape, depth, color, parent) {
        var geo = new T.ExtrudeGeometry(shape, { depth: depth, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.02, bevelSegments: 2 });
        geo.translate(0, 0, -depth / 2);
        var m = new T.Mesh(geo, mat(color, 0.45));
        m.castShadow = true;
        m.receiveShadow = true;
        parent.add(m);
        return m;
    }

    // A chart's data from its text: "MMLU 88, GPQA 71.5%, SWE-bench $4.2B".
    // Items are split on ", " or ";" (so 1,200 stays one number).
    function chartData(text) {
        var out = [];
        String(text || '').split(/\s*[;|]\s*|,\s+/).forEach(function (part) {
            var m = part.trim().match(/^(.*?)[\s:=]*([-+]?[$€£]?\d[\d.,]*\s*(?:%|[kKmMbBtT]n?\b|x\b)?)$/);
            if (!m) return;
            var v = parseFloat(m[2].replace(/[^\d.\-]/g, ''));
            if (!isFinite(v)) return;
            out.push({ label: m[1].trim().slice(0, 16), shown: m[2].replace(/\s+/g, ''), v: v });
        });
        return out.slice(0, 6);
    }
    // A value tag above a bar: a white pill with the number.
    function tagTex(text) {
        return texCanvas(256, 112, function (g, W, H) {
            g.fillStyle = 'rgba(15,23,42,0.18)';
            rrect(g, 10, 14, W - 20, H - 20, 40);
            g.fill();
            g.fillStyle = '#ffffff';
            rrect(g, 8, 8, W - 16, H - 22, 40);
            g.fill();
            fit(g, text, W / 2, 8 + (H - 22) / 2 + 2, W - 44, 64, 800, '#0f172a');
        });
    }
    // A bar at u (0..1) of its height; its value tag rides on top and fades in near the end.
    function setBar(b, u) {
        var base = b.userData.base == null ? 0.06 : b.userData.base;
        b.scale.y = u;
        b.position.y = b.userData.full * u / 2 + base;
        var tag = b.userData.tag;
        if (tag) {
            tag.position.y = base + b.userData.full * u + 0.2;
            tag.material.opacity = clamp((u - 0.6) / 0.35, 0, 1);
            tag.visible = tag.material.opacity > 0.01;
        }
    }

    // The kit. Each maker returns { g } (and bars or wheels when they move).
    // Custom models (user 2026-12-02: "more customized 3D objects being rendered through each
    // scene"): a named thing from the script that Claude designed from parts
    // (explainer_models3d.py). Each part is a shape with its real colour and a finish, maybe
    // repeated in a row (step) or a ring (turn); the whole model is fitted to its span and
    // stood on the ground, facing the camera.
    var MODEL_GEO = {};
    function modelFinish(hex, finish) {
        var c = srgb(hex || '#cfcfcf');
        if (finish === 'steel') return new T.MeshStandardMaterial({ color: c, metalness: 0.72, roughness: 0.32 });
        if (finish === 'chrome') return new T.MeshStandardMaterial({ color: c, metalness: 0.95, roughness: 0.14 });
        if (finish === 'glass') return new T.MeshStandardMaterial({ color: c, metalness: 0.1, roughness: 0.08, transparent: true, opacity: 0.62 });
        if (finish === 'glow') return new T.MeshStandardMaterial({ color: c, emissive: c, emissiveIntensity: 0.85, roughness: 0.4 });
        if (finish === 'rubber') return new T.MeshStandardMaterial({ color: c, roughness: 0.96, metalness: 0 });
        if (finish === 'satin') return new T.MeshStandardMaterial({ color: c, roughness: 0.48, metalness: 0.05 });
        return new T.MeshStandardMaterial({ color: c, roughness: 0.84, metalness: 0 });
    }
    function modelGeo(p) {
        var s = p.size || [1, 1, 1], pts = p.points || [];
        var key = p.shape + ':' + JSON.stringify(s) + ':' + JSON.stringify(pts);
        if (MODEL_GEO[key]) return MODEL_GEO[key];
        var g = null, i;
        if (p.shape === 'box') g = new T.BoxGeometry(s[0], s[1], s[2]);
        else if (p.shape === 'cylinder') g = new T.CylinderGeometry(s[0], s[1], s[2], 32);
        else if (p.shape === 'cone') g = new T.ConeGeometry(s[0], s[1], 32);
        else if (p.shape === 'sphere') g = new T.SphereGeometry(s[0], 28, 18);
        else if (p.shape === 'capsule') g = T.CapsuleGeometry ? new T.CapsuleGeometry(s[0], Math.max(0.0001, s[1]), 8, 20)
            : new T.CylinderGeometry(s[0], s[0], s[1] + 2 * s[0], 20);
        else if (p.shape === 'torus') g = new T.TorusGeometry(s[0], s[1], 14, 40, ((s[2] || 360) * Math.PI) / 180);
        else if (p.shape === 'lathe' && pts.length >= 2) {
            var prof = [];
            for (i = 0; i < pts.length; i++) prof.push(new T.Vector2(Math.max(0, pts[i][0]), pts[i][1]));
            g = new T.LatheGeometry(prof, 40);
        } else if (p.shape === 'extrude' && pts.length >= 3) {
            var sh = new T.Shape();
            sh.moveTo(pts[0][0], pts[0][1]);
            for (i = 1; i < pts.length; i++) sh.lineTo(pts[i][0], pts[i][1]);
            sh.closePath();
            var depth = Math.max(0.001, s[2] || 0.1);
            g = new T.ExtrudeGeometry(sh, { depth: depth, bevelEnabled: false });
            g.translate(0, 0, -depth / 2);
        }
        if (g) MODEL_GEO[key] = g;
        return g;
    }
    function buildModel(m) {
        var g = new T.Group(), body = new T.Group();
        g.add(body);
        var R = Math.PI / 180;
        (m.parts || []).forEach(function (p) {
            var geo = modelGeo(p);
            if (!geo) return;
            var material = modelFinish(p.color, p.finish);
            var rep = p.repeat || {}, n = Math.max(1, Math.min(64, +rep.count || 1));
            var step = rep.step || [0, 0, 0], turn = +rep.turn || 0;
            for (var k = 0; k < n; k++) {
                var ring = new T.Group();
                ring.rotation.y = turn * k * R;
                var mesh = new T.Mesh(geo, material);
                mesh.position.set((p.pos[0] || 0) + step[0] * k, (p.pos[1] || 0) + step[1] * k, (p.pos[2] || 0) + step[2] * k);
                mesh.rotation.set((p.rot[0] || 0) * R, (p.rot[1] || 0) * R, (p.rot[2] || 0) * R);
                mesh.castShadow = true;
                mesh.receiveShadow = true;
                ring.add(mesh);
                if (p.text && p.shape === 'box') {
                    // Words on the part's front face, on its own colour, light or dark by contrast.
                    var sz = p.size, hx = String(p.color || '#cfcfcf').replace('#', '');
                    var lum = (0.299 * parseInt(hx.substr(0, 2), 16) + 0.587 * parseInt(hx.substr(2, 2), 16) + 0.114 * parseInt(hx.substr(4, 2), 16)) / 255;
                    plate(sz[0] * 0.94, sz[1] * 0.8, boardTex(p.text, p.color || '#cfcfcf', lum > 0.55 ? '#1d2126' : '#f6f1e7', 512, 256, 96),
                          0, 0, sz[2] / 2 + 0.002, mesh);
                }
                body.add(ring);
            }
        });
        fitBody(body, m.span);
        return { g: g, spin: m.motion === 'spin' ? body : null };
    }
    // Fit: its largest dimension is its span; it stands on the ground, centred.
    function fitBody(body, span) {
        var bb = new T.Box3().setFromObject(body);
        if (bb.isEmpty()) return;
        var size = bb.getSize(new T.Vector3());
        var k2 = (+span || 2) / Math.max(size.x, size.y, size.z, 0.001);
        body.scale.set(k2, k2, k2);
        bb.setFromObject(body);
        var c = bb.getCenter(new T.Vector3());
        body.position.set(-c.x, -bb.min.y, -c.z);
    }
    // A Meshy model (explainer_models3d: a textured mesh from Meshy's text-to-3D), carried once
    // per page in film.meshes: positions 16-bit over the model's box, normals 8-bit, UVs 16-bit
    // over their own box, the base colour texture a JPEG data URI (glTF UVs: no flip).
    var MESHES = film.meshes || {}, MESH_GEO = {};
    function b64u8(str) {
        var bin = atob(str || ''), n = bin.length, u = new Uint8Array(n);
        for (var i = 0; i < n; i++) u[i] = bin.charCodeAt(i);
        return u;
    }
    function meshGeo(key, i, p, box) {
        var id = key + ':' + i;
        if (MESH_GEO[id]) return MESH_GEO[id];
        var n = p.n, k, q = new Int16Array(b64u8(p.pos).buffer), pos = new Float32Array(n * 3);
        var lo = [box[0], box[1], box[2]], ext = [box[3] - box[0], box[4] - box[1], box[5] - box[2]];
        for (k = 0; k < n * 3; k++) pos[k] = lo[k % 3] + ((q[k] + 32767) / 65534) * ext[k % 3];
        var geo = new T.BufferGeometry();
        geo.setAttribute('position', new T.BufferAttribute(pos, 3));
        if (p.nrm) {
            var qn = new Int8Array(b64u8(p.nrm).buffer), nr = new Float32Array(n * 3);
            for (k = 0; k < n * 3; k++) nr[k] = qn[k] / 127;
            geo.setAttribute('normal', new T.BufferAttribute(nr, 3));
        }
        if (p.uv && p.uvbox) {
            var qu = new Uint16Array(b64u8(p.uv).buffer), ub = p.uvbox, uv = new Float32Array(n * 2);
            for (k = 0; k < n * 2; k++) {
                uv[k] = k % 2 ? ub[1] + (qu[k] / 65535) * (ub[3] - ub[1]) : ub[0] + (qu[k] / 65535) * (ub[2] - ub[0]);
            }
            geo.setAttribute('uv', new T.BufferAttribute(uv, 2));
        }
        var ib = b64u8(p.idx).buffer;
        geo.setIndex(new T.BufferAttribute(p.i32 ? new Uint32Array(ib) : new Uint16Array(ib), 1));
        if (!p.nrm) geo.computeVertexNormals();
        MESH_GEO[id] = geo;
        return geo;
    }
    // Soft studio reflections for the Meshy models' real materials (a white room with
    // light panels, prefiltered once): without them metal and paint read flat and dull.
    var STUDIO_ENV = null;
    function studioEnv() {
        if (STUDIO_ENV !== null) return STUDIO_ENV;
        if (!pack || !pack.renderer) return false;          // too early: try again later
        STUDIO_ENV = false;
        try {
            if (!T.PMREMGenerator) return STUDIO_ENV;
            var room = new T.Scene();
            var shell = new T.Mesh(new T.SphereGeometry(20, 32, 16),
                new T.MeshBasicMaterial({ color: 0x8d8a85, side: T.BackSide }));
            room.add(shell);
            var floor = new T.Mesh(new T.PlaneGeometry(40, 40), new T.MeshBasicMaterial({ color: 0x4a4744 }));
            floor.rotation.x = -Math.PI / 2;
            floor.position.y = -6;
            room.add(floor);
            [[0, 14, 0, 16, 1, 10, 3.2], [-15, 5, 6, 1, 8, 12, 1.6], [15, 6, -4, 1, 6, 10, 1.2], [4, 4, 16, 10, 6, 1, 0.9]]
                .forEach(function (b) {
                    var panel = new T.Mesh(new T.BoxGeometry(b[3], b[4], b[5]),
                        new T.MeshBasicMaterial({ color: new T.Color(b[6], b[6], b[6]) }));
                    panel.position.set(b[0], b[1], b[2]);
                    room.add(panel);
                });
            var pm = new T.PMREMGenerator(pack.renderer);
            STUDIO_ENV = pm.fromScene(room, 0.04).texture;
            pm.dispose();
        } catch (e) { STUDIO_ENV = false; }
        return STUDIO_ENV;
    }

    // ---- What a thing shows on its own face (user, 2026-12-08: "when you use a laptop make sure to put the symbol,
    // icon, logo, or text on the screen to represent that thing ... a dialog box on the screen of the laptop with
    // check boxes or numbered steps"; "for code shows the code icon </> on the paper or on screen not blank paper
    // or blank screen"). o.screen says what: "</>" (code), "steps: A | B | C", "checklist: A | x B | C",
    // "logo: key", or a short title. The face is found on the model itself: its largest flat side (a device's
    // screen stands up and faces its keyboard; a stack of paper shows its top sheet).
    var MESH_FACE = {}, FACE_FILL = 0.97;          // how much of the side the picture covers
    function modelFace(body, key, paper) {
        var id = key + (paper ? ':p' : ':s');
        if (MESH_FACE[id] !== undefined) return MESH_FACE[id];
        body.updateMatrixWorld(true);
        var bb = new T.Box3().setFromObject(body), size = bb.getSize(new T.Vector3()), mid = bb.getCenter(new T.Vector3());
        var span = Math.max(size.x, size.y, size.z, 0.001), cell = span * 0.035, bins = {};
        var a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), ab = new T.Vector3(), ac = new T.Vector3(), n = new T.Vector3();
        var inv = new T.Matrix4().copy(body.parent.matrixWorld).invert(), mw = new T.Matrix4();
        function eachTri(fn) {
            body.traverse(function (m) {
                if (!m.isMesh || !m.geometry || !m.geometry.attributes.position) return;
                var pos = m.geometry.attributes.position, idx = m.geometry.index;
                mw.multiplyMatrices(inv, m.matrixWorld);
                var count = idx ? idx.count : pos.count, stride = Math.max(1, Math.floor(count / 3 / 60000)) * 3;
                for (var i = 0; i + 2 < count; i += stride) {
                    a.fromBufferAttribute(pos, idx ? idx.getX(i) : i).applyMatrix4(mw);
                    b.fromBufferAttribute(pos, idx ? idx.getX(i + 1) : i + 1).applyMatrix4(mw);
                    c.fromBufferAttribute(pos, idx ? idx.getX(i + 2) : i + 2).applyMatrix4(mw);
                    n.crossVectors(ab.subVectors(b, a), ac.subVectors(c, a));
                    var area = n.length() / 2;
                    if (area < 1e-9) continue;
                    n.normalize();
                    fn(area, n.x * a.x + n.y * a.y + n.z * a.z);
                }
            });
        }
        eachTri(function (area, d) {
            if (paper ? n.y < 0.3 : Math.abs(n.y) > 0.8) return;             // paper: a side that looks up; a screen: one that stands
            var k = Math.round(n.x * 5) + ',' + Math.round(n.y * 5) + ',' + Math.round(n.z * 5) + ',' + Math.round(d / cell);
            var bin = bins[k] || (bins[k] = { area: 0, n: new T.Vector3(), c: new T.Vector3() });
            bin.area += area;
            bin.n.addScaledVector(n, area);
            bin.c.addScaledVector(a, area / 3).addScaledVector(b, area / 3).addScaledVector(c, area / 3);
        });
        var best = null, bestScore = 0;
        Object.keys(bins).forEach(function (k) {
            var bin = bins[k], nn = bin.n.clone().normalize(), cen = bin.c.clone().multiplyScalar(1 / bin.area);
            // A screen faces the rest of its device (the keyboard, the stand's front); a lid's back does not.
            var toward = nn.dot(new T.Vector3().subVectors(mid, cen).setY(0)) / span;
            // A model stands with its front to the viewer (+z): of a slab's two sides (a tablet on a stand, whose stand is
            // BEHIND the screen) the front one is the screen (user, 2026-12-16: "if there is an ipad you need to put
            // something on the screen": its checklist was drawn on the tablet's back).
            var score = bin.area * (paper ? 1 + (cen.y - bb.min.y) / span : 1 + clamp(toward * 6, -0.6, 0.6) + (Math.abs(toward) < 0.02 && nn.z > 0 ? 0.3 : 0) + clamp(nn.z, -1, 1) * 0.7);
            if (score > bestScore) { bestScore = score; best = { n: nn, cen: cen, area: bin.area }; }
        });
        var face = null;
        if (best && best.area > span * span * 0.03) {
            var up = new T.Vector3(0, 1, 0);
            if (Math.abs(best.n.y) > 0.9) up.set(0, 0, -1);                 // lying flat: the far edge is its top
            up.addScaledVector(best.n, -up.dot(best.n)).normalize();
            var right = new T.Vector3().crossVectors(up, best.n).normalize();
            // The whole side is measured, every triangle of it (user, 2026-12-09: "the banking app is not centered
            // on the phone": a sample of the side's first triangles covered one corner of the screen only).
            var us = [], vs = [], lifts = [], p = new T.Vector3(), d0 = best.n.dot(best.cen);
            eachTri(function (area, d) {
                // A made model's screen is not perfectly flat: how far its bumps stand out, so the picture sits in
                // front of all of them and none shows through it (a laptop's screen showed through its checklist).
                if (n.dot(best.n) > 0.5) [a, b, c].forEach(function (v) { var h = best.n.dot(v) - d0; if (h > 0 && h < cell * 3) { p.copy(v).sub(best.cen); lifts.push([h, p.dot(right), p.dot(up)]); } });
                if (n.dot(best.n) < 0.94) return;
                [a, b, c].forEach(function (v) {
                    if (Math.abs(best.n.dot(v) - d0) > cell * 1.5) return;
                    p.copy(v).sub(best.cen);
                    us.push(p.dot(right)); vs.push(p.dot(up));
                });
            });
            us.sort(function (x, y) { return x - y; }); vs.sort(function (x, y) { return x - y; });
            var q = function (arr, f) { return arr[Math.min(arr.length - 1, Math.max(0, Math.round(f * (arr.length - 1))))]; };
            var u0 = q(us, 0.02), u1 = q(us, 0.98), v0 = q(vs, 0.02), v1 = q(vs, 0.98);
            // The picture sits ON the screen (user, 2026-12-16: "the image is not showing aligned in the laptop frame -
            // there are gaps": lifted clear of the lid's raised rim it floated in front of the lid and slid off it
            // when seen from the side). Only what stands out INSIDE the screen counts (a tablet's glass over its
            // panel), never the rim round it; the depth offset in addFace wins the small bumps.
            var mu = (u1 - u0) * 0.14, mv = (v1 - v0) * 0.14;
            var inside = lifts.filter(function (L) { return L[1] > u0 + mu && L[1] < u1 - mu && L[2] > v0 + mv && L[2] < v1 - mv; })
                .map(function (L) { return L[0]; }).sort(function (x, y) { return x - y; });
            var lift = inside.length > 8 ? Math.min(span * 0.03, q(inside, 0.9)) : 0;
            if (u1 - u0 > span * 0.15 && v1 - v0 > span * 0.1) {
                face = { n: best.n, up: up, right: right, w: (u1 - u0) * FACE_FILL, h: (v1 - v0) * FACE_FILL,
                         at: best.cen.clone().addScaledVector(right, (u0 + u1) / 2).addScaledVector(up, (v0 + v1) / 2).addScaledVector(best.n, span * 0.006 + lift) };
            }
        }
        MESH_FACE[id] = face;
        return face;
    }
    // Is an uploaded "logo" really a picture of a screen (a screenshot, a photo)? A logo is small, or has a
    // see-through or plain white ground around it; a screenshot is large and painted to all four corners.
    function screenShot(img) {
        try {
            if (Math.min(img.naturalWidth, img.naturalHeight) < 320) return false;
            var c = document.createElement('canvas'), n = 24;
            c.width = n; c.height = n;
            var g = c.getContext('2d');
            g.drawImage(img, 0, 0, n, n);
            var d = g.getImageData(0, 0, n, n).data, plain = 0;
            [[1, 1], [n - 2, 1], [1, n - 2], [n - 2, n - 2]].forEach(function (p) {
                var i = (p[1] * n + p[0]) * 4;
                if (d[i + 3] < 200 || (d[i] > 238 && d[i + 1] > 238 && d[i + 2] > 238)) plain++;
            });
            return plain <= 1;
        } catch (e) { return false; }
    }
    // What a device's screen shows. A screen about someone's posts on X (its words or the thing's caption say so)
    // is X itself: the logo and the name ("Elon's posts" -> "x: Elon Musk").
    function xScreen(o) {
        var spec = String(o.screen || ''), what = spec + ' ' + String(o.label || '');
        if (/^\s*(steps|checklist|logo|x)\s*:|^\s*<\s*\/\s*>|^\s*code\s*$/i.test(spec) || o.screen_paper) return spec;
        if (!/\b(posts?|tweets?|posted)\b/i.test(what) && !/\bon x\b/i.test(what)) return spec;
        return 'x: ' + (/\b(elon|musk)/i.test(what) ? 'Elon Musk' : '');
    }
    function screenTex(spec, paper, aspect) {
        var W = 1024, H = Math.max(360, Math.min(2400, Math.round(W / Math.max(0.42, Math.min(2.6, aspect || 1.6)))));
        var raw = String(spec || '').trim(), m = /^(steps|checklist|logo|title|x)\s*:\s*(.*)$/i.exec(raw);
        var mode = /^<\s*\/\s*>$|^code$/i.test(raw) ? 'code' : m ? m[1].toLowerCase() : 'title', rest = m ? m[2] : raw;
        var ink = paper ? '#1d2433' : '#e8edf7', soft = paper ? '#c9d1de' : '#33415c', accent = paper ? '#2f6fd6' : '#6cb2ff';
        var c = document.createElement('canvas');
        c.width = W; c.height = H;
        var g = c.getContext('2d');
        var bar = paper ? 0 : Math.round(H * 0.1);
        function base() {
            if (!paper) {                                                   // a screen has round corners, as the device has
                var r = Math.min(W, H) * 0.07;
                g.beginPath();
                g.moveTo(r, 0); g.arcTo(W, 0, W, H, r); g.arcTo(W, H, 0, H, r); g.arcTo(0, H, 0, 0, r); g.arcTo(0, 0, W, 0, r);
                g.closePath(); g.clip();
            }
            g.fillStyle = paper ? '#fbfaf6' : '#0f1626';
            g.fillRect(0, 0, W, H);
            if (!paper) {
                g.fillStyle = '#1c2740';
                g.fillRect(0, 0, W, bar);
                ['#f05252', '#f5b83d', '#3cc878'].forEach(function (col, i) { g.fillStyle = col; g.beginPath(); g.arc(bar * 0.55 + i * bar * 0.5, bar / 2, bar * 0.16, 0, Math.PI * 2); g.fill(); });
            }
        }
        function lines(x, y0, rows, rowH, widths) {
            for (var i = 0; i < rows; i++) {
                g.fillStyle = i % 3 === 1 ? accent : soft;
                g.globalAlpha = i % 3 === 1 ? 0.55 : 1;
                g.fillRect(x + (i % 4 === 2 ? W * 0.05 : 0), y0 + i * rowH, W * widths[i % widths.length], rowH * 0.36);
                g.globalAlpha = 1;
            }
        }
        base();
        var tex = markSRGB(new T.CanvasTexture(c));
        if (mode === 'code') {
            fit(g, '</>', W / 2, bar + (H - bar) * 0.46, W * 0.62, H * 0.42, 800, accent);
            lines(W * 0.1, bar + (H - bar) * 0.76, 3, (H - bar) * 0.07, [0.5, 0.72, 0.38]);
        } else if (mode === 'steps' || mode === 'checklist') {
            var parts = rest.split(/\s*[;:]\s*/), title = parts.length > 1 && rest.indexOf('|') > rest.indexOf(parts[0]) + parts[0].length ? parts.shift() : '';
            var items = (title ? rest.slice(rest.indexOf(parts[0])) : rest).split('|').map(function (s) { return s.trim(); }).filter(Boolean).slice(0, 5);
            var top = bar + (H - bar) * (title ? 0.24 : 0.08), rowH = (H - top - H * 0.06) / Math.max(3, items.length), bx = W * 0.09, sz = Math.min(rowH * 0.62, W * 0.075);
            if (title) fit(g, title, W / 2, bar + (H - bar) * 0.13, W * 0.84, (H - bar) * 0.12, 800, ink);
            items.forEach(function (t, i) {
                var cy = top + rowH * (i + 0.5), done = /^x\s+/i.test(t);
                t = t.replace(/^x\s+/i, '');
                g.lineWidth = Math.max(4, sz * 0.12);
                if (mode === 'steps') {
                    g.fillStyle = accent; g.beginPath(); g.arc(bx + sz / 2, cy, sz * 0.52, 0, Math.PI * 2); g.fill();
                    fit(g, String(i + 1), bx + sz / 2, cy + sz * 0.04, sz * 0.8, sz * 0.72, 800, paper ? '#ffffff' : '#0f1626');
                } else {
                    g.strokeStyle = done ? '#3cc878' : (paper ? '#5b6577' : '#8ea0c0');
                    g.strokeRect(bx, cy - sz / 2, sz, sz);
                    if (done) { g.beginPath(); g.moveTo(bx + sz * 0.2, cy); g.lineTo(bx + sz * 0.43, cy + sz * 0.24); g.lineTo(bx + sz * 0.82, cy - sz * 0.26); g.stroke(); }
                }
                fit(g, t, bx + sz * 1.5, cy + sz * 0.04, W * 0.9 - bx - sz * 1.5, sz * 0.78, 600, ink, 'left');
            });
        } else if (mode === 'x') {
            // 𝕏 A person's posts on X (user, 2026-12-19: "for any Elon Posts graphic phone -- show X logo with Elon
            // Musk as the graphic"): X's black screen, the X logo large, the name under it. "x: Elon Musk".
            g.fillStyle = '#000000'; g.fillRect(0, 0, W, H);
            var xs = Math.min(W * 0.46, H * 0.34), xy = H * (rest ? 0.36 : 0.5) - xs / 2;
            g.save();
            g.translate(W / 2 - xs / 2, xy); g.scale(xs / 24, xs / 24);
            g.fillStyle = '#f2f5f8';
            g.fill(new Path2D('M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z'));
            g.restore();
            if (rest) {
                fit(g, rest, W / 2, xy + xs + H * 0.1, W * 0.84, H * 0.1, 800, '#f2f5f8');
                g.fillStyle = '#2f3336'; g.fillRect(W * 0.2, xy + xs + H * 0.19, W * 0.6, Math.max(4, H * 0.006));
            }
        } else if (mode === 'logo') {
            var src = logoSource(rest.trim().toLowerCase());
            fit(g, '</>', W / 2, bar + (H - bar) * 0.5, W * 0.5, H * 0.34, 800, accent);        // until the logo is in (or when there is none)
            if (src) {
                var img = new Image();
                img.onload = function () {
                    var k, w, h;
                    if (screenShot(img)) {
                        // What was uploaded is a picture of the product's screen, not a logo: it fills the device's
                        // screen edge to edge (user, 2026-12-16: "the laptop images are not filling up the screen").
                        g.fillStyle = '#05070b'; g.fillRect(0, 0, W, H);
                        k = Math.max(W / img.naturalWidth, H / img.naturalHeight); w = img.naturalWidth * k; h = img.naturalHeight * k;
                        g.drawImage(img, (W - w) / 2, Math.min(0, (H - h) * 0.12), w, h);     // (a tall page: its top part)
                    } else {
                        g.fillStyle = '#ffffff'; g.fillRect(0, 0, W, H);
                        k = Math.min(W * 0.62 / img.naturalWidth, H * 0.66 / img.naturalHeight); w = img.naturalWidth * k; h = img.naturalHeight * k;
                        g.drawImage(img, (W - w) / 2, (H - h) / 2, w, h);
                    }
                    tex.needsUpdate = true;
                    if (window.__xvRepaint) window.__xvRepaint();
                };
                img.src = src;
            }
        } else {
            var words = rest.split('|').map(function (s) { return s.trim(); }).filter(Boolean);
            fit(g, words[0] || '', W / 2, bar + (H - bar) * (words[1] ? 0.36 : 0.44), W * 0.84, (H - bar) * 0.2, 800, ink);
            if (words[1]) fit(g, words[1], W / 2, bar + (H - bar) * 0.58, W * 0.8, (H - bar) * 0.11, 500, paper ? '#4a5568' : '#a9b6d1');
            lines(W * 0.18, bar + (H - bar) * 0.76, 2, (H - bar) * 0.07, [0.64, 0.44]);
        }
        tex.needsUpdate = true;
        return tex;
    }
    // The user's own picture on a device's screen (user, 2026-12-15: "put it on the screen of the laptop or
    // computers in the 3D animations"): the whole picture, on a dark screen with the device's round corners.
    function screenPicTex(uri, aspect) {
        var W = 1536, H = Math.max(480, Math.min(2400, Math.round(W / Math.max(0.42, Math.min(2.6, aspect || 1.6)))));
        var c = document.createElement('canvas');
        c.width = W; c.height = H;
        var g = c.getContext('2d'), r = Math.min(W, H) * 0.05;
        g.beginPath();
        g.moveTo(r, 0); g.arcTo(W, 0, W, H, r); g.arcTo(W, H, 0, H, r); g.arcTo(0, H, 0, 0, r); g.arcTo(0, 0, W, 0, r);
        g.closePath(); g.clip();
        g.fillStyle = '#05070b';
        g.fillRect(0, 0, W, H);
        var tex = markSRGB(new T.CanvasTexture(c));
        if (!uri) return tex;
        var img = new Image();
        img.decoding = 'sync';
        TEX_PENDING++;
        img.onerror = function () { TEX_PENDING = Math.max(0, TEX_PENDING - 1); };
        img.onload = function () {
            TEX_PENDING = Math.max(0, TEX_PENDING - 1);
            // The picture fills the screen edge to edge (user, 2026-12-16: "the laptop images are not filling up the
            // screen"); of a picture taller than the screen, the top part shows.
            var k = Math.max(W / img.naturalWidth, H / img.naturalHeight), w = img.naturalWidth * k, h = img.naturalHeight * k;
            g.drawImage(img, (W - w) / 2, Math.min(0, (H - h) * 0.12), w, h);
            tex.needsUpdate = true;
            if (window.__xvRepaint) window.__xvRepaint();
        };
        img.src = uri;
        return tex;
    }
    function addFace(made, body, key, o) {
        try {
            var paper = !!o.screen_paper, face = modelFace(body, key, paper);
            if (!face) return;
            var m = new T.Mesh(new T.PlaneGeometry(face.w, face.h), new T.MeshBasicMaterial({ map: o.screen === 'picture' ? screenPicTex(o.screen_src, face.w / face.h) : screenTex(xScreen(o), paper, face.w / face.h), toneMapped: false, transparent: !paper,
                polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -24 }));      // (drawn over the screen's own bumps)
            m.renderOrder = 3;
            m.position.copy(face.at);
            m.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(face.right, face.up, face.n));
            made.g.add(m);
        } catch (e) { /* the thing shows without it */ }
    }
    // A country's map has a colour, never white (user, 2026-12-10: "make all of the country shapes colored
    // instead of white. for bad countries like China make it red for european countries use green or blue").
    // The model of a map comes back from Meshy near white whatever colour was asked for, so the app colours
    // it: the object's own colour when it has one that is not white or grey, else by the country: red for the
    // story's rival states, green or blue for Europe (the same country always the same one), blue for the
    // United States, and one of four other colours for the rest.
    var MAP_RED = /\b(china|prc|russia|north korea|dprk|iran|belarus)\b/i;
    var MAP_EUROPE = /\b(europe|european union|eu|uk|united kingdom|britain|england|scotland|wales|ireland|france|germany|spain|portugal|italy|netherlands|holland|belgium|luxembourg|switzerland|austria|denmark|norway|sweden|finland|iceland|poland|czechia|czech republic|slovakia|hungary|romania|bulgaria|greece|croatia|slovenia|serbia|estonia|latvia|lithuania|ukraine|malta|cyprus)\b/i;
    var MAP_OTHER = ['#f5a623', '#14b8a6', '#a855f7', '#e879a6'];
    function mapCountry(o) {
        if (!o || o.kind !== 'model') return '';
        var m = String(o.text || '').match(/\bmap\b[^,.]*?\b(?:shape|outline) of\s+(?:the\s+)?([^,.]+)/i);
        return m ? m[1].trim() : '';
    }
    // A city's star sits ON its country's map, where the city is (user, 2026-12-11: "if there is a city
    // on a country the star should show up on the map itself": Beijing's star floated beside China).
    // [east-west, south-north] as shares of the map's width (-0.5 west .. 0.5 east) and height (0 .. 1).
    var MAP_CITIES = {
        beijing: [0.27, 0.68], shanghai: [0.36, 0.42], shenzhen: [0.25, 0.12], 'hong kong': [0.26, 0.1],
        wuhan: [0.2, 0.38], chengdu: [0.0, 0.36], hangzhou: [0.34, 0.38],
        moscow: [-0.42, 0.35], 'st petersburg': [-0.44, 0.5], 'saint petersburg': [-0.44, 0.5],
        washington: [0.36, 0.5], 'new york': [0.4, 0.62], 'san francisco': [-0.45, 0.5], 'silicon valley': [-0.45, 0.47],
        'los angeles': [-0.4, 0.3], seattle: [-0.42, 0.9], austin: [-0.02, 0.15], memphis: [0.15, 0.4],
        chicago: [0.17, 0.65], boston: [0.44, 0.7],
        london: [0.3, 0.15], paris: [0.05, 0.75], berlin: [0.3, 0.7], brussels: [0.0, 0.6], kyiv: [-0.1, 0.75],
        tehran: [-0.1, 0.75], pyongyang: [-0.2, 0.35], seoul: [-0.15, 0.75], tokyo: [0.2, 0.4],
        'new delhi': [-0.1, 0.72], delhi: [-0.1, 0.72], bengaluru: [-0.1, 0.2], bangalore: [-0.1, 0.2],
        taipei: [0.2, 0.9], riyadh: [0.1, 0.55], 'abu dhabi': [-0.1, 0.4], dubai: [0.2, 0.6]
    };
    var MAP_STAR_FRONT = 0.24;                   // in front of the map's face, so the star is not inside it
    function cityOnMap(o, dx) {
        var name = String((o && (o.label || o.text)) || '').toLowerCase().replace(/[^a-z ]+/g, ' ').replace(/\s+/g, ' ').trim();
        for (var k in MAP_CITIES) if (name === k || (' ' + name + ' ').indexOf(' ' + k + ' ') >= 0) return MAP_CITIES[k];
        // A city the table does not know: on the map, toward the side the scene put it.
        return [dx > 0.15 ? 0.2 : dx < -0.15 ? -0.2 : 0, 0.6];
    }
    window.__s3dCityOnMap = cityOnMap;
    function mapTint(o) {
        var name = mapCountry(o);
        if (!name) return '';
        var c = String(o.color || '').match(/^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
        if (c) {
            var r = parseInt(c[1], 16), g = parseInt(c[2], 16), b = parseInt(c[3], 16);
            if (Math.max(r, g, b) - Math.min(r, g, b) > 40) return '#' + c[1] + c[2] + c[3];       // a real colour: keep it
        }
        var h = 0, key = name.toLowerCase();
        for (var i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
        if (MAP_RED.test(name)) return '#e5484d';
        if (MAP_EUROPE.test(name)) return h % 2 ? '#3cc878' : '#4c8dff';
        if (/\b(united states|usa|u\.s\.|us|america)\b/i.test(name)) return '#4c8dff';
        return MAP_OTHER[h % MAP_OTHER.length];
    }
    window.__s3dMapTint = mapTint;
    function buildMesh(m, o) {
        var data = MESHES[m.mesh];
        var tint = mapTint(o);
        if (!data || !data.prims || !data.prims.length || !data.box) return null;
        var g = new T.Group(), body = new T.Group();
        g.add(body);
        var env = studioEnv();
        data.prims.forEach(function (p, i) {
            var tex = null, nmap = null;
            if (p.tex && p.uv) {
                tex = picTex(p.tex);
                tex.flipY = false;
                if (pack && pack.renderer) tex.anisotropy = pack.renderer.capabilities.getMaxAnisotropy();
                if (p.nmap) {
                    nmap = picTex(p.nmap, true);
                    nmap.flipY = false;
                }
            }
            // (a map: its colour over the model's own near-white texture, so the shading of its edges stays)
            var material = new T.MeshStandardMaterial({
                color: tint ? srgb(tint) : tex ? 0xffffff : srgb(p.color || '#cfcfcf'), map: tex,
                metalness: +p.metal || 0, roughness: p.rough == null ? 0.7 : +p.rough,
                side: p.two ? T.DoubleSide : T.FrontSide
            });
            if (nmap) material.normalMap = nmap;
            if (env) {
                material.envMap = env;
                material.envMapIntensity = 0.85;
            }
            var mesh = new T.Mesh(meshGeo(m.mesh, i, p, data.box), material);
            mesh.castShadow = true;
            mesh.receiveShadow = true;
            body.add(mesh);
        });
        fitBody(body, m.span);
        var made = { g: g, spin: m.motion === 'spin' ? body : null };
        if (o && o.screen && !made.spin) addFace(made, body, m.mesh, o);
        return made;
    }
    // ---- Coins that look like real money (user, 2026-12-15: "make the coins have more fidelity in 3D -- look
    // like real money"; the library's stack of gold coins was a pale, smooth pile). The app builds them: struck
    // metal that mirrors the room, a reeded edge, a raised rim, a ring of beads and a stamped mark on each
    // face, stacked a little unevenly with loose coins beside the stack. Every number comes from a seed, so
    // each render worker builds the same stack.
    var COIN_RX = /\bcoins?\b/i, COIN_TEX = {};
    function isCoins(o, m) {
        var name = String((o && o.text) || (m && m.name) || '');
        return COIN_RX.test(name) && !/\b(person|man|woman|girl|boy|holding|purse|jar|bag|piggy|machine|slot)\b/i.test(name);
    }
    function coinMetal(name) {
        if (/\b(silver|nickel|dime|quarter|platinum)\b/i.test(name)) return { color: 0xd9dde3, deep: '#7b828c', lit: '#f4f6f8' };
        if (/\b(copper|bronze|penny|pennies|cent)\b/i.test(name)) return { color: 0xd98a5c, deep: '#7a4326', lit: '#f3b58c' };
        return { color: 0xf7b733, deep: '#94600c', lit: '#ffdf85' };
    }
    // A height picture (white is raised) turned into a normal map.
    function heightToNormal(c, strength) {
        var W = c.width, H = c.height, src = c.getContext('2d').getImageData(0, 0, W, H).data;
        var out = document.createElement('canvas');
        out.width = W; out.height = H;
        var g = out.getContext('2d'), img = g.createImageData(W, H), d = img.data;
        function h(x, y) { x = (x + W) % W; y = y < 0 ? 0 : y >= H ? H - 1 : y; return src[(y * W + x) * 4] / 255; }
        for (var y = 0; y < H; y++) {
            for (var x = 0; x < W; x++) {
                var dx = (h(x + 1, y) - h(x - 1, y)) * strength, dy = (h(x, y + 1) - h(x, y - 1)) * strength;
                var l = Math.sqrt(dx * dx + dy * dy + 1), i = (y * W + x) * 4;
                d[i] = Math.round((-dx / l * 0.5 + 0.5) * 255);
                d[i + 1] = Math.round((dy / l * 0.5 + 0.5) * 255);
                d[i + 2] = Math.round((1 / l * 0.5 + 0.5) * 255);
                d[i + 3] = 255;
            }
        }
        g.putImageData(img, 0, 0);
        return new T.CanvasTexture(out);
    }
    function coinTextures(metal, key) {
        if (COIN_TEX[key]) return COIN_TEX[key];
        var S = 512, R = S / 2;
        // The face's relief: a raised rim, a ring of beads, a ring of small stars and the mark in the middle.
        var hc = document.createElement('canvas');
        hc.width = S; hc.height = S;
        var g = hc.getContext('2d');
        g.fillStyle = '#000'; g.fillRect(0, 0, S, S);
        g.fillStyle = '#5a5a5a'; g.beginPath(); g.arc(R, R, R * 0.985, 0, Math.PI * 2); g.fill();          // the field
        g.strokeStyle = '#ffffff'; g.lineWidth = R * 0.085; g.beginPath(); g.arc(R, R, R * 0.94, 0, Math.PI * 2); g.stroke();   // the rim
        g.fillStyle = '#d8d8d8';
        for (var b = 0; b < 72; b++) {
            var ba = b / 72 * Math.PI * 2;
            g.beginPath(); g.arc(R + Math.cos(ba) * R * 0.845, R + Math.sin(ba) * R * 0.845, R * 0.016, 0, Math.PI * 2); g.fill();
        }
        g.strokeStyle = '#a8a8a8'; g.lineWidth = R * 0.012; g.beginPath(); g.arc(R, R, R * 0.79, 0, Math.PI * 2); g.stroke();
        function star(cx, cy, r) {
            g.beginPath();
            for (var k = 0; k < 10; k++) {
                var a = -Math.PI / 2 + k * Math.PI / 5, rr = k % 2 ? r * 0.42 : r;
                g[k ? 'lineTo' : 'moveTo'](cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
            }
            g.closePath(); g.fill();
        }
        g.fillStyle = '#e6e6e6';
        for (var st = 0; st < 13; st++) {
            var sa = Math.PI * (0.12 + st / 12 * 0.76) + Math.PI;                 // an arc over the top
            star(R + Math.cos(sa) * R * 0.66, R + Math.sin(sa) * R * 0.66, R * 0.045);
        }
        g.fillStyle = '#f4f4f4';
        g.textAlign = 'center'; g.textBaseline = 'middle';
        g.font = '800 ' + Math.round(R * 0.86) + 'px Georgia, "Times New Roman", serif';
        g.fillText('$', R, R * 1.04);
        g.strokeStyle = '#c8c8c8'; g.lineWidth = R * 0.02;
        g.beginPath(); g.arc(R, R, R * 0.6, Math.PI * 0.18, Math.PI * 0.82); g.stroke();                     // a line under the mark
        g.filter = 'blur(1.6px)'; g.drawImage(hc, 0, 0); g.filter = 'none';                                 // struck metal has soft shoulders
        var faceN = heightToNormal(hc, 3.2);
        // Its colour: the metal, a little darker where it is low (the dirt a handled coin keeps), fine wear.
        var ac = document.createElement('canvas');
        ac.width = S; ac.height = S;
        var a2 = ac.getContext('2d');
        var hd = g.getImageData(0, 0, S, S).data, im = a2.createImageData(S, S), ad = im.data;
        function chan(hex, i) { return parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16); }
        var rnd = seeded(7331);
        for (var p = 0; p < S * S; p++) {
            var hv = hd[p * 4] / 255, wear = 0.94 + rnd() * 0.06, lift = Math.max(0, hv - 0.35) / 0.65;
            for (var ch = 0; ch < 3; ch++) {
                var low = chan(metal.deep, ch), hi = chan(metal.lit, ch);
                ad[p * 4 + ch] = Math.round((low + (hi - low) * (0.55 + 0.45 * lift)) * wear);
            }
            ad[p * 4 + 3] = 255;
        }
        a2.putImageData(im, 0, 0);
        var faceC = markSRGB(new T.CanvasTexture(ac));
        // The edge: fine upright ridges all the way round.
        var ec = document.createElement('canvas');
        ec.width = 1024; ec.height = 8;
        var eg = ec.getContext('2d');
        for (var x = 0; x < 1024; x++) {
            var v = Math.round((0.5 + 0.5 * Math.sin(x / 1024 * Math.PI * 2 * 128)) * 255);
            eg.fillStyle = 'rgb(' + v + ',' + v + ',' + v + ')';
            eg.fillRect(x, 0, 1, 8);
        }
        var edgeN = heightToNormal(ec, 2.4);
        edgeN.wrapS = T.RepeatWrapping;
        if (pack && pack.renderer) faceC.anisotropy = faceN.anisotropy = pack.renderer.capabilities.getMaxAnisotropy();
        return (COIN_TEX[key] = { faceC: faceC, faceN: faceN, edgeN: edgeN });
    }
    function goldCoins(m, o) {
        var name = String((o && o.text) || (m && m.name) || 'gold coins');
        var metal = coinMetal(name), key = String(metal.color), tx = coinTextures(metal, key), env = studioEnv();
        function metalMat(extra) {
            var mm = new T.MeshStandardMaterial(Object.assign({ color: srgb(metal.color), metalness: 1, roughness: 0.27 }, extra));
            if (env) { mm.envMap = env; mm.envMapIntensity = 1.1; }
            return mm;
        }
        var side = metalMat({ normalMap: tx.edgeN, roughness: 0.34 });
        side.normalScale = new T.Vector2(0.9, 0.9);
        var face = metalMat({ color: 0xffffff, map: tx.faceC, normalMap: tx.faceN });
        face.normalScale = new T.Vector2(1.25, 1.25);
        var R = 0.5, TH = 0.085, geo = new T.CylinderGeometry(R, R, TH, 72, 1);
        var g = new T.Group(), body = new T.Group(), rnd = seeded(4242);
        g.add(body);
        function coin(x, y, z, tiltX, tiltZ) {
            var c = new T.Mesh(geo, [side, face, face]);
            c.position.set(x, y, z);
            c.rotation.set(tiltX || 0, rnd() * Math.PI * 2, tiltZ || 0);
            c.castShadow = true;
            c.receiveShadow = true;
            body.add(c);
            return c;
        }
        function stack(x, z, n) {
            for (var k = 0; k < n; k++) coin(x + (rnd() - 0.5) * 0.07, TH / 2 + k * (TH + 0.004), z + (rnd() - 0.5) * 0.07, (rnd() - 0.5) * 0.012, (rnd() - 0.5) * 0.012);
            return n * (TH + 0.004);
        }
        // A coin leaning on a stack (user, 2026-12-21, of a leaning coin that cut through the two under it: "the
        // coins are merging into each other"): its lower edge stands on the ground beside the stack and its face
        // rests on the stack's top edge, so no coin passes through another. (sx, sz): the stack; h: its height;
        // a: the lean, from the ground; phi: the side it leans from, round the stack.
        function lean(sx, sz, h, a, phi) {
            var pivot = new T.Group(), gap = TH / 2 + 0.012, reach = R + 0.04;      // (the stack's coins sit a little unevenly)
            pivot.position.set(sx, 0, sz);
            pivot.rotation.y = phi || 0;
            var c = new T.Mesh(geo, [side, face, face]);
            c.rotation.order = 'ZYX';                                                // (turned on its own axis first, then leaned)
            c.rotation.set(0, rnd() * Math.PI * 2, -a);
            c.position.set(reach + h / Math.tan(a) - R * Math.cos(a) + Math.sin(a) * gap, R * Math.sin(a) + Math.cos(a) * gap, 0);
            c.castShadow = true;
            c.receiveShadow = true;
            pivot.add(c);
            body.add(pivot);
            return c;
        }
        var single = /\bcoin\b/i.test(name) && !/\b(coins|stack|pile|heap)\b/i.test(name);
        if (single) {
            lean(0, 0, stack(0, 0, 2), 0.62, -0.5);                                 // one leaning on the two
        } else {
            var top = stack(0, 0, 20);
            stack(1.06, 0.2, 9);
            var low = stack(0.38, 1.0, 4);
            coin(0.1, top + TH * 0.5 + 0.03, 0.05, 0.09, 0.05);                      // the top one, not quite square
            lean(0.38, 1.0, low, 0.9, -Math.PI * 0.5);                               // one leaning on the short stack, from its far side
        }
        // As tall as the library's stack stood (its height was its span), so it keeps its place in the scene.
        var span = (m && m.span) || 1.3, bb = new T.Box3().setFromObject(body), size = bb.getSize(new T.Vector3());
        fitBody(body, single ? span : span * 0.8 * Math.max(size.x, size.y, size.z) / Math.max(size.y, 0.001));
        return { g: g, spin: null, coins: true };
    }
    var KIT = {
        bot: function (o, i) {
            var g = new T.Group(), c = hexOr(o.color, BOT_COLORS[i % BOT_COLORS.length]), top = 1.0, faceY = 0.58;
            var shape = o.shape || ['circle', 'squircle', 'blob', 'drop'][i % 4];
            if (shape === 'squircle') {
                var b = addMesh(new T.CapsuleGeometry(0.36, 0.24, 8, 20), mat(c, 0.42), 0, 0.6, 0, g);
                b.scale.set(1.12, 1, 0.92);
                top = 1.08;
            } else if (shape === 'blob') {
                var bl = ball(0.44, c, 0, 0.52, 0, g);
                bl.scale.set(1.12, 0.9, 0.96);
                ball(0.16, c, -0.3, 0.2, 0.12, g);
                ball(0.16, c, 0.3, 0.2, 0.12, g);
                top = 0.92;
                faceY = 0.55;
            } else if (shape === 'drop') {
                ball(0.42, c, 0, 0.48, 0, g);
                var tip = addMesh(new T.ConeGeometry(0.3, 0.52, 24), mat(c, 0.42), 0, 0.95, 0, g);
                tip.castShadow = true;
                top = 1.2;
                faceY = 0.5;
            } else {
                ball(0.43, c, 0, 0.56, 0, g);
            }
            var visor = addMesh(new T.CapsuleGeometry(0.12, 0.28, 6, 14), mat(0x0f172a, 0.25), 0, faceY, 0.385, g);
            visor.rotation.z = Math.PI / 2;
            visor.scale.set(1, 1, 0.5);
            [-0.1, 0.1].forEach(function (x) {
                var e = new T.Mesh(new T.SphereGeometry(0.05, 12, 10), basic(0x9bf6ff));
                e.position.set(x, faceY + 0.01, 0.44);
                e.scale.set(1, 1.15, 0.5);
                g.add(e);
            });
            if (shape !== 'drop') {
                cyl(0.018, 0.018, 0.2, 0x94a3b8, 0, top + 0.08, 0, g, 8);
                ball(0.055, 0xf05252, 0, top + 0.2, 0, g);
            }
            if (shape !== 'blob') {
                ball(0.1, c, -0.5, faceY - 0.06, 0.02, g);
                ball(0.1, c, 0.5, faceY - 0.06, 0.02, g);
            }
            return { g: g };
        },
        person: function (o, i) {
            var g = new T.Group();
            makePerson(g, 0, 0, hexOr(o.color, SHIRTS[i % SHIRTS.length]));
            g.scale.set(1.35, 1.35, 1.35);
            return { g: g };
        },
        crowd: function (o, i) {
            var g = new T.Group();
            [[-0.6, -0.2], [0, -0.35], [0.6, -0.15], [-0.3, 0.3], [0.32, 0.32]].forEach(function (p, k) {
                makePerson(g, p[0], p[1], SHIRTS[(i + k) % SHIRTS.length]);
            });
            g.scale.set(1.2, 1.2, 1.2);
            return { g: g };
        },
        house: function (o) {
            var g = new T.Group();
            makeHouse(0xfff3d0, hexOr(o.color, 0xe25b2a), g);
            return { g: g };
        },
        building: function (o) {
            var g = new T.Group(), wall = hexOr(o.color, 0xdfe6ee);
            var side = new T.MeshStandardMaterial({ color: srgb(0xffffff), map: windowTex(wall), roughness: 0.6 });
            side.emissive = srgb(0xffffff);
            side.emissiveMap = side.map;
            side.emissiveIntensity = LOOK === 'island' ? 0.5 : 0.12;
            var topM = mat(wall, 0.6);
            var m = new T.Mesh(new T.BoxGeometry(0.95, 2.5, 0.95), [side, side, topM, topM, side, side]);
            m.position.y = 1.25;
            m.castShadow = m.receiveShadow = true;
            g.add(m);
            box(1.05, 0.08, 1.05, 0x5b6578, 0, 2.54, 0, g);
            return { g: g };
        },
        city: function (o) {
            var g = new T.Group();
            var c = makeCity(g, false, 0xfff6ea, hexOr(o.color, 0x6d7a90));
            c.position.x = -1.04;
            return { g: g };
        },
        shop: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xf05252);
            box(1.7, 1.05, 0.95, 0xfff3d0, 0, 0.52, 0, g);
            box(0.42, 0.62, 0.04, 0x5b4636, -0.45, 0.31, 0.48, g);
            var win = box(0.62, 0.46, 0.04, 0xbfe3f5, 0.38, 0.5, 0.48, g);
            win.material = glowMat(0xbfe3f5, 0.35);
            for (var k = 0; k < 6; k++) {
                var st = box(0.3, 0.05, 0.42, k % 2 ? 0xffffff : c, -0.75 + k * 0.3, 1.0, 0.62, g);
                st.rotation.x = 0.42;
            }
            var sign = new T.Group();
            box(1.4, 0.36, 0.06, 0x1e293b, 0, 0, 0, sign);
            plate(1.32, 0.3, boardTex(o.text || 'Shop', '#1e293b', '#f5b83d', 512, 116, 70), 0, 0, 0.035, sign);
            sign.position.set(0, 1.32, 0.42);
            g.add(sign);
            return { g: g };
        },
        bank: function (o) {
            var g = new T.Group(), stone = hexOr(o.color, 0xe8e2d0);
            box(2.0, 0.14, 1.2, stone, 0, 0.07, 0, g);
            box(1.8, 0.1, 1.05, stone, 0, 0.19, 0, g);
            [-0.66, -0.22, 0.22, 0.66].forEach(function (x) { cyl(0.09, 0.1, 0.95, stone, x, 0.71, 0.32, g, 14); });
            box(1.7, 0.9, 0.5, 0xd8d0ba, 0, 0.69, -0.18, g);
            box(1.95, 0.12, 1.15, stone, 0, 1.24, 0, g);
            var ped = new T.Mesh(new T.CylinderGeometry(0.42, 0.42, 1.9, 3), mat(stone, 0.6));
            ped.rotation.z = Math.PI / 2;
            ped.rotation.y = Math.PI / 2;
            ped.rotation.order = 'ZYX';
            ped.scale.set(1, 1, 0.55);
            ped.position.set(0, 1.42, 0.05);
            ped.castShadow = true;
            g.add(ped);
            return { g: g };
        },
        factory: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xc8705a);
            box(1.9, 0.9, 1.0, c, 0, 0.45, 0, g);
            [-0.6, 0, 0.6].forEach(function (x) {
                var saw = new T.Mesh(new T.CylinderGeometry(0.34, 0.34, 0.98, 3), mat(0x8d99ab, 0.6));
                saw.rotation.x = Math.PI / 2;
                saw.rotation.z = Math.PI / 2;
                saw.position.set(x, 1.02, 0);
                saw.castShadow = true;
                g.add(saw);
            });
            cyl(0.13, 0.16, 1.0, 0x6b5b53, 0.7, 1.4, -0.25, g, 14);
            [[0.75, 2.05, 0.24], [0.9, 2.4, 0.3], [1.1, 2.75, 0.36]].forEach(function (p) { ball(p[2], 0xe5e7eb, p[0], p[1], -0.25, g); });
            [-0.55, 0, 0.55].forEach(function (x) {
                var w = box(0.3, 0.26, 0.04, 0xffe1a8, x, 0.5, 0.51, g);
                w.material = glowMat(0xffd27a, 0.5);
            });
            return { g: g };
        },
        car: function (o) {
            var g = new T.Group();
            var made = makeSedan(hexOr(o.color, 0x1d6bff), g);
            made.group.scale.set(0.62, 0.62, 0.62);
            made.group.position.x = -0.98;
            return { g: g, wheels: made.wheels };
        },
        truck: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xf5b83d), wheels = [];
            box(1.5, 0.95, 0.9, 0xf2f4f8, -0.3, 0.68, 0, g);
            box(0.62, 0.7, 0.86, c, 0.78, 0.55, 0, g);
            var glass = box(0.06, 0.3, 0.7, 0x7ec8ea, 1.1, 0.72, 0, g);
            glass.material = glowMat(0x7ec8ea, 0.25);
            [[-0.75, 0.46], [0.75, 0.46], [-0.75, -0.46], [0.75, -0.46]].forEach(function (p) {
                var w = new T.Mesh(new T.CylinderGeometry(0.2, 0.2, 0.14, 18), mat(0x1a1f28, 0.7));
                w.geometry.rotateX(Math.PI / 2);
                w.position.set(p[0], 0.2, p[1]);
                w.castShadow = true;
                g.add(w);
                wheels.push(w);
            });
            return { g: g, wheels: wheels };
        },
        tree: function () {
            var g = new T.Group();
            makeTree(g, 0, 0);
            g.scale.set(1.4, 1.4, 1.4);
            return { g: g };
        },
        phone: function () {
            var g = new T.Group();
            var p = makePhone(g);
            p.scale.set(0.72, 0.72, 0.72);
            p.position.y = 0.62;
            p.rotation.x = -0.08;
            return { g: g };
        },
        laptop: function (o) {
            // An aluminium laptop: a rounded unibody base with a keyboard and a
            // trackpad, a hinge, and a thin lid with a black bezel round the screen.
            var g = new T.Group(), alu = mat(0xc3c9d2, 0.34, 0.35), dark = mat(0x1b1e24, 0.5);
            roundSlab(1.3, 0.9, 0.055, 0.06, alu, g);
            var keys = plate(1.08, 0.43, keysTex(), 0, 0.056, -0.14, g);
            keys.rotation.x = -Math.PI / 2;
            var pad = roundSlab(0.44, 0.26, 0.004, 0.03, mat(0xb2b9c3, 0.26, 0.3), g);
            pad.position.set(0, 0.053, 0.24);
            var hinge = addMesh(new T.CylinderGeometry(0.022, 0.022, 1.05, 16), mat(0x3a3f47, 0.4, 0.3), 0, 0.05, -0.44, g);
            hinge.rotation.z = Math.PI / 2;
            var lid = new T.Group();
            lid.position.set(0, 0.06, -0.44);
            lid.rotation.x = -0.28;
            var shell = roundSlab(1.3, 0.86, 0.03, 0.05, alu, lid);
            shell.rotation.x = Math.PI / 2;
            shell.position.set(0, 0.43, -0.031);
            var bezel = plate(1.27, 0.83, null, 0, 0.43, 0.0015, lid);
            bezel.material = new T.MeshStandardMaterial({ color: srgb(0x0b0d10), roughness: 0.3, metalness: 0.1 });
            plate(1.17, 0.72, browserTex(o.text, true), 0, 0.445, 0.003, lid);
            addMesh(new T.CircleGeometry(0.008, 12), mat(0x30343b, 0.2), 0, 0.826, 0.0035, lid);
            g.add(lid);
            return { g: g };
        },
        monitor: function (o) {
            var g = new T.Group();
            box(0.6, 0.04, 0.4, 0x5b6578, 0, 0.02, 0, g);
            cyl(0.04, 0.04, 0.5, 0x5b6578, 0, 0.27, -0.05, g, 10);
            box(1.75, 1.05, 0.07, 0x1e2533, 0, 1.0, 0, g);
            plate(1.63, 0.93, browserTex(o.text, true), 0, 1.0, 0.04, g);
            return { g: g };
        },
        browser: function (o) {
            var g = new T.Group();
            box(2.25, 1.45, 0.06, 0xe2e8f0, 0, 0.72, 0, g);
            plate(2.17, 1.37, browserTex(o.text, false), 0, 0.72, 0.034, g);
            return { g: g };
        },
        server: function () {
            var g = new T.Group();
            box(0.72, 1.65, 0.72, 0x1e2533, 0, 0.83, 0, g);
            for (var r = 0; r < 6; r++) {
                box(0.6, 0.18, 0.02, 0x2c3648, 0, 0.25 + r * 0.24, 0.37, g);
                var led = new T.Mesh(new T.BoxGeometry(0.05, 0.05, 0.02), basic(r % 3 ? 0x3cc878 : 0x4c8dff));
                led.position.set(0.22, 0.25 + r * 0.24, 0.385);
                g.add(led);
            }
            return { g: g };
        },
        datacenter: function () {
            var g = new T.Group();
            [-0.95, 0, 0.95].forEach(function (x) {
                var s = KIT.server().g;
                s.position.x = x;
                g.add(s);
            });
            return { g: g };
        },
        chip: function (o) {
            var g = new T.Group(), core = hexOr(o.color, 0xf5b83d);
            var plate1 = new T.Group();
            plate1.position.y = 0.45;
            plate1.rotation.x = 0.95;
            box(1.1, 0.12, 1.1, 0x1e2533, 0, 0, 0, plate1);
            var c = box(0.55, 0.06, 0.55, core, 0, 0.08, 0, plate1);
            c.material = glowMat(core, 0.8);
            for (var k = 0; k < 6; k++) {
                var off = -0.42 + k * 0.168;
                box(0.06, 0.03, 0.14, 0xc0c8d4, off, 0, 0.6, plate1);
                box(0.06, 0.03, 0.14, 0xc0c8d4, off, 0, -0.6, plate1);
                box(0.14, 0.03, 0.06, 0xc0c8d4, 0.6, 0, off, plate1);
                box(0.14, 0.03, 0.06, 0xc0c8d4, -0.6, 0, off, plate1);
            }
            g.add(plate1);
            box(0.5, 0.3, 0.3, 0x5b6578, 0, 0.15, -0.2, g);
            return { g: g };
        },
        chart: function (o) {
            // Real numbers when the description gives them ("MMLU 88, GPQA 71"):
            // bars to scale, a value tag on each and its name on the base. With
            // no numbers, four plain bars (no invented values).
            var g = new T.Group(), c = hexOr(o.color, 0x3cc878), bars = [];
            var data = chartData(o.text), n = data.length || 4, BASE = 0.16, TOP = 1.85;
            var step = n > 4 ? 0.56 : 0.62, bw = n > 4 ? 0.36 : 0.42, W = n * step + 0.5, D = 0.9;
            var maxV = data.length ? Math.max.apply(null, data.map(function (d) { return d.v; })) : 0;
            box(W, BASE, D, 0xf2f4f8, 0, BASE / 2, 0, g);
            // A back panel with gridlines, like a real chart.
            var panelH = TOP + 0.42;
            box(W, panelH, 0.05, 0xfbfcfe, 0, BASE + panelH / 2, -D / 2 + 0.03, g);
            [0.25, 0.5, 0.75, 1].forEach(function (q) {
                box(W - 0.16, 0.014, 0.012, 0xcfd6e2, 0, BASE + TOP * q, -D / 2 + 0.062, g, true);
            });
            box(0.03, panelH - 0.1, 0.012, 0x94a3b8, -W / 2 + 0.08, BASE + panelH / 2 - 0.05, -D / 2 + 0.062, g, true);
            var hi = -1;
            if (data.length) data.forEach(function (d, k) { if (hi < 0 || d.v > data[hi].v) hi = k; });
            for (var k = 0; k < n; k++) {
                var d = data[k], h = d ? Math.max(0.12, TOP * Math.max(0, d.v) / (maxV > 0 ? maxV : 1)) : [0.6, 0.95, 1.3, 1.85][k];
                var x = -((n - 1) * step) / 2 + k * step;
                var gold = data.length ? k === hi : k === 3;
                var b = box(bw, h, bw, gold ? 0xf5b83d : c, x, h / 2 + BASE, 0.05, g);
                b.userData.full = h;
                b.userData.base = BASE;
                if (d) {
                    var tag = new T.Mesh(new T.PlaneGeometry(0.62, 0.27), new T.MeshBasicMaterial({
                        map: tagTex(d.shown), transparent: true, depthWrite: false, toneMapped: false }));
                    tag.position.set(x, BASE + h + 0.2, 0.05 + bw / 2);
                    tag.renderOrder = 3;
                    g.add(tag);
                    b.userData.tag = tag;
                    if (d.label) {
                        var name = plate(step - 0.02, 0.145, boardTex(d.label, '', '#1e293b', 256, 60, 48), x, BASE / 2, D / 2 + 0.003, g);
                        name.material.transparent = true;
                    }
                }
                bars.push(b);
            }
            return { g: g, bars: bars };
        },
        coins: function (o) {
            return goldCoins(null, { text: (o && o.text && COIN_RX.test(o.text)) ? o.text : 'a stack of gold coins' });
        },
        cash: function () {
            var g = new T.Group();
            for (var k = 0; k < 8; k++) {
                var bill = box(0.95, 0.04, 0.46, 0x5fbf7f, (k % 2) * 0.03, 0.02 + k * 0.042, 0, g);
                bill.rotation.y = (k % 3 - 1) * 0.05;
            }
            box(0.2, 0.36, 0.48, 0xf2f4f8, 0, 0.18, 0, g);
            return { g: g };
        },
        cloud: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xf8fafc);
            [[0, 0.1, 0.62], [-0.62, -0.05, 0.46], [0.62, -0.04, 0.5], [-0.25, 0.42, 0.42], [0.3, 0.38, 0.4]].forEach(function (p) {
                ball(p[2], c, p[0], p[1], 0, g);
            });
            return { g: g };
        },
        rocket: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xf05252);
            cyl(0.26, 0.26, 1.2, 0xf2f4f8, 0, 0.85, 0, g);
            var nose = addMesh(new T.ConeGeometry(0.26, 0.5, 24), mat(c, 0.45), 0, 1.7, 0, g);
            nose.castShadow = true;
            var win = new T.Mesh(new T.CircleGeometry(0.1, 20), basic(0x7ec8ea));
            win.position.set(0, 1.05, 0.262);
            g.add(win);
            [0, 2.09, 4.19].forEach(function (a) {
                var fin = box(0.05, 0.42, 0.3, c, Math.sin(a) * 0.3, 0.35, Math.cos(a) * 0.3, g);
                fin.rotation.y = a;
            });
            var flame = new T.Mesh(new T.ConeGeometry(0.16, 0.34, 16), basic(0xffb703));
            flame.rotation.x = Math.PI;
            flame.position.y = 0.1;
            g.add(flame);
            return { g: g };
        },
        box: function (o) {
            var g = new T.Group();
            box(0.85, 0.62, 0.65, hexOr(o.color, 0xc8955c), 0, 0.31, 0, g);
            box(0.87, 0.04, 0.16, 0xe8d3a8, 0, 0.625, 0, g);
            return { g: g };
        },
        document: function (o) {
            var g = new T.Group();
            [[0.08, -0.06, 0.04], [0.04, -0.03, -0.03], [0, 0, 0]].forEach(function (p, k) {
                var s = new T.Group();
                s.position.set(p[0], 0.6, p[1] - 0.1);
                s.rotation.x = -0.12;
                s.rotation.z = p[2];
                box(0.86, 1.12, 0.02, 0xf8fafc, 0, 0, 0, s);
                if (k === 2) {
                    plate(0.8, 1.06, texCanvas(256, 340, function (gx) {
                        gx.fillStyle = '#f8fafc';
                        gx.fillRect(0, 0, 256, 340);
                        fit(gx, o.text || 'Report', 128, 46, 220, 30, 800, '#121824');
                        gx.fillStyle = '#cbd5e1';
                        for (var r = 0; r < 8; r++) gx.fillRect(28, 92 + r * 28, r % 3 === 2 ? 140 : 200, 10);
                    }), 0, 0, 0.012, s);
                }
                g.add(s);
            });
            box(0.5, 0.08, 0.3, 0x5b6578, 0, 0.04, 0, g);
            return { g: g };
        },
        // A large printed page, typeset by the app (user, 2026-12-03: a modelled forecast report was
        // "terrible - why can't we do a large forecast sheet or chart?"): "TITLE | the line to
        // highlight". Its title, a chart when it is about numbers, and the quoted line under a marker.
        sheet: function (o) {
            var g = new T.Group(), W = 1.62, H = 2.1;
            var parts = String(o.text || '').split('|');
            var title = (parts[0] || 'Report').trim(), mark = parts.slice(1).join(' ').trim();
            var charty = /forecast|chart|graph|trend|timeline|growth|update|data|numbers|rate|index|survey|report/i.test(title + ' ' + (o.label || ''));
            // What kind of page it is (user, 2026-12-19, of "Elon's post" drawn as a paper report: "if it is an
            // article make it look like an article more, if blog post make it look like blog post, if X post make
            // it look like X post"): read from its title and label. A post on X is a dark post card, a news
            // article a page with a masthead and columns, a blog post a page in a browser window.
            var what = title + ' ' + (o.label || '');
            var variant = /\b(blog|substack|newsletter)\b/i.test(what) ? 'blog'
                : /\b(article|news|story|headline|op-ed|interview|magazine)\b/i.test(what) ? 'article'
                : /\b(tweets?|posts?|posted|reposts?|thread)\b|@\w/i.test(what) ? 'post'
                : /\b(press|times|journal|reuters|bloomberg|verge|wired|guardian|herald|tribune|gazette)\b/i.test(what) ? 'article' : 'doc';
            if (variant !== 'doc') charty = false;
            // 📸 The post's real screenshot (explainer_postshots: user, 2026-12-19, "be the full actual screenshot of
            // the post if you can get it"): the page is that picture, its own shape, on a dark card.
            if (o.shot) {
                var sa = clamp(+o.shot_aspect || 0.8, 0.45, 1.9), SH = sa >= 1 ? 1.9 : 2.5, SW = SH * sa;
                if (SW > 2.9) { SW = 2.9; SH = SW / sa; }
                var sp = new T.Group();
                sp.position.set(0, SH / 2 + 0.05, 0);
                sp.rotation.x = -0.13;
                // A slab with real thickness, so the post is a thing in the scene and not a flat picture (user,
                // 2026-12-20: "make sure the containing square a bit thicker so it looks 3D itself"): a dark body
                // a hand's width deep whose sides catch the light, a lighter bevel round the face, a wider foot.
                box(SW + 0.16, SH + 0.16, 0.2, 0x1a222c, 0, 0, -0.1, sp);
                box(SW + 0.1, SH + 0.1, 0.03, 0x3a4758, 0, 0, 0.004, sp);
                box(SW + 0.03, SH + 0.03, 0.012, 0x000000, 0, 0, 0.022, sp);
                var st = picTex(o.shot);
                st.anisotropy = 8;
                plate(SW, SH, st, 0, 0, 0.0295, sp);
                g.add(sp);
                box(Math.max(0.9, SW * 0.6), 0.08, 0.5, 0x4a5466, 0, 0.04, -0.14, g);
                return { g: g };
            }
            var page = new T.Group();
            page.position.set(0, H / 2 + 0.05, 0);
            page.rotation.x = -0.13;
            if (variant !== 'post') [[0.05, -0.05, 0.035], [0.025, -0.025, -0.02]].forEach(function (q) {
                var back = box(W, H, 0.012, 0xe9e6de, q[0], 0, q[1], page);
                back.rotation.z = q[2];
            });
            box(W, H, 0.016, variant === 'post' ? 0x10161d : 0xfbfaf6, 0, 0, 0, page);
            var sheetTex = null;
            plate(W * 0.985, H * 0.985, (sheetTex = texCanvas(880, 1140, function (gx, CW, CH) {
                var M = 70, y = 74, seed = seeded(title.length * 131 + mark.length * 17 + 7);
                var greyBar = function (x, yy, w, h, col) { gx.fillStyle = col; rrect(gx, x, yy, w, h, h / 2); gx.fill(); };
                var marked = function (x, yy, w, size, ink, band, lines) {      // the quoted line under a marker; returns its height
                    var pr = wrapFit(gx, mark, -9999, -9999, w - 36, size, 800, ink, lines, 'left', 28);
                    gx.fillStyle = band;
                    rrect(gx, x - 8, yy - 4, w + 16, pr.h + 30, 10);
                    gx.fill();
                    wrapFit(gx, mark, x + 14, yy + 10, w - 36, size, 800, ink, lines, 'left', 28);
                    return pr.h + 30;
                };
                if (variant === 'post') {
                    // A post on X: dark card, round profile picture, name with a blue check, the X mark, the
                    // post's words, the time line, the row of reply / repost / like / views.
                    var who = title.replace(/[\u2019']s\s+(?:x\s+)?(?:post|tweet|thread)s?\b.*$/i, '').replace(/\b(?:post|tweet|thread)s?\b.*$/i, '').trim() || 'Post';
                    gx.fillStyle = '#10161d';
                    gx.fillRect(0, 0, CW, CH);
                    gx.strokeStyle = '#2b3743';
                    gx.lineWidth = 6;
                    rrect(gx, 14, 14, CW - 28, CH - 28, 44);
                    gx.stroke();
                    gx.beginPath(); gx.arc(M + 62, 138, 62, 0, TAU2); gx.fillStyle = '#3d4f63'; gx.fill();
                    fit(gx, who.charAt(0).toUpperCase(), M + 62, 138, 90, 64, 800, '#e7ecf1', 'center');
                    // The person's own picture in the circle, when the video has one (explainer_postshots.avatar).
                    if (o.avatar) {
                        var av = new Image();
                        av.decoding = 'sync';
                        TEX_PENDING++;
                        av.onerror = function () { TEX_PENDING = Math.max(0, TEX_PENDING - 1); };
                        av.onload = function () {
                            TEX_PENDING = Math.max(0, TEX_PENDING - 1);
                            gx.save();
                            gx.beginPath(); gx.arc(M + 62, 138, 62, 0, TAU2); gx.closePath(); gx.clip();
                            gx.drawImage(av, M, 76, 124, 124);
                            gx.restore();
                            if (sheetTex) { sheetTex.needsUpdate = true; if (window.__xvRepaint) window.__xvRepaint(); }
                        };
                        av.src = o.avatar;
                    }
                    var nw = fit(gx, who, M + 152, 112, CW - 2 * M - 300, 54, 800, '#f2f5f8', 'left');
                    var nx = M + 152 + Math.min(CW - 2 * M - 300, gx.measureText(who).width) + 34;
                    gx.beginPath(); gx.arc(nx, 112, 22, 0, TAU2); gx.fillStyle = '#1d9bf0'; gx.fill();
                    gx.strokeStyle = '#ffffff'; gx.lineWidth = 6; gx.lineCap = 'round'; gx.lineJoin = 'round';
                    gx.beginPath(); gx.moveTo(nx - 10, 113); gx.lineTo(nx - 3, 121); gx.lineTo(nx + 11, 104); gx.stroke();
                    greyBar(M + 152, 158, 250, 22, '#536373');
                    // The X logo itself (user, 2026-12-19: "this needs to use the actual X logo"): its real outline,
                    // not two crossed strokes.
                    gx.save();
                    gx.translate(CW - M - 92, 88); gx.scale(84 / 24, 84 / 24);
                    gx.fillStyle = '#f2f5f8';
                    gx.fill(new Path2D('M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z'));
                    gx.restore();
                    y = 262;
                    if (mark) {
                        greyBar(M, y, (CW - 2 * M) * 0.9, 20, '#3a4856'); y += 52;
                        y += marked(M, y, CW - 2 * M, 64, '#10161d', '#ffe45c', 5) + 34;
                    }
                    for (var pb = 0; pb < (mark ? 3 : 7) && y < CH - 330; pb++) { greyBar(M, y, (CW - 2 * M) * (0.6 + 0.4 * seed()), 20, '#3a4856'); y += 52; }
                    y = Math.max(y + 10, CH - 300);
                    greyBar(M, y, 330, 20, '#536373');
                    y += 56;
                    gx.fillStyle = '#2b3743';
                    gx.fillRect(M, y, CW - 2 * M, 4);
                    y += 62;
                    var ix = [M + 40, M + 250, M + 460, M + 670];
                    gx.lineWidth = 7; gx.lineJoin = 'round'; gx.lineCap = 'round';
                    gx.strokeStyle = '#8b98a5';
                    rrect(gx, ix[0] - 28, y - 24, 56, 44, 18); gx.stroke();                         // reply
                    gx.beginPath(); gx.moveTo(ix[0] - 10, y + 20); gx.lineTo(ix[0] - 16, y + 36); gx.lineTo(ix[0] + 6, y + 20); gx.stroke();
                    gx.strokeStyle = '#00ba7c';                                                       // repost
                    gx.beginPath(); gx.moveTo(ix[1] - 26, y + 10); gx.lineTo(ix[1] - 26, y - 16); gx.lineTo(ix[1] + 16, y - 16); gx.moveTo(ix[1] + 4, y - 28); gx.lineTo(ix[1] + 18, y - 16); gx.lineTo(ix[1] + 4, y - 4);
                    gx.moveTo(ix[1] + 26, y - 6); gx.lineTo(ix[1] + 26, y + 20); gx.lineTo(ix[1] - 16, y + 20); gx.moveTo(ix[1] - 4, y + 8); gx.lineTo(ix[1] - 18, y + 20); gx.lineTo(ix[1] - 4, y + 32); gx.stroke();
                    gx.fillStyle = '#f91880';                                                         // like
                    gx.beginPath(); gx.moveTo(ix[2], y + 30); gx.bezierCurveTo(ix[2] - 52, y - 4, ix[2] - 24, y - 42, ix[2], y - 14); gx.bezierCurveTo(ix[2] + 24, y - 42, ix[2] + 52, y - 4, ix[2], y + 30); gx.fill();
                    gx.fillStyle = '#8b98a5';                                                         // views
                    gx.fillRect(ix[3] - 24, y + 2, 12, 24); gx.fillRect(ix[3] - 6, y - 16, 12, 42); gx.fillRect(ix[3] + 12, y - 28, 12, 54);
                    [0, 1, 2, 3].forEach(function (q) { greyBar(ix[q] + 44, y - 6, 78, 18, '#536373'); });
                    return;
                }
                if (variant === 'article') {
                    // A news article: the paper's name in a masthead, the headline in a serif, a byline, a
                    // picture, and two columns of text with the quoted line marked.
                    var paper = String(o.label || '').trim() && String(o.label).trim().toLowerCase() !== title.toLowerCase() ? String(o.label).trim() : 'NEWS';
                    var serif = function (text, x, yy, w, size, lines) {
                        var old = gx.font;
                        var words = String(text).split(/\s+/), rows = [], cur = '';
                        for (var sz = size; sz >= 34; sz -= 6) {
                            gx.font = '700 ' + sz + 'px Georgia, "Times New Roman", serif';
                            rows = []; cur = '';
                            words.forEach(function (wd) { var t2 = cur ? cur + ' ' + wd : wd; if (gx.measureText(t2).width > w && cur) { rows.push(cur); cur = wd; } else cur = t2; });
                            if (cur) rows.push(cur);
                            if (rows.length <= lines) { size = sz; break; }
                        }
                        rows = rows.slice(0, lines);
                        gx.fillStyle = '#16181c'; gx.textAlign = 'left'; gx.textBaseline = 'top';
                        rows.forEach(function (r, i) { gx.fillText(r, x, yy + i * size * 1.12); });
                        gx.font = old;
                        return rows.length * size * 1.12;
                    };
                    gx.fillStyle = '#fbfaf6';
                    gx.fillRect(0, 0, CW, CH);
                    gx.font = '700 58px Georgia, "Times New Roman", serif';
                    gx.fillStyle = '#16181c'; gx.textAlign = 'center'; gx.textBaseline = 'middle';
                    gx.fillText(paper.toUpperCase().slice(0, 26), CW / 2, 86, CW - 2 * M);
                    gx.fillStyle = '#16181c';
                    gx.fillRect(M, 130, CW - 2 * M, 6); gx.fillRect(M, 144, CW - 2 * M, 2);
                    greyBar(M, 166, 170, 14, '#c2413a'); greyBar(CW - M - 220, 166, 220, 14, '#c9ced6');
                    y = 214;
                    y += serif(title, M, y, CW - 2 * M, 82, 3) + 26;
                    greyBar(M, y, 300, 16, '#9aa3af'); y += 46;
                    var colW = (CW - 2 * M - 40) / 2, top = y;
                    gx.fillStyle = '#d9dde3';
                    gx.fillRect(M, y, colW, 230);
                    gx.strokeStyle = '#b9c0ca'; gx.lineWidth = 5;
                    gx.beginPath(); gx.moveTo(M + 30, y + 200); gx.lineTo(M + colW * 0.4, y + 90); gx.lineTo(M + colW * 0.62, y + 150); gx.lineTo(M + colW * 0.8, y + 110); gx.lineTo(M + colW - 20, y + 200); gx.stroke();
                    var yl = y + 262, yr = top;
                    if (mark) yr += marked(M + colW + 40, yr, colW, 46, '#16181c', '#ffe45c', 7) + 34;
                    while (yl < CH - 70) { greyBar(M, yl, colW * (0.78 + 0.22 * seed()), 14, '#d0d4db'); yl += 36; }
                    while (yr < CH - 70) { greyBar(M + colW + 40, yr, colW * (0.78 + 0.22 * seed()), 14, '#d0d4db'); yr += 36; }
                    return;
                }
                if (variant === 'blog') {
                    // A blog post: a browser window (three dots, an address pill), the post's title, the
                    // writer's row, paragraphs, the quoted line marked.
                    gx.fillStyle = '#ffffff';
                    gx.fillRect(0, 0, CW, CH);
                    gx.fillStyle = '#e8ebf0';
                    gx.fillRect(0, 0, CW, 104);
                    ['#ff5f57', '#febc2e', '#28c840'].forEach(function (c, i) { gx.beginPath(); gx.arc(54 + i * 46, 52, 15, 0, TAU2); gx.fillStyle = c; gx.fill(); });
                    greyBar(220, 28, CW - 290, 48, '#ffffff');
                    greyBar(250, 44, 330, 16, '#b6bdc8');
                    y = 170;
                    greyBar(M, y, 150, 30, '#e7efff'); greyBar(M + 18, y + 9, 114, 12, '#2f6fde');
                    y += 62;
                    y += wrapFit(gx, title, M, y, CW - 2 * M, 84, 800, '#121824', 3, 'left', 40).h + 30;
                    gx.beginPath(); gx.arc(M + 30, y + 30, 30, 0, TAU2); gx.fillStyle = '#c9d2de'; gx.fill();
                    greyBar(M + 80, y + 8, 220, 16, '#8f99a8'); greyBar(M + 80, y + 36, 150, 14, '#c3cad4');
                    y += 100;
                    for (var bb = 0; bb < 3 && y < CH - 200; bb++) { greyBar(M, y, (CW - 2 * M) * (0.82 + 0.18 * seed()), 16, '#d5d9e0'); y += 42; }
                    if (mark) y += marked(M, y + 8, CW - 2 * M, 58, '#121824', '#ffe45c', 4) + 46;
                    var para = 0;
                    while (y < CH - 70) { greyBar(M, y, (CW - 2 * M) * (para % 4 === 3 ? 0.5 : 0.8 + 0.2 * seed()), 16, '#d5d9e0'); y += (para % 4 === 3 ? 66 : 42); para++; }
                    return;
                }
                gx.fillStyle = '#fbfaf6';
                gx.fillRect(0, 0, CW, CH);
                gx.fillStyle = '#e23b2e';
                gx.fillRect(M, y, 84, 10);
                y += 34;
                y += wrapFit(gx, title, M, y, CW - 2 * M, 96, 800, '#121824', 2, 'left', 40).h + 22;
                gx.fillStyle = '#121824';
                gx.fillRect(M, y, CW - 2 * M, 4);
                y += 38;
                if (charty) {
                    // A forecast chart: a rising line over a shaded area, a dashed marker.
                    var ch = mark ? 300 : 380, x0 = M + 8, x1 = CW - M - 8, n = 9, pts = [];
                    gx.strokeStyle = '#d3d7de';
                    gx.lineWidth = 3;
                    for (var r = 0; r <= 3; r++) { gx.beginPath(); gx.moveTo(x0, y + ch * r / 3); gx.lineTo(x1, y + ch * r / 3); gx.stroke(); }
                    for (var k = 0; k < n; k++) {
                        var u = k / (n - 1);
                        pts.push([x0 + (x1 - x0) * u, y + ch * (0.86 - 0.7 * Math.pow(u, 1.7) + (seed() - 0.5) * 0.09)]);
                    }
                    gx.beginPath();
                    gx.moveTo(pts[0][0], y + ch);
                    pts.forEach(function (q) { gx.lineTo(q[0], q[1]); });
                    gx.lineTo(pts[n - 1][0], y + ch);
                    gx.closePath();
                    gx.fillStyle = 'rgba(47, 111, 222, 0.16)';
                    gx.fill();
                    gx.beginPath();
                    pts.forEach(function (q, i) { if (i) gx.lineTo(q[0], q[1]); else gx.moveTo(q[0], q[1]); });
                    gx.strokeStyle = '#2f6fde';
                    gx.lineWidth = 9;
                    gx.lineJoin = 'round';
                    gx.stroke();
                    pts.forEach(function (q) { gx.beginPath(); gx.arc(q[0], q[1], 11, 0, TAU2); gx.fillStyle = '#2f6fde'; gx.fill(); });
                    gx.setLineDash([14, 12]);
                    gx.strokeStyle = '#e23b2e';
                    gx.lineWidth = 5;
                    gx.beginPath(); gx.moveTo(pts[n - 3][0], y); gx.lineTo(pts[n - 3][0], y + ch); gx.stroke();
                    gx.setLineDash([]);
                    y += ch + 44;
                }
                var bar = function (w) { gx.fillStyle = '#d5d9e0'; rrect(gx, M, y, w, 16, 8); gx.fill(); y += 42; };
                var room = CH - y - 60, before = mark ? 2 : 3;
                for (var b = 0; b < before && y < CH - 120; b++) bar((CW - 2 * M) * (0.82 + 0.18 * seed()));
                if (mark) {
                    // The quoted line under a yellow marker, in the script's own words.
                    var probe = wrapFit(gx, mark, -9999, -9999, CW - 2 * M - 36, 60, 800, '#121824', 4, 'left', 30);
                    gx.fillStyle = '#ffe45c';
                    rrect(gx, M - 8, y - 4, CW - 2 * M + 16, probe.h + 30, 10);
                    gx.fill();
                    wrapFit(gx, mark, M + 14, y + 10, CW - 2 * M - 36, 60, 800, '#121824', 4, 'left', 30);
                    y += probe.h + 62;
                } else {
                    gx.fillStyle = '#ffe45c';
                    rrect(gx, M - 8, y - 8, (CW - 2 * M) * 0.9, 32, 8);
                    gx.fill();
                    bar((CW - 2 * M) * 0.84);
                }
                while (y < CH - 70) bar((CW - 2 * M) * (0.6 + 0.4 * seed()));
            })), 0, 0, 0.0095, page);
            g.add(page);
            box(0.62, 0.06, 0.34, 0x5b6578, 0, 0.03, -0.1, g);
            return { g: g };
        },
        // The user's article page, standing in the place like a printed sheet (user, 2026-12-04: over a
        // 3D scene "the article is not on the desk, there is no highlighting and just floats there").
        // The real page, its own shape, large enough to read, leaning on a stand; each chosen line has
        // a highlighter band lying on the paper, drawn across at its time (made.marks: setMarks).
        article: function (o) {
            var a = ART3D[o.art] || {}, g = new T.Group();
            var asp = clamp((+a.w || 1100) / Math.max(1, +a.h || 1500), 0.45, 1.9);
            var H = asp >= 1 ? 1.9 : 2.5, W = H * asp;
            if (W > 2.9) { W = 2.9; H = W / asp; }
            var page = new T.Group();
            page.position.set(0, H / 2 + 0.05, 0);
            page.rotation.x = -0.13;
            var back = box(W + 0.04, H + 0.04, 0.012, 0xe9e6de, 0.03, -0.03, -0.02, page);
            back.rotation.z = 0.02;
            var paper = box(W + 0.04, H + 0.04, 0.016, 0xfbfaf6, 0, 0, 0, page);
            if (a.src && !ART_TEX[a.id]) {
                ART_TEX[a.id] = picTex(a.src);
                ART_TEX[a.id].anisotropy = 8;
            }
            var face = plate(W, H, ART_TEX[a.id] || picTex(''), 0, 0, 0.0095, page);
            // The highlighter lets the letters through: it tints the paper, like the flat sheet's band.
            var ink = new T.Color(a.accent || '#f5b83d').lerp(new T.Color('#ffffff'), 1 - ART_INK);
            var tint = new T.MeshBasicMaterial({ color: ink, blending: T.MultiplyBlending, transparent: true, depthWrite: false,
                                                 toneMapped: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
            var marks = (a.lines || []).map(function (ln) {
                var geo = new T.PlaneGeometry(1, 1);
                geo.translate(0.5, 0, 0);                      // it grows from its left end
                var m = new T.Mesh(geo, tint), lh = Math.max(0.011, (+ln.h || 0.014) * 1.12);
                m.position.set(-W / 2 + (+ln.x || 0) * W - 0.012 * W, H / 2 - ((+ln.y || 0) + (+ln.h || 0) / 2) * H, 0.0125);
                m.scale.set(0.0001, lh * H, 1);
                m.visible = false;
                m.renderOrder = 2;
                page.add(m);
                return { m: m, t: +ln.t || 0, w: (Math.max(0.02, +ln.w || 0) + 0.024) * W };
            });
            g.add(page);
            box(Math.min(0.9, W * 0.5), 0.06, 0.34, 0x5b6578, 0, 0.03, -0.1, g);
            return { g: g, marks: marks, tops: [back, paper, face], stroke: +a.stroke || 1.15,
                     page: { W: W, H: H, y: H / 2 + 0.05, lean: 0.13 } };
        },
        // A newspaper front page, typeset by the app (user, 2026-12-03: the modelled one's headline
        // was "mangled"): its headline, 1 to 3 words, across the page.
        newspaper: function (o) {
            var g = new T.Group(), W = 2.1, H = 1.56;
            var head = String(o.text || 'NEWS').trim().toUpperCase();
            var page = new T.Group();
            page.position.set(0, H / 2 + 0.05, 0);
            page.rotation.x = -0.16;
            box(W, H, 0.05, 0xe7e2d6, 0.02, -0.02, -0.03, page);
            box(W, H, 0.02, 0xf4f1ea, 0, 0, 0, page);
            plate(W * 0.985, H * 0.985, texCanvas(1100, 820, function (gx, CW, CH) {
                var M = 54, seed = seeded(head.length * 97 + 3);
                gx.fillStyle = '#f4f1ea';
                gx.fillRect(0, 0, CW, CH);
                gx.fillStyle = '#16181d';
                gx.fillRect(M, 40, CW - 2 * M, 6);
                gx.fillRect(M, 52, CW - 2 * M, 2);
                fit(gx, 'T H E   D A I L Y   R E C O R D', CW / 2, 92, CW - 2 * M, 44, 800, '#16181d');
                gx.fillRect(M, 128, CW - 2 * M, 2);
                gx.fillRect(M, 134, CW - 2 * M, 6);
                var hh = wrapFit(gx, head, CW / 2, 172, CW - 2 * M, 230, 900, '#101216', 2, 'center', 70);
                var y = 172 + hh.h + 34, colW = (CW - 2 * M - 60) / 3;
                gx.fillStyle = '#16181d';
                gx.fillRect(M, y - 16, CW - 2 * M, 3);
                for (var c = 0; c < 3; c++) {
                    var x = M + c * (colW + 30), yy = y + 6;
                    if (c === 1) { gx.fillStyle = '#c9c4b8'; gx.fillRect(x, yy, colW, 150); yy += 172; }
                    for (; yy < CH - 46; yy += 26) { gx.fillStyle = '#b9b5ab'; gx.fillRect(x, yy, colW * (0.72 + 0.28 * seed()), 10); }
                }
            }), 0, 0, 0.0115, page);
            g.add(page);
            box(0.8, 0.06, 0.34, 0x5b6578, 0, 0.03, -0.12, g);
            return { g: g };
        },
        // The user's picture (a screenshot, a photo) on a framed board on an
        // easel, the picture's own shape, shown whole. o.src: its data URI.
        picture: function (o) {
            var g = new T.Group(), a = Math.max(0.35, Math.min(3, +o.aspect || 1.4));
            var W = a >= 2.2 / 1.6 ? 2.2 : 1.6 * a, H = W / a, cy = 0.32 + H / 2;
            [-W * 0.32, W * 0.32].forEach(function (x) {
                var leg = cyl(0.035, 0.035, cy + H * 0.2, 0x6b4a32, x, (cy + H * 0.2) / 2, -0.12, g, 8);
                leg.rotation.x = -0.08;
            });
            cyl(0.03, 0.03, cy, 0x6b4a32, 0, cy / 2, -0.42, g, 8).rotation.x = 0.32;
            box(W + 0.16, H + 0.16, 0.07, 0x1f2937, 0, cy, 0, g);
            plate(W, H, picTex(o.src || ''), 0, cy, 0.04, g);
            return { g: g };
        },
        whiteboard: function (o) {
            var g = new T.Group();
            [-0.95, 0.95].forEach(function (x) { cyl(0.03, 0.03, 1.5, 0x94a3b8, x, 0.75, 0, g, 8); });
            box(2.2, 1.3, 0.06, 0xcbd5e1, 0, 1.25, 0, g);
            plate(2.1, 1.2, boardTex(o.text || '', '#fbfdff', '#1e3a8a', 512, 292, 70), 0, 1.25, 0.032, g);
            return { g: g };
        },
        // A custom model of a named thing from the script (explainer_models3d): Meshy's textured
        // mesh, else Claude's part model; until one is made, a plain crate stands in for it.
        model: function (o, seed) {
            if (isCoins(o, o.model)) return goldCoins(o.model, o);       // coins are built here, as struck metal
            if (o.model && o.model.mesh) {
                var mm = buildMesh(o.model, o);      // Meshy's textured model
                if (mm) return mm;
            }
            if (o.model && o.model.parts && o.model.parts.length) return buildModel(o.model);
            return KIT.pending(o, seed);
        },
        // A thing whose model is not made yet (user, 2026-12-14, of two cardboard crates labelled "Anthropic
        // HQ" and "Hunger striker" while a build was still making its models: "why are these 3D objects
        // boxes???"). A crate reads as the thing itself; this reads as a place kept for it: a low pale
        // base with a see-through outline of a block over it.
        pending: function () {
            var g = new T.Group();
            addMesh(new T.CylinderGeometry(0.46, 0.5, 0.06, 36), mat(0xdfe3ea, 0.8), 0, 0.03, 0, g);
            var ghost = new T.MeshStandardMaterial({ color: srgb(0xc9d3e3), roughness: 0.9, transparent: true, opacity: 0.22, depthWrite: false });
            var body = addMesh(new T.BoxGeometry(0.62, 0.9, 0.62), ghost, 0, 0.53, 0, g);
            body.castShadow = false;
            var edges = new T.LineSegments(new T.EdgesGeometry(body.geometry), new T.LineBasicMaterial({ color: srgb(0x8fa0ba), transparent: true, opacity: 0.7 }));
            edges.position.copy(body.position);
            g.add(edges);
            return { g: g, pending: true };
        },
        // A stat plate (user 2026-12-02, after JoshSullivanSpace's "10 PLANNED PADS"): a dark
        // slab on two short legs, a big number over a small caption ("125,000 | ACRES").
        plate: function (o) {
            var g = new T.Group();
            var parts = String(o.text || '').split('|');
            var big = (parts[0] || '').trim(), small = parts.slice(1).join(' ').trim();
            if (GLASS3D) {
                glassLeg(g, -0.7, 0.46); glassLeg(g, 0.7, 0.46);
                glassBoard(g, 1.9, 0.86, 0.88);
                clearPlate(1.82, 0.78, statTex(big, small, true, BOARD_INK), 0, 0.88, 0.058, g).renderOrder = 4;
                return { g: g };
            }
            box(0.08, 0.5, 0.08, 0x3a3f45, -0.7, 0.25, -0.02, g);
            box(0.08, 0.5, 0.08, 0x3a3f45, 0.7, 0.25, -0.02, g);
            box(1.9, 0.86, 0.1, 0x23272c, 0, 0.88, 0, g);
            plate(1.82, 0.78, statTex(big, small), 0, 0.88, 0.052, g);
            return { g: g };
        },
        sign: function (o) {
            var g = new T.Group();
            if (GLASS3D) {
                glassLeg(g, 0, 1.02);
                glassBoard(g, 1.5, 0.6, 1.3);
                clearPlate(1.4, 0.5, boardTex(o.text || '', null, BOARD_INK || '#ffffff', 512, 183, 70), 0, 1.3, 0.058, g).renderOrder = 4;
                return { g: g };
            }
            cyl(0.05, 0.05, 1.4, 0x8a5a3a, 0, 0.7, 0, g, 10);
            box(1.45, 0.56, 0.08, 0xb07a4a, 0, 1.28, 0.02, g);
            plate(1.37, 0.48, boardTex(o.text || '', '#f3e6cf', '#3b2414', 512, 180, 70), 0, 1.28, 0.065, g);
            return { g: g };
        },
        // A speech bubble: a flattened capsule. Its words are printed on its
        // front (letters only, on a surface bent to follow the bubble), not on
        // a flat card in front of it.
        bubble: function (o) {
            var g = new T.Group(), R = 0.44, L = 0.8, D = 0.45, cy = 0.5;
            var b = addMesh(new T.CapsuleGeometry(R, L, 8, 24), mat(0xf8fafc, 0.4), 0, cy, 0, g);
            b.rotation.z = Math.PI / 2;
            b.scale.set(1, 1, D);
            var tail = addMesh(new T.ConeGeometry(0.14, 0.34, 12), mat(0xf8fafc, 0.4), -0.46, 0.08, 0, g);
            tail.rotation.z = 2.6;
            // (an emoji answer is printed over the bubble's whole face, not in the band its words get)
            var emo = o.text && String(o.text).trim().length <= 12 && !/[A-Za-z0-9]/.test(o.text) && /[\u203C-\u3299\uD83C-\uDBFF]/.test(o.text);
            if (emo) printOn(boardTex(o.text, '', '#121824', 520, 300, 66), 1.3, 0.75, function (x, y) {
                var ex = Math.max(0, Math.abs(x) - L / 2), r2 = R * R - ex * ex - y * y;
                return r2 > 0 ? D * Math.sqrt(r2) : 0;
            }, 0, cy, g);
            else if (o.text) printOn(boardTex(o.text, '', '#121824', 520, 184, 66), 1.3, 0.46, function (x, y) {
                var ex = Math.max(0, Math.abs(x) - L / 2), r2 = R * R - ex * ex - y * y;
                return r2 > 0 ? D * Math.sqrt(r2) : 0;
            }, 0, cy, g);
            else [-0.28, 0, 0.28].forEach(function (x) { ball(0.07, 0x334155, x, 0.5, 0.18, g); });
            return { g: g };
        },
        gear: function (o) {
            var g = new T.Group(), sh = new T.Shape(), n = 10;
            for (var k = 0; k < n * 4; k++) {
                var a = (k / (n * 4)) * TAU2, r = (k % 4 === 1 || k % 4 === 2) ? 0.62 : 0.5;
                var x = Math.cos(a) * r, y = Math.sin(a) * r;
                if (k) sh.lineTo(x, y); else sh.moveTo(x, y);
            }
            sh.closePath();
            var hole = new T.Path();
            hole.absarc(0, 0, 0.18, 0, TAU2, true);
            sh.holes.push(hole);
            var wheel = new T.Group();
            wheel.position.y = 0.75;
            extrude(sh, 0.2, hexOr(o.color, 0x94a3b8), wheel);
            g.add(wheel);
            box(0.12, 0.5, 0.12, 0x5b6578, 0, 0.25, -0.12, g);
            return { g: g, spin: wheel };
        },
        lightbulb: function (o) {
            var g = new T.Group();
            cyl(0.15, 0.13, 0.28, 0x94a3b8, 0, 0.14, 0, g, 16);
            [0.3, 0.36].forEach(function (y) { addMesh(new T.TorusGeometry(0.135, 0.02, 6, 20), mat(0x7b8494, 0.4, 0.4), 0, y, 0, g).rotation.x = Math.PI / 2; });
            var glass = new T.Mesh(new T.SphereGeometry(0.36, 24, 18), new T.MeshStandardMaterial({
                color: srgb(0xffe27a), emissive: srgb(hexOr(o.color, 0xffc21a)), emissiveIntensity: 0.75, roughness: 0.2,
                transparent: true, opacity: 0.92
            }));
            glass.position.y = 0.66;
            g.add(glass);
            var fil = new T.Mesh(new T.TorusGeometry(0.08, 0.018, 6, 16, Math.PI), basic(0xfff8e0));
            fil.position.y = 0.62;
            g.add(fil);
            for (var k = 0; k < 5; k++) {
                var a = -0.9 + k * 0.45;
                var ray = new T.Mesh(new T.BoxGeometry(0.05, 0.2, 0.03), basic(0xffd54a));
                ray.position.set(Math.sin(a) * 0.58, 0.66 + Math.cos(a) * 0.58, 0);
                ray.rotation.z = -a;
                g.add(ray);
            }
            return { g: g };
        },
        magnifier: function (o) {
            var g = new T.Group(), lens = new T.Group();
            lens.position.set(0, 1.0, 0);
            addMesh(new T.TorusGeometry(0.38, 0.07, 12, 32), mat(hexOr(o.color, 0x334155), 0.4, 0.2), 0, 0, 0, lens);
            var glass = new T.Mesh(new T.CircleGeometry(0.36, 32), new T.MeshStandardMaterial({
                color: srgb(0xbfe3f5), transparent: true, opacity: 0.45, roughness: 0.05
            }));
            lens.add(glass);
            var handle = cyl(0.06, 0.07, 0.75, 0x7a4a2a, 0.42, -0.42, 0, lens, 12);
            handle.rotation.z = 0.78;
            g.add(lens);
            return { g: g };
        },
        clock: function () {
            var g = new T.Group(), face = new T.Group();
            face.position.y = 0.75;
            badge(0.55, 0x334155, texCanvas(256, 256, function (gx) {
                gx.fillStyle = '#f8fafc';
                gx.fillRect(0, 0, 256, 256);
                gx.fillStyle = '#334155';
                for (var k = 0; k < 12; k++) {
                    var a = k / 12 * TAU2;
                    gx.fillRect(128 + Math.cos(a) * 100 - 5, 128 + Math.sin(a) * 100 - 5, 10, 10);
                }
                gx.strokeStyle = '#121824';
                gx.lineCap = 'round';
                gx.lineWidth = 12;
                gx.beginPath(); gx.moveTo(128, 128); gx.lineTo(128, 60); gx.stroke();
                gx.lineWidth = 9;
                gx.beginPath(); gx.moveTo(128, 128); gx.lineTo(180, 150); gx.stroke();
            }), face);
            g.add(face);
            box(0.5, 0.2, 0.3, 0x334155, 0, 0.1, 0, g);
            return { g: g };
        },
        calendar: function (o) {
            var g = new T.Group(), page = new T.Group(), S = 1.3;
            // What it shows: a day under its month ("NOV 10 2026"), a year ("2027"), or a month.
            var raw = String(o.text || '').trim(), up = raw.toUpperCase();
            var yr = (up.match(/\b(19|20)\d\d\b/) || [''])[0];
            var mon = (up.match(/\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\b/) || ['', ''])[1];
            var day = (up.replace(/\b(19|20)\d\d\b/, ' ').match(/\b([0-3]?\d)\b/) || ['', ''])[1];
            var top, big;
            if (mon && day) { top = mon + (yr ? ' ' + yr : ''); big = day; }
            else if (mon) { top = yr || 'MONTH'; big = mon; }
            else if (yr) { top = 'YEAR'; big = yr; }
            else { var ws = raw.split(' '); big = ws[0] || '1'; top = ws.length > 1 ? ws.slice(1).join(' ') : 'DAY'; }
            page.position.set(0, S * 0.5 + 0.04, 0.12);
            page.rotation.x = -0.26;
            box(S, S, 0.05, 0x334155, 0, 0, -0.03, page);
            plate(S * 0.95, S * 0.95, texCanvas(512, 512, function (gx) {
                gx.fillStyle = '#ffffff';
                gx.fillRect(0, 0, 512, 512);
                gx.fillStyle = '#e23b2e';
                gx.fillRect(0, 0, 512, 132);
                fit(gx, top, 256, 70, 440, 72, 800, '#ffffff');
                fit(gx, big, 256, 326, 452, 250, 900, '#121824');
            }), 0, 0, 0.001, page);
            for (var k = -4; k <= 4; k++) {
                var ring = addMesh(new T.TorusGeometry(0.045, 0.012, 6, 14), mat(0x9aa3ad, 0.35, 0.8), k * S * 0.105, S * 0.5, -0.02, page);
                ring.rotation.y = Math.PI / 2;
            }
            g.add(page);
            // The easel back that holds it up.
            var back = box(S * 0.9, S * 0.9, 0.04, 0x2a3442, 0, S * 0.43, -0.36, g);
            back.rotation.x = 0.3;
            return { g: g };
        },
        flag: function (o) {
            var g = new T.Group();
            cyl(0.03, 0.03, 1.9, 0xcbd5e1, 0, 0.95, 0, g, 8);
            box(0.8, 0.5, 0.03, hexOr(o.color, 0xf05252), 0.42, 1.62, 0, g);
            ball(0.06, 0xf5b83d, 0, 1.92, 0, g);
            return { g: g };
        },
        trophy: function (o) {
            // One solid cup: base, foot, stem with a knot, a closed bowl with a
            // rolled rim, and handles that leave and rejoin the bowl's wall.
            var g = new T.Group(), gold = mat(0xf5b83d, 0.24, 0.7), inside = mat(0xd99a22, 0.35, 0.6);
            inside.side = T.BackSide;
            box(0.64, 0.2, 0.64, 0x3b2a1e, 0, 0.1, 0, g);
            box(0.5, 0.06, 0.5, 0x2a1d14, 0, 0.23, 0, g);
            addMesh(new T.CylinderGeometry(0.15, 0.2, 0.07, 32), gold, 0, 0.295, 0, g);
            addMesh(new T.CylinderGeometry(0.045, 0.075, 0.24, 20), gold, 0, 0.45, 0, g);
            addMesh(new T.SphereGeometry(0.085, 24, 16), gold, 0, 0.6, 0, g);
            var CUP = 0.63, H = 0.64, R = function (u) { return 0.06 + 0.34 * Math.pow(Math.sin(u * Math.PI / 2), 0.85); };
            var pts = [new T.Vector2(0.001, 0)];
            for (var k = 0; k <= 20; k++) pts.push(new T.Vector2(R(k / 20), (k / 20) * H));
            addMesh(new T.LatheGeometry(pts, 40), gold, 0, CUP, 0, g);
            addMesh(new T.LatheGeometry(pts, 40), inside, 0, CUP, 0, g);   // the inside of the bowl, from above
            var rim = addMesh(new T.TorusGeometry(R(1), 0.026, 12, 48), gold, 0, CUP + H, 0, g);
            rim.rotation.x = Math.PI / 2;
            [-1, 1].forEach(function (sd) {
                var ya = 0.16, yb = 0.52, ra = R(ya / H) - 0.012, rb = R(yb / H) - 0.012;
                var curve = new T.CubicBezierCurve3(
                    new T.Vector3(sd * ra, CUP + ya, 0), new T.Vector3(sd * (ra + 0.34), CUP + ya - 0.05, 0),
                    new T.Vector3(sd * (rb + 0.3), CUP + yb + 0.1, 0), new T.Vector3(sd * rb, CUP + yb, 0));
                addMesh(new T.TubeGeometry(curve, 32, 0.034, 12, false), gold, 0, 0, 0, g);
            });
            box(0.36, 0.11, 0.012, 0xf5b83d, 0, 0.1, 0.322, g);
            if (o && o.text) {
                var eng = plate(0.34, 0.1, boardTex(o.text, '', '#3b2a1e', 256, 76, 54), 0, 0.1, 0.329, g);
                eng.material.transparent = true;
            }
            return { g: g };
        },
        // More things to act a script out with (user 2026-11-30: "be more creative ... only
        // use [bots] when referring to an agent or bot"): ranks, scores, measures, trade-offs, a model.
        podium: function (o) {
            // 2 - 1 - 3, the winner in the middle; text: the names, first to third ("Claude, GPT-5, Gemini").
            var g = new T.Group(), names = String(o.text || '').split(/\s*,\s*/).filter(Boolean);
            var cols = [[-0.62, 0.55, 2, 0xcbd5e1], [0, 0.85, 1, hexOr(o.color, 0xf5b83d)], [0.62, 0.38, 3, 0xd08a4e]];
            cols.forEach(function (c) {
                box(0.6, c[1], 0.6, c[3], c[0], c[1] / 2, 0, g);
                plate(0.4, 0.24, boardTex(String(c[2]), '#0f172a', '#f8fafc', 256, 154, 96), c[0], Math.max(0.15, c[1] / 2 - 0.06), 0.302, g);
                var who = names[c[2] - 1];
                if (who) plate(0.58, 0.16, boardTex(who, '#f8fafc', '#0f172a', 512, 140, 64), c[0], c[1] / 2 + 0.24, 0.302, g);
            });
            return { g: g };
        },
        scoreboard: function (o) {
            // A leaderboard on legs; text: "name score" pairs, best first ("Claude 72, GPT-5 61").
            var g = new T.Group(), rows = String(o.text || '').split(/\s*,\s*/).filter(Boolean).slice(0, 5);
            [-0.9, 0.9].forEach(function (x) { cyl(0.035, 0.035, 1.0, 0x475569, x, 0.5, 0, g, 8); });
            box(2.1, 1.3, 0.1, 0x111827, 0, 1.45, 0, g);
            var tex = texCanvas(640, 400, function (c, W, H) {
                c.fillStyle = '#0b1220'; c.fillRect(0, 0, W, H);
                var n = Math.max(1, rows.length), step = H / (n + 0.6);
                (rows.length ? rows : ['—']).forEach(function (r, i) {
                    var y = step * (i + 0.8), m = r.match(/^(.*?)[\s:=]*([-+]?[$€£]?\d[\d.,]*\s*%?)$/);
                    c.fillStyle = i === 0 ? '#f5b83d' : '#94a3b8';
                    c.font = '800 ' + Math.round(step * 0.5) + 'px ' + FONT;
                    c.textAlign = 'left'; c.textBaseline = 'middle';
                    c.fillText(String(i + 1), 28, y);
                    fit(c, m ? m[1] : r, 90, y, W * 0.55, Math.round(step * 0.5), 700, '#e2e8f0', 'left');
                    if (m) fit(c, m[2], W - 30, y, W * 0.3, Math.round(step * 0.55), 800, i === 0 ? '#f5b83d' : '#e2e8f0', 'right');
                });
            });
            plate(2.0, 1.2, tex, 0, 1.45, 0.052, g);
            return { g: g };
        },
        gauge: function (o) {
            // A dial; text: a reading "78%" or "0.78" sets the needle (half way when none).
            var g = new T.Group(), v = parseFloat(String(o.text || '').replace(/[^\d.]/g, ''));
            if (!(v >= 0)) v = 50;
            if (v <= 1) v *= 100;
            v = Math.max(0, Math.min(100, v));
            // The post stands wholly behind the dial's body (user, 2026-12-04: "there is a digital artifact
            // on the speed limit object that is flickering": the post's front lay inside the half
            // disc, in the same plane as its front, and the two fought for the pixels). The half disc
            // is a closed solid, so its flat top shows no open inside either.
            box(0.18, 0.5, 0.12, 0x475569, 0, 0.25, -0.11, g);
            var face = new T.Group();
            face.position.set(0, 0.95, 0);
            g.add(face);
            var dial = new T.Shape();
            dial.absarc(0, 0, 0.62, Math.PI, 2 * Math.PI, false);
            dial.closePath();
            var dgeo = new T.ExtrudeGeometry(dial, { depth: 0.08, bevelEnabled: false, curveSegments: 40 });
            dgeo.translate(0, 0, -0.04);
            addMesh(dgeo, mat(0x1e293b, 0.5), 0, 0, 0, face);
            [[0, 0x3cc878], [1, 0xf5b83d], [2, 0xf05252]].forEach(function (b) {
                var seg = new T.Mesh(new T.RingGeometry(0.42, 0.56, 24, 1, Math.PI - (b[0] + 1) * Math.PI / 3, Math.PI / 3),
                                     new T.MeshBasicMaterial({ color: b[1], side: T.DoubleSide }));
                seg.position.z = 0.045;
                face.add(seg);
            });
            var needle = new T.Group();
            needle.position.z = 0.06;
            needle.rotation.z = Math.PI / 2 - (v / 100) * Math.PI;
            box(0.04, 0.5, 0.02, hexOr(o.color, 0xf8fafc), 0, 0.25, 0, needle);
            face.add(needle);
            ball(0.06, 0xf8fafc, 0, 0, 0.07, face);
            return { g: g };
        },
        scale: function (o) {
            // A balance; text "left", "right" or "even": the heavier side goes down.
            var g = new T.Group(), side = String(o.text || '').toLowerCase();
            var tilt = /left/.test(side) ? 0.18 : /right/.test(side) ? -0.18 : 0;
            box(0.8, 0.08, 0.5, 0x5b4636, 0, 0.04, 0, g);
            cyl(0.04, 0.05, 1.2, 0x94a3b8, 0, 0.66, 0, g, 12);
            var beam = new T.Group();
            beam.position.y = 1.28;
            beam.rotation.z = tilt;
            g.add(beam);
            box(1.6, 0.05, 0.05, hexOr(o.color, 0xf5b83d), 0, 0, 0, beam);
            [-0.78, 0.78].forEach(function (x) {
                var hang = new T.Group();
                hang.position.x = x;
                hang.rotation.z = -tilt;
                beam.add(hang);
                cyl(0.008, 0.008, 0.42, 0x94a3b8, 0, -0.21, 0, hang, 6);
                addMesh(new T.CylinderGeometry(0.3, 0.22, 0.06, 28), mat(hexOr(o.color, 0xf5b83d), 0.3, 0.6), 0, -0.44, 0, hang);
            });
            ball(0.06, 0xf8fafc, 0, 1.28, 0.03, g);
            return { g: g };
        },
        target: function (o) {
            // A bullseye on a stand with an arrow in the middle (accuracy, a goal hit).
            var g = new T.Group();
            [-0.3, 0.3].forEach(function (x) { cyl(0.03, 0.03, 0.9, 0x8a5a3a, x, 0.45, -0.1, g, 8).rotation.x = 0.18; });
            var face = new T.Group();
            face.position.set(0, 1.05, 0);
            g.add(face);
            [[0.62, 0xf8fafc], [0.5, hexOr(o.color, 0xf05252)], [0.37, 0xf8fafc], [0.24, hexOr(o.color, 0xf05252)], [0.11, 0xf5b83d]].forEach(function (r, i) {
                var d = addMesh(new T.CylinderGeometry(r[0], r[0], 0.06 + i * 0.006, 40), mat(r[1], 0.6), 0, 0, i * 0.004, face);
                d.rotation.x = Math.PI / 2;
            });
            var arr = new T.Group();
            arr.position.set(0.02, 0.02, 0.1);
            arr.rotation.set(-0.35, 0.3, 0);
            face.add(arr);
            var shaft = cyl(0.015, 0.015, 0.7, 0x8a5a3a, 0, 0, 0.33, arr, 8);
            shaft.rotation.x = Math.PI / 2;
            box(0.12, 0.002, 0.14, 0xf05252, 0, 0.03, 0.62, arr);
            box(0.002, 0.12, 0.14, 0xf05252, 0, 0.0, 0.62, arr);
            return { g: g };
        },
        ladder: function (o) {
            // Climbing up the ranks; text: a word on the top rung's sign (e.g. "#1").
            var g = new T.Group(), c = hexOr(o.color, 0xd08a4e);
            [-0.32, 0.32].forEach(function (x) { box(0.06, 2.2, 0.06, c, x, 1.1, 0, g); });
            for (var r = 0; r < 7; r++) box(0.64, 0.04, 0.05, c, 0, 0.2 + r * 0.3, 0, g);
            g.rotation.x = -0.12;
            if (o.text) plate(0.6, 0.3, boardTex(o.text, '#f5b83d', '#0f172a', 256, 128, 72), 0, 2.38, 0.05, g);
            return { g: g };
        },
        mountain: function (o) {
            // A peak with snow and a flag on top (a goal, the hardest test).
            var g = new T.Group();
            var hill = addMesh(new T.ConeGeometry(1.1, 1.9, 7), mat(hexOr(o.color, 0x6b7280), 0.9), 0, 0.95, 0, g);
            hill.rotation.y = 0.3;
            var snow = addMesh(new T.ConeGeometry(0.42, 0.72, 7), mat(0xf8fafc, 0.8), 0, 1.54, 0, g);
            snow.rotation.y = 0.3;
            cyl(0.015, 0.015, 0.5, 0xcbd5e1, 0, 2.12, 0, g, 6);
            box(0.3, 0.18, 0.01, 0xf05252, 0.15, 2.28, 0, g);
            box(0.5, 0.5, 0.6, 0x57606f, 0.8, 0.25, 0.2, g).rotation.y = 0.5;
            return { g: g };
        },
        medal: function (o) {
            // A medal on its ribbon (gold by default; color: silver #cbd5e1 or bronze #d08a4e); text: on its face.
            var g = new T.Group(), c = hexOr(o.color, 0xf5b83d);
            box(0.16, 0.5, 0.02, 0x4c8dff, -0.1, 1.25, -0.02, g).rotation.z = 0.25;
            box(0.16, 0.5, 0.02, 0xf05252, 0.1, 1.25, -0.02, g).rotation.z = -0.25;
            var d = addMesh(new T.CylinderGeometry(0.32, 0.32, 0.06, 40), mat(c, 0.25, 0.75), 0, 0.85, 0, g);
            d.rotation.x = Math.PI / 2;
            clearPlate(0.46, 0.46, boardTex(o.text || '★', '', '#7a4b12', 256, 256, o.text ? 72 : 150), 0, 0.85, 0.036, g, true);
            box(0.06, 0.6, 0.06, 0x64748b, 0, 0.3, -0.1, g);
            return { g: g };
        },
        // An AI model's weights (user, 2026-12-14, of "Model weights" shown as a hard drive: "model weights
        // should be something like AI and numbers"): a dark panel on legs, rows of numbers on it (a few of
        // them lit), and a small neural network drawn at its left.
        weights: function (o) {
            var g = new T.Group(), col = '#' + new T.Color(hexOr(o.color, 0x4c8dff)).getHexString();
            [-0.85, 0.85].forEach(function (x) { cyl(0.035, 0.035, 0.9, 0x475569, x, 0.45, 0, g, 8); });
            box(2.1, 1.3, 0.1, 0x111827, 0, 1.4, 0, g);
            var rnd = seeded(7331);
            var tex = texCanvas(840, 520, function (c, W, H) {
                c.fillStyle = '#0b1220'; c.fillRect(0, 0, W, H);
                // the network, at the left
                var layers = [3, 4, 2], pts = [];
                layers.forEach(function (n, li) {
                    var colP = [];
                    for (var k = 0; k < n; k++) colP.push([70 + li * 95, H / 2 + (k - (n - 1) / 2) * 92]);
                    pts.push(colP);
                });
                c.strokeStyle = 'rgba(148,163,184,0.5)'; c.lineWidth = 2;
                for (var li = 0; li + 1 < pts.length; li++) pts[li].forEach(function (a) {
                    pts[li + 1].forEach(function (b) { c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.stroke(); });
                });
                pts.forEach(function (colP) { colP.forEach(function (p) {
                    c.fillStyle = col; c.beginPath(); c.arc(p[0], p[1], 17, 0, Math.PI * 2); c.fill();
                }); });
                // the numbers, in rows
                c.font = '600 34px ui-monospace, Menlo, Consolas, monospace';
                c.textAlign = 'right'; c.textBaseline = 'middle';
                for (var r = 0; r < 8; r++) for (var q = 0; q < 3; q++) {
                    var v = (rnd() * 2 - 1), lit = rnd() < 0.16;
                    c.fillStyle = lit ? '#f5b83d' : (v < 0 ? '#7c8aa3' : '#cbd5e1');
                    c.fillText((v < 0 ? '-' : '') + Math.abs(v).toFixed(3), 490 + q * 160, 52 + r * 60);
                }
            });
            plate(2.0, 1.2, tex, 0, 1.4, 0.052, g);
            return { g: g };
        },
        network: function (o) {
            // A neural network: layers of glowing nodes joined by thin lines (an AI model, not a bot).
            var g = new T.Group(), c = hexOr(o.color, 0xa78bfa), layers = [3, 4, 4, 2], nodes = [];
            layers.forEach(function (n, li) {
                var x = (li - (layers.length - 1) / 2) * 0.62, col = [];
                for (var k = 0; k < n; k++) {
                    var y = 1.0 + (k - (n - 1) / 2) * 0.4;
                    var m = addMesh(new T.SphereGeometry(0.1, 18, 12),
                                    // (grey balls, the lines in the thing's colour; user, 2026-12-19: "make the balls in
                                    // the AI 3D model grey not white": lit in its own colour a ball washed out to white)
                                    new T.MeshStandardMaterial({ color: srgb(0x4f5967), roughness: 0.55, metalness: 0.05 }), x, y, 0, g);
                    col.push(m.position.clone());
                }
                nodes.push(col);
            });
            var lineMat = new T.LineBasicMaterial({ color: c, transparent: true, opacity: 0.7 });
            for (var li = 0; li + 1 < nodes.length; li++) nodes[li].forEach(function (a) {
                nodes[li + 1].forEach(function (b) {
                    g.add(new T.Line(new T.BufferGeometry().setFromPoints([a, b]), lineMat));
                });
            });
            box(0.9, 0.08, 0.4, 0x334155, 0, 0.04, 0, g);
            cyl(0.03, 0.03, 0.4, 0x475569, 0, 0.25, 0, g, 8);
            return { g: g, spin: null };
        },
        shield: function (o) {
            var g = new T.Group(), sh = new T.Shape();
            sh.moveTo(-0.45, 0.5);
            sh.lineTo(0.45, 0.5);
            sh.lineTo(0.45, 0.05);
            sh.quadraticCurveTo(0.45, -0.42, 0, -0.62);
            sh.quadraticCurveTo(-0.45, -0.42, -0.45, 0.05);
            sh.closePath();
            var s = new T.Group();
            s.position.y = 0.66;
            extrude(sh, 0.14, hexOr(o.color, 0x4c8dff), s);
            plate(0.5, 0.5, symbolTex('check', '#4c8dff'), 0, 0.02, 0.1, s).material.transparent = true;
            g.add(s);
            return { g: g };
        },
        pin: function (o) {
            var g = new T.Group(), c = hexOr(o.color, 0xf05252);
            var tip = addMesh(new T.ConeGeometry(0.26, 0.75, 20), mat(c, 0.45), 0, 0.38, 0, g);
            tip.rotation.x = Math.PI;
            ball(0.32, c, 0, 0.92, 0, g);
            ball(0.12, 0xf8fafc, 0, 0.95, 0.24, g);
            return { g: g };
        },
        arrow_up: function (o) { return arrow(o, 1); },
        arrow_down: function (o) { return arrow(o, -1); },
        check: function () { return disc('check', '#3cc878', 0x2a9d5c); },
        cross: function () { return disc('cross', '#f05252', 0xc23b3b); },
        question: function () { return disc('?', '#4c8dff', 0x2f6fd6); },
        star: function () { return disc('star', '#f5b83d', 0xc99a1e); },       // where a city is, over its country's map
        brand: function (o) {
            var g = new T.Group(), coin = new T.Group();
            coin.position.y = 0.75;
            badge(0.7, 0xf5b83d, brandTex(o.logo, o.label), coin);
            g.add(coin);
            return { g: g };
        }
    };
    function arrow(o, dir) {
        var g = new T.Group(), sh = new T.Shape();
        sh.moveTo(-0.18, 0);
        sh.lineTo(0.18, 0);
        sh.lineTo(0.18, 0.95);
        sh.lineTo(0.42, 0.95);
        sh.lineTo(0, 1.55);
        sh.lineTo(-0.42, 0.95);
        sh.lineTo(-0.18, 0.95);
        sh.closePath();
        var a = new T.Group();
        extrude(sh, 0.24, hexOr(o.color, dir > 0 ? 0x3cc878 : 0xf05252), a);
        if (dir < 0) {
            a.rotation.z = Math.PI;
            a.position.y = 1.55;
        }
        g.add(a);
        return { g: g };
    }
    function disc(sym, bg, rim) {
        var g = new T.Group(), d = new T.Group();
        d.position.y = 0.45;
        badge(0.45, rim, symbolTex(sym, bg), d);
        g.add(d);
        return { g: g };
    }

    function buildDioramas() {
        var sp = stage.spot;
        // Places (user, 2026-12-03: the scenes "need to tell a story like a connected timeline", the
        // opening was "too many screen switches"): sections in a row with the same place id play at
        // one spot on one set, as beats of one continuous scene; a new place is a new spot the
        // camera travels to.
        var pi = -1, lastKey = null, lastT1 = null;
        if (LOOK === 'model-world') {
            SCENES.forEach(function (sc) {
                (sc.objects || []).forEach(function (o) {
                    o.x = (+o.x || 0) * DENSE_X; o.z = (+o.z || 0) * DENSE_Z;
                    (o.moves || []).forEach(function (m) { m.x = (+m.x || 0) * DENSE_X; m.z = (+m.z || 0) * DENSE_Z; });
                });
            });
        }
        SCENES.forEach(function (sc, si) {
            if (LOOK === 'model-world') {
                var pkey = sc.place || sc.id;
                // (back to back on the narration's clock: a video slide between two sections of a place does not split it)
                if (pi < 0 || pkey !== lastKey || lastT1 === null
                        || (Math.abs(sc.t0 - lastT1) >= 0.25 && Math.abs(storyT(sc.t0) - storyT(lastT1)) >= 0.25)) {
                    pi++;
                    // Where it stands and its set come once its things are laid out (layoutPlaces).
                    PLACES.push({ pos: sp.at.clone(), set: null, setting: sc.setting || 'site', ds: [], n: pi,
                                  fade: [], presence: 0, w: PLATE_W });
                }
                lastKey = pkey;
                lastT1 = sc.t1;
            }
            var root = new T.Group();
            root.position.copy(LOOK === 'model-world' ? PLACES[pi].pos : sp.at);
            root.scale.set(sp.s, sp.s, sp.s);
            root.visible = false;
            pack.scene.add(root);
            var pic = ((CFG.photos || {})[sc.id] || {}).pic || '';
            var items = (sc.objects || []).map(function (o, i) {
                if (o.kind === 'picture') o = Object.assign({}, o, { src: pic });
                // The user's picture on this thing's screen (o.screen_pic: the slide it came from, while the
                // same device stays in the story after that slide).
                if (o.screen === 'picture') o = Object.assign({}, o, { screen_src: o.screen_pic ? (((CFG.photos || {})[o.screen_pic] || {}).pic || pic) : pic });
                BOARD_INK = GLASS3D && LIGHT_PLACE[sc.setting || 'site'] ? '#0b0d10' : '';
                var made = (KIT[o.kind] || KIT.box)(o, i);
                var holder = new T.Group();
                var lift = +o.lift || FLOATS[o.kind] || 0;
                holder.position.set(+o.x || 0, lift, +o.z || 0);
                holder.rotation.y = (+o.turn || 0) * Math.PI / 180;
                // In Model world the Meshy things lead: plates, signs, logos and bubbles are smaller
                // (a stat plate stood in front of the robot it was about, 2026-12-03).
                var thing = o.kind === 'model' || o.kind === 'picture' || MW_PRINT[o.kind];
                var s = (+o.size || 1) * (LOOK !== 'model-world' ? 1 : thing ? MW_THING : MW_GRAPHIC);
                var inner = new T.Group();
                inner.add(made.g);
                holder.add(inner);
                root.add(holder);
                var bb = new T.Box3().setFromObject(made.g);
                // No thing takes over the plate: its footprint is at most MW_WIDE across.
                var foot = Math.max(bb.max.x - bb.min.x, bb.max.z - bb.min.z) * s;
                if (LOOK === 'model-world' && foot > MW_WIDE) s *= MW_WIDE / foot;
                holder.scale.set(s, s, s);
                var h = Math.max(0.3, bb.max.y);
                var shadow = lift ? null : stageShadow(holder, 0, 0.012, 0, 0.5 * Math.max(0.6, bb.max.x - bb.min.x), 0.42, 0.16);
                if (made.bars) made.bars.forEach(function (b) { setBar(b, 0.02); });
                var moves = (o.moves || []).filter(function (m) { return isFinite(+m.t); })
                    .sort(function (a, b) { return a.t - b.t; });
                return { o: o, i: i, holder: holder, inner: inner, made: made, top: lift + h * s, mid: lift + h * s * 0.55, t: +o.t || sc.t0,
                         base: lift, r: 0.5 * s * Math.max(0.4, bb.max.x - bb.min.x, bb.max.z - bb.min.z),
                         shadow: shadow, sh0: shadow ? shadow.scale.clone() : null, h: h,
                         p0: { x: +o.x || 0, z: +o.z || 0, lift: lift, size: s, turn: +o.turn || 0 },
                         gk: s / (+o.size || 1),
                         moves: moves.length ? moves : null,
                         // (Model world: a thing never leaves while it can be seen, see animateDioramas.)
                         leaveT: LOOK !== 'model-world' && isFinite(+o.leave) && o.leave !== '' && o.leave != null ? +o.leave : null };
            });
            var links = (sc.links || []).map(function (ln) {
                var A = items[ln.a], B = items[ln.b];
                if (!A || !B) return null;
                var a = A.holder.position, b = B.holder.position;
                var arc = ln.style === 'arc';
                var p0 = new T.Vector3(a.x, arc ? A.mid : 0.03, a.z), p2 = new T.Vector3(b.x, arc ? B.mid : 0.03, b.z);
                var p1 = p0.clone().add(p2).multiplyScalar(0.5);
                p1.y = arc ? Math.max(A.top, B.top) + 0.9 : 0.03;
                var curve = new T.QuadraticBezierCurve3(p0, p1, p2);
                var n = Math.max(6, Math.round(curve.getLength() / 0.28));
                var dots = [];
                for (var k = 1; k < n; k++) {
                    var d = new T.Mesh(new T.SphereGeometry(0.06, 10, 8), basic(0xf5b83d));
                    d.position.copy(curve.getPoint(k / n));
                    d.visible = false;
                    root.add(d);
                    dots.push(d);
                }
                return { t: +ln.t || sc.t0, dots: dots, A: A, B: B, arc: arc };
            }).filter(Boolean);
            var dd = { sc: sc, root: root, items: items, links: links, place: LOOK === 'model-world' ? PLACES[pi] : null };
            items.forEach(function (it) { it.d = dd; });
            if (dd.place) dd.place.ds.push(dd);
            dioramas.push(dd);
        });
        // Back to back: the camera stays down and hands over at the shared boundary.
        dioramas.sort(function (a, b) { return a.sc.t0 - b.sc.t0; });
        for (var j = 1; j < dioramas.length; j++) {
            var A = dioramas[j - 1], B = dioramas[j];
            // (with only a video slide or another hold between them they are back to back on the narration's clock)
            var held = Math.abs(B.sc.t0 - A.sc.t1) >= 0.25 && Math.abs(storyT(B.sc.t0) - storyT(A.sc.t1)) < 0.25;
            if (Math.abs(B.sc.t0 - A.sc.t1) < 0.25 || held) {
                var cut = (A.sc.t1 + B.sc.t0) / 2;
                A.cutOut = held ? A.sc.t1 : cut;
                B.cutIn = held ? B.sc.t0 : cut;
                B.heldIn = held;
                B.joinIn = A;
                A.joinOut = B;
                B.samePlace = A.nextSame = !!(A.place && A.place === B.place);
                // The same thing in both scenes travels over (the truck drives on to the next place).
                // Model world: only a beat of the same place takes a thing over, where it stands. Nothing
                // travels from place to place (user, 2026-12-04: "this calendar comes into frame in the
                // scene -- moves back out and then in again"): the next place's own one pops up when the
                // story names it there, and the one before stays where it stood.
                if (LOOK !== 'model-world' || B.samePlace) B.items.forEach(function (it) {
                    var from = it.o.carry != null ? A.items[+it.o.carry] : null;
                    if (!from) return;
                    it.carry = from;
                    from.carriedOut = true;
                });
            }
        }
        if (LOOK === 'model-world') layoutPlaces();
    }
    // ---- The storyline (user, 2026-12-03: "the objects are laid down in random spots on the table",
    // "the objects are too close", "the camera ... should move across a storyline"). A place's
    // things stand in ONE line in the order they come into the story, left to right, each with
    // room of its own; the plate is as long as its story, and the next place starts where it
    // ends. What stands on another thing (a cross on a calendar, a logo over a rack) stays on it.
    // A thing has ONE spot for the whole place and one life (user, 2026-12-04: "I dont want the
    // objects to appear until they are referenced in the script ... No more object disappearing
    // then popping back up. They should pop up smoothly when mentioned and stay until out of frame
    // of the camera"): it pops up there when the story first names it and stands there from then
    // on, through the beats that leave it out and after the camera has gone on to the next place.
    // It never takes a new spot (a sheet gliding up the line passed in front of the camera while it
    // read an article: "a flash on top of the article").
    var SLOT_GAP = 0.36, ROW_Z = [-0.16, 0.16], PLACE_GAP = 0.7;     // (a deeper zigzag hid the back ones behind their neighbours)
    var MOVE_SIDE = 0.1, MOVE_GROW = 1.1;        // how far a move may go sideways and grow: both inside the thing's own spot
    // The line winds (user, 2026-12-04: "I don't want the path to be totally straight. It should bend and
    // turn just like the direction of the objects"): the things stand along a gentle wave across their
    // plate, a different stretch of it in every place, and the walk under them follows it.
    var WIND_A = 1.05, WIND_L = 10.5;
    function windZ(pl, x) { return WIND_A * Math.sin(2 * Math.PI * x / WIND_L + pl.n * 2.1); }
    function windSlope(pl, x) { return WIND_A * 2 * Math.PI / WIND_L * Math.cos(2 * Math.PI * x / WIND_L + pl.n * 2.1); }
    function isThing(it) { return it.o.kind === 'model' || it.o.kind === 'picture' || !!MW_PRINT[it.o.kind]; }
    function layoutPlace(pl) {
        var threads = [], named = {};
        pl.ds.forEach(function (d, bi) {
            d.items.forEach(function (it) {
                it.bi = bi;
                var from = it.carry && it.carry.thread && it.carry.thread.pl === pl ? it.carry.thread : null;
                // A thing a beat left out and a later beat names again is the same thing: it never left.
                var name = it.o.key ? it.o.kind + ':' + it.o.key : '';
                if (!from && name && named[name]) from = named[name];
                var last = from ? from.items[from.items.length - 1] : null;
                if (last && last.d === d) from = last = null;            // two of a kind in one beat are two things
                if (from) {
                    it.carry = last; it.prev = last; last.next = it;
                    it.thread = from; from.items.push(it);
                } else {
                    it.carry = null;
                    it.thread = { items: [it], root: it, t: it.t, r: it.r, pl: pl, kids: [] };
                    threads.push(it.thread);
                    if (name) named[name] = it.thread;
                }
                it.thread.r = Math.max(it.thread.r, it.r);
            });
        });
        // What rides on a thing: a graphic at the thing's spot (or where the thing moves to in that
        // scene), and anything that floats (a logo, a bubble, a mark), which goes over the thing
        // nearest to it. Only what stands on the ground takes a spot in the line.
        var free = [];
        var near = function (a, b) {
            var ax = +a.o.x || 0, az = +a.o.z || 0, best = Math.hypot((+b.o.x || 0) - ax, (+b.o.z || 0) - az);
            (b.moves || []).forEach(function (m) { best = Math.min(best, Math.hypot((+m.x || 0) - ax, (+m.z || 0) - az)); });
            return best;
        };
        // Over its thing: its own small offset when it stood on it, else just beside its top.
        var attach = function (th, base, baseItem, d0) {
            var a = th.root, floats = a.p0.lift > 0.05;
            th.onto = base;
            th.baseItem = baseItem;
            if (a.o.kind === 'star' && mapCountry(baseItem.o)) {
                // On the map's face, where the city is.
                var uv = cityOnMap(a.o, (+a.o.x || 0) - (+baseItem.o.x || 0));
                var mw = 2 * baseItem.r * 0.8, m0 = baseItem.base || 0, mh = Math.max(0.3, baseItem.top - m0);
                th.onMap = true;
                th.beside = false;
                th.off = [uv[0] * mw, MAP_STAR_FRONT];
                th.lift = m0 + clamp(uv[1], 0.12, 0.88) * mh - 0.45 * a.holder.scale.y;
                return;
            }
            th.beside = d0 >= 0.36;
            th.off = th.beside ? [clamp(baseItem.r, 0.5, 1.6) + clamp(a.r, 0.3, 0.7) + 0.1, 0.3]
                : [(+a.o.x || 0) - (+baseItem.o.x || 0), (+a.o.z || 0) - (+baseItem.o.z || 0)];
            // Over a thing it clears the thing's top, however tall (user, 2026-12-08: a cross sat half inside a
            // tower's roof: the old ceiling of 2.7 was under the roof). A second mark over the same thing goes
            // above the first, not into it.
            var stack = (base.riders = (base.riders || 0) + (floats && !th.beside ? 1 : 0));
            th.lift = !floats ? null : th.beside ? clamp(a.p0.lift, 0.9, 1.5)
                : Math.max(Math.min(2.7, a.p0.lift), baseItem.top + 0.4) + Math.max(0, stack - 1) * 1.0;
        };
        threads.forEach(function (th) {
            var a = th.root, floats = a.p0.lift > 0.05, base = null, bestD = 1e9, at = null;
            if (isThing(a) && !floats) { free.push(th); return; }
            threads.forEach(function (tb) {
                if (tb === th) return;
                var b = tb.items.filter(function (x) { return x.d === a.d; })[0];
                // A star goes to a country's map in its place, even one an earlier scene set down.
                var onMap = a.o.kind === 'star' && mapCountry(tb.root.o);
                if (!b && onMap) b = tb.root;
                if (!b || !isThing(b) || b.p0.lift > 0.05) return;
                var dd = onMap ? -1 : near(a, b);
                if (dd < bestD && (floats || dd < 0.36)) { bestD = dd; base = tb; at = b; }
            });
            if (!base) { free.push(th); return; }
            th.nearD = bestD;
            attach(th, base, at, bestD);
        });
        // The line grows beat by beat: each thing takes the next spot when the story first names
        // it, and keeps it. The story only ever goes on along the line (user, 2026-12-04: "the camera
        // moves a bit too much and too quickly ... the hook section is where this is most apparent":
        // most of its travel there was running back along the desk to an early thing for one mark,
        // then forward again). So when a mark comes for a thing that the line has left two spots or
        // more behind:
        // - a mark that lands ON the thing (a cross on the calendar) names the thing again: one more
        //   of it pops up at the end of the line, where the story is, with the mark on it; the
        //   first one stays where it stands;
        // - a mark that only floats beside it (a logo, a bubble) floats beside the newest thing.
        var line = [], lineT = [], lineIt = [], beatOf = function (d) { return pl.ds.indexOf(d); };
        pl.ds.forEach(function (d, bi) {
            // The beat's new things and its marks, each in its own moment: "behind" is judged against the
            // line as it is when the mark is spoken, not as it will be when the beat ends (in one long beat
            // the two "on record" coins were sent beside a thing named seven seconds later, far off the
            // frame; user, 2026-12-04: "the 'on record' animations ... are way off screen").
            var todo = free.filter(function (th) { return th.root.d === d; }).map(function (th) { return { th: th, t: th.t }; })
                .concat(threads.filter(function (k) { return k.onto && k.root.d === d; }).map(function (k) { return { kid: k, t: k.t }; }));
            todo.sort(function (a, b) { return a.t - b.t || (a.kid ? 1 : 0) - (b.kid ? 1 : 0) || (+(a.th || a.kid).root.o.x || 0) - (+(b.th || b.kid).root.o.x || 0); });
            todo.forEach(function (q) {
                if (q.th) {
                    var th = q.th;
                    // Its spot is as wide as it ever gets (a move may grow it a little).
                    var grows = th.items.some(function (it) { return it.moves; });
                    th.rr = clamp(th.r * (grows ? MOVE_GROW : 1) + (grows ? MOVE_SIDE : 0), 0.5, 1.8);
                    th.segs = [{ beat: bi, slot: line.length }];
                    line.push(th);
                    lineT.push(th.t);
                    lineIt.push(th.root);
                    return;
                }
                var kid = q.kid, base = kid.onto;
                // Its thing is not in the line yet (it is named a moment later), or is still close by: the mark is with it.
                if (!base.segs || !line.length || line.length - 1 - base.segs[base.segs.length - 1].slot < 2) return;
                if (kid.beside) {
                    var latest = line[line.length - 1];
                    attach(kid, latest, latest.items.filter(function (x) { return x.d === d; })[0] || latest.items[latest.items.length - 1], kid.nearD);
                    return;
                }
                var head = base.items.filter(function (x) { return x.d === d; })[0];
                if (!head) return;
                // From this beat on it is one more of the thing: it pops up on the mark's words, and the one before stays.
                if (head.prev) head.prev.next = null;
                head.prev = null;
                head.carry = null;
                head.popT = Math.max(beatStart(d), kid.t - 0.25);
                base.segs.push({ beat: bi, slot: line.length });
                line.push(base);
                lineT.push(kid.t);
                lineIt.push(head);
            });
        });
        threads.forEach(function (th) { if (th.onto) th.onto.kids.push(th); });
        // Room on a thing's right for what floats beside it.
        free.forEach(function (th) { th.pad = th.kids.some(function (k) { return k.beside; }) ? 1.3 : 0; });
        var xs = [], x = 0;
        line.forEach(function (th, i) {
            if (i) x += line[i - 1].rr + (line[i - 1].pad || 0) + th.rr + SLOT_GAP;
            xs.push(x);
        });
        var len = line.length ? x + line[0].rr + line[line.length - 1].rr + (line[line.length - 1].pad || 0) : 0;
        var W = Math.max(PLATE_W, len + 1.5);
        var shift = line.length ? -(x / 2) + (line[0].rr - line[line.length - 1].rr) / 2 : 0;       // the line centred on its plate
        var spotOf = function (th, d) {
            var bi = beatOf(d), seg = th.segs[0];
            th.segs.forEach(function (g) { if (g.beat <= bi) seg = g; });
            return { x: xs[seg.slot] + shift, z: windZ(pl, xs[seg.slot] + shift) };
        };
        var put = function (it, sx, sz, lift) {
            var ox = +it.o.x || 0, oz = +it.o.z || 0;
            it.p0.x = sx; it.p0.z = sz;
            it.holder.position.x = sx; it.holder.position.z = sz;
            if (lift != null) {
                // A floater sits clear above the thing it rides on.
                var up = lift - it.p0.lift;
                it.p0.lift = lift; it.holder.position.y = lift;
                it.base = lift; it.top += up; it.mid += up;
                (it.moves || []).forEach(function (m) { m.lift = Math.max(+m.lift || 0, lift); });
            }
            // A move never reaches a neighbour (user, 2026-12-04: a calendar slid into the clock beside
            // it: "no 3D model merge / bleed / overlap"): a step forward or back in its own lane, a hair
            // sideways, at most as large as its spot allows; it neither balloons nor flies up into the camera.
            (it.moves || []).forEach(function (m) {
                m.x = sx + clamp(((+m.x || 0) - ox) * 0.2, -MOVE_SIDE, MOVE_SIDE);
                m.z = sz + clamp(((+m.z || 0) - oz) * 0.4, -0.5, 0.6);
                m.size = clamp(+m.size || 1, (+it.o.size || 1) * 0.85, (+it.o.size || 1) * MOVE_GROW);
                if (lift == null) m.lift = Math.min(+m.lift || 0, it.p0.lift + 0.25);
            });
        };
        free.forEach(function (th) {
            th.items.forEach(function (it) { var q = spotOf(th, it.d); put(it, q.x, q.z, null); });
            // Several things riding on one fan out, so they do not sit on each other.
            var on = th.kids.filter(function (k) { return !k.beside && !k.onMap; }), by = th.kids.filter(function (k) { return k.beside; });
            th.kids.forEach(function (kid) {
                var list = kid.beside ? by : on, k = list.indexOf(kid);
                var fan = kid.beside || kid.onMap ? 0 : list.length > 1 ? (k - (list.length - 1) / 2) * 0.62 : 0;
                kid.items.forEach(function (it) {
                    var q = spotOf(th, it.d);
                    // Several beside one thing stand in a row, a whole one apart, at one height (user, 2026-12-14,
                    // of two logo coins and a network over one camera: things stacked on one spot). They were put
                    // one above the other and half a step back, and from the camera's side they covered each other.
                    put(it, q.x + kid.off[0] + fan + (kid.beside ? k * Math.max(1.0, 2.3 * (kid.r || 0)) : 0), q.z + kid.off[1], kid.lift);
                });
            });
            var q0 = spotOf(th, th.root.d);
            th.sx = q0.x; th.sz = q0.z;
        });
        pl.free = free;
        pl.lineIt = lineIt;
        pl.line = line;
        // Where the path runs: past each spot, in front of its thing, at the time the story gets there.
        pl.way = line.map(function (th, i) { return { x: xs[i] + shift, z: windZ(pl, xs[i] + shift), r: th.rr, t: lineT[i] }; });
        return W;
    }
    // ---- The journey's path (user, 2026-12-04: "Draw a path line from scene to scene to show where
    // the journey of the video is going"; then: "more structured and something like a sidewalk or a
    // road ... under the objects, not in front of it, taking more space ... not so bright ... kind
    // of subtle"). A sidewalk runs under every place's line of things and on, in a bend, to the
    // next place: kerbs along its edges, slab joints across it and a faint chevron on every other
    // slab, pointing the way the story goes. It is a quiet tone of the ground it lies on, the
    // same from end to end: it does not light up as the story goes along it (user, 2026-12-04:
    // "the path doesn't need to highlight where it is going - the path alone is enough as it is
    // distracting").
    var ROAD_W = 3.0, ROAD_SLAB = 1.25, ROAD_SEG = 1.25, ROAD_END = 0.9, ROAD_TONE = 0.7;
    var PATH = { dashes: [], table: [], len: 0, mats: {} };
    function roadMats(setting) {
        var light = setting === 'night' || setting === 'desk';      // a pale walk on a dark ground, a dark one on a pale ground
        var key = light ? 'light' : 'dark';
        if (PATH.mats[key]) return PATH.mats[key];
        var rgb = light ? '236,228,212' : '34,38,46', k = light ? 1.45 : 1;       // a pale tone needs a little more to show on wood
        var tex = texCanvas(256, 512, function (g, W, H) {
            // One tile is two slabs long (v runs along the walk, up the canvas).
            g.clearRect(0, 0, W, H);
            g.fillStyle = 'rgba(' + rgb + ',' + (0.10 * k).toFixed(3) + ')';
            g.fillRect(0, 0, W, H);
            g.fillStyle = 'rgba(' + rgb + ',' + (0.26 * k).toFixed(3) + ')';
            g.fillRect(6, 0, 9, H);                          // the kerbs
            g.fillRect(W - 15, 0, 9, H);
            g.fillStyle = 'rgba(' + rgb + ',' + (0.17 * k).toFixed(3) + ')';
            g.fillRect(15, 0, W - 30, 4);                    // the joints between slabs
            g.fillRect(15, H / 2, W - 30, 4);
            g.strokeStyle = 'rgba(' + rgb + ',' + (0.15 * k).toFixed(3) + ')';        // a chevron on one slab of the two, pointing on
            g.lineWidth = 11;
            g.lineJoin = 'miter';
            g.beginPath();
            g.moveTo(W / 2 - 46, H * 0.25 + 26);
            g.lineTo(W / 2, H * 0.25 - 26);
            g.lineTo(W / 2 + 46, H * 0.25 + 26);
            g.stroke();
        });
        tex.wrapS = T.ClampToEdgeWrapping;
        tex.wrapT = T.RepeatWrapping;
        tex.anisotropy = 8;
        tex.needsUpdate = true;
        return (PATH.mats[key] = new T.MeshBasicMaterial({ map: tex, transparent: true, opacity: ROAD_TONE, depthWrite: false,
                                                           toneMapped: false, polygonOffset: true, polygonOffsetFactor: -1,
                                                           polygonOffsetUnits: -1 }));
    }
    // Where the walk crosses from place a to the next place b, as a z on a's plate (b stands PLACE_DZ back, so
    // on b it is that plus PLACE_DZ): midway between where the two waves would end, kept on both plates.
    function pathCross(a, b) {
        var lim = PLATE_D / 2 - ROAD_W / 2 - 0.15;
        return clamp((windZ(a, a.w / 2) + windZ(b, -b.w / 2) - PLACE_DZ) / 2, -lim, lim - PLACE_DZ);
    }
    function buildPath() {
        var total = 0, withWay = function (pl) { return pl && pl.set && pl.way && pl.way.length; };
        PLACES.forEach(function (pl, n) {
            if (!withWay(pl)) return;
            var W = pl.w, next = PLACES[n + 1], prev = PLACES[n - 1], mat = roadMats(pl.setting), i;
            // Its centre line: under the things, from this plate's own edge to its other edge. It does not
            // run over the gap onto the next plate (user, 2026-12-15, of a fan of crossed lines where the walk
            // bent from a floor onto a notebook: "one scene type path ends on the edge and then the path for the
            // new scene type starts from the other edge"). That bend lay at this plate's height, turned in less
            // room than the walk is wide (its two sides crossed), and was drawn in this ground's tone on the next
            // one. Now each walk eases to the point both plates share and meets its edge square, so the next
            // plate's walk starts straight across from where this one stops.
            var xs = -W / 2 + 0.04, xe = W / 2 - 0.04;
            var zOut = withWay(next) ? pathCross(pl, next) : null, zIn = withWay(prev) ? pathCross(prev, pl) + PLACE_DZ : null;
            // A walk moves over only as far as it can without a turn tighter than half its own width (such a
            // turn folds its inner side over itself, or pinches the walk to a point): where the two waves
            // end far apart, each comes part of the way, and the two ends face each other a little apart
            // across the gap. The wave alone never turns that tightly.
            var easeIn = clamp(W * 0.46, 2.2, 4.6), easeOut = easeIn;
            function eased(px, zi, zo) {
                var z = windZ(pl, px), u;
                // The wave itself, moved over by a smooth step (no jump in its bend at either end): moved by
                // nothing it is the plain wave, which never turns tightly.
                if (zi != null && px < xs + easeIn) { u = clamp(1 - (px - xs) / easeIn, 0, 1); z += (zi - windZ(pl, xs)) * u * u * u * (u * (6 * u - 15) + 10); }
                if (zo != null && px > xe - easeOut) { u = clamp(1 - (xe - px) / easeOut, 0, 1); z += (zo - windZ(pl, xe)) * u * u * u * (u * (6 * u - 15) + 10); }
                return z;
            }
            function tightest(zi, zo, x0, x1) {             // the smallest turn radius of the walk between x0 and x1
                var h = 0.05, r = 1e9;
                for (var px = x0 + h; px <= x1 - h + 1e-6; px += 0.05) {
                    var za = eased(px - h, zi, zo), zb = eased(px, zi, zo), zc = eased(px + h, zi, zo);
                    var d1 = (zc - za) / (2 * h), d2 = (zc - 2 * zb + za) / (h * h);
                    if (Math.abs(d2) > 1e-6) r = Math.min(r, Math.pow(1 + d1 * d1, 1.5) / Math.abs(d2));
                }
                return r;
            }
            function reach(target, atIn) {                   // as far toward the shared point as stays a smooth turn
                var home = windZ(pl, atIn ? xs : xe), lo = 0, hi = 1, need = ROAD_W / 2 + 0.25;
                for (var k = 0; k < 9; k++) {
                    var f = (lo + hi) / 2, zt = home + (target - home) * f;
                    var ok = (atIn ? tightest(zt, null, xs, xs + easeIn) : tightest(null, zt, xe - easeOut, xe)) >= need;
                    if (ok) lo = f; else hi = f;
                }
                return home + (target - home) * lo;
            }
            if (zIn != null) zIn = reach(zIn, true);
            if (zOut != null) zOut = reach(zOut, false);
            function wayZ(px) { return eased(px, zIn, zOut); }
            var pts = [], nMain = Math.ceil((xe - xs) / 0.25);
            for (i = 0; i <= nMain; i++) { var px = xs + (xe - xs) * i / nMain; pts.push([px, wayZ(px)]); }
            pl.wayEnds = [pts[0].map(function (v) { return +v.toFixed(3); }), pts[pts.length - 1].map(function (v) { return +v.toFixed(3); })];
            var lens = [0];
            for (i = 1; i < pts.length; i++) lens.push(lens[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
            var len = lens[lens.length - 1], g = new T.Group();
            g.position.y = 0.008;                           // on the plate, under the things' shadows
            pl.set.add(g);
            // The walk's two sides. On the inside of a turn tighter than half its width the side would run
            // backwards and cross the other one (a bow-tie); there it waits at the corner while the outside
            // sweeps round, as a real kerb does.
            var sideA = [], sideB = [], tans = [];
            for (i = 0; i < pts.length; i++) {
                var pa = pts[Math.max(0, i - 1)], pb = pts[Math.min(pts.length - 1, i + 1)];
                var ux = pb[0] - pa[0], uz = pb[1] - pa[1], ul = Math.hypot(ux, uz) || 1;
                ux /= ul; uz /= ul;
                if (i === 0 || i === pts.length - 1) { ux = 1; uz = 0; }      // its ends are cut along the plate's edge
                tans.push([ux, uz]);
                sideA.push([pts[i][0] - uz * ROAD_W / 2, pts[i][1] + ux * ROAD_W / 2]);
                sideB.push([pts[i][0] + uz * ROAD_W / 2, pts[i][1] - ux * ROAD_W / 2]);
            }
            [sideA, sideB].forEach(function (side) {
                for (var j = 1; j < side.length; j++) {
                    if ((side[j][0] - side[j - 1][0]) * tans[j][0] + (side[j][1] - side[j - 1][1]) * tans[j][1] <= 0) side[j] = side[j - 1];
                }
            });
            // In stretches a slab long.
            var from = 0;
            while (from < pts.length - 1) {
                var to = from + 1;
                while (to < pts.length - 1 && lens[to] - lens[from] < ROAD_SEG) to++;
                var pos = [], uv = [], idx = [];
                for (i = from; i <= to; i++) {
                    var v = (total + lens[i]) / (2 * ROAD_SLAB);
                    pos.push(sideA[i][0], 0, sideA[i][1], sideB[i][0], 0, sideB[i][1]);
                    uv.push(0, v, 1, v);
                    if (i > from) { var q = (i - from - 1) * 2; idx.push(q, q + 2, q + 1, q + 1, q + 2, q + 3); }
                }
                var geo = new T.BufferGeometry();
                geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
                geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
                geo.setIndex(idx);
                var m = new T.Mesh(geo, mat);
                m.renderOrder = 1;
                g.add(m);
                PATH.dashes.push({ m: m, s: total + (lens[from] + lens[to]) / 2 });
                from = to;
            }
            // When the story reaches each thing, and how far along the walk that is.
            PATH.table.push({ t: pl.way[0].t - 0.9, s: total });
            pl.way.forEach(function (w) {
                var at = clamp(Math.round((w.x - xs) / Math.max(0.001, xe - xs) * nMain), 0, nMain);
                PATH.table.push({ t: w.t, s: total + lens[at] });
            });
            var zs = pts.map(function (q) { return q[1]; });
            PATH.sway = Math.max(PATH.sway || 0, Math.max.apply(null, zs) - Math.min.apply(null, zs));
            total += len;
        });
        PATH.len = total;
        PATH.table.sort(function (a, b) { return a.t - b.t; });
        for (var k = 1; k < PATH.table.length; k++) PATH.table[k].s = Math.max(PATH.table[k].s, PATH.table[k - 1].s);     // only ever onward
    }
    // How far along the whole path the story is at time t (in the scene's units), smoothly.
    function pathRaw(t) {
        var tb = PATH.table, n = tb.length;
        if (!n) return 0;
        if (t <= tb[0].t) return tb[0].s;
        if (t >= tb[n - 1].t) return tb[n - 1].s;
        for (var i = 1; i < n; i++) {
            if (t < tb[i].t) {
                var u = (t - tb[i - 1].t) / Math.max(0.001, tb[i].t - tb[i - 1].t);
                return tb[i - 1].s + (tb[i].s - tb[i - 1].s) * u * u * (3 - 2 * u);
            }
        }
        return tb[n - 1].s;
    }
    function pathAt(t) {
        var sum = 0, wsum = 0;
        for (var i = -4; i <= 4; i++) { var w = 5 - Math.abs(i); sum += w * pathRaw(t + i * 0.12); wsum += w; }
        return sum / wsum;
    }
    // (for checks: each place's plate and the ends of its walk, in the world's units)
    window.__s3dPathPlaces = function () {
        return PLACES.map(function (pl) {
            return { n: pl.n, w: pl.w, x: pl.pos ? +pl.pos.x.toFixed(3) : null, z: pl.pos ? +pl.pos.z.toFixed(3) : null,
                     setting: pl.setting, ends: pl.wayEnds || null };
        });
    };
    window.__s3dPath = function (t) { return PATH.len ? [pathAt(t), PATH.len, PATH.dashes.length, PATH.sway || 0] : null; };
    // The things on show in the frame drawn last, for the checks: [{scene, place, key, kind, x, z, size}]
    // (where each stands in the world, and how far it has popped up: 1 when it is whole).
    window.__s3dThings = function () {
        var out = [];
        dioramas.forEach(function (d) {
            if (!d.root.visible) return;
            d.items.forEach(function (it) {
                if (!it.holder.visible) return;
                var w = d.root.localToWorld(it.holder.position.clone());
                // (px, py: where its middle shows in the 1920 x 1080 frame, by the camera of the frame drawn last)
                var mid = d.root.localToWorld(new T.Vector3(it.holder.position.x, it.mid != null ? it.mid : it.holder.position.y, it.holder.position.z));
                var q = stage.cam ? mid.project(stage.cam) : null;
                out.push({ scene: d.sc.id, place: d.place ? d.place.n : -1, key: it.o.key || '', kind: it.o.kind,
                           x: Math.round(w.x * 1000) / 1000, z: Math.round(w.z * 1000) / 1000,
                           size: Math.round(it.inner.scale.x * 1000) / 1000,
                           px: q ? Math.round(VIEW[0] + (q.x + 1) / 2 * VIEW[2]) : null, py: q ? Math.round(VIEW[1] + (1 - q.y) / 2 * VIEW[3]) : null,
                           front: q ? q.z < 1 : null });
            });
        });
        return out;
    };
    // The layout, for the checks: each place's line of things, in order.
    window.__s3dLayout = function () {
        return PLACES.map(function (pl) {
            return { setting: pl.setting, w: pl.w, x: pl.pos.x, z: pl.pos.z, things: (pl.free || []).map(function (th) {
                return { kind: th.root.o.kind, text: th.root.o.text || th.root.o.label || '', t: th.t, x: th.sx, z: th.sz, r: th.rr,
                         kids: th.kids.map(function (k) { return k.root.o.kind; }), beats: th.items.length,
                         spots: th.segs.map(function (g) { return g.slot; }) };
            }) };
        });
    };
    function layoutPlaces() {
        var sp = stage.spot, edge = 0;
        PLACES.forEach(function (pl, n) {
            var W = layoutPlace(pl);
            if (!n) edge = -W / 2;                         // the first place stands on the spot itself
            pl.w = W;
            pl.pos = sp.at.clone().add(new T.Vector3((edge + W / 2) * sp.s, 0, -n * PLACE_DZ * sp.s));
            edge += W + PLACE_GAP;
            var set = buildSet(pl.setting, W);
            if (set) {
                set.position.copy(pl.pos);
                set.scale.set(sp.s, sp.s, sp.s);
                set.visible = false;
                set.userData.placeSet = true;
                pack.scene.add(set);
                pl.set = set;
                pl.fade = set.userData.fade || [];
            }
            pl.ds.forEach(function (d) {
                d.root.position.copy(pl.pos);
                // Links run between where the things now stand.
                d.links.forEach(function (ln) {
                    var a = ln.A.holder.position, b = ln.B.holder.position;
                    var p0 = new T.Vector3(a.x, ln.arc ? ln.A.mid : 0.03, a.z), p2 = new T.Vector3(b.x, ln.arc ? ln.B.mid : 0.03, b.z);
                    var p1 = p0.clone().add(p2).multiplyScalar(0.5);
                    p1.y = ln.arc ? Math.max(ln.A.top, ln.B.top) + 0.9 : 0.03;
                    var curve = new T.QuadraticBezierCurve3(p0, p1, p2), nn = ln.dots.length;
                    ln.dots.forEach(function (dot, k) { dot.position.copy(curve.getPoint((k + 1) / (nn + 1))); });
                });
            });
        });
        buildPath();
        buildWorldActs();
    }
    function sceneWeight(d, t) {
        // A short scene (a 1.5-3 s hook card) cuts straight in and out: no time for a flight.
        var quick = d.sc.t1 - d.sc.t0 < 3.0 || LOOK === 'model-world';
        var a = d.cutIn != null ? (t >= d.cutIn ? 1 : 0) : quick ? (t >= d.sc.t0 ? 1 : 0) : ease(t, d.sc.t0 - 0.35, d.sc.t0 + 1.25);
        var b = d.cutOut != null ? (t < d.cutOut ? 1 : 0) : quick ? (t < d.sc.t1 ? 1 : 0) : 1 - ease(t, d.sc.t1 - 0.75, d.sc.t1 + 0.45);
        return Math.min(a, b);
    }
    // 0..1: a scene handing over to the next one shrinks its objects away.
    function leaveOf(d, t, i) {
        if (d.cutOut != null) return ease(t, d.cutOut - 0.62 + i * 0.03, d.cutOut + 0.12 + i * 0.03);
        return ease(t, d.sc.t1 - 0.85 + i * 0.03, d.sc.t1 + 0.1 + i * 0.03);
    }
    // The scene on screen and how far the camera has come down to it (0..1).
    function sceneState(t) {
        var best = null;
        dioramas.forEach(function (d) {
            var w = sceneWeight(d, t);
            if (w > 0 && (!best || w > best.w)) best = { d: d, w: w };
        });
        return best;
    }
    // When a beat starts.
    function beatStart(d) { return d.cutIn != null ? d.cutIn : d.sc.t0; }
    // When a thing pops up: when the story names the first of its chain (a thing named again far
    // along the line is one more of it, with its own time).
    function popTime(it) {
        if (it.pop0 != null) return it.pop0;
        var h = it;
        while (h.prev) h = h.prev;
        return (it.pop0 = quickPop(h, h.popT != null ? h.popT : h.t));
    }
    // A short beat (a 1.5-3 s scene of the opening) plays its things quickly (user, 2026-12-14: "during the
    // hook the animations of each slide can't even finish before the next slide is showing - animation NEED
    // to be faster during the hook phase"). A thing took 1.35 s to pop up whatever the beat's length, so one
    // named half a second into a two-second beat was still growing when the beat ended. In a beat shorter
    // than QUICK_BEAT a thing pops in about a quarter of the beat, and starts early enough to stand still
    // for the last third of it.
    var QUICK_BEAT = 3.0;
    function beatLen(it) { var sc = it && it.d && it.d.sc; return sc ? sc.t1 - sc.t0 : 99; }
    function popLen(it) {
        var len = beatLen(it);
        return len < QUICK_BEAT ? clamp(len * 0.34, 0.5, POP_S) : POP_S;       // 0.24 and 0.3 until 2026-12-27: a snap
    }
    function quickPop(it, a) {
        var len = beatLen(it);
        if (!(len < QUICK_BEAT)) return a;
        var t0 = beatStart(it.d);
        return Math.max(t0, Math.min(a, t0 + len * 0.66 - popLen(it)));
    }
    // Model world: where a thing stands at time t. The beat that has it now settles it, in the time
    // of a beat's glide, from how the beat before left it (a function of the time alone: every render
    // worker draws the same frame).
    function mwPose(it, t) {
        var P = poseAt(it, t);
        if (!it.prev) return P;
        var a = beatStart(it.d), u = ease(t, a, a + BEAT_S);
        if (u >= 1) return P;
        var Q = mwPose(it.prev, a);
        return { x: lerp(Q.x, P.x, u), z: lerp(Q.z, P.z, u), lift: lerp(Q.lift, P.lift, u), size: lerp(Q.size, P.size, u),
                 turn: lerp(Q.turn, P.turn, u) };
    }
    // A thing pops up when the story names it: a soft start, a little past full size, then back to rest
    // (user, 2026-12-04: "they can pop up a bit slower ... pop up smoothly when mentioned"; 2026-12-27:
    // "popping too fast -- they should have easing and a slight bounce": about 8% past full size, was 5%).
    var POP_S = 1.35;
    function popUp(t, a, len) {
        var u = clamp((t - a) / (len || POP_S), 0, 1);
        if (u <= 0) return 0;
        if (u >= 1) return 1;
        var v = u * u * (3 - 2 * u);
        return 1 - Math.pow(1 - v, 4) * Math.cos(1.75 * Math.PI * v);
    }
    function animateDioramas(now, cur) {
        var curPl = cur && cur.d.place ? cur.d.place.n : -1, MW = LOOK === 'model-world';
        var reading = MW && cur ? readShare(cur.d, now) : 0;
        dioramas.forEach(function (d) {
            var on, mode = 'live', t = now, bare = false;
            if (MW && d.place) {
                // Model world: every beat that has begun, of the place on screen and of the place
                // before it, shows the things it holds (each thing once: the beat that has it now).
                // The place after shows its ground and its furniture, and none of its things.
                on = curPl >= 0 && (d.place.n === curPl || d.place.n === curPl - 1) && now >= beatStart(d);
                bare = curPl >= 0 && !on && d.place.n === curPl + 1 && d === d.place.ds[0];
                if (on && cur.d !== d) mode = 'kept';
            } else {
                // A scene that handed over stays a moment while its objects shrink away.
                on = (cur && cur.d === d) || (d.cutOut != null && now >= d.cutOut - 0.7 && now < d.cutOut + 0.5);
            }
            d.root.visible = !!(on || bare);
            d.mode = mode;
            if (!d.root.visible) return;
            d.items.forEach(function (it) {
                var te = it.t, inner = it.inner, o = it.o;
                if (MW && d.place) {
                    // One thing, one life: hidden until the story names it, then the beat that has it
                    // now shows it; a beat that leaves it out leaves it standing as it was.
                    it.holder.visible = !bare && (it.carry ? true : now >= popTime(it) - 0.02) && !(it.next && now >= beatStart(it.next.d));
                } else {
                    var gone = (it.leaveT != null && t >= it.leaveT + LEAVE_S)
                        || (it.carriedOut && d.cutOut != null && t >= d.cutOut);
                    it.holder.visible = (t >= te - 0.02 || (it.carry && d.cutIn != null && t >= d.cutIn)) && !gone;
                }
                var carryS = travelOf(d);
                var carrying = !MW && mode === 'live' && it.carry && d.cutIn != null && t < d.cutIn + carryS;
                if (!it.holder.visible) return;
                if (it.made.marks) setMarks(it.made, t, reading > 0.04);
                if (carrying) {
                    // On its way over from the scene before, facing where it goes.
                    var A = d.joinIn, src = it.carry, uu = ease(t, d.cutIn, d.cutIn + carryS);
                    var wFrom = A.root.localToWorld(src.holder.position.clone());
                    var wTo = d.root.localToWorld(new T.Vector3(it.p0.x, it.p0.lift, it.p0.z));
                    it.holder.position.copy(d.root.worldToLocal(wFrom.clone().lerp(wTo, uu)));
                    if (d.samePlace) {
                        // The same thing in the next beat: it stays, or glides to its new spot and size.
                        it.holder.rotation.y = lerp(src.holder.rotation.y, it.p0.turn * Math.PI / 180, uu);
                        var cs = lerp(src.holder.scale.x, it.p0.size, uu);
                        it.holder.scale.set(cs, cs, cs);
                    } else {
                        var head = Math.atan2(wTo.x - wFrom.x, wTo.z - wFrom.z);
                        it.holder.rotation.y = head + (it.p0.turn * Math.PI / 180 - head) * ease(t, d.cutIn + carryS * 0.7, d.cutIn + carryS);
                        it.holder.scale.set(it.p0.size, it.p0.size, it.p0.size);
                    }
                    it.inner.position.set(0, 0, 0);
                    it.inner.rotation.set(0, 0, 0);
                    it.inner.scale.set(1, 1, 1);
                    return;
                }
                if (MW && d.place) {
                    // Where it stands now (its own moves; a new beat settles it from how the last left it).
                    var M = mwPose(it, t);
                    it.holder.position.set(M.x, M.lift, M.z);
                    it.holder.rotation.y = M.turn * Math.PI / 180;
                    it.holder.scale.set(M.size, M.size, M.size);
                    it.top = M.lift + it.h * M.size;
                    it.mid = M.lift + it.h * M.size * 0.55;
                    if (it.shadow) it.shadow.position.y = (0.012 - (M.lift - it.base)) / Math.max(0.05, M.size);
                } else if (it.moves || it.leaveT != null || it.carry) {
                    // The story: where it is now, and on its way out.
                    var P = poseAt(it, t), y = P.lift, sz = P.size, x = P.x;
                    var lv = it.leaveT != null ? ease(t, it.leaveT, it.leaveT + LEAVE_S) : 0;
                    var how = o.leave_how || 'shrink';
                    if (lv > 0) {
                        if (how === 'drop') { y -= 3.2 * lv * lv; sz *= 1 - 0.25 * lv; }
                        else if (how === 'rise') y += 6 * lv * lv;
                        else if (how === 'slide') x += 11 * lv * lv;
                        else sz *= Math.max(0.001, 1 - lv);
                    }
                    it.holder.position.set(x, y, P.z);
                    it.holder.rotation.y = P.turn * Math.PI / 180;
                    it.holder.scale.set(sz, sz, sz);
                    it.top = P.lift + it.h * P.size;
                    it.mid = P.lift + it.h * P.size * 0.55;
                    if (it.shadow) it.shadow.position.y = (0.012 - (y - it.base)) / Math.max(0.05, sz);
                }
                inner.position.set(0, 0, 0);
                inner.rotation.set(0, 0, 0);
                inner.scale.set(1, 1, 1);
                var p = MW ? popUp(t, it.thread ? popTime(it) : quickPop(it, te), popLen(it)) : it.carry ? 1 : arrive(t, te, te + 0.62);
                if (MW) {
                    // Every thing comes the same way: it pops up, smoothly, where it will stand.
                    if (o.enter !== 'grow' || !it.made.bars) {
                        var ps = Math.max(0.001, p);
                        inner.scale.set(ps, ps, ps);
                    }
                } else if (LOOK === 'popup') {
                    inner.rotation.x = -1.35 * (1 - p);
                } else if (o.enter === 'drop') {
                    inner.position.y = 2.4 * (1 - ease(t, te, te + 0.55)) - 0.12 * Math.sin(clamp((t - te - 0.55) / 0.3, 0, 1) * Math.PI);
                } else if (o.enter === 'rise') {
                    inner.scale.y = Math.max(0.001, p);
                } else if (o.enter === 'slide') {
                    inner.position.x = -3.2 * (1 - ease(t, te, te + 1.1));
                } else if (o.enter !== 'grow' || !it.made.bars) {
                    var s = Math.max(0.001, p);
                    inner.scale.set(s, s, s);
                }
                if (it.made.bars) {
                    it.made.bars.forEach(function (b, k) {
                        setBar(b, Math.max(0.02, arrive(t, te + 0.15 + k * 0.18, te + 0.75 + k * 0.18)));
                    });
                }
                if (it.made.wheels) {
                    var roll = o.enter === 'slide' ? (1 - ease(t, te, te + 1.1)) * 9 : 0;
                    it.made.wheels.forEach(function (w) { w.rotation.z = -roll; });
                }
                // Leaving: the objects shrink away (fold down in the pop-up book) as the camera goes back.
                // In Model world nothing leaves while it can be seen: a thing stays where it stands.
                var leave = MW ? 0 : leaveOf(d, t, it.i);
                if (leave > 0) {
                    if (LOOK === 'popup') inner.rotation.x -= 1.35 * leave;
                    else inner.scale.multiplyScalar(Math.max(0.001, 1 - leave));
                }
                if (it.shadow) {
                    // The shadow comes and goes with its object (a falling one's shadow grows as it lands).
                    var sk = (o.enter === 'drop' && LOOK !== 'popup' && !MW ? ease(t, te, te + 0.55) : Math.min(1, p)) * (1 - leave);
                    it.shadow.scale.set(it.sh0.x * Math.max(0.001, sk), 1, it.sh0.z * Math.max(0.001, sk));
                    it.shadow.visible = sk > 0.01;
                }
                if (o.loop === 'float' || (FLOATS[o.kind] && o.loop === 'none')) inner.position.y += 0.07 * Math.sin(now * 1.7 + it.i);
                if (o.loop === 'bob') inner.rotation.z = 0.07 * Math.sin(now * 2.1 + it.i);
                if (o.loop === 'spin' || it.made.spin) {
                    var a = (t - te) * 1.3;
                    if (it.made.spin) it.made.spin.rotation.z = -a; else inner.rotation.y = a;
                }
            });
            d.links.forEach(function (ln) {
                var n = ln.dots.length;
                if (ln.A && ln.B && (ln.A.moves || ln.B.moves)) {
                    // The line follows the objects it joins as they move.
                    var a = ln.A.holder.position, b = ln.B.holder.position;
                    var p0 = new T.Vector3(a.x, ln.arc ? ln.A.mid : 0.03, a.z), p2 = new T.Vector3(b.x, ln.arc ? ln.B.mid : 0.03, b.z);
                    var p1 = p0.clone().add(p2).multiplyScalar(0.5);
                    p1.y = ln.arc ? Math.max(ln.A.top, ln.B.top) + 0.9 : 0.03;
                    var curve = new T.QuadraticBezierCurve3(p0, p1, p2);
                    ln.dots.forEach(function (dot, k) { dot.position.copy(curve.getPoint((k + 1) / (n + 1))); });
                }
                ln.dots.forEach(function (dot, k) {
                    var at = ln.t + (k / n) * 0.8;
                    dot.visible = mode === 'live' && t >= at && t < d.sc.t1 - 0.2;
                    var s = 1 + 0.35 * Math.max(0, Math.sin((t - at) * 5 - k * 0.7));
                    dot.scale.set(s, s, s);
                });
            });
        });
    }
    function showPlaces() {
        PLACES.forEach(function (pl) {
            if (pl.set) pl.set.visible = pl.ds.some(function (d) { return d.root.visible; });
        });
    }
    // ======================================================================
    // 🌍 The world acts (user, 2026-12-20: "The background or the actual environment that hosts the 3D
    // objects needs to be a little bit more relevant animated. Because all it is a bunch of objects on the
    // path that get highlighted as the talking happens. So we need to have some action or animation in the
    // 3D that gives the environment more life and more applicability and context based on what's being read
    // and not just objects popping up"). Two layers, both in Model world only and both a function of the
    // time alone (every render worker draws the same frame):
    //  - ACTIONS (sc.world, from explainer_scenes3d.WORLD_FX): on the narration's words the PLACE does
    //    something around one of its things: the ground cracks, lights switch on across it, buildings rise
    //    out of it, a storm rolls over it, the thing launches. A lasting one stays to its `until` or to the
    //    end of the place; quake and pulse play once.
    //  - LIFE: every set moves a little all the time (traffic in the city, LEDs and data pulses in the lab,
    //    a crane on the site, cloud shadows over the map, window light over the desk, shooting stars at
    //    night, dust in the air), so no place is a still shelf.
    // Everything stands in the place's own group (its plate's units, like its things), so it travels and
    // hides with the place; the sky and the lights are changed only while the camera is on the place.
    // ======================================================================
    var WFX_QUICK = { quake: 1.5, pulse: 2.0 }, WFX_IN = 0.9, WFX_OUT = 0.9;
    var WFX = { ready: false, keyBase: 0, keyCol: null, hemi: null, hemiBase: 0, hemiCol: null, spot: null, expo: 1 };
    var WFX_DEF = { power_on: '#7cc8ff', crack: '#ff6a3d', flood: '#9fb3c8', flow: '#7fd3ff', spread: '#e5484d',
                    shower: '#f5b83d', pulse: '#ff8a3d' };
    function wfxCol(hex, fx) { return setColor(/^#[0-9a-fA-F]{6}$/.test(hex || '') ? hex : (WFX_DEF[fx] || '#ffffff')); }
    function placeEnd(pl) { var d = pl.ds[pl.ds.length - 1]; return d.cutOut != null ? d.cutOut : d.sc.t1; }
    function plateW(pl) { return Math.max(PLATE_W, pl.w || PLATE_W); }
    // The thing an action is on: the one with that key in its beat, or the latest beat before it in the place.
    var WORDS_ONLY = { sign: 1, whiteboard: 1, arrow_up: 1, arrow_down: 1 };
    function actThing(pl, d, key) {
        if (!key) return null;
        for (var i = pl.ds.indexOf(d); i >= 0; i--) {
            var hit = pl.ds[i].items.filter(function (it) { return it.o.key === key; })[0];
            if (hit) return hit;
        }
        return null;
    }
    function liveItem(it, t) { while (it && it.next && t >= beatStart(it.next.d)) it = it.next; return it; }
    // 0..1: how much of the action shows at t.
    function actK(a, t) {
        if (t < a.t) return 0;
        if (WFX_QUICK[a.fx]) return t < a.t + WFX_QUICK[a.fx] ? 1 : 0;
        var k = ease(t, a.t, a.t + WFX_IN);
        if (a.end != null) k *= 1 - ease(t, a.end, a.end + WFX_OUT);
        return k;
    }
    // ---- A flat layer on the plate, drawn by a small shader so it never spills over the plate's edge:
    // a ring that sweeps out (pulse), a stain that spreads (spread), cloud shadows (the map), window light
    // (the desk, the notebook, the studio), a tide (flood).
    var GL_MODE = { ring: 0, stain: 1, clouds: 2, light: 3, tide: 4, glow: 5 };
    function groundLayer(pl, mode, hex, op, add, y) {
        var W = plateW(pl), m = new T.ShaderMaterial({
            transparent: true, depthWrite: false, blending: add ? T.AdditiveBlending : T.NormalBlending,
            uniforms: { uMode: { value: GL_MODE[mode] }, uR: { value: 0 }, uW: { value: 0.35 }, uOp: { value: 0 },
                        uTime: { value: 0 }, uC: { value: new T.Vector2(0, 0) }, uCol: { value: setColor(hex) },
                        uHalf: { value: new T.Vector2(W / 2, PLATE_D / 2) } },
            vertexShader: 'varying vec2 vP; void main() { vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
            fragmentShader: [
                'uniform float uMode, uR, uW, uOp, uTime; uniform vec2 uC, uHalf; uniform vec3 uCol; varying vec2 vP;',
                'float h(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }',
                'float n(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);',
                '  return mix(mix(h(i), h(i + vec2(1.0, 0.0)), f.x), mix(h(i + vec2(0.0, 1.0)), h(i + vec2(1.0, 1.0)), f.x), f.y); }',
                'float fbm(vec2 p) { return 0.5 * n(p) + 0.25 * n(p * 2.03) + 0.125 * n(p * 4.1) + 0.0625 * n(p * 8.3); }',
                'void main() {',
                '  float a = 0.0, d = length(vP - uC);',
                '  float edge = smoothstep(0.0, 0.2, uHalf.x - abs(vP.x)) * smoothstep(0.0, 0.2, uHalf.y - abs(vP.y));',
                '  if (uMode < 0.5) { a = smoothstep(uW, 0.0, abs(d - uR)) + 0.1 * smoothstep(uR, 0.0, d) * step(d, uR); }',
                '  else if (uMode < 1.5) { float e = uR + (fbm(vP * 1.1) - 0.5) * 1.6; a = smoothstep(e, e - 0.7, d); }',
                '  else if (uMode < 2.5) { a = smoothstep(0.52, 0.78, fbm(vP * 0.17 + vec2(uTime * 0.04, uTime * 0.015))); }',
                '  else if (uMode < 3.5) { float s = sin((vP.x * 0.8 + vP.y * 0.45 - uTime * 0.16) * 2.4);',
                '    a = smoothstep(0.6, 0.97, s) * (0.55 + 0.45 * sin(vP.x * 0.11 - uTime * 0.07)); }',
                '  else if (uMode < 4.5) { a = smoothstep(uR, uR - 1.8, vP.x + (fbm(vP * 0.7) - 0.5) * 2.2); }',
                '  else { a = smoothstep(uR, 0.0, d); a *= a; }',
                '  gl_FragColor = vec4(uCol, clamp(a, 0.0, 1.0) * uOp * edge);',
                '  #include <encodings_fragment>',
                '}'].join('\n')
        });
        var mesh = new T.Mesh(new T.PlaneGeometry(W, PLATE_D), m);
        mesh.rotation.x = -Math.PI / 2;
        mesh.position.y = y || 0.03;
        mesh.renderOrder = 3;
        pl.fxg.add(mesh);
        return m.uniforms;
    }
    function glowMatOf(c, op) {
        return new T.MeshBasicMaterial({ color: c, transparent: true, opacity: op == null ? 1 : op, depthWrite: false,
                                         blending: T.AdditiveBlending, toneMapped: false });
    }
    var _m4 = null, _q = null, _v = null, _s = null, _e = null;
    function instSet(im, i, x, y, z, sx, sy, sz, rx, ry, rz) {
        if (!_m4) { _m4 = new T.Matrix4(); _q = new T.Quaternion(); _v = new T.Vector3(); _s = new T.Vector3(); _e = new T.Euler(); }
        _e.set(rx || 0, ry || 0, rz || 0);
        _q.setFromEuler(_e);
        _v.set(x, y, z);
        _s.set(Math.max(1e-4, sx), Math.max(1e-4, sy), Math.max(1e-4, sz));
        _m4.compose(_v, _q, _s);
        im.setMatrixAt(i, _m4);
    }
    function instMesh(geo, material, n, parent) {
        var im = new T.InstancedMesh(geo, material, n);
        im.instanceMatrix.setUsage(T.DynamicDrawUsage);
        im.frustumCulled = false;
        parent.add(im);
        return im;
    }
    // Where an action happens on the plate: its thing's spot, or the middle of the place.
    function anchorOf(a) {
        if (!a.it) return { x: 0, z: 0, r: 0.6, h: 1.2 };
        var P = mwPose(a.it, a.t + 0.1);
        return { x: P.x, z: P.z, r: Math.max(0.4, a.it.r || 0.6), h: Math.max(0.5, a.it.h * P.size) };
    }

    // ---- The actions. Each builder lays its pieces in the place's group and returns update(t, k): k is how
    // much of it shows (0..1, see actK), t the time.
    var ACT = {};
    ACT.pulse = function (pl, a) {
        var U = groundLayer(pl, 'ring', '#ffffff', 0, false, 0.035), c = a.col, A = anchorOf(a);
        U.uCol.value = c;
        U.uC.value.set(A.x, -A.z);
        var U2 = groundLayer(pl, 'ring', '#ffffff', 0, false, 0.036);
        U2.uCol.value = c;
        U2.uC.value.set(A.x, -A.z);
        return function (t, k) {
            [[U, 0], [U2, 0.35]].forEach(function (p) {
                var u = clamp((t - a.t - p[1]) / 1.5, 0, 1);
                p[0].uR.value = 0.3 + 7.5 * (1 - Math.pow(1 - u, 2.2));
                p[0].uW.value = 0.25 + 0.5 * u;
                p[0].uOp.value = k * (u > 0 && u < 1 ? 0.95 * (1 - u * u) : 0);
            });
        };
    };
    ACT.spread = function (pl, a) {
        var U = groundLayer(pl, 'stain', '#ffffff', 0, false, 0.028), A = anchorOf(a);
        U.uCol.value = a.col;
        U.uC.value.set(A.x, -A.z);
        var reach = Math.hypot(plateW(pl) / 2 + Math.abs(A.x), PLATE_D / 2 + Math.abs(A.z)) + 1;
        return function (t, k) {
            var u = ease(t, a.t, a.t + 3.2);
            U.uR.value = 0.4 + reach * u;
            U.uOp.value = 0.5 * k;
        };
    };
    // Lights switch on across the ground in a wave from the thing, and on the wall behind (a hall of racks
    // coming online, a city waking up).
    ACT.power_on = function (pl, a) {
        var W = plateW(pl), A = anchorOf(a), rnd = seeded(811 + pl.n * 31), pts = [], x, z;
        for (x = -W / 2 + 0.35; x <= W / 2 - 0.35; x += 0.5)
            for (z = -PLATE_D / 2 + 0.35; z <= PLATE_D / 2 - 0.35; z += 0.5)
                if (rnd() < 0.62) pts.push({ x: x + (rnd() - 0.5) * 0.12, z: z + (rnd() - 0.5) * 0.12, wall: false,
                                             j: rnd() * 0.35 });
        var wallPts = [], wy;
        for (x = -W / 2 + 0.3; x <= W / 2 - 0.3; x += 0.34)
            for (wy = 0.35; wy <= BACK_H - 0.6; wy += 0.3)
                if (rnd() < 0.5) wallPts.push({ x: x, y: wy, j: rnd() * 0.5, wall: true });
        var on = a.col, off = setColor(pl.setting === 'lab' || pl.setting === 'night' ? '#30363f' : '#8d8578');
        var floor = instMesh(new T.BoxGeometry(0.13, 0.035, 0.13), new T.MeshBasicMaterial({ toneMapped: false }), pts.length, pl.fxg);
        var wall = instMesh(new T.PlaneGeometry(0.16, 0.08), new T.MeshBasicMaterial({ toneMapped: false }), wallPts.length, pl.fxg);
        var glow = groundLayer(pl, 'glow', '#ffffff', 0, true, 0.04);
        glow.uCol.value = on;
        glow.uC.value.set(A.x, -A.z);
        var tmp = new T.Color(), SPEED = 3.2;
        return function (t, k) {
            var front = (t - a.t) * SPEED;
            pts.forEach(function (p, i) {
                var d = Math.hypot(p.x - A.x, p.z - A.z), u = clamp((front - d) / 0.6 - p.j, 0, 1) * k;
                var flick = u > 0 && u < 1 ? 0.6 + 0.4 * Math.sin(t * 40 + i) : 1, rise = clamp((front - d) / 0.4 + 1, 0, 1) * (k > 0 ? 1 : 0);
                instSet(floor, i, p.x, 0.02, p.z, rise, rise, rise);
                floor.setColorAt(i, tmp.copy(off).lerp(on, u * flick));
            });
            wallPts.forEach(function (p, i) {
                var d = Math.hypot(p.x - A.x, PLATE_D / 2 + A.z) * 0.8 + p.y * 0.35;
                var u = clamp((front - d) / 0.5 - p.j, 0, 1) * k, sh = u > 0.01 ? 1 : 0;
                instSet(wall, i, p.x, p.y, -PLATE_D / 2 + 0.02, sh, sh, sh);
                wall.setColorAt(i, tmp.copy(off).lerp(on, u * (0.85 + 0.15 * Math.sin(t * 3 + i * 1.7))));
            });
            floor.instanceColor.needsUpdate = wall.instanceColor.needsUpdate = true;
            floor.instanceMatrix.needsUpdate = wall.instanceMatrix.needsUpdate = true;
            glow.uR.value = Math.min(4.5, 0.5 + front * 0.6);
            glow.uOp.value = 0.35 * k;
        };
    };
    // White model buildings rise out of the plate, from the thing outward (growth, a build-out).
    ACT.build_up = function (pl, a) {
        var W = plateW(pl), A = anchorOf(a), rnd = seeded(4401 + pl.n * 17), blocks = [], x;
        for (x = -W / 2 + 0.5; x < W / 2 - 0.4; x += 0.55 + rnd() * 0.5)
            blocks.push({ x: x, z: -PLATE_D / 2 + 0.45 + rnd() * 0.5, w: 0.4 + rnd() * 0.45, d: 0.4 + rnd() * 0.4,
                          h: 0.6 + Math.pow(rnd(), 1.6) * 1.9 });
        for (x = -W / 2 + 0.6; x < W / 2 - 0.4; x += 1.6 + rnd() * 1.4) {
            var zf = PLATE_D / 2 - 0.4 - rnd() * 0.25;
            if (Math.abs(zf - windZ(pl, x)) < 1.9) continue;            // not on the walk or before a thing
            blocks.push({ x: x, z: zf, w: 0.3 + rnd() * 0.3, d: 0.3 + rnd() * 0.25, h: 0.25 + rnd() * 0.45 });
        }
        var winTex = texCanvas(64, 128, function (g, w, h) {
            g.fillStyle = '#f3efe7'; g.fillRect(0, 0, w, h);
            g.fillStyle = '#c9d3dc';
            for (var yy = 8; yy < h - 6; yy += 12) for (var xx = 6; xx < w - 6; xx += 14) g.fillRect(xx, yy, 8, 6);
        });
        var meshes = blocks.map(function (b) {
            var m = new T.Mesh(new T.BoxGeometry(b.w, b.h, b.d), new T.MeshStandardMaterial({ color: setColor('#f3efe7'),
                                                                                         map: b.h > 0.9 ? winTex : null, roughness: 0.9 }));
            m.geometry.translate(0, b.h / 2, 0);
            m.position.set(b.x, 0, b.z);
            m.castShadow = m.receiveShadow = true;
            pl.fxg.add(m);
            b.delay = Math.hypot(b.x - A.x, b.z - A.z) * 0.22 + rnd() * 0.25;
            return m;
        });
        return function (t, k) {
            blocks.forEach(function (b, i) {
                var u = arrive(t, a.t + b.delay, a.t + b.delay + 0.9) * k;
                meshes[i].visible = u > 0.003;
                meshes[i].scale.set(1, Math.max(0.001, u), 1);
            });
        };
    };
    // Glowing cracks run out from the thing across the plate.
    ACT.crack = function (pl, a) {
        var W = plateW(pl), A = anchorOf(a), rnd = seeded(733 + pl.n * 7), segs = [];
        function grow(x, z, ang, len, width, t0, depth) {
            for (var s = 0; s < len; s++) {
                ang += (rnd() - 0.5) * 0.9;
                var L = 0.22 + rnd() * 0.2, nx = x + Math.cos(ang) * L, nz = z + Math.sin(ang) * L;
                if (Math.abs(nx) > W / 2 - 0.15 || Math.abs(nz) > PLATE_D / 2 - 0.15) return;
                segs.push({ x: (x + nx) / 2, z: (z + nz) / 2, L: L, ang: ang, w: width * (1 - s / (len + 2)), t: t0 + s * 0.05 });
                if (depth < 2 && rnd() < 0.16) grow(nx, nz, ang + (rnd() < 0.5 ? 0.9 : -0.9), Math.round(len * 0.5), width * 0.7, t0 + s * 0.05, depth + 1);
                x = nx; z = nz;
            }
        }
        for (var b = 0; b < 7; b++) {
            var ang0 = b / 7 * Math.PI * 2 + rnd() * 0.5;
            grow(A.x + Math.cos(ang0) * A.r * 0.6, A.z + Math.sin(ang0) * A.r * 0.6, ang0, 12 + Math.floor(rnd() * 10), 0.065, rnd() * 0.15, 0);
        }
        var dark = instMesh(new T.BoxGeometry(1, 0.02, 1), new T.MeshBasicMaterial({ color: setColor('#1a1310'), transparent: true, opacity: 0.95 }), segs.length, pl.fxg);
        var hot = instMesh(new T.BoxGeometry(1, 0.02, 1), glowMatOf(a.col, 1), segs.length, pl.fxg);
        var glow = groundLayer(pl, 'glow', '#ffffff', 0, true, 0.045);
        glow.uCol.value = a.col;
        glow.uC.value.set(A.x, -A.z);
        return function (t, k) {
            segs.forEach(function (s, i) {
                var u = ease(t, a.t + s.t, a.t + s.t + 0.12) * k, on = u > 0.01 ? 1 : 0;
                var len = s.L * u;
                instSet(dark, i, s.x, 0.016, s.z, len * 1.08, on, s.w * 1.7 * on, 0, -s.ang, 0);
                instSet(hot, i, s.x, 0.022, s.z, len, on, s.w * (0.3 + 0.1 * Math.sin(t * 6 + i)) * on, 0, -s.ang, 0);
            });
            dark.instanceMatrix.needsUpdate = hot.instanceMatrix.needsUpdate = true;
            glow.uR.value = 2.4;
            glow.uOp.value = (0.25 + 0.1 * Math.sin(t * 3)) * k;
        };
    };
    // A tide of small glowing cards pours over the plate from its left edge (a flood of content, of copies).
    ACT.flood = function (pl, a) {
        var W = plateW(pl), N = 320, rnd = seeded(5521 + pl.n * 13), cards = [], k;
        for (k = 0; k < N; k++) {
            var tx = -W / 2 + 0.2 + rnd() * (W - 0.4), tz = -PLATE_D / 2 + 0.2 + rnd() * (PLATE_D - 0.4);
            cards.push({ x: tx, z: tz, d: (tx + W / 2) / W * 1.5 + rnd() * 0.5, ry: rnd() * Math.PI, y: 0.02 + rnd() * 0.05,
                         sh: rnd(), bob: rnd() * 6 });
        }
        var mat = new T.MeshStandardMaterial({ roughness: 0.6, emissive: a.col.clone().multiplyScalar(0.2), map: texCanvas(160, 112, function (g, w, h) {
            g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
            g.fillStyle = '#93a0b4'; g.fillRect(10, 10, w - 20, 56);                       // the picture of a post
            g.fillStyle = '#ffffff'; g.beginPath(); g.moveTo(w / 2 - 9, 26); g.lineTo(w / 2 + 12, 38); g.lineTo(w / 2 - 9, 50); g.fill();
            g.fillStyle = '#5b6678'; g.fillRect(10, 76, w - 50, 9); g.fillRect(10, 93, w - 84, 9);    // its two lines of text
        }) });
        var im = instMesh(new T.BoxGeometry(0.3, 0.018, 0.21), mat, N, pl.fxg);
        var tmp = new T.Color(), base = a.col.clone(), pale = setColor('#ffffff');
        cards.forEach(function (c, i) { im.setColorAt(i, tmp.copy(base).lerp(pale, c.sh * 0.6)); });
        im.instanceColor.needsUpdate = true;
        var tide = groundLayer(pl, 'tide', '#ffffff', 0, false, 0.012);
        tide.uCol.value = a.col.clone().multiplyScalar(0.7);
        return function (t, k) {
            cards.forEach(function (c, i) {
                var u = ease(t, a.t + c.d, a.t + c.d + 0.8), sx = -W / 2 - 1.2;
                var x = lerp(sx, c.x, u), y = c.y + Math.sin(u * Math.PI) * 0.9 + 0.012 * Math.sin(t * 2 + c.bob);
                var s = (u > 0 ? 1 : 0) * k;
                instSet(im, i, x, y, c.z, s, s, s, 0.25 * Math.sin(u * Math.PI * 2), c.ry + (1 - u) * 3, 0);
            });
            im.instanceMatrix.needsUpdate = true;
            tide.uR.value = -W / 2 + (t - a.t) * W / 1.9;
            tide.uOp.value = 0.32 * k;
        };
    };
    // Streams of light run along the walk into the thing (data, money, power flowing in).
    ACT.flow = function (pl, a) {
        var W = plateW(pl), A = anchorOf(a), N = 72, from = A.x > 0 ? -W / 2 : W / 2, rnd = seeded(97 + pl.n), ps = [];
        for (var k = 0; k < N; k++) ps.push({ ph: k / N + rnd() * 0.01, lane: (k % 3 - 1) * 0.28, s: 0.7 + rnd() * 0.6 });
        var im = instMesh(new T.SphereGeometry(0.055, 8, 6), glowMatOf(a.col, 1), N, pl.fxg);
        var sink = groundLayer(pl, 'glow', '#ffffff', 0, true, 0.04);
        sink.uCol.value = a.col;
        sink.uC.value.set(A.x, -A.z);
        return function (t, k) {
            ps.forEach(function (p, i) {
                var u = ((t - a.t) * 0.32 + p.ph) % 1, x = lerp(from, A.x, u), z = windZ(pl, x) + p.lane;
                // the last stretch bends off the walk to the thing and up into it
                var v = clamp((u - 0.82) / 0.18, 0, 1);
                z = lerp(z, A.z, v * v);
                var y = 0.09 + v * v * A.h * 0.5;
                var s = p.s * k * (t >= a.t + p.ph * 0.6 ? 1 : 0) * (1 - v * v * 0.6);
                instSet(im, i, x, y, z, s, s, s);
            });
            im.instanceMatrix.needsUpdate = true;
            sink.uR.value = 1.4;
            sink.uOp.value = (0.35 + 0.2 * Math.sin(t * 5)) * k;
        };
    };
    // Gold coins (or the story's colour) rain down onto the place around the thing and stay.
    ACT.shower = function (pl, a) {
        var A = anchorOf(a), N = 110, rnd = seeded(7331 + pl.n), cs = [];
        for (var k = 0; k < N; k++) {
            var ang = rnd() * Math.PI * 2, rad = A.r + 0.2 + Math.sqrt(rnd()) * 2.3;
            cs.push({ x: clamp(A.x + Math.cos(ang) * rad, -plateW(pl) / 2 + 0.2, plateW(pl) / 2 - 0.2), z: clamp(A.z + Math.sin(ang) * rad * 0.7, -PLATE_D / 2 + 0.2, PLATE_D / 2 - 0.2),
                      d: rnd() * 2.4, spin: (rnd() - 0.5) * 14, rest: 0.022 + Math.floor(rnd() * 3) * 0.04, tilt: rnd() * 0.4 });
        }
        var gold = a.col.getHex() === setColor(WFX_DEF.shower).getHex();
        var mat = new T.MeshStandardMaterial({ color: a.col, metalness: gold ? 0.85 : 0.2, roughness: 0.3,
                                               emissive: a.col.clone().multiplyScalar(0.12) });
        if (gold) { try { var env = studioEnv(); if (env) { mat.envMap = env; mat.envMapIntensity = 1.1; } } catch (e) { } }
        var im = instMesh(new T.CylinderGeometry(0.11, 0.11, 0.035, 18), mat, N, pl.fxg);
        im.castShadow = true;
        return function (t, k) {
            cs.forEach(function (c, i) {
                var u = clamp((t - a.t - c.d) / 0.75, 0, 1), y = lerp(6.5, c.rest, u * u);
                var spin = (1 - u) * c.spin, s = (t >= a.t + c.d ? 1 : 0) * (k > 0.01 ? 1 : 0);
                instSet(im, i, c.x, y, c.z, s, s, s, spin + (u >= 1 ? c.tilt * 0.2 : 0), spin * 0.5, u >= 1 ? 0 : spin * 0.7);
            });
            im.instanceMatrix.needsUpdate = true;
        };
    };
    // A barrier rises out of the plate in front of the thing: low, so the thing still shows over it.
    ACT.wall = function (pl, a) {
        var A = anchorOf(a), w = Math.max(1.6, A.r * 2 + 0.9), h = Math.max(0.55, Math.min(0.95, A.h * 0.45));
        var stripe = texCanvas(256, 32, function (g, W, H) {
            g.fillStyle = '#f2c230'; g.fillRect(0, 0, W, H);
            g.fillStyle = '#16181c';
            for (var x = -H; x < W + H; x += 36) { g.beginPath(); g.moveTo(x, H); g.lineTo(x + 18, H); g.lineTo(x + 18 + H, 0); g.lineTo(x + H, 0); g.fill(); }
        });
        stripe.wrapS = T.RepeatWrapping;
        stripe.repeat.set(w / 1.2, 1);
        var g = new T.Group();
        var panel = new T.Mesh(new T.BoxGeometry(w, h, 0.12), new T.MeshStandardMaterial({ color: setColor('#2b2f36'), roughness: 0.7 }));
        panel.position.y = h / 2;
        panel.castShadow = true;
        g.add(panel);
        var band = new T.Mesh(new T.BoxGeometry(w + 0.02, 0.13, 0.14), new T.MeshStandardMaterial({ map: stripe, roughness: 0.6 }));
        band.position.y = h - 0.02;
        g.add(band);
        var redline = new T.Mesh(new T.BoxGeometry(w * 0.92, 0.035, 0.01), glowMatOf(setColor('#ff4d4d'), 0.9));
        redline.position.set(0, h * 0.42, 0.065);
        g.add(redline);
        [-w / 2, w / 2].forEach(function (x) {
            var post = new T.Mesh(new T.BoxGeometry(0.14, h + 0.12, 0.18), new T.MeshStandardMaterial({ color: setColor('#4a4f58'), roughness: 0.5, metalness: 0.4 }));
            post.position.set(x, (h + 0.12) / 2, 0);
            post.castShadow = true;
            g.add(post);
        });
        g.position.set(A.x, 0, Math.min(PLATE_D / 2 - 0.2, A.z + A.r + 0.35));
        pl.fxg.add(g);
        return function (t, k) {
            var u = arrive(t, a.t, a.t + 0.8) * k;
            g.visible = u > 0.003;
            g.scale.set(1, Math.max(0.001, u), 1);
            redline.material.opacity = 0.6 + 0.35 * Math.sin(t * 4);
        };
    };
    // The thing lifts off on a trail of smoke and stays up (out of the frame).
    ACT.launch = function (pl, a) {
        var A = anchorOf(a), N = 90, rnd = seeded(2201 + pl.n), puffs = [];
        for (var k = 0; k < N; k++) puffs.push({ d: k / N * 3.2, ox: (rnd() - 0.5) * 0.3, oz: (rnd() - 0.5) * 0.3, s: 0.55 + rnd() * 0.6 });
        var smoke = instMesh(new T.IcosahedronGeometry(0.3, 1), new T.MeshStandardMaterial({ color: setColor('#e8e4dc'), roughness: 1,
                                                                                            transparent: true, opacity: 0.92 }), N, pl.fxg);
        var flame = new T.Mesh(new T.ConeGeometry(0.16, 0.7, 14), glowMatOf(setColor('#ffb347'), 0.95));
        flame.rotation.x = Math.PI;
        pl.fxg.add(flame);
        var HOLD = 0.7;                                  // it rumbles on the ground first
        function rise(dt) { return dt <= 0 ? 0 : 0.5 * dt * dt + 0.25 * dt; }
        a.lift = function (t) { return actK(a, t) > 0 ? rise(t - a.t - HOLD) : 0; };
        a.rumble = function (t) { var dt = t - a.t; return dt > 0 && dt < HOLD + 0.6 ? 0.025 * Math.sin(dt * 70) * (1 - clamp((dt - HOLD) / 0.6, 0, 1)) : 0; };
        return function (t, k) {
            var y = a.lift(t), dt = t - a.t;
            flame.visible = k > 0 && dt > HOLD * 0.6 && y < 14;
            flame.position.set(A.x, y - 0.25, A.z);
            flame.scale.set(1, 0.8 + 0.4 * Math.sin(t * 31), 1);
            puffs.forEach(function (p, i) {
                var born = a.t + HOLD * 0.5 + p.d, age = t - born;
                if (age < 0 || k <= 0) { instSet(smoke, i, 0, -99, 0, 0.001, 0.001, 0.001); return; }
                var py = Math.max(0.15, a.lift(born) - 0.3), spreadOut = 1 + age * 0.9, low = py < 0.5;
                var s = p.s * Math.min(1, age * 3) * (1 + age * 0.55) * Math.max(0, 1 - age / 7);
                instSet(smoke, i, A.x + p.ox * spreadOut * (low ? 5 : 1.5), py + (low ? age * 0.1 : -age * 0.08), A.z + p.oz * spreadOut * (low ? 3 : 1.5), s, s * (low ? 0.6 : 1), s);
            });
            smoke.instanceMatrix.needsUpdate = true;
        };
    };
    // The place dims and one pool of light falls on the thing.
    ACT.spotlight = function (pl, a) {
        var A = anchorOf(a);
        var cone = new T.Mesh(new T.CylinderGeometry(0.25, A.r + 0.55, 7, 32, 1, true),
                              new T.MeshBasicMaterial({ color: setColor('#fff4d8'), transparent: true, opacity: 0, depthWrite: false,
                                                        blending: T.AdditiveBlending, side: T.DoubleSide, toneMapped: false }));
        cone.position.set(A.x, 3.5, A.z);
        pl.fxg.add(cone);
        var pool = groundLayer(pl, 'glow', '#fff1cf', 0, true, 0.045);
        pool.uC.value.set(A.x, -A.z);
        pool.uR.value = A.r + 0.9;
        a.dim = 0.62;
        return function (t, k) {
            cone.material.opacity = 0.1 * k;
            pool.uOp.value = 0.8 * k;
            if (WFX.spot && k > 0) {
                var wp = pl.fxg.localToWorld(new T.Vector3(A.x, 0.4, A.z)), top = pl.fxg.localToWorld(new T.Vector3(A.x, 7, A.z + 0.6));
                WFX.spot.position.copy(top);
                WFX.spot.target.position.copy(wp);
                WFX.spot.target.updateMatrixWorld();
            }
        };
    };
    // Dark clouds over the back of the place, rain and lightning; the sky and the light go grey.
    ACT.storm = function (pl, a) {
        var W = plateW(pl), rnd = seeded(661 + pl.n), clouds = new T.Group(), puffMat = new T.MeshStandardMaterial({
            color: setColor('#4b515c'), roughness: 1, transparent: true, opacity: 0, flatShading: true });
        for (var c = 0; c < 9; c++) {
            var cg = new T.Group(), cx = -W / 2 + (c + 0.5) * W / 9;
            for (var p = 0; p < 5; p++) {
                var r = 0.55 + rnd() * 0.55, m = new T.Mesh(new T.IcosahedronGeometry(r, 1), puffMat);
                m.position.set((rnd() - 0.5) * 1.4, (rnd() - 0.5) * 0.4, (rnd() - 0.5) * 0.7);
                m.scale.y = 0.62;
                cg.add(m);
            }
            cg.position.set(cx, 3.0 + rnd() * 0.7, -PLATE_D / 2 + 0.5 + rnd() * 0.9);
            cg.userData.v = 0.08 + rnd() * 0.1;
            cg.userData.x0 = cx;
            clouds.add(cg);
        }
        pl.fxg.add(clouds);
        var shade = groundLayer(pl, 'clouds', '#141821', 0, false, 0.05);
        var NR = 260, rain = [];
        for (var i = 0; i < NR; i++) rain.push({ x: -W / 2 + rnd() * W, z: -PLATE_D / 2 + rnd() * PLATE_D, ph: rnd() });
        var drops = instMesh(new T.BoxGeometry(0.02, 0.42, 0.02), new T.MeshBasicMaterial({ color: setColor('#6f7b8c'), transparent: true,
                                                                                          opacity: 0.55, depthWrite: false }), NR, pl.fxg);
        var bolt = new T.Group(), boltMat = glowMatOf(setColor('#e8f0ff'), 1), bx = 0, by = 4.4;
        for (var s = 0; s < 9; s++) {
            var nx = bx + (rnd() - 0.5) * 0.7, ny = by - 0.5;
            var seg = new T.Mesh(new T.BoxGeometry(0.05, Math.hypot(nx - bx, 0.5), 0.05), boltMat);
            seg.position.set((bx + nx) / 2, (by + ny) / 2, 0);
            seg.rotation.z = Math.atan2(nx - bx, 0.5);
            bolt.add(seg);
            bx = nx; by = ny;
        }
        pl.fxg.add(bolt);
        // Flashes at fixed times after it starts (the same frame for every worker).
        var flashes = [], ft = a.t + 1.4;
        while (ft < a.t + 400) { flashes.push({ t: ft, x: -W / 2 + 1 + rnd() * (W - 2) }); ft += 2.2 + rnd() * 2.6; }
        a.flash = function (t) {
            for (var j = 0; j < flashes.length && flashes[j].t <= t; j++) {
                var dt = t - flashes[j].t;
                if (dt < 0.28) return { k: (dt < 0.07 ? 1 : dt < 0.13 ? 0.35 : dt < 0.18 ? 0.9 : 1 - (dt - 0.18) / 0.1), x: flashes[j].x };
            }
            return null;
        };
        a.grey = 0.8;
        return function (t, k) {
            puffMat.opacity = 0.96 * k;
            shade.uTime.value = t * 2.2;
            shade.uOp.value = 0.62 * k;
            clouds.visible = k > 0.01;
            clouds.children.forEach(function (cg) {
                cg.position.x = cg.userData.x0 + Math.sin((t - a.t) * cg.userData.v) * 0.9;
                cg.scale.setScalar(0.6 + 0.4 * k);
            });
            rain.forEach(function (r, j) {
                var y = 4.0 - (((t - a.t) * 7 + r.ph * 4) % 4);
                var s = k > 0.15 ? 1 : 0;
                instSet(drops, j, r.x + (4 - y) * 0.06, y, r.z, s, s, s, 0, 0, 0.06);
            });
            drops.instanceMatrix.needsUpdate = true;
            var f = k > 0.3 ? a.flash(t) : null;
            bolt.visible = !!(f && f.k > 0.5);
            if (f) bolt.position.set(f.x, 0, -PLATE_D / 2 + 0.6);
            a.flashK = f ? f.k * k : 0;
        };
    };
    // The light warms and a sun comes up behind the place.
    ACT.dawn = function (pl, a) {
        var sun = new T.Mesh(new T.CircleGeometry(1.1, 48), new T.MeshBasicMaterial({ color: setColor('#ffd98a'), toneMapped: false, transparent: true }));
        var halo = new T.Mesh(new T.CircleGeometry(3.2, 48), new T.MeshBasicMaterial({
            map: texCanvas(128, 128, function (g, W, H) {
                var gr = g.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, W / 2);
                gr.addColorStop(0, 'rgba(255,214,150,0.9)'); gr.addColorStop(0.35, 'rgba(255,170,110,0.35)'); gr.addColorStop(1, 'rgba(255,150,100,0)');
                g.fillStyle = gr; g.fillRect(0, 0, W, H);
            }), transparent: true, depthWrite: false, toneMapped: false, blending: T.AdditiveBlending }));
        var A = anchorOf(a), z = -PLATE_D / 2 + 0.12;
        sun.position.set(A.x * 0.5, 0, z);
        halo.position.set(A.x * 0.5, 0, z + 0.01);
        halo.scale.setScalar(1.6);
        var wash = groundLayer(pl, 'glow', '#ffb26b', 0, true, 0.045);
        wash.uC.value.set(A.x * 0.5, PLATE_D / 2);
        wash.uR.value = PLATE_D * 1.4;
        pl.fxg.add(halo);
        pl.fxg.add(sun);
        var rays = new T.Group();
        for (var r = 0; r < 10; r++) {
            var ray = new T.Mesh(new T.PlaneGeometry(0.35, 9), glowMatOf(setColor('#ffd9a0'), 0.07));
            ray.geometry.translate(0, 4.5, 0);
            ray.rotation.z = (r / 10 - 0.5) * 2.4;
            rays.add(ray);
        }
        rays.position.copy(sun.position);
        rays.position.z += 0.05;
        pl.fxg.add(rays);
        a.warm = 1;
        return function (t, k) {
            var u = ease(t, a.t, a.t + 3.5);
            var y = lerp(0.2, BACK_H * 0.62, u);
            wash.uOp.value = 0.3 * k;
            sun.position.y = halo.position.y = rays.position.y = y;
            sun.visible = halo.visible = rays.visible = k > 0.01;
            sun.material.opacity = k;
            halo.material.opacity = k;
            rays.rotation.z = (t - a.t) * 0.05;
            rays.children.forEach(function (ry) { ry.material.opacity = 0.09 * k; });
        };
    };
    // The plate shakes and its things wobble; dust kicks up around the thing.
    ACT.quake = function (pl, a) {
        var A = anchorOf(a), N = 26, rnd = seeded(91 + pl.n), ds = [];
        for (var k = 0; k < N; k++) { var an = rnd() * Math.PI * 2; ds.push({ c: Math.cos(an), s: Math.sin(an), v: 0.6 + rnd() * 1.2, r: 0.12 + rnd() * 0.14 }); }
        var dust = instMesh(new T.IcosahedronGeometry(1, 1), new T.MeshStandardMaterial({ color: setColor('#d8cdb6'), roughness: 1,
                                                                                        transparent: true, opacity: 0.85 }), N, pl.fxg);
        a.shake = function (t) {
            var dt = t - a.t;
            if (dt < 0 || dt > WFX_QUICK.quake) return 0;
            return Math.sin(dt / WFX_QUICK.quake * Math.PI) * Math.exp(-dt * 1.2);
        };
        return function (t, k) {
            var dt = t - a.t;
            ds.forEach(function (p, i) {
                var u = clamp(dt / 1.4, 0, 1), s = k > 0 && dt > 0 ? p.r * (1 + u * 1.5) * (1 - u) : 0;
                instSet(dust, i, A.x + p.c * (A.r + u * p.v), 0.1 + u * 0.4, A.z + p.s * (A.r * 0.8 + u * p.v * 0.7), s, s * 0.7, s);
            });
            dust.instanceMatrix.needsUpdate = true;
        };
    };

    // A toy car for the city's street, about 0.4 long, standing on y = 0, its nose toward +x. One geometry
    // with a colour on every corner (white = the car's own paint, dark = glass and tyres).
    function toyCarGeo() {
        var pos = [], nor = [], col = [], idx = [];
        function add(geo, x, y, z, shade) {
            geo.translate(x, y, z);
            var p = geo.attributes.position, n = geo.attributes.normal, base = pos.length / 3, i;
            for (i = 0; i < p.count; i++) { pos.push(p.getX(i), p.getY(i), p.getZ(i)); nor.push(n.getX(i), n.getY(i), n.getZ(i)); col.push(shade, shade, shade); }
            var ix = geo.index;
            for (i = 0; i < ix.count; i++) idx.push(base + ix.getX(i));
        }
        add(new T.BoxGeometry(0.40, 0.075, 0.18), 0, 0.085, 0, 1);                 // the body
        add(new T.BoxGeometry(0.07, 0.03, 0.17), 0.185, 0.07, 0, 1);               // the nose, lower
        add(new T.BoxGeometry(0.20, 0.06, 0.155), -0.025, 0.15, 0, 0.16);          // the glass cabin
        add(new T.BoxGeometry(0.17, 0.014, 0.15), -0.03, 0.186, 0, 1);             // the roof
        [[0.125, 0.092], [0.125, -0.092], [-0.125, 0.092], [-0.125, -0.092]].forEach(function (w) {
            var wheel = new T.CylinderGeometry(0.042, 0.042, 0.03, 14);
            wheel.rotateX(Math.PI / 2);
            add(wheel, w[0], 0.042, w[1], 0.07);
        });
        var out = new T.BufferGeometry();
        out.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
        out.setAttribute('normal', new T.Float32BufferAttribute(nor, 3));
        out.setAttribute('color', new T.Float32BufferAttribute(col, 3));
        out.setIndex(idx);
        return out;
    }
    // ---- Life: what each set does all the time.
    var LIFE = {};
    LIFE.lab = function (pl) {
        // Data pulses run along the two yellow safety lines, and LEDs blink on the rack wall behind.
        var W = plateW(pl), N = 16, rnd = seeded(1201 + pl.n), leds = [];
        var pulses = instMesh(new T.BoxGeometry(0.34, 0.02, 0.06), glowMatOf(setColor('#59c3ff'), 0.9), N, pl.fxg);
        for (var x = -W / 2 + 0.25; x < W / 2 - 0.2; x += 0.22)
            for (var y = 0.5; y < BACK_H - 0.7; y += 0.42) if (rnd() < 0.3) leds.push({ x: x, y: y, ph: rnd() * 10, f: 0.4 + rnd() * 1.6, c: rnd() < 0.8 ? 0 : 1 });
        var ledM = instMesh(new T.PlaneGeometry(0.045, 0.045), new T.MeshBasicMaterial({ toneMapped: false }), leds.length, pl.fxg);
        leds.forEach(function (l, i) { instSet(ledM, i, l.x, l.y, -PLATE_D / 2 + 0.015, 1, 1, 1); });
        ledM.instanceMatrix.needsUpdate = true;
        var on = [setColor('#5ff08a'), setColor('#5ab8ff')], off = setColor('#1b2128'), tmp = new T.Color();
        return function (t) {
            for (var i = 0; i < N; i++) {
                var lane = i % 2, dir = lane ? -1 : 1, u = ((t * 0.18 + i / N) % 1);
                instSet(pulses, i, dir * (-W / 2 + u * W), 0.02, lane ? PLATE_D / 2 - 0.34 : -PLATE_D / 2 + 0.34, 1, 1, 1);
            }
            pulses.instanceMatrix.needsUpdate = true;
            leds.forEach(function (l, i) {
                var b = Math.sin(t * l.f * 3 + l.ph) > 0.2 ? 1 : 0.15;
                ledM.setColorAt(i, tmp.copy(off).lerp(on[l.c], b));
            });
            ledM.instanceColor.needsUpdate = true;
        };
    };
    LIFE.city = function (pl) {
        // Small cars drive along a street in front of the model buildings, both ways.
        var W = plateW(pl), N = 10, rnd = seeded(3301 + pl.n), cars = [], cols = ['#e5484d', '#4c8dff', '#f5b83d', '#2b2f36', '#f3efe7', '#3cc878'];
        // (cars, not blocks: user, 2026-12-21, "the boxes in the back are just squares -- should they be cars??".
        // One small car shape: a low body, a darker glass cabin set back on it, a roof and four dark wheels. The
        // body takes each car's colour; the glass and the wheels stay dark.)
        var g = instMesh(toyCarGeo(), new T.MeshStandardMaterial({ roughness: 0.45, vertexColors: true }), N, pl.fxg);
        for (var i = 0; i < N; i++) {
            cars.push({ lane: i % 2, ph: rnd(), v: 0.05 + rnd() * 0.04 });
            g.setColorAt(i, setColor(cols[i % cols.length]));
        }
        g.instanceColor.needsUpdate = true;
        g.castShadow = true;
        var road = new T.Mesh(new T.BoxGeometry(W - 0.3, 0.01, 0.5), new T.MeshStandardMaterial({ color: setColor('#bdb6a8'), roughness: 0.95 }));
        road.position.set(0, 0.006, -2.05);
        road.receiveShadow = true;
        pl.fxg.add(road);
        return function (t) {
            cars.forEach(function (c, i) {
                var u = (t * c.v + c.ph) % 1, x = c.lane ? W / 2 - 0.4 - u * (W - 0.8) : -W / 2 + 0.4 + u * (W - 0.8);
                var fade = Math.min(1, u * 12, (1 - u) * 12);
                instSet(g, i, x, 0, -2.05 + (c.lane ? -0.11 : 0.11), fade, fade, fade, 0, c.lane ? Math.PI : 0, 0);      // (the far lane drives the other way)
            });
            g.instanceMatrix.needsUpdate = true;
        };
    };
    LIFE.site = function (pl) {
        // A tower crane at the back corner slews slowly, its hook swinging.
        var W = plateW(pl), crane = new T.Group(), yellow = new T.MeshStandardMaterial({ color: setColor('#e8b931'), roughness: 0.6, metalness: 0.2 });
        var mast = new T.Mesh(new T.BoxGeometry(0.16, 3.6, 0.16), yellow);
        mast.position.y = 1.8;
        mast.castShadow = true;
        crane.add(mast);
        var head = new T.Group();
        head.position.y = 3.6;
        var jib = new T.Mesh(new T.BoxGeometry(3.0, 0.1, 0.12), yellow);
        jib.position.x = -1.1;
        jib.castShadow = true;
        head.add(jib);
        var counter = new T.Mesh(new T.BoxGeometry(0.4, 0.3, 0.3), new T.MeshStandardMaterial({ color: setColor('#8a8f96'), roughness: 0.8 }));
        counter.position.set(0.45, -0.1, 0);
        head.add(counter);
        var cab = new T.Mesh(new T.BoxGeometry(0.22, 0.2, 0.22), new T.MeshStandardMaterial({ color: setColor('#f3efe7'), roughness: 0.7 }));
        cab.position.set(0, -0.15, 0.12);
        head.add(cab);
        var cable = new T.Group();
        cable.position.x = -2.2;
        var line = new T.Mesh(new T.BoxGeometry(0.012, 1.5, 0.012), new T.MeshBasicMaterial({ color: setColor('#2b2f36') }));
        line.position.y = -0.75;
        cable.add(line);
        var load = new T.Mesh(new T.BoxGeometry(0.4, 0.14, 0.22), new T.MeshStandardMaterial({ color: setColor('#c96b3d'), roughness: 0.7 }));
        load.position.y = -1.55;
        load.castShadow = true;
        cable.add(load);
        head.add(cable);
        crane.add(head);
        crane.position.set(W / 2 - 0.7, 0, -PLATE_D / 2 + 0.55);
        pl.fxg.add(crane);
        return function (t) {
            head.rotation.y = 0.5 * Math.sin(t * 0.12) + 0.25;
            cable.rotation.z = 0.05 * Math.sin(t * 1.1);
            cable.rotation.x = 0.04 * Math.sin(t * 0.9 + 1);
        };
    };
    LIFE.map = function (pl) {
        var U = groundLayer(pl, 'clouds', '#24331c', 0, false, 0.02);
        return function (t) { U.uTime.value = t; U.uOp.value = 0.22; };
    };
    function lightLife(op) {
        return function (pl) {
            var U = groundLayer(pl, 'light', '#fff4dc', 0, true, 0.02);
            return function (t) { U.uTime.value = t; U.uOp.value = op; };
        };
    }
    LIFE.desk = lightLife(0.13);
    LIFE.notebook = lightLife(0.08);
    LIFE.studio = lightLife(0.08);
    LIFE.night = function (pl) {
        // A shooting star now and then across the sky behind the place.
        var star = new T.Mesh(new T.PlaneGeometry(2.4, 0.05), new T.MeshBasicMaterial({
            map: texCanvas(128, 4, function (g, W, H) {
                var gr = g.createLinearGradient(0, 0, W, 0);
                gr.addColorStop(0, 'rgba(255,255,255,0)'); gr.addColorStop(1, 'rgba(235,242,255,1)');
                g.fillStyle = gr; g.fillRect(0, 0, W, H);
            }), transparent: true, depthWrite: false, toneMapped: false, blending: T.AdditiveBlending }));
        star.renderOrder = -1;
        pl.fxg.add(star);
        var W = plateW(pl);
        return function (t) {
            var P = 6.5, cyc = Math.floor(t / P), u = (t - cyc * P) / 1.1, r = seeded(cyc * 7 + pl.n)();
            star.visible = u < 1;
            if (!star.visible) return;
            star.position.set(-W / 2 + r * W + u * 3.5, 5.6 + r * 1.5 - u * 1.4, -PLATE_D / 2 - 1.5);
            star.rotation.z = -0.38;
            star.material.opacity = Math.sin(u * Math.PI);
        };
    };
    function dustLife(pl) {
        // Specks in the air, lit, drifting slowly (most seen on the dark sets).
        var W = plateW(pl), N = 70, rnd = seeded(5 + pl.n * 3), ps = [], dark = pl.setting === 'lab' || pl.setting === 'night';
        for (var i = 0; i < N; i++) ps.push({ x: -W / 2 + rnd() * W, y: 0.3 + rnd() * 3.6, z: -PLATE_D / 2 + rnd() * PLATE_D, a: rnd() * 6, s: 0.6 + rnd() * 0.8 });
        var im = instMesh(new T.SphereGeometry(0.018, 6, 4), glowMatOf(setColor(dark ? '#9fc4ff' : '#fff6e0'), dark ? 0.55 : 0.35), N, pl.fxg);
        return function (t) {
            ps.forEach(function (p, i) {
                instSet(im, i, p.x + 0.35 * Math.sin(t * 0.13 + p.a), p.y + 0.25 * Math.sin(t * 0.09 + p.a * 2), p.z + 0.3 * Math.cos(t * 0.11 + p.a),
                        p.s, p.s, p.s);
            });
            im.instanceMatrix.needsUpdate = true;
        };
    }

    // Built once the places are laid out (layoutPlaces): each place's group, its life and its actions.
    function buildWorldActs() {
        if (LOOK !== 'model-world' || !pack) return;
        var sp = stage.spot, anySpot = false;
        PLACES.forEach(function (pl) {
            pl.fxg = new T.Group();
            pl.fxg.position.copy(pl.pos);
            pl.fxg.scale.set(sp.s, sp.s, sp.s);
            pl.fxg.visible = false;
            pl.fxg.userData.placeSet = true;
            pack.scene.add(pl.fxg);
            pl.life = [];
            try {
                if (LIFE[pl.setting]) pl.life.push(LIFE[pl.setting](pl));
                pl.life.push(dustLife(pl));
            } catch (e) { window.__err = window.__err || ('world life: ' + e.message); }
            pl.acts = [];
            pl.end = placeEnd(pl);
            pl.ds.forEach(function (d) {
                (d.sc.world || []).forEach(function (w) {
                    if (!ACT[w.fx] || !isFinite(+w.t)) return;
                    var a = { fx: w.fx, t: +w.t, end: w.until != null && isFinite(+w.until) ? +w.until : null,
                              it: actThing(pl, d, w.on), d: d, pl: pl, col: wfxCol(w.color, w.fx) };
                    if ((a.fx === 'launch' || a.fx === 'spotlight' || a.fx === 'wall') && !a.it) return;
                    // Nothing flows into words (user, 2026-12-21, of light dots running into a signpost: "the
                    // animation of this 3D scene doesn't make sense with dots going into a sign"): a flow aimed at a
                    // sign, a whiteboard or an arrow goes to a real thing of the same beat, or is not played.
                    if (a.fx === 'flow' && a.it && WORDS_ONLY[a.it.o.kind]) {
                        var real = d.items.filter(function (x) { return x !== a.it && !WORDS_ONLY[x.o.kind] && x.o.kind !== 'plate'; })[0];
                        if (!real) return;
                        a.it = real;
                    }
                    // (on a thing: not before the thing has come up)
                    if (a.it) { a.t = Math.max(a.t, popTime(a.it) + 0.35); if (a.end != null) a.end = Math.max(a.end, a.t + 0.6); }
                    try { a.update = ACT[a.fx](pl, a); } catch (e) { window.__err = window.__err || ('world ' + a.fx + ': ' + e.message); return; }
                    if (a.fx === 'spotlight') anySpot = true;
                    pl.acts.push(a);
                });
            });
        });
        // One spot light for the whole world, made now so no shader is rebuilt when it turns on.
        if (anySpot) {
            WFX.spot = new T.SpotLight(0xfff1d6, 0, 30, 0.32, 0.55, 1.2);
            WFX.spot.castShadow = false;
            WFX.spot.userData.placeSet = true;
            pack.scene.add(WFX.spot);
            pack.scene.add(WFX.spot.target);
        }
        pack.scene.traverse(function (o) { if (o.isHemisphereLight && !WFX.hemi) WFX.hemi = o; });
        if (pack.key) { WFX.keyBase = pack.key.intensity; WFX.keyCol = pack.key.color.clone(); }
        if (WFX.hemi) { WFX.hemiBase = WFX.hemi.intensity; WFX.hemiCol = WFX.hemi.color.clone(); }
        WFX.expo = pack.renderer.toneMappingExposure || 1;
        WFX.ready = true;
    }
    var STORM_SKY = null, DAWN_SKY = null, NIGHT_DIM = null, WARM_KEY = null;
    // Each frame, after the things are posed (animateDioramas): the places' life and actions, and what the
    // actions of the place on screen do to the sky, the light and the things.
    function animateWorld(t, cur) {
        if (!WFX.ready) return;
        if (!STORM_SKY) { STORM_SKY = setColor('#39404c'); DAWN_SKY = setColor('#f4b987'); NIGHT_DIM = setColor('#0b0d12'); WARM_KEY = setColor('#ffb978'); }
        var grey = 0, warm = 0, dim = 0, flash = 0, spotK = 0;
        PLACES.forEach(function (pl) {
            var vis = !!(pl.set ? pl.set.visible : pl.ds.some(function (d) { return d.root.visible; }));
            pl.fxg.visible = vis;
            // (a set's own pieces stand where its place stands: a quake moves them, then puts them back)
            if (pl.set) pl.set.position.copy(pl.pos);
            pl.fxg.position.copy(pl.pos);
            if (!vis) return;
            pl.life.forEach(function (f) { f(t); });
            var pres = pl.presence || 0, shakeK = 0;
            pl.acts.forEach(function (a) {
                var k = t < pl.end + 1.5 ? actK(a, t) : 0;
                // a lasting action holds to the end of its place, then fades with it
                a.update(t, k);
                if (k <= 0) return;
                if (a.grey) grey = Math.max(grey, a.grey * k * pres);
                if (a.warm) warm = Math.max(warm, k * pres);
                if (a.dim) { dim = Math.max(dim, a.dim * k * pres); spotK = Math.max(spotK, k * pres); }
                if (a.flashK) flash = Math.max(flash, a.flashK * pres);
                if (a.shake) shakeK = Math.max(shakeK, a.shake(t));
                if (a.lift && a.it) {
                    var it = liveItem(a.it, t);
                    if (it && it.holder.visible) {
                        var y = a.lift(t), hs = Math.max(0.05, it.holder.scale.x);
                        it.inner.position.y += y / hs;                       // (the thing's own units)
                        it.inner.position.x += a.rumble(t) / hs;
                        if (y > 12) it.holder.visible = false;               // gone up out of the frame
                    }
                }
            });
            if (shakeK > 0) {
                var sx = 0.07 * shakeK * Math.sin(t * 53), sz = 0.05 * shakeK * Math.sin(t * 41 + 1.3), s = stage.spot.s;
                if (pl.set) pl.set.position.set(pl.pos.x + sx * s, pl.pos.y, pl.pos.z + sz * s);
                pl.fxg.position.set(pl.pos.x + sx * s, pl.pos.y, pl.pos.z + sz * s);
                pl.ds.forEach(function (d) {
                    if (!d.root.visible) return;
                    d.items.forEach(function (it, i) {
                        if (!it.holder.visible) return;
                        it.inner.position.x += sx * 1.2;
                        it.inner.position.z += sz;
                        it.inner.rotation.z += 0.06 * shakeK * Math.sin(t * 29 + i * 1.7);
                        it.inner.rotation.x += 0.03 * shakeK * Math.sin(t * 23 + i);
                    });
                });
            }
        });
        // The sky and the light of the place on screen.
        if (pack.scene.background && pack.scene.background.isColor && (grey || warm || dim || flash)) {
            var bg = pack.scene.background.clone();
            if (grey) bg.lerp(STORM_SKY, grey);
            if (warm) bg.lerp(DAWN_SKY, 0.55 * warm);
            if (dim) bg.lerp(NIGHT_DIM, dim);
            if (flash) bg.lerp(setColor('#dfe6f5'), 0.6 * flash);
            pack.scene.background = bg;
        }
        if (pack.key) {
            pack.key.intensity = WFX.keyBase * (1 - 0.5 * grey) * (1 - dim) * (1 + 0.15 * warm) + 4 * flash;
            pack.key.color.copy(WFX.keyCol).lerp(WARM_KEY, 0.45 * warm);
        }
        if (WFX.hemi) {
            WFX.hemi.intensity = WFX.hemiBase * (1 - 0.35 * grey) * (1 - 0.75 * dim) * (1 + 0.1 * warm) + 0.6 * flash;
            WFX.hemi.color.copy(WFX.hemiCol).lerp(STORM_SKY, 0.6 * grey);
        }
        if (pack.key && warm) {
            // a low sun: long warm shadows across the plate
            pack.key.position.y = lerp(pack.key.position.y, pack.key.target.position.y + 3.2, warm);
            pack.key.position.x -= 5 * warm;
        }
        // The image is tone-mapped (ACES): the light alone hardly darkens a white plate, so the exposure goes with it.
        pack.renderer.toneMappingExposure = WFX.expo * (1 - 0.5 * grey) * (1 - 0.85 * dim) * (1 + 0.1 * warm) * (1 + 0.8 * flash);
        if (WFX.spot) WFX.spot.intensity = 26 * spotK;
        window.__wfx = { grey: +grey.toFixed(3), warm: +warm.toFixed(3), dim: +dim.toFixed(3), flash: +flash.toFixed(3),
                         key: pack.key ? +pack.key.intensity.toFixed(3) : null, hemi: WFX.hemi ? +WFX.hemi.intensity.toFixed(3) : null };
    }
    function itemPoint(d, it, y) {
        return d.root.localToWorld(new T.Vector3(it.holder.position.x, y, it.holder.position.z));
    }
    // Frame items whole: the target is the middle of their box, and the
    // distance is far enough that each one, from its feet to the top of its
    // label (a bubble floating over a bot included), side to side, sits
    // inside the frame with a margin. Null when there is nothing to frame.
    var FIT_V = 0.84, FIT_H = 0.9;
    function fitPose(d, items, yaw, el, aspect, rest) {
        var pts = [];
        items.forEach(function (it) {
            var x = rest ? it.p0.x : it.holder.position.x, z = rest ? it.p0.z : it.holder.position.z, r = it.r || 0.5;
            var lo = rest ? it.p0.lift : (it.base || 0), hi = rest ? it.p0.lift + it.h * it.p0.size : it.top;
            [lo, hi + (it.o.label ? 0.6 : 0.15)].forEach(function (y) {
                [[-r, 0], [r, 0], [0, -r], [0, r]].forEach(function (o) {
                    pts.push(d.root.localToWorld(new T.Vector3(x + o[0], y, z + o[1])));
                });
            });
        });
        if (!pts.length || !stage.fov) return null;
        var c = new T.Box3().setFromPoints(pts).getCenter(new T.Vector3());
        var F = new T.Vector3(-Math.sin(yaw) * Math.cos(el), -Math.sin(el), -Math.cos(yaw) * Math.cos(el));
        var R = new T.Vector3().crossVectors(F, new T.Vector3(0, 1, 0)).normalize();
        var U = new T.Vector3().crossVectors(R, F).normalize();
        var tv = Math.tan(stage.fov * Math.PI / 360) * FIT_V, th = Math.tan(stage.fov * Math.PI / 360) * (aspect || stage.aspect) * FIT_H;
        var D = 0;
        pts.forEach(function (q) {
            var v = q.clone().sub(c), f = v.dot(F);
            D = Math.max(D, Math.abs(v.dot(U)) / tv - f, Math.abs(v.dot(R)) / th - f);
        });
        return { target: c, dist: D };
    }
    // How high the camera is for a shot (radians above the ground).
    function shotEl(shot) {
        var mw = LOOK === 'model-world', w = mw ? MW_EL : stage.spot.el;
        var EL = { wide: w, hero: mw ? 0.16 : 0.1, close: w * 0.8, top: mw ? 0.92 : 1.08, track: w * (mw ? 0.85 : 0.7), orbit: w * 0.85 };
        return EL[shot] != null ? EL[shot] : w;
    }
    function keyPose(d, key) {
        var sp = stage.spot, it = key.focus >= 0 ? d.items[key.focus] : null;
        var target = it ? itemPoint(d, it, it.mid) : d.root.position.clone().add(new T.Vector3(0, 0.75 * sp.s, 0));
        var zoom = Math.max(1, +key.zoom || 1);
        var yaw = (+key.orbit || 0) * Math.PI / 180, dist = sp.dist / zoom * (it ? 0.95 : 1);
        // What the shot is about stays whole: the whole scene for "all"; the
        // focused object with anything stacked on it (a bubble over a bot).
        var group = it ? d.items.filter(function (o) {
            return Math.hypot(o.holder.position.x - it.holder.position.x, o.holder.position.z - it.holder.position.z) < Math.max(0.6, it.r);
        }) : d.items;
        // Framed from the shot's own height: a low hero shot sees a tall thing whole (its top was cut off).
        var fit = fitPose(d, group, sp.yaw + yaw, LOOK === 'model-world' ? shotEl(key.shot || 'wide') : sp.el);
        if (LOOK === 'model-world' && fit) {
            // Model world frames the things themselves, not the whole empty stage (user,
            // 2026-12-03: four small objects in a sea of floor): the group with a margin for
            // "all"; a focused thing by its own size (zoom 1.4 is loose, 2.2 tight).
            target = fit.target;
            // (a focused thing fills most of the frame: at 2.9 / zoom it sat small in an empty plate)
            dist = Math.max(sp.dist * 0.16, it ? fit.dist * clamp(2.4 / zoom, 1.15, 1.8) : fit.dist * 1.04 / clamp(zoom, 1, 1.25));
        } else if (fit && (!it || fit.dist > dist)) {
            target = fit.target;
            dist = Math.max(dist, fit.dist);
        }
        return { target: target, dist: dist, yaw: yaw };
    }
    var TRAVEL_S = 1.5, BEAT_S = 1.1;      // a glide to the next place (it is right beside this one); to the next beat in a place
    function sceneCamera(d, t) {
        if (LOOK === 'model-world' && d.place) {
            var m = mwCamera(d, t), first = camRun(d)[0].d;
            if (first.sc.t1 - first.sc.t0 >= 4) {
                // In from a slide: the camera cranes down onto the run's first scene, easing to rest.
                var cr = 1 - ease(t, first.sc.t0, first.sc.t0 + 2.4);
                if (cr > 0) m.eye.add(new T.Vector3(0, 5.5 * cr, 4 * cr));
            }
            return m;
        }
        var r = sceneCameraOwn(d, t);
        var travel = travelOf(d);
        if (d.joinIn && t < d.cutIn + travel) {
            // Hand over from where the scene before left the camera: in Model world a flight from
            // that place to this one, rising over the ground between them.
            var p = sceneCamera(d.joinIn, d.cutIn - 0.001);
            var u = ease(t, d.cutIn, d.cutIn + travel);
            r = { eye: p.eye.clone().lerp(r.eye, u), at: p.at.clone().lerp(r.at, u) };
            if (LOOK === 'model-world' && !d.samePlace) r.eye.y += 0.35 * Math.sin(Math.PI * u);
        } else if (LOOK === 'model-world' && !d.joinIn && d.sc.t1 - d.sc.t0 >= 4) {
            // In from a slide: the camera cranes down onto the scene (a short scene starts on its shot).
            var c = 1 - ease(t, d.sc.t0, d.sc.t0 + 1.9);
            if (c > 0) r = { eye: r.eye.clone().add(new T.Vector3(0, 5.5 * c, 4 * c)), at: r.at };
        }
        return r;
    }
    // ---- Model world: the camera follows the story (user, 2026-12-03: "the camera hops back and
    // forth too much - it should move across a storyline"). A beat has one shot: the things that
    // are new in it, with room for their neighbours, seen from a little behind so what comes
    // next shows ahead. A long beat also stops at the things its camera keys name. No pull back
    // to the whole place between beats: the camera glides on along the line.
    var MW_YAW = -0.2, MW_HALF = { wide: 3.3, close: 2.5, hero: 2.6, top: 3.3, track: 3.1, orbit: 3.1 };
    function beatStops(d) {
        var withKids = function (list) {
            var out = list.slice();
            list.forEach(function (it) {
                ((it.thread && it.thread.kids) || []).forEach(function (kid) {
                    kid.items.forEach(function (x) { if (x.d === d && out.indexOf(x) < 0) out.push(x); });
                });
            });
            return out;
        };
        var ks = d.sc.camera || [];
        var fresh = d.items.filter(function (it) { return !(it.carry && it.carry.d && it.carry.d.place === d.place); });
        // Something new that stands on an older thing: the shot is on that thing.
        fresh = fresh.map(function (it) {
            var base = it.thread && it.thread.onto;
            var b = base ? base.items.filter(function (x) { return x.d === d; })[0] : null;
            return b || it;
        }).filter(function (it, i, a) { return a.indexOf(it) === i; });
        if (!fresh.length) fresh = d.items.filter(function (it) { return it.moves || it.leaveT != null; });
        if (!fresh.length) {
            var last = ks.length ? d.items[ks[ks.length - 1].focus] : null;
            fresh = last ? [last] : d.items.slice();
        }
        // The opening shot is on what opens the beat; a thing that comes in later gets the camera
        // when it comes (a little before its cue), so a long beat moves along its line step by step
        // and never has to rush from one end to the other.
        fresh.sort(function (a, b) { return a.t - b.t; });
        var opening = fresh.filter(function (it) { return it.t <= d.sc.t0 + 2.6; });
        if (!opening.length) opening = fresh.slice(0, 1);
        var stops = [{ t: d.sc.t0, items: opening.slice(), shot: (ks[0] && ks[0].shot) || 'wide' }];
        fresh.forEach(function (it) {
            if (opening.indexOf(it) >= 0) return;
            var last = stops[stops.length - 1], at = it.t - 0.35;
            if (at - last.t < 2.0 || d.sc.t1 - at < 1.0) { if (last.items.indexOf(it) < 0) last.items.push(it); return; }
            stops.push({ t: at, items: [it], shot: 'wide' });
        });
        // The writer's close-ups, where no arrival already moved the camera around then.
        if (d.sc.t1 - d.sc.t0 >= 5) {
            ks.forEach(function (k, i) {
                var it = k.focus >= 0 ? d.items[k.focus] : null;
                if (!i || !it || d.sc.t1 - k.t < 1.2) return;
                if (stops.some(function (st) { return Math.abs(st.t - k.t) < 2.4; })) return;
                stops.push({ t: k.t, items: [it], shot: k.shot || 'wide' });
            });
        }
        stops.sort(function (a, b) { return a.t - b.t; });
        stops.forEach(function (st) { st.items = withKids(st.items); });
        return stops;
    }
    // A shot's pose is fixed: where its things REST and the box the scene plays in, never what this
    // frame's animation happens to show (the camera jumped each time a thing popped in, 2026-12-04).
    function stopPose(d, st) {
        var sp = stage.spot, shot = st.shot || 'wide';
        var sc = SET_CAM[(d.place && d.place.setting) || ''] || CAM_PLAIN;
        if (shot === 'read') {
            // An article page: almost straight on and close, so its lines can be read; it holds still.
            var ry = sp.yaw + MW_YAW * 0.45, rb = d.sc.box, ra = rb && rb.length === 4 ? rb[2] / Math.max(1, rb[3]) : 16 / 9;
            d.root.updateMatrixWorld(true);
            var it0 = st.items[0], pg = it0.made.page, tanv = Math.tan(stage.fov * Math.PI / 360);
            if (st.band && pg) {
                // Its lines being highlighted: the page as wide as the frame (the text large), the
                // lines in the middle. Where the page RESTS, not where this frame's entrance has it.
                var at = function (fx, fy) {
                    var yl = (0.5 - fy) * pg.H, k = it0.p0.size;
                    return d.root.localToWorld(new T.Vector3(it0.p0.x + (fx - 0.5) * pg.W * k,
                                                             it0.p0.lift + (pg.y + yl * Math.cos(pg.lean)) * k,
                                                             it0.p0.z - yl * Math.sin(pg.lean) * k));
                };
                var wide = at(0, 0.5).distanceTo(at(1, 0.5)), tall = at(0.5, st.band[0]).distanceTo(at(0.5, st.band[1]));
                var whole = at(0.5, 0).distanceTo(at(0.5, 1));
                var need = Math.max(wide / 2 / (tanv * ra * READ_WIDE), (tall / 2 + 0.05 * whole) / (tanv * 0.8));
                // Never past the page's own top or bottom edge.
                var half = need * tanv / whole, cy = (st.band[0] + st.band[1]) / 2;
                cy = half >= 0.5 ? 0.5 : clamp(cy, half * 0.86, 1 - half * 0.86);
                return { target: at(0.5, cy), dist: Math.min(need, whole / 2 / (tanv * FIT_V * READ_FIT)), el: READ_EL, yaw: ry, drop: 0, still: true };
            }
            var rf = fitPose(d, st.items, ry, READ_EL, ra, true);
            if (rf) return { target: rf.target, dist: rf.dist * READ_FIT, el: READ_EL, yaw: ry, drop: 0.012, still: true };
        }
        var el = shot === 'hero' ? 0.3 : shot === 'close' ? Math.min(0.46, sc.el) : shot === 'top' ? 0.82 : sc.el;
        var yaw = sp.yaw + MW_YAW, b = d.sc.box, asp = b && b.length === 4 ? b[2] / Math.max(1, b[3]) : 16 / 9;
        d.root.updateMatrixWorld(true);
        var fit = fitPose(d, st.items, yaw, el, asp, true);
        if (!fit) return { target: d.root.position.clone(), dist: sp.dist, el: el, yaw: yaw, drop: sc.drop };
        // Never tighter than the thing and a neighbour on each side.
        var half = (MW_HALF[shot] || 3.2) * sp.s / (Math.tan(stage.fov * Math.PI / 360) * asp);
        var target = fit.target.clone();
        target.x += 0.5 * sp.s;                              // a look ahead, along the line
        return { target: target, dist: Math.max(fit.dist * 1.22, half) * sc.far, el: el, yaw: yaw, drop: sc.drop };
    }
    // ---- One continuous path (user, 2026-12-04: "a camera jerk ... make sure there are NO jerks
    // moving forward"). The scenes that play back to back are one run of shots, each with a fixed
    // pose and a time span. The camera is the average of those poses under a smooth window in time
    // (CAM_SMOOTH seconds each side), worked out exactly, not sampled: a pose comes in and goes out
    // with the window, so position and speed never jump, however short the beats are. The slow
    // push and drift inside a shot go through the same average.
    // A calmer camera (user, 2026-12-04: "the camera moves a bit too much and too quickly -- try to slow it
    // down and don't move quite as much (the hook section is where this is most apparent)"): the window is
    // wider than it was (1.1 s), and wider still where the shots come fast. With several short beats under
    // it the camera rests near the middle of them and drifts on, it does not run to each one and back.
    var CAM_SMOOTH = 2.5, CAM_SLOW = 3.0, CAM_CALM = 1.25, CAM_NEAR = 2.3;
    // The window at time t: CAM_SMOOTH where shots are long, up to CAM_SLOW where their changes crowd
    // (each change counts by how near it is in time, smoothly, so the window itself never jumps).
    function camWindow(segs, t) {
        var busy = 0;
        for (var i = 1; i < segs.length; i++) {
            // (the steps from one group of lines to the next on an article's page are one calm reading, not changes)
            if (segs[i].st.shot === 'read' && segs[i - 1].st.shot === 'read') continue;
            var u = (t - segs[i].t0) / CAM_NEAR;
            busy += Math.exp(-u * u);
        }
        var over = Math.log(1 + Math.exp(4 * (busy - 1))) / 4;            // 0 below one change nearby, then rising
        return CAM_SMOOTH + (CAM_SLOW - CAM_SMOOTH) * (1 - Math.exp(-CAM_CALM * over));
    }
    var READ_EL = 0.2, READ_FIT = 0.9;           // an article's shot: nearly level with the page, the page filling the height
    var READ_WIDE = 0.62, READ_NEAR = 0.2;        // on its lines: the page this much of the frame's width; lines this near (of the page's height) share a shot
    // An article page that stands in the run: the camera goes to it when it comes and stays until it
    // has been read (its highlights, a pause, time to read), over the beats that follow in its place.
    // The shots under that stretch give way; the glide in and out is the same smooth average.
    // When the camera leaves an article page. It stays until the page has been read, unless other
    // things pop up in the place meanwhile: then it goes on as soon as the page's lines are highlighted
    // (user, 2026-12-04: "animation pops are good just make sure its when there is major emphasis or
    // its important": what pops while the camera reads is never seen).
    // A pause after the last highlight (user, 2026-12-04: "the highlighting of the second line barely finishes
    // and the next scene is moving. We need to pause 1 or 2 seconds after the highlighting is finished"). The
    // camera's glide away from a shot begins a smoothing window BEFORE the shot's end, so a hold that ended
    // 1.4 s after the last band had the camera leaving while that band was still being drawn. Now the camera
    // stands still on the page READ_STILL seconds after the last band is drawn, and only then begins to leave.
    var READ_STILL = 1.5;
    function readEnd(x, it, a, h0, h1, cap) {
        var pl = x.place, waiting = false;
        var lines = a.lines || [], done = lines.length ? Math.max.apply(null, lines.map(function (l) { return +l.t || 0; })) + (+a.stroke || 1.15) : h0 + 2.0;
        var leave = done + READ_STILL + CAM_SLOW;                // (the hold's end: the glide away starts CAM_SLOW at most before it)
        // No room to leave the page well before the run ends: the camera stays on it to the end.
        if (cap != null && cap < leave + 0.6) return cap;
        h1 = Math.min(cap == null ? 1e9 : cap, Math.max(h1, leave));
        if (!pl) return h1;
        pl.ds.forEach(function (d) {
            d.items.forEach(function (q) {
                if (q === it || q.o.kind === 'article' || q.prev) return;
                var pt = popTime(q);
                if (pt > h0 + 0.5 && pt < h1) waiting = true;
            });
        });
        if (!waiting) return h1;
        return Math.min(h1, Math.max(leave, h0 + 2.5));
    }
    function readHolds(first, segs) {
        if (!segs.length) return segs;
        var end = segs[segs.length - 1].t1;
        for (var x = first; x; x = x.joinOut) {
            x.items.forEach(function (it) {
                var a = it.o.kind === 'article' && !it.carry ? ART3D[it.o.art] : null;
                if (!a) return;
                var h0 = Math.max(+a.t0 || 0, x.cutIn != null ? x.cutIn : x.sc.t0), h1 = Math.min(end, +a.read1 || +a.t1 || 0);
                h1 = readEnd(x, it, a, h0, h1, end);
                if (!(h1 > h0 + 0.5)) return;
                // What the story names while the page is being read would pop up unseen, off the frame. It
                // pops up as the camera leaves the page instead, one thing after the other, in the frame
                // (user, 2026-12-04: "animation pops are good just make sure its when there is major
                // emphasis or its important"). Never early: only later than its words.
                if (x.place) {
                    var late = [];
                    x.place.ds.forEach(function (d2) {
                        d2.items.forEach(function (q) {
                            if (q === it || q.o.kind === 'article' || q.prev) return;
                            var pt = popTime(q);
                            if (pt > h0 + 0.6 && pt < h1 - 0.3) late.push(q);
                        });
                    });
                    late.sort(function (p1, p2) { return popTime(p1) - popTime(p2); }).forEach(function (q, k) {
                        q.popT = h1 - 0.3 + 0.25 * k;
                        for (var n = q; n; n = n.next) n.pop0 = null;
                    });
                }
                var out = [];
                segs.forEach(function (g) {
                    if (g.t1 <= h0 || g.t0 >= h1) { out.push(g); return; }
                    if (g.t0 < h0 - 0.01) out.push({ d: g.d, st: g.st, t0: g.t0, t1: h0 });
                    if (g.t1 > h1 + 0.01) out.push({ d: g.d, st: g.st, t0: h1, t1: g.t1 });
                });
                // One shot per group of lines that are near each other on the page, in the order they are
                // highlighted: the camera moves down the page with the marker. No lines: the whole page.
                var groups = [];
                (a.lines || []).slice().sort(function (p, q) { return p.t - q.t; }).forEach(function (ln) {
                    var y0 = +ln.y || 0, y1 = y0 + (+ln.h || 0), g = groups[groups.length - 1];
                    if (g && Math.max(y1, g.y1) - Math.min(y0, g.y0) <= READ_NEAR) { g.y0 = Math.min(g.y0, y0); g.y1 = Math.max(g.y1, y1); }
                    else groups.push({ t: +ln.t || 0, y0: y0, y1: y1 });
                });
                if (!groups.length) out.push({ d: x, st: { t: h0, items: [it], shot: 'read' }, t0: h0, t1: h1 });
                groups.forEach(function (g, i) {
                    var g0 = i ? clamp(g.t - 0.7, h0, h1) : h0, g1 = groups[i + 1] ? clamp(groups[i + 1].t - 0.7, h0, h1) : h1;
                    if (g1 > g0 + 0.05) out.push({ d: x, st: { t: g0, items: [it], shot: 'read', band: [g.y0, g.y1] }, t0: g0, t1: g1 });
                });
                out.sort(function (p, q) { return p.t0 - q.t0; });
                segs = out;
            });
        }
        return segs;
    }
    // ---- A still camera (user, 2026-12-04, after the camera was slowed once: "the camera is still moving
    // too much and too fast -- we need less distractions so the viewer can focus"). In a place the
    // camera no longer follows every beat. It HOLDS on a group of neighbouring things, wide enough
    // that each of them pops up inside the frame while it stands still, and makes one slow move to
    // the next group when the story gets there. A group is the things named in one moment, or up
    // to STATION_N neighbours within STATION_W of line that are named within STATION_HOLD seconds;
    // a group that would be held only briefly joins its neighbour.
    // Then (same day, of holds on five things: "now you aren't zooming in at all so some of this is hard to
    // read. You can zoom in but just do it slowly"): a group is three neighbours, so each thing is larger in
    // the frame, and through a hold the camera pushes in slowly (STATION_PUSH of its distance, eased).
    var STATION_N = 3, STATION_W = 8.5, STATION_HOLD = 8.0, STATION_LEAD = 0.6, STATION_MIN = 3.2, STATION_PUSH = 0.2;
    function placeStations(pl, a, b) {
        var way = pl.way || [], ents = [];
        (pl.line || []).forEach(function (th, i) {
            var it = pl.lineIt[i];
            if (!it || it.o.kind === 'article') return;            // (an article has its own reading shot)
            // With it: the marks that ride on it while it stands at this spot.
            var seg = null, nxt = null;
            th.segs.forEach(function (g, k) { if (g.slot === i) { seg = g; nxt = th.segs[k + 1] || null; } });
            var kids = [];
            th.kids.forEach(function (kid) {
                if (seg && kid.root.bi >= seg.beat && (!nxt || kid.root.bi < nxt.beat)) kids.push(kid.root);
            });
            ents.push({ it: it, kids: kids, t: storyT(way[i].t), x0: way[i].x - way[i].r, x1: way[i].x + way[i].r });
        });
        var aw = a, bw = b;                         // (the video's clock; the stops are worked out on the narration's)
        a = storyT(a); b = storyT(b);
        ents.sort(function (p, q) { return p.t - q.t || p.x0 - q.x0; });
        var groups = [], g = null;
        ents.forEach(function (e) {
            var same = g && e.t - g.t <= 1.0 && g.list.length < 6;
            var near = g && g.list.length < STATION_N && e.t - g.t <= STATION_HOLD
                && Math.max(g.x1, e.x1) - Math.min(g.x0, e.x0) <= STATION_W;
            if (!same && !near) { g = { t: e.t, list: [], x0: e.x0, x1: e.x1 }; groups.push(g); }
            g.list.push(e);
            g.x0 = Math.min(g.x0, e.x0); g.x1 = Math.max(g.x1, e.x1);
        });
        // When each group's hold starts and ends, and how much of it an article's reading takes away.
        var reads = [];
        pl.ds.forEach(function (d) {
            d.items.forEach(function (it) {
                var art = it.o.kind === 'article' && !it.carry ? ART3D[it.o.art] : null;
                if (!art) return;
                var r0 = Math.max(+art.t0 || 0, aw), r1 = Math.min(bw, +art.read1 || +art.t1 || 0);
                reads.push([storyT(r0), storyT(readEnd(d, it, art, r0, r1, bw))]);
            });
        });
        var span = function (k) {
            var t0 = k ? clamp(groups[k].t - STATION_LEAD, a, b) : a, t1 = groups[k + 1] ? clamp(groups[k + 1].t - STATION_LEAD, a, b) : b, seen = t1 - t0;
            reads.forEach(function (r) { seen -= Math.max(0, Math.min(t1, r[1]) - Math.max(t0, r[0])); });
            return { t0: t0, t1: t1, seen: seen };
        };
        for (var k = 0; k < groups.length && groups.length > 1; k++) {
            if (span(k).seen >= STATION_MIN) continue;
            // Too brief to be a hold of its own: with the group before it, else the one after, when they fit in one frame.
            var into = [k - 1, k + 1].filter(function (j) {
                return groups[j] && groups[j].list.length + groups[k].list.length <= STATION_N + 1
                    && Math.max(groups[j].x1, groups[k].x1) - Math.min(groups[j].x0, groups[k].x0) <= STATION_W * 1.25;
            })[0];
            if (into == null) {
                // No room beside it, and it would hardly be seen (an article was being read through nearly
                // all of it): the camera does not go there at all. Its things stand along the way.
                if (span(k).seen < 0.8) { groups.splice(k, 1); k = -1; }
                continue;
            }
            var keep = groups[Math.min(k, into)], gone = groups[Math.max(k, into)];
            keep.list = keep.list.concat(gone.list);
            keep.x0 = Math.min(keep.x0, gone.x0); keep.x1 = Math.max(keep.x1, gone.x1);
            groups.splice(Math.max(k, into), 1);
            k = -1;                                              // (look again from the start)
        }
        return groups.map(function (grp, k2) {
            var sp2 = span(k2), items = [];
            grp.list.forEach(function (e) { items.push(e.it); e.kids.forEach(function (q) { if (items.indexOf(q) < 0) items.push(q); }); });
            var at = pl.ds.filter(function (d) { return storyT(beatStart(d)) <= sp2.t0 + 0.01; }).pop() || pl.ds[0];
            return { d: at, st: { t: wallT(sp2.t0), items: items, shot: 'wide', station: true }, t0: wallT(sp2.t0), t1: wallT(sp2.t1) };
        }).filter(function (q) { return q.t1 > q.t0 + 0.01; });
    }
    function camRun(d) {
        if (d.run) return d.run;
        var first = d, segs = [], x;
        while (first.joinIn) first = first.joinIn;
        for (x = first; x; x = x.joinOut) {
            var a = x.cutIn != null ? x.cutIn : x.sc.t0, b = x.cutOut != null ? x.cutOut : x.sc.t1;
            if (LOOK === 'model-world' && x.place && x.place.line && x.place.line.length) {
                // The whole place at once: its groups of things, over all of its beats.
                var last = x;
                while (last.joinOut && last.joinOut.place === x.place) last = last.joinOut;
                var some = placeStations(x.place, a, last.cutOut != null ? last.cutOut : last.sc.t1);
                if (some.length) {
                    some.forEach(function (q) { segs.push(q); });
                    x = last;
                    continue;
                }
            }
            var st = x.stops || (x.stops = beatStops(x));
            st.forEach(function (stop, i) {
                var t0 = i ? Math.max(a, stop.t) : a, t1 = st[i + 1] ? Math.min(b, st[i + 1].t) : b;
                if (t1 > t0 + 0.01) segs.push({ d: x, st: stop, t0: t0, t1: t1 });
            });
        }
        segs = readHolds(first, segs);
        if (HOLDS.length) segs = segs.map(function (g) {
            return Object.assign({}, g, { t0: storyT(g.t0), t1: storyT(g.t1), w0: g.t0, w1: g.t1 });
        });
        for (x = first; x; x = x.joinOut) x.run = segs;
        return segs;
    }
    // How much of the smooth window (centred on t) lies before time x: 0..1, smooth.
    function camCdf(x, t, win) {
        var u = clamp((x - t) / (win || CAM_SMOOTH), -1, 1);
        return 0.5 + u / 2 + Math.sin(Math.PI * u) / (2 * Math.PI);
    }
    // ---- What the user asked of a section's camera (✏️ Revise with Claude; user, 2026-12-04: "make
    // sure the 'revise with claude' allows me to make adjustments to 3D scenes without having to
    // recode things"). closeup = how near (1 = as the app frames it; "closer on the report" is 1.35),
    // look = the one thing to centre on. Each comes and goes slowly with its section: every section
    // counts by its share of a smooth window around t (ASK_WIN seconds each side), so the camera
    // never jumps at a section's edge, and it still only ever moves slowly.
    var ASK_WIN = 3.0;
    function beatAsk(d, t) {
        var first = d, x;
        while (first.joinIn) first = first.joinIn;
        if (first.asks == null) {
            first.asks = false;
            for (x = first; x; x = x.joinOut) if (Math.abs((+x.sc.closeup || 1) - 1) > 0.005 || (x.sc.look >= 0 && x.items[x.sc.look])) first.asks = true;
        }
        if (!first.asks) return null;
        var sum = 0, close = 0, lx = 0, ly = 0, lz = 0, lw = 0;
        for (x = first; x; x = x.joinOut) {
            var a = storyT(x.cutIn != null ? x.cutIn : x.sc.t0), b = storyT(x.cutOut != null ? x.cutOut : x.sc.t1);
            var w = (x.joinOut ? camCdf(b, t, ASK_WIN) : 1) - (x.joinIn ? camCdf(a, t, ASK_WIN) : 0);
            if (w <= 1e-6) continue;
            sum += w;
            close += w * Math.log(clamp(+x.sc.closeup || 1, 0.75, 1.6));
            var it = x.sc.look >= 0 ? x.items[x.sc.look] : null;
            if (!it) continue;
            if (!it.askPt) {                                     // (where it rests: its one spot in the place)
                x.root.updateMatrixWorld(true);
                it.askPt = x.root.localToWorld(new T.Vector3(it.p0.x, it.p0.lift + (it.h || 1) * it.p0.size * 0.5, it.p0.z));
            }
            lx += w * it.askPt.x; ly += w * it.askPt.y; lz += w * it.askPt.z; lw += w;
        }
        if (!(sum > 0)) return null;
        return { close: Math.exp(close / sum), look: lw > 1e-6 ? { x: lx / lw, y: ly / lw, z: lz / lw, w: lw / sum } : null };
    }
    // For the checks: the asks in force at time t ({close, look: {x, y, z, w}} or null).
    window.__s3dAsk = function (t) {
        var cur = dioramas.length ? sceneState(t) : null;
        return cur && cur.d.place ? beatAsk(cur.d, storyT(t)) : null;
    };
    function mwCamera(d, t) {
        var tw = t;                 // (the video's clock, for the slow breath; the shots are on the narration's)
        t = storyT(tw);
        var sp = stage.spot, segs = camRun(d), n = segs.length, win = camWindow(segs, t);
        var tx = 0, ty = 0, tz = 0, dist = 0, el = 0, yaw = 0, drop = 0, wsum = 0, reading = 0;
        for (var i = 0; i < n; i++) {
            var g = segs[i];
            // The first shot also stands for the time before the run, the last for the time after it.
            var w = (i === n - 1 ? 1 : camCdf(g.t1, t, win)) - (i === 0 ? 0 : camCdf(g.t0, t, win));
            if (w <= 1e-6) continue;
            var P = g.st.pose || (g.st.pose = stopPose(g.d, g.st));
            var bu = clamp((t - g.t0) / Math.max(0.8, g.t1 - g.t0), 0, 1);
            // (no drift along the line inside a hold any more; a hold on a group pushes in, slowly, so its things can be read)
            var push = g.st.station ? STATION_PUSH * bu * bu * (3 - 2 * bu) : 0.012 * bu;
            tx += w * P.target.x; ty += w * P.target.y; tz += w * P.target.z;
            dist += w * P.dist * (1 - push); el += w * P.el; yaw += w * P.yaw; drop += w * P.drop;
            wsum += w;
            if (g.st.shot === 'read') reading += w;
        }
        if (!(wsum > 0)) return { eye: stage.cam.position.clone(), at: d.root.position.clone() };
        tx /= wsum; ty /= wsum; tz /= wsum; dist /= wsum; el /= wsum; yaw /= wsum; drop /= wsum;
        // The user's asks for this section: nearer or wider, and on one thing. Not while an article is read
        // (its shot is set by the page's own lines).
        var ask = beatAsk(d, t), free = 1 - reading / wsum;
        if (ask && free > 0.001) {
            dist /= Math.pow(ask.close, free);
            if (ask.look) {
                var lk = ask.look.w * free;
                tx += (ask.look.x - tx) * lk; tz += (ask.look.z - tz) * lk;
                ty += (ask.look.y + drop * dist - ty) * lk * 0.6;       // (mostly sideways: its height stays in the group's frame)
            }
        }
        // A slow breath, on the video's own clock (it never restarts).
        dist *= 1 + 0.003 * Math.sin(tw * 0.21);
        el += 0.004 * Math.sin(tw * 0.23);
        yaw += 0.005 * Math.sin(tw * 0.19 + 0.7);
        var target = new T.Vector3(tx, ty - drop * dist, tz);           // the things sit above the caption (lower on a desk: its front shows)
        return { eye: new T.Vector3(target.x + dist * Math.sin(yaw) * Math.cos(el), target.y + dist * Math.sin(el),
                                    target.z + dist * Math.cos(yaw) * Math.cos(el)), at: target };
    }
    // How much of the camera at time t is an article's reading shot: 0..1.
    function readShare(d, t) {
        if (!d || !d.place) return 0;
        t = storyT(t);
        var segs = camRun(d), n = segs.length, sum = 0, all = 0, win = camWindow(segs, t);
        for (var i = 0; i < n; i++) {
            var w = (i === n - 1 ? 1 : camCdf(segs[i].t1, t, win)) - (i === 0 ? 0 : camCdf(segs[i].t0, t, win));
            if (w <= 1e-6) continue;
            all += w;
            if (segs[i].st.shot === 'read') sum += w;
        }
        return all > 0 ? sum / all : 0;
    }
    // The shots of the run that plays at time t, for the checks: [{scene, t0, t1, shot, x, z, dist, things}].
    window.__s3dShots = function (t) {
        var cur = dioramas.length ? sceneState(t) : null;
        if (!cur || !cur.d.place) return null;
        return camRun(cur.d).map(function (g) {
            var P = g.st.pose || (g.st.pose = stopPose(g.d, g.st));
            return { scene: g.d.sc.id, t0: Math.round((g.w0 != null ? g.w0 : g.t0) * 100) / 100, t1: Math.round((g.w1 != null ? g.w1 : g.t1) * 100) / 100, shot: g.st.shot || 'wide',
                     x: Math.round(P.target.x * 100) / 100, z: Math.round(P.target.z * 100) / 100, dist: Math.round(P.dist * 100) / 100,
                     things: g.st.items.map(function (it) { return it.o.key || it.o.kind; }) };
        });
    };
    // The camera at time t of the scene playing then, for the checks: [eye x, y, z, at x, y, z] or null.
    window.__s3dCamera = function (t) {
        var cur = dioramas.length ? sceneState(t) : null;
        if (!cur || !stage.spot) return null;
        var c = sceneCamera(cur.d, t);
        return [c.eye.x, c.eye.y, c.eye.z, c.at.x, c.at.y, c.at.z];
    };
    function sceneCameraOwn(d, t) {
        if (LOOK === 'model-world' && d.place) return mwCamera(d, t);
        var sp = stage.spot, ks = d.sc.camera || [];
        var k = 0;
        for (var i = 0; i < ks.length; i++) if (t >= ks[i].t) k = i;
        d.root.updateMatrixWorld(true);
        var cur = keyPose(d, ks[k] || { focus: -1 }), prev = k > 0 ? keyPose(d, ks[k - 1]) : cur;
        var u = ks[k] ? ease(t, ks[k].t, ks[k].t + 1.6) : 1;
        var target = prev.target.clone().lerp(cur.target, u);
        // The shot: how high the camera is and how close, and how it moves through the beat.
        var shot = (ks[k] && ks[k].shot) || 'wide', pshot = k > 0 ? (ks[k - 1].shot || 'wide') : shot;
        var NEAR = { hero: 1.12, close: 1.28 };
        var beatEnd = ks[k + 1] ? ks[k + 1].t : d.sc.t1, t0k = ks[k] ? ks[k].t : d.sc.t0;
        var bu = clamp((t - t0k) / Math.max(0.8, beatEnd - t0k), 0, 1);
        // (Model world orbits less far: a wide swing looked back across the place before)
        var drift = shot === 'track' ? -0.38 + 0.76 * bu : shot === 'orbit' ? (LOOK === 'model-world' ? 0.6 : 1.05) * bu : 0;
        var push = shot === 'track' || shot === 'orbit' ? 1 : 1 - 0.09 * bu;     // a slow push in through the beat
        var dist = lerp(prev.dist, cur.dist, u) / lerp(NEAR[pshot] || 1, NEAR[shot] || 1, u) * push
            * (1 + 0.02 * Math.sin(t * 0.21));
        var yaw = sp.yaw + lerp(prev.yaw, cur.yaw, u) + drift + 0.05 * Math.sin(t * 0.19 + 0.7);
        var el = lerp(shotEl(pshot), shotEl(shot), u) + 0.025 * Math.sin(t * 0.23);
        if (LOOK === 'model-world') {
            // The things sit a little right of and above the middle, clear of the lower-third caption.
            target = target.clone();
            target.x -= Math.cos(yaw) * 0.06 * dist;
            target.z += Math.sin(yaw) * 0.06 * dist;
            target.y -= 0.05 * dist;
        }
        var eye = new T.Vector3(target.x + dist * Math.sin(yaw) * Math.cos(el), target.y + dist * Math.sin(el),
                                target.z + dist * Math.cos(yaw) * Math.cos(el));
        return { eye: eye, at: target };
    }
    // A place whose floor and walls are dark: black letters over it cannot be read.
    var DARK_PLACE = { lab: 1, night: 1 };
    function darkPlace(d) { return LOOK === 'model-world' && !!d.place && !!DARK_PLACE[d.place.setting]; }
    // A pill that only repeats what is printed on the thing under it says nothing: no pill.
    function redundantLabel(o) {
        if (!MW_PRINT[o.kind] && o.kind !== 'plate' && o.kind !== 'sign') return false;
        var n = function (x) { return String(x || '').toLowerCase().replace(/[^a-z0-9]+/g, ''); };
        var a = n(o.label), b = n(o.text);
        return !!a && b.indexOf(a) >= 0;
    }
    function overlays() {
        if (labelsEl) return;
        var st = document.getElementById('stage');
        if (!st) return;
        var hud = document.getElementById('hud');
        labelsEl = document.createElement('div');
        labelsEl.id = 's3d-labels';
        capEl = document.createElement('div');
        capEl.id = 's3d-cap';
        capEl.innerHTML = '<div class="k"></div><div class="t"></div>';
        st.insertBefore(labelsEl, hud);
        st.insertBefore(capEl, hud);
        dioramas.forEach(function (d) {
            d.items.forEach(function (it) {
                if (!it.o.label || redundantLabel(it.o)) return;
                var el = document.createElement('div');
                el.className = 's3d-pill';
                el.textContent = it.o.label;
                labelsEl.appendChild(el);
                it.pill = el;
            });
        });
    }
    // ---- 📊 Corner graphics (user, 2026-12-04: "I want to be able to see graphics overlays on the corner
    // that show counters, meters, numbers, bars, timelines, dollars, etc ... a solid graphic on top of
    // the 3D scene"). A section's overlays (explainer_scenes3d: kind, corner, t, title, note, data) are
    // solid cards in a corner of the 3D picture, in the caption's own material. A card comes in from
    // its side on its words; then its figure moves (a count runs up, a dial and a bar fill, bars grow
    // one after another, dates come one by one); it leaves as its section ends. The same key and kind
    // in the next section keeps the card up: it does not leave and come back, and its figure goes on
    // from where it stood. Everything is a function of the time alone, so every render worker draws
    // the same frame.
    var gfxEl = null, GFX = [], GFX_IN = 0.5, GFX_RUN = 1.3, GFX_OUT = 0.4, GFX_STEP = 0.55;
    // Long enough to read (user, 2026-12-04, of a timeline card in a two-second hook scene: "this graphic barely
    // is on screen long enough to read it"). A card is up for at least GFX_MIN seconds, and longer when it holds
    // more words: the time it takes to build, a moment, and its words at about three a second. In a section too
    // short for that it stays up over the sections that follow, until it has had its time, the 3D picture ends,
    // or another card comes to its corner.
    var GFX_MIN = 4.0;
    function gfxStay(g) {
        var D = g.data || {}, count = function (v) { return String(v == null ? '' : v).split(/\s+/).filter(Boolean).length; };
        var n = count(g.title) + count(g.note), build = GFX_IN + 0.2;
        if (g.kind === 'timeline') {
            (D.stops || []).forEach(function (s) { n += count(s.when) + count(s.what); });
            build += GFX_STEP * Math.max(0, (D.stops || []).length - 1);
        } else if (g.kind === 'bars') {
            (D.rows || []).forEach(function (r) { n += count(r.label) + 1; });
            build += 0.16 * (D.rows || []).length + 0.9;
        } else {
            n += 2;
            if (g.kind !== 'number') build += GFX_RUN;
        }
        return Math.max(GFX_MIN, build + 0.9 + n / 3.2);
    }
    var GFX_ORDER = ['top-right', 'top-left', 'bottom-right', 'bottom-left'];
    function gfxNum(v, D) {
        var s = Math.abs(v).toFixed(D.dec || 0);
        if (D.group) { var p = s.split('.'); p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ','); s = p.join('.'); }
        return (v < 0 && +s !== 0 ? '−' : '') + s;
    }
    function gfxOut(u) { return 1 - Math.pow(1 - clamp(u, 0, 1), 3); }       // (quick, then it settles)
    function gfxMake(g) {
        var el = document.createElement('div'), D = g.data || {};
        var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
        el.className = 'gfx k-' + g.kind;
        if (g.color) el.style.setProperty('--accent', g.color);
        else if (g.kind === 'money') el.style.setProperty('--accent', '#3cc878');
        var val = '<div class="gv">' + (D.prefix ? '<span class="u pre">' + esc(D.prefix) + '</span>' : '') + '<span class="n"></span>'
            + (D.suffix ? '<span class="u suf">' + esc(D.suffix) + '</span>' : '') + '</div>';
        var bar = function (hh) {
            return '<svg viewBox="0 0 388 ' + hh + '" width="100%"><rect class="bar-track" x="0" y="0" width="388" height="' + hh + '" rx="' + hh / 2 + '"/>'
                + '<rect class="bar-fill" x="0" y="0" width="0" height="' + hh + '" rx="' + hh / 2 + '"/></svg>';
        };
        var body = '';
        if (g.kind === 'number') body = '<div class="gv"><span class="n">' + esc(D.text) + '</span></div>';
        else if (g.kind === 'counter' || g.kind === 'money') body = val;
        else if (g.kind === 'meter') {
            body = '<svg viewBox="0 0 300 160" width="100%"><path class="track" d="M 22 150 A 128 128 0 0 1 278 150" stroke-width="22" stroke-linecap="round"/>'
                + '<path class="fill" d="M 22 150 A 128 128 0 0 1 278 150" stroke-width="22" stroke-linecap="round" pathLength="100" stroke-dasharray="0 100"/></svg>' + val;
        } else if (g.kind === 'progress') body = val + '<div style="margin-top:14px">' + bar(18) + '</div>';
        else if (g.kind === 'bars') {
            body = (D.rows || []).map(function (r) {
                return '<div class="row"><span class="rl">' + esc(r.label) + '</span><span class="rv">' + esc(r.text) + '</span>' + bar(14) + '</div>';
            }).join('');
        } else if (g.kind === 'timeline') {
            body = '<div class="stops"><div class="rail"><i></i></div>' + (D.stops || []).map(function (s) {
                return '<div class="stop"><span class="sw">' + esc(s.when) + '</span><span class="sd"></span><span class="st">' + esc(s.what) + '</span></div>';
            }).join('') + '</div>';
        }
        el.innerHTML = '<div class="gt">' + esc(g.title) + '</div>' + body + '<div class="gn">' + esc(g.note) + '</div>';
        return el;
    }
    // Where a card of w x h sits in a corner of its scene's picture (the frame, or the box the scene plays in).
    function gfxRect(d, corner, w, h) {
        var b = d.sc.box && d.sc.box.length === 4 ? d.sc.box : [0, 0, 1920, 1080], mw = LOOK === 'model-world', M = mw ? 64 : 56;
        var left = corner.indexOf('left') >= 0, top = corner.indexOf('top') === 0, y;
        var x = left ? b[0] + M : b[0] + b[2] - M - w;
        if (top) y = b[1] + M + (mw && !left && b[0] + b[2] > 1900 && b[1] < 20 ? 56 : 0);            // (under the chapter's number)
        else {
            var up = M;
            if (left && (d.sc.title || d.sc.kicker)) {                                               // above the caption
                up = (mw ? 56 : 140) + (capEl && capFor === d.sc.id && capEl.offsetHeight ? capEl.offsetHeight : (mw ? 118 : 170)) + 18;
            }
            y = b[1] + b[3] - up - h;
        }
        return [x, y, w, h];
    }
    // Does a presenter, a clip, a picture or an article in its spot lie over that corner?
    function gfxCovered(d, corner) {
        var r = gfxRect(d, corner, 440, 230);
        return (d.sc.taken || []).some(function (q) {
            return q && q.length === 4 && r[0] < q[0] + q[2] + 12 && r[0] + r[2] > q[0] - 12 && r[1] < q[1] + q[3] + 12 && r[1] + r[3] > q[1] - 12;
        });
    }
    function gfxBuild() {
        if (gfxEl) return;
        var st = document.getElementById('stage');
        if (!st) return;
        gfxEl = document.createElement('div');
        gfxEl.id = 's3d-gfx';
        st.insertBefore(gfxEl, document.getElementById('hud'));
        dioramas.forEach(function (d) {
            d.gfx = (d.sc.overlays || []).filter(function (g) { return g && g.data; }).map(function (g) {
                var el = gfxMake(g), q = { d: d, g: g, el: el, prev: null, next: null, corner: '', n: el.querySelector('.gv .n'),
                                          val: el.querySelector('.gv'), arc: el.querySelector('path.fill'),
                                          fills: [].slice.call(el.querySelectorAll('rect.bar-fill')),
                                          stops: [].slice.call(el.querySelectorAll('.stop')), rail: el.querySelector('.rail') };
                gfxEl.appendChild(el);
                GFX.push(q);
                return q;
            });
        });
        // The same card in the section that follows: it stays up.
        dioramas.forEach(function (d) {
            if (!d.joinOut || d.joinOut.heldIn) return;
            d.gfx.forEach(function (q) {
                var nx = (d.joinOut.gfx || []).filter(function (r) { return !r.prev && r.g.key === q.g.key && r.g.kind === q.g.kind; })[0];
                if (nx) { q.next = nx; nx.prev = q; }
            });
        });
        // Its corner: the one asked for; else the first that nothing covers. A card that stays up keeps its corner.
        dioramas.forEach(function (d) {
            var used = {};
            d.gfx.forEach(function (q) { if (q.prev) { q.corner = q.prev.corner; used[q.corner] = 1; } });
            d.gfx.forEach(function (q) {
                if (q.prev) return;
                var open = GFX_ORDER.filter(function (c) { return !used[c]; });
                var free = open.filter(function (c) { return !gfxCovered(d, c); });
                q.corner = open.indexOf(q.g.corner) >= 0 ? q.g.corner : (free[0] || open[0] || 'top-right');
                used[q.corner] = 1;
            });
        });
        // When each card is up: from its words (a card that stayed up: from its section's start) to its section's
        // end, or longer, over the sections that follow, when that is too soon to read it (see GFX_MIN).
        GFX.forEach(function (q) {
            var d = q.d, a0 = d.cutIn != null ? d.cutIn : d.sc.t0;
            q.t0 = q.prev ? a0 : Math.max(a0, +q.g.t);
            q.own1 = q.t1 = d.cutOut != null ? d.cutOut : d.sc.t1;
            if (q.next) return;
            var need = +q.g.t + gfxStay(q.g);
            for (var x = d.joinOut; x && !x.heldIn && q.t1 < need - 0.05; x = x.joinOut) {
                var x1 = x.cutOut != null ? x.cutOut : x.sc.t1, other = null;
                (x.gfx || []).forEach(function (r) { if (r !== q && r.corner === q.corner && (!other || +r.g.t < +other.g.t)) other = r; });
                if (other) {                                     // another card comes to this corner: this one goes just before it
                    q.t1 = Math.max(q.t1, Math.min(need, (other.prev ? (x.cutIn != null ? x.cutIn : x.sc.t0) : +other.g.t) - 0.25));
                    break;
                }
                q.t1 = Math.min(need, x1);
            }
        });
    }
    // Once, when a card first shows: its figure at its longest fits the card's width (a long count is set
    // smaller), and a timeline's dates have a column as wide as the longest of them ("November" and
    // "Nov 10, 2026" were cut off by the column's fixed width, 2026-12-04).
    function gfxFit(q) {
        if (q.fit || !q.el.offsetWidth) return;
        q.fit = true;
        var D = q.g.data, wide = 0;
        if (q.stops.length) {
            q.stops.forEach(function (st) { wide = Math.max(wide, st.firstChild.scrollWidth); });
            q.el.style.setProperty('--when', Math.min(190, Math.ceil(wide) + 10) + 'px');
        }
        if (q.n && q.val && (q.g.kind === 'counter' || q.g.kind === 'money' || q.g.kind === 'number' || q.g.kind === 'progress')) {
            var was = q.n.textContent;
            if (q.g.kind !== 'number') q.n.textContent = gfxNum(Math.abs(D.to != null ? D.to : D.value) >= Math.abs(D.from || 0) ? (D.to != null ? D.to : D.value) : D.from, D);
            var room = q.val.clientWidth, need = q.val.scrollWidth;
            if (need > room + 1 && room > 0) q.val.style.fontSize = Math.max(26, Math.floor(parseFloat(getComputedStyle(q.val).fontSize) * room / need * 0.98)) + 'px';
            q.n.textContent = was;
        }
    }
    // The figure at u (0..1 of its run), t the time: what the card shows.
    function gfxDraw(q, u, t) {
        var g = q.g, D = g.data, P = q.prev ? q.prev.g.data : null, t0 = +g.t + 0.2, i;
        if (g.kind === 'counter' || g.kind === 'money') {
            var from = P && !D.set ? +P.to : +D.from;
            q.n.textContent = gfxNum(from + (D.to - from) * u, D);
            var land = clamp((t - t0 - GFX_RUN) / 0.32, 0, 1);                      // a small swell as the count lands
            q.val.style.transform = 'scale(' + (1 + 0.05 * Math.sin(Math.PI * land)).toFixed(4) + ')';
        } else if (g.kind === 'number') {
            var pop = q.prev ? 1 : gfxOut((t - +g.t) / 0.45);
            q.val.style.transform = 'scale(' + (0.7 + 0.3 * pop + 0.06 * Math.sin(Math.PI * clamp((t - +g.t - 0.3) / 0.4, 0, 1))).toFixed(4) + ')';
        } else if (g.kind === 'meter' || g.kind === 'progress') {
            var v0 = P ? +P.value : 0, f0 = P ? P.value / P.max : 0, f = clamp(f0 + (D.value / D.max - f0) * u, 0, 1);
            q.n.textContent = gfxNum(v0 + (D.value - v0) * u, D);
            if (q.arc) { q.arc.setAttribute('stroke-dasharray', (f * 100).toFixed(2) + ' 100'); q.arc.style.opacity = f > 0.004 ? '1' : '0'; }
            if (q.fills[0]) q.fills[0].setAttribute('width', (388 * f).toFixed(1));
        } else if (g.kind === 'bars') {
            var rows = D.rows || [], top = 0, best = 0;
            rows.forEach(function (r, k) { if (Math.abs(r.value) > top) { top = Math.abs(r.value); best = k; } });
            for (i = 0; i < rows.length && i < q.fills.length; i++) {
                var was = 0;
                if (P) (P.rows || []).forEach(function (r) { if (r.label === rows[i].label) was = Math.abs(r.value) / (q.prevTop || 1); });
                var ui = gfxOut((t - t0 - 0.16 * i) / 0.9), share = top > 0 ? Math.abs(rows[i].value) / top : 0;
                q.fills[i].setAttribute('width', Math.max(0, 388 * (was + (share - was) * ui)).toFixed(1));
                q.fills[i].setAttribute('class', 'bar-fill' + (i === best ? '' : ' rest'));
            }
        } else if (g.kind === 'timeline') {
            var had = P ? Math.min((P.stops || []).length, q.stops.length) : 0, n = q.stops.length;
            var at = clamp(had - 1 + (t - t0) / GFX_STEP + (had ? 0 : 1), had ? had - 1 : 0, n - 1);   // which stop the line has reached
            if (!had && t < t0) at = -1;
            for (i = 0; i < n; i++) q.stops[i].className = 'stop' + (i <= Math.floor(at + 0.001) ? ' on' : '');
            if (q.rail && n > 1) {
                var c0 = q.stops[0].offsetTop + q.stops[0].offsetHeight / 2, c1 = q.stops[n - 1].offsetTop + q.stops[n - 1].offsetHeight / 2;
                q.rail.style.top = c0.toFixed(1) + 'px';
                q.rail.style.height = (c1 - c0).toFixed(1) + 'px';
                q.rail.firstChild.style.height = ((c1 - c0) * clamp(at, 0, n - 1) / (n - 1)).toFixed(1) + 'px';
            }
        }
    }
    // ---- 💬 A quote read out (user, 2026-12-22: "put the quote somewhere over the 3D scene and highlight along with
    // the script instead of just reading it as the scene will just pause"). A section's `reads` (explainer_scenes3d
    // read_cards: who, t, t1, words [[word, time]]) are cards low in the 3D picture: the card comes up as the quote
    // starts, each word lights as it is spoken (the one being said in the accent colour), and it leaves a moment
    // after the last word. The scene's own caption steps aside while a quote is up. A function of the time alone.
    var readEl = null, READS = [], READ_IN = 0.35, READ_LEAD = 0.5, READ_HOLD = 1.1, READ_OUT = 0.35, readA = 0;
    function readBuild() {
        if (readEl) return;
        var st = document.getElementById('stage');
        if (!st) return;
        readEl = document.createElement('div');
        readEl.id = 's3d-read';
        st.insertBefore(readEl, document.getElementById('hud'));
        dioramas.forEach(function (d) {
            (d.sc.reads || []).forEach(function (r, ri, all) {
                if (!r || !r.words || !r.words.length) return;
                var el = document.createElement('div'), who = document.createElement('div'), q = document.createElement('div');
                el.className = 'rd' + (r.x ? ' x' : ''); who.className = 'rw'; q.className = 'rq';
                who.textContent = r.who || '';
                var n = r.words.length;
                q.style.fontSize = (n <= 14 ? 50 : n <= 26 ? 42 : n <= 42 ? 36 : n <= 60 ? 31 : 27) + 'px';
                var spans = r.words.map(function (w, i) {
                    var s = document.createElement('span');
                    s.textContent = (i === 0 ? '“' : '') + w[0] + (i === n - 1 ? '”' : '');
                    q.appendChild(s);
                    if (i < n - 1) q.appendChild(document.createTextNode(' '));
                    return s;
                });
                el.appendChild(who); el.appendChild(q); readEl.appendChild(el);
                var nextT = all[ri + 1] ? +all[ri + 1].t - READ_LEAD : 1e9;
                READS.push({ d: d, r: r, el: el, spans: spans, lit: -2,
                             t0: Math.max(d.sc.t0, +r.t - READ_LEAD), t1: Math.min(d.sc.t1 - 0.05, +r.t1 + READ_HOLD, nextT) });
            });
        });
    }
    function updateRead(t, cur) {
        readBuild();
        readA = 0;
        if (!readEl) return;
        for (var i = 0; i < READS.length; i++) {
            var R = READS[i], el = R.el, a = 0;
            if (cur && cur.d === R.d && t >= R.t0 && t < R.t1) {
                var world = cur.w == null ? 1 : clamp((cur.w - 0.3) / 0.4, 0, 1);
                a = gfxOut((t - R.t0) / READ_IN) * (1 - ease(t, R.t1 - READ_OUT, R.t1 - 0.02)) * world;
            }
            el.style.opacity = a.toFixed(3);
            R.a = a;
            if (a <= 0.001) { el.style.visibility = 'hidden'; continue; }
            el.style.visibility = 'visible';
            readA = Math.max(readA, a);
            el.classList.toggle('on-light', lightPlace(R.d));
            // In the 3D picture's own box (a presenter or a clip may sit beside it), low and in the middle.
            var w = Math.min(1380, Math.max(420, VIEW[2] - 160));
            el.style.width = w.toFixed(0) + 'px';
            var x = VIEW[0] + (VIEW[2] - w) / 2, y = VIEW[1] + VIEW[3] - el.offsetHeight - (VIEW[3] > 900 ? 96 : 40);
            el.style.transform = 'translate(' + x.toFixed(1) + 'px,' + (y + 26 * (1 - a)).toFixed(1) + 'px)';
            var now = -1, words = R.r.words;
            for (var k = 0; k < words.length; k++) { if (t >= +words[k][1] - 0.04) now = k; else break; }
            if (t > +R.r.t1 + 0.25) now = words.length;          // the last word is said: all white
            if (now !== R.lit) {
                for (k = 0; k < R.spans.length; k++) R.spans[k].className = k < now ? 'on' : k === now ? 'now' : '';
                R.lit = now;
            }
            R.box = [Math.round(x), Math.round(y), Math.round(w), el.offsetHeight];
        }
    }
    // For the checks: every quote card as it is now.
    window.__s3dReads = function () {
        return READS.map(function (R) {
            return { scene: R.d.sc.id, who: R.r.who || '', a: Math.round((R.a || 0) * 1000) / 1000, lit: R.lit, n: R.spans.length, box: R.box || null,
                     t0: R.t0, t1: R.t1 };
        });
    };
    function updateGfx(t, cur) {
        gfxBuild();
        if (!gfxEl) return;
        for (var i = 0; i < GFX.length; i++) {
            var q = GFX[i], el = q.el, t0 = q.t0, t1 = q.t1, a = 0;
            // (while it stays up over a later section it sits in that section's picture; not where a part there covers its corner)
            var d = cur && t >= q.own1 ? cur.d : q.d;
            if (cur && t >= t0 && t < t1 && !(d !== q.d && gfxCovered(d, q.corner))) {
                var world = cur.w == null ? 1 : clamp((cur.w - 0.3) / 0.4, 0, 1);
                // (not hidden while a transition effect plays, as the labels and the caption are: a card that stays up
                // over a cut went away for the effect and came back; user, 2026-12-04: "it goes away and then comes
                // back for a second". It is a solid card on top; the effect plays on the picture under it.)
                a = (q.prev ? 1 : gfxOut((t - t0) / GFX_IN)) * (q.next ? 1 : 1 - ease(t, t1 - GFX_OUT, t1 - 0.04)) * world;
            }
            el.style.opacity = a.toFixed(3);
            q.a = a;
            if (a <= 0.001) { el.style.visibility = 'hidden'; continue; }
            el.style.visibility = 'visible';
            if (q.prev && q.prevTop == null) {
                q.prevTop = 0;
                (q.prev.g.data.rows || []).forEach(function (r) { q.prevTop = Math.max(q.prevTop, Math.abs(r.value)); });
            }
            var clear = lightPlace(d);
            if (q.clear !== clear) { q.clear = clear; el.classList.toggle('on-light', clear); }
            gfxFit(q);
            gfxDraw(q, gfxOut((t - +q.g.t - 0.2) / GFX_RUN), t);
            var left = q.corner.indexOf('left') >= 0, r = gfxRect(d, q.corner, el.offsetWidth, el.offsetHeight);
            var slip = q.prev ? 0 : (1 - gfxOut((t - t0) / GFX_IN)) * 46 * (left ? -1 : 1);
            q.box = [Math.round(r[0]), Math.round(r[1]), r[2], r[3]];
            el.style.transform = 'translate(' + (r[0] + slip).toFixed(1) + 'px,' + r[1].toFixed(1) + 'px)';
        }
    }
    // 🔊 The cards' sounds (user, 2026-12-04: "when using the counters, meters, etc or any of the graphics use the
    // sound effects we were using for counting"): the soft tick and the crisp click that the slides' lists and
    // checkmarks have. A count ticks as its figure runs (a tick for each step it shows, a dozen at most) and
    // clicks as it lands on its figure; a dial and a bar the same; a bar chart ticks as each bar starts to grow;
    // a timeline ticks as each date comes on, and clicks on the last; a fixed number clicks once. Worked out
    // from the scenes' data alone ([{t, kind: 'item' | 'check'}]), so the render, which lists the sounds
    // before it draws a frame, and the preview play the same ones (runtime.js __xvSfx takes them in).
    window.__s3dSfx = function () {
        var out = [], list = (film.scenes || []).slice().sort(function (a, b) { return a.t0 - b.t0; });
        list.forEach(function (sc, si) {
            var before = si && Math.abs(sc.t0 - list[si - 1].t1) < 0.25 ? list[si - 1] : null;
            (sc.overlays || []).forEach(function (g) {
                if (!g || !g.data) return;
                var D = g.data, P = null, t0 = +g.t + 0.2, end = sc.t1 - 0.15;
                if (before) (before.overlays || []).forEach(function (q) { if (q && q.data && q.key === g.key && q.kind === g.kind) P = q.data; });
                var add = function (t, kind) { if (t < end) out.push({ t: +t.toFixed(3), kind: kind }); };
                // A figure that runs from -> to: a tick as it shows each step (it is rounded, so half a step
                // before the step is reached), a click as it shows the figure itself.
                var run = function (from, to, dec) {
                    var span = Math.abs(to - from), unit = Math.pow(10, -(dec || 0));
                    if (!(span > 0)) return;
                    var steps = Math.min(12, Math.max(1, Math.round(span / unit)));
                    for (var k = 1; k <= steps; k++) {
                        var p = clamp((k / steps * span - unit / 2) / span, 0, 1);
                        add(t0 + GFX_RUN * (1 - Math.pow(1 - p, 1 / 3)), k === steps ? 'check' : 'item');
                    }
                };
                if (g.kind === 'counter' || g.kind === 'money') run(P && !D.set ? +P.to : +D.from, +D.to, D.dec);
                else if (g.kind === 'meter' || g.kind === 'progress') run(P ? +P.value : 0, +D.value, D.dec);
                else if (g.kind === 'number') { if (!P) add(+g.t + 0.15, 'check'); }
                else if (g.kind === 'bars') (D.rows || []).forEach(function (r, i) { add(t0 + 0.16 * i, 'item'); });
                else if (g.kind === 'timeline') {
                    var stops = D.stops || [], had = P ? Math.min((P.stops || []).length, stops.length) : 0;
                    stops.forEach(function (s2, i) {
                        if (i >= had) add(t0 + GFX_STEP * (i - had + (had ? 1 : 0)), i === stops.length - 1 ? 'check' : 'item');
                    });
                }
            });
        });
        return out.sort(function (a, b) { return a.t - b.t; });
    };
    // For the checks: every card as it is now.
    window.__s3dGfx = function () {
        return GFX.map(function (q) {
            return { scene: q.d.sc.id, key: q.g.key, kind: q.g.kind, corner: q.corner, a: Math.round((q.a || 0) * 1000) / 1000, box: q.box || null,
                     text: q.n ? q.n.textContent : '', fill: q.fills.map(function (f) { return +f.getAttribute('width'); }),
                     arc: q.arc ? parseFloat(q.arc.getAttribute('stroke-dasharray')) : null,
                     on: q.stops.filter(function (s) { return /\bon\b/.test(s.className); }).length, stays: !!q.next, stayed: !!q.prev,
                     t0: Math.round(q.t0 * 1000) / 1000, t1: Math.round(q.t1 * 1000) / 1000, own1: Math.round(q.own1 * 1000) / 1000,
                     // (is any of its words cut off: a date wider than its column, a figure wider than the card)
                     cut: q.stops.some(function (s) { return s.firstChild.scrollWidth > s.firstChild.clientWidth + 1; })
                         || !!(q.val && q.val.scrollWidth > q.val.clientWidth + 1) };
        });
    };
    function updateOverlays(cam, t, cur) {
        overlays();
        if (!labelsEl) return;
        dioramas.forEach(function (d) {
            var on = cur && cur.d === d;
            // Model world: a thing's label stays with it while its place is on screen.
            var here = LOOK === 'model-world' && cur && d.place && d.place === cur.d.place && d.root.visible;
            var lastD = here ? d.place.ds[d.place.ds.length - 1] : d;
            d.items.forEach(function (it) {
                if (!it.pill) return;
                var a = here ? (it.holder.visible ? ease(t, popTime(it) + 0.45, popTime(it) + 0.9)
                        * (lastD.cutOut != null ? 1 - ease(t, lastD.cutOut - 0.65, lastD.cutOut - 0.25) : 1) : 0)
                    : on && LOOK !== 'model-world' ? clamp((cur.w - 0.55) / 0.35, 0, 1) * (it.carry ? 1 : ease(t, it.t + 0.25, it.t + 0.6))
                    * (d.cutOut != null ? 1 - ease(t, d.cutOut - 0.65, d.cutOut - 0.25) : 1) : 0;
                a *= 1 - FX_VEIL;
                it.pill.style.opacity = a.toFixed(3);
                if (a <= 0) return;
                var dark = darkPlace(d);
                if (it.pillDark !== dark) { it.pillDark = dark; it.pill.classList.toggle('on-dark', dark); }
                var p = itemPoint(d, it, it.top + 0.28).project(cam);
                var x = VIEW[0] + (p.x + 1) / 2 * VIEW[2], y = VIEW[1] + (1 - p.y) / 2 * VIEW[3];
                // A thing that stands outside the picture (a place's earlier things, beside a boxed
                // scene) has no label floating over the rest of the frame.
                if (p.z > 1 || Math.abs(p.x) > 0.97 || Math.abs(p.y) > 0.97) { it.pill.style.opacity = '0'; return; }
                it.pill.style.transform = 'translate(' + (x - it.pill.offsetWidth / 2).toFixed(1) + 'px,' + (y - it.pill.offsetHeight).toFixed(1) + 'px)';
            });
        });
        var sc = cur ? cur.d.sc : null;
        if (sc && capFor !== sc.id) {
            capFor = sc.id;
            capEl.classList.toggle('on-light', lightPlace(cur.d));
            capEl.querySelector('.k').textContent = sc.kicker || '';
            capEl.querySelector('.t').textContent = sc.title || '';
        }
        var shortSc = sc && sc.t1 - sc.t0 < 3.0;      // a short scene shows its caption at once and holds it
        var ca = sc && (sc.title || sc.kicker) ? (shortSc ? ease(t, sc.t0, sc.t0 + 0.25) * (1 - ease(t, sc.t1 - 0.12, sc.t1))
            : ease(t, sc.t0 + 0.6, sc.t0 + 1.2) * (1 - ease(t, sc.t1 - 0.7, sc.t1 - 0.15))) : 0;
        ca *= 1 - FX_VEIL;
        updateRead(t, cur);
        ca *= 1 - readA;          // the caption steps aside while a quote is read
        capEl.style.opacity = ca.toFixed(3);
        // In a box (a presenter or a clip beside the scene) the caption stays inside it.
        var boxed = VIEW[2] < 1919 || VIEW[3] < 1079;
        capEl.style.transform = (boxed ? 'translate(' + VIEW[0].toFixed(1) + 'px,' + (VIEW[1] + VIEW[3] - 1080).toFixed(1) + 'px) ' : '')
            + 'translateY(' + (24 * (1 - ca)).toFixed(1) + 'px)';
        capEl.style.maxWidth = boxed ? Math.max(320, VIEW[2] - 200).toFixed(0) + 'px' : '';
        updateGfx(t, cur);
    }

    // ======================================================================
    // World moves (2026-11-25). An ordinary slide change in a 3D look moves
    // the world: the tilt-shift board flips (or the camera whips), the island
    // panel spins, the tabletop sheet slides off and a fresh one slides in (or
    // the camera whips), the pop-up card folds while a page turns and pops up
    // again. The slide swaps (a cut, see XVBoard.worldMoves in runtime.js)
    // while it cannot be seen: edge-on, turned away, off the frame, folded or
    // blurred. Changes with a stylized effect, a 3D scene or a flat stretch
    // (presenter, clip, intro/end) keep their own move.
    // ======================================================================
    var WMOVES = [], WM_IN = 0.45, WM_OUT = 0.55;
    if (STAGE) {
        var fxIds = {}, sceneIds = {}, wmap = {}, nmove = 0;
        (CFG.fx || []).forEach(function (f) { if (f && f.id) fxIds[f.id] = 1; });
        (film.scenes || []).forEach(function (sc) { sceneIds[sc.id] = 1; });
        BEATS.forEach(function (b, i) {
            if (!i) return;
            var prev = BEATS[i - 1], k;
            if (b.kind === 'intro' || b.kind === 'end' || prev.kind === 'intro' || prev.kind === 'end') return;
            if (fxIds[b.id] || sceneIds[b.id] || sceneIds[prev.id]) return;
            if (b.t1 - b.t0 < 1.3 || b.t0 - prev.t0 < 1.3) return;
            for (k = 0; k < FLAT.length; k++) if (b.t0 > +FLAT[k][0] - 1.6 && b.t0 < +FLAT[k][1] + 2.0) return;
            var kind = LOOK === 'tilt' ? (nmove % 2 ? 'whip' : 'flip') : LOOK === 'island' ? 'spin'
                : LOOK === 'tabletop' ? (nmove % 2 ? 'whip' : 'slide') : 'turn';
            WMOVES.push({ t0: b.t0, kind: kind, id: b.id, n: nmove });
            wmap[b.id] = kind;
            nmove++;
        });
        window.XVBoard.worldMoves = wmap;
    }
    function worldMoveAt(t) {
        for (var i = 0; i < WMOVES.length; i++) {
            var m = WMOVES[i];
            if (t >= m.t0 - WM_IN && t < m.t0 + WM_OUT + 0.35) return m;
        }
        return null;
    }
    // u: 0..1 toward the swap; v: 0..1 after it.
    function phases(m, t) {
        var a = t - m.t0;
        return { a: a, u: clamp((a + WM_IN) / WM_IN, 0, 1), v: clamp(a / WM_OUT, 0, 1) };
    }
    function whipOf(t) {
        var m = worldMoveAt(t);
        if (!m || m.kind !== 'whip') return { yaw: 0, blur: 0 };
        var ph = phases(m, t), side = m.n % 4 < 2 ? 1 : -1;
        if (ph.a < 0) return { yaw: side * 0.8 * ph.u * ph.u, blur: ph.u * ph.u };
        var w = 1 - ph.v;
        return { yaw: -side * 0.8 * w * w, blur: w * w };
    }
    function animateWorldMove(t) {
        var m = worldMoveAt(t);
        if (stage.board) {
            stage.board.rotation.y = 0;
            stage.board.position.y = stage.boardY;
        }
        if (stage.sheet) { stage.sheet.position.x = 0; stage.sheet.rotation.y = 0; }
        if (stage.float) stage.float.rotation.y = 0.34;      // every frame starts from rest (seeking jumps)
        if (stage.sparks) stage.sparks.visible = false;
        if (stage.page) stage.page.visible = false;
        var fold = 0, hide = false;
        if (m) {
            var ph = phases(m, t);
            var span = (t - (m.t0 - WM_IN)) / (WM_IN + WM_OUT);
            if (m.kind === 'flip' && stage.board) {
                var ang = ph.a < 0 ? (Math.PI / 2) * ph.u * ph.u : -(Math.PI / 2) * Math.pow(1 - ph.v, 2);
                stage.board.rotation.y = (m.n % 4 < 2 ? 1 : -1) * ang;
                stage.board.position.y = stage.boardY + 0.28 * Math.sin(Math.PI * clamp(span, 0, 1));
            } else if (m.kind === 'spin' && stage.float) {
                var q = clamp(span, 0, 1);
                q = q < 0.5 ? 4 * q * q * q : 1 - Math.pow(-2 * q + 2, 3) / 2;
                stage.float.rotation.y = 0.34 + 2 * Math.PI * q;
                if (stage.sparks) {
                    var g = Math.sin(Math.PI * clamp(span, 0, 1));
                    stage.sparks.visible = g > 0.02;
                    stage.sparks.material.opacity = 0.9 * g;
                    stage.sparks.position.copy(stage.float.position);
                    stage.sparks.rotation.y = q * 3;
                    var sc = 0.7 + 0.8 * clamp(span, 0, 1);
                    stage.sparks.scale.set(sc, sc, sc);
                }
            } else if (m.kind === 'slide' && stage.sheet) {
                var dx = ph.a < 0 ? -7 * Math.pow(ph.u, 2.2) : 7 * Math.pow(1 - ph.v, 2.2);
                stage.sheet.position.x = dx;
                stage.sheet.rotation.y = -0.035 * dx;
            } else if (m.kind === 'turn') {
                fold = ph.a < 0 ? smooth01(ph.u) : 1 - arrive(t, m.t0 + 0.04, m.t0 + WM_OUT + 0.3);
                hide = fold > 0.86;
                if (stage.page) {
                    var pt = clamp((t - (m.t0 - 0.32)) / 0.7, 0, 1);
                    stage.page.visible = pt > 0 && pt < 1;
                    stage.page.rotation.z = Math.PI * smooth01(pt);
                }
            }
        }
        return { fold: fold, hide: hide };
    }
    function smooth01(x) { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); }

    function beatAt(t) {
        var k = 0;
        for (var i = 0; i < BEATS.length; i++) if (t >= BEATS[i].t0) k = i;
        return k;
    }
    // 1 while a presenter, clip or intro/end video is on screen: the slide fills the frame.
    function diveAt(t) {
        var d = 0;
        for (var i = 0; i < FLAT.length; i++) {
            var a = +FLAT[i][0], b = +FLAT[i][1];
            var u = Math.min(ease(t, a - 1.1, a - 0.1), 1 - ease(t, b + 0.7, b + 1.7));
            if (u > d) d = u;
        }
        return d;
    }
    // The pop-up card: rises at the start, folds down just before each chapter and rises with it.
    function cardUp(t, dive) {
        var u = arrive(t, 0.2, 1.4);
        for (var i = 1; i < BEATS.length; i++) {
            var b = BEATS[i];
            if (b.kind !== 'chapter') continue;
            if (t >= b.t0 - 0.6 && t < b.t0) u = Math.min(u, 1 - ease(t, b.t0 - 0.6, b.t0 - 0.05));
            else if (t >= b.t0 && t < b.t0 + 1.3) u = Math.min(u, arrive(t, b.t0, b.t0 + 1.2));
        }
        return Math.max(u, dive);
    }
    function animateStage(t, dive, w) {
        w = w || 0;
        var sw = w * w * (3 - 2 * w);
        var wm = animateWorldMove(t);
        animateProps(t);
        stage.wmHide = wm.hide;
        var spin = t * 2.6;
        wheels.forEach(function (w) { w.rotation.z = spin; });
        (stage.cars || []).forEach(function (c) {
            var span = 26, x = ((c.off + t * Math.abs(c.speed)) % span) - span / 2;
            c.g.position.set(c.speed > 0 ? x : -x, 0, c.z);
        });
        if (stage.float) {
            stage.float.position.y = stage.floatY + 0.05 * Math.sin(t * 0.9) + 4.2 * sw;
            stage.float.rotation.z = 0.012 * Math.sin(t * 0.6);
        }
        if (stage.hinge) {
            var u = cardUp(t, dive) * (1 - sw) * (1 - wm.fold * (1 - dive));
            stage.hinge.rotation.x = -(Math.PI / 2) * (1 - u) - stage.lean * u;
        }
        hinges.forEach(function (item) {
            var p = arrive(t, item.delay, item.delay + (item.dur || 1.1));
            var fold = item.decor ? sw : 0;      // decor folds flat and away for a 3D scene
            item.h.rotation.x = -1.25 * (1 - p) * (1 - fold) - (Math.PI / 2) * fold;
            item.h.visible = fold < 0.97;
        });
        (stage.decor || []).forEach(function (d) {
            var k = Math.max(0.001, d.s * (1 - sw));
            d.o.scale.set(k, k, k);
            d.o.visible = sw < 0.999;
        });
    }
    function stageCamera(t, dive, cur) {
        var cam = stage.cam;
        var i = beatAt(t);
        var u = BEATS.length ? ease(t, BEATS[i].t0, BEATS[i].t0 + 1.4) : 1;
        var prev = i > 0 ? i - 1 : i;
        var yaw = stage.yaw0 + lerp(SWAY[prev % SWAY.length], SWAY[i % SWAY.length], u) + 0.025 * Math.sin(t * 0.23) + whipOf(t).yaw;
        var el = stage.el + lerp(NOD[prev % NOD.length], NOD[i % NOD.length], u) + 0.012 * Math.sin(t * 0.17 + 1);
        var D = stage.dist * (1 + 0.025 * Math.sin(t * 0.13));
        var at = stage.at;
        var eye = new T.Vector3(at.x + D * Math.sin(yaw) * Math.cos(el), at.y + D * Math.sin(el), at.z + D * Math.cos(yaw) * Math.cos(el));
        var up = new T.Vector3(0, 1, 0);
        var k = dive * dive * (3 - 2 * dive);
        if (k > 0) {
            // In front of the face, at the distance where it fills the frame.
            pack.scene.updateMatrixWorld(true);
            var f = stage.face;
            var c = f.localToWorld(new T.Vector3(0, 0, 0));
            var n = f.localToWorld(new T.Vector3(0, 0, 1)).sub(c).normalize();
            var fu = f.localToWorld(new T.Vector3(0, 1, 0)).sub(c).normalize();
            var dist = (SH / 2) / Math.tan(cam.fov * Math.PI / 360);
            var feye = c.clone().add(n.multiplyScalar(dist));
            eye.lerp(feye, k);
            at = at.clone().lerp(c, k);
            up.lerp(fu, k).normalize();
        }
        if (cur && stage.spot) {
            // Down to the diorama, with a swoop up through the middle of the move.
            var q = cur.w * cur.w * (3 - 2 * cur.w) * (1 - k);
            var sc = sceneCamera(cur.d, t);
            if (VIEW[2] / VIEW[3] < 16 / 9 - 0.01 && LOOK !== 'model-world') {
                // A box narrower than the frame: stand back so the scene's width still fits.
                // (Model world frames its things for the box's own shape: see stopPose.)
                var back = Math.min(2.2, 0.9 * (16 / 9) / (VIEW[2] / VIEW[3]));
                if (back > 1) sc = { eye: sc.at.clone().add(sc.eye.clone().sub(sc.at).multiplyScalar(back)), at: sc.at };
            }
            // (the backdrop behind a flat slide stands back from where the scene ended: more of the place shows)
            if (BACKDROP.painting && BACK_PULL > 1) sc = { eye: sc.at.clone().add(sc.eye.clone().sub(sc.at).multiplyScalar(BACK_PULL)), at: sc.at };
            eye = eye.clone().lerp(sc.eye, q);
            eye.y += (stage.spot.swoop || 0) * Math.sin(Math.PI * q);
            at = at.clone().lerp(sc.at, q);
            up.lerp(new T.Vector3(0, 1, 0), q).normalize();
        }
        cam.position.copy(eye);
        cam.up.copy(up);
        cam.lookAt(at);
        cam.updateMatrixWorld(true);
        return cam;
    }
    // The CSS transform that lays the 1920x1080 slide on the face's four projected corners.
    function surfaceMatrix(cam, flat) {
        if (flat) return { t: '', show: true };
        var hw = SW / 2, hh = SH / 2;
        var inv = cam.matrixWorldInverse;
        var P = [], bad = false;
        [[-hw, hh], [hw, hh], [hw, -hh], [-hw, -hh]].forEach(function (cr) {
            var v = stage.face.localToWorld(new T.Vector3(cr[0], cr[1], 0));
            if (v.clone().applyMatrix4(inv).z > -cam.near) bad = true;
            v.project(cam);
            P.push([(v.x + 1) * 960, (1 - v.y) * 540]);
        });
        // Seen from behind, edge-on or off screen: nothing to lay the slide on.
        var c = stage.face.localToWorld(new T.Vector3(0, 0, 0));
        var n = stage.face.localToWorld(new T.Vector3(0, 0, 1)).sub(c);
        var area = 0;
        for (var i = 0; i < 4; i++) {
            var a = P[i], b = P[(i + 1) % 4];
            area += a[0] * b[1] - b[0] * a[1];
        }
        area = area / 2;
        if (bad || n.dot(cam.position.clone().sub(c)) <= 0 || area < 0.015 * 1920 * 1080) return { t: '', show: false };
        var x0 = P[0][0], y0 = P[0][1], x1 = P[1][0], y1 = P[1][1], x2 = P[2][0], y2 = P[2][1], x3 = P[3][0], y3 = P[3][1];
        var sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
        var A, B, C, Dd, E, F, G, H;
        if (Math.abs(sx) < 1e-9 && Math.abs(sy) < 1e-9) {
            A = x1 - x0; B = x3 - x0; C = x0; Dd = y1 - y0; E = y3 - y0; F = y0; G = 0; H = 0;
        } else {
            var dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2;
            var den = dx1 * dy2 - dx2 * dy1;
            if (Math.abs(den) < 1e-9) return { t: '', show: false };
            G = (sx * dy2 - dx2 * sy) / den;
            H = (dx1 * sy - sx * dy1) / den;
            A = x1 - x0 + G * x1; B = x3 - x0 + H * x3; C = x0;
            Dd = y1 - y0 + G * y1; E = y3 - y0 + H * y3; F = y0;
        }
        var m = [A / 1920, Dd / 1920, 0, G / 1920, B / 1080, E / 1080, 0, H / 1080, 0, 0, 1, 0, C, F, 0, 1];
        return { t: 'matrix3d(' + m.join(',') + ')', show: true, quad: P };
    }
    // Soft focus at the top and the bottom of the picture. Each strip fades in from its inner edge: with a hard edge
    // (until 2026-12-27) a thing that stood across it was cut in two, sharp above the line and soft under it.
    var BLUR_CV = null, BLUR_FADE = 0.62;
    function stageBlur(ctx, gl, bands, k) {
        if (k >= 0.98) return;
        var K = Math.max(0.25, ctx.canvas.width / 1920);
        if (!BLUR_CV) BLUR_CV = document.createElement('canvas');
        bands.forEach(function (b) {
            var top = b[0] <= 0, pad = Math.round(b[1] * 0.5), h = b[1] + pad, y = top ? 0 : b[0] - pad;
            BLUR_CV.width = Math.round(1920 * K);
            BLUR_CV.height = Math.round(h * K);
            var c = BLUR_CV.getContext('2d');
            c.setTransform(K, 0, 0, K, 0, 0);
            c.filter = 'blur(' + (b[2] * (1 - k) * K).toFixed(1) + 'px)';
            c.drawImage(gl, 0, -y, 1920, 1080);
            c.filter = 'none';
            c.globalCompositeOperation = 'destination-in';
            var g = c.createLinearGradient(0, top ? h : 0, 0, top ? h * (1 - BLUR_FADE) : h * BLUR_FADE);
            g.addColorStop(0, 'rgba(0,0,0,0)');
            g.addColorStop(0.5, 'rgba(0,0,0,0.55)');
            g.addColorStop(1, 'rgba(0,0,0,1)');
            c.fillStyle = g;
            c.fillRect(0, 0, 1920, h);
            c.globalCompositeOperation = 'source-over';
            ctx.drawImage(BLUR_CV, 0, y, 1920, h);
        });
    }
    // Where the 3D view goes in the frame: all of it, or a scene's box (a presenter or a clip
    // in the other half, user 2026-12-03), opening from the whole frame as the camera arrives.
    var VIEW = [0, 0, 1920, 1080];
    function viewAt(cur) {
        var b = cur && cur.d.sc.box;
        if (!b || b.length !== 4) return [0, 0, 1920, 1080];
        var q = smooth01(cur.w);
        return [b[0] * q, b[1] * q, 1920 + (b[2] - 1920) * q, 1080 + (b[3] - 1080) * q];
    }
    // ---- A stylized effect on the 3D picture (user, 2026-12-04: "the cube turn transition just looks
    // like a line moving by - the whole scene should turn like a cube"). The effects style the two
    // slides' elements; a 3D scene's slide is not on screen, so only the effect's overlay showed.
    // Now the 3D picture takes part like a slide: the picture the old scene ended on is a still on
    // a canvas of its own, styled as the outgoing slide is (turned, masked, blurred, flown through),
    // and the live picture is styled as the incoming slide is. The still is that scene's last frame,
    // a function of the time alone, so every render worker draws the same one.
    var S3D_IDS = {};
    (film.scenes || []).forEach(function (sc) { S3D_IDS[sc.id] = 1; });
    // (a slide on the movie screen is a 3D picture too: an effect into or out of it found no picture to act on)
    (CFG.cinema || []).forEach(function (c) { if (c && c.id) S3D_IDS[c.id] = 1; });
    var FXOUT = { el: null, ctx: null, key: null, ok: false, over: null }, FX_VEIL = 0;
    function stageFx(ctx, t) {
        var X = window.XVFx, bg = ctx.canvas, fx = X && X.current;
        FX_VEIL = 0;
        if (!X || !X.styleMedia) return;
        var inn3d = !!(fx && fx.inn && fx.inn.el && S3D_IDS[fx.inn.el.id]);
        var out3d = !!(fx && fx.out && fx.out.el && S3D_IDS[fx.out.el.id]);
        if (!out3d) {
            if (FXOUT.el && FXOUT.el.style.display !== 'none') { X.clearMedia(FXOUT.el); FXOUT.el.style.display = 'none'; }
        } else {
            var o = FXOUT;
            if (!o.el) {
                o.el = document.createElement('canvas');
                o.el.id = 'bg-out';
                o.el.style.cssText = 'position:absolute;left:0;top:0;width:1920px;height:1080px;pointer-events:none';
                o.ctx = o.el.getContext('2d');
            }
            if (o.el.width !== bg.width || o.el.height !== bg.height) { o.el.width = bg.width; o.el.height = bg.height; o.ok = false; }
            // Under the live picture when that one comes in over it; over the stage when a slide comes in.
            if (o.over !== !inn3d || o.el.parentNode !== bg.parentNode) {
                bg.parentNode.insertBefore(o.el, inn3d ? bg : bg.nextSibling);
                o.over = !inn3d;
            }
            var key = fx.inn.t0.toFixed(3);
            if (o.key !== key || !o.ok) {
                o.ctx.setTransform(bg.width / 1920, 0, 0, bg.width / 1920, 0, 0);
                // (after a hidden stretch in a render the old scene ended where the stretch began: runtime.js, s.jn)
                var tOld = (fx.out.jn != null ? fx.out.t1 : fx.inn.t0) - 0.002, cOld = cinemaAt(tOld);
                if (cOld) paintCinema(o.ctx, tOld, cOld); else paintStage(o.ctx, tOld, true);
                o.key = key;
                o.ok = TEX_PENDING === 0;          // (a picture still loading: taken again next frame)
            }
            o.el.style.display = '';
            X.styleMedia(o.el, { t0: -1, t1: fx.inn.t0 }, t, true);
        }
        if (inn3d) X.styleMedia(bg, { t0: fx.inn.t0, t1: 1e9 }, t, true);
        else if (bg.__s3dFx) X.clearMedia(bg);
        bg.__s3dFx = inn3d;
        // The labels and the caption lie flat over the frame: they wait until the picture has settled.
        if (inn3d || out3d) FX_VEIL = 1 - ease(fx.p, 0.8, 0.98);
    }
    // ---- The world behind a flat slide (user, 2026-12-04, of a slide beside its clip on a flat grey frame: "make
    // sure we aren't just using flat grey but the background of the 3D scene for these videos"; then, of a quote
    // card and a picture on the plain grey face: "any background that are solid grey should get the faded scene
    // background we used elsewhere"). Model world: while a slide plays that is not a 3D scene, the frame behind it
    // is not the plain face but the world as it stood when the last 3D scene ended (before the first one: as the
    // first begins), from a little farther back. It is a backdrop: out of focus and a little darker, so the cards,
    // the clip and the picture on it stand out, with no labels, no caption and no cards of its own, and it stands
    // still. Where the slide's own words lie straight on the background (no card behind them) it is much darker,
    // so the words read as they did on the dark face. The picture is a function of the times alone (every render
    // worker draws the same one); it is drawn once and kept.
    // (darker under cards than it was, 0.22: user, 2026-12-08, of a slide's cards on the blurred scene: "darken the
    // background a bit more so the graphics on top stand out more")
    var BACK_DIM = 0.42, BACK_DIM_DEEP = 0.7, BACK_BLUR = 6, BACK_OVER = 0.03, BACK_PULL = 1.6;
    var BACK_LEVEL = 0.27, BACK_LEVEL_DEEP = 0.17;      // how light the bright parts of the backdrop may be (0 black, 1 white)
    var BACKDROP = { key: '', ok: false, raw: null, el: null, painting: false };
    // How light the picture's bright parts are: the level 80% of it lies under (0..1), from a small copy.
    var levelCv = null;
    function backdropLevel(cv) {
        try {
            if (!levelCv) { levelCv = document.createElement('canvas'); levelCv.width = 64; levelCv.height = 36; }
            var g = levelCv.getContext('2d', { willReadFrequently: true });
            g.setTransform(1, 0, 0, 1, 0, 0);
            g.drawImage(cv, 0, 0, 64, 36);
            var d = g.getImageData(0, 0, 64, 36).data, hist = new Array(64).fill(0), n = d.length / 4, i, acc = 0;
            for (i = 0; i < d.length; i += 4) hist[Math.min(63, ((0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]) / 255 * 64) | 0)]++;
            for (i = 0; i < 64; i++) { acc += hist[i]; if (acc >= n * 0.8) return (i + 1) / 64; }
        } catch (e) { /* a canvas that cannot be read: the fixed veil */ }
        return 0;
    }
    function backdropAt(t) {
        if (LOOK !== 'model-world' || !dioramas.length || !window.__xvBackdropFor) return null;
        var on = window.__xvBackdropFor(t);                 // (runtime.js: the flat slide on screen, and how its words lie)
        if (!on) return null;
        var prev = null, next = null;
        dioramas.forEach(function (d) {
            var a = d.cutIn != null ? d.cutIn : d.sc.t0, b = d.cutOut != null ? d.cutOut : d.sc.t1;
            if (b <= t + 0.001 && (!prev || b > prev.b)) prev = { d: d, b: b };
            if (a > t - 0.001 && (!next || a < next.a)) next = { d: d, a: a };
        });
        if (prev) return { t: prev.b - 0.05, id: prev.d.sc.id, deep: !!on.deep };
        return next ? { t: next.a + 0.05, id: next.d.sc.id, deep: !!on.deep } : null;
    }
    function backdropPicture(bg, back) {
        var B = BACKDROP, key = back.t.toFixed(3) + '@' + bg.width + 'x' + bg.height;
        if (!B.el) { B.raw = document.createElement('canvas'); B.el = document.createElement('canvas'); B.deep = document.createElement('canvas'); }
        if (B.key !== key || !B.ok) {
            [B.raw, B.el, B.deep].forEach(function (c) { if (c.width !== bg.width || c.height !== bg.height) { c.width = bg.width; c.height = bg.height; } });
            var k = bg.width / 1920, rc = B.raw.getContext('2d');
            rc.setTransform(k, 0, 0, k, 0, 0);
            B.painting = true;
            try { paintStageAt(rc, back.t, true); } finally { B.painting = false; }
            // The same darkness whatever the world looks like (user, 2026-12-14, of a slide on a pale studio and
            // data-hall floor: "the background is still too light so the text doesn't stand out ... we need to make
            // sure that the background is consistent in its darkness ... make that check every time there is going
            // to be content over the top of it"). One fixed veil left a white floor mid grey and a night scene
            // nearly black. The picture's bright parts are measured (the level 80% of it lies under) and the veil
            // is as strong as it takes to bring them down to BACK_LEVEL (BACK_LEVEL_DEEP under bare words); never
            // weaker than the veil was.
            var lum = backdropLevel(B.raw);
            var veil = function (base, level) {
                var dark = 0.085;                       // (the veil's own colour, as a level)
                return lum > level + 0.01 ? clamp((lum - level) / (lum - dark), base, 0.93) : base;
            };
            B.veil = [veil(BACK_DIM, BACK_LEVEL), veil(BACK_DIM_DEEP, BACK_LEVEL_DEEP)];
            // Out of focus: drawn a little larger than the frame, so the blur has picture to take from at the edges.
            [[B.el, B.veil[0]], [B.deep, B.veil[1]]].forEach(function (pair) {
                var c2 = pair[0].getContext('2d');
                c2.setTransform(1, 0, 0, 1, 0, 0);
                c2.filter = 'blur(' + (BACK_BLUR * k).toFixed(1) + 'px)';
                var ox = bg.width * BACK_OVER, oy = bg.height * BACK_OVER;
                c2.drawImage(B.raw, -ox, -oy, bg.width + 2 * ox, bg.height + 2 * oy);
                c2.filter = 'none';
                c2.fillStyle = 'rgba(20,23,28,' + pair[1].toFixed(3) + ')';
                c2.fillRect(0, 0, bg.width, bg.height);
            });
            B.key = key;
            B.ok = TEX_PENDING === 0;              // (a picture still loading: taken again next frame)
        }
        return back.deep ? B.deep : B.el;
    }
    function paintStage(ctx, t, still) {
        var back = !(dioramas.length && sceneState(t)) ? backdropAt(t) : null;
        // (the backdrop's picture first: painting it sets the labels as they were then, and the frame's own paint
        // below puts them, the slide's surface and the readout back as they are now)
        var pic = back ? backdropPicture(ctx.canvas, back) : null;
        paintStageAt(ctx, t, still);
        // 🧱 a 2D surface (surface.js): a flat slide sits on the surface, not on the faded world or the plain face
        var surf = window.XVSurface && window.XVSurface.canvas;
        if (surf && !(dioramas.length && sceneState(t)) && window.__xvBackdropFor && window.__xvBackdropFor(t)) {
            ctx.drawImage(surf, 0, 0, 1920, 1080);
            window.__review.backdrop = 'surface';
            return;
        }
        if (!pic) return;
        ctx.drawImage(pic, 0, 0, 1920, 1080);
        window.__review.backdrop = back.id;
        window.__review.backdropVeil = BACKDROP.veil || null;
        window.__review.backdropDeep = !!back.deep;
    }
    // ---- Warm-up (the preview, while it is paused). The first time a 3D scene is drawn, its models' pictures
    // go to the graphics card and its shaders are built: the picture stops for a moment as the scene starts.
    // The layout check used to draw every scene after each reload (and held the page for seconds); it no
    // longer draws. So the page draws each scene once here, off screen, one per call, the scene after the
    // playhead first. Returns 'more' (one was drawn: draw the live frame again), 'wait' or 'done'.
    var WARMED = {}, warmCv = null;
    window.__s3dWarm = function (t) {
        if (!STAGE) return 'done';
        if (!pack || TEX_PENDING) return 'wait';        // (not drawn once yet, or a picture still loading)
        var todo = [];
        dioramas.forEach(function (d) {
            if (WARMED['s:' + d.sc.id]) return;
            var a = d.cutIn != null ? d.cutIn : d.sc.t0, b = d.cutOut != null ? d.cutOut : d.sc.t1;
            todo.push({ key: 's:' + d.sc.id, t0: a, at: Math.max(a + 0.05, b - 0.1), cine: null });     // its end: all of it has come in
        });
        CINEMAS.forEach(function (c) {
            if (c && c.id && !WARMED['c:' + c.id]) todo.push({ key: 'c:' + c.id, t0: +c.t0, at: (+c.t0 + +c.t1) / 2, cine: c });
        });
        if (!todo.length) return 'done';
        todo.sort(function (x, y) { return (x.t0 >= t ? x.t0 - t : 1e6 + x.t0) - (y.t0 >= t ? y.t0 - t : 1e6 + y.t0); });
        var w = todo[0];
        WARMED[w.key] = 1;
        if (!warmCv) { warmCv = document.createElement('canvas'); warmCv.width = 64; warmCv.height = 36; }
        var c2 = warmCv.getContext('2d');
        c2.setTransform(64 / 1920, 0, 0, 64 / 1920, 0, 0);
        if (w.cine) paintCinema(c2, w.at, w.cine); else paintStageAt(c2, w.at, true);
        return 'more';
    };
    function paintStageAt(ctx, t, still) {
        // Beside a 3D scene that plays in a box (a clip or the presenter has the other half) the frame is that
        // same world out of focus, not a plain colour (user, 2026-12-04: "any background that are solid grey
        // should get the faded scene background"). Its picture is made first: making it draws another frame.
        var around = null;
        if (LOOK === 'model-world' && !BACKDROP.painting && dioramas.length && ctx.canvas.width >= 640) {
            var c0 = sceneState(t), v0 = c0 ? viewAt(c0) : null;
            if (v0 && (v0[2] < 1919 || v0[3] < 1079)) {
                var e0 = c0.d.cutOut != null ? c0.d.cutOut : c0.d.sc.t1;
                around = backdropPicture(ctx.canvas, { t: e0 - 0.05, id: c0.d.sc.id, deep: false });
            }
        }
        var dive = diveAt(t);
        var cur = dioramas.length ? sceneState(t) : null;
        if (cur) dive *= 1 - smooth01(cur.w);       // a 3D scene keeps the world: no dive into the slide
        // (a backdrop is the whole frame, also where its scene played in a box beside the presenter or a clip)
        VIEW = BACKDROP.painting ? [0, 0, 1920, 1080] : viewAt(cur);
        var boxed = VIEW[2] < 1919 || VIEW[3] < 1079;
        if (MW_SITE) MW_SITE.visible = !(cur && cur.w > 0.5 && cur.d.sc.setting && cur.d.sc.setting !== 'site');
        setWorld(cur, t);
        if (LOOK === 'model-world' && cur && pack.key) {
            var mx = cur.d.place ? placeMix(cur, t) : null;
            var cp = mx && mx.a ? mx.a.pos.clone().lerp(mx.b.pos, mx.u) : cur.d.root.position;
            pack.key.position.set(cp.x - 6, cp.y + 12, cp.z + 7);
            pack.key.target.position.copy(cp);
            pack.key.target.updateMatrixWorld();
        }
        animateStage(t, dive, cur ? cur.w * (1 - dive) : 0);
        animateDioramas(t, cur);
        showPlaces();
        if (LOOK === 'model-world') animateWorld(t, cur);
        var cam = stageCamera(t, dive, cur);
        var rw = Math.max(2, Math.round(VIEW[2])), rh = Math.max(2, Math.round(VIEW[3]));
        if (boxed) {
            cam.aspect = rw / rh;
            cam.updateProjectionMatrix();
            pack.renderer.setViewport(0, 1080 - rh, rw, rh);
            pack.renderer.setScissor(0, 1080 - rh, rw, rh);
            pack.renderer.setScissorTest(true);
        }
        pack.renderer.render(pack.scene, cam);
        if (boxed) {
            pack.renderer.setScissorTest(false);
            pack.renderer.setViewport(0, 0, 1920, 1080);
            cam.aspect = 1920 / 1080;
            cam.updateProjectionMatrix();
        }
        ctx.fillStyle = STAGE_BG[LOOK] || '#000';
        ctx.fillRect(0, 0, 1920, 1080);
        if (around && boxed) ctx.drawImage(around, 0, 0, 1920, 1080);
        var wb = whipOf(t).blur;
        if (boxed) {
            // The scene in its box, with the stage's colour around it (a presenter's half is
            // cut out of the page afterwards; parts in small spots float on top).
            ctx.save();
            ctx.beginPath();
            var R = 18 * smooth01(cur ? cur.w : 0), X = VIEW[0], Y = VIEW[1];
            if (ctx.roundRect) ctx.roundRect(X, Y, VIEW[2], VIEW[3], R); else ctx.rect(X, Y, VIEW[2], VIEW[3]);
            ctx.clip();
            ctx.drawImage(pack.gl, 0, 0, rw, rh, X, Y, VIEW[2], VIEW[3]);
            ctx.restore();
        } else if (wb > 0.03) {
            // A whip pan: the frame smears sideways.
            var n = 9, reach = 70 * wb;
            ctx.globalAlpha = 1;
            ctx.drawImage(pack.gl, 0, 0, 1920, 1080);
            for (var k = 0; k < n; k++) {
                ctx.globalAlpha = 0.22;
                ctx.drawImage(pack.gl, (k / (n - 1) - 0.5) * 2 * reach, 0, 1920, 1080);
            }
            ctx.globalAlpha = 1;
        } else {
            ctx.drawImage(pack.gl, 0, 0, 1920, 1080);
        }
        // The depth-of-field bands copy the whole frame: not while the scene is in a box.
        if (LOOK === 'tilt' && !boxed) stageBlur(ctx, pack.gl, [[0, 110, 16], [930, 150, 22]], dive);
        if (LOOK === 'tabletop' && !boxed) stageBlur(ctx, pack.gl, [[0, 70, 8], [1010, 70, 10]], dive);
        if (LOOK === 'model-world') {
            // (no soft edges while the camera reads an article page: they blurred its top and bottom lines)
            if (!boxed) stageBlur(ctx, pack.gl, [[0, 120, 7], [960, 120, 9]], Math.max(dive, cur ? readShare(cur.d, t) : 0));
            updateModelCorner(t, dive);
        }
        var m = surfaceMatrix(cam, dive >= 0.999);
        surfaceT = m.t;
        surfaceShow = m.show && !stage.wmHide;
        surfaceBlur = wb > 0.03 ? 34 * wb : 0;
        if (dioramas.length) updateOverlays(cam, t, cur);
        window.__review = { t: t, look: LOOK, mode: 'stage', dive: Math.round(dive * 1000) / 1000, quad: m.quad || null,
                            scene: cur ? cur.d.sc.id : '', sw: cur ? Math.round(cur.w * 1000) / 1000 : 0,
                            move: (worldMoveAt(t) || {}).kind || '', props: propItems.length,
                            shown: dioramas.filter(function (d) { return d.root.visible; }).map(function (d) { return d.sc.id; }) };
    }
    // Overlays that sit on the slides (article sheets, spoken underlines, demo
    // placeholders) go onto the surface with them.
    function surface() {
        if (surfaceEl) return surfaceEl;
        surfaceEl = document.getElementById('surface');
        if (!surfaceEl) return null;
        ['article-layer', 'emphasis-ink'].forEach(function (id) {
            var e = document.getElementById(id);
            if (e && e.parentNode !== surfaceEl) surfaceEl.appendChild(e);
        });
        Array.prototype.forEach.call(document.querySelectorAll('#stage > .sc-demo, #stage > .sc-mockup'), function (e) { surfaceEl.appendChild(e); });
        return surfaceEl;
    }
    if (STAGE) {
        window.XVBoard.unplace = function () {
            var s = surface();
            if (s) s.style.transform = '';
        };
        window.XVBoard.place = function () {
            var s = surface();
            if (!s) return;
            var hold = !!window.XVBoard.hold;
            s.style.transform = hold ? '' : surfaceT;
            s.style.visibility = hold || surfaceShow ? '' : 'hidden';
            s.style.filter = !hold && surfaceBlur > 0.3 ? 'blur(' + surfaceBlur.toFixed(1) + 'px)' : '';
        };
    }

    // ---- 🎦 The movie screen (user, 2026-12-04: "put the article, clip, presenter, or image on a movie
    // screen just off center with 3D elements around it like people watching"). An indoor theatre, a
    // drive-in with a row of cars, the screen on the scene's own plate in a truss frame: each was
    // turned down in turn ("The people need to be more realistic, remove the cars ... There will be
    // only around 6 people standing and watching from the sides a bit"; "the movie screen looks like
    // a monitor and it should be more like those outdoor movie screens"). Then the user sent a
    // picture: "for the movie screen I want the scene to look like this but have the screen be a bit
    // bigger": a big black-framed outdoor screen on top of a black shipping container, on a paved
    // square between brick buildings, under a blue sky with clouds.
    // So that is the scene. The screen faces the camera, so it is exactly the spot's rectangle (the
    // part shows there as in any spot), and it is larger in the frame than in that picture. The
    // camera stands at a watcher's eye height with its lens shifted up (its horizon lies at the
    // screen's bottom edge), so the container under the screen is whole and upright lines stay
    // upright. Six people stand on the square in front of the container, toward its two sides,
    // turned to the screen; everyone is shorter than the camera's eye, so no head reaches the picture.
    var CINEMAS = CFG.cinema || [], cine = null;
    function cinemaAt(t) {
        for (var i = 0; i < CINEMAS.length; i++) if (t >= +CINEMAS[i].t0 && t < +CINEMAS[i].t1) return CINEMAS[i];
        return null;
    }
    var SCR_EYE = 1.92, SCR_FOV = 34;             // the camera: its eye over the square (taller than every watcher); its lens
    var SCR_BASE = 132;                           // how far under the screen's bottom edge the container's foot shows, in pixels
    function buildCinema(box) {
        var G = SCR_EYE, th = Math.tan(SCR_FOV * Math.PI / 360);
        var L = box[0], Tp = box[1], R = box[0] + box[2], B = box[1] + box[3];
        // The horizon is the row of the screen's bottom edge (the camera's eye is level with the
        // container's top); the square at the screen's foot then shows SCR_BASE pixels lower.
        var H0 = B + 8, Z = G * 540 / (SCR_BASE * th), k = Z * th / 540;       // k: world units per pixel on the screen's plane
        var sc = new T.Scene(), r = seeded(1895);
        var FULL = 2 * H0, cam = new T.PerspectiveCamera(2 * Math.atan(th * FULL / 1080) * 180 / Math.PI, 1920 / FULL, 0.5, 900);
        cam.setViewOffset(1920, FULL, 0, 0, 1920, 1080);        // the top of a taller frame: a lens shifted up, nothing tilted
        cam.position.set(0, 0, 0);
        cam.lookAt(0, 0, -1);
        var px = function (x) { return (x - 960) * k; }, py = function (y) { return (H0 - y) * k; };
        var cx = px((L + R) / 2), cy = py((Tp + B) / 2), w = box[2] * k, h = box[3] * k;
        // The square is flat, G under the camera: the x on it, at distance d, that shows at pixel column
        // `col`; and the frame row where a point `up` over the square at distance d shows.
        var xAt = function (d, col) { return (col - 960) / 540 * d * th; };
        var rowOf = function (d, up) { return H0 + (G - up) / (d * th) * 540; };
        var part = function (geo, hex, x, y, z, parent, rough, metal) {
            var m = setMesh(geo, hex, rough == null ? 0.82 : rough, metal || 0);
            m.position.set(x, y, z);
            m.castShadow = true;
            parent.add(m);
            return m;
        };
        var add = function (mesh, x, y, z) { mesh.position.set(x, y, z); sc.add(mesh); return mesh; };
        var tiled = function (tex, rx, ry) { tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(rx, ry); if (pack && pack.renderer) tex.anisotropy = pack.renderer.capabilities.getMaxAnisotropy(); return tex; };
        // Daylight: the sun high on the left (it casts the shadows), the blue sky's fill, the square's bounce.
        var sun = new T.DirectionalLight(0xfff2dc, 2.6);
        sun.position.set(-26, 44, 12);
        sun.target.position.set(0, -G, -Z * 0.6);
        sun.castShadow = true;
        sun.shadow.mapSize.set(2048, 2048);
        ['left', 'right', 'top', 'bottom'].forEach(function (q) { sun.shadow.camera[q] = q === 'left' || q === 'bottom' ? -24 : 24; });
        sun.shadow.camera.near = 1;
        sun.shadow.camera.far = 140;
        sun.shadow.bias = -0.0006;
        if ('normalBias' in sun.shadow) sun.shadow.normalBias = 0.03;
        sc.add(sun);
        sc.add(sun.target);
        sc.add(new T.HemisphereLight(0xbcd9ff, 0x8f8a82, 0.62));
        sc.add(new T.AmbientLight(0xffffff, 0.08));
        // The sky: deep blue overhead, paler to the horizon, a few white clouds.
        sc.background = setColor('#5a9be0');
        var sky = new T.Mesh(new T.PlaneGeometry(1600, 520), new T.MeshBasicMaterial({ toneMapped: false, map: texCanvas(1024, 512, function (g, W, H) {
            var q = g.createLinearGradient(0, 0, 0, H);
            q.addColorStop(0, '#2f7fd8'); q.addColorStop(0.55, '#5fa3e6'); q.addColorStop(1, '#a9d0f2');
            g.fillStyle = q; g.fillRect(0, 0, W, H);
            var rc = seeded(77);
            // (three of them where the sky shows beside the screen's top left, the rest wherever)
            var set = [[300, 128, 9], [326, 186, 7], [282, 236, 6]];
            for (var c = 0; c < 9; c++) {
                var fixed = set[c], x0 = fixed ? fixed[0] : rc() * W, y0 = fixed ? fixed[1] : 60 + rc() * H * 0.6,
                    n = 9 + Math.floor(rc() * 8), big = fixed ? fixed[2] : 13 + rc() * 17;
                for (var i = 0; i < n; i++) {
                    var bx = x0 + (rc() - 0.5) * big * 5.5, by = y0 + (rc() - 0.5) * big * 0.8, br = big * (0.5 + rc() * 0.7);
                    var cg = g.createRadialGradient(bx, by - br * 0.2, br * 0.1, bx, by, br);
                    cg.addColorStop(0, 'rgba(255,255,255,0.92)'); cg.addColorStop(0.6, 'rgba(248,251,255,0.5)'); cg.addColorStop(1, 'rgba(240,246,255,0)');
                    g.fillStyle = cg; g.beginPath(); g.arc(bx, by, br, 0, TAU2); g.fill();
                }
            }
        }) }));
        sky.position.set(0, 180, -700);
        sc.add(sky);
        // Stone and brick that look like stone and brick (user, 2026-12-04: "give the ground (stone) and the wall
        // (bricks) more realistic texture"; they were flat rectangles of one tone each). Each surface is two
        // pictures drawn together from the same layout: its colours (every stone and every brick its own tone,
        // mottled, pitted, worn at the edges, stained) and its relief (joints lie deeper, faces are rough), so
        // the sun picks out every joint.
        var relief = function (cv) { var t2 = new T.CanvasTexture(cv); t2.needsUpdate = true; return t2; };
        var grit = function (g, rc, x, y, w, h, n, lo, hi, light, dark) {       // specks inside one stone or brick
            for (var q = 0; q < n; q++) {
                g.fillStyle = rc() < 0.5 ? light : dark;
                var sz = lo + rc() * (hi - lo);
                g.fillRect(x + rc() * (w - sz), y + rc() * (h - sz), sz, sz * (0.6 + rc() * 0.8));
            }
        };
        // The square: flagstones in courses, each slab its own width and its own grey, sand in the joints.
        var paveBump = document.createElement('canvas');
        paveBump.width = paveBump.height = 1024;
        var paveTex = texCanvas(1024, 1024, function (g, W, H) {
            var rc = seeded(31), b = paveBump.getContext('2d'), rows = 8, rh = H / rows, x, j, n;
            g.fillStyle = '#4c4944'; g.fillRect(0, 0, W, H);                   // the joints: dark, sandy
            b.fillStyle = '#3a3a3a'; b.fillRect(0, 0, W, H);
            grit(g, rc, 0, 0, W, H, 2600, 1, 3, 'rgba(150,140,120,0.35)', 'rgba(20,18,16,0.3)');
            for (j = 0; j < rows; j++) {
                x = -rc() * 90;
                while (x < W) {
                    var sw = 96 + Math.floor(rc() * 110), gap = 4 + rc() * 2.5;
                    var v = 126 + Math.floor(rc() * 46), warm = Math.floor(rc() * 12) - 3, x0 = x + gap / 2, y0 = j * rh + gap / 2, w2 = sw - gap, h2 = rh - gap;
                    // (drawn again one tile to the left where it runs off the right edge, so the tile repeats without a seam)
                    for (n = 0; n < 2; n++) {
                        var xa = x0 - n * W;
                        if (n && x0 + w2 <= W) break;
                        var lg = g.createLinearGradient(xa, y0, xa + w2 * 0.3, y0 + h2);
                        lg.addColorStop(0, 'rgb(' + (v + 8 + warm) + ',' + (v + 6) + ',' + (v + 1 - warm) + ')');
                        lg.addColorStop(1, 'rgb(' + (v - 10 + warm) + ',' + (v - 12) + ',' + (v - 16 - warm) + ')');
                        g.fillStyle = lg; g.fillRect(xa, y0, w2, h2);
                        g.save(); g.beginPath(); g.rect(xa, y0, w2, h2); g.clip();
                        grit(g, rc, xa, y0, w2, h2, 150, 1, 3.5, 'rgba(255,255,255,0.10)', 'rgba(30,28,26,0.13)');
                        if (rc() < 0.3) {                                      // a damp or a dirty patch
                            var pg = g.createRadialGradient(xa + w2 * rc(), y0 + h2 * rc(), 4, xa + w2 * 0.5, y0 + h2 * 0.5, w2 * 0.7);
                            pg.addColorStop(0, 'rgba(40,36,32,0.22)'); pg.addColorStop(1, 'rgba(40,36,32,0)');
                            g.fillStyle = pg; g.fillRect(xa, y0, w2, h2);
                        }
                        if (rc() < 0.12) {                                     // a hairline crack
                            g.strokeStyle = 'rgba(30,28,26,0.5)'; g.lineWidth = 1.2;
                            g.beginPath(); g.moveTo(xa + w2 * rc(), y0);
                            g.lineTo(xa + w2 * (0.3 + rc() * 0.4), y0 + h2 * 0.5); g.lineTo(xa + w2 * rc(), y0 + h2); g.stroke();
                        }
                        g.restore();
                        g.strokeStyle = 'rgba(255,255,255,0.10)'; g.lineWidth = 1.5;               // the lit edge
                        g.beginPath(); g.moveTo(xa, y0 + h2); g.lineTo(xa, y0); g.lineTo(xa + w2, y0); g.stroke();
                        var hv = 150 + Math.floor(rc() * 50);
                        b.fillStyle = 'rgb(' + hv + ',' + hv + ',' + hv + ')'; b.fillRect(xa + 1, y0 + 1, w2 - 2, h2 - 2);
                        grit(b, rc, xa + 1, y0 + 1, w2 - 2, h2 - 2, 90, 1.5, 4, 'rgba(255,255,255,0.14)', 'rgba(0,0,0,0.16)');
                    }
                    x += sw;
                }
            }
        });
        var square = new T.Mesh(new T.PlaneGeometry(520, 520), new T.MeshStandardMaterial({
            map: tiled(paveTex, 520 / 4.8, 520 / 4.8), bumpMap: tiled(relief(paveBump), 520 / 4.8, 520 / 4.8), bumpScale: 0.9, roughness: 0.93 }));
        square.rotation.x = -Math.PI / 2;
        square.position.set(0, -G, -200);
        square.receiveShadow = true;
        sc.add(square);
        // Brick, in running bond; two tones for the two buildings.
        // A wall's bricks: 3 m of wall to a tile (12 bricks by 40 courses). Each brick has its own tone (most near the
        // base colour, some burnt dark, some pale), its face mottled and pitted, its edges a little uneven; the mortar
        // is sandy and lies deeper. Returns {map, bump}.
        var brick = function (base, mortar) {
            var bump = document.createElement('canvas');
            bump.width = bump.height = 1024;
            var map = texCanvas(1024, 1024, function (g, W, H) {
                var rc = seeded(base.charCodeAt(1) * 7 + 3), b = bump.getContext('2d'), rows = 40, bh = H / rows, bw = W / 12, c0 = new T.Color(base), n;
                g.fillStyle = mortar; g.fillRect(0, 0, W, H);
                b.fillStyle = '#404040'; b.fillRect(0, 0, W, H);
                grit(g, rc, 0, 0, W, H, 5200, 1, 2.6, 'rgba(255,250,240,0.22)', 'rgba(60,52,44,0.25)');
                for (var j = 0; j < rows; j++) for (var i = 0; i < 13; i++) {
                    var roll = rc(), kk = roll < 0.07 ? 0.64 + rc() * 0.12 : roll > 0.96 ? 1.1 + rc() * 0.1 : 0.86 + rc() * 0.24;
                    var hue = (rc() - 0.5) * 0.09, x0 = i * bw - (j % 2 ? bw / 2 : 0) + 1.5 + rc() * 1.2, y0 = j * bh + 1.4 + rc() * 0.8;
                    var w2 = bw - 3.4 - rc() * 1.4, h2 = bh - 3 - rc() * 0.9;
                    var cr = Math.round(clamp(c0.r * kk * (1 + hue), 0, 1) * 255), cgn = Math.round(clamp(c0.g * kk * (1 - hue * 0.6), 0, 1) * 255), cb = Math.round(clamp(c0.b * kk * (1 - hue), 0, 1) * 255);
                    for (n = 0; n < 2; n++) {                                   // (again at the left where it runs off the right edge)
                        var xa = x0 + (n ? W : 0);
                        if (n && x0 >= 0) break;
                        g.fillStyle = 'rgb(' + cr + ',' + cgn + ',' + cb + ')'; g.fillRect(xa, y0, w2, h2);
                        g.save(); g.beginPath(); g.rect(xa, y0, w2, h2); g.clip();
                        grit(g, rc, xa, y0, w2, h2, 26, 1, 3, 'rgba(255,225,200,0.13)', 'rgba(30,14,8,0.18)');
                        g.fillStyle = 'rgba(0,0,0,0.13)'; g.fillRect(xa, y0 + h2 - 2.2, w2, 2.2);          // its shaded lower edge
                        g.fillStyle = 'rgba(255,240,225,0.10)'; g.fillRect(xa, y0, w2, 1.6);               // its lit upper edge
                        g.restore();
                        var hv = 170 + Math.floor(rc() * 46);
                        b.fillStyle = 'rgb(' + hv + ',' + hv + ',' + hv + ')'; b.fillRect(xa + 0.6, y0 + 0.6, w2 - 1.2, h2 - 1.2);
                        grit(b, rc, xa, y0, w2, h2, 10, 1.5, 3.5, 'rgba(255,255,255,0.12)', 'rgba(0,0,0,0.2)');
                    }
                }
                // Weather: a few faint streaks down the wall, darker and paler.
                for (var q = 0; q < 14; q++) {
                    var sx = rc() * W, sw2 = 14 + rc() * 60, sg = g.createLinearGradient(sx, 0, sx + sw2, 0), tone = rc() < 0.6 ? '35,26,20' : '235,225,210';
                    sg.addColorStop(0, 'rgba(' + tone + ',0)'); sg.addColorStop(0.5, 'rgba(' + tone + ',' + (0.05 + rc() * 0.07).toFixed(3) + ')'); sg.addColorStop(1, 'rgba(' + tone + ',0)');
                    g.fillStyle = sg; g.fillRect(sx, 0, sw2, H);
                }
            });
            return { map: map, bump: relief(bump) };
        };
        var wall = function (wd, ht, dp, tex, x, z) {            // a building: a brick box standing on the square, its front at z
            var mk = function (rx, ry) {
                var t2 = tex.map.clone(), b2 = tex.bump.clone();
                t2.needsUpdate = true; b2.needsUpdate = true;
                return new T.MeshStandardMaterial({ map: tiled(t2, rx, ry), bumpMap: tiled(b2, rx, ry), bumpScale: 0.7, roughness: 0.9 });
            };
            var front = mk(wd / 3, ht / 3), side = mk(dp / 3, ht / 3), top = new T.MeshStandardMaterial({ color: setColor('#3a3532'), roughness: 0.9 });
            var m = new T.Mesh(new T.BoxGeometry(wd, ht, dp), [side, side, top, top, front, front]);
            m.position.set(x, -G + ht / 2, z - dp / 2);
            m.castShadow = true;
            m.receiveShadow = true;
            sc.add(m);
            return m;
        };
        var RED = brick('#9a4a36', '#b9aa9c'), BROWN = brick('#6f4233', '#a3978c');
        var zB = -Z - 3.5;                                      // the buildings' fronts stand a little behind the screen
        // At the right: the tall red-brick house, its curved gable, a window, a wooden balcony, an arched door.
        var hx = px(R) + 4.6, hw = 16, hh = (Tp < 140 ? py(-150) : py(Tp - 150)) + G;
        wall(hw, hh, 14, RED, hx + hw / 2 - 5.2, zB);
        add(setMesh(new T.BoxGeometry(hw + 0.5, 0.45, 14.5), '#2e2a28', 0.8), hx + hw / 2 - 5.2, -G + hh + 0.2, zB - 7);
        var win = function (x, y, ww, wh) {
            add(setMesh(new T.BoxGeometry(ww + 0.35, wh + 0.35, 0.2), '#d9d2c4', 0.8), x, y, zB + 0.06).castShadow = true;
            add(new T.Mesh(new T.PlaneGeometry(ww, wh), new T.MeshStandardMaterial({ color: setColor('#1b2733'), roughness: 0.15, metalness: 0.6 })), x, y, zB + 0.18);
            add(setMesh(new T.BoxGeometry(0.1, wh, 0.05), '#d9d2c4', 0.8), x, y, zB + 0.2);
            add(setMesh(new T.BoxGeometry(ww, 0.1, 0.05), '#d9d2c4', 0.8), x, y, zB + 0.2);
        };
        var bx0 = px(R) + (1920 - R) * k * 0.62;                 // the middle of what shows of the house beside the screen
        win(bx0, py(Tp + 190), 1.5, 2.3);
        // The balcony: a wooden box on brackets, with balusters.
        var by0 = py(Tp + 455);
        add(setMesh(new T.BoxGeometry(2.6, 0.16, 1.5), '#b9925a', 0.75), bx0, by0, zB + 0.75).castShadow = true;
        add(setMesh(new T.BoxGeometry(2.6, 0.12, 0.1), '#c9a36a', 0.7), bx0, by0 + 1.15, zB + 1.45).castShadow = true;
        for (var bi = 0; bi <= 12; bi++) add(setMesh(new T.BoxGeometry(0.07, 1.1, 0.07), '#c9a36a', 0.75), bx0 - 1.25 + bi * 2.5 / 12, by0 + 0.6, zB + 1.45).castShadow = true;
        [-1.25, 1.25].forEach(function (sx) {
            add(setMesh(new T.BoxGeometry(0.08, 1.2, 1.5), '#c9a36a', 0.75), bx0 + sx, by0 + 0.6, zB + 0.75).castShadow = true;
            var br = add(setMesh(new T.BoxGeometry(0.09, 1.7, 0.09), '#2a2725', 0.6, 0.4), bx0 + sx * 0.8, by0 - 0.7, zB + 0.55);
            br.rotation.x = -0.72;
        });
        // The door: a dark arch in the wall.
        var door = new T.Shape();
        door.moveTo(-0.85, 0); door.lineTo(-0.85, 2.3); door.absarc(0, 2.3, 0.85, Math.PI, 0, true); door.lineTo(0.85, 0); door.closePath();
        add(new T.Mesh(new T.ShapeGeometry(door, 16), new T.MeshStandardMaterial({ color: setColor('#17120f'), roughness: 0.9 })), bx0 + 0.6, -G, zB + 0.04);
        // At the left: the lower, darker building with a flat roof and a metal awning; one more behind it.
        var lx1 = px(L) + 1.2, lh = py(Tp + 300) + G;
        wall(40, lh, 12, BROWN, lx1 - 20, zB);
        add(setMesh(new T.BoxGeometry(40.4, 0.4, 12.4), '#24211f', 0.8), lx1 - 20, -G + lh + 0.18, zB - 6);
        wall(14, lh * 1.22, 10, brick('#8c8780', '#a8a39b'), lx1 - 30, zB - 13);
        var aw = add(setMesh(new T.BoxGeometry(5.2, 0.14, 1.8), '#3b4046', 0.5, 0.5), px(L) - (L * k) * 0.62, -G + 3.4, zB + 0.85);
        aw.rotation.x = 0.16;
        aw.castShadow = true;
        // ---- The screen: a black LED wall in a thick frame, on top of a black shipping container.
        // Its dark face is what shows before the picture, and beside a narrow one.
        add(new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: 0x020308 })), cx, cy, -Z);
        var f = 15 * k, black = '#101114';
        [[cx, py(Tp) + f / 2, w + 2 * f, f], [cx, py(B) - f / 2, w + 2 * f, f], [px(L) - f / 2, cy, f, h], [px(R) + f / 2, cy, f, h]].forEach(function (q) {
            add(setMesh(new T.BoxGeometry(q[2], q[3], 0.5), black, 0.45, 0.3), q[0], q[1], -Z + 0.1).castShadow = true;
        });
        add(setMesh(new T.BoxGeometry(w + 2 * f, h + 2 * f, 1.2), '#16171b', 0.6, 0.2), cx, cy, -Z - 0.62).castShadow = true;
        // The container: as wide as the screen, from the square up to the screen's frame, its sides corrugated.
        var cTop = py(B) - f, cH = cTop + G, cW = w + 2 * f, cD = 2.6;
        add(setMesh(new T.BoxGeometry(cW, cH, cD), '#17181b', 0.62, 0.25), cx, -G + cH / 2, -Z - cD / 2 + 0.2).castShadow = true;
        var ribs = Math.round(cW / 0.42), ribGeo = new T.BoxGeometry(0.2, cH - 0.36, 0.09), ribMat = new T.MeshStandardMaterial({ color: setColor('#1f2125'), roughness: 0.55, metalness: 0.3 });
        for (var ri = 0; ri < ribs; ri++) {
            var rib = new T.Mesh(ribGeo, ribMat);
            rib.position.set(cx - cW / 2 + 0.3 + (cW - 0.6) * ri / (ribs - 1), -G + cH / 2, -Z + 0.23);
            rib.castShadow = true;
            sc.add(rib);
        }
        [[cx, -G + cH - 0.09, cW, 0.18], [cx, -G + 0.09, cW, 0.18], [cx - cW / 2 + 0.09, -G + cH / 2, 0.18, cH], [cx + cW / 2 - 0.09, -G + cH / 2, 0.18, cH]].forEach(function (q) {
            add(setMesh(new T.BoxGeometry(q[2], q[3], 0.16), '#0d0e10', 0.5, 0.35), q[0], q[1], -Z + 0.27);
        });
        // The rack of equipment beside it.
        var rk = px(R) + f + 1.3;
        add(setMesh(new T.BoxGeometry(1.5, cH * 0.82, 1.3), '#141518', 0.5, 0.4), rk, -G + cH * 0.41, -Z - 0.3).castShadow = true;
        for (var si = 1; si < 5; si++) add(setMesh(new T.BoxGeometry(1.36, 0.05, 0.1), '#2c2f35', 0.4, 0.6), rk, -G + cH * 0.82 * si / 5, -Z + 0.37);
        // The screen's own light on the square in front of it.
        var glow = new T.PointLight(0xdfe8ff, 0.5, 60, 1.2);
        glow.position.set(cx, cy * 0.4, -Z + 5);
        sc.add(glow);
        // ---- A person, standing, seen from behind (the camera is one of the watchers): a body with a
        // person's proportions (7.5 heads tall), shoes, legs with knees, hips, a torso that widens to
        // the shoulders, arms with elbows and hands, a neck, a head with ears and hair. Each has their
        // own height, build, clothes and stance. Their front is to the screen (-z).
        var SKIN = ['#f0c8a4', '#deab80', '#c48a55', '#8e5a30', '#5e3c24', '#f4d6bc'],
            HAIR = ['#17120f', '#2a1c13', '#4b3421', '#1c1c20', '#8b7050', '#c4a06a', '#6b3a1e', '#9ea2aa'],
            TOPS = ['#2f3e55', '#5a6148', '#3a3d42', '#8a4f38', '#d8d2c2', '#4f6a8a', '#6b2f3a', '#b08a3a', '#7c8791'],
            LEGS = ['#28324a', '#1f2124', '#8d7f62', '#55585e', '#3a3226'],
            SHOE = ['#e8e6e0', '#1c1c1f', '#5a3d28', '#8a8f98'];
        var people = [];
        var shade = function (hex, k) { return '#' + new T.Color(hex).multiplyScalar(k).getHexString(); };
        // A limb from one joint to the next: it tapers (a thigh to a knee, a forearm to a wrist) and is round at both joints.
        var limb = function (parent, hex, ra, rb, A, Bp, rough) {
            var a = new T.Vector3(A[0], A[1], A[2]), b = new T.Vector3(Bp[0], Bp[1], Bp[2]), d = b.clone().sub(a), ln = d.length();
            var m = part(new T.CylinderGeometry(rb, ra, Math.max(0.01, ln), 14), hex, (A[0] + Bp[0]) / 2, (A[1] + Bp[1]) / 2, (A[2] + Bp[2]) / 2, parent, rough == null ? 0.95 : rough);
            m.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize());
            part(new T.SphereGeometry(ra, 12, 10), hex, A[0], A[1], A[2], parent, rough == null ? 0.95 : rough);
            part(new T.SphereGeometry(rb, 12, 10), hex, Bp[0], Bp[1], Bp[2], parent, rough == null ? 0.95 : rough);
            return m;
        };
        var person = function (col, d, o) {
            o = o || {};
            var g = new T.Group(), body = new T.Group(), hgt = o.h || 1.62 + r() * 0.24, s = hgt / 1.75, wide = o.wide || 0.94 + r() * 0.14;
            var skin = SKIN[o.skin != null ? o.skin : Math.floor(r() * SKIN.length)], hair = HAIR[o.tone != null ? o.tone : Math.floor(r() * HAIR.length)];
            var top = TOPS[o.top != null ? o.top : Math.floor(r() * TOPS.length)], leg = LEGS[o.leg != null ? o.leg : Math.floor(r() * LEGS.length)],
                shoe = SHOE[Math.floor(r() * SHOE.length)];
            var style = o.hair != null ? o.hair : Math.floor(r() * 6), sleeves = o.sleeves !== false, arm = sleeves ? top : skin;
            g.position.set(xAt(d, col), -G, -d);
            g.scale.set(s * wide, s, s * (0.95 + 0.08 * wide));
            // They watch the screen (user, 2026-12-04: "they aren't looking at the screen"): the body
            // turns most of the way to its middle, the head the rest, and looks up a little to it.
            var look = -Math.atan2(cx - g.position.x, Math.max(0.3, Z - d));
            g.rotation.y = look * 0.72 + (r() - 0.5) * 0.12;
            g.add(body);
            // Legs and shoes: the weight on one leg, the other a little out.
            [-1, 1].forEach(function (side) {
                var out = side === (o.lean || 1) ? 0.012 : 0.05, hip = [side * 0.085, 0.9, 0.004], knee = [side * (0.09 + out * 0.5), 0.5, -0.016],
                    ankle = [side * (0.094 + out), 0.085, 0.008];
                limb(body, leg, 0.074, 0.052, hip, knee);
                limb(body, leg, 0.052, 0.038, knee, ankle);
                part(new T.SphereGeometry(0.1, 14, 10), shoe, ankle[0], 0.04, -0.045, body, 0.7).scale.set(0.46, 0.4, 1.22);
                part(new T.BoxGeometry(0.088, 0.016, 0.24), shade(shoe, 0.55), ankle[0], 0.008, -0.045, body, 0.9);
            });
            part(new T.SphereGeometry(0.17, 18, 12), leg, 0, 0.92, 0.006, body, 0.95).scale.set(1, 0.66, 0.64);
            // The torso: hips, a waist, a chest, shoulders that slope to the neck (a jacket or a coat
            // comes down over the hips). A belt line or a hem, and a collar, as clothes have.
            var hem = o.coat ? 0.62 : o.jacket ? 0.84 : 0.95, girl = !!o.girl;
            var prof = [[0.001, hem - 0.012], [o.coat ? 0.185 : 0.158, hem], [girl ? 0.158 : 0.155, 0.99], [girl ? 0.132 : 0.148, 1.09], [0.158, 1.2],
                        [girl ? 0.168 : 0.182, 1.31], [girl ? 0.176 : 0.196, 1.385], [girl ? 0.168 : 0.186, 1.425], [0.12, 1.47], [0.06, 1.495], [0.044, 1.51]]
                .map(function (q) { return new T.Vector2(q[0], q[1]); });
            var torso = part(new T.LatheGeometry(prof, 32), top, 0, 0, 0, body, 0.95);
            torso.scale.set(1, 1, 0.56);
            var ring = function (rad, y, hex, tube) {
                var m = part(new T.TorusGeometry(rad, tube || 0.008, 6, 32), hex, 0, y, 0, body, 0.9);
                m.rotation.x = Math.PI / 2;
                m.scale.set(1, 0.57, 1);
                return m;
            };
            if (o.coat || o.jacket) ring((o.coat ? 0.185 : 0.158) + 0.002, hem + 0.012, shade(top, 0.78));
            else ring(0.157, 0.985, shade(leg, 0.6), 0.012);
            ring(0.05, 1.5, shade(top, 0.82), 0.012);
            if (o.hood) part(new T.SphereGeometry(0.1, 16, 12), shade(top, 0.9), 0, 1.44, 0.07, body, 0.95).scale.set(1.3, 0.82, 0.5);     // a hood on the back
            if (o.pack) {
                part(new T.SphereGeometry(0.15, 16, 12), o.pack, 0, 1.2, 0.14, body, 0.85).scale.set(0.86, 1.2, 0.5);
                part(new T.BoxGeometry(0.17, 0.09, 0.03), shade(o.pack, 0.75), 0, 1.13, 0.212, body, 0.85);
                [-0.11, 0.11].forEach(function (sx) { part(new T.BoxGeometry(0.03, 0.26, 0.016), shade(o.pack, 0.8), sx, 1.36, 0.108, body, 0.85); });
            }
            if (o.strap) {
                part(new T.BoxGeometry(0.026, 0.6, 0.01), o.strap, 0.01, 1.2, 0.112, body, 0.8).rotation.z = 0.6;                  // a bag's strap across the back
                part(new T.SphereGeometry(0.1, 14, 10), o.strap, -0.2, 0.96, 0.05, body, 0.8).scale.set(0.5, 0.95, 1.15);
            }
            // Arms: down at the sides, a hand in a pocket, folded in front, a hand on a hip or to the chin.
            [-1, 1].forEach(function (side) {
                var pose = (o.arms || [])[side < 0 ? 0 : 1] || 'down', sh = [side * 0.19, 1.4, 0.002], el, ha;
                if (pose === 'pocket') { el = [side * 0.248, 1.13, 0.03]; ha = [side * 0.19, 0.95, -0.06]; }
                else if (pose === 'fold') { el = [side * 0.25, 1.15, -0.03]; ha = [side * 0.07, 1.17, -0.16]; }
                else if (pose === 'chin') { el = [side * 0.235, 1.16, -0.08]; ha = [side * 0.09, 1.45, -0.125]; }
                else if (pose === 'hip') { el = [side * 0.31, 1.16, 0.04]; ha = [side * 0.185, 0.99, 0.03]; }
                else { el = [side * 0.222, 1.12, 0.014]; ha = [side * 0.23, 0.87, -0.022]; }
                limb(body, top, 0.052, 0.04, sh, el);
                limb(body, arm, 0.04, 0.03, el, [ha[0], ha[1] + 0.035, ha[2]], sleeves ? 0.95 : 0.75);
                part(new T.SphereGeometry(0.036, 12, 8), skin, ha[0], ha[1] - 0.012, ha[2], body, 0.75).scale.set(0.8, 1.35, 0.6);
            });
            limb(body, skin, 0.043, 0.038, [0, 1.49, 0.004], [0, 1.58, 0], 0.75);
            var head = new T.Group();
            head.position.set(0, 1.648, -0.004);
            if (o.h && o.h < 1.4) head.scale.set(1.16, 1.16, 1.16);         // a child's head is larger for their height
            body.add(head);
            part(new T.SphereGeometry(0.1, 24, 18), skin, 0, 0, 0, head, 0.75).scale.set(0.9, 1.12, 1.0);
            [-1, 1].forEach(function (side) { part(new T.SphereGeometry(0.022, 8, 6), skin, side * 0.09, -0.012, 0.0, head, 0.75).scale.set(0.45, 1, 0.75); });
            part(new T.SphereGeometry(0.02, 10, 8), skin, 0, -0.018, -0.1, head, 0.75).scale.set(0.75, 1.15, 1.1);                 // a nose
            part(new T.SphereGeometry(0.05, 12, 8), skin, 0, -0.072, -0.058, head, 0.75).scale.set(0.95, 0.62, 0.9);               // a chin
            [-1, 1].forEach(function (side) { part(new T.SphereGeometry(0.011, 8, 6), '#2a2320', side * 0.036, 0.012, -0.089, head, 0.5); });    // eyes
            // Hair as it is seen from behind: it covers the back of the head down to the nape (the
            // ears and the neck stay skin). Short, long down the back, a ponytail, a bun, under a
            // beanie, or cropped close.
            var back = function (rad, low, hex) {
                // A shell over the top and the back: from the crown down to `low` (0..1 of the way round), tipped back.
                var m = part(new T.SphereGeometry(rad, 26, 18, 0, TAU2, 0, Math.PI * low), hex, 0, 0.008, 0.014, head, 1);
                m.rotation.x = 0.62;
                m.scale.set(0.93, 1.1, 1.0);
                return m;
            };
            if (style === 5) back(0.1015, 0.6, shade(hair, 1.15));
            else {
                back(0.108, 0.66, hair);
                if (style === 1) {
                    part(new T.SphereGeometry(0.1, 18, 14), hair, 0, -0.12, 0.05, head, 1).scale.set(1.02, 1.9, 0.5);
                    part(new T.SphereGeometry(0.1, 18, 14), hair, 0, -0.02, 0.03, head, 1).scale.set(1.08, 1.25, 0.9);
                }
                if (style === 2) { part(new T.SphereGeometry(0.03, 10, 8), shade(hair, 0.8), 0, 0.0, 0.108, head, 1); part(new T.SphereGeometry(0.036, 12, 10), hair, 0, -0.085, 0.118, head, 1).scale.set(1, 2.6, 0.85); }
                if (style === 3) part(new T.SphereGeometry(0.046, 12, 10), hair, 0, 0.07, 0.092, head, 1);
                if (style === 4) {
                    var hat = o.hat || '#3d4a5c', bn = part(new T.SphereGeometry(0.113, 26, 14, 0, TAU2, 0, Math.PI * 0.5), hat, 0, 0.02, 0.008, head, 1);
                    bn.rotation.x = 0.26;
                    bn.scale.set(0.95, 1.12, 1.02);
                    var cuff = part(new T.TorusGeometry(0.104, 0.016, 8, 28), shade(hat, 0.85), 0, 0.022, 0.006, head, 1);
                    cuff.rotation.x = Math.PI / 2 - 0.26;
                }
            }
            sc.add(g);
            head.rotation.order = 'YXZ';
            people.push({ g: g, body: body, head: head, p: r() * 6.28, a: 0.6 + 0.6 * r(), turn: g.rotation.y, d: d, face: look,
                          act: WATCH_ACT[people.length % WATCH_ACT.length], x0: g.position.x,
                          look: look - g.rotation.y, up: Math.atan2(cy + G - hgt * 0.93, Math.hypot(cx - g.position.x, Z - d)) * 0.35 });
            return g;
        };
        // A watcher made by Meshy (user, 2026-12-04, of the people above: "the people are still not
        // realistic enough"; "use meshey to render the people as they don't look good"): a real
        // textured figure from the channel's library (film.audience), turned to the screen. Meshy's
        // people face the camera as they are made, so each is turned round first.
        // How restless each of the six is, in the order they stand (1 = as before): the fourth is the child.
        var WATCH_ACT = [1.0, 0.3, 1.6, 2.1, 0.3, 1.4];
        var meshPerson = function (col, d, a) {
            var made = buildMesh({ mesh: a.mesh, span: a.span, motion: 'none' });
            if (!made) return null;
            var g = new T.Group(), body = new T.Group();
            made.g.rotation.y = Math.PI;
            body.add(made.g);
            g.add(body);
            g.position.set(xAt(d, col), -G, -d);
            var look = -Math.atan2(cx - g.position.x, Math.max(0.3, Z - d));
            // Some of them stand a little less turned to the screen and turn to it now and then (see paintCinema).
            var turner = people.length % 3 !== 1;
            g.rotation.y = look * (turner ? 0.7 : 0.92) + (r() - 0.5) * 0.08;
            sc.add(g);
            people.push({ g: g, body: body, head: null, mesh: true, p: r() * 6.28, a: 0.5 + 0.5 * r(), turn: g.rotation.y, d: d,
                          face: look * 1.03, turner: turner, act: WATCH_ACT[people.length % WATCH_ACT.length], x0: g.position.x });
            return g;
        };
        // Six on the square in front of the container, three toward each side with a child among them:
        // near enough to be people, far enough that the screen is the picture. Each spot has its
        // Meshy watcher when the library has that one, else the person built here.
        var AUD = {};
        (film.audience || []).forEach(function (a) { if (a && MESHES[a.mesh]) AUD[+a.n || 0] = a; });
        [[330, 15.0, { h: 1.68, girl: true, top: 4, leg: 0, hair: 1, tone: 6, arms: ['down', 'hip'], strap: '#5a3d28', wide: 0.92 }],
         [196, 12.6, { h: 1.84, top: 0, leg: 3, hair: 0, tone: 7, jacket: true, arms: ['pocket', 'pocket'], wide: 1.06 }],
         [70, 10.6, { h: 1.74, top: 3, leg: 1, hair: 4, tone: 1, hat: '#44506a', hood: true, arms: ['fold', 'fold'], lean: -1 }],
         [452, 13.6, { h: 1.14, girl: true, top: 7, leg: 0, hair: 2, tone: 0, skin: 3, arms: ['down', 'down'], wide: 0.84 }],
         [1640, 14.2, { h: 1.78, top: 1, leg: 2, hair: 5, tone: 2, coat: true, arms: ['down', 'chin'] }],
         [1808, 11.2, { h: 1.66, girl: true, top: 6, leg: 0, hair: 3, tone: 2, sleeves: false, arms: ['down', 'pocket'], pack: '#39424e', lean: -1 }]]
            .forEach(function (q, n) { if (!(AUD[n] && meshPerson(q[0], q[1], AUD[n]))) person(q[0], q[1], q[2]); });
        // Where each one shows in the frame: the columns they span and the row of the top of their head.
        // Everyone is shorter than the camera's eye, so every head is under the screen's bottom edge.
        people.forEach(function (q) {
            q.g.updateMatrixWorld(true);
            var bb = new T.Box3().setFromObject(q.g);
            q.col = [Math.round(960 + bb.min.x / (q.d * th) * 540), Math.round(960 + bb.max.x / (q.d * th) * 540)];
            q.row = Math.round(rowOf(q.d, bb.max.y + G));
        });
        var inside = people.filter(function (q) { return q.d < Z && q.col[1] > L && q.col[0] < R && q.row < B; }).length;
        return { scene: sc, cam: cam, people: people, glow: glow, glow0: glow.intensity, key: box.join(','), G: G, inside: inside,
                 foot: Math.round(rowOf(Z, 0)), top: Math.min.apply(null, people.map(function (q) { return q.row; })) };
    }
    // ---- 📺 The living room TV (user, 2026-12-04, with a picture of a large TV on a low console in a
    // calm, pale living room, a sofa at the left, a low dark table and two leather chairs in front:
    // "add a living room scene to put the clips on as well like this but the screen being larger").
    // The same kind of scene as the movie screen: the TV faces the camera, so its picture is exactly
    // the spot's rectangle, and it is larger in the frame than in that picture. The camera sits low,
    // as on the sofa; the console is under the TV, the wall's canvas at its left and a marble panel
    // at its right, and the tops of the sofa, the table and the chairs come up into the frame below
    // the picture, never into it. Nobody is in the room.
    var TV_EYE = 0.95, TV_WIDE = 2.3;             // the camera's eye over the floor; how wide the TV is, in the room's units (metres)
    // A box with round edges and smooth shading (a cushion, a slab): a finely cut box whose edge and
    // corner points are pulled onto a round of radius r, each with its own true normal. Its picture
    // is laid in metres (a cloth looks the same on a long face and on a short one).
    function roundBox(w, h, d, r, n) {
        n = n || 4;
        r = Math.min(r, w / 2, h / 2, d / 2);
        var seg = 2 * n + 1, geo = new T.BoxGeometry(w, h, d, seg, seg, seg), p = geo.attributes.position, nm = geo.attributes.normal, uv = geo.attributes.uv;
        var half = [w / 2, h / 2, d / 2], q = [0, 0, 0], c = [0, 0, 0], i, a, len;
        for (i = 0; i < p.count; i++) {
            if (Math.abs(nm.getX(i)) > 0.5) uv.setXY(i, uv.getX(i) * d, uv.getY(i) * h);
            else if (Math.abs(nm.getY(i)) > 0.5) uv.setXY(i, uv.getX(i) * w, uv.getY(i) * d);
            else uv.setXY(i, uv.getX(i) * w, uv.getY(i) * h);
        }
        uv.needsUpdate = true;
        // (one coordinate: the first n cuts lie in the round at each end, the middle one spans the flat)
        var place = function (x, hf) {
            var at = Math.round((x + hf) / (2 * hf) * seg);
            return at <= n ? -hf + r * (at / n) : hf - r * ((seg - at) / n);
        };
        for (i = 0; i < p.count; i++) {
            q[0] = place(p.getX(i), half[0]); q[1] = place(p.getY(i), half[1]); q[2] = place(p.getZ(i), half[2]);
            for (a = 0; a < 3; a++) { c[a] = Math.max(-(half[a] - r), Math.min(half[a] - r, q[a])); q[a] -= c[a]; }
            len = Math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2]) || 1;
            p.setXYZ(i, c[0] + q[0] / len * r, c[1] + q[1] / len * r, c[2] + q[2] / len * r);
            nm.setXYZ(i, q[0] / len, q[1] / len, q[2] / len);
        }
        p.needsUpdate = true;
        nm.needsUpdate = true;
        geo.computeBoundingBox();
        geo.computeBoundingSphere();
        return geo;
    }
    function buildLiving(box) {
        var G = TV_EYE, th = Math.tan(SCR_FOV * Math.PI / 360), k = TV_WIDE / box[2], Z = k * 540 / th;
        var L = box[0], Tp = box[1], R = box[0] + box[2], B = box[1] + box[3];
        var sc = new T.Scene();
        sc.background = setColor('#cfc6b8');
        var cam = new T.PerspectiveCamera(SCR_FOV, 1920 / 1080, 0.1, 60);
        cam.position.set(0, 0, 0);
        cam.lookAt(0, 0, -1);
        var px = function (x) { return (x - 960) * k; }, py = function (y) { return (540 - y) * k; };
        var cx = px((L + R) / 2), cy = py((Tp + B) / 2), w = box[2] * k, h = box[3] * k, floor = -G;
        var fore = [];                               // what stands in front of the TV (checked against its picture)
        // A surface's own picture: a base colour and what is drawn on it; rx, ry = how often it repeats.
        var skin = function (wd, ht, base, draw, rx, ry) {
            var tx = texCanvas(wd, ht, function (g, W, H) { g.fillStyle = base; g.fillRect(0, 0, W, H); draw(g, W, H); });
            if (rx) { tx.wrapS = tx.wrapT = T.RepeatWrapping; tx.repeat.set(rx, ry || rx); }
            tx.anisotropy = 8;                       // (most of the room is seen at a flat angle)
            return tx;
        };
        var stuff = function (map, rough, metal, hex) {
            return new T.MeshStandardMaterial({ map: map || null, color: setColor(hex || '#ffffff'), roughness: rough == null ? 0.85 : rough, metalness: metal || 0 });
        };
        var put = function (geo, mat, x, y, z, into) {
            var m = new T.Mesh(geo, mat);
            m.position.set(x, y, z);
            m.castShadow = true;
            m.receiveShadow = true;
            (into || sc).add(m);
            return m;
        };
        var flat = function (hex, rough, metal) { return stuff(null, rough, metal, hex); };
        var solid = function (wd, ht, dp, mat, x, y, z, into) { return put(new T.BoxGeometry(wd, ht, dp), mat, x, y, z, into); };
        // The materials: a pale boucle, a tan leather, a greige oak, a dark walnut, black steel.
        var boucle = stuff(skin(256, 256, '#d9ccb6', function (g, W, H) {
            var rc = seeded(77), i, x, y, rd;
            for (i = 0; i < 5200; i++) {
                x = rc() * W; y = rc() * H; rd = 1.2 + rc() * 2.6;
                g.fillStyle = rc() < 0.55 ? 'rgba(255,250,240,0.16)' : 'rgba(120,100,78,0.13)';
                g.beginPath(); g.arc(x, y, rd, 0, 6.2832); g.fill();
            }
        }, 3.2, 3.2), 0.98);
        var leather = stuff(skin(256, 256, '#8a5c3c', function (g, W, H) {
            var rc = seeded(31), i, x, y, lg;
            for (i = 0; i < 60; i++) {
                x = rc() * W; y = rc() * H;
                lg = g.createRadialGradient(x, y, 2, x, y, 30 + rc() * 50);
                lg.addColorStop(0, rc() < 0.5 ? 'rgba(190,140,96,0.16)' : 'rgba(60,34,20,0.14)'); lg.addColorStop(1, 'rgba(0,0,0,0)');
                g.fillStyle = lg; g.fillRect(0, 0, W, H);
            }
            g.strokeStyle = 'rgba(50,28,16,0.10)'; g.lineWidth = 0.8;
            for (i = 0; i < 90; i++) {
                x = rc() * W; y = rc() * H;
                g.beginPath(); g.moveTo(x, y); g.lineTo(x + (rc() - 0.5) * 34, y + (rc() - 0.5) * 34); g.stroke();
            }
        }, 1.6, 1.6), 0.52);
        var grain = function (base, line, seed) {
            return skin(512, 256, base, function (g, W, H) {
                var rc = seeded(seed), i, y, x;
                for (i = 0; i < 150; i++) {
                    y = rc() * H; x = rc() * W;
                    g.strokeStyle = line.replace('A', (0.05 + rc() * 0.14).toFixed(2)); g.lineWidth = 0.6 + rc() * 1.6;
                    g.beginPath(); g.moveTo(x, y); g.bezierCurveTo(x + 120, y + (rc() - 0.5) * 6, x + 260, y + (rc() - 0.5) * 6, x + 420 + rc() * 200, y + (rc() - 0.5) * 8); g.stroke();
                }
            }, 1, 1);
        };
        var oak = stuff(grain('#a3968a', 'rgba(70,58,48,A)', 5), 0.62), walnut = stuff(grain('#33221a', 'rgba(150,110,80,A)', 8), 0.38);
        walnut.map.repeat.set(0.8, 1.6);              // (the table is a round-edged box: its grain goes by the metre)
        var steel = flat('#16171a', 0.38, 0.65);
        // Soft daylight from a window at the left; a warm room.
        var sun = new T.DirectionalLight(0xfff0dc, 1.25);
        sun.position.set(-3.4, 3.2, 1.2);
        sun.target.position.set(0.2, floor + 0.5, -Z * 0.7);
        sun.castShadow = true;
        sun.shadow.mapSize.set(2048, 2048);
        ['left', 'right', 'top', 'bottom'].forEach(function (s) { sun.shadow.camera[s] = s === 'left' || s === 'bottom' ? -4.5 : 4.5; });
        sun.shadow.camera.near = 0.2;
        sun.shadow.camera.far = 16;
        sun.shadow.bias = -0.0005;
        if ('normalBias' in sun.shadow) sun.shadow.normalBias = 0.012;
        if ('radius' in sun.shadow) sun.shadow.radius = 6;
        sc.add(sun);
        sc.add(sun.target);
        sc.add(new T.HemisphereLight(0xfff4e6, 0x9c8c78, 0.62));
        sc.add(new T.AmbientLight(0xffffff, 0.08));
        // The wall: pale plaster, lighter where the window's light falls; a white skirting board; an oak floor.
        var wall = new T.Mesh(new T.PlaneGeometry(12, 5.2), stuff(skin(1024, 512, '#d8d0c3', function (g, W, H) {
            var lg = g.createRadialGradient(W * 0.22, H * 0.2, 20, W * 0.22, H * 0.2, W * 0.75), rc = seeded(9), i;
            lg.addColorStop(0, 'rgba(255,248,236,0.45)'); lg.addColorStop(1, 'rgba(126,112,96,0.22)');
            g.fillStyle = lg; g.fillRect(0, 0, W, H);
            for (i = 0; i < 1100; i++) {
                g.fillStyle = rc() < 0.5 ? 'rgba(255,255,255,0.03)' : 'rgba(90,75,60,0.028)';
                g.fillRect(rc() * W, rc() * H, 6 + rc() * 44, 2 + rc() * 5);
            }
        }), 0.96));
        var WALL = -Z - 0.09;                        // the wall, close behind the TV
        wall.position.set(0, floor + 2.6, WALL);
        wall.receiveShadow = true;
        sc.add(wall);
        solid(12, 0.1, 0.018, flat('#eeeae2', 0.7), 0, floor + 0.05, WALL + 0.01);
        var ground = new T.Mesh(new T.PlaneGeometry(14, 9), stuff(grain('#b6a58e', 'rgba(80,62,44,A)', 3), 0.7));
        ground.material.map.repeat.set(4, 12);
        ground.rotation.x = -Math.PI / 2;
        ground.position.set(0, floor, -Z + 3.4);
        ground.receiveShadow = true;
        sc.add(ground);
        // The console: long and low, the TV on it; drawer fronts with fine gaps, a dark recess under it.
        var cTop = py(B) - 0.085, cH = cTop - floor, cW0 = px(L) - 1.05, cW1 = px(R) + 0.5, cD = 0.5, cMid = (cW0 + cW1) / 2;
        var cZ = WALL + 0.01 + cD / 2;               // (its back against the wall, so the TV stands at the back of its top)
        solid(cW1 - cW0, cH - 0.05, cD, oak, cMid, floor + 0.05 + (cH - 0.05) / 2, cZ);
        solid(cW1 - cW0 + 0.02, 0.022, cD + 0.02, stuff(oak.map, 0.5, 0, '#ece6de'), cMid, cTop - 0.011, cZ);
        solid(cW1 - cW0 - 0.12, 0.05, cD - 0.1, flat('#2a2420', 0.9), cMid, floor + 0.025, cZ);
        for (var di = 1; di < 6; di++) solid(0.006, cH - 0.1, 0.004, flat('#5a5148', 0.8), cW0 + (cW1 - cW0) * di / 6, floor + 0.05 + (cH - 0.05) / 2, cZ + cD / 2 + 0.002);
        // The TV: its dark face (what shows before the picture, and beside a narrow one), a thin bezel, two feet.
        var face = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: 0x020308 }));
        face.position.set(cx, cy, -Z);
        sc.add(face);
        var f = 7 * k, bezel = flat('#0b0c0f', 0.32, 0.45);
        [[cx, py(Tp) + f / 2, w + 2 * f, f], [cx, py(B) - f / 2, w + 2 * f, f], [px(L) - f / 2, cy, f, h], [px(R) + f / 2, cy, f, h]].forEach(function (s) {
            solid(s[2], s[3], 0.03, bezel, s[0], s[1], -Z + 0.004);
        });
        solid(w + 2 * f, h + 2 * f, 0.04, flat('#141518', 0.5, 0.3), cx, cy, -Z - 0.03);
        [-0.33, 0.33].forEach(function (u) {
            var ft = solid(0.045, py(B) - f - cTop + 0.012, 0.2, flat('#34353a', 0.4, 0.6), cx + w * u, (py(B) - f + cTop) / 2, -Z + 0.05);
            ft.rotation.y = u < 0 ? 0.3 : -0.3;
        });
        // At its left on the wall: a tall pale canvas with one dark brush stroke; a vase of bare branches by it.
        var ax = px(L) - 0.44, aw = 0.5, ah = 1.08, ay = py(Tp + 236);
        solid(aw + 0.02, ah + 0.02, 0.03, flat('#f1ece2', 0.9), ax, ay, WALL + 0.02);
        var art = new T.Mesh(new T.PlaneGeometry(aw, ah), stuff(skin(256, 600, '#ebe5d9', function (g, W, H) {
            g.strokeStyle = '#3a342e'; g.lineWidth = 7; g.lineCap = 'round';
            g.beginPath(); g.moveTo(W * 0.56, H * 0.2); g.bezierCurveTo(W * 0.5, H * 0.4, W * 0.6, H * 0.55, W * 0.52, H * 0.72); g.stroke();
        }), 0.95));
        art.position.set(ax, ay, WALL + 0.038);
        sc.add(art);
        // A piece of furniture made by Meshy (user, 2026-12-04: "the furniture should look realistic"): a real
        // textured model from the channel's library (film.furniture: the sofa, the lounge chair, the coffee
        // table, the vase), at its real size. Meshy's pieces face the camera as they are made; `turn` is how
        // the piece stands in the room (Math.PI: its back to the camera). A piece that is not in the library
        // is built here from shapes.
        var FURN = {}, meshy = 0;
        (film.furniture || []).forEach(function (f) { if (f && MESHES[f.mesh]) FURN[f.part] = f; });
        var room = [];                               // (for the checks: each piece, how large it stands and where)
        var piece = function (part, x, y, z, turn) {
            var f = FURN[part], made = f ? buildMesh({ mesh: f.mesh, span: f.span, motion: 'none' }) : null;
            if (!made) return null;
            var g = new T.Group();
            g.add(made.g);
            // (a pale cloth under the studio's sky light came out as blank white: less of that light, and the
            // sofa's cloth a shade warmer, so its cushions and its weave show)
            made.g.traverse(function (m) {
                if (!m.isMesh || !m.material) return;
                m.material.envMapIntensity = 0.42;
                if (part === 'sofa') m.material.color = setColor('#ded3c2');
            });
            g.position.set(x, y, z);
            g.rotation.y = turn;
            sc.add(g);
            meshy++;
            room.push({ part: part, g: g, own: new T.Box3().setFromObject(made.g).getSize(new T.Vector3()) });
            return g;
        };
        var vx = px(L) - 0.36, vz = cZ + 0.04;
        if (!piece('vase', vx, cTop, vz, 0.4)) {
            var twig = flat('#2f2822', 0.9);
            var stick = function (p0, p1, rad) {
                var d = p1.clone().sub(p0), m = new T.Mesh(new T.CylinderGeometry(rad * 0.6, rad, d.length(), 6), twig);
                m.position.copy(p0).add(p1).multiplyScalar(0.5);
                m.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.clone().normalize());
                m.castShadow = true;
                sc.add(m);
            };
            put(new T.CylinderGeometry(0.055, 0.075, 0.22, 20), flat('#cfc6b6', 0.6), vx, cTop + 0.11, vz);
            var stem = new T.Vector3(vx, cTop + 0.2, vz);
            [[-0.22, 0.5, 0.02], [0.08, 0.62, -0.03], [-0.36, 0.36, 0.04], [0.2, 0.4, 0.03]].forEach(function (s, n) {
                var mid = stem.clone().add(new T.Vector3(s[0] * 0.5, s[1] * 0.55, s[2])), tip = stem.clone().add(new T.Vector3(s[0], s[1], s[2] * 2));
                stick(stem, mid, 0.007); stick(mid, tip, 0.0045);
                stick(mid, mid.clone().add(new T.Vector3(s[0] * 0.35 + 0.05 * (n - 1), 0.16, 0.01)), 0.0032);
            });
        }
        // At its right: a marble panel, floor to ceiling, and three black candlesticks on the console.
        var mw = 0.9;
        put(new T.BoxGeometry(mw, 3.2, 0.05), stuff(skin(512, 1024, '#efebe4', function (g, W, H) {
            var rc = seeded(41), v, n, x0, y0;
            for (v = 0; v < 26; v++) {
                g.strokeStyle = 'rgba(' + (110 + Math.floor(rc() * 40)) + ',' + (70 + Math.floor(rc() * 30)) + ',' + (60 + Math.floor(rc() * 25)) + ',' + (0.25 + rc() * 0.5).toFixed(2) + ')';
                g.lineWidth = 1 + rc() * 7;
                x0 = rc() * W; y0 = rc() * H;
                g.beginPath(); g.moveTo(x0, y0);
                for (n = 0; n < 5; n++) { x0 += (rc() - 0.5) * 240; y0 += (rc() - 0.3) * 200; g.lineTo(x0, y0); }
                g.stroke();
            }
        }), 0.3), px(R) + 0.4 + mw / 2, floor + 1.6, WALL + 0.03);
        [[0.1, 0.16], [0.17, 0.26], [0.24, 0.2]].forEach(function (s) {
            var sx = px(R) + s[0];
            put(new T.CylinderGeometry(0.004, 0.004, s[1], 6), steel, sx, cTop + s[1] / 2, cZ + 0.06);
            put(new T.CylinderGeometry(0.02, 0.024, 0.008, 16), steel, sx, cTop + 0.004, cZ + 0.06);
            put(new T.CylinderGeometry(0.008, 0.008, 0.05, 10), flat('#f3efe6', 0.7), sx, cTop + s[1] + 0.025, cZ + 0.06);
        });
        // In front, below the picture. A low walnut table; on it a pale tray with a carafe and two cups.
        var table = piece('table', -0.1, floor, -Z + 1.12, 0), tTop = 0.34;
        if (table) tTop = new T.Box3().setFromObject(table).max.y - floor;
        else {
            table = new T.Group();
            put(roundBox(1.0, tTop - 0.05, 0.6, 0.014, 2), walnut, 0, 0.05 + (tTop - 0.05) / 2, 0, table);
            solid(0.84, 0.05, 0.44, flat('#15100d', 0.8), 0, 0.025, 0, table);
            table.position.set(-0.1, floor, -Z + 1.12);
            sc.add(table);
        }
        var tray = new T.Group();
        put(roundBox(0.36, 0.014, 0.22, 0.006, 2), flat('#c9bfae', 0.55), 0, 0.007, 0, tray);
        var bottle = [[0, 0], [0.034, 0], [0.04, 0.012], [0.04, 0.085], [0.03, 0.105], [0.016, 0.125], [0.014, 0.16], [0.019, 0.166]].map(function (s) { return new T.Vector2(s[0], s[1]); });
        put(new T.LatheGeometry(bottle, 28), new T.MeshStandardMaterial({ color: setColor('#6b4a2a'), roughness: 0.12, metalness: 0.15, transparent: true, opacity: 0.9 }), 0.08, 0.014, 0, tray);
        var cup = [[0, 0], [0.016, 0], [0.021, 0.008], [0.023, 0.045], [0.0215, 0.045], [0.019, 0.01], [0, 0.008]].map(function (s) { return new T.Vector2(s[0], s[1]); });
        [[-0.06, 0.04], [-0.11, -0.05]].forEach(function (s) { put(new T.LatheGeometry(cup, 20), flat('#e9e3d8', 0.4), s[0], 0.014, s[1], tray); });
        tray.position.set(0, floor + tTop, -Z + 1.12);
        sc.add(tray);
        fore.push(table, tray);
        // At the left: the sofa. Meshy's stands along the side of the room, facing in (its far arm, its seat and its
        // back show: from behind, this near, it was a blank white shape); the one built from shapes is seen from behind.
        var sofa = piece('sofa', -1.3, floor, -2.0, Math.PI / 2 - 0.12), sofaSide = !!sofa;
        if (!sofa) {
            sofa = new T.Group();
            var sBack = 0.74;
            put(roundBox(2.15, 0.56, 0.3, 0.1, 5), boucle, 0, sBack - 0.28, 0, sofa);
            put(roundBox(0.3, 0.5, 0.98, 0.1, 5), boucle, 0.93, 0.33, -0.62, sofa);
            put(roundBox(0.3, 0.5, 0.98, 0.1, 5), boucle, -0.93, 0.33, -0.62, sofa);
            put(roundBox(1.6, 0.32, 0.86, 0.09, 4), boucle, 0, 0.3, -0.56, sofa);
            solid(2.0, 0.06, 1.1, flat('#2a2420', 0.9), 0, 0.03, -0.5, sofa);
            sofa.position.set(-1.3, floor, -1.36);
            sofa.rotation.y = -0.2;
            sc.add(sofa);
        }
        fore.push(sofa);
        // At the right: a leather sling lounge chair on a black steel frame, turned to the TV. One chair (user,
        // 2026-12-04, of a second one behind it, of which only the arm pads showed: "there are arm cushions on the
        // right that shouldn't exist").
        var chair = function (x, z, turn) {
            var g = piece('chair', x, floor, z, Math.PI + turn);
            if (!g) {
                g = new T.Group();
                var back = put(roundBox(0.56, 0.42, 0.05, 0.022, 3), leather, 0, 0.375, 0.21, g);
                back.rotation.x = 0.26;
                put(roundBox(0.56, 0.06, 0.5, 0.025, 3), leather, 0, 0.27, -0.06, g).rotation.x = -0.07;
                [-0.3, 0.3].forEach(function (sx) {
                    var up = solid(0.022, 0.6, 0.022, steel, sx, 0.3, 0.2, g);
                    up.rotation.x = 0.26;
                    solid(0.022, 0.022, 0.66, steel, sx, 0.011, -0.03, g);          // the runner on the floor
                    solid(0.022, 0.44, 0.022, steel, sx, 0.22, -0.34, g);           // the front post
                    solid(0.022, 0.022, 0.6, steel, sx, 0.44, -0.06, g);            // the arm rail
                    put(roundBox(0.05, 0.022, 0.4, 0.01, 2), leather, sx, 0.462, -0.08, g);
                });
                g.scale.setScalar(1.14);
                g.position.set(x, floor, z);
                g.rotation.y = turn;
                sc.add(g);
            }
            fore.push(g);
            return g;
        };
        var seat = chair(0.92, -2.02, 0.2);
        // What stands on the floor keeps clear of its neighbour (user, 2026-12-04: "the chair left arm is going into
        // the table"). A piece's footprint is its own (Meshy's above all), so each is measured where it stands: the
        // room between two pieces that stand side by side, and a piece that is too near is moved aside.
        // The room between a and b: a at b's right (side by side), or with `deep` a beyond b toward the TV.
        // 9 when they are not neighbours that way (one is wholly behind, or wholly beside, the other).
        var room2 = function (a, b, deep) {
            var A = new T.Box3().setFromObject(a), B2 = new T.Box3().setFromObject(b);
            if (deep) return A.max.x < B2.min.x || A.min.x > B2.max.x ? 9 : B2.min.z - A.max.z;
            return A.max.z < B2.min.z || A.min.z > B2.max.z ? 9 : A.min.x - B2.max.x;
        };
        var clear = function (a, b, gap, deep) {
            var need = gap - room2(a, b, deep);
            if (need <= 0) return;
            if (deep) a.position.z -= need; else a.position.x += need;
        };
        sc.updateMatrixWorld(true);
        // The table: beside Meshy's sofa (it stands along the side), beyond the sofa built from shapes (seen from behind).
        clear(table, sofa, sofaSide ? 0.16 : 0.12, !sofaSide);
        tray.position.x = table.position.x + 0.1;    // (the tray rides on the table)
        tray.position.z = table.position.z;
        sc.updateMatrixWorld(true);
        clear(seat, table, 0.14);                    // the chair, clear of the table
        sc.updateMatrixWorld(true);
        var gaps = [room2(table, sofa, !sofaSide), room2(seat, table)].map(function (v) { return Math.round(v * 100) / 100; });
        // The TV's own light on the room in front of it.
        var glow = new T.PointLight(0xdfe8ff, 0.3, 5, 1.4);
        glow.position.set(cx, cy, -Z + 0.6);
        sc.add(glow);
        // Nothing in front of the TV reaches into its picture. Each thing in front of it is drawn alone, small,
        // and the picture's part of that frame is read back: how much of the thing lies in it, and the thing's
        // highest row in the picture's columns. (Its points alone do not tell: a large face can lie over the
        // picture with every corner outside it.) A piece that reaches in is made a little smaller until it
        // does not: a Meshy piece's height is its own.
        var PW = 480, PH = 270, PK = 1920 / PW, probe = new T.WebGLRenderTarget(PW, PH), buf = new Uint8Array(PW * PH * 4);
        var seen = function (g) {
            var R0 = pack.renderer, hid = [], bg = sc.background, old = R0.getRenderTarget(), oc = new T.Color(), oa = R0.getClearAlpha();
            R0.getClearColor(oc);
            sc.children.forEach(function (c) { if (c !== g && c.visible && !c.isLight) { c.visible = false; hid.push(c); } });
            sc.background = null;
            R0.setRenderTarget(probe);
            R0.setClearColor(0x000000, 0);
            R0.clear();
            R0.render(sc, cam);
            R0.readRenderTargetPixels(probe, 0, 0, PW, PH, buf);
            R0.setRenderTarget(old);
            R0.setClearColor(oc, oa);
            sc.background = bg;
            hid.forEach(function (c) { c.visible = true; });
            var n = 0, top = 1080, c0 = Math.ceil(L / PK), c1 = Math.floor(R / PK), r0 = Math.ceil(Tp / PK), r1 = Math.floor((B + 14) / PK), row, col;
            for (row = r0; row < PH; row++) {
                for (col = c0; col <= c1; col++) {
                    if (!buf[((PH - 1 - row) * PW + col) * 4 + 3]) continue;           // (read back bottom row first)
                    if (row * PK < top) top = row * PK;
                    if (row <= r1) n++;
                }
            }
            return { inside: n, top: top };
        };
        var inside = 0, top = 1080, shrunk = 0;
        sc.updateMatrixWorld(true);
        fore.forEach(function (g) {
            var s = seen(g), tries = 0;
            while (s.inside && tries++ < 26) { g.scale.multiplyScalar(0.94); shrunk++; s = seen(g); }
            inside += s.inside;
            top = Math.min(top, s.top);
        });
        probe.dispose();
        var rowOf = function (d, up) { return 540 + (G - up) / (d * th) * 540; };
        return { scene: sc, cam: cam, people: [], glow: glow, glow0: glow.intensity, key: box.join(',') + '|living', G: G, inside: inside,
                 foot: Math.round(rowOf(-(cZ + cD / 2), cTop - floor)), top: Math.round(top), kind: 'living', meshy: meshy, shrunk: shrunk,
                 gaps: gaps,                          // (the room between the table and the sofa, and the chair and the table)
                 room: room.map(function (q) {
                     var b = new T.Box3().setFromObject(q.g), sz = b.getSize(new T.Vector3()), r2 = function (v) { return Math.round(v * 100) / 100; };
                     return { part: q.part, own: [r2(q.own.x), r2(q.own.y), r2(q.own.z)], size: [r2(sz.x), r2(sz.y), r2(sz.z)],
                              at: [r2((b.min.x + b.max.x) / 2), r2(b.min.y - floor), r2(-(b.min.z + b.max.z) / 2)], scale: r2(q.g.scale.x) };
                 }) };
    }
    function paintCinema(ctx, t, c) {
        // (the square with the big outdoor screen, or the living room with its TV)
        var key = c.box.join(',') + (c.kind === 'living' ? '|living' : '');
        if (!cine || cine.key !== key) cine = c.kind === 'living' ? buildLiving(c.box) : buildCinema(c.box);
        // People stand as people do: their weight shifts, they breathe, a head turns a little.
        cine.people.forEach(function (q) {
            // Some of them turn a little more toward the screen now and then, hold, and ease back, each in their own
            // slow rhythm (user, 2026-12-04: "make some of the people turn slightly towards the screen on the movie
            // screen scene (very subtle movements)"): a few degrees, over about two seconds.
            // And not all alike (user, same day: "have some of the people move more than others"): q.act is how
            // restless each one is. The child and two of the grown-ups shift their weight, sway and turn more, and
            // more often, and take the smallest of steps to the side; two of them stand almost still.
            var more = 0, act = q.act == null ? 1 : q.act;
            if (q.turner && q.face != null) {
                var cyc = (13 + 8 * q.a) / (0.55 + 0.45 * act), ph = ((t + q.p * 3.1) / cyc) % 1;
                more = smooth01(ph / (2.0 / cyc)) * (1 - smooth01((ph - 0.6) / (2.6 / cyc)));
            }
            q.g.rotation.y = q.turn + (q.face != null ? (q.face - q.turn) * more : 0) + 0.022 * q.a * act * Math.sin(t * 0.17 + q.p * 0.6);
            q.body.rotation.z = 0.012 * q.a * act * Math.sin(t * (0.29 + 0.05 * act) + q.p);
            q.body.scale.y = 1 + 0.004 * Math.sin(t * 1.3 + q.p * 2.1);
            if (q.x0 != null) q.g.position.x = q.x0 + 0.035 * Math.max(0, act - 1) * Math.sin(t * 0.13 + q.p * 1.7);
            if (!q.head) return;                    // (a Meshy figure is one piece: it only shifts its weight)
            q.head.rotation.y = q.look + 0.05 * q.a * Math.sin(t * 0.23 + q.p);
            q.head.rotation.x = q.up;
            q.head.rotation.z = 0.02 * q.a * Math.sin(t * 0.31 + q.p * 1.7);
        });
        cine.glow.intensity = cine.glow0 * (1 + 0.07 * Math.sin(t * 3.1) + 0.04 * Math.sin(t * 7.7 + 1));
        pack.renderer.setScissorTest(false);
        pack.renderer.setViewport(0, 0, 1920, 1080);
        pack.renderer.render(cine.scene, cine.cam);
        ctx.fillStyle = '#080d20';
        ctx.fillRect(0, 0, 1920, 1080);
        ctx.drawImage(pack.gl, 0, 0, 1920, 1080);
        // The slide's layers lie flat (an article on the screen is where its spot is); no stage labels.
        if (STAGE) {
            surfaceT = '';
            surfaceShow = true;
            surfaceBlur = 0;
            if (dioramas.length && labelsEl) updateOverlays(stage.cam, t, null);
            if (LOOK === 'model-world') updateModelCorner(t, 1);
        }
        // For the checks: each watcher now (how far turned, how restless, a turner or not, where they stand).
        window.__s3dWatchers = cine.people.map(function (q) {
            return { yaw: Math.round(q.g.rotation.y * 10000) / 10000, lean: Math.round(q.body.rotation.z * 10000) / 10000,
                     x: Math.round(q.g.position.x * 10000) / 10000, act: q.act == null ? 1 : q.act, turner: !!q.turner };
        });
        window.__review = { t: t, look: LOOK, mode: 'cinema', scene: '', cinema: c.id, kind: cine.kind || 'square', people: cine.people.length,
                            meshy: cine.meshy != null ? cine.meshy : cine.people.filter(function (q) { return q.mesh; }).length,
                            inside: cine.inside, top: cine.top, foot: cine.foot, room: cine.room || null, gaps: cine.gaps || null };
    }

    function paint(ctx, canvas, t) {
        try {
            if (!pack) (STAGE ? buildStage : build)();
            var k = window.devicePixelRatio || 1;
            if (canvas.width !== 1920 * k || canvas.height !== 1080 * k) {
                canvas.width = 1920 * k;
                canvas.height = 1080 * k;
                canvas.style.width = '1920px';
                canvas.style.height = '1080px';
            }
            ctx.setTransform(k, 0, 0, k, 0, 0);
            var cin = cinemaAt(t);
            if (STAGE) stageFx(ctx, t);               // (before the frame is drawn: it may draw the old picture's still first)
            if (cin) { paintCinema(ctx, t, cin); window.__err = ''; return; }
            if (STAGE) { paintStage(ctx, t); window.__err = ''; return; }
            animate(t);
            var cam = placeCamera(t);
            var focus = focusAt(t);
            var subject = focus.travel < 0.5 ? phone : chart;
            if (focus.reveal > 0.5) {
                subject = phone;
                [phone, chart, car].forEach(function (o) {
                    if (o && heroSpan(o, cam) > heroSpan(subject, cam)) subject = o;
                });
            }
            pack.renderer.render(pack.scene, cam);
            var bg = LOOK === 'island' ? '#0c1428' : (LOOK === 'tilt' ? '#1aa7e6' : (LOOK === 'popup' ? '#c47a3a' : '#6e5344'));
            if (LOOK === 'brick-toy') bg = '#c5ced6';
            else if (LOOK === 'glass-product') bg = '#07080d';
            else if (LOOK === 'memphis-diorama') bg = '#FFFCF6';
            else if (LOOK === 'isometric-picture-book') bg = '#F1E8D8';
            else if (LOOK === 'crayon-world') bg = '#f6efe2';
            ctx.fillStyle = bg;
            ctx.fillRect(0, 0, 1920, 1080);
            if (LOOK === 'crayon-world') crayonPass(ctx, pack.gl, t);
            else if (LOOK === 'memphis-diorama') memphisComposite(ctx, pack.gl, t);
            else {
                ctx.drawImage(pack.gl, 0, 0, 1920, 1080);
                if (LOOK === 'tilt') blurBands(ctx, pack.gl, true);
                if (LOOK === 'tabletop') blurBands(ctx, pack.gl, false);
                if (LOOK === 'brick-toy') {
                    blurBands(ctx, pack.gl, true);
                    ctx.fillStyle = 'rgba(186, 214, 255, 0.07)';
                    ctx.fillRect(0, 0, 1920, 1080);
                }
            }
            drawType(ctx, t);
            hero = subject;
            window.__review = {
                head: 92, body: 52,
                hero: Math.round(heroSpan(subject, cam) * 100) / 100,
                t: t, look: LOOK
            };
            window.__err = '';
        } catch (err) {
            window.__err = String(err && err.stack || err);
            ctx.fillStyle = '#201818';
            ctx.fillRect(0, 0, 1920, 1080);
        }
    }

    window.XVBoard.paint = paint;
})();
