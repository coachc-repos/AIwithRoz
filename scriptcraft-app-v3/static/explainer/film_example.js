// ONE SHOT DOWN ONE HALL. Five exhibits stand in the dark along a concrete wall; each is lit on its word and does one thing.
S.sky('hall', { haze: 60 });
S.ground({ kind: 'polished', color: '#34383e', joints: 3.6, mirror: 1.5, rough: 0.24 });
S.sun({ from: [2, 12, 7], at: [9, 0, 0], reach: 18, power: 1.25, sky: 0.40 });

var conc = S.mat('#6c727b', { kind: 'concrete' }), concD = S.mat('#4a4f57', { kind: 'concrete' }), steel = S.mat('#8d939b', { kind: 'steel' }),
    dark = S.mat('#25282d', { kind: 'dark' }), black = S.mat('#15171a', { kind: 'paint', rough: 0.5 }), rubber = S.mat('#17191c', { kind: 'rubber' }),
    paint = S.mat('#4a4f57', { kind: 'paint' }), paper = S.mat('#d9d7d0', { kind: 'paper' });
var X = { chip: 0, vault: 5.7, photo: 9.9, rules: 14.6, bill: 19.6 }, WALL = -2.6;

// ---- the hall: a wall cast in panels, piers, a pipe run and a cable tray, lamps on drop rods
for (var i = -3; i < 20; i++) {
  S.box(2.36, 2.5, 0.4, conc, [i * 2.4, 0, WALL - 0.2], { r: 0.012 });
  S.box(2.36, 2.9, 0.4, conc, [i * 2.4, 2.54, WALL - 0.2], { r: 0.012 });
}
S.box(62, 5.5, 0.2, black, [21, 0, WALL - 0.42]);
[-2.85, 2.85, 7.8, 12.25, 17.1, 22, 27, 32, 37, 42].forEach(function (x) { S.box(0.55, 5.4, 0.5, concD, [x, 0, WALL + 0.25], { r: 0.02 }); S.box(0.72, 0.22, 0.62, concD, [x, 0, WALL + 0.25], { r: 0.015 }); });
S.box(62, 0.16, 0.05, dark, [21, 0, WALL + 0.02], { r: 0.004 });
S.box(0.4, 5.5, 14, concD, [47, 0, 0], { r: 0.01 });
for (i = 0; i < 3; i++) S.tube([[-10, 4.45 + i * 0.17, WALL + 0.62], [10, 4.45 + i * 0.17, WALL + 0.62], [47, 4.45 + i * 0.17, WALL + 0.62]], i === 1 ? 0.07 : 0.045, i === 1 ? steel : dark);
S.box(62, 0.5, 13, concD, [21, 5.4, 1], { r: 0.01 });
for (i = -2; i < 15; i++) S.box(0.34, 0.5, 13, concD, [i * 3.2 + 0.4, 4.95, 1], { r: 0.015 });

