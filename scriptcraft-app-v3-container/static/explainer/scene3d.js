/* Original 3D looks for this frame pipeline. Three.js r149 (MIT).
   tilt, island, tabletop and popup are original scenes.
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
        || LOOK === 'isometric-picture-book' || LOOK === 'crayon-world';
    window.XVBoard = window.XVBoard || { on: false };
    if (!ON || !T) {
        if (ON) window.__err = 'THREE missing';
        return;
    }
    window.XVBoard.on = true;
    window.XVBoard.mode = '3d';
    window.XVBoard.ink = '#e23b2e';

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
    function woodTex() {
        return texCanvas(256, 256, function (g) {
            g.fillStyle = '#8a4a22';
            g.fillRect(0, 0, 256, 256);
            for (var y = 0; y < 256; y += 18) {
                g.fillStyle = (y / 18) % 2 ? '#c47a34' : '#5c3014';
                g.fillRect(0, y, 256, 16);
                g.strokeStyle = 'rgba(40,16,4,0.55)';
                g.beginPath();
                for (var x = 0; x < 260; x += 6) g.lineTo(x, y + 8 + Math.sin(x * 0.05 + y) * 3);
                g.stroke();
            }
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
            scene.background = new T.Color(0x6e5344);
            var table = new T.Mesh(new T.BoxGeometry(16, 0.28, 10), new T.MeshStandardMaterial({
                map: woodTex(), roughness: 0.62, metalness: 0.02, color: srgb(0xffffff)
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

    function paint(ctx, canvas, t) {
        try {
            if (!pack) build();
            var k = window.devicePixelRatio || 1;
            if (canvas.width !== 1920 * k || canvas.height !== 1080 * k) {
                canvas.width = 1920 * k;
                canvas.height = 1080 * k;
                canvas.style.width = '1920px';
                canvas.style.height = '1080px';
            }
            ctx.setTransform(k, 0, 0, k, 0, 0);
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
