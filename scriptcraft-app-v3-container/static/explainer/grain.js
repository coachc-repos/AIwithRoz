// Film grain that looks like an old movie (user, 2026-12-05: "the grain effect needs to be dispersed and unequal
// in density across the scene it can't be too evenly spread. It needs to look like an old movie").
//
// One frame of it is painted on a 1920x1080 canvas, on top of the picture:
// - grain of two sizes, thick in some places and thin in others (the patches drift from frame to frame);
// - dust: a few dark or light specks that are there for one frame, now and then a hair;
// - scratches: thin upright lines that stay for a second or two and tremble;
// - the corners a little darker, and the whole frame a little lighter or darker from frame to frame.
// A frame's marks depend on its number alone, so the preview, every render worker and the plate that is laid
// over a clip (explainer_video.grain_plate) draw the same ones. `amount` is the slide's strength (light 0.07,
// medium 0.11, heavy 0.16, less while it fades in and out); everything grows with it.
(function () {
    'use strict';
    var W = 1920, H = 1080, TILE = 256, TILES = 4, REF = 0.16;
    var SPECK = 0.04;                    // the share of points that hold a grain
    var MW = 64, MH = 36, SW = 10, SH = 6, SLOW = 5;          // the density map, its slow patches, frames a patch lasts
    var tiles = null, mask = null, maskCtx = null, maskImg = null;
    function rng(seed) {                 // a small steady random source (the same on every machine)
        var s = seed >>> 0;
        return function () { s = (s + 0x6D2B79F5) >>> 0; var q = Math.imul(s ^ (s >>> 15), 1 | s);
            q = (q + Math.imul(q ^ (q >>> 7), 61 | q)) ^ q; return ((q ^ (q >>> 14)) >>> 0) / 4294967296; };
    }
    function tile(n) {
        var c = document.createElement('canvas');
        c.width = c.height = TILE;
        var x = c.getContext('2d'), img = x.createImageData(TILE, TILE), d = img.data, r = rng(9001 + n * 7919);
        for (var i = 0; i < d.length; i += 4) {
            // Speckles, not a haze (user, 2026-12-18: "the grain is still too dense (even light) it should be more
            // like speckles flickering like old film"): about one point in twenty-five holds a grain and the rest
            // of the frame is clear, so each frame is a scatter of separate specks that the next frame moves.
            var v = r() < 0.6 ? 255 : 0;                  // a light or a dark speck
            d[i] = d[i + 1] = d[i + 2] = v;
            d[i + 3] = r() < SPECK ? Math.round(255 * (0.3 + 0.7 * Math.pow(r(), 1.3))) : 0;
        }
        x.putImageData(img, 0, 0);
        return c;
    }
    function build() {
        tiles = [];
        for (var k = 0; k < TILES; k++) tiles.push(tile(k));
        mask = document.createElement('canvas');
        mask.width = MW; mask.height = MH;
        maskCtx = mask.getContext('2d');
        maskImg = maskCtx.createImageData(MW, MH);
    }
    function slowField(epoch) {          // SW x SH values, the same for every frame of an epoch
        var r = rng(31337 + epoch * 2246822519), out = [];
        for (var i = 0; i < SW * SH; i++) out.push(r());
        return out;
    }
    // How thick the grain is in each part of the frame: large soft patches that drift (two slow fields, blended
    // through the frames between them), broken up by a finer field that is new on every frame.
    function density(n) {
        var e = Math.floor(n / SLOW), f = (n % SLOW) / SLOW, a = slowField(e), b = slowField(e + 1), r = rng(555 + n * 40503);
        var d = maskImg.data, i = 0;
        for (var y = 0; y < MH; y++) {
            var gy = y / (MH - 1) * (SH - 1), y0 = Math.floor(gy), y1 = Math.min(SH - 1, y0 + 1), fy = gy - y0;
            for (var x = 0; x < MW; x++) {
                var gx = x / (MW - 1) * (SW - 1), x0 = Math.floor(gx), x1 = Math.min(SW - 1, x0 + 1), fx = gx - x0;
                var p = function (g) {
                    return (g[y0 * SW + x0] * (1 - fx) + g[y0 * SW + x1] * fx) * (1 - fy) + (g[y1 * SW + x0] * (1 - fx) + g[y1 * SW + x1] * fx) * fy;
                };
                var s = p(a) * (1 - f) + p(b) * f;
                var v = Math.pow(s, 1.9) * 2.1 * (0.55 + 0.9 * r());
                d[i] = d[i + 1] = d[i + 2] = 255;
                d[i + 3] = Math.round(255 * Math.max(0.04, Math.min(1, v)));
                i += 4;
            }
        }
        maskCtx.putImageData(maskImg, 0, 0);
    }
    function paint(cv, n, amount) {
        var g = cv.getContext('2d');
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.globalCompositeOperation = 'source-over';
        g.globalAlpha = 1;
        g.clearRect(0, 0, W, H);
        if (!(amount > 0.001)) return;
        if (!tiles) build();
        var k = Math.min(1.25, amount / REF), r = rng(1 + n * 2654435761);
        // 1. Grain of two sizes.
        var ox = Math.floor(r() * TILE), oy = Math.floor(r() * TILE);
        g.globalAlpha = Math.min(1, amount * 5.5);
        g.fillStyle = g.createPattern(tiles[n % TILES], 'repeat');
        g.translate(-ox, -oy);
        g.fillRect(ox, oy, W, H);
        g.setTransform(1, 0, 0, 1, 0, 0);
        var cx = Math.floor(r() * TILE), cy = Math.floor(r() * TILE), big = 2.6;
        g.imageSmoothingEnabled = true;
        g.globalAlpha = Math.min(1, amount * 4.2);
        g.fillStyle = g.createPattern(tiles[(n + 2) % TILES], 'repeat');
        g.setTransform(big, 0, 0, big, -cx * big, -cy * big);
        g.fillRect(cx, cy, W / big + 1, H / big + 1);
        g.setTransform(1, 0, 0, 1, 0, 0);
        // 2. Thick here, thin there.
        density(n);
        g.globalAlpha = 1;
        g.globalCompositeOperation = 'destination-in';
        g.drawImage(mask, 0, 0, W, H);
        g.globalCompositeOperation = 'source-over';
        // 3. Dust: specks for one frame; now and then a hair.
        var specks = Math.floor((0.25 + r() * r()) * (5 + 16 * k));
        for (var i = 0; i < specks; i++) {
            var sx = r() * W, sy = r() * H, rad = 0.8 + Math.pow(r(), 3) * (3 + 5 * k), dark = r() < 0.72;
            g.globalAlpha = Math.min(1, (0.3 + 0.5 * r()) * (0.45 + 0.6 * k));
            g.fillStyle = dark ? '#0b0a09' : '#f6f0e2';
            g.beginPath();
            g.ellipse(sx, sy, rad * (0.6 + 0.8 * r()), rad * (0.6 + 0.8 * r()), r() * Math.PI, 0, Math.PI * 2);
            g.fill();
        }
        if (r() < 0.012 + 0.05 * k) {
            var hx = r() * W, hy = r() * H, len = 40 + r() * 110, ang = r() * Math.PI * 2;
            g.globalAlpha = Math.min(1, 0.3 + 0.35 * k);
            g.strokeStyle = '#0b0a09';
            g.lineWidth = 1 + r() * 0.8;
            g.beginPath();
            g.moveTo(hx, hy);
            g.quadraticCurveTo(hx + Math.cos(ang + 0.9) * len * 0.6, hy + Math.sin(ang + 0.9) * len * 0.6, hx + Math.cos(ang) * len, hy + Math.sin(ang) * len);
            g.stroke();
        }
        // 4. Scratches: each has its own stretch of frames and its own place, and trembles a little.
        var LIFE = [41, 67, 97], ODDS = [0.5, 0.36, 0.26];
        for (var j = 0; j < 3; j++) {
            var L = LIFE[j], q = rng(7001 + j * 131 + Math.floor(n / L) * 977);
            var on = q() < ODDS[j] * (0.3 + 0.8 * k), x = 80 + q() * (W - 160), f0 = q() * 0.6, f1 = f0 + 0.08 + q() * (0.92 - f0);
            var part = q() < 0.28, y0 = part ? q() * H * 0.5 : 0, y1 = part ? y0 + H * (0.3 + q() * 0.5) : H;
            var light = q() < 0.85, strong = 0.16 + 0.26 * q(), wide = q() < 0.3 ? 2 : 1, ph = (n % L) / L;
            var shake = (r() - 0.5) * 2.4, flick = 0.55 + 0.45 * r();
            if (!on || ph < f0 || ph > f1) continue;
            g.globalAlpha = Math.min(1, strong * flick * (0.5 + 0.6 * k));
            g.fillStyle = light ? '#fff8e6' : '#0b0a09';
            g.fillRect(Math.round(x + shake), y0, wide, y1 - y0);
        }
        // 5. Darker corners, and the frame a little lighter or darker than the one before.
        var vg = g.createRadialGradient(W / 2, H / 2, H * 0.46, W / 2, H / 2, Math.hypot(W, H) / 2 * 1.03);
        vg.addColorStop(0, 'rgba(0,0,0,0)');
        vg.addColorStop(1, 'rgba(0,0,0,' + ((0.05 + 0.25 * k) * (0.9 + 0.2 * r())).toFixed(3) + ')');
        g.globalAlpha = 1;
        g.fillStyle = vg;
        g.fillRect(0, 0, W, H);
        var fl = r();
        g.globalAlpha = fl < 0.5 ? (0.5 - fl) * 2 * (0.01 + 0.045 * k) : (fl - 0.5) * 2 * (0.005 + 0.02 * k);
        g.fillStyle = fl < 0.5 ? '#000000' : '#ffffff';
        g.fillRect(0, 0, W, H);
        g.globalAlpha = 1;
    }
    // How strong the grain is at video time t: the strength of the slide that is on, coming in and going out over
    // FADE seconds (the page and the plate laid over a clip both ask here). `spans`: [{t0, t1, amount}].
    var FADE = 0.2;
    function amount(spans, t) {
        var a = 0;
        for (var i = 0; i < (spans || []).length; i++) {
            var s = spans[i];
            if (t < s.t0 - 0.001 || t >= s.t1) continue;
            var u = Math.min(1, (t - s.t0) / FADE + 0.35, (s.t1 - t) / FADE + 0.35);
            a = Math.max(a, (+s.amount || 0) * Math.max(0, Math.min(1, u)));
        }
        return a;
    }
    window.XVGrain = { paint: paint, amount: amount, frameOf: function (t) { return Math.round(t * 30); }, REF: REF,
                       scratches: function (n, amount) {       // (for tests: the scratches of frame n as [x, y0, y1])
                           var k = Math.min(1.25, amount / REF), out = [], LIFE = [41, 67, 97], ODDS = [0.5, 0.36, 0.26];
                           for (var j = 0; j < 3; j++) {
                               var L = LIFE[j], q = rng(7001 + j * 131 + Math.floor(n / L) * 977);
                               var on = q() < ODDS[j] * (0.3 + 0.8 * k), x = 80 + q() * (W - 160), f0 = q() * 0.6, f1 = f0 + 0.08 + q() * (0.92 - f0);
                               var part = q() < 0.28, y0 = part ? q() * H * 0.5 : 0, y1 = part ? y0 + H * (0.3 + q() * 0.5) : H, ph = (n % L) / L;
                               if (on && ph >= f0 && ph <= f1) out.push([Math.round(x), Math.round(y0), Math.round(y1)]);
                           }
                           return out;
                       } };
})();