// a lamp housing on a rod, its spot, and the light coming on with its word
function lamp(x, z, word, power, angle, secs) {
  S.cyl(0.012, 1.0, dark, [x, 3.98, z], { sides: 8 });
  S.lathe([[0.02, 0.30], [0.07, 0.28], [0.09, 0.14], [0.20, 0.02], [0.215, 0.0], [0.20, -0.01], [0.17, 0.03]], dark, [x, 3.72, z]);
  var disc = S.cyl(0.165, 0.01, S.mat('#ffffff', { glow: '#ffffff', glowPower: 5 }), [x, 3.725, z], { shadows: false });
  var s = S.spot([x, 3.70, z], [x, 0.6, z - 0.1], { power: power, angle: angle || 27 });
  S.show(disc, word); return S.lit(s, word, secs || 0.10);
}
// ---- 1. the chip everyone knows: a processor board on a cast plinth; its lid lifts off the die
S.box(1.9, 0.86, 1.5, conc, [X.chip, 0, 0], { r: 0.02 });
S.box(2.02, 0.05, 1.62, concD, [X.chip, 0.86, 0], { r: 0.01 });
var board = S.group([X.chip, 0.93, 0]), P = { parent: board };
S.box(1.5, 0.028, 1.12, S.mat('#1b1f22', { kind: 'paint', rough: 0.38 }), [0, 0, 0], { parent: board, r: 0.004 });
S.box(0.80, 0.02, 0.80, S.mat('#23282b', { kind: 'paint', rough: 0.3 }), [-0.12, 0.028, 0], { parent: board, r: 0.004 });
[[0, 0.385, 0.80, 0.045], [0, -0.385, 0.80, 0.045]].forEach(function (q) { S.box(q[2], 0.03, q[3], steel, [-0.12 + q[0], 0.048, q[1]], { parent: board, r: 0.005 }); S.box(q[3], 0.03, q[2] - 0.09, steel, [-0.12 + q[1], 0.048, 0], { parent: board, r: 0.005 }); });
var die = S.mat('#30343a', { kind: 'plain', rough: 0.10, grain: 0.25 });
S.box(0.30, 0.022, 0.36, die, [-0.12, 0.048, 0], { parent: board, r: 0.002 });
for (i = 0; i < 8; i++) S.box(0.105, 0.026, 0.085, S.mat('#17191c', { kind: 'plastic', rough: 0.3 }), [-0.12 + (i < 4 ? -1 : 1) * 0.225, 0.048, (i % 4 - 1.5) * 0.098], { parent: board, r: 0.003 });
function many(mesh, o) { var m = S.rows(mesh, o); board.add(m); return m; }
many(S.box(0.055, 0.045, 0.055, dark, null, { r: 0.006 }), { nx: 3, nz: 12, dx: 0.075, dz: 0.080, at: [0.46, 0.028, 0] });
many(S.cyl(0.017, 0.05, steel, null, { sides: 16 }), { nx: 2, nz: 14, dx: 0.045, dz: 0.068, at: [0.63, 0.028, 0] });
many(S.box(0.020, 0.012, 0.034, steel, null, { r: 0.002 }), { nx: 42, nz: 1, dx: 0.031, at: [-0.02, 0.026, 0.535] });
many(S.box(0.016, 0.012, 0.010, S.mat('#8b8674', { kind: 'steel' }), null, { r: 0.002 }), { nx: 2, nz: 34, dx: 0.028, dz: 0.022, at: [-0.60, 0.028, 0] });
many(S.box(0.012, 0.010, 0.022, S.mat('#a9a69b', { kind: 'plain' }), null, { r: 0.002 }), { nx: 24, nz: 1, dx: 0.028, at: [-0.12, 0.05, 0.31] });
[[-0.69, 0.50], [0.69, 0.50], [-0.69, -0.50], [0.69, -0.50]].forEach(function (q) { S.cyl(0.026, 0.03, steel, [q[0], 0.028, q[1]], { parent: board, sides: 6 }); });
var lid = S.group([-0.12, 0.08, 0], { parent: board });
S.box(0.74, 0.05, 0.74, S.mat('#a4a9b0', { kind: 'steel', rough: 0.30 }), [0, 0, 0], { parent: lid, r: 0.018 });
S.box(0.60, 0.012, 0.60, S.mat('#9aa0a8', { kind: 'steel', rough: 0.22 }), [0, 0.05, 0], { parent: lid, r: 0.004 });
var key1 = S.spot([X.chip + 0.5, 3.7, 0.9], [X.chip, 0.9, 0], { power: 1.0, angle: 20 });
S.cyl(0.012, 1.0, dark, [X.chip + 0.5, 3.98, 0.9], { sides: 8 });
S.lathe([[0.02, 0.30], [0.07, 0.28], [0.09, 0.14], [0.20, 0.02], [0.215, 0.0], [0.20, -0.01], [0.17, 0.03]], dark, [X.chip + 0.5, 3.72, 0.9]);
var tHow = S.at('However'), tMiss = S.at('missed');
var T1 = S.rise(S.title('Nvidia', { small: 'you already heard', w: 1.7, at: [X.chip + 0.15, 1.60, -1.5] }), 'heard', 0.5);

// ---- 2. a strongroom door in the wall: its lock ring lights segment by segment, the wheel turns by itself, it swings open
var vx = X.vault, frame = S.group([vx, 0, -0.9]), F = { parent: frame, r: 0.02 };
S.box(0.55, 2.9, 0.9, concD, [-1.42, 0, 0], F); S.box(0.55, 2.9, 0.9, concD, [1.42, 0, 0], F); S.box(3.39, 0.5, 0.9, concD, [0, 2.6, 0], F);
S.box(0.10, 2.6, 0.5, steel, [-1.10, 0, 0.16], F); S.box(0.10, 2.6, 0.5, steel, [1.10, 0, 0.16], F); S.box(2.3, 0.10, 0.5, steel, [0, 2.5, 0.16], F); S.box(2.3, 0.05, 0.5, steel, [0, 0, 0.16], F);
// the room behind it: racks going back, a cold light that is only seen when the door is open
S.box(2.6, 2.7, 0.05, black, [0, 0, -1.55], F); [-1.2, 1.2].forEach(function (s) { S.box(0.05, 2.7, 1.15, black, [s, 0, -1.0], F); }); S.box(2.6, 0.05, 1.15, black, [0, 2.65, -1.0], F);
for (i = 0; i < 3; i++) { var rk = S.group([(i - 1) * 0.70, 0.05, -1.10], { parent: frame }); S.box(0.62, 2.2, 0.6, black, [0, 0, 0], { parent: rk, r: 0.012 });
  var bl = S.rows(S.box(0.54, 0.075, 0.02, dark, null, { r: 0.004 }), { nx: 1, ny: 20, dy: 0.103, at: [0, 0.09, 0.31] }); rk.add(bl);
  var led = S.rows(S.box(0.016, 0.016, 0.01, S.mat('accent', { glow: 'accent', glowPower: 2.4 }), null, { r: 0.002 }), { nx: 5, ny: 20, dx: 0.035, dy: 0.103, at: [-0.14, 0.12, 0.325], each: function (p) { p.skip = S.rand() < 0.35; } }); rk.add(led); }
