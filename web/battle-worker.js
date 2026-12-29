'use strict';
// Runs the game's own combat engine away from the page. It gets two teams and a seed, and says who won.
const enc = new TextEncoder(), dec = new TextDecoder();
let X = null;
const call = (fn, bytes) => {
  const p = X.pts_alloc(bytes.length);
  new Uint8Array(X.memory.buffer, p, bytes.length).set(bytes);
  const code = fn(p, bytes.length), out = dec.decode(new Uint8Array(X.memory.buffer, X.pts_out_ptr(), X.pts_out_len()));
  if (code) throw Error(out.slice(0, 200));
  return out;
};
const ready = (async () => {
  const get = async f => { const r = await fetch(f + self.location.search); if (!r.ok) throw Error('Could not load ' + f); return r.arrayBuffer(); };
  const [wasm, data] = await Promise.all([get('battle.wasm'), get('battle-data.json')]);
  X = (await WebAssembly.instantiate(wasm, {})).instance.exports;
  call((p, l) => X.pts_engine_new(p, l), new Uint8Array(data));
})();
// The player's team is { st, ambience, gear: { weapon: { slot: piece } }, cards: [[role, weapon, rating shown, own rating, four stats or null]] }.
const stat = v => ({ constance: v[0], reactivite: v[1], vision: v[2], mecaniques: v[3] }), full = { tank: 100, support: 100, dps: 100, heal: 100 };
const card = (i, role, weapon, own, w1, w2, rating, stats, fill, stars, gear) => {
  const id = 'c' + i, c = { id, playerKey: id, name: id, role, mainRole: own, weapon, mainWeapon: w1, weapon2: w2, overall: rating, kind: role === 'caller' ? 'caller' : 'base', rarity: 'Or', stats: stat(stats), fill };
  if (stars) c.stars = stars;
  if (gear && Object.keys(gear).length) c.gear = gear;
  return c;
};
const team = (st, ambiance, cards) => {
  const style = st === 'c' ? 'clap' : 'brawl';
  return { name: 'x', style, compId: style, compName: 'x', ambiance, caller: cards.find(c => c.role === 'caller'), fighters: cards.filter(c => c.role !== 'caller') };
};
const mine = (t, gear) => team(t.st, t.ambience, t.cards.map(([role, weapon, shown, own, stats], i) => {
  const v = Math.round(shown), four = stats ? stats.map(x => Math.round(x * shown / own)) : [v, v, v, v];
  return card(i, role, weapon, role, weapon, weapon, v, four, full, 1, gear && t.gear?.[weapon]);
}));
// A rival is a complete team from a real battle: [style, ambience, cards], with its own stats, stars and gear.
const rival = ([st, ambience, cards], gear) => team(st, ambience, cards.map(([role, weapon, own, w1, w2, rating, stats, f, stars, g], i) =>
  card(i, role, weapon, own, w1, w2, rating, stats, { tank: f[0], support: f[1], dps: f[2], heal: f[3] }, stars, gear && g)));
const fight = (a, b, seed) => JSON.parse(call((p, l) => X.pts_simulate(p, l, 0), enc.encode(JSON.stringify({ seed, mode: 'ranked', replay: false, sideA: a, sideB: b })))).winner;
// The two teams swap sides on every other battle. An engine that no longer knows a piece of gear plays without it.
onmessage = async e => {
  const { id, a, b, seed, flip } = e.data;
  let r = null;
  try {
    await ready;
    const play = gear => flip ? fight(rival(b, gear), mine(a, gear), seed) : fight(mine(a, gear), rival(b, gear), seed);
    let w;
    try { w = play(true); } catch { w = play(false); }
    r = w === 'A' || w === 'B' ? +((w === 'A') !== flip) : .5;
  } catch (x) { postMessage({ id, r: null, why: X ? 'team' : 'load' }); return; }
  postMessage({ id, r });
};
