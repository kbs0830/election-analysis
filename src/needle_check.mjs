// 直接拿 site/needle.html 的推估程式來跑。node src/needle_check.mjs check|fit|estimate|radar < 資料（build_needle.py 會呼叫）
//   check：500 組開票順序（小所先 250、隨機 250），另加地區先開 250 組，看 95%／80% 範圍有沒有包住最後結果，跟直接累計比誤差
//   fit：兩次歷史變化各自用最大概似估層級變異，輸出每一次的值與較大的那個
import { readFileSync } from "node:fs";

const page = readFileSync(new URL("../site/needle.html", import.meta.url), "utf8");
const core = page.match(/<script>\r?\n(\/\/ 推估（[\s\S]*?)<\/script>/)[1];
const { unpack, makeNeedle, sequence, chances } = new Function(core + ";return{unpack,makeNeedle,sequence,chances}")();
const input = JSON.parse(readFileSync(0, "utf8"));
const round = (x, k = 4) => +x.toFixed(k);

function check(F) {
  const D = unpack(F), rows = [];
  for (const race of Object.keys(D.races)) {
    const votes = D.races[race], valid = new Float64Array(D.n), tot = [0, 0, 0];
    let all = 0;
    const local = Array.from({ length: D.nc }, () => [0, 0, 0, 0]);
    for (let i = 0; i < D.n; i++) { for (let j = 0; j < votes.length - 1; j++) valid[i] += votes[j][i]; all += valid[i]; for (let a = 0; a < 3; a++) { tot[a] += votes[a][i]; local[D.tc[D.vt[D.v[i]]]][a] += votes[a][i]; } local[D.tc[D.vt[D.v[i]]]][3] += valid[i]; }
    const real = tot.map(x => x / all), top = real.indexOf(Math.max(...real));
    for (const [group, kinds, reps] of [["size", ["size"], 250], ["random", ["random"], 250], ["region", ["D", "K"], 125]]) {
      const at = [.05, .1, .2, .5].map(f => ({ race, group, at: f, n: 0, c95: 0, c80: 0, e: 0, naive: 0, called: 0, wrong: 0, cn: 0, cc: 0, ccalled: 0, cwrong: 0 }));
      for (const kind of kinds) for (let r = 0; r < reps; r++) {
        const o = sequence(D, kind, 1000 + r), N = makeNeedle(D, votes);
        let j = 0;
        for (const R of at) {
          for (const to = Math.round(D.n * R.at); j < to; j++) N.report(o[j]);
          const { all: x, county } = N.estimate(), p = chances(x), g = N.got.length - 4;
          for (let a = 0; a < 3; a++) {
            const d = x.share[a] - real[a], sd = Math.sqrt(x.cov[a * 4]);
            R.n++; R.c95 += Math.abs(d) < 1.96 * sd; R.c80 += Math.abs(d) < 1.2816 * sd; R.e += d * d; R.naive += (N.got[g + a] / N.got[g + 3] - real[a]) ** 2;
          }
          county.forEach((y, c) => {
            const T = local[c], q = chances(y, 1000), w = q.findIndex(x => x > .99);
            for (let a = 0; a < 3; a++) { R.cn++; R.cc += Math.abs(y.share[a] - T[a] / T[3]) <= 1.96 * Math.sqrt(Math.max(0, y.cov[a * 4])) + 1e-9; }
            R.ccalled += w >= 0; R.cwrong += w >= 0 && T[w] < Math.max(T[0], T[1], T[2]);
          });
          const w = p.findIndex(x => x > .99);
          R.called += w >= 0; R.wrong += w >= 0 && w !== top;
        }
      }
      rows.push(...at.map(R => ({ race, order: group, at: R.at, tracks: R.n / 3, c95: round(R.c95 / R.n), c80: round(R.c80 / R.n), rmse: round(100 * Math.sqrt(R.e / R.n), 3), naive: round(100 * Math.sqrt(R.naive / R.n), 3), called: R.called, wrong: R.wrong, county: round(R.cc / R.cn), ccalled: R.ccalled, cwrong: R.cwrong })));
    }
  }
  return rows;
}

function logdet(M, m) {
  const A = Float64Array.from(M);
  let d = 0;
  for (let c = 0; c < m; c++) { const x = A[c * m + c]; d += Math.log(x); for (let i = c + 1; i < m; i++) { const f = A[i * m + c] / x; for (let j = c; j < m; j++) A[i * m + j] -= f * A[c * m + j]; } }
  return d;
}
function likelihood(D, N, which, h) { // 邊際概似；民進黨、國民黨兩欄（第三欄是 1 減前兩欄），或投票率一欄
  D.H = { ...D.H, [which]: h };
  N.estimate();
  const f = which === "s" ? N.parts.S : N.parts.U, q = f.q > 1 ? 2 : 1, { VV, m } = N.parts;
  let ld = logdet(f.P, D.p) + (D.p - 1) * Math.log(h.b);
  for (let j = 0; j < m; j++) ld += Math.log(f.s.e + h.n / VV[j]);
  for (const [A, g] of [[f.s.L, h.v], [f.T.A, h.t], [f.C.A, h.c]]) for (const x of A) ld += Math.log1p(g * x);
  return -.5 * q * ld - .5 * (5 + m) * logdet(q > 1 ? [f.S[0], f.S[1], f.S[3], f.S[4]] : [f.S[0]], q);
}
function fit(sets) {
  const each = sets.map(F => { const out = {};
    for (const which of ["s", "u"]) {
      const D = unpack(F), at = h => { D.H = { ...D.H, [which]: h }; const N = makeNeedle(D, D.races.P); for (let i = 0; i < D.n; i++) N.report(i); return likelihood(D, N, which, h); };
      let h = { ...F.H[which] }, best = at(h);
      for (let step = 1.2; step > .08;) { let moved = false; for (const k of ["v", "t", "c", "b"]) for (const g of [-1, 1]) { const x = { ...h, [k]: h[k] * Math.exp(g * step) }, y = at(x); if (y > best + .01) { best = y; h = x; moved = true; } } if (!moved) step /= 2; }
      out[which] = h;
    } return out; });
  return { each, larger: Object.fromEntries(["s", "u"].map(w => [w, Object.fromEntries(Object.keys(each[0][w]).map(k => [k, +Math.max(...each.map(e => e[w][k])).toPrecision(2)]))])) };
}
function estimate({ F, race, order }) { const D = unpack(F), N = makeNeedle(D, D.races[race]); for (const i of order) N.report(i); return N.estimate(); }
/** 跟附近比差很多的所；votes 可以換成別的票數（模擬讀進來的檔案） */
function radar({ F, race, order, votes }) { const D = unpack(F), N = makeNeedle(D, votes ?? D.races[race]); for (const i of order) N.report(i); return N.radar(); }

console.log(JSON.stringify(process.argv[2] === "check" ? check(input[0]) : process.argv[2] === "fit" ? fit(input) : process.argv[2] === "radar" ? radar(input) : estimate(input)));