var inside = S.light('accent', [vx, 1.7, -1.35], { power: 3.4, reach: 2.6 });
var hinge = S.group([-1.04, 0.06, 0.28], { parent: frame }), leaf = S.group([1.04, 0, 0], { parent: hinge }), D = { parent: leaf };
S.box(2.06, 2.42, 0.20, S.mat('#6e747d', { kind: 'steel', rough: 0.46 }), [0, 0, 0], { parent: leaf, r: 0.03 });
S.box(1.70, 2.06, 0.05, S.mat('#7d838c', { kind: 'steel', rough: 0.40 }), [0, 0.18, 0.11], { parent: leaf, r: 0.015 });
for (i = 0; i < 2; i++) S.cyl(0.085, 0.34, dark, [-1.04, 0.35 + i * 1.45, 0.06], D);
for (i = 0; i < 11; i++) [[-0.93, 0.16 + i * 0.21], [0.93, 0.16 + i * 0.21]].forEach(function (q) { S.ball(0.022, steel, [q[0], q[1] - 0.022, 0.11], D); });
var bolts = []; for (i = 0; i < 4; i++) { var bo = S.cyl(0.055, 0.34, S.mat('#b0b5bb', { kind: 'steel', rough: 0.2 }), [1.12, 0.42 + i * 0.52, 0.0], D); bo.rotation.z = Math.PI / 2; bolts.push(bo); }
var hub = S.group([0, 1.24, 0.17], D);
function disc(r, h, m, z, par) { var c = S.cyl(r, h, m, [0, 0, z], { parent: par || hub }); c.rotation.x = Math.PI / 2; return c; }
disc(0.40, 0.05, dark, 0); disc(0.30, 0.04, S.mat('#5b6169', { kind: 'steel', rough: 0.3 }), 0.05);
var segs = []; for (i = 0; i < 24; i++) { var a = Math.PI / 2 - (i + 0.5) / 24 * Math.PI * 2, sg = S.box(0.062, 0.022, 0.02, S.mat('#1d2023', { glow: 'accent', glowPower: 0 }), [Math.cos(a) * 0.352, Math.sin(a) * 0.352 - 0.011, 0.055], { parent: hub, r: 0.004 }); sg.rotation.z = a - Math.PI / 2; segs.push(sg); }
var wheel = S.group([0, 0, 0.17], { parent: hub }), chrome = S.mat('#a9aeb5', { kind: 'steel', rough: 0.22 });
var ring = new THREE.Mesh(new THREE.TorusGeometry(0.265, 0.020, 16, 60), chrome); ring.castShadow = true; wheel.add(ring);
for (i = 0; i < 5; i++) { var sp = S.group([0, 0, 0], { parent: wheel }); sp.rotation.z = i / 5 * Math.PI * 2; S.cyl(0.013, 0.34, chrome, [0, 0, 0], { parent: sp, sides: 12 }); S.ball(0.030, chrome, [0, 0.33, 0], { parent: sp }); }
disc(0.06, 0.10, chrome, -0.03, wheel); disc(0.035, 0.16, dark, -0.16, wheel);
var tAg = S.at('agents'), tHack = S.at('hacked');
lamp(vx, 1.0, 'AI', 1.25, 27);
var T2 = S.rise(S.title('Hacked', { small: 'real companies', w: 2.3, at: [vx, 3.20, -0.45], turn: -0.42 }), 'hacked', 0.4);

