/* 🧱 2D surfaces (user, 2026-12-20: "the 2D looks too much like a slide and not a scene ... we need more grit,
   texture, and style", with frames of an episode drawn on a worn slate). A video's slides and 2D scenes sit on
   ONE textured surface instead of flat navy, with that surface's own type, three colours and worn pictures:

     slate   a charcoal blackboard: blotches, wiped smears, dust, hairline scratches, dark corners
     lab     green-black with a fine woven grain and a soft glow
     paper   an old pin board with aged paper

   This file only makes the textures (the same on every machine: every number comes from a seeded source) and
   hands them to the page as CSS variables; the look itself is in design.css under html.surf-<name>. Navy (the
   default) does nothing. No network, nothing paid. */
(function () {
    'use strict';
    var CFG = window.__EXPLAINER || {}, NAME = CFG.surface || '';
    if (!NAME || NAME === 'navy') return;
    var W = 1920, H = 1080, root = document.documentElement;

    function rng(seed) {                      // mulberry32
        var a = seed >>> 0;
        return function () {
            a |= 0; a = a + 0x6D2B79F5 | 0;
            var t = Math.imul(a ^ a >>> 15, 1 | a);
            t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
            return ((t ^ t >>> 14) >>> 0) / 4294967296;
        };
    }
    function canvas(w, h) { var c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
    // Soft clouds: a small random grid, drawn large and smooth, several sizes on top of each other.
    function clouds(x, rnd, layers, strength, light) {
        for (var l = 0; l < layers.length; l++) {
            var n = layers[l], c = canvas(n, Math.max(2, Math.round(n * H / W))), g = c.getContext('2d'), img = g.createImageData(c.width, c.height);
            for (var i = 0; i < img.data.length; i += 4) {
                var v = rnd();
                img.data[i] = img.data[i + 1] = img.data[i + 2] = light ? 255 : 0;
                img.data[i + 3] = Math.round(255 * strength * v * v);
            }
            g.putImageData(img, 0, 0);
            x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high';
            x.drawImage(c, 0, 0, W, H);
        }
    }
    function vignette(x, amount) {
        var g = x.createRadialGradient(W / 2, H / 2, H * 0.35, W / 2, H / 2, H * 1.02);
        g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,' + amount + ')');
        x.fillStyle = g; x.fillRect(0, 0, W, H);
    }
    function specks(x, rnd, n, color, maxR, maxA) {
        for (var i = 0; i < n; i++) {
            var r = 0.4 + rnd() * rnd() * maxR;
            x.globalAlpha = 0.08 + rnd() * maxA;
            x.fillStyle = color;
            x.beginPath(); x.arc(rnd() * W, rnd() * H, r, 0, 6.2832); x.fill();
        }
        x.globalAlpha = 1;
    }
    function scratches(x, rnd, n, color, alpha) {
        x.strokeStyle = color; x.lineCap = 'round';
        for (var i = 0; i < n; i++) {
            var px = rnd() * W, py = rnd() * H, ang = (rnd() - 0.5) * 0.5 + (rnd() < 0.5 ? 0 : Math.PI / 2), len = 30 + rnd() * rnd() * 520;
            x.globalAlpha = alpha * (0.3 + rnd() * 0.7);
            x.lineWidth = 0.5 + rnd() * 0.7;
            x.beginPath(); x.moveTo(px, py);
            x.quadraticCurveTo(px + Math.cos(ang) * len / 2 + (rnd() - 0.5) * 16, py + Math.sin(ang) * len / 2 + (rnd() - 0.5) * 16,
                               px + Math.cos(ang) * len, py + Math.sin(ang) * len);
            x.stroke();
        }
        x.globalAlpha = 1;
    }
    // Where a cloth wiped the board: long faint horizontal bands with soft ends.
    function smears(x, rnd, n, color, alpha) {
        for (var i = 0; i < n; i++) {
            var y = rnd() * H, h = 8 + rnd() * 60, x0 = rnd() * W * 0.6 - 100, w = 500 + rnd() * 1300;
            var g = x.createLinearGradient(x0, 0, x0 + w, 0);
            g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.2 + rnd() * 0.2, color); g.addColorStop(0.7 + rnd() * 0.2, color); g.addColorStop(1, 'rgba(0,0,0,0)');
            x.globalAlpha = alpha * (0.3 + rnd() * 0.7);
            x.fillStyle = g;
            x.fillRect(x0, y, w, h);
        }
        x.globalAlpha = 1;
    }
    // A fine grain laid over the whole frame, pictures too (a small tile, repeated).
    function grainTile(seed, size, alpha, tint) {
        var c = canvas(size, size), g = c.getContext('2d'), img = g.createImageData(size, size), rnd = rng(seed);
        for (var i = 0; i < img.data.length; i += 4) {
            var v = rnd();
            var up = v > 0.5;
            img.data[i] = up ? tint[0] : 0; img.data[i + 1] = up ? tint[1] : 0; img.data[i + 2] = up ? tint[2] : 0;
            img.data[i + 3] = Math.round(255 * alpha * Math.abs(v - 0.5) * 2);
        }
        g.putImageData(img, 0, 0);
        return c.toDataURL('image/png');
    }

    var MAKE = {
        slate: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(20261220);
            x.fillStyle = '#232322'; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [9, 19, 41, 90], 0.085, true);     // lighter blotches, where the chalk dust stayed
            clouds(x, rng(77), [6, 13, 29, 64], 0.2, false);  // darker ones
            smears(x, rnd, 14, 'rgba(255,255,255,0.022)', 1);
            smears(x, rng(5), 8, 'rgba(0,0,0,0.07)', 1);
            scratches(x, rnd, 46, '#e9e4d6', 0.11);
            specks(x, rnd, 420, '#f1ecdf', 1.2, 0.42);
            specks(x, rng(31), 36, '#f1ecdf', 2.6, 0.26);
            vignette(x, 0.58);
            // the worn edge of the frame
            x.strokeStyle = 'rgba(255,255,255,0.05)'; x.lineWidth = 1.5;
            x.strokeRect(14.5, 14.5, W - 29, H - 29);
            return { canvas: c, grain: grainTile(404, 220, 0.2, [255, 250, 235]) };
        },
        lab: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(8842);
            x.fillStyle = '#0e1614'; x.fillRect(0, 0, W, H);
            var g = x.createRadialGradient(W / 2, H * 0.46, 60, W / 2, H * 0.5, H * 0.95);
            g.addColorStop(0, 'rgba(52,104,88,0.34)'); g.addColorStop(1, 'rgba(0,0,0,0)');
            x.fillStyle = g; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [6, 13], 0.2, false);
            // a fine weave: two sets of thin diagonal lines
            x.lineWidth = 1;
            for (var k = -H; k < W + H; k += 5) {
                x.strokeStyle = 'rgba(190,255,230,0.028)';
                x.beginPath(); x.moveTo(k, 0); x.lineTo(k + H, H); x.stroke();
                x.strokeStyle = 'rgba(0,0,0,0.12)';
                x.beginPath(); x.moveTo(k + H, 0); x.lineTo(k, H); x.stroke();
            }
            specks(x, rnd, 160, '#d9fff0', 1.1, 0.3);
            vignette(x, 0.7);
            return { canvas: c, grain: grainTile(909, 200, 0.15, [215, 255, 240]) };
        },
        paper: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(1947);
            x.fillStyle = '#3a2e25'; x.fillRect(0, 0, W, H);             // a dark cork and wood pin board
            clouds(x, rnd, [11, 27, 60], 0.06, true);
            clouds(x, rng(12), [8, 19, 44], 0.15, false);
            specks(x, rnd, 5200, '#1c140e', 2.2, 0.5);                   // the cork's dark flecks
            specks(x, rng(8), 3600, '#b8956a', 1.7, 0.3);                // and its light ones
            scratches(x, rnd, 40, '#120c08', 0.3);
            vignette(x, 0.6);
            return { canvas: c, grain: grainTile(606, 220, 0.2, [255, 240, 215]) };
        }
    };
    var make = MAKE[NAME];
    if (!make) return;
    var got = make();
    root.style.setProperty('--surf-img', 'url("' + got.canvas.toDataURL('image/jpeg', 0.9) + '")');
    root.style.setProperty('--surf-grain', 'url("' + got.grain + '")');
    // The page's own background painters draw this picture where the navy face and its waves were, and (in a 3D
    // look) where the faded world stood behind a flat slide.
    window.XVSurface = { name: NAME, canvas: got.canvas };
})();
