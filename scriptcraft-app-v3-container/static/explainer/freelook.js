/* The graphite look of a free 3D scene (2026-12-27). The user, of the hook's scenes: "jump all over the place and
   are very random -- they are way too colorful way too bright and borderline obnoxious. There needs to be a more
   muted color pallete that is similar to the greyish them, simpler but custom ... The meshy objects don't really
   belong in the free 3D world -- it looks like a cheap game", with four videos as the fidelity to reach: real
   surfaces in natural light, one hero, one accent colour, one slow move a shot.

   Three parts, all worked out from t alone (every render worker draws the same picture):
     1. materials: concrete, steel, paint, paper ... with grain, wear and uneven gloss, at any size without a seam;
     2. a picture made as a camera makes one: contact shading, a polished floor that mirrors, focus, the blur of a
        moving camera, a film tone curve, one grade;
     3. a palette the kit holds, whatever colours a program names: greys, and one accent.
   freescene.js calls XVLook.extend(kit) for a scene whose data says look: 2. Older scenes stay as they are. */
(function () {
    'use strict';
    var T = window.THREE;
    if (!T) return;
    function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
    function lerp(a, b, p) { return a + (b - a) * p; }

    // ---------------------------------------------------------------- 3. the palette
    var ACCENT = '#46c3cf';
    function rgbOf(css) { var k = new T.Color(css == null ? '#8d939b' : css); return [k.r, k.g, k.b]; }     // (r149 keeps a CSS colour as it is written)
    function toHsl(r, g, b) {
        var mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn, h = 0, s = 0;
        if (d > 1e-6) {
            s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
            h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
            h /= 6;
        }
        return [h, s, l];
    }
    function hue2(p, q, t) { if (t < 0) t += 1; if (t > 1) t -= 1; return t < 1 / 6 ? p + (q - p) * 6 * t : t < 0.5 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p; }
    function toRgb(h, s, l) {
        if (s <= 0) return [l, l, l];
        var q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
        return [hue2(p, q, h + 1 / 3), hue2(p, q, h), hue2(p, q, h - 1 / 3)];
    }
    // One colour as this look has it: the accent stays (never at full strength), everything else goes to a grey with a
    // breath of its own hue.
    function muteRgb(r, g, b, accentHue) {
        var k = toHsl(r, g, b), far = Math.abs(k[0] - accentHue);
        far = Math.min(far, 1 - far);
        if (k[1] > 0.3 && far < 0.075) return toRgb(k[0], Math.min(k[1], 0.68), clamp(k[2], 0.04, 0.66));
        return toRgb(k[0], Math.min(k[1] * 0.24, 0.085), Math.min(k[2], 0.86));
    }

    // ---------------------------------------------------------------- 1. the materials
    // One small noise picture that repeats without a seam: r broad blotches, g middle, b fine grain, a pits and scratches.
    var noiseTex = null;
    function seeded(a) { a = a >>> 0; return function () { a = (a + 0x6D2B79F5) | 0; var t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
    function noise() {
        if (noiseTex) return noiseTex;
        var N = 256, out = new Uint8Array(N * N * 4);
        function layer(cells, seed) {
            var rnd = seeded(seed), g = [], i;
            for (i = 0; i < cells * cells; i++) g.push(rnd());
            return function (x, y) {
                var fx = x / N * cells, fy = y / N * cells, x0 = Math.floor(fx), y0 = Math.floor(fy), u = fx - x0, v = fy - y0;
                u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v);
                var a = g[(y0 % cells) * cells + x0 % cells], b = g[(y0 % cells) * cells + (x0 + 1) % cells];
                var c = g[((y0 + 1) % cells) * cells + x0 % cells], d = g[((y0 + 1) % cells) * cells + (x0 + 1) % cells];
                return lerp(lerp(a, b, u), lerp(c, d, u), v);
            };
        }
        function fbm(list) { return function (x, y) { var s = 0, w = 0, k = 1; for (var i = 0; i < list.length; i++) { s += list[i](x, y) * k; w += k; k *= 0.55; } return s / w; }; }
        var R = fbm([layer(4, 11), layer(8, 12), layer(16, 13), layer(32, 14)]), G = fbm([layer(16, 21), layer(32, 22), layer(64, 23)]);
        var B = fbm([layer(64, 31), layer(128, 32)]), pits = layer(48, 41), rnd = seeded(51);
        for (var y = 0; y < N; y++) for (var x = 0; x < N; x++) {
            var i = (y * N + x) * 4, p = pits(x, y);
            out[i] = clamp((R(x, y) - 0.5) * 1.9 + 0.5, 0, 1) * 255;
            out[i + 1] = clamp((G(x, y) - 0.5) * 1.7 + 0.5, 0, 1) * 255;
            out[i + 2] = clamp((B(x, y) - 0.5) * 1.6 + 0.5 + (rnd() - 0.5) * 0.16, 0, 1) * 255;
            out[i + 3] = (p > 0.86 ? 1 - (p - 0.86) / 0.14 : 1) * 255;
        }
        noiseTex = new T.DataTexture(out, N, N, T.RGBAFormat);
        noiseTex.wrapS = noiseTex.wrapT = T.RepeatWrapping;
        noiseTex.magFilter = T.LinearFilter; noiseTex.minFilter = T.LinearMipmapLinearFilter; noiseTex.generateMipmaps = true;
        noiseTex.anisotropy = 4; noiseTex.needsUpdate = true;
        return noiseTex;
    }
    // rough, metal; tone: how much light and dark blotches; fine: grain; gloss: uneven gloss; bump: relief; s: cells a
    // metre (broad, fine); pull: the grain drawn out along x (brushed metal, wood)
    var KINDS = {
        plain:    { rough: 0.62, metal: 0.0, tone: 0.07, fine: 0.03, gloss: 0.14, bump: 0.10, s: [0.35, 3.0] },
        concrete: { rough: 0.80, metal: 0.0, tone: 0.34, fine: 0.14, gloss: 0.26, bump: 0.20, s: [0.13, 1.1], pits: 0.38 },
        polished: { rough: 0.34, metal: 0.0, tone: 0.26, fine: 0.07, gloss: 0.42, bump: 0.05, s: [0.10, 1.1] },
        asphalt:  { rough: 0.92, metal: 0.0, tone: 0.24, fine: 0.55, gloss: 0.10, bump: 1.00, s: [0.09, 3.2], pits: 0.3 },
        plaster:  { rough: 0.90, metal: 0.0, tone: 0.13, fine: 0.07, gloss: 0.10, bump: 0.30, s: [0.22, 2.2] },
        steel:    { rough: 0.40, metal: 1.0, tone: 0.16, fine: 0.20, gloss: 0.34, bump: 0.14, s: [0.30, 1.4], pull: 14 },
        dark:     { rough: 0.50, metal: 0.85, tone: 0.22, fine: 0.12, gloss: 0.36, bump: 0.16, s: [0.30, 2.0] },
        cast:     { rough: 0.66, metal: 0.75, tone: 0.30, fine: 0.30, gloss: 0.24, bump: 0.70, s: [0.40, 4.5] },
        paint:    { rough: 0.42, metal: 0.0, tone: 0.07, fine: 0.03, gloss: 0.30, bump: 0.12, s: [0.30, 3.6] },
        plastic:  { rough: 0.54, metal: 0.0, tone: 0.04, fine: 0.04, gloss: 0.14, bump: 0.18, s: [0.60, 9.0] },
        rubber:   { rough: 0.94, metal: 0.0, tone: 0.10, fine: 0.10, gloss: 0.08, bump: 0.35, s: [0.60, 7.0] },
        paper:    { rough: 0.95, metal: 0.0, tone: 0.05, fine: 0.09, gloss: 0.04, bump: 0.22, s: [0.90, 9.0] },
        wood:     { rough: 0.62, metal: 0.0, tone: 0.34, fine: 0.24, gloss: 0.24, bump: 0.28, s: [0.55, 2.2], pull: 9 },
        fabric:   { rough: 0.98, metal: 0.0, tone: 0.10, fine: 0.30, gloss: 0.04, bump: 0.70, s: [0.70, 14.0] },
        gravel:   { rough: 0.96, metal: 0.0, tone: 0.40, fine: 0.80, gloss: 0.06, bump: 1.80, s: [0.35, 1.8], pits: 0.7 }
    };
    var VERT = 'varying vec3 vXpos;\nvarying vec3 vXnrm;\nuniform vec3 xScale;\n';
    var FRAG = 'varying vec3 vXpos;\nvarying vec3 vXnrm;\nuniform sampler2D xNoise;\nuniform vec4 xAmt;\nuniform vec4 xSize;\nuniform float xPits;\n' +
        'vec4 xTri(vec3 p, vec3 w) { return texture2D(xNoise, p.zy) * w.x + texture2D(xNoise, p.xz) * w.y + texture2D(xNoise, p.xy) * w.z; }\n' +
        'vec4 xBroad; vec4 xFine;\n' +
        'float xHeight() { return (xFine.b * 0.6 + xFine.g * 0.5 + xBroad.g * 0.35) * xFine.a; }\n';
    function dress(m, kind, opts) {
        var K = KINDS[kind] || KINDS.plain, grain = opts && opts.grain != null ? +opts.grain : 1, size = opts && opts.scale ? +opts.scale : 1;
        m.userData.look = kind;
        m.onBeforeCompile = function (sh) {
            sh.uniforms.xNoise = { value: noise() };
            sh.uniforms.xAmt = { value: new T.Vector4(K.tone * grain, K.fine * grain, K.gloss * grain, K.bump * grain * 0.0042) };
            sh.uniforms.xSize = { value: new T.Vector4(K.s[0] / size, K.s[1] / size, K.pull || 1, 0) };
            sh.uniforms.xPits = { value: (K.pits || 0) * grain };
            sh.uniforms.xScale = { value: new T.Vector3(1, 1, 1) };
            if (m.__mirror) { sh.uniforms.xMirror = m.__mirror.tex; sh.uniforms.xMirrorM = m.__mirror.mat; sh.uniforms.xMirrorK = m.__mirror.k; }
            var mir = !!m.__mirror;
            sh.vertexShader = VERT + (mir ? 'uniform mat4 xMirrorM;\nvarying vec4 vXmir;\n' : '') + sh.vertexShader.replace('#include <begin_vertex>',
                '#include <begin_vertex>\n vXpos = position; vXnrm = normal;\n#ifdef USE_INSTANCING\n vXpos += instanceMatrix[3].xyz * 0.731;\n#endif\n' +
                (mir ? ' vXmir = xMirrorM * modelMatrix * vec4(position, 1.0);\n' : ''));
            sh.fragmentShader = FRAG + (mir ? 'uniform sampler2D xMirror;\nuniform vec2 xMirrorK;\nvarying vec4 vXmir;\n' : '') + sh.fragmentShader
                .replace('#include <map_fragment>', '#include <map_fragment>\n vec3 xw = pow(abs(normalize(vXnrm)), vec3(5.0)); xw /= max(1e-4, xw.x + xw.y + xw.z);\n' +
                    ' vec3 xp = vXpos * vec3(1.0 / xSize.z, 1.0, 1.0);\n xBroad = xTri(xp * xSize.x + 0.37, xw); xFine = xTri(xp * xSize.y, xw);\n' +
                    ' diffuseColor.rgb *= max(0.05, 1.0 + (xBroad.r - 0.5) * xAmt.x * 1.6 + (xBroad.g - 0.5) * xAmt.x * 0.7 + (xFine.b - 0.5) * xAmt.y);\n' +
                    ' diffuseColor.rgb *= 1.0 - (1.0 - xFine.a) * xPits;')
                .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\n roughnessFactor = clamp(roughnessFactor + (xBroad.g - 0.5) * xAmt.z + (xFine.g - 0.5) * xAmt.z * 0.5, 0.05, 1.0);')
                .replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n {\n float xh = xHeight() * xAmt.w; vec3 xs = dFdx(-vViewPosition), xt = dFdy(-vViewPosition);\n' +
                    ' vec3 xr1 = cross(xt, normal), xr2 = cross(normal, xs); float xd = dot(xs, xr1);\n float xfade = 1.0 / (1.0 + dot(vViewPosition, vViewPosition) * 0.0012);\n' +
                    ' vec3 xg = sign(xd) * (dFdx(xh) * xr1 + dFdy(xh) * xr2) * xfade;\n normal = normalize(max(abs(xd), 1e-9) * normal - xg);\n }')
                .replace('#include <output_fragment>', (mir ? ' {\n vec2 xuv = vXmir.xy / vXmir.w; float xr = clamp(roughnessFactor, 0.0, 1.0);\n xuv += (vec2(xFine.g, xFine.b) - 0.5) * 0.010 * xr;\n' +
                    ' vec3 xm = texture2D(xMirror, xuv, xMirrorK.y * xr).rgb * 0.5 + texture2D(xMirror, xuv + vec2(0.0, 0.012), xMirrorK.y * xr + 1.0).rgb * 0.5;\n' +
                    ' float xf = 0.16 + 0.84 * pow(1.0 - clamp(dot(normalize(vViewPosition), normal), 0.0, 1.0), 4.0);\n outgoingLight += xm * xf * xMirrorK.x * (1.15 - xr);\n }\n' : '') + '#include <output_fragment>');
        };
        m.customProgramCacheKey = function () { return 'xvlook' + (m.__mirror ? 'm' : ''); };
        return m;
    }

    // ---------------------------------------------------------------- shapes with an edge that catches the light
    function bevelBox(w, h, d, r) {
        r = Math.max(0.0005, Math.min(r, Math.min(w, h, d) * 0.45));
        var x = w / 2, y = h / 2, z = d / 2, pos = [], nor = [], uv = [], idx = [], n = 0;
        function quad(a, b, c, e, na, nb, nc, ne, ua) {
            [a, b, c, e].forEach(function (p) { pos.push(p[0], p[1], p[2]); });
            [na, nb, nc, ne].forEach(function (q) { nor.push(q[0], q[1], q[2]); });
            (ua || [[0, 0], [1, 0], [1, 1], [0, 1]]).forEach(function (q) { uv.push(q[0], q[1]); });
            idx.push(n, n + 1, n + 2, n, n + 2, n + 3); n += 4;
        }
        var A = [[1, 0, 0], [0, 1, 0], [0, 0, 1]], H = [x, y, z], ax, s, t, u, v, k;
        for (ax = 0; ax < 3; ax++) for (s = -1; s <= 1; s += 2) {              // six faces
            u = (ax + 1) % 3; v = (ax + 2) % 3;
            var pt = function (a, b) { var p = [0, 0, 0]; p[ax] = s * H[ax]; p[u] = a * (H[u] - r); p[v] = b * (H[v] - r); return p; };
            var nn = A[ax].map(function (q) { return q * s; });
            var q4 = s > 0 ? [pt(-1, -1), pt(1, -1), pt(1, 1), pt(-1, 1)] : [pt(1, -1), pt(-1, -1), pt(-1, 1), pt(1, 1)];
            quad(q4[0], q4[1], q4[2], q4[3], nn, nn, nn, nn);
        }
        for (ax = 0; ax < 3; ax++) for (s = -1; s <= 1; s += 2) for (t = -1; t <= 1; t += 2) {      // twelve edges
            u = (ax + 1) % 3; v = (ax + 2) % 3;
            var e1 = function (end, onU) { var p = [0, 0, 0]; p[ax] = end * (H[ax] - r); p[u] = s * (H[u] - (onU ? 0 : r)); p[v] = t * (H[v] - (onU ? r : 0)); return p; };
            var nu = [0, 0, 0], nv = [0, 0, 0]; nu[u] = s; nv[v] = t;
            if (s * t < 0) quad(e1(-1, true), e1(1, true), e1(1, false), e1(-1, false), nu, nu, nv, nv);
            else quad(e1(1, true), e1(-1, true), e1(-1, false), e1(1, false), nu, nu, nv, nv);
        }
        for (s = -1; s <= 1; s += 2) for (t = -1; t <= 1; t += 2) for (k = -1; k <= 1; k += 2) {     // eight corners
            var a = [s * x, t * (y - r), k * (z - r)], b = [s * (x - r), t * y, k * (z - r)], c = [s * (x - r), t * (y - r), k * z];
            var tri = s * t * k > 0 ? [a, b, c] : [a, c, b], nr = s * t * k > 0 ? [[s, 0, 0], [0, t, 0], [0, 0, k]] : [[s, 0, 0], [0, 0, k], [0, t, 0]];
            tri.forEach(function (p) { pos.push(p[0], p[1], p[2]); }); nr.forEach(function (q) { nor.push(q[0], q[1], q[2]); });
            uv.push(0, 0, 1, 0, 0, 1); idx.push(n, n + 1, n + 2); n += 3;
        }
        var g = new T.BufferGeometry();
        g.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
        g.setAttribute('normal', new T.Float32BufferAttribute(nor, 3));
        g.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
        g.setIndex(idx);
        return g;
    }

    // ---------------------------------------------------------------- 2. the picture
    var FS = 'varying vec2 vUv;\nvoid main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';
    var quadScene = null, quadCam = null, quadMesh = null;
    function pass(renderer, mat, target) {
        if (!quadScene) {
            quadScene = new T.Scene(); quadCam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1);
            quadMesh = new T.Mesh(new T.PlaneGeometry(2, 2), mat); quadMesh.frustumCulled = false; quadScene.add(quadMesh);
        }
        quadMesh.material = mat;
        renderer.setRenderTarget(target || null);
        renderer.render(quadScene, quadCam);
    }
    function shader(uniforms, frag, defines) {
        var u = {}; Object.keys(uniforms).forEach(function (k) { u[k] = { value: uniforms[k] }; });
        return new T.ShaderMaterial({ uniforms: u, vertexShader: FS, fragmentShader: frag, defines: defines || {}, depthTest: false, depthWrite: false, toneMapped: false });
    }
    var DEPTH = 'uniform sampler2D tDepth; uniform mat4 uInvP; varying vec2 vUv;\n' +
        'vec3 viewAt(vec2 uv) { float d = texture2D(tDepth, uv).x; vec4 p = uInvP * vec4(uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0); return p.xyz / p.w; }\n';
    var P = null;
    function pipeline(renderer, w, h) {
        if (P && P.w === w && P.h === h) return P;
        if (P) P.all.forEach(function (t) { t.dispose(); });
        var hw = Math.max(2, w >> 1), hh = Math.max(2, h >> 1), qw = Math.max(2, w >> 2), qh = Math.max(2, h >> 2);
        var opt = { type: T.HalfFloatType, format: T.RGBAFormat, minFilter: T.LinearFilter, magFilter: T.LinearFilter, depthBuffer: false };
        var main = new T.WebGLRenderTarget(w, h, { type: T.HalfFloatType, minFilter: T.LinearFilter, magFilter: T.LinearFilter, samples: 4 });
        main.depthTexture = new T.DepthTexture(w, h, T.UnsignedIntType);
        main.depthTexture.minFilter = main.depthTexture.magFilter = T.NearestFilter;
        var RT = function (a, b) { return new T.WebGLRenderTarget(a, b, opt); };
        var mirror = new T.WebGLRenderTarget(hw, hh, { type: T.HalfFloatType, minFilter: T.LinearMipmapLinearFilter, magFilter: T.LinearFilter, generateMipmaps: true });
        P = P && P.mats ? { mats: P.mats } : {};
        P.w = w; P.h = h; P.main = main; P.mirror = mirror;
        P.ao = RT(hw, hh); P.ao2 = RT(hw, hh); P.lit = RT(w, h); P.dof = RT(hw, hh);
        P.b = [RT(qw, qh), RT(qw >> 1, qh >> 1), RT(qw >> 2, qh >> 2)]; P.c = [RT(qw, qh), RT(qw >> 1, qh >> 1), RT(qw >> 2, qh >> 2)];
        P.all = [main, mirror, P.ao, P.ao2, P.lit, P.dof].concat(P.b, P.c);
        if (!P.mats) P.mats = {
            ao: shader({ tDepth: null, uInvP: new T.Matrix4(), uRes: new T.Vector2(), uR: 0.9, uScale: 1 }, DEPTH +
                'uniform vec2 uRes; uniform float uR, uScale;\nvoid main() {\n vec3 p = viewAt(vUv); if (-p.z > 900.0) { gl_FragColor = vec4(1.0); return; }\n vec2 e = 1.0 / uRes;\n' +
                ' vec3 r = viewAt(vUv + vec2(e.x, 0.0)) - p, l = p - viewAt(vUv - vec2(e.x, 0.0)), u = viewAt(vUv + vec2(0.0, e.y)) - p, d = p - viewAt(vUv - vec2(0.0, e.y));\n' +
                ' vec3 n = normalize(cross(abs(r.z) < abs(l.z) ? r : l, abs(u.z) < abs(d.z) ? u : d));\n' +
                ' float a = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) * 6.2831853, sum = 0.0;\n' +
                ' for (int k = 0; k < 2; k++) {\n float R = k == 0 ? uR : uR * 0.22; float px = min(R * uScale / -p.z, 0.22); float s0 = 0.0;\n' +
                '  for (int i = 0; i < 9; i++) { float f = (float(i) + 0.5) / 9.0, th = a + float(i) * 2.39996; vec2 q = vUv + vec2(cos(th) * uRes.y / uRes.x, sin(th)) * px * sqrt(f);\n' +
                '   vec3 v = viewAt(q) - p; float vv = dot(v, v), vn = dot(v, n); s0 += max(0.0, vn - 0.012 * R - 0.0012 * -p.z) / (vv + 0.02 * R * R) * smoothstep(R * R * 1.8, 0.0, vv) * R; }\n' +
                '  sum += s0 / 9.0 * (k == 0 ? 1.25 : 0.7); }\n gl_FragColor = vec4(clamp(1.0 - sum, 0.0, 1.0), -p.z, 0.0, 1.0);\n}'),
            aoBlur: shader({ tA: null, uDir: new T.Vector2() }, 'uniform sampler2D tA; uniform vec2 uDir; varying vec2 vUv;\nvoid main() { vec2 c = texture2D(tA, vUv).rg; float s = c.r, w = 1.0;\n' +
                ' for (int i = 1; i <= 4; i++) { for (int j = -1; j <= 1; j += 2) { vec2 q = texture2D(tA, vUv + uDir * float(i * j)).rg; float k = exp(-abs(q.g - c.g) * 14.0 / max(c.g * 0.12, 0.05)) * (1.0 - float(i) * 0.16); s += q.r * k; w += k; } }\n gl_FragColor = vec4(s / w, c.g, 0.0, 1.0); }'),
            lit: shader({ tC: null, tA: null, uAO: 1 }, 'uniform sampler2D tC, tA; uniform float uAO; varying vec2 vUv;\nvoid main() { vec4 c = texture2D(tC, vUv); float a = pow(texture2D(tA, vUv).r, uAO); float lum = dot(c.rgb, vec3(0.3, 0.6, 0.1));\n' +
                ' gl_FragColor = vec4(min(c.rgb, vec3(60.0)) * mix(a, 1.0, smoothstep(1.2, 4.0, lum)), 1.0); }'),
            dof: shader({ tC: null, tDepth: null, uInvP: new T.Matrix4(), uFocus: 10, uBlur: 0, uAsp: 1.78 }, DEPTH + 'uniform sampler2D tC; uniform float uFocus, uBlur, uAsp;\n' +
                'float coc(vec2 q) { float z = -viewAt(q).z; return clamp((z - uFocus) / max(z, 0.01), -1.0, 1.0) * uBlur; }\n' +
                'void main() { float c0 = coc(vUv); vec3 s = texture2D(tC, vUv).rgb; float w = 1.0, big = abs(c0);\n' +
                ' for (int i = 1; i < 34; i++) { float f = sqrt(float(i) / 34.0), th = float(i) * 2.39996; vec2 q = vUv + vec2(cos(th), sin(th) * uAsp) * f * uBlur; float c = coc(q);\n' +
                '  float k = smoothstep(f * uBlur * 0.75, f * uBlur * 1.05 + 1e-5, c > c0 ? min(abs(c), abs(c0) * 1.4 + 1e-5) : abs(c)); vec3 g = min(texture2D(tC, q).rgb, vec3(8.0)); s += g * k; w += k; big = max(big, abs(c) * k); }\n gl_FragColor = vec4(s / w, clamp(big / max(uBlur, 1e-5), 0.0, 1.0)); }'),
            bright: shader({ tC: null, uE: new T.Vector2() }, 'uniform sampler2D tC; uniform vec2 uE; varying vec2 vUv;\nvoid main() { vec3 s = vec3(0.0); for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) { vec3 c = min(texture2D(tC, vUv + uE * vec2(float(x), float(y))).rgb, vec3(12.0)); s += c / (1.0 + max(c.r, max(c.g, c.b))); }\n' +
                ' s /= 9.0; s = s / max(1e-3, 1.0 - min(0.98, max(s.r, max(s.g, s.b)))); float l = max(s.r, max(s.g, s.b)); gl_FragColor = vec4(s * smoothstep(0.9, 2.4, l), 1.0); }'),
            blur: shader({ tC: null, uD: new T.Vector2() }, 'uniform sampler2D tC; uniform vec2 uD; varying vec2 vUv;\nvoid main() { vec3 s = texture2D(tC, vUv).rgb * 0.227; s += (texture2D(tC, vUv + uD * 1.385).rgb + texture2D(tC, vUv - uD * 1.385).rgb) * 0.316; s += (texture2D(tC, vUv + uD * 3.231).rgb + texture2D(tC, vUv - uD * 3.231).rgb) * 0.0703; gl_FragColor = vec4(s, 1.0); }'),
            out: shader({ tC: null, tDof: null, tB0: null, tB1: null, tB2: null, tDepth: null, uInvP: new T.Matrix4(), uPrev: new T.Matrix4(), uMB: 0, uBloom: 0.5, uExp: 1, uDof: 0, uRes: new T.Vector2(), uAccent: new T.Vector3(), uVig: 0.34, uCon: 1.22, uSat: 0.94, uFadeIn: 1 },
                DEPTH + 'uniform sampler2D tC, tDof, tB0, tB1, tB2; uniform mat4 uPrev; uniform float uMB, uBloom, uExp, uDof, uVig, uCon, uSat, uFadeIn; uniform vec2 uRes; uniform vec3 uAccent;\n' +
                'const mat3 A = mat3(vec3(1.6605, -0.1246, -0.0182), vec3(-0.5876, 1.1329, -0.1006), vec3(-0.0728, -0.0083, 1.1187));\nconst mat3 B = mat3(vec3(0.6274, 0.0691, 0.0164), vec3(0.3293, 0.9195, 0.0880), vec3(0.0433, 0.0113, 0.8956));\n' +
                'const mat3 IN = mat3(vec3(0.856627153315983, 0.137318972929847, 0.11189821299995), vec3(0.0951212405381588, 0.761241990602591, 0.0767994186031903), vec3(0.0482516061458583, 0.101439036467562, 0.811302368396859));\n' +
                'const mat3 OUTM = mat3(vec3(1.1271005818144368, -0.1413297634984383, -0.14132976349843826), vec3(-0.11060664309660323, 1.157823702216272, -0.11060664309660294), vec3(-0.016493938717834573, -0.016493938717834257, 1.2519364065950405));\n' +
                'vec3 agx(vec3 c) { c = IN * (B * c); c = clamp((log2(max(c, 1e-10)) + 12.47393) / 16.5, 0.0, 1.0); vec3 x2 = c * c, x4 = x2 * x2; c = 15.5 * x4 * x2 - 40.14 * x4 * c + 31.96 * x4 - 6.868 * x2 * c + 0.4298 * x2 + 0.1191 * c - 0.00232;\n' +
                ' float l = dot(c, vec3(0.2126, 0.7152, 0.0722)); c = pow(max(c, 0.0), vec3(uCon)); l = pow(max(l, 0.0), uCon); c = l + (c - l) * 1.18; c = OUTM * c; c = pow(max(c, 0.0), vec3(2.2)); return clamp(A * c, 0.0, 1.0); }\n' +
                'vec3 pic(vec2 q) { vec3 s = texture2D(tC, q).rgb; if (uDof > 0.0) { vec4 d = texture2D(tDof, q); s = mix(s, d.rgb, smoothstep(0.10, 0.45, d.a)); } return s; }\n' +
                'void main() {\n vec3 c = pic(vUv);\n if (uMB > 0.0) { float d = texture2D(tDepth, vUv).x; vec4 now = vec4(vUv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0), was = uPrev * now; vec2 v = (now.xy - was.xy / was.w) * 0.5 * uMB; float m = length(v); if (m > 0.045) v *= 0.045 / m;\n' +
                '  if (m > 0.0006) { vec3 s = c; for (int i = 1; i < 9; i++) s += pic(clamp(vUv + v * (float(i) / 8.0 - 0.5), 0.001, 0.999)); c = s / 9.0; } }\n' +
                ' c += (texture2D(tB0, vUv).rgb * 0.45 + texture2D(tB1, vUv).rgb * 0.35 + texture2D(tB2, vUv).rgb * 0.30) * uBloom;\n c = agx(c * uExp);\n' +
                ' vec2 q = vUv - 0.5; c *= 1.0 - uVig * smoothstep(0.18, 0.86, dot(q, q) * 2.6);\n' +
                ' c = pow(c, vec3(1.0 / 2.2)); float l = dot(c, vec3(0.2126, 0.7152, 0.0722)); float near = smoothstep(0.80, 0.97, dot(normalize(c - l + 1e-5), normalize(uAccent - dot(uAccent, vec3(0.3333)) + 1e-5)));\n' +
                ' c = l + (c - l) * mix(uSat * 0.72, 1.0, near); c *= mix(vec3(0.93, 0.985, 1.085), vec3(1.025, 1.004, 0.965), smoothstep(0.10, 0.72, l));\n' +
                ' c += (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;\n gl_FragColor = vec4(c * uFadeIn, 1.0);\n}')
        };
        return P;
    }
    var mirrorCam = new T.PerspectiveCamera(), prevVP = new T.Matrix4(), tmp = new T.Matrix4();
    function drawMirror(renderer, scene, camera, F) {
        var y = F.y, cp = new T.Vector3().setFromMatrixPosition(camera.matrixWorld);
        if (cp.y <= y + 0.01) return;
        var dir = new T.Vector3(0, 0, -1).applyMatrix4(new T.Matrix4().extractRotation(camera.matrixWorld)), up = new T.Vector3(0, 1, 0).applyMatrix4(new T.Matrix4().extractRotation(camera.matrixWorld));
        mirrorCam.position.set(cp.x, 2 * y - cp.y, cp.z);
        mirrorCam.up.set(up.x, -up.y, up.z).multiplyScalar(-1);
        mirrorCam.up.set(up.x, -up.y, up.z);
        mirrorCam.lookAt(cp.x + dir.x, 2 * y - (cp.y + dir.y), cp.z + dir.z);
        mirrorCam.near = camera.near; mirrorCam.far = camera.far;
        mirrorCam.updateMatrixWorld(); mirrorCam.projectionMatrix.copy(camera.projectionMatrix);
        F.mat.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(mirrorCam.projectionMatrix).multiply(mirrorCam.matrixWorldInverse);
        // only what stands above the floor is mirrored (an oblique near plane, as three's own Reflector does it)
        var pl = new T.Plane().setFromNormalAndCoplanarPoint(new T.Vector3(0, 1, 0), new T.Vector3(0, y - 0.002, 0)).applyMatrix4(mirrorCam.matrixWorldInverse);
        var c4 = new T.Vector4(pl.normal.x, pl.normal.y, pl.normal.z, pl.constant), pm = mirrorCam.projectionMatrix, q = new T.Vector4();
        q.x = (Math.sign(c4.x) + pm.elements[8]) / pm.elements[0]; q.y = (Math.sign(c4.y) + pm.elements[9]) / pm.elements[5]; q.z = -1; q.w = (1 + pm.elements[10]) / pm.elements[14];
        c4.multiplyScalar(2 / c4.dot(q));
        pm.elements[2] = c4.x; pm.elements[6] = c4.y; pm.elements[10] = c4.z + 1; pm.elements[14] = c4.w;
        F.mesh.visible = false; F.hide.forEach(function (o) { o.__was = o.visible; o.visible = false; });
        renderer.setRenderTarget(P.mirror); renderer.clear(); renderer.render(scene, mirrorCam);
        F.mesh.visible = true; F.hide.forEach(function (o) { o.visible = o.__was; });
        F.tex.value = P.mirror.texture;
    }
    // Everything the scene will ever show, drawn once on a very small picture: the shaders are made and the textures are
    // sent to the card before the first frame, so nothing stops when a thing first comes in (2026-12-27: 12 s in software).
    function warm(renderer, kit) {
        var tone = renderer.toneMapping, enc = renderer.outputEncoding, was = [], rt = new T.WebGLRenderTarget(32, 18, { type: T.HalfFloatType, samples: 4 });
        kit.scene.traverse(function (o) { was.push([o, o.visible, o.frustumCulled]); o.visible = true; o.frustumCulled = false; });
        renderer.toneMapping = T.NoToneMapping; renderer.outputEncoding = T.LinearEncoding;
        try { kit.camera.updateMatrixWorld(); renderer.setRenderTarget(rt); renderer.clear(); renderer.render(kit.scene, kit.camera); }
        finally { was.forEach(function (w) { w[0].visible = w[1]; w[0].frustumCulled = w[2]; }); renderer.setRenderTarget(null); rt.dispose(); renderer.toneMapping = tone; renderer.outputEncoding = enc; }
        kit.warmed = true;
    }
    // The frame: the scene in film light, then the camera's own marks on it. `before` puts the camera where it was a
    // moment earlier (for the blur of its move) and back.
    function render(renderer, kit, w, h) {
        var L = kit.look, scene = kit.scene, camera = kit.camera, p = pipeline(renderer, w, h), M = p.mats;
        var tone = renderer.toneMapping, enc = renderer.outputEncoding;
        renderer.toneMapping = T.NoToneMapping; renderer.outputEncoding = T.LinearEncoding;
        try {
            camera.updateMatrixWorld(); camera.updateProjectionMatrix();
            var info = null;
            if (L.floor) { drawMirror(renderer, scene, camera, L.floor); renderer.shadowMap.autoUpdate = false; }
            renderer.setRenderTarget(p.main); renderer.clear(); renderer.render(scene, camera);
            info = { tris: renderer.info.render.triangles, calls: renderer.info.render.calls };
            renderer.shadowMap.autoUpdate = true;
            var invP = camera.projectionMatrixInverse, depth = p.main.depthTexture;
            M.ao.uniforms.tDepth.value = depth; M.ao.uniforms.uInvP.value.copy(invP); M.ao.uniforms.uRes.value.set(p.ao.width, p.ao.height);
            M.ao.uniforms.uR.value = L.aoRadius; M.ao.uniforms.uScale.value = 0.5 * camera.projectionMatrix.elements[5];
            pass(renderer, M.ao, p.ao);
            M.aoBlur.uniforms.tA.value = p.ao.texture; M.aoBlur.uniforms.uDir.value.set(1 / p.ao.width, 0); pass(renderer, M.aoBlur, p.ao2);
            M.aoBlur.uniforms.tA.value = p.ao2.texture; M.aoBlur.uniforms.uDir.value.set(0, 1 / p.ao.height); pass(renderer, M.aoBlur, p.ao);
            M.lit.uniforms.tC.value = p.main.texture; M.lit.uniforms.tA.value = p.ao.texture; M.lit.uniforms.uAO.value = L.ao; pass(renderer, M.lit, p.lit);
            var blur = L.blur > 0 ? L.blur : 0;
            if (blur) {
                M.dof.uniforms.tC.value = p.lit.texture; M.dof.uniforms.tDepth.value = depth; M.dof.uniforms.uInvP.value.copy(invP);
                M.dof.uniforms.uFocus.value = kit.focusNow || 10; M.dof.uniforms.uBlur.value = 0.012 * blur; M.dof.uniforms.uAsp.value = w / h; pass(renderer, M.dof, p.dof);
            }
            M.bright.uniforms.tC.value = p.lit.texture; M.bright.uniforms.uE.value.set(1.4 / w, 1.4 / h); pass(renderer, M.bright, p.b[0]);
            for (var i = 0; i < 3; i++) {
                if (i) { M.blur.uniforms.tC.value = p.b[i - 1].texture; M.blur.uniforms.uD.value.set(0.6 / p.b[i - 1].width, 0); pass(renderer, M.blur, p.b[i]); }
                for (var j = 0; j < 2; j++) {
                    M.blur.uniforms.tC.value = p.b[i].texture; M.blur.uniforms.uD.value.set((1 + j) / p.b[i].width, 0); pass(renderer, M.blur, p.c[i]);
                    M.blur.uniforms.tC.value = p.c[i].texture; M.blur.uniforms.uD.value.set(0, (1 + j) / p.b[i].height); pass(renderer, M.blur, p.b[i]);
                }
            }
            var U = M.out.uniforms;
            U.tC.value = p.lit.texture; U.tDof.value = p.dof.texture; U.uDof.value = blur; U.tB0.value = p.b[0].texture; U.tB1.value = p.b[1].texture; U.tB2.value = p.b[2].texture;
            U.tDepth.value = depth; U.uInvP.value.copy(invP); U.uRes.value.set(w, h); U.uBloom.value = L.bloom; U.uExp.value = L.exposure * (kit.expNow == null ? 1 : kit.expNow); U.uAccent.value.set(L.accent[0], L.accent[1], L.accent[2]);
            U.uVig.value = L.vignette; U.uCon.value = L.contrast; U.uSat.value = L.saturation;
            U.uMB.value = 0;
            if (kit.cameraWas) {                              // where every point stood a 60th of a second before
                tmp.copy(camera.projectionMatrix).multiply(camera.matrixWorldInverse).invert();
                prevVP.copy(kit.cameraWas).multiply(tmp); U.uPrev.value.copy(prevVP); U.uMB.value = 1;
            }
            renderer.outputEncoding = T.LinearEncoding;
            pass(renderer, M.out, null);
            return info;
        } finally { renderer.toneMapping = tone; renderer.outputEncoding = enc; renderer.shadowMap.autoUpdate = true; renderer.setRenderTarget(null); }
    }

    // ================================================================ the kit in this look
    // K: what freescene.js's kit is made of {S, scene, camera, root, data, id, dur, anims, textures, canvasTex, seeded, hashOf, EASE, when, renderer}.
    // The names a program knows stay the same (S.box, S.mat, S.shot ...); what they make is this look's.
    var FONT = '"Inter", "Helvetica Neue", Arial, sans-serif';
    function extend(K) {
        var S = K.S, scene = K.scene, camera = K.camera, root = K.root, data = K.data, anims = K.anims, textures = K.textures;
        // The video's own board gives the accent and the letters, so a 3D scene and the slides beside it are one film.
        var FACE = data.font ? String(data.font) : FONT, narrow = /condensed|oswald|gothic|narrow|impact/i.test(FACE.split(',')[0]);
        var accentCss = data.accent || ACCENT, aRgb = rgbOf(accentCss), aHue = toHsl(aRgb[0], aRgb[1], aRgb[2])[0];
        var aSoft = muteRgb(aRgb[0], aRgb[1], aRgb[2], aHue);
        var L = { ao: 1.35, aoRadius: 0.9, bloom: 0.45, exposure: 1.0, blur: 0, vignette: 0.34, contrast: 1.24, saturation: 0.94, accent: aSoft, floor: null };
        function hex(rgb) { return '#' + rgb.map(function (v) { return ('0' + Math.round(clamp(v, 0, 1) * 255).toString(16)).slice(-2); }).join(''); }
        function mute(css) { if (css === 'accent') return hex(aSoft); var c = rgbOf(css); return hex(muteRgb(c[0], c[1], c[2], aHue)); }
        function lin(css) { return new T.Color(mute(css)).convertSRGBToLinear(); }
        function lamp(css) { var c = rgbOf(css == null ? '#ffffff' : css), k = toHsl(c[0], c[1], c[2]), far = Math.abs(k[0] - aHue); far = Math.min(far, 1 - far);      // (a lamp may be a little warm or cool; only the accent is a colour)
            var q = css === 'accent' ? aSoft : k[1] > 0.3 && far < 0.075 ? toRgb(k[0], Math.min(k[1], 0.62), Math.max(0.5, k[2])) : toRgb(k[0], Math.min(k[1], 0.16), Math.max(0.72, k[2]));
            return new T.Color(q[0], q[1], q[2]).convertSRGBToLinear(); }
        S.accent = hex(aSoft); S.look = L;
        // greys with a name, dark to light, so a set's parts stay apart
        S.tone = { ink: '#14161a', coal: '#1f2227', graphite: '#2e3238', slate: '#454a52', stone: '#6d737c', ash: '#9a9fa7', bone: '#c9c8c4', white: '#e6e4df' };

        // ---- the light: one key from above to one side, a low sky, the room's reflections. No coloured lamps.
        scene.children.slice().forEach(function (o) { if (o.isLight || (o.isObject3D && o.type === 'Object3D' && !o.children.length)) scene.remove(o); });
        var hemi = new T.HemisphereLight(0xdfe6ee, 0x2a2b2e, 0.30), key = new T.DirectionalLight(0xffffff, 2.2);
        key.castShadow = true; key.shadow.mapSize.set(4096, 4096); key.shadow.bias = -0.0002; key.shadow.normalBias = 0.02; key.shadow.radius = 5;
        scene.add(hemi); scene.add(key); scene.add(key.target);
        key.color.copy(lamp('#fff4e6'));
        function aim(o) {
            var from = o.from || [6, 12, 8], at = o.at || [0, 0, 0], r = +o.reach || 16, c = key.shadow.camera;
            key.position.set(at[0] + from[0], at[1] + from[1], at[2] + from[2]); key.target.position.set(at[0], at[1], at[2]); key.target.updateMatrixWorld();
            var far = Math.sqrt(from[0] * from[0] + from[1] * from[1] + from[2] * from[2]);
            c.left = -r; c.right = r; c.top = r; c.bottom = -r; c.near = Math.max(0.1, far - r * 2.5); c.far = far + r * 3; c.updateProjectionMatrix();
            if (o.power != null) key.intensity = +o.power * 1.1;
            if (o.sky != null) hemi.intensity = +o.sky;
            if (o.color) key.color.copy(lamp(o.color));
            key.castShadow = o.shadows !== false;
            return key;
        }
        aim({}); S.sun = function (o) { return aim(o || {}); }; S.key = S.sun;
        function room(kind) {                  // what glossy and metal things mirror
            var env = new T.Scene(), dim = kind === 'dark';
            env.background = new T.Color(dim ? 0x07080a : 0x23262b).convertSRGBToLinear();
            var panel = function (w, h, d, x, y, z, v) { var m = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshBasicMaterial({ color: new T.Color(v, v, v * 1.02) })); m.position.set(x, y, z); env.add(m); };
            if (kind === 'overcast') {
                env.background = new T.Color(0.55, 0.58, 0.62);
                panel(80, 0.5, 80, 0, 26, 0, 1.5); panel(90, 0.5, 90, 0, -9, 0, 0.10);
            } else {
                var k = dim ? 0.55 : 1;
                panel(16, 0.4, 7, -3, 13, 5, 7 * k); panel(0.4, 10, 5, -15, 5, 4, 4.2 * k); panel(0.4, 9, 2.4, 15, 5, -4, 5.5 * k); panel(9, 1.2, 0.4, 5, 8, -15, 3.2 * k);
                panel(60, 0.5, 60, 0, -7, 0, 0.05);
            }
            var gen = new T.PMREMGenerator(K.renderer), rt = gen.fromScene(env, 0.03); gen.dispose();
            env.traverse(function (o) { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
            if (scene.environment) scene.environment.dispose();
            scene.environment = rt.texture; textures.push(rt.texture);
        }
        room('studio');
        var haze = new T.Color(), BG = null;
        function back(lo, hi, near, far) {     // the far background: a soft fall of grey behind everything, the haze's own colour at the horizon
            if (!BG) {
                BG = new T.Mesh(new T.SphereGeometry(1, 32, 24), new T.ShaderMaterial({ side: T.BackSide, depthWrite: false, fog: false, uniforms: { lo: { value: new T.Color() }, hi: { value: new T.Color() } },
                    vertexShader: 'varying vec3 d; void main() { d = position; vec4 p = projectionMatrix * mat4(mat3(modelViewMatrix)) * vec4(position * 100.0, 1.0); gl_Position = p.xyww; }',
                    fragmentShader: 'uniform vec3 lo, hi; varying vec3 d; void main() { float y = normalize(d).y; gl_FragColor = vec4(mix(lo, hi, smoothstep(-0.02, 0.62, y)), 1.0); }' }));
                BG.frustumCulled = false; BG.renderOrder = -10; scene.add(BG); scene.background = null;
            }
            BG.material.uniforms.lo.value.copy(lin(lo)); BG.material.uniforms.hi.value.copy(lin(hi)); haze.copy(lin(lo));
            scene.fog = new T.Fog(haze.clone(), near, far);
        }
        var SKY = { studio: ['#3a3e45', '#121417', 14, 60], dark: ['#1d2024', '#0b0c0e', 12, 52], hall: ['#33373d', '#15171a', 18, 95], overcast: ['#9aa0a7', '#737a83', 30, 260], dusk: ['#565b64', '#23272e', 24, 200], night: ['#1b1f25', '#0a0c0f', 20, 150] };
        S.sky = function (name, o) {
            var alias = { day: 'overcast', noon: 'overcast', desert: 'overcast', space: 'dark' }, v = SKY[Array.isArray(name) ? 'studio' : (alias[name] || name)] || SKY.studio, far = o && +o.haze ? +o.haze : v[3];
            back(v[0], v[1], Math.min(v[2], far * 0.35), far);
            var k = Array.isArray(name) ? 'studio' : (alias[name] || name);
            if (k === 'overcast') { room('overcast'); hemi.intensity = 0.75; key.intensity = 1.9; } else if (k === 'dark' || k === 'night') { room('dark'); hemi.intensity = 0.14; }
            S.__sky = k; return S;
        };
        S.sky('studio');

        // ---- materials: S.mat(colour, {kind: 'concrete' | 'steel' | ..., gloss, metal, glow, map}); a plain colour is 'paint'
        S.mat = function (c, o) {
            o = o || {};
            var kind = o.kind || (o.metal ? (o.metal > 0.7 ? 'steel' : 'dark') : o.gloss > 0.75 ? 'plastic' : 'paint'), q = KINDS[kind] || KINDS.plain;
            var m = new T.MeshStandardMaterial({ color: lin(c == null ? '#6d737c' : c), roughness: o.rough != null ? +o.rough : o.gloss != null && !o.kind ? clamp(0.92 - 0.75 * o.gloss, 0.08, 1) : q.rough,
                                                 metalness: o.metal != null && !o.kind ? clamp(+o.metal, 0, 1) : q.metal });
            m.envMapIntensity = q.metal > 0.5 ? 1.0 : 0.55;
            if (o.map) { m.map = o.map; m.color = new T.Color(0xffffff); }
            if (o.glow) { m.emissive = lamp(o.glow === true ? c : o.glow); m.emissiveIntensity = (o.glowPower == null ? 1 : +o.glowPower) * 2.2; }
            if (o.lights) { m.emissiveMap = o.lights; m.emissive = new T.Color(0xffffff); m.emissiveIntensity = (o.glowPower == null ? 1 : +o.glowPower) * 1.6; }
            if (o.opacity != null && o.opacity < 1) { m.transparent = true; m.opacity = +o.opacity; m.depthWrite = false; }
            if (o.flat) m.flatShading = true;
            if (o.two) m.side = T.DoubleSide;
            return dress(m, kind, o);
        };
        S.glass = function (c, o) { var m = S.mat(c || '#aeb6bf', { kind: 'plain', rough: 0.05, opacity: (o && o.opacity) || 0.16, grain: 0.3 }); m.metalness = 0; m.envMapIntensity = 2.2; m.side = T.DoubleSide; return m; };
        S.texture = function (draw, o) {
            o = o || {};
            var tex = K.canvasTex(Math.min(2048, o.w || 1024), Math.min(2048, o.h || 1024), function (g, w, h) {
                draw(g, w, h);
                var im = g.getImageData(0, 0, w, h), d = im.data;                      // (what a program draws is held to the palette too)
                for (var i = 0; i < d.length; i += 4) { var a = d[i], b = d[i + 1], c = d[i + 2]; if (Math.max(a, b, c) - Math.min(a, b, c) < 10) continue; var q = muteRgb(a / 255, b / 255, c / 255, aHue); d[i] = q[0] * 255; d[i + 1] = q[1] * 255; d[i + 2] = q[2] * 255; }
                g.putImageData(im, 0, 0);
            });
            if (o.repeat) { tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(+o.repeat[0] || 1, +o.repeat[1] || 1); }
            textures.push(tex); return tex;
        };
        function put(m, at, lift, o) {
            m.castShadow = !(o && o.shadows === false); m.receiveShadow = true; m.__lift = lift;
            if (at) m.position.set(+at[0] || 0, (+at[1] || 0) + lift, +at[2] || 0); else m.position.y = lift;
            if (o && o.turn) m.rotation.y = +o.turn;
            if (!(o && o.add === false)) (o && o.parent ? o.parent : root).add(m);
            return m;
        }
        function mt(c, o) { return c && c.isMaterial ? c : S.mat(c, o); }
        S.box = function (w, h, d, c, at, o) { var r = o && o.r != null ? +o.r : clamp(Math.min(w, h, d) * 0.07, 0.002, 0.05); return put(new T.Mesh(bevelBox(w, h, d, r), mt(c, o)), at, h / 2, o); };
        var roundBox = S.rbox;
        S.rbox = function (w, h, d, c, at, o) { return put(roundBox(w, h, d, mt(c, o), null, { r: o && o.r, add: false }), at, h / 2, o); };
        S.cyl = function (r, h, c, at, o) {     // (its rims are turned over a little: a sharp rim catches no light)
            var top = o && o.top != null ? +o.top : r, b = Math.min(0.03, h * 0.12, Math.max(r, top) * 0.12), pts = [[0, 0], [Math.max(0.0001, r - b), 0], [r, b], [top, h - b], [Math.max(0.0001, top - b), h], [0, h]];
            return put(new T.Mesh(lathe(pts, (o && o.sides) || 48), mt(c, o)), at, 0, o);
        };
        function lathe(pts, sides) {            // a turned shape whose corners stay corners: each run of the outline is its own band
            var pos = [], nor = [], uv = [], idx = [], n = 0, i, j;
            for (i = 0; i + 1 < pts.length; i++) {
                var a = pts[i], b = pts[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], len = Math.sqrt(dx * dx + dy * dy) || 1, nx = dy / len, ny = -dx / len;
                for (j = 0; j <= sides; j++) { var th = j / sides * Math.PI * 2, c = Math.cos(th), s = Math.sin(th);
                    pos.push(a[0] * c, a[1], a[0] * s, b[0] * c, b[1], b[0] * s); nor.push(nx * c, ny, nx * s, nx * c, ny, nx * s); uv.push(j / sides, 0, j / sides, 1);
                    if (j < sides) { idx.push(n, n + 1, n + 2, n + 1, n + 3, n + 2); } n += 2; }
            }
            var g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(nor, 3)); g.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); g.setIndex(idx); return g;
        }
        S.lathe = function (profile, c, at, o) {
            if (o && o.sharp) return put(new T.Mesh(lathe(profile, (o && o.sides) || 64), mt(c, o)), at, 0, o);
            return put(new T.Mesh(new T.LatheGeometry(profile.map(function (p) { return new T.Vector2(Math.max(0.0001, p[0]), p[1]); }), (o && o.sides) || 64), mt(c, o)), at, 0, o);
        };
        S.cone = function (r, h, c, at, o) { return put(new T.Mesh(new T.ConeGeometry(r, h, (o && o.sides) || 48), mt(c, o)), at, h / 2, o); };
        S.ball = function (r, c, at, o) { return put(new T.Mesh(new T.SphereGeometry(r, 48, 32), mt(c, o)), at, r, o); };
        S.slab = function (w, d, c, at, o) { var m = put(new T.Mesh(new T.PlaneGeometry(w, d), mt(c, o)), at, 0.004, o); m.rotation.set(-Math.PI / 2, 0, (o && o.turn) || 0); m.castShadow = false; m.material.polygonOffset = true; m.material.polygonOffsetFactor = -2; return m; };
        S.panel = function (w, h, c, at, o) { return put(new T.Mesh(new T.PlaneGeometry(w, h), mt(c, o)), at, h / 2, o); };
        var oldTube = S.tube; S.tube = function (points, r, c, o) { return oldTube(points, r, mt(c || S.tone.coal, o || { kind: 'rubber' }), o); };
        var oldEx = S.extrude; S.extrude = function (points, h, c, at, o) { var b = o && o.bevel != null ? +o.bevel : Math.min(0.02, h * 0.15); return oldEx(points, h, mt(c, o), at, { parent: o && o.parent, add: o && o.add, bevel: b }); };
        // A sheet of paper with a little curl: {lines: 14 (grey rules drawn as text), title: true, stamp: false, bend: 0.03}
        S.sheet = function (w, h, at, o) {
            o = o || {};
            var geo = new T.PlaneGeometry(w, h, 14, 18), p = geo.attributes.position, b = o.bend == null ? 0.03 : +o.bend, i;
            for (i = 0; i < p.count; i++) { var u = p.getX(i) / w + 0.5, v = p.getY(i) / h + 0.5; p.setZ(i, b * h * (Math.pow(Math.abs(u - 0.5) * 2, 2) * 0.5 + Math.pow(Math.max(0, v - 0.75) * 4, 2) * 0.6)); }
            geo.computeVertexNormals();
            var rnd = K.seeded(K.hashOf(K.id + ':sheet' + (o.seed || 0)));
            var tex = S.texture(function (g, W, H) {
                g.fillStyle = '#e9e7e1'; g.fillRect(0, 0, W, H);
                var x = W * 0.1, y = H * 0.09, n = o.lines == null ? 20 : +o.lines, k, row = (H * 0.82) / (n + 3);
                if (o.title !== false) { g.fillStyle = '#2b2e33'; g.fillRect(x, y, W * 0.46, row * 0.62); y += row * 1.7; g.fillStyle = '#7a7e85'; g.fillRect(x, y, W * 0.28, row * 0.32); y += row * 1.3; }
                for (k = 0; k < n; k++) { var end = k % 6 === 5 ? 0.35 + rnd() * 0.3 : 0.74 + rnd() * 0.06; if (k % 6 === 0) y += row * 0.35;
                    var q = x; while (q < x + W * end) { var ww = W * (0.02 + rnd() * 0.07); g.fillStyle = (o.mark && k >= o.mark[0] && k <= o.mark[1]) ? '#1c1e22' : '#8b8f96'; g.fillRect(q, y, Math.min(ww, x + W * end - q), row * 0.30); q += ww + W * 0.012; } y += row * 0.92; }
                if (o.draw) o.draw(g, W, H);
            }, { w: 720, h: Math.round(720 * h / w) });
            return put(new T.Mesh(geo, S.mat('#ffffff', { kind: 'paper', map: tex, two: true, grain: 0.7 })), at, h / 2, o);
        };

        // ---- the places, made with care once, so a scene's own work goes into its hero
        S.ground = function (o) {
            o = o || {};
            var size = +o.size || 400, y = +o.y || 0, m = S.mat(o.color || S.tone.graphite, { kind: o.kind || 'polished', rough: o.rough });
            var mesh = new T.Mesh(new T.PlaneGeometry(size, size), m);
            mesh.rotation.x = -Math.PI / 2; mesh.position.y = y; mesh.receiveShadow = true; root.add(mesh);
            if (o.mirror !== 0 && KINDS[o.kind || 'polished'].rough < 0.7 || o.mirror) {
                var F = { y: y, mesh: mesh, hide: [], tex: { value: null }, mat: { value: new T.Matrix4() }, k: { value: new T.Vector2(o.mirror == null ? 0.55 : +o.mirror, 6.5) } };
                m.__mirror = F; L.floor = F;
            }
            if (o.joints) {                     // saw cuts in a poured floor, every so many metres
                var j = +o.joints, n = Math.min(40, Math.floor(160 / j)), g = new T.InstancedMesh(new T.PlaneGeometry(1, 1), S.mat(S.tone.ink, { kind: 'plain', rough: 1 }), n * 4 + 4), q = 0, mm = new T.Matrix4(), e = new T.Quaternion().setFromEuler(new T.Euler(-Math.PI / 2, 0, 0));
                for (var i = -n; i <= n; i++) { if (q < n * 4 + 3) { mm.compose(new T.Vector3(i * j, y + 0.003, 0), e, new T.Vector3(0.012, 2 * n * j, 1)); g.setMatrixAt(q++, mm); mm.compose(new T.Vector3(0, y + 0.003, i * j), e, new T.Vector3(2 * n * j, 0.012, 1)); g.setMatrixAt(q++, mm); } }
                g.count = q; g.receiveShadow = true; g.frustumCulled = false; root.add(g);
            }
            return mesh;
        };
        // S.stage('studio' | 'hall' | 'yard' | 'table', {...}): the floor, the room, the light and the haze of one place.
        S.stage = function (kind, o) {
            o = o || {};
            var g = new T.Group(), P = { parent: g }, i, k; root.add(g);
            if (kind === 'hall') {              // a long concrete hall: piers down both sides, slots of light in the roof
                var w = +o.w || 16, h = +o.h || 8, len = +o.l || 70, bay = +o.bay || 7, n = Math.ceil(len / bay), ax = o.along === 'x';
                S.sky('hall', { haze: o.haze || 85 });
                S.ground({ kind: 'polished', color: o.floor || '#3a3e44', joints: bay / 2, mirror: o.mirror == null ? 0.6 : o.mirror });
                var con = S.mat(o.wall || '#5b6068', { kind: 'concrete' }), conD = S.mat('#3b3f45', { kind: 'concrete' }), slot = new T.MeshBasicMaterial({ color: new T.Color(1, 0.985, 0.955).multiplyScalar(o.slots == null ? 5 : 5 * o.slots) });
                for (i = 0; i <= n; i++) { var z = -len / 2 + i * bay;
                    [-1, 1].forEach(function (s) { S.box(0.9, h, 1.1, con, [s * w / 2, 0, z], { parent: g, r: 0.03 }); S.box(1.15, 0.35, 1.35, conD, [s * w / 2, 0, z], P);
                        S.box(0.4, h, bay + 0.02, conD, [s * (w / 2 + 0.5), 0, z + bay / 2], { parent: g, r: 0.002 }); });
                    S.box(w + 1, 0.8, 0.6, con, [0, h - 0.8, z], P);
                    var sl = new T.Mesh(new T.BoxGeometry(w * 0.5, 0.05, 0.34), slot); sl.position.set(0, h - 0.04, z + bay / 2); g.add(sl); }
                S.box(w + 3, 0.3, len + bay, conD, [0, h, 0], P); S.box(w + 3, h, 0.5, conD, [0, 0, -len / 2 - 0.6], P);
                [-1, 1].forEach(function (s) { S.box(0.14, 0.14, len, S.mat(S.tone.coal, { kind: 'dark' }), [s * (w / 2 - 0.7), h - 1.35, 0], P); S.box(0.35, 0.08, len, S.mat(S.tone.slate, { kind: 'dark' }), [s * (w / 2 - 1.3), h - 1.55, 0], P); });
                if (ax) g.rotation.y = Math.PI / 2;
                aim({ from: [3.5, 14, 5], at: o.at || [0, 0, 0], reach: +o.reach || 14, power: 1.9, sky: 0.34 });
                g.__inside = [w, h, len];
                key.shadow.camera.near = 0.1; g.traverse(function (x) { if (x.isMesh && x.position.y > h * 0.6) x.castShadow = false; });
            } else if (kind === 'yard') {       // outdoors under an even grey sky: worked ground, a far line of plain buildings in the haze
                S.sky('overcast', { haze: o.haze || 240 });
                S.ground({ kind: o.ground || 'asphalt', color: o.floor || '#4a4e54', mirror: 0 });
                var rnd = K.seeded(K.hashOf(K.id + ':yard')), city = [[], []];
                for (k = 0; k < 64; k++) { var bw = 9 + rnd() * 16, bh = 10 + rnd() * rnd() * 70; city[k % 2].push([(k - 32) * 9 + rnd() * 6, bh, -(95 + rnd() * 70), bw]); }
                city.forEach(function (list, t) { var win = S.texture(function (c, W, H) { c.fillStyle = t ? '#7d838b' : '#8d9299'; c.fillRect(0, 0, W, H); for (var y = 0; y < 16; y++) for (var x = 0; x < 8; x++) { c.fillStyle = rnd() < 0.5 ? '#5e646c' : '#6b7179'; c.fillRect(x * W / 8 + 8, y * H / 16 + 9, W / 8 - 16, H / 16 - 18); } }, { w: 512, h: 1024 });
                    var im = new T.InstancedMesh(new T.BoxGeometry(1, 1, 1), S.mat('#ffffff', { kind: 'plaster', map: win }), list.length), mm = new T.Matrix4();
                    list.forEach(function (b, q) { mm.compose(new T.Vector3(b[0], b[1] / 2, b[2]), new T.Quaternion(), new T.Vector3(b[3], b[1], b[3])); im.setMatrixAt(q, mm); }); im.frustumCulled = false; g.add(im); });
                aim({ from: [-9, 16, 10], at: o.at || [0, 0, 0], reach: +o.reach || 24, power: 1.9, sky: 0.8 });
            } else if (kind === 'table') {      // close to a dark worktop: a thing the size of a hand, a soft fall of light, a short focus
                S.sky('dark', { haze: 26 });
                S.ground({ kind: o.ground || 'plain', color: o.floor || '#2b2e33', size: 60, mirror: o.mirror == null ? 0.35 : o.mirror });
                L.aoRadius = 0.12; L.blur = o.blur == null ? 0.7 : +o.blur;
                aim({ from: [-2.2, 4.2, 1.4], at: o.at || [0, 0, 0], reach: +o.reach || 2.4, power: 2.4, sky: 0.18 });
            } else {                            // 'studio': one floor that runs into the dark, a pool of light where the hero stands
                S.sky('studio', { haze: o.haze || 46 });
                S.ground({ kind: o.ground || 'polished', color: o.floor || '#33373d', mirror: o.mirror });
                aim({ from: [-6, 11, 7], at: o.at || [0, 0, 0], reach: +o.reach || 12, power: 2.3, sky: 0.26 });
            }
            return g;
        };

        // ---- lamps: at most six, white; 'accent' for the one the words are about
        var lamps = 0;
        S.light = function (c, at, o) {
            o = o || {}; var g = new T.Group();
            if (lamps++ < 6) { var p = new T.PointLight(lamp(c || '#ffffff'), Math.min(80, o.power == null ? 26 : +o.power), +o.reach || 14, 2); g.add(p); g.__light = p; }
            if (o.bulb) { var b = new T.Mesh(new T.SphereGeometry(+o.bulb, 20, 14), new T.MeshBasicMaterial({ color: lamp(c || '#ffffff').multiplyScalar(4) })); g.add(b); }
            g.position.set(at[0], at[1], at[2]); (o.parent || root).add(g); return g;
        };
        // A spot from above onto one thing, with a soft edge and its own shadow: S.spot([x, y, z], [tx, ty, tz], {power, angle: degrees}). At most six.
        var spots = 0;
        S.spot = function (from, to, o) {
            o = o || {}; var s = new T.SpotLight(lamp(o.color || '#fffaf2'), (o.power == null ? 1 : +o.power) * 17, 0, (+o.angle || 24) * Math.PI / 180, 0.85, 2), g = new T.Group();
            if (spots++ < 6) { s.castShadow = true; s.shadow.mapSize.set(2048, 2048); s.shadow.bias = -0.0002; s.shadow.normalBias = 0.02; s.shadow.radius = 5; s.shadow.camera.near = 0.3; s.shadow.camera.far = 60;
                s.position.set(from[0], from[1], from[2]); s.target.position.set(to[0], to[1], to[2]); root.add(s); root.add(s.target); g.__light = s; }
            root.add(g); g.__off = true; g.set = function (k) { s.intensity = (o.power == null ? 1 : +o.power) * 17 * k; if (g.__shaft) g.__shaft.material.uniforms.k.value = g.__shaftK * k; };
            if (o.shaft !== 0) {                // the light seen in the air: a soft cone, brighter by the lamp
                var a = new T.Vector3(from[0], from[1], from[2]), b = new T.Vector3(to[0], to[1], to[2]), len = a.distanceTo(b), rad = Math.tan((+o.angle || 24) * Math.PI / 180) * len * 0.92;
                var geo = new T.CylinderGeometry(0.10, rad, len, 48, 1, true); geo.translate(0, -len / 2, 0);
                var cone = new T.Mesh(geo, new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, fog: false,
                    uniforms: { c: { value: lamp(o.color || '#fffaf2') }, k: { value: 0 }, n: { value: noise() }, len: { value: len } },
                    vertexShader: 'varying vec3 vN, vV; varying float h; varying vec3 vP; void main() { vec4 p = modelViewMatrix * vec4(position, 1.0); vN = normalize(normalMatrix * normal); vV = normalize(-p.xyz); h = uv.y; vP = position; gl_Position = projectionMatrix * p; }',
                    fragmentShader: 'uniform vec3 c; uniform float k, len; uniform sampler2D n; varying vec3 vN, vV, vP; varying float h; void main() { float e = abs(dot(normalize(vN), normalize(vV))); float s = texture2D(n, vec2(atan(vP.x, vP.z) * 0.32, 0.2)).r; float q = clamp(h, 0.0, 1.0); gl_FragColor = vec4(c * k * pow(max(e, 0.0), 2.2) * pow(q, 1.3) * smoothstep(0.0, 0.25, q) * (0.65 + 0.7 * s), 1.0); }' }));
                cone.position.copy(a); cone.quaternion.setFromUnitVectors(new T.Vector3(0, -1, 0), b.clone().sub(a).normalize()); cone.renderOrder = 5; cone.frustumCulled = false; g.add(cone);
                g.__shaft = cone; g.__shaftK = 0.055 * (o.shaft == null ? 1 : +o.shaft) * (o.power == null ? 1 : +o.power); cone.material.uniforms.k.value = g.__shaftK; if (L.floor) L.floor.hide.push(cone);
            }
            return g;
        };
        // The light comes up on a lamp or a spot as a word is said: S.lit(lamp, 'word', 0.6)
        S.lit = function (g, at, secs, until) {
            var t0 = K.when(at, 0), d = secs || 0.6, t1 = until == null ? 1e9 : K.when(until, K.dur), l = g.__light, base = l ? l.intensity : 0;
            anims.push(function (t) { var p = clamp((t - t0) / d, 0, 1), q = 1 - clamp((t - t1) / d, 0, 1); var on = p * p * (3 - 2 * p) * q; if (g.__shaft) g.__shaft.material.uniforms.k.value = g.__shaftK * on; if (l) { l.intensity = base * on; if (l.shadow) l.shadow.autoUpdate = l.intensity > 0.01; } });
            return g;
        };

        // ---- words: plain capitals, no pill, no glow
        var signs = [];
        function type(lines, o) {
            var W = 2048, rows = lines.map(function (l) { return { s: String(l.s), px: l.px, c: l.c, w: l.w || 800, ls: l.ls || 0 }; }), H = 0;
            rows.forEach(function (r) { H += r.px * 1.12; });
            var inks = [1, 0], tex = K.canvasTex(W, Math.ceil(H + 40), function (g, w) {
                g.clearRect(0, 0, w, 4096); g.textBaseline = 'alphabetic'; g.textAlign = o.align === 'left' ? 'left' : 'center'; var y = 20;
                rows.forEach(function (r) { var px = r.px; g.font = r.w + ' ' + px + 'px ' + FACE; try { g.letterSpacing = (r.ls * px).toFixed(1) + 'px'; } catch (e) {} while (px > 16 && g.measureText(r.s).width > w - 40) { px -= 4; g.font = r.w + ' ' + px + 'px ' + FACE; try { g.letterSpacing = (r.ls * px).toFixed(1) + 'px'; } catch (e) {} }
                    g.fillStyle = r.c; g.fillText(r.s, o.align === 'left' ? 20 : w / 2, y + r.px * 0.86); y += r.px * 1.12;
                    var ww = g.measureText(r.s).width / w, x0 = o.align === 'left' ? 20 / w : 0.5 - ww / 2; inks[0] = Math.min(inks[0], x0); inks[1] = Math.max(inks[1], x0 + ww); });
            });
            tex.__inks = inks; return tex;
        }
        function sign(tex, w, o) {
            textures.push(tex);
            var h = w * tex.__canvas.height / tex.__canvas.width, m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, fog: false, color: new T.Color(1.9, 1.87, 1.8) }));
            // (the letters stand in the depth picture too: without it the corner shading and the focus of the wall behind them were laid over the words)
            var k = new T.Mesh(m.geometry, new T.MeshBasicMaterial({ map: tex, transparent: true, colorWrite: false, depthWrite: true, alphaTest: 0.5, fog: false }));
            k.renderOrder = 7; k.castShadow = k.receiveShadow = false; k.onBeforeRender = function () { k.material.map = m.material.map; }; k.__mask = true; m.add(k); m.__depth = k;
            m.renderOrder = 6; m.__lift = h / 2; m.__h = h; m.__w = w; m.__inks = tex.__inks || [0, 1]; if (!(o && o.add === false)) signs.push(m); return m;
        }
        // Words standing in the scene: S.title('HACKED', {small: 'real companies', w: 4, at, turn, face: true, align: 'left'})
        S.title = function (big, o) {
            o = o || {};
            var make = function (b, s) { var l = [{ s: String(b).toUpperCase(), px: narrow ? 430 : 300, c: '#f1efe9', ls: narrow ? 0.005 : -0.01 }]; if (s) l.push({ s: String(s).toUpperCase(), px: narrow ? 158 : 112, c: o.accent === false ? '#b9bbbf' : S.accent, w: 700, ls: 0.045 }); return type(l, o); };
            var m = sign(make(big, o.small), +o.w || 4, o); m.__plate = { big: big, small: o.small, make: make };
            put(m, o.at, m.__lift, { parent: o.parent, turn: o.turn, add: o.add }); m.castShadow = m.receiveShadow = false;
            if (o.face) anims.push(function () { m.quaternion.copy(camera.quaternion); });
            return m;
        };
        S.plate = function (o) { o = o || {}; return S.title(o.big, { small: o.small, w: o.w, at: o.at, face: o.face, turn: o.turn, parent: o.parent, add: o.add }); };
        S.setPlate = function (p, big, small) { var k = p.__plate; if (!k || (k.big === big && (small === undefined || k.small === small))) return; k.big = big; if (small !== undefined) k.small = small; var t = k.make(k.big, k.small); p.material.map.dispose(); p.material.map = t; textures.push(t); };
        // A name tag: a thin line and small capitals, turned to the camera.
        S.label = function (text, o) { o = o || {}; var m = sign(type([{ s: String(text).toUpperCase(), px: narrow ? 210 : 150, c: '#eceae5', w: 700, ls: 0.05 }], o), +o.w || 2.4, o); put(m, o.at, m.__lift, { parent: o.parent, add: o.add }); m.castShadow = m.receiveShadow = false; anims.push(function () { m.quaternion.copy(camera.quaternion); }); return m; };
        S.floorText = function (text, o) { o = o || {}; var m = sign(type([{ s: String(text).toUpperCase(), px: 300, c: o.color ? mute(o.color) : '#d8d6d0', w: 800 }], o), (+o.size || 1) * 5.6, o); m.material.color.setScalar(0.75); put(m, o.at, 0.012, { parent: o.parent }); m.rotation.set(-Math.PI / 2, 0, +o.turn || 0); m.renderOrder = 2; m.castShadow = false; return m; };
        S.hud = function (o) { o = o || {}; var t = S.title(o.big, { small: o.small, w: 1, add: false }), d = 10, vh = 2 * Math.tan(camera.fov * Math.PI / 360) * d, vw = vh * camera.aspect, w = vw * (+o.size || 0.24), c = o.corner || 'tr';
            t.scale.setScalar(w); t.position.set((c.indexOf('l') >= 0 ? -1 : 1) * (vw / 2 - w / 2 - vw * 0.04), (c.indexOf('b') >= 0 ? -1 : 1) * (vh / 2 - w * t.__h / 2 - vh * 0.06), -d); t.material.depthTest = false; t.renderOrder = 20; if (t.__depth) { t.__depth.material.depthFunc = T.AlwaysDepth; t.__depth.renderOrder = 21; } camera.add(t); return t; };

        // ---- no library models here: a set of its own, made for the words
        ['model', 'crowd', 'person', 'tree'].forEach(function (k) { S[k] = function () { S.misses.push('model:' + k); return S.group([0, 0, 0]); }; });
        S.hasModel = function () { return false; }; S.models = [];

        // ---- motion: weight, not bounce. A thing slides, turns, drops, opens or is lit; it does not pop out of nothing.
        // The camera: S.shot(key, key, ...) is ONE move through its keys, without a stop at each; {cut: true} on a key starts a new shot.
        var parts = null;
        S.shot = function () {
            var keys = Array.prototype.slice.call(arguments).map(function (k, i) { return { t: K.when(k.t, i === 0 ? 0 : K.dur), p: k.pos, l: k.look, f: +k.fov || 32, cut: !!k.cut, focus: k.focus || null }; }).sort(function (a, b) { return a.t - b.t; });
            parts = []; keys.forEach(function (k, i) { if (!i || k.cut) parts.push([]); parts[parts.length - 1].push(k); });
            return S;
        };
        S.focus = null;
        function hermite(keys, get, i, u, h) {
            var v = function (n) { return get(keys[clamp(n, 0, keys.length - 1)]); }, tm = function (n) { return keys[clamp(n, 0, keys.length - 1)].t; };
            var a = v(i), b = v(i + 1), ma = i === 0 ? 0 : (b - v(i - 1)) / Math.max(1e-3, tm(i + 1) - tm(i - 1)), mb = i + 1 >= keys.length - 1 ? 0 : (v(i + 2) - a) / Math.max(1e-3, tm(i + 2) - tm(i));
            // (no overshoot: a value that turns round at a key is still there)
            if (i > 0 && (a - v(i - 1)) * (b - a) <= 0) ma = 0;
            if (i + 1 < keys.length - 1 && (b - a) * (v(i + 2) - b) <= 0) mb = 0;
            var u2 = u * u, u3 = u2 * u;
            return a * (2 * u3 - 3 * u2 + 1) + ma * h * (u3 - 2 * u2 + u) + b * (-2 * u3 + 3 * u2) + mb * h * (u3 - u2);
        }
        var look = new T.Vector3(), foc = new T.Vector3();
        function pose(t) {
            if (!parts) return -1;
            var n = 0; for (var i = 0; i < parts.length; i++) if (parts[i][0].t <= t + 1e-6) n = i;
            var keys = parts[n], k = 0; for (i = 0; i + 1 < keys.length; i++) if (keys[i].t <= t) k = i;
            if (keys.length === 1) { camera.position.set(keys[0].p[0], keys[0].p[1], keys[0].p[2]); look.set(keys[0].l[0], keys[0].l[1], keys[0].l[2]); }
            else {
                var h = Math.max(1e-3, keys[k + 1].t - keys[k].t), u = clamp((t - keys[k].t) / h, 0, 1), c = [0, 1, 2];
                camera.position.fromArray(c.map(function (x) { return hermite(keys, function (q) { return q.p[x]; }, k, u, h); }));
                look.fromArray(c.map(function (x) { return hermite(keys, function (q) { return q.l[x]; }, k, u, h); }));
                var f = hermite(keys, function (q) { return q.f; }, k, u, h); if (Math.abs(f - camera.fov) > 0.005) { camera.fov = f; camera.updateProjectionMatrix(); }
            }
            camera.lookAt(look);
            return n;
        }
        K.pose = pose;
        K.runCamera = function (t) {
            var was = null, n0;
            if (parts) { n0 = pose(Math.max(0, t - 1 / 60)); camera.updateMatrixWorld(); was = new T.Matrix4().copy(camera.projectionMatrix).multiply(camera.matrixWorldInverse); }
            var n = pose(t); camera.updateMatrixWorld();
            K.cameraWas = was && n === n0 ? was : null;
            if (S.focus) { var f = typeof S.focus === 'function' ? S.focus(t) : S.focus; foc.set(f[0], f[1], f[2]); } else foc.copy(look);
            K.focusNow = Math.max(0.05, foc.applyMatrix4(camera.matrixWorldInverse).z * -1);
        };
        // How the camera moves, for the check: shots, their lengths, the fastest turn (degrees a second) and pace (share of the distance to what it looks at, a second).
        K.moves = function () {
            var out = { shots: parts ? parts.length : 0, lens: [], turn: 0, turnAt: 0, pace: 0, paceAt: 0 }, dt = 1 / 30, dir = new T.Vector3(), d0 = new T.Vector3(), p0 = new T.Vector3(), last = -2;
            if (parts) parts.forEach(function (q, i) { out.lens.push(+((i + 1 < parts.length ? parts[i + 1][0].t : K.dur) - q[0].t).toFixed(2)); });
            for (var t = 0; t <= K.dur; t += dt) { var n = pose(t); dir.copy(look).sub(camera.position); var dist = Math.max(0.01, dir.length()); dir.normalize();
                if (n === last) { var a = Math.acos(clamp(dir.dot(d0), -1, 1)) * 57.2958 / dt, v = camera.position.distanceTo(p0) / dt / dist; if (a > out.turn) { out.turn = +a.toFixed(1); out.turnAt = +t.toFixed(2); } if (v > out.pace) { out.pace = +v.toFixed(2); out.paceAt = +t.toFixed(2); } }
                d0.copy(dir); p0.copy(camera.position); last = n; }
            return out;
        };
        // Words the edge of the picture cuts, or that are too small to read, half a second and a second after they come up.
        // step(t) puts the whole scene at t. [{text, t, why}]
        K.badSigns = function (step) {
            var out = [], first = signs.map(function () { return -1; }), v = new T.Vector3(), ray = new T.Raycaster(), eye = new T.Vector3();
            function shown(o) { for (; o; o = o.parent) if (!o.visible) return false; return true; }
            // how many of 14 places on the words have something solid between them and the camera
            function hidden(m) {
                var solid = [], n = 0; root.traverse(function (o) { if (o.isMesh && !o.__mask && o !== m && o.material && !Array.isArray(o.material) && !o.material.transparent && shown(o)) solid.push(o); });
                camera.getWorldPosition(eye);
                for (var c = 0; c < 7; c++) for (var q = 0; q < 2; q++) {
                    v.set((m.__inks[0] + (m.__inks[1] - m.__inks[0]) * (c + 0.5) / 7 - 0.5) * m.__w, (q - 0.5) * m.__h * 0.4, 0).applyMatrix4(m.matrixWorld);
                    var far = v.distanceTo(eye); ray.set(eye, v.sub(eye).normalize()); ray.near = 0.02; ray.far = far - 0.03;
                    if (ray.intersectObjects(solid, false).length) n++;
                }
                return n;
            }
            for (var t = 0; t <= K.dur; t += 0.1) {
                step(t); scene.updateMatrixWorld();
                signs.forEach(function (m, i) {
                    var on = m.visible && (m.material.opacity == null || m.material.opacity > 0.6); for (var p = m.parent; p && on; p = p.parent) if (!p.visible) on = false;
                    if (!on) { first[i] = -1; return; }
                    if (first[i] < 0) first[i] = t;
                    var age = t - first[i]; if (!(Math.abs(age - 0.5) < 0.051 || Math.abs(age - 1.0) < 0.051)) return;
                    var lo = [9, 9], hi = [-9, -9], behind = false;
                    [[m.__inks[0], 0], [m.__inks[1], 0], [m.__inks[0], 1], [m.__inks[1], 1]].forEach(function (c) { v.set((c[0] - 0.5) * m.__w, (c[1] - 0.5) * m.__h * 0.86, 0).applyMatrix4(m.matrixWorld).project(camera); if (v.z > 1) behind = true; lo[0] = Math.min(lo[0], v.x); lo[1] = Math.min(lo[1], v.y); hi[0] = Math.max(hi[0], v.x); hi[1] = Math.max(hi[1], v.y); });
                    var text = m.__plate ? String(m.__plate.big) : 'a label', why = '';
                    if (behind || lo[0] > 1 || hi[0] < -1 || lo[1] > 1 || hi[1] < -1) why = 'is outside the picture';
                    else if (lo[0] < -0.97 || hi[0] > 0.97 || lo[1] < -0.97 || hi[1] > 0.97) why = 'is cut by the edge of the picture';
                    else if (m.__plate && (hi[1] - lo[1]) * 540 < 60) why = 'is too small to read';
                    else if (m.__plate && hidden(m) >= (age > 0.75 ? 1 : 3)) why = 'is partly hidden behind something';
                    if (why && !out.some(function (q) { return q.text === text; })) out.push({ text: text, t: +t.toFixed(1), why: why });
                });
            }
            return out;
        };
        var oldPop = S.pop;
        S.pop = function (o, at, d) { return S.rise(o, at, d); };
        // A thing comes into the scene with weight: it slides up out of the floor or in from a side and settles. {from: [dx, dy, dz], secs}
        S.rise = function (o, at, secs, from) {
            var t0 = K.when(at, 0), d = Math.max(0.35, Math.min(secs || 0.9, K.dur * 0.5)), p1 = null, f = from || [0, -0.6 * (o.__h || (o.__lift || 0.5) * 2), 0], sign2 = o.material && o.material.map && o.renderOrder === 6;
            anims.push(function (t) { if (!p1) p1 = o.position.clone(); var p = clamp((t - t0) / d, 0, 1), e = 1 - Math.pow(1 - p, 4); o.visible = t >= t0;
                if (sign2) { o.material.opacity = clamp(p * 2.2, 0, 1); o.position.set(p1.x, p1.y - (1 - e) * 0.12 * (o.__h || 1), p1.z); } else o.position.set(p1.x + f[0] * (1 - e), p1.y + f[1] * (1 - e), p1.z + f[2] * (1 - e)); });
            return o;
        };
        // A thing goes at a moment (a cut, not a fade): S.hide(thing, 'word')
        S.hide = function (o, at) { var t0 = K.when(at, K.dur); anims.push(function (t) { if (t >= t0) o.visible = false; }); return o; };
        // Dust thrown up where something lands: S.puff([x, y, z], 'word', {size: 1.5 metres, count, tone})
        var softTex = null;
        S.puff = function (at, when, o) {
            o = o || {}; var t0 = K.when(when, 0), n = Math.min(160, +o.count || 70), R = +o.size || 1.5, rnd = K.seeded(K.hashOf(K.id + ':puff' + at.join() + t0)), geo = new T.BufferGeometry(), pos = new Float32Array(n * 3), q = [], i;
            if (!softTex) { softTex = K.canvasTex(64, 64, function (g) { var k = g.createRadialGradient(32, 32, 0, 32, 32, 32); k.addColorStop(0, 'rgba(255,255,255,1)'); k.addColorStop(0.4, 'rgba(255,255,255,0.42)'); k.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = k; g.fillRect(0, 0, 64, 64); }); textures.push(softTex); }
            for (i = 0; i < n; i++) q.push([rnd() * 6.2832, 0.35 + rnd() * 0.75, rnd() * rnd()]);
            geo.setAttribute('position', new T.BufferAttribute(pos, 3));
            var m = new T.Points(geo, new T.PointsMaterial({ map: softTex, color: lin(o.tone || '#8b8f96'), size: R * 0.85, transparent: true, opacity: 0, depthWrite: false })); m.frustumCulled = false; root.add(m);
            anims.push(function (t) { var a = t - t0; m.visible = a >= 0 && a < 3.2; if (!m.visible) return; var e = 1 - Math.exp(-a * 3.2);
                q.forEach(function (p, k) { pos[k * 3] = at[0] + Math.cos(p[0]) * p[1] * R * e; pos[k * 3 + 1] = at[1] + 0.06 + p[2] * R * 0.55 * e + a * 0.04; pos[k * 3 + 2] = at[2] + Math.sin(p[0]) * p[1] * R * e; }); geo.attributes.position.needsUpdate = true;
                m.material.opacity = 0.085 * Math.min(1, a * 14) * Math.pow(clamp(1 - a / 3.2, 0, 1), 1.6); });
            return m;
        };
        // Pieces of one mesh thrown out at a moment; each falls, turns and comes to rest on the floor:
        // S.burst(sheet, 'word', {count: 30, from: [x, y, z], out: 2.2, up: 2.4, floor: 0, drag: paper 2.6, metal 0.2})
        S.burst = function (mesh, when, o) {
            o = o || {}; var t0 = K.when(when, 0), n = Math.min(400, +o.count || 24), from = o.from || [0, 1, 0], out = +o.out || 2, up = o.up == null ? 2 : +o.up, fl = +o.floor || 0, drag = o.drag == null ? 2.4 : Math.max(0.05, +o.drag), light = drag > 1.2;
            if (mesh.parent) mesh.parent.remove(mesh);
            var im = new T.InstancedMesh(mesh.geometry, mesh.material, n), rnd = K.seeded(K.hashOf(K.id + ':burst' + from.join() + t0)), q = [], m4 = new T.Matrix4(), e = new T.Euler(), qq = new T.Quaternion(), s = new T.Vector3(1, 1, 1), p = new T.Vector3(), g = light ? 5.2 : 9.8;
            im.castShadow = im.receiveShadow = true; im.frustumCulled = false; root.add(im);
            for (var i = 0; i < n; i++) { var a = rnd() * 6.2832, v = out * (0.35 + rnd() * 0.9); q.push({ v: [Math.cos(a) * v, up * (0.4 + rnd() * 0.9), Math.sin(a) * v], o: [(rnd() - 0.5) * (o.box ? o.box[0] : 0.4), (rnd() - 0.5) * (o.box ? o.box[1] : 0.3), (rnd() - 0.5) * (o.box ? o.box[2] : 0.4)], r: [rnd() * 6, rnd() * 6, (rnd() - 0.5) * 9, (rnd() - 0.5) * 9], w: 2 + rnd() * 3, late: rnd() * 0.12 }); }
            q.forEach(function (k) { var y = function (a) { var f = (1 - Math.exp(-drag * a)) / drag; return from[1] + k.o[1] + k.v[1] * f - g / drag * (a - f); }; k.land = 6; for (var a = 0.05; a < 6; a += 0.02) if (y(a) <= fl + 0.01) { k.land = a; break; } });
            anims.push(function (t) { im.visible = t >= t0; if (!im.visible) return;
                q.forEach(function (k, i) { var a0 = Math.max(0, t - t0 - k.late), a = Math.min(a0, k.land), f = (1 - Math.exp(-drag * a)) / drag, down = clamp((a - k.land + 0.35) / 0.35, 0, 1);
                    p.set(from[0] + k.o[0] + k.v[0] * f + (light ? Math.sin(a * k.w + i) * 0.12 * (1 - down) : 0), Math.max(fl + 0.006 + i * 0.0004, from[1] + k.o[1] + k.v[1] * f - g / drag * (a - f)), from[2] + k.o[2] + k.v[2] * f);
                    e.set(lerp(k.r[0] + k.r[2] * a, light ? -Math.PI / 2 : Math.round((k.r[0] + k.r[2] * k.land) / (Math.PI / 2)) * Math.PI / 2, down), light ? lerp(k.r[1], 0, down) : k.r[1], light ? k.r[1] + k.r[3] * a * 0.3 : lerp(k.r[3] * a, Math.round(k.r[3] * k.land / (Math.PI / 2)) * Math.PI / 2, down)); if (a0 <= 0) s.setScalar(0.0001); else s.setScalar(1);
                    qq.setFromEuler(e); m4.compose(p, qq, s); im.setMatrixAt(i, m4); }); im.instanceMatrix.needsUpdate = true; });
            return im;
        };
        // A heavy thing falls and lands on the word: S.drop(thing, 'word', {height: 4}); the camera takes the blow. Returns the thing.
        var hits = [];
        S.drop = function (o, at, opt) { opt = opt || {}; var t1 = K.when(at, 0), h = +opt.height || 4, d = Math.min(0.7, Math.sqrt(2 * h / 22)), y1 = null, tilt = +opt.tilt || 0; hits.push([t1, opt.hit == null ? 1 : +opt.hit]);
            anims.push(function (t) { if (y1 == null) y1 = o.position.y; var p = clamp((t - (t1 - d)) / d, 0, 1); o.visible = t >= t1 - d; o.position.y = y1 + h * (1 - p * p); o.rotation.z = tilt * (1 - p * p); if (t > t1 && t < t1 + 0.25) o.position.y = y1 + Math.sin((t - t1) / 0.25 * Math.PI) * h * 0.012; }); return o; };
        S.hit = function (at, k) { hits.push([K.when(at, 0), k == null ? 1 : +k]); return S; };
        K.shake = function (t) { var s = 0; hits.forEach(function (q) { var a = t - q[0]; if (a >= 0 && a < 0.5) s += q[1] * Math.exp(-a * 11) * Math.sin(a * 62); }); if (Math.abs(s) > 1e-4) { camera.position.y += s * 0.012 * (K.focusNow || 6); camera.rotation.z += s * 0.0035; camera.updateMatrixWorld(); K.cameraWas = null; } };
        // An empty place is not a scene: what the sky, the floor and a ready stage put there is marked, and the check asks how
        // many things of the program's own are in the picture (K.things).
        ['sky', 'ground', 'stage'].forEach(function (n) {
            var f = S[n]; if (typeof f !== 'function') return;
            S[n] = function () { var had = []; scene.traverse(function (o) { had.push(o); }); had = new Set(had); var r = f.apply(S, arguments); scene.traverse(function (o) { if (!had.has(o)) o.__bare = true; }); return r; };
        });
        scene.traverse(function (o) { o.__bare = true; });
        K.things = function () { var n = 0; scene.traverseVisible(function (o) { if ((o.isMesh || o.isPoints) && !o.__bare && !o.__mask) n++; }); return n; };
        K.look = L;
        return K;
    }

    window.XVLook = { extend: extend, render: render, warm: warm, dress: dress, KINDS: KINDS, bevelBox: bevelBox, muteRgb: muteRgb, toHsl: toHsl, rgbOf: rgbOf, noise: noise, ACCENT: ACCENT,
                      free: function () { if (P) { P.all.forEach(function (t) { t.dispose(); }); P = P.mats ? { mats: P.mats } : null; if (P) { P.all = []; } } } };
})();