// ---- 3. three prints on wires; a scan bar runs down them and the picture under it goes to blocks
function portrait(seed, long) {      // a person against a bright window: a dark shape with light on its edge, nobody in particular
  return function (g, w, h) {
    var bg = g.createRadialGradient(w * (0.60 + seed * 0.1), h * 0.34, w * 0.05, w * 0.5, h * 0.45, w * 1.05); bg.addColorStop(0, '#e4e3df'); bg.addColorStop(0.45, '#a6a9ad'); bg.addColorStop(1, '#4d5157'); g.fillStyle = bg; g.fillRect(0, 0, w, h);
    g.filter = 'blur(' + Math.round(w * 0.03) + 'px)'; g.fillStyle = 'rgba(60,64,70,0.35)'; for (var k = 0; k < 5; k++) g.fillRect(w * (0.02 + k * 0.23 + seed * 0.06), 0, w * 0.035, h);
    var cx = w * (0.48 + seed * 0.05), cy = h * 0.33, r = w * 0.17;
    function shape(q) {
      q.beginPath(); q.ellipse(cx, cy, r * 0.80, r * 1.12, 0, 0, 7); q.fill();
      q.beginPath(); q.moveTo(cx - r * 0.46, cy + r * 0.6); q.bezierCurveTo(cx - r * 0.44, cy + r * 1.35, cx - r * 0.55, cy + r * 1.62, cx - r * 1.25, cy + r * 1.86); q.bezierCurveTo(cx - r * 2.25, cy + r * 2.15, cx - r * 2.42, cy + r * 2.7, cx - r * 2.55, h + 4); q.lineTo(cx + r * 2.55, h + 4); q.bezierCurveTo(cx + r * 2.42, cy + r * 2.7, cx + r * 2.25, cy + r * 2.15, cx + r * 1.25, cy + r * 1.86); q.bezierCurveTo(cx + r * 0.55, cy + r * 1.62, cx + r * 0.44, cy + r * 1.35, cx + r * 0.46, cy + r * 0.6); q.fill();
      q.beginPath(); if (long) { q.moveTo(cx - r * 0.2, cy - r * 1.42); q.bezierCurveTo(cx - r * 1.45, cy - r * 1.3, cx - r * 1.10, cy + r * 0.6, cx - r * 1.34, cy + r * 1.75); q.quadraticCurveTo(cx - r * 0.7, cy + r * 2.0, cx - r * 0.5, cy + r * 1.2); q.lineTo(cx + r * 0.5, cy + r * 1.2); q.quadraticCurveTo(cx + r * 0.75, cy + r * 1.95, cx + r * 1.28, cy + r * 1.62); q.bezierCurveTo(cx + r * 1.05, cy + r * 0.5, cx + r * 1.42, cy - r * 1.28, cx - r * 0.2, cy - r * 1.42); }
      else { q.moveTo(cx - r * 0.88, cy + r * 0.05); q.bezierCurveTo(cx - r * 1.08, cy - r * 1.1, cx - r * 0.45, cy - r * 1.48, cx + r * 0.12, cy - r * 1.40); q.bezierCurveTo(cx + r * 0.95, cy - r * 1.34, cx + r * 1.02, cy - r * 0.6, cx + r * 0.86, cy + r * 0.05); } q.fill();
    }
    g.filter = 'blur(' + (w * 0.006).toFixed(1) + 'px)'; g.fillStyle = '#d9d8d4'; g.save(); g.translate(w * 0.007, -w * 0.003); shape(g); g.restore();
    var f = g.createLinearGradient(cx - r * 2, 0, cx + r * 2.4, h * 0.5); f.addColorStop(0, '#15171a'); f.addColorStop(0.55, '#24272c'); f.addColorStop(1, '#42464d'); g.fillStyle = f; shape(g);
    g.globalAlpha = 0.5; g.fillStyle = '#5a5f66'; g.filter = 'blur(' + Math.round(w * 0.02) + 'px)'; g.beginPath(); g.ellipse(cx + r * 0.34, cy + r * 0.05, r * 0.30, r * 0.62, 0.1, 0, 7); g.fill(); g.beginPath(); g.moveTo(cx - r * 0.35, cy + r * 1.75); g.lineTo(cx + r * 0.05, cy + r * 3.4); g.lineTo(cx + r * 0.45, cy + r * 1.75); g.fill();
    g.globalAlpha = 1; g.filter = 'none';
    for (k = 0; k < 5200; k++) { g.fillStyle = S.rand() < 0.5 ? 'rgba(255,255,255,0.045)' : 'rgba(0,0,0,0.06)'; g.fillRect(S.rand() * w, S.rand() * h, 2, 2); }
  };
}
function blocked(draw) {      // the same print, coarse blocks from the shoulders down
  return function (g, w, h) {
    draw(g, w, h); var n = 10, s = w / n, top = Math.ceil(h * 0.50 / s), px = g.getImageData(0, 0, w, h).data;
    for (var y = top; y * s < h; y++) for (var x = 0; x < n; x++) { var q = (Math.min(h - 1, Math.floor((y + 0.5) * s)) * w + Math.min(w - 1, Math.floor((x + 0.5) * s))) * 4, v = Math.min(225, px[q] * 0.8 + 18 + S.rand() * 74); g.fillStyle = 'rgb(' + [v, v, v + 3].map(Math.round) + ')'; g.fillRect(Math.floor(x * s), Math.floor(y * s), Math.ceil(s), Math.ceil(s)); }
  };
}
var px = X.photo, prints = [], railZ = -0.75;
function lit(tx) { return S.mat('#ffffff', { kind: 'paper', map: tx, lights: tx, glowPower: 0.16, grain: 0.3 }); }
S.box(3.7, 0.07, 0.07, dark, [px, 2.98, railZ], { r: 0.008 });
[-1.7, 1.7].forEach(function (d) { S.cyl(0.03, 3.0, dark, [px + d, 0, railZ], { sides: 16 }); S.box(0.5, 0.03, 0.7, dark, [px + d, 0, railZ], { r: 0.006 }); });
[[-1.06, 0.86, 1.22, 0], [0, 1.08, 1.53, 1], [1.06, 0.86, 1.22, 0]].forEach(function (q, k) {
  var w = q[1], h = q[2], y = 1.02 + (1.53 - h) / 2, draw = portrait(k * 0.5, k !== 1), g = S.group([px + q[0], y, railZ + (k === 1 ? 0.10 : 0)]);
  S.box(w + 0.09, h + 0.09, 0.045, black, [0, -0.045, -0.03], { parent: g, r: 0.006 });
  S.panel(w, h, lit(S.texture(draw, { w: 640, h: Math.round(640 * h / w) })), [0, 0, 0.004], { parent: g });
  var tx = S.texture(blocked(draw), { w: 640, h: Math.round(640 * h / w) }), over = S.panel(w, 1, lit(tx), [0, 0, 0.008], { parent: g });
  [-1, 1].forEach(function (s) { S.cyl(0.004, 2.98 - y - h, steel, [s * w * 0.36, h, 0], { parent: g, sides: 6 }); });
  prints.push({ g: g, h: h, y: y, over: over, tx: tx, k: k });
});
var bar = S.group([px, 2.7, railZ + 0.26]);
S.box(3.30, 0.075, 0.09, S.mat('#7f858d', { kind: 'steel', rough: 0.3 }), [0, 0, 0], { parent: bar, r: 0.014 });
S.box(3.10, 0.014, 0.012, S.mat('accent', { glow: 'accent', glowPower: 4 }), [0, -0.012, -0.03], { parent: bar, r: 0.002 });
[-1.7, 1.7].forEach(function (d) { S.box(0.16, 0.17, 0.30, dark, [d, -0.045, -0.12], { parent: bar, r: 0.012 }); });
var barLight = S.light('accent', [0, -0.10, -0.12], { power: 1.6, reach: 1.7, parent: bar });
var tBot = S.at('chatbot'), tUn = S.at('undressed'), tPeople = S.at('real people');
lamp(px, 1.6, 'chatbot', 1.7, 28);
var T3 = S.rise(S.title('Real people', { small: 'in photos', w: 2.5, at: [px, 3.14, -0.6], turn: -0.42 }), tPeople, 0.4); S.hide(T3, S.at('Anthropic') + 0.1);

