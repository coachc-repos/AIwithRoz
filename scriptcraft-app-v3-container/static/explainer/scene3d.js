/* Original 3D looks. Three.js r149 (MIT). Not copied from Lemo-Opuscar.
   Headings are drawn at 92px and body type at 52px in the 1920 canvas,
   which is 61px and 35px on a 1280x720 frame. */
(function () {
    'use strict';
    var T = window.THREE;
    var CFG = window.__EXPLAINER || {};
    var film = CFG.film || {};
    var LOOK = film.look || '';
    var ON = LOOK === 'tilt' || LOOK === 'island' || LOOK === 'tabletop' || LOOK === 'popup';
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
    function srgb(hex) {
        var c = new T.Color(hex);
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
            var tones = [[74, 44, 25], [61, 35, 19], [82, 50, 29], [68, 40, 22]];
            var boards = 4, bh = H / boards;
            for (var b = 0; b < boards; b++) {
                var y0 = b * bh, base = tones[b];
                g.fillStyle = 'rgb(' + base.join(',') + ')';
                g.fillRect(0, y0, W, bh);
                // A soft lighter streak along the board.
                var grad = g.createLinearGradient(0, y0, 0, y0 + bh);
                grad.addColorStop(0, 'rgba(120,76,44,0)');
                grad.addColorStop(0.35 + r() * 0.3, 'rgba(120,76,44,0.22)');
                grad.addColorStop(1, 'rgba(120,76,44,0)');
                g.fillStyle = grad;
                g.fillRect(0, y0, W, bh);
                var k1 = 1 + Math.floor(r() * 3), k2 = 4 + Math.floor(r() * 5), ph = r() * TAU;
                for (var i = 0; i < 170; i++) {
                    var yy = y0 + 4 + r() * (bh - 8), amp = 1.5 + r() * 6, dark = r() < 0.62;
                    var a = 0.05 + r() * 0.17;
                    g.strokeStyle = dark ? 'rgba(24,12,5,' + a.toFixed(3) + ')' : 'rgba(150,98,60,' + (a * 0.75).toFixed(3) + ')';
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
                        g.strokeStyle = 'rgba(30,14,6,' + (0.22 - ring * 0.045).toFixed(3) + ')';
                        g.lineWidth = 1.2;
                        g.beginPath();
                        g.ellipse(cx, cy, rx * (1.6 + ring * 1.1), ry * (1.4 + ring * 0.8), 0, 0, TAU);
                        g.stroke();
                    }
                    g.fillStyle = 'rgba(26,12,5,0.55)';
                    g.beginPath();
                    g.ellipse(cx, cy, rx, ry, 0, 0, TAU);
                    g.fill();
                }
                // The seam between boards.
                g.fillStyle = 'rgba(16,8,3,0.7)';
                g.fillRect(0, y0, W, 3);
                g.fillStyle = 'rgba(140,92,56,0.25)';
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

    function makeRenderer() {
        var renderer = new T.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true });
        renderer.setSize(1920, 1080, false);
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = T.PCFSoftShadowMap;
        // r149 reads outputEncoding. SRGBColorSpace exists, outputColorSpace does not.
        if (T.sRGBEncoding) renderer.outputEncoding = T.sRGBEncoding;
        if (T.ACESFilmicToneMapping != null) {
            renderer.toneMapping = T.ACESFilmicToneMapping;
            renderer.toneMappingExposure = 1.1;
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
        var hemiSky = LOOK === 'island' ? 0x8eb4ff : (LOOK === 'popup' ? 0xffd7a8 : 0xb7e6ff);
        scene.add(new T.HemisphereLight(hemiSky, 0x1a120c, 0.2));
        scene.add(new T.AmbientLight(0xffffff, 0.045));
        return key;
    }

    function build() {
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
        } else {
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
        }

        pack = { scene: scene, persp: persp, ortho: ortho, renderer: renderer, gl: renderer.domElement };
    }

    function focusAt(t) {
        var travel = ease(t, 5.2, 7.6);
        var reveal = ease(t, 16.2, 18.4);
        var spin = 0;
        if (travel < 0.08) spin = ease(t, 0.8, 5.0) * 0.9;
        else if (travel > 0.92 && reveal < 0.08) spin = ease(t, 8.4, 15.2) * 0.62;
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
        var cam = LOOK === 'island' ? pack.ortho : pack.persp;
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
        } else {
            eye = mix({ x: -1.7, y: 1.7, z: 3.7 }, { x: 1.7, y: 2.15, z: 4.7 }, { x: 0.1, y: 3.9, z: 6.9 }, r);
            at = mix({ x: -1.85, y: 0.7, z: -0.05 }, { x: 1.65, y: 0.55, z: 0.55 }, { x: 0.0, y: 0.25, z: 0.0 }, r);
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
            b.scale.y = Math.max(0.04, u);
            b.position.y = (b.userData.full * b.scale.y) / 2 + 0.08;
        });
        var spin = t * 2.6;
        wheels.forEach(function (w) { w.rotation.z = spin; });
            if (car && LOOK === 'tilt') car.position.x = -3.1 + ease(t, 3.2, 13) * 1.7;
        drops.forEach(function (item) {
            var u = arrive(t, item.delay, item.delay + (item.dur || 0.95));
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
    var SW = 0, SH = 0;                 // the face's size in world units (16:9)
    var stage = null;                   // { cam, at, el, yaw0, dist, face, ... }
    var surfaceEl = null, surfaceT = '', surfaceShow = true, surfaceBlur = 0;
    var STAGE_BG = { tilt: '#1aa7e6', island: '#0c1428', tabletop: '#6e5344', popup: '#c47a3a' };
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
        pack = { scene: scene, renderer: renderer, gl: renderer.domElement };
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
    var FLOATS = { cloud: 2.0, browser: 0.9, bubble: 1.7, check: 1.2, cross: 1.2, question: 1.2, brand: 0.3, shield: 0.35 };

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
    function picTex(uri) {
        var c = document.createElement('canvas');
        c.width = 64; c.height = 64;
        var g = c.getContext('2d');
        g.fillStyle = '#ffffff';
        g.fillRect(0, 0, 64, 64);
        var tex = markSRGB(new T.CanvasTexture(c));
        if (!uri) return tex;
        var img = new Image();
        img.decoding = 'sync';
        img.onload = function () {
            var k = Math.min(1, 2048 / Math.max(img.naturalWidth, img.naturalHeight));
            c.width = Math.max(2, Math.round(img.naturalWidth * k));
            c.height = Math.max(2, Math.round(img.naturalHeight * k));
            c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
            tex.needsUpdate = true;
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
    function boardTex(text, bg, fg, w, h, size) {
        return texCanvas(w || 512, h || 256, function (g, W, H) {
            if (bg) {                     // no bg: the letters only, on a clear canvas
                g.fillStyle = bg;
                g.fillRect(0, 0, W, H);
            }
            var words = String(text || '').split(' '), lines = [], cur = '';
            g.font = '700 ' + (size || 64) + 'px ' + FONT;
            words.forEach(function (wd) {
                var trial = cur ? cur + ' ' + wd : wd;
                if (cur && g.measureText(trial).width > W * 0.86) { lines.push(cur); cur = wd; } else cur = trial;
            });
            if (cur) lines.push(cur);
            lines = lines.slice(0, 3);
            var step = H / (lines.length + 1);
            lines.forEach(function (ln, i) { fit(g, ln, W / 2, step * (i + 1), W * 0.88, size || 64, 700, fg); });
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
            else fit(g, '?', 128, 136, 200, 170, 800, '#ffffff');
        });
    }
    function logoSource(key) {
        if (!key) return null;
        var el = document.querySelector('img[data-logo="' + key + '"]');
        if (el && el.getAttribute('src')) return el.getAttribute('src');
        var im = document.querySelector('image[data-logo="' + key + '"]');
        if (im) return im.getAttribute('href') || im.getAttributeNS('http://www.w3.org/1999/xlink', 'href');
        return null;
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
                g.drawImage(img, 128 - w / 2, 128 - h / 2, w, h);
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
        coins: function () {
            var g = new T.Group();
            [[-0.35, 0, 5], [0.2, 0.1, 8], [0.62, -0.15, 3]].forEach(function (s) {
                for (var k = 0; k < s[2]; k++) {
                    var coin = cyl(0.22, 0.22, 0.06, 0xf5b83d, s[0], 0.035 + k * 0.065, s[1], g, 24);
                    coin.material = mat(0xf5b83d, 0.3, 0.55);
                }
            });
            return { g: g };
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
        sign: function (o) {
            var g = new T.Group();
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
            if (o.text) printOn(boardTex(o.text, '', '#121824', 520, 184, 66), 1.3, 0.46, function (x, y) {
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
            var g = new T.Group(), page = new T.Group();
            page.position.set(0, 0.48, 0);
            page.rotation.x = -0.22;
            box(0.95, 0.95, 0.05, 0x334155, 0, 0, -0.03, page);
            plate(0.9, 0.9, texCanvas(256, 256, function (gx) {
                gx.fillStyle = '#ffffff';
                gx.fillRect(0, 0, 256, 256);
                gx.fillStyle = '#f05252';
                gx.fillRect(0, 0, 256, 70);
                var parts = String(o.text || '').split(' ');
                fit(gx, parts.length > 1 ? parts.slice(1).join(' ') : 'DAY', 128, 36, 220, 34, 800, '#ffffff');
                fit(gx, parts[0] || '1', 128, 160, 220, 110, 800, '#121824');
            }), 0, 0, 0.001, page);
            g.add(page);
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
        SCENES.forEach(function (sc) {
            var root = new T.Group();
            root.position.copy(sp.at);
            root.scale.set(sp.s, sp.s, sp.s);
            root.visible = false;
            pack.scene.add(root);
            var pic = ((CFG.photos || {})[sc.id] || {}).pic || '';
            var items = (sc.objects || []).map(function (o, i) {
                if (o.kind === 'picture') o = Object.assign({}, o, { src: pic });
                var made = (KIT[o.kind] || KIT.box)(o, i);
                var holder = new T.Group();
                var lift = +o.lift || FLOATS[o.kind] || 0;
                holder.position.set(+o.x || 0, lift, +o.z || 0);
                holder.rotation.y = (+o.turn || 0) * Math.PI / 180;
                var s = +o.size || 1;
                holder.scale.set(s, s, s);
                var inner = new T.Group();
                inner.add(made.g);
                holder.add(inner);
                root.add(holder);
                var bb = new T.Box3().setFromObject(made.g);
                var h = Math.max(0.3, bb.max.y);
                var shadow = lift ? null : stageShadow(holder, 0, 0.012, 0, 0.5 * Math.max(0.6, bb.max.x - bb.min.x), 0.42, 0.16);
                if (made.bars) made.bars.forEach(function (b) { setBar(b, 0.02); });
                return { o: o, i: i, holder: holder, inner: inner, made: made, top: lift + h * s, mid: lift + h * s * 0.55, t: +o.t || sc.t0,
                         base: lift, r: 0.5 * s * Math.max(0.4, bb.max.x - bb.min.x, bb.max.z - bb.min.z),
                         shadow: shadow, sh0: shadow ? shadow.scale.clone() : null };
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
                return { t: +ln.t || sc.t0, dots: dots };
            }).filter(Boolean);
            dioramas.push({ sc: sc, root: root, items: items, links: links });
        });
        // Back to back: the camera stays down and hands over at the shared boundary.
        dioramas.sort(function (a, b) { return a.sc.t0 - b.sc.t0; });
        for (var j = 1; j < dioramas.length; j++) {
            var A = dioramas[j - 1], B = dioramas[j];
            if (Math.abs(B.sc.t0 - A.sc.t1) < 0.25) {
                var cut = (A.sc.t1 + B.sc.t0) / 2;
                A.cutOut = cut;
                B.cutIn = cut;
                B.joinIn = A;
            }
        }
    }
    function sceneWeight(d, t) {
        var a = d.cutIn != null ? (t >= d.cutIn ? 1 : 0) : ease(t, d.sc.t0 - 0.35, d.sc.t0 + 1.25);
        var b = d.cutOut != null ? (t < d.cutOut ? 1 : 0) : 1 - ease(t, d.sc.t1 - 0.75, d.sc.t1 + 0.45);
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
    function animateDioramas(t, cur) {
        dioramas.forEach(function (d) {
            // A scene that handed over stays a moment while its objects shrink away.
            var on = (cur && cur.d === d) || (d.cutOut != null && t >= d.cutOut - 0.7 && t < d.cutOut + 0.5);
            d.root.visible = !!on;
            if (!on) return;
            d.items.forEach(function (it) {
                var te = it.t, inner = it.inner, o = it.o;
                it.holder.visible = t >= te - 0.02;
                if (!it.holder.visible) return;
                inner.position.set(0, 0, 0);
                inner.rotation.set(0, 0, 0);
                inner.scale.set(1, 1, 1);
                var p = arrive(t, te, te + 0.62);
                if (LOOK === 'popup') {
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
                var leave = leaveOf(d, t, it.i);
                if (leave > 0) {
                    if (LOOK === 'popup') inner.rotation.x -= 1.35 * leave;
                    else inner.scale.multiplyScalar(Math.max(0.001, 1 - leave));
                }
                if (it.shadow) {
                    // The shadow comes and goes with its object (a falling one's shadow grows as it lands).
                    var sk = (o.enter === 'drop' && LOOK !== 'popup' ? ease(t, te, te + 0.55) : p) * (1 - leave);
                    it.shadow.scale.set(it.sh0.x * Math.max(0.001, sk), 1, it.sh0.z * Math.max(0.001, sk));
                    it.shadow.visible = sk > 0.01;
                }
                if (o.loop === 'float' || (FLOATS[o.kind] && o.loop === 'none')) inner.position.y += 0.07 * Math.sin(t * 1.7 + it.i);
                if (o.loop === 'bob') inner.rotation.z = 0.07 * Math.sin(t * 2.1 + it.i);
                if (o.loop === 'spin' || it.made.spin) {
                    var a = (t - te) * 1.3;
                    if (it.made.spin) it.made.spin.rotation.z = -a; else inner.rotation.y = a;
                }
            });
            d.links.forEach(function (ln) {
                var n = ln.dots.length;
                ln.dots.forEach(function (dot, k) {
                    var at = ln.t + (k / n) * 0.8;
                    dot.visible = t >= at && t < d.sc.t1 - 0.2;
                    var s = 1 + 0.35 * Math.max(0, Math.sin((t - at) * 5 - k * 0.7));
                    dot.scale.set(s, s, s);
                });
            });
        });
    }
    function itemPoint(d, it, y) {
        return d.root.localToWorld(new T.Vector3(it.holder.position.x, y, it.holder.position.z));
    }
    // Frame items whole: the target is the middle of their box, and the
    // distance is far enough that each one, from its feet to the top of its
    // label (a bubble floating over a bot included), side to side, sits
    // inside the frame with a margin. Null when there is nothing to frame.
    var FIT_V = 0.84, FIT_H = 0.9;
    function fitPose(d, items, yaw, el) {
        var pts = [];
        items.forEach(function (it) {
            var x = it.holder.position.x, z = it.holder.position.z, r = it.r || 0.5;
            [it.base || 0, it.top + (it.o.label ? 0.6 : 0.15)].forEach(function (y) {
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
        var tv = Math.tan(stage.fov * Math.PI / 360) * FIT_V, th = Math.tan(stage.fov * Math.PI / 360) * stage.aspect * FIT_H;
        var D = 0;
        pts.forEach(function (q) {
            var v = q.clone().sub(c), f = v.dot(F);
            D = Math.max(D, Math.abs(v.dot(U)) / tv - f, Math.abs(v.dot(R)) / th - f);
        });
        return { target: c, dist: D };
    }
    function keyPose(d, key) {
        var sp = stage.spot, it = key.focus >= 0 ? d.items[key.focus] : null;
        var target = it ? itemPoint(d, it, it.mid) : sp.at.clone().add(new T.Vector3(0, 0.75 * sp.s, 0));
        var zoom = Math.max(1, +key.zoom || 1);
        var yaw = (+key.orbit || 0) * Math.PI / 180, dist = sp.dist / zoom * (it ? 0.95 : 1);
        // What the shot is about stays whole: the whole scene for "all"; the
        // focused object with anything stacked on it (a bubble over a bot).
        var group = it ? d.items.filter(function (o) {
            return Math.hypot(o.holder.position.x - it.holder.position.x, o.holder.position.z - it.holder.position.z) < Math.max(0.6, it.r);
        }) : d.items;
        var fit = fitPose(d, group, sp.yaw + yaw, sp.el);
        if (fit && (!it || fit.dist > dist)) {
            target = fit.target;
            dist = Math.max(dist, fit.dist);
        }
        return { target: target, dist: dist, yaw: yaw };
    }
    function sceneCamera(d, t) {
        var r = sceneCameraOwn(d, t);
        if (d.joinIn && t < d.cutIn + 1.6) {
            // Hand over from where the scene before left the camera.
            var p = sceneCamera(d.joinIn, d.cutIn - 0.001);
            var u = ease(t, d.cutIn, d.cutIn + 1.6);
            r = { eye: p.eye.clone().lerp(r.eye, u), at: p.at.clone().lerp(r.at, u) };
        }
        return r;
    }
    function sceneCameraOwn(d, t) {
        var sp = stage.spot, ks = d.sc.camera || [];
        var k = 0;
        for (var i = 0; i < ks.length; i++) if (t >= ks[i].t) k = i;
        d.root.updateMatrixWorld(true);
        var cur = keyPose(d, ks[k] || { focus: -1 }), prev = k > 0 ? keyPose(d, ks[k - 1]) : cur;
        var u = ks[k] ? ease(t, ks[k].t, ks[k].t + 1.6) : 1;
        var target = prev.target.clone().lerp(cur.target, u);
        var dist = lerp(prev.dist, cur.dist, u) * (1 + 0.02 * Math.sin(t * 0.21));
        var yaw = sp.yaw + lerp(prev.yaw, cur.yaw, u) + 0.05 * Math.sin(t * 0.19 + 0.7);
        var el = sp.el + 0.025 * Math.sin(t * 0.23);
        var eye = new T.Vector3(target.x + dist * Math.sin(yaw) * Math.cos(el), target.y + dist * Math.sin(el),
                                target.z + dist * Math.cos(yaw) * Math.cos(el));
        return { eye: eye, at: target };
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
                if (!it.o.label) return;
                var el = document.createElement('div');
                el.className = 's3d-pill';
                el.textContent = it.o.label;
                labelsEl.appendChild(el);
                it.pill = el;
            });
        });
    }
    function updateOverlays(cam, t, cur) {
        overlays();
        if (!labelsEl) return;
        dioramas.forEach(function (d) {
            var on = cur && cur.d === d;
            d.items.forEach(function (it) {
                if (!it.pill) return;
                var a = on ? clamp((cur.w - 0.55) / 0.35, 0, 1) * ease(t, it.t + 0.25, it.t + 0.6)
                    * (d.cutOut != null ? 1 - ease(t, d.cutOut - 0.65, d.cutOut - 0.25) : 1) : 0;
                it.pill.style.opacity = a.toFixed(3);
                if (a <= 0) return;
                var p = itemPoint(d, it, it.top + 0.28).project(cam);
                var x = (p.x + 1) * 960, y = (1 - p.y) * 540;
                it.pill.style.transform = 'translate(' + (x - it.pill.offsetWidth / 2).toFixed(1) + 'px,' + (y - it.pill.offsetHeight).toFixed(1) + 'px)';
            });
        });
        var sc = cur ? cur.d.sc : null;
        if (sc && capFor !== sc.id) {
            capFor = sc.id;
            capEl.querySelector('.k').textContent = sc.kicker || '';
            capEl.querySelector('.t').textContent = sc.title || '';
        }
        var ca = sc && (sc.title || sc.kicker) ? ease(t, sc.t0 + 0.6, sc.t0 + 1.2) * (1 - ease(t, sc.t1 - 0.7, sc.t1 - 0.15)) : 0;
        capEl.style.opacity = ca.toFixed(3);
        capEl.style.transform = 'translateY(' + (24 * (1 - ca)).toFixed(1) + 'px)';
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
    function stageBlur(ctx, gl, bands, k) {
        if (k >= 0.98) return;
        bands.forEach(function (b) {
            ctx.save();
            ctx.filter = 'blur(' + (b[2] * (1 - k)).toFixed(1) + 'px)';
            ctx.beginPath();
            ctx.rect(0, b[0], 1920, b[1]);
            ctx.clip();
            ctx.drawImage(gl, 0, 0, 1920, 1080);
            ctx.restore();
        });
    }
    function paintStage(ctx, t) {
        var dive = diveAt(t);
        var cur = dioramas.length ? sceneState(t) : null;
        animateStage(t, dive, cur ? cur.w * (1 - dive) : 0);
        animateDioramas(t, cur);
        var cam = stageCamera(t, dive, cur);
        pack.renderer.render(pack.scene, cam);
        ctx.fillStyle = STAGE_BG[LOOK] || '#000';
        ctx.fillRect(0, 0, 1920, 1080);
        var wb = whipOf(t).blur;
        if (wb > 0.03) {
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
        if (LOOK === 'tilt') stageBlur(ctx, pack.gl, [[0, 110, 16], [930, 150, 22]], dive);
        if (LOOK === 'tabletop') stageBlur(ctx, pack.gl, [[0, 70, 8], [1010, 70, 10]], dive);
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
        Array.prototype.forEach.call(document.querySelectorAll('#stage > .sc-demo'), function (e) { surfaceEl.appendChild(e); });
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
            ctx.fillStyle = bg;
            ctx.fillRect(0, 0, 1920, 1080);
            ctx.drawImage(pack.gl, 0, 0, 1920, 1080);
            if (LOOK === 'tilt') blurBands(ctx, pack.gl, true);
            if (LOOK === 'tabletop') blurBands(ctx, pack.gl, false);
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
