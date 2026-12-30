"""What is winning right now: every team fielded in the last day and a half, and how teams like it are doing.

The model behind the site needs many battles and is retrained once a day. This is lighter and is made again every hour.
A team is worth the results of the teams that look like it: the closer the twenty weapons, the more they count.
On 1,630 later battles of players it had not seen (30 December 2026), the fifth of teams it liked most won 6 points
more than their ELO predicts, and the fifth it liked least 8 points less. The same test showed its limit: between two
teams of the same mould that differ in one or two damage weapons it cannot tell which is better, and neither could
anything else that was tried. So the site only suggests a change when the gap is clear."""
import collections, json
import numpy as np
from .model import sig, LN

NEAR, DOUBT, GAIN, FLOOR, STRONG, ROWS = 2.5, 40, 1.8, 1000, 1500, 2200  # GAIN: in that test real gaps were twice the raw ones


def now(battles, patch=0, hours=36):
    last = max(b["at"] for b in battles)
    T, use = {}, collections.defaultdict(lambda: [0, 0, 0., 0.])  # weapon: teams lately, teams before, extra wins lately, games lately
    size, mix = [0, 0], [0, 0]
    for b in battles:
        if b["at"] < max(patch, last - hours * 3600) or b["winner"] < 0:
            continue
        for s in (0, 1):
            name, st, e = b["sides"][s][:3]
            o, oe = b["sides"][1 - s][1:3]
            if e < FLOOR:
                continue
            x = (b["winner"] == s) - float(sig(.25 * (e - oe) * LN))
            c = collections.Counter(k[0] for k in b["cards"][s])
            t = T.setdefault((st, tuple(sorted(c.items()))), dict(c=[0, 0.], b=[0, 0.], p=set(), at=0))
            t[o][0] += 1
            t[o][1] += x
            t["p"].add(name)
            t["at"] = max(t["at"], b["at"])
            if e >= STRONG:
                age = (last - b["at"]) / 3600
                w = 0 if age < 3 else 1 if age < 12 else None
                if w is None:
                    continue
                size[w] += 1
                if not w:
                    mix[st == "b"] += 1
                for k in c:
                    if k.startswith(("dps:", "caller:")):
                        u = use[st, k]
                        u[w] += 1
                        if not w:
                            u[2] += x
                            u[3] += 1
    W = sorted({k for _, c in T for k, _ in c})
    I = {w: i for i, w in enumerate(W)}
    rows = []
    for st in "cb":
        L = [(c, t) for (s, c), t in T.items() if s == st]
        if not L:
            continue
        L.sort(key=lambda z: (-(z[1]["c"][0] + z[1]["b"][0]), -z[1]["at"]))
        X = np.zeros((len(L), len(W)), np.int16)
        for i, (c, _) in enumerate(L):
            for k, v in c:
                X[i, I[k]] = v
        N = np.array([[t["c"][0], t["b"][0]] for _, t in L], float)
        S = np.array([[t["c"][1], t["b"][1]] for _, t in L])
        for i, (c, t) in enumerate(L[:ROWS // 2]):
            w = np.exp(-(20 - np.minimum(X, X[i]).sum(1)) / NEAR)
            n, s = w @ N, w @ S
            rows.append([st, [z for k, v in c for z in (I[k], v)], *map(int, N[i]), *(round(float(v), 2) for v in S[i]), len(t["p"]),
                         *(round(float(v), 3) for v in GAIN * s / (n + DOUBT)), round(float(n.sum()), 1)])
    rise = []
    if min(size) >= 60:
        for (st, k), (a, b, x, n) in use.items():
            p, q = a / size[0], b / size[1]
            z = (p - q) / np.sqrt((a + b) / sum(size) * (1 - (a + b) / sum(size)) * (1 / size[0] + 1 / size[1]) + 1e-9)
            if abs(z) >= 2 and max(p, q) >= .04:
                rise.append([st, k, round(p, 3), round(q, 3), round(x / (n + 20), 3)])
        rise.sort(key=lambda r: -abs(r[2] - r[3]))
    return dict(at=last, near=NEAR, doubt=DOUBT, gain=GAIN, w=W, rows=rows, rise=rise[:8], clap=round(mix[0] / sum(mix), 3) if sum(mix) >= 60 else None)