// ---- 4. a startup's desk, and a ton of paper on a hoist above it
var rx = X.rules, desk = S.group([rx, 0, 0.1]), wood = S.mat('#6f675d', { kind: 'wood' }), halves = [];
[-1, 1].forEach(function (s) {
  var piv = S.group([s * 0.80, 0.70, 0], { parent: desk }), h = S.group([-s * 0.40, 0, 0], { parent: piv });
  S.box(0.80, 0.045, 0.80, wood, [0, 0, 0], { parent: h, r: 0.006 });
  S.box(0.74, 0.08, 0.03, dark, [0, -0.08, 0.34], { parent: h, r: 0.004 }); S.box(0.74, 0.08, 0.03, dark, [0, -0.08, -0.34], { parent: h, r: 0.004 });
  var legs = S.group([s * 0.76, 0, 0], { parent: desk }); [-0.33, 0.33].forEach(function (z) { S.box(0.05, 0.70, 0.05, dark, [0, 0, z], { parent: legs, r: 0.006 }); }); S.box(0.04, 0.04, 0.62, dark, [0, 0.16, 0], { parent: legs, r: 0.004 });
  halves.push({ s: s, piv: piv, legs: legs });
});
var lap = S.group([rx - 0.14, 0.745, 0.12]);
S.box(0.36, 0.016, 0.25, S.mat('#8a9097', { kind: 'steel', rough: 0.4 }), [0, 0, 0], { parent: lap, r: 0.006 });
var ui = S.texture(function (g, w, h) { g.fillStyle = '#101417'; g.fillRect(0, 0, w, h); for (var k = 0; k < 13; k++) { g.fillStyle = k % 4 === 1 ? '#46c3cf' : '#59616a'; g.fillRect(24 + (k % 3) * 22, 22 + k * 22, 60 + S.rand() * 210, 9); } }, { w: 512, h: 330 });
var scr = S.group([0, 0.014, -0.125], { parent: lap }); scr.rotation.x = -0.28; S.box(0.36, 0.24, 0.010, dark, [0, 0, 0], { parent: scr, r: 0.005 });
var face = S.panel(0.335, 0.215, S.mat('#000000', { map: ui, lights: ui, glowPower: 1.1 }), [0, 0.012, 0.0065], { parent: scr });
var mug = S.lathe([[0.0, 0], [0.036, 0.0], [0.040, 0.006], [0.040, 0.092], [0.036, 0.094], [0.034, 0.012], [0, 0.012]], S.mat('#a3a6a9', { kind: 'paint' }), [rx + 0.34, 0.745, 0.22]);
var chair = S.group([rx + 0.35, 0, 0.95]); chair.rotation.y = 0.5;
S.rbox(0.46, 0.07, 0.44, S.mat('#2b2f35', { kind: 'fabric' }), [0, 0.45, 0], { parent: chair, r: 0.03 }); S.rbox(0.42, 0.46, 0.055, S.mat('#2b2f35', { kind: 'fabric' }), [0, 0.60, 0.22], { parent: chair, r: 0.026 });
S.cyl(0.025, 0.38, steel, [0, 0.08, 0], { parent: chair }); for (i = 0; i < 5; i++) { var fo = S.group([0, 0.05, 0], { parent: chair }); fo.rotation.y = i * 1.2566; S.box(0.28, 0.03, 0.04, dark, [0.15, 0, 0], { parent: fo, r: 0.006 }); S.ball(0.026, rubber, [0.28, -0.05, 0], { parent: fo }); }
// the stack: sheets in uneven reams, two steel straps, a hook and a chain to the beam
var edges = S.texture(function (g, w, h) { g.fillStyle = '#b9b7b0'; g.fillRect(0, 0, w, h); for (var k = 0; k < 34; k++) { g.fillStyle = 'rgba(40,42,46,' + (0.08 + S.rand() * 0.22).toFixed(2) + ')'; g.fillRect(0, S.rand() * h, w, 1 + S.rand() * 1.5); } }, { w: 64, h: 128 });
var stack = S.group([rx, 0, 0.1]), SH = 1.25, y0 = 0; stack.__top = SH;
for (i = 0; i < 16; i++) { var th = SH / 16, ox = S.rand.range(-0.014, 0.014), oz = S.rand.range(-0.01, 0.01), tw = S.rand.range(-0.016, 0.016);
  S.box(0.92 + S.rand.range(-0.02, 0.02), th - 0.007, 0.66 + S.rand.range(-0.016, 0.016), S.mat(['#aeaca5', '#a29f98', '#b6b4ad', '#989690'][i % 4], { kind: 'paper', map: edges }), [ox, y0, oz], { parent: stack, r: 0.003, turn: tw });
  S.box(0.88, 0.007, 0.62, black, [ox, y0 + th - 0.007, oz], { parent: stack, r: 0.0005 }); y0 += th; }
