/* 🧱 2D surfaces (user, 2026-12-20: "the 2D looks too much like a slide and not a scene ... we need more grit,
   texture, and style", with frames of an episode drawn on a worn slate). A video's slides and 2D scenes sit on
   ONE textured surface instead of flat navy, with that surface's own type, three colours and worn pictures:

     slate   a charcoal blackboard: blotches, wiped smears, dust, hairline scratches, dark corners
     lab     green-black with a fine woven grain and a soft glow
     paper   a scrapbook page: kraft paper, with paper scraps, tape and stickers on it

   This file only makes the textures (the same on every machine: every number comes from a seeded source) and
   hands them to the page as CSS variables; the look itself is in design.css under html.surf-<name>. Navy (the
   default) does nothing. A scene can wear another surface (data-surface on its section): while that scene is
   showing, the page's class and this texture switch to it, and a scene with none keeps the video's surface.
   No network, nothing paid. */
(function () {
    'use strict';
    var CFG = window.__EXPLAINER || {}, NAME = CFG.surface || '', OVERRIDES = CFG.slide_surfaces || {};
    // Navy is the plain face. The script still runs when one scene picks another surface, and when a textured
    // video has a scene that goes back to navy.
    var need = !!(NAME && NAME !== 'navy');
    if (!need) { for (var _id in OVERRIDES) { if (OVERRIDES[_id] && OVERRIDES[_id] !== 'navy') { need = true; break; } } }
    if (!need) return;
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
    // Sparse grain IN the surface: a share of its pixels a little lighter or darker, each on its own (the user,
    // 2026-12-21, of the charcoal board: "looks a bit cloudy vs grainy - add a bit more grain to sparsely").
    function sand(x, rnd, share, alpha) {
        var img = x.getImageData(0, 0, W, H), d = img.data;
        for (var i = 0; i < d.length; i += 4) {
            if (rnd() > share) continue;
            var v = (rnd() - 0.42) * 2 * 255 * alpha;          // (more light grains than dark ones: chalk dust)
            d[i] = Math.max(0, Math.min(255, d[i] + v)); d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + v)); d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + v * 1.04));
        }
        x.putImageData(img, 0, 0);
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
            // (the user's reference, 2026-12-21: "it should look like this": a nearly black board, a fine speckled
            // texture with small mottled patches, a slightly lighter middle, dark edges, and no large soft clouds)
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(20261220);
            x.fillStyle = '#161617'; x.fillRect(0, 0, W, H);
            // (then, with a second reference: "the light has to be dispersed unevenly". No even glow from the middle:
            // three pools of light of different sizes, off the centre, and one side of the board left darker.)
            [[0.62, 0.30, 0.62, 0.085], [0.34, 0.66, 0.42, 0.05], [0.84, 0.72, 0.30, 0.04]].forEach(function (q) {
                var pool = x.createRadialGradient(W * q[0], H * q[1], 20, W * q[0], H * q[1], H * q[2]);
                pool.addColorStop(0, 'rgba(255,255,255,' + q[3] + ')'); pool.addColorStop(1, 'rgba(255,255,255,0)');
                x.fillStyle = pool; x.fillRect(0, 0, W, H);
            });
            var side = x.createLinearGradient(0, 0, W * 0.34, 0);                                   // the darker side
            side.addColorStop(0, 'rgba(0,0,0,0.42)'); side.addColorStop(1, 'rgba(0,0,0,0)');
            x.fillStyle = side; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [70, 150, 320], 0.07, true);       // small mottled patches, where the chalk dust stayed
            clouds(x, rng(77), [56, 120, 260], 0.16, false);  // ... and darker ones
            clouds(x, rng(9), [14], 0.03, true);              // (a trace of unevenness across the board, no more)
            smears(x, rnd, 10, 'rgba(255,255,255,0.014)', 1);
            scratches(x, rnd, 60, '#e6e8ec', 0.07);
            specks(x, rnd, 520, '#eef0f3', 1.0, 0.3);
            specks(x, rng(31), 30, '#eef0f3', 2.2, 0.2);
            clouds(x, rng(41), [480, 640], 0.085, true);      // coarse grain: clumps two or three pixels wide
            sand(x, rng(612), 0.42, 0.11);                    // the grain of the board itself
            // (the grain is IN the board, the background, and nowhere else: user, 2026-12-24, "I wanted grain on
            // the background ONLY". No grain layer over the frame: design.css turns it off on this board.)
            vignette(x, 0.66);
            // the worn edge of the frame
            x.strokeStyle = 'rgba(255,255,255,0.04)'; x.lineWidth = 1.5;
            x.strokeRect(14.5, 14.5, W - 29, H - 29);
            // (paper: a much lighter grain for the torn pieces of paper under the type. User, 2026-12-24, of the
            // full-strength tile in them: "the grain on the paper is way too much".)
            return { canvas: c, grain: grainTile(404, 220, 0.22, [240, 244, 250]), paper: grainTile(405, 220, 0.055, [240, 244, 250]) };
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
        // A scrapbook page (user, 2026-12-20: "the style should be like scrap book"; then, of the kraft page: "STOP
        // USING BROWN color palettes"): the black page of a photo album. Soft charcoal paper with its fibres, the
        // fold of the book, worn lighter edges. What lies on it is white and grey paper.
        paper: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(1947);
            x.fillStyle = '#1b1c20'; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [8, 19, 44, 96], 0.07, true);
            clouds(x, rng(12), [6, 15, 36, 80], 0.2, false);
            for (var k = 0; k < 5200; k++) {                             // fibres
                var fx = rnd() * W, fy = rnd() * H, fa = rnd() * 3.1416, fl = 5 + rnd() * 22;
                x.strokeStyle = rnd() < 0.55 ? 'rgba(255,255,255,' + (0.02 + rnd() * 0.05).toFixed(3) + ')' : 'rgba(0,0,0,' + (0.08 + rnd() * 0.16).toFixed(3) + ')';
                x.lineWidth = 0.6 + rnd() * 0.8;
                x.beginPath(); x.moveTo(fx, fy); x.lineTo(fx + Math.cos(fa) * fl, fy + Math.sin(fa) * fl); x.stroke();
            }
            specks(x, rnd, 500, '#ffffff', 1.2, 0.22);
            var g = x.createLinearGradient(W / 2 - 60, 0, W / 2 + 60, 0);     // the fold of the book
            g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.5, 'rgba(0,0,0,0.4)'); g.addColorStop(0.56, 'rgba(255,255,255,0.05)'); g.addColorStop(1, 'rgba(0,0,0,0)');
            x.fillStyle = g; x.fillRect(W / 2 - 60, 0, 120, H);
            scratches(x, rnd, 24, '#ffffff', 0.1);
            vignette(x, 0.6);
            return { canvas: c, grain: grainTile(606, 220, 0.16, [255, 255, 255]) };
        }
        ,
        // A school chalkboard: dark green, wiped many times, chalk dust along the bottom, in a wooden frame.
        chalk: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(1066);
            x.fillStyle = '#24332c'; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [7, 16, 37, 84], 0.1, true);
            clouds(x, rng(3), [6, 14, 31], 0.2, false);
            smears(x, rnd, 34, 'rgba(255,255,255,0.035)', 1);          // where the eraser went
            smears(x, rng(9), 10, 'rgba(0,0,0,0.08)', 1);
            specks(x, rnd, 700, '#f3efe4', 1.3, 0.35);
            var dust = x.createLinearGradient(0, H - 150, 0, H - 26);      // chalk dust settles at the bottom
            dust.addColorStop(0, 'rgba(243,239,228,0)'); dust.addColorStop(1, 'rgba(243,239,228,0.1)');
            x.fillStyle = dust; x.fillRect(0, H - 150, W, 124);
            vignette(x, 0.4);
            // the wooden frame
            var F = 26, wood = x.createLinearGradient(0, 0, 0, F);
            wood.addColorStop(0, '#9aa0a8'); wood.addColorStop(0.5, '#6e747c'); wood.addColorStop(1, '#474c53');
            x.fillStyle = '#6e747c';                                     // (a brushed grey metal frame: no brown)
            x.fillRect(0, 0, W, F); x.fillRect(0, H - F, W, F); x.fillRect(0, 0, F, H); x.fillRect(W - F, 0, F, H);
            var wr = rng(55);
            for (var k = 0; k < 260; k++) {
                x.strokeStyle = 'rgba(' + (wr() < 0.5 ? '20,22,26' : '210,214,220') + ',' + (0.1 + wr() * 0.2).toFixed(2) + ')';
                x.lineWidth = 1;
                var top = wr() < 0.5, yy = (top ? 0 : H - F) + wr() * F, xx = wr() * W, ll = 40 + wr() * 300;
                x.beginPath(); x.moveTo(xx, yy); x.lineTo(xx + ll, yy + (wr() - 0.5) * 2); x.stroke();
                var left = wr() < 0.5, xv = (left ? 0 : W - F) + wr() * F, yv = wr() * H;
                x.beginPath(); x.moveTo(xv, yv); x.lineTo(xv + (wr() - 0.5) * 2, yv + ll); x.stroke();
            }
            x.strokeStyle = 'rgba(0,0,0,0.5)'; x.lineWidth = 3; x.strokeRect(F + 1.5, F + 1.5, W - 2 * F - 3, H - 2 * F - 3);
            return { canvas: c, grain: grainTile(811, 220, 0.14, [243, 239, 228]) };
        },
        // Old film: a black frame of worn stock, dark corners, long vertical scratches, dust and hairs.
        film: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(1927);
            x.fillStyle = '#141414'; x.fillRect(0, 0, W, H);
            var g = x.createRadialGradient(W / 2, H / 2, 80, W / 2, H / 2, H * 0.9);
            g.addColorStop(0, 'rgba(110,110,112,0.3)'); g.addColorStop(1, 'rgba(0,0,0,0)');
            x.fillStyle = g; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [8, 20, 46], 0.1, true);
            for (var k = 0; k < 26; k++) {                                  // the scratches run down the reel
                var sx = rnd() * W, a = 0.05 + rnd() * 0.16;
                x.strokeStyle = 'rgba(240,232,210,' + a.toFixed(3) + ')'; x.lineWidth = 0.6 + rnd() * 1.2;
                x.beginPath(); x.moveTo(sx, rnd() * H * 0.3);
                x.lineTo(sx + (rnd() - 0.5) * 14, H * (0.6 + rnd() * 0.4)); x.stroke();
            }
            specks(x, rnd, 380, '#f0f0f0', 2.2, 0.4);
            specks(x, rng(4), 160, '#000000', 3.4, 0.5);
            scratches(x, rnd, 30, '#f0f0f0', 0.22);                         // hairs
            vignette(x, 0.86);
            return { canvas: c, grain: grainTile(1927, 200, 0.34, [240, 240, 240]) };
        }
        ,
        // gritty-redplate-news-doc: near black, heavy dark corners, film grain. The type and the red plates do the work.
        redplate: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(7070);
            var g = x.createLinearGradient(0, 0, W, H);
            g.addColorStop(0, '#16181d'); g.addColorStop(0.55, '#0c0d11'); g.addColorStop(1, '#101521');
            x.fillStyle = g; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [7, 17, 40], 0.07, true);
            clouds(x, rng(2), [6, 13], 0.22, false);
            specks(x, rnd, 240, '#ffffff', 1.1, 0.25);
            vignette(x, 0.9);
            return { canvas: c, grain: grainTile(7070, 200, 0.3, [255, 255, 255]) };
        },
        // noir-crt-sci-fi-wireframe: space black into dark navy, the scan lines of an old tube, a faint wire grid
        // falling away into a well at the bottom.
        noir: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(1959);
            var g = x.createRadialGradient(W / 2, H * 0.42, 60, W / 2, H * 0.5, H * 1.05);
            g.addColorStop(0, '#0d2140'); g.addColorStop(0.55, '#0a192f'); g.addColorStop(1, '#000000');
            x.fillStyle = g; x.fillRect(0, 0, W, H);
            // the wireframe floor: lines to a vanishing point, and rings closing in on it
            x.strokeStyle = 'rgba(120,190,255,0.10)'; x.lineWidth = 1;
            var vx = W / 2, vy = H * 0.62;
            for (var k = -14; k <= 14; k++) { x.beginPath(); x.moveTo(vx + k * 26, vy); x.lineTo(vx + k * 330, H + 40); x.stroke(); }
            for (var q = 1; q <= 9; q++) { var yy = vy + Math.pow(q / 9, 2.1) * (H - vy + 30); x.beginPath(); x.ellipse(vx, yy, 120 + q * q * 26, 10 + q * q * 2.2, 0, 0, 6.2832); x.stroke(); }
            specks(x, rnd, 320, '#dfeaff', 1.3, 0.5);                    // stars
            for (var y = 0; y < H; y += 3) { x.fillStyle = 'rgba(0,0,0,0.20)'; x.fillRect(0, y, W, 1); }      // scan lines
            vignette(x, 0.8);
            return { canvas: c, grain: grainTile(1959, 200, 0.22, [220, 235, 255]) };
        },
        // grunge-collage-macro-3d: a dark studio lit purple from one side and cyan from the other, under a worn
        // print: halftone dots in the corners, dust, scratches, a torn white strip.
        grunge: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(8812);
            x.fillStyle = '#0c0a12'; x.fillRect(0, 0, W, H);
            var p = x.createRadialGradient(W * 0.12, H * 0.3, 40, W * 0.12, H * 0.3, W * 0.62);
            p.addColorStop(0, 'rgba(150,60,255,0.42)'); p.addColorStop(1, 'rgba(150,60,255,0)');
            x.fillStyle = p; x.fillRect(0, 0, W, H);
            var cy = x.createRadialGradient(W * 0.9, H * 0.72, 40, W * 0.9, H * 0.72, W * 0.6);
            cy.addColorStop(0, 'rgba(0,229,255,0.30)'); cy.addColorStop(1, 'rgba(0,229,255,0)');
            x.fillStyle = cy; x.fillRect(0, 0, W, H);
            clouds(x, rnd, [9, 22, 50], 0.1, true);
            clouds(x, rng(4), [7, 16], 0.3, false);
            // halftone: dots that grow toward two corners
            for (var hy = 0; hy < H; hy += 14) for (var hx = (hy / 14 % 2) * 7; hx < W; hx += 14) {
                var d = Math.min(Math.hypot(hx - W, hy) / (W * 0.5), Math.hypot(hx, hy - H) / (W * 0.5)), r = (1 - d) * 5.2;
                if (r > 0.5) { x.fillStyle = 'rgba(255,255,255,0.10)'; x.beginPath(); x.arc(hx, hy, r, 0, 6.2832); x.fill(); }
            }
            scratches(x, rnd, 120, '#ffffff', 0.2);
            specks(x, rnd, 900, '#ffffff', 2.0, 0.4);
            specks(x, rng(6), 500, '#000000', 3.0, 0.6);
            vignette(x, 0.7);
            return { canvas: c, grain: grainTile(8812, 180, 0.36, [255, 255, 255]) };
        },
        // glassmorphic-3d-tech: a deep midnight room: a navy wall, a dark glass floor that catches the light, soft
        // discs of light out of focus. Clean: almost no grain.
        glass: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(4004), hz = H * 0.7;
            var g = x.createLinearGradient(0, 0, 0, hz);
            g.addColorStop(0, '#0a1931'); g.addColorStop(1, '#071224');
            x.fillStyle = g; x.fillRect(0, 0, W, hz);
            var f = x.createLinearGradient(0, hz, 0, H);
            f.addColorStop(0, '#0b1d38'); f.addColorStop(0.25, '#071326'); f.addColorStop(1, '#050b14');
            x.fillStyle = f; x.fillRect(0, hz, W, H - hz);
            var glow = x.createRadialGradient(W / 2, hz, 20, W / 2, hz, W * 0.5);
            glow.addColorStop(0, 'rgba(0,229,255,0.16)'); glow.addColorStop(1, 'rgba(0,229,255,0)');
            x.fillStyle = glow; x.fillRect(0, hz - 260, W, 520);
            x.fillStyle = 'rgba(0,229,255,0.22)'; x.fillRect(0, hz, W, 1.5);
            for (var k = 0; k < 46; k++) {                                // bokeh
                var bx = rnd() * W, by = rnd() * hz * 0.95, br = 8 + rnd() * rnd() * 70, col = rnd() < 0.7 ? '0,229,255' : '255,107,0';
                var bg = x.createRadialGradient(bx, by, 0, bx, by, br);
                bg.addColorStop(0, 'rgba(' + col + ',' + (0.05 + rnd() * 0.1).toFixed(3) + ')'); bg.addColorStop(0.8, 'rgba(' + col + ',0.03)'); bg.addColorStop(1, 'rgba(' + col + ',0)');
                x.fillStyle = bg; x.beginPath(); x.arc(bx, by, br, 0, 6.2832); x.fill();
            }
            vignette(x, 0.55);
            return { canvas: c, grain: grainTile(4004, 200, 0.06, [255, 255, 255]) };
        },
        // slate-cyan-dotgrid-hybrid (its slide side): crisp off-white with a dot grid.
        dotgrid: function () {
            var c = canvas(W, H), x = c.getContext('2d');
            x.fillStyle = '#f5f5f7'; x.fillRect(0, 0, W, H);
            x.fillStyle = '#c4c8d0';
            for (var y = 30; y < H; y += 40) for (var xx = 30; xx < W; xx += 40) { x.beginPath(); x.arc(xx, y, 1.9, 0, 6.2832); x.fill(); }
            var v = x.createRadialGradient(W / 2, H / 2, H * 0.5, W / 2, H / 2, H * 1.05);
            v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(60,70,90,0.16)');
            x.fillStyle = v; x.fillRect(0, 0, W, H);
            return { canvas: c, grain: grainTile(55, 200, 0.05, [0, 0, 0]) };
        },
        // paper-mint-splitscreen-saas: bright textured off-white paper with a soft dark edge.
        mint: function () {
            var c = canvas(W, H), x = c.getContext('2d'), rnd = rng(2025);
            var g = x.createLinearGradient(0, 0, W, H);
            g.addColorStop(0, '#f8f9fa'); g.addColorStop(1, '#e9ecef');
            x.fillStyle = g; x.fillRect(0, 0, W, H);
            for (var k = 0; k < 3600; k++) {                              // paper fibres
                var fx = rnd() * W, fy = rnd() * H, fa = rnd() * 3.1416, fl = 4 + rnd() * 16;
                x.strokeStyle = rnd() < 0.5 ? 'rgba(255,255,255,0.5)' : 'rgba(90,100,115,' + (0.03 + rnd() * 0.05).toFixed(3) + ')';
                x.lineWidth = 0.6 + rnd() * 0.6;
                x.beginPath(); x.moveTo(fx, fy); x.lineTo(fx + Math.cos(fa) * fl, fy + Math.sin(fa) * fl); x.stroke();
            }
            var v = x.createRadialGradient(W / 2, H / 2, H * 0.5, W / 2, H / 2, H * 1.1);
            v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(70,80,100,0.2)');
            x.fillStyle = v; x.fillRect(0, 0, W, H);
            return { canvas: c, grain: grainTile(2025, 200, 0.07, [0, 0, 0]) };
        }
    };
    function textured(name) { return !!(name && name !== 'navy' && MAKE[name]); }
    var cache = {};
    function built(name) {
        if (!cache[name]) cache[name] = MAKE[name]();
        return cache[name];
    }
    var active = '', lastTick = -1;
    function paint(name) {
        name = textured(name) ? name : 'navy';
        if (name === active) return;
        active = name;
        [root, document.body].forEach(function (el) {
            if (!el) return;
            var drop = [];
            for (var i = 0; i < el.classList.length; i++) {
                var c = el.classList[i];
                if (c === 'surf' || c.indexOf('surf-') === 0) drop.push(c);
            }
            for (i = 0; i < drop.length; i++) el.classList.remove(drop[i]);
            if (name !== 'navy') el.classList.add('surf', 'surf-' + name);
        });
        if (name === 'navy') {
            root.style.removeProperty('--surf-img');
            root.style.removeProperty('--surf-grain');
            root.style.removeProperty('--surf-paper-grain');
            if (window.XVSurface) { XVSurface.canvas = null; XVSurface.name = 'navy'; }
        } else {
            var gotNow = built(name);
            root.style.setProperty('--surf-img', 'url("' + gotNow.canvas.toDataURL('image/jpeg', 0.9) + '")');
            root.style.setProperty('--surf-grain', 'url("' + gotNow.grain + '")');
            if (gotNow.paper) root.style.setProperty('--surf-paper-grain', 'url("' + gotNow.paper + '")'); else root.style.removeProperty('--surf-paper-grain');
            if (window.XVSurface) { XVSurface.canvas = gotNow.canvas; XVSurface.name = name; }
        }
        // Glass panels belong to the clean navy face. A textured scene turns them off while it shows.
        if (document.body && CFG.glass) document.body.classList.toggle('glass', name === 'navy');
        lastTick = -1;
    }
    // The scene on screen: its own surface, or the video's. The latest scene that contains t wins a crossfade.
    // The grain layer over the frame is for a flat scene on a board only (user, 2026-12-24, of a video on the
    // charcoal board: "the viewer is grainy as well!!! the 3D scenes, the cartoon scenes"). A 3D scene, a drawn
    // cartoon scene and a video slide are clean pictures: no grain over them, in the preview and in a render.
    var CLEAN3D = {};
    (((CFG.film || {}).scenes) || []).forEach(function (sc) { if (sc && sc.id) CLEAN3D[sc.id] = 1; });
    (CFG.free || []).forEach(function (f) { if (f && f.id) (f.slides || [f.id]).forEach(function (id) { CLEAN3D[id] = 1; }); });
    function cleanScene(el) {
        if (!el) return true;                 // (between scenes: the intro, the end clip, a pause on a video)
        var c = el.classList;
        return !!CLEAN3D[el.id] || c.contains('style-cartoon') || c.contains('kind-video') || c.contains('kind-intro')
            || c.contains('kind-end') || c.contains('kind-demo');
    }
    function sync(list, t) {
        var name = NAME || 'navy', best = -1, on = null;
        if (list && t != null) {
            for (var i = 0; i < list.length; i++) {
                var s = list[i];
                if (!s || !s.el || !(+t >= s.t0 && +t < s.t1) || s.t0 < best) continue;
                best = s.t0; on = s.el;
                name = s.el.getAttribute('data-surface') || (OVERRIDES && OVERRIDES[s.el.id]) || NAME || 'navy';
            }
        }
        paint(name);
        root.classList.toggle('surf-clean', cleanScene(on));
    }
    var make = MAKE[NAME];
    var got = make ? make() : null;
    if (got) {
        cache[NAME] = got;
        root.style.setProperty('--surf-img', 'url("' + got.canvas.toDataURL('image/jpeg', 0.9) + '")');
        root.style.setProperty('--surf-grain', 'url("' + got.grain + '")');
        if (got.paper) root.style.setProperty('--surf-paper-grain', 'url("' + got.paper + '")');
    }
    // The page's own background painters draw this picture where the navy face and its waves were, and (in a 3D
    // look) where the faded world stood behind a flat slide.
    // The grain moves (user, 2026-12-20: "this grainy look should be animated a bit"): twelve times a second it
    // lies somewhere else and is a touch stronger or weaker, like film stock running through a gate. The place
    // comes from the frame's time alone, so every render worker lays the same grain on the same frame.
    function ghash(n) { n = Math.imul(n ^ 0x9e3779b9, 0x85ebca6b); n ^= n >>> 13; n = Math.imul(n, 0xc2b2ae35); return (n ^ (n >>> 16)) >>> 0; }
    function tick(t) {
        var name = (window.XVSurface && XVSurface.name) || NAME;
        if (!textured(name)) return;
        var STEP = name === 'film' ? 16 : name === 'grunge' ? 10 : 12;
        var k = Math.floor((+t || 0) * STEP);
        if (k === lastTick) return;
        lastTick = k;
        var h = ghash(k);
        root.style.setProperty('--surf-gx', (h % 220) + 'px');
        root.style.setProperty('--surf-gy', ((h >>> 8) % 220) + 'px');
        root.style.setProperty('--surf-go', (0.86 + ((h >>> 16) % 29) / 100).toFixed(2));
    }
    if (got) window.XVSurface = { name: NAME, canvas: got.canvas, tick: tick };
    else window.XVSurface = { name: NAME || 'navy', canvas: null, tick: tick };
    XVSurface.sync = sync;
    active = textured(NAME) ? NAME : 'navy';

    // ✏️ A mark a slide draws itself (a red disc with a white cross, a tick in a ring) is chalk on a board surface,
    // like the icons the app draws (user, 2026-12-23: "one graphic (the ! symbol) is in chalk but the red X is normal
    // -- we need consistency. they need to be white chalk drawn"). Whatever its colours: a white outline round its
    // shape, its light strokes in white, its coloured fill shaded with dry chalk; the line wobbles a little. Fixed
    // seeds: every machine and every render worker draws the same marks (design.css uses #chalk-mark).
    if (!document.getElementById('chalk-mark')) {
        var inkHolder = document.createElement('div');
        inkHolder.innerHTML = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><filter id="chalk-mark" x="-10%" y="-10%" width="120%" height="120%" color-interpolation-filters="sRGB">'
            + '<feMorphology in="SourceAlpha" operator="dilate" radius="1.6" result="big"/><feMorphology in="SourceAlpha" operator="erode" radius="1.6" result="small"/>'
            + '<feComposite in="big" in2="small" operator="out" result="ring"/>'
            + '<feColorMatrix in="SourceGraphic" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  1.2 2.3 0.45 0 -2.6" result="lightRaw"/><feComposite in="lightRaw" in2="SourceAlpha" operator="in" result="light"/>'
            + '<feTurbulence type="fractalNoise" baseFrequency="0.035 0.55" numOctaves="2" seed="6" result="st"/><feColorMatrix in="st" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -2.2 1.55" result="strokes"/>'
            + '<feComposite in="strokes" in2="small" operator="in" result="shade"/>'
            + '<feFlood flood-color="#ffffff" result="white"/><feComposite in="white" in2="ring" operator="in" result="line"/>'
            + '<feMerge result="all"><feMergeNode in="shade"/><feMergeNode in="line"/><feMergeNode in="light"/></feMerge>'
            + '<feTurbulence type="fractalNoise" baseFrequency="0.07" numOctaves="2" seed="11" result="w"/><feDisplacementMap in="all" in2="w" scale="4" xChannelSelector="R" yChannelSelector="G" result="d"/>'
            + '<feTurbulence type="fractalNoise" baseFrequency="1.2" numOctaves="2" seed="5" result="m"/><feColorMatrix in="m" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -1.7 1.75" result="holes"/>'
            + '<feComposite in="d" in2="holes" operator="in"/></filter></svg>';
        document.body.appendChild(inkHolder.firstChild);
    }
    // Which drawings are marks: a small svg inside a card of a slide on a board surface (slate, dark lab, chalk). A
    // chart or a diagram is larger and keeps its own lines and colours (user's slide, 2026-12-23: a two-line chart
    // came out as one white streak when every drawing in a card was chalked).
    (function () {
        var BOARDS = { slate: 1, lab: 1, chalk: 1 }, MARK_MAX = 170;
        var secs = document.querySelectorAll('section.slide');
        for (var i = 0; i < secs.length; i++) {
            var sec = secs[i], nm = sec.getAttribute('data-surface') || (OVERRIDES && OVERRIDES[sec.id]) || NAME || 'navy';
            if (!BOARDS[nm]) continue;
            var svgs = sec.querySelectorAll('svg');
            for (var k = 0; k < svgs.length; k++) {
                var g = svgs[k];
                if (g.parentNode === sec || g.classList.contains('chalk-ink') || g.classList.contains('fill') || g.classList.contains('sc-toon') || g.hasAttribute('data-toon') || g.closest('.pin-ink')) continue;
                var w = parseFloat(g.getAttribute('width') || g.style.width || 0), h = parseFloat(g.getAttribute('height') || g.style.height || 0);
                // Only a plain symbol: a tick or a cross in a disc is one to three shapes. A little figure the slide
                // draws (a bot with eyes and a shadow) is a picture with its own colours and stays as drawn (user,
                // 2026-12-23, of three bots turned to chalk: "keep the bots color - go back to original bots graphic").
                var shapes = g.querySelectorAll('circle, rect, path, line, polyline, polygon, ellipse').length;
                if (w > 0 && h > 0 && w <= MARK_MAX && h <= MARK_MAX && shapes >= 1 && shapes <= 3) g.classList.add('chalk-mark');
            }
        }
    })();
    // A 2D scene's own sky and ground are full-width plates: on a textured surface they are clear, so the board runs
    // to every edge (design.css rect.surf-clear).
    (function () {
        var plates = document.querySelectorAll('.scene svg.fill > rect');
        for (var i = 0; i < plates.length; i++) {
            var r = plates[i], w = parseFloat(r.getAttribute('width') || 0), h = parseFloat(r.getAttribute('height') || 0);
            if (w >= 1800 && h >= 120) r.classList.add('surf-clear');
        }
    })();
    var chalkOn = NAME === 'chalk';
    if (!chalkOn) { for (var _c in OVERRIDES) if (OVERRIDES[_c] === 'chalk') { chalkOn = true; break; } }
    if (NAME === 'chalk' || chalkOn) {
        var holder = document.createElement('div');
        holder.innerHTML = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><filter id="surf-chalk" x="-5%" y="-5%" width="110%" height="110%">'
            + '<feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="7" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="3.2" xChannelSelector="R" yChannelSelector="G" result="d"/>'
            + '<feTurbulence type="fractalNoise" baseFrequency="1.6" numOctaves="1" seed="3" result="m"/><feColorMatrix in="m" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -1.1 1.25" result="holes"/>'
            + '<feComposite in="d" in2="holes" operator="in"/></filter></svg>';
        document.body.appendChild(holder.firstChild);
    }
    // 📌 Pinned up (user, 2026-12-20, of a diagram drawn straight on the slate: "style is terrible here - amateur.
    // This needs to be much more tactile, pin up board, old school look and feel"). A drawing on a slide is not
    // chalk on the board: it is a sheet of old paper pinned to it. Each picture a slide draws (a top-level svg)
    // gets a torn, stained sheet under it, a little crooked, with a shadow and two strips of masking tape, and
    // the picture itself is printed on the sheet in dark ink (design.css .pin-ink). Every number is from the
    // slide's id and the picture's place, so every machine and every render worker tears the same sheet.
    function hash(s) { var h = 2166136261; s = String(s); for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
    function torn(w, h, seed, amp) {
        var rnd = rng(hash(seed)), pts = [], step = 9;
        function edge(x0, y0, x1, y1, nx, ny) {
            var len = Math.hypot(x1 - x0, y1 - y0), n = Math.max(4, Math.round(len / step)), wave = rnd() * 6.28, slow = 0.6 + rnd() * 0.9;
            for (var i = 0; i < n; i++) {
                var u = i / n, d = Math.sin(u * 6.28 * slow + wave) * amp * 0.5 + (rnd() - 0.5) * amp + (rnd() < 0.05 ? -amp * 1.6 * rnd() : 0);
                pts.push((x0 + (x1 - x0) * u + nx * d).toFixed(1) + 'px ' + (y0 + (y1 - y0) * u + ny * d).toFixed(1) + 'px');
            }
        }
        var a = amp + 1;
        edge(a, a, w - a, a, 0, -1); edge(w - a, a, w - a, h - a, 1, 0); edge(w - a, h - a, a, h - a, 0, 1); edge(a, h - a, a, a, -1, 0);
        return 'polygon(' + pts.join(',') + ')';
    }
    function px(v) { var m = /^(-?[0-9.]+)px$/.exec(String(v || '').trim()); return m ? +m[1] : NaN; }
    function pin(sec, svg, n) {
        var st = svg.style, x = px(st.left), y = px(st.top), w = px(st.width), h = px(st.height);
        if (!(w >= 220 && h >= 160) || isNaN(x) || isNaN(y)) return;
        // A drawing as large as the slide is a layer of lines over the other parts (the links between icons), not
        // a picture: a sheet under it would cover the whole slide (user, 2026-12-23: an added slide "is blank white").
        if (w >= 1500 && h >= 840) return;
        var seed = sec.id + '.' + n, pad = 38, r = svg.hasAttribute('data-anim') ? 0 : (hash(seed + 'r') % 400) / 100 - 2;
        var W = w + pad * 2, H = h + pad * 2, base = 'left:' + (x - pad) + 'px;top:' + (y - pad) + 'px;width:' + W + 'px;height:' + H + 'px;transform:rotate(' + r.toFixed(2) + 'deg);';
        function piece(cls, css) { var e = document.createElement('i'); e.className = cls; e.setAttribute('aria-hidden', 'true'); e.style.cssText = css; return e; }
        var clip = torn(W, H, seed, 5), shade = piece('pin-shade', base + 'margin:10px 0 0 9px;'), paper = piece('pin-paper', base);
        shade.style.clipPath = shade.style.webkitClipPath = clip;
        paper.style.clipPath = paper.style.webkitClipPath = clip;
        paper.style.backgroundPosition = (hash(seed + 'bx') % 100) + '% ' + (hash(seed + 'by') % 100) + '%, ' + (hash(seed + 'cx') % 100) + '% ' + (hash(seed + 'cy') % 100) + '%, 50% 50%, 0 0';
        sec.insertBefore(shade, svg);
        sec.insertBefore(paper, svg);
        svg.classList.add('pin-ink');
        if (r) svg.style.transform = 'rotate(' + r.toFixed(2) + 'deg)';
        [-1, 1].forEach(function (sgn) {
            var tw = 150, tape = piece('pin-tape', 'width:' + tw + 'px;height:44px;left:' + (sgn < 0 ? x - pad - 46 : x + w + pad - tw + 46) + 'px;top:' + (y - pad - 14) + 'px;transform:rotate('
                + (sgn * (34 + hash(seed + 't' + sgn) % 12)) + 'deg);');
            tape.style.clipPath = tape.style.webkitClipPath = torn(tw, 44, seed + 'tp' + sgn, 3);
            sec.insertBefore(tape, svg.nextSibling);
        });
    }
    // (chalk is drawn on the board itself; the modern face and the film have no paper)
    // A scene is pinned when ITS surface is slate or scrapbook: the video's, or the one on data-surface.
    Array.prototype.forEach.call(document.querySelectorAll('section.slide:not(.style-board)'), function (sec) {
        var n = sec.getAttribute('data-surface') || NAME;
        if (n === 'slate' || n === 'paper') Array.prototype.forEach.call(sec.querySelectorAll(':scope > svg:not(.chalk-ink):not(.fill)'), function (svg, i) { pin(sec, svg, i); });
    });
})();