[-0.24, 0.24].forEach(function (d) { S.box(0.05, SH + 0.012, 0.70, steel, [d, -0.006, 0], { parent: stack, r: 0.002 }); });
var rig = S.group([rx, 0, 0.1]);
S.tube([[-0.24, SH, 0], [-0.12, SH + 0.22, 0], [0, SH + 0.36, 0]], 0.012, dark, { parent: rig }); S.tube([[0.24, SH, 0], [0.12, SH + 0.22, 0], [0, SH + 0.36, 0]], 0.012, dark, { parent: rig });
S.lathe([[0.0, 0], [0.05, 0.01], [0.06, 0.06], [0.045, 0.16], [0.02, 0.19]], S.mat('#7f858d', { kind: 'cast' }), [0, SH + 0.36, 0], { parent: rig });
for (i = 0; i < 40; i++) { var lk = new THREE.Mesh(new THREE.TorusGeometry(0.021, 0.0065, 8, 16), dark); lk.scale.y = 1.45; lk.rotation.y = i % 2 ? Math.PI / 2 : 0; lk.position.set(0, SH + 0.57 + i * 0.047, 0); lk.castShadow = true; rig.add(lk); }
var tRule = S.at('Anthropic'), tHurt = S.at('hurt');
lamp(rx - 0.9, 1.45, tRule - 0.1, 0.72, 28);
S.burst(S.panel(0.21, 0.297, S.mat('#a9a7a0', { kind: 'paper', two: true })), tHurt, { count: 46, from: [rx, 0.95, 0.1], box: [0.8, 0.5, 0.6], out: 3.6, up: 3.4, drag: 2.2 });
S.burst(S.box(0.09, 0.018, 0.03, wood, null, { r: 0.002 }), tHurt, { count: 26, from: [rx, 0.72, 0.1], box: [0.5, 0.05, 0.6], out: 2.4, up: 2.2, drag: 0.3 });
S.puff([rx, 0, 0.1], tHurt, { size: 1.5, count: 90 }); S.hit(tHurt, 1.0);
var T4 = S.hide(S.rise(S.title('Draft rules', { small: 'Anthropic', w: 2.4, align: 'left', at: [rx - 1.72, 1.75, -1.5], turn: -0.42 }), S.at('rules') - 0.15, 0.4), 'critics');
var T5 = S.rise(S.title('Hurt startups?', { small: 'critics say', w: 2.4, align: 'left', at: [rx - 1.75, 1.75, -1.5], turn: -0.42 }), 'critics', 0.4);

// ---- 5. the meter in your house, turning faster, and the bill it prints: line three is lit
var bx = X.bill, cab = S.group([bx, 0.78, WALL + 0.36]), C = { parent: cab };
S.box(1.5, 1.95, 0.05, S.mat('#4b5058', { kind: 'paint' }), [0, -0.12, -0.10], { parent: cab, r: 0.01 });
S.box(0.98, 0.98, 0.20, S.mat('#6a7078', { kind: 'paint', rough: 0.36 }), [0, 0.72, 0.02], { parent: cab, r: 0.03 });
[[-0.42, 0.79], [0.42, 0.79], [-0.42, 1.63], [0.42, 1.63]].forEach(function (q) { var s = S.cyl(0.022, 0.02, steel, [q[0], q[1], 0.12], { parent: cab, sides: 6 }); s.rotation.x = Math.PI / 2; });
[-0.3, 0.3].forEach(function (d) { S.cyl(0.045, 2.6, steel, [d, 1.70, 0], C); S.cyl(0.062, 0.07, dark, [d, 1.70, 0], C); });
var met = S.group([0, 1.21, 0.12], C);
function dd(r, h, m, z) { var c = S.cyl(r, h, m, [0, 0, z], { parent: met, sides: 72 }); c.rotation.x = Math.PI / 2; return c; }
dd(0.40, 0.05, dark, 0); dd(0.375, 0.07, steel, 0.0); dd(0.335, 0.012, S.mat('#c4c2bb', { kind: 'paint', rough: 0.6 }), 0.066);
S.box(0.42, 0.105, 0.02, black, [0, 0.085, 0.080], { parent: met, r: 0.004 });
var digits = []; for (i = 0; i < 5; i++) { var dt = S.texture(function (g, w, h) { g.fillStyle = '#e2e0da'; g.fillRect(0, 0, w, h); g.fillStyle = '#17181b'; g.font = '700 92px Inter, Arial'; g.textAlign = 'center'; g.textBaseline = 'middle'; for (var n = 0; n < 10; n++) g.fillText(String(n), w / 2, h - (n + 0.5) * h / 10); }, { w: 96, h: 1080, repeat: [1, 0.1] });
  S.panel(0.066, 0.084, S.mat('#ffffff', { kind: 'plain', map: dt, grain: 0.2 }), [(i - 2) * 0.079, 0.096, 0.1015], { parent: met }); digits.push(dt); }
S.box(0.42, 0.045, 0.02, black, [0, -0.125, 0.074], { parent: met, r: 0.004 });
var rotor = S.group([0, -0.105, 0.05], { parent: met }); S.cyl(0.19, 0.010, S.mat('#b9bdc2', { kind: 'steel', rough: 0.2 }), [0, 0, 0], { parent: rotor, sides: 64 }); S.box(0.05, 0.011, 0.02, S.mat('accent', { glow: 'accent', glowPower: 1.4 }), [0, 0, 0.183], { parent: rotor, r: 0.001 }); S.cyl(0.012, 0.06, dark, [0, -0.02, 0], { parent: rotor });
var dome = new THREE.Mesh(new THREE.SphereGeometry(0.385, 48, 24, 0, Math.PI * 2, 0, Math.PI * 0.36), S.glass('#aeb6bf', { opacity: 0.10 })); dome.rotation.x = Math.PI / 2; dome.position.z = -0.06; met.add(dome);
// the slot and the bill
S.box(0.80, 0.13, 0.16, dark, [0, 0.55, 0.02], { parent: cab, r: 0.014 }); S.box(0.68, 0.018, 0.02, black, [0, 0.555, 0.10], { parent: cab, r: 0.003 });
var BW = 0.60, BH = 0.86, lines = 7, row = 0.093;
var billTex = S.texture(function (g, w, h) {
  g.fillStyle = '#dddbd4'; g.fillRect(0, 0, w, h); g.fillStyle = '#24272b'; g.font = '800 58px Inter, Arial'; g.textBaseline = 'middle'; g.fillText('ELECTRIC BILL', 44, 78); g.fillRect(44, 122, w - 88, 5);
  for (var n = 0; n < lines; n++) { var y = 122 + (n + 0.62) * row * h / BH * 1.0; g.fillStyle = n === 2 ? '#15181b' : '#85888c'; g.font = (n === 2 ? '800 ' : '600 ') + '50px Inter, Arial'; g.fillText(String(n + 1), 48, y); g.fillRect(112, y - 11, [250, 330, 390, 210, 300, 260, 340][n], 20); g.fillRect(w - 150, y - 11, 104, 20); }
}, { w: 760, h: Math.round(760 * BH / BW) });
var bill = S.panel(BW, 1, S.mat('#ffffff', { kind: 'paper', map: billTex, two: true, grain: 0.6 }), [0, 0, 0.115], { parent: cab });
var hi = S.box(BW + 0.05, row * 0.94, 0.006, S.mat('accent', { opacity: 0.34, glow: 'accent', glowPower: 0.35 }), [0, 0, 0.122], { parent: cab, r: 0.002, shadows: false });
var tPay = S.at('paying'), tThree = S.at('number three');
var tAnd = S.at('And you may'); lamp(bx - 0.2, -0.7, tAnd, 1.25, 27);
var T6 = S.rise(S.title('Number 3', { small: 'on your electric bill', w: 1.45, align: 'left', at: [bx + 1.62, 1.55, WALL + 0.8] }), tThree, 0.4);

// the bays' own lamps come on one after another as the hall is shown
for (i = 0; i < 13; i++) { var tube = S.box(1.7, 0.05, 0.16, S.mat('#ffffff', { glow: '#ffffff', glowPower: 2.2 }), [2 + i * 3.2, 4.86, 0.9], { shadows: false }); S.show(tube, tMiss - 0.25 + i * 0.09); }
var T0 = S.hide(S.rise(S.title('Missed?', { w: 2.3, at: [3.1, 1.85, -1.3], turn: -0.42 }), tMiss - 0.1, 0.35), 'hacked');

// ---- the one camera move
S.shot(
  { t: 0, pos: [-1.35, 1.80, 2.45], look: [0.02, 1.22, 0] },
  { t: tHow, pos: [-1.15, 1.92, 3.2], look: [0.35, 1.42, -0.2] },
  { t: tAg + 0.1, pos: [2.7, 1.72, 5.8], look: [5.5, 2.0, -0.5], fov: 36 },
  { t: tHack + 1.0, pos: [4.0, 1.68, 5.8], look: [6.8, 2.0, -0.5], fov: 36 },
  { t: tPeople + 0.25, pos: [7.4, 1.70, 5.7], look: [10.0, 2.12, -0.7], fov: 36 },
  { t: S.at('photos') + 0.3, pos: [7.85, 1.68, 5.75], look: [10.35, 2.12, -0.7], fov: 36 },
  { t: tHurt - 1.0, pos: [11.5, 1.42, 5.3], look: [13.9, 1.45, -0.2], fov: 35 },
  { t: tHurt + 1.2, pos: [11.95, 1.44, 5.0], look: [14.25, 1.42, -0.4], fov: 34 },
  { t: tThree + 0.2, pos: [19.3, 1.62, 1.8], look: [20.0, 1.62, WALL] },
  { t: S.dur, pos: [19.8, 1.60, 1.25], look: [20.12, 1.60, WALL] }
);
S.look.exposure = 1.4;
S.particles({ count: 500, box: [30, 4, 3], at: [10, 0.2, -0.4], color: '#cfd2d6', size: 0.011, drift: [0.05, 0.02, 0.01], opacity: 0.35 });
var ez = S.ease.inout, cl = S.clamp;
return function (t) {
  // 1: the lid lifts and hangs over the die; the lamp dips on "However"
  var p = ez(cl((t - 0.15) / 1.9, 0, 1)); lid.position.y = 0.08 + p * 0.40; lid.rotation.y = p * 0.35; lid.rotation.z = p * 0.05;
  key1.set(1 - 0.72 * ez(cl((t - tHow) / 0.7, 0, 1)));
  T1.visible = t >= S.at('heard') && t < tMiss + 0.3;
  // 2: the ring lights, the wheel spins, the bolts draw, the door swings
  segs.forEach(function (s, k) { s.material.emissiveIntensity = t > tAg - 0.35 + k * 0.034 ? 5 : 0; });
  var w = cl((t - tHack + 0.12) / 0.9, 0, 1); wheel.rotation.z = -w * w * (3 - 2 * w) * 9;
  var b = ez(cl((t - tHack) / 0.28, 0, 1)); bolts.forEach(function (o) { o.position.x = 1.12 + 0.17 - b * 0.22; });
  var o = cl((t - tHack - 0.22) / 1.5, 0, 1); hinge.rotation.y = -(1 - Math.pow(1 - o, 3)) * 1.75;
  inside.__light.intensity = 3.4 * cl((t - tHack - 0.2) / 0.4, 0, 1);
  // 3: the scan bar runs down; blocks where it has been
  var s = ez(cl((t - tBot - 0.35) / 1.75, 0, 1)), y = 2.74 - s * 1.86; bar.position.y = y;
  prints.forEach(function (q) { var done = cl((q.y + q.h - y) / q.h, 0, 1); q.over.visible = done > 0.002; q.over.scale.y = Math.max(0.001, done * q.h); q.over.position.y = q.h - done * q.h / 2; q.tx.wrapS = q.tx.wrapT = THREE.ClampToEdgeWrapping; q.tx.repeat.set(1, done); q.tx.offset.set(0, 1 - done); q.g.rotation.x = Math.sin(t * 1.4 + q.k) * 0.006; });
  // 4: the stack hangs and sways, is let go, breaks the desk
  var fall = 0.42, t0 = tHurt - fall, hang = 1.62, sway = Math.sin(t * 1.9) * 0.018, f = cl((t - t0) / fall, 0, 1), hitY = 0.75, k2 = cl((t - tHurt) / 0.16, 0, 1);
  var yS = t < t0 ? hang : t < tHurt ? hang - (hang - hitY) * f * f : hitY - (hitY - 0.23) * (1 - (1 - k2) * (1 - k2));
  stack.position.y = yS; stack.rotation.z = t < t0 ? sway : sway * (1 - f) + k2 * 0.045; stack.position.x = rx + (t < t0 ? sway * 0.6 : 0) + k2 * 0.02; rig.position.y = t < t0 ? hang : hang + Math.sin(Math.min(1, (t - t0) * 3) * 3.1416) * 0.10; rig.rotation.z = t < t0 ? sway : sway + Math.sin((t - t0) * 7) * 0.07 * Math.exp(-(t - t0) * 1.2);
  halves.forEach(function (h) { h.piv.rotation.z = h.s * k2 * 0.62; h.piv.position.y = 0.70 - k2 * 0.02; h.legs.rotation.z = -h.s * k2 * 0.16; });
  var fly = Math.max(0, t - tHurt), fl = Math.min(fly, 0.62); lap.position.set(rx - 0.14 - fl * 1.5, Math.max(0.012, 0.745 + fl * 1.3 - 4.9 * fl * fl), 0.12 + fl * 1.25); lap.rotation.set(fl * 1.1 * (fl < 0.62 ? 1 : 0), -fl * 1.6, fl * 1.9 * (fl < 0.62 ? 1 : 0)); face.material.emissiveIntensity = t > tHurt + 0.05 ? 0 : 1.7;
  mug.position.set(rx + 0.34 + fl * 1.7, Math.max(0.04, 0.745 + fl * 1.5 - 4.9 * fl * fl), 0.22 + fl * 1.0); mug.rotation.z = -Math.min(fl / 0.6, 1) * 1.57;
  // 5: the disc turns faster and faster, the wheels of the counter run, the bill feeds out
  var u = Math.max(0, t - tAnd + 0.3), turn = u * 1.2 + u * u * 1.1; rotor.rotation.y = turn; digits.forEach(function (d, k) { d.offset.y = (turn * 0.35 / Math.pow(3.1, 4 - k) + k * 0.3) % 1; d.wrapT = THREE.RepeatWrapping; });
  var out = BH * (0.12 + 0.88 * (1 - Math.pow(1 - cl((t - tAnd - 0.35) / 1.9, 0, 1), 2))), top = 0.56; bill.scale.y = out; bill.position.y = top - out / 2; billTex.wrapT = THREE.ClampToEdgeWrapping; billTex.repeat.set(1, out / BH); billTex.offset.set(0, 0);
  var on = cl((t - tThree) / 0.22, 0, 1), ly = top - out + BH - 122 / (760 * BH / BW) * BH - (2 + 0.62) * row; hi.visible = on > 0; hi.scale.x = Math.max(0.001, on); hi.position.y = ly; hi.position.x = -(BW + 0.05) / 2 * (1 - on);
};
