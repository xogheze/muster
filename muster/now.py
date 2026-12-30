"""What is winning right now: every team fielded in the last day and a half, and how teams like it are doing.

The model behind the site needs many battles and is retrained once a day. This is lighter and is made with every update.
Each weapon a team brings, and each extra copy of it, has a weight against clap and another against brawl. All weights are
found together, so a weapon is not praised for the company it keeps, and recent battles count more.
Tested on the 1,274 battles that came after the ones it had learned from (30 December 2026), its opinion went with the real
result at 0.23, against 0.15 for the first version, which averaged the results of teams that looked alike and so favoured
whatever most people played. Above 1,900 ELO it was 0.14 against 0.09. That is still modest: most of a battle is not in
the choice of weapons, so the site only suggests a change when the gap is clear."""
import collections, json
import numpy as np
from .model import sig, LN

NEAR, FLOOR, STRONG, ROWS = 2.5, 1000, 1500, 2200
SEEN, FADE, HOLD = 60, 8, 800  # teams that must have brought a weapon, hours until a battle counts a third, and how firmly weights stay near zero
TOP, FIELD = 1900, 6  # the rivals a team is measured against: this strong, seen in the last hours


def weights(battles, last, patch=0):
    """What each weapon is worth. Returns [[weapon, copy]], then for each style and rival style the weights and the starting point."""
    B = [b for b in battles if b["at"] >= max(patch, last - 72 * 3600) and b["winner"] >= 0 and min(s[2] for s in b["sides"]) >= FLOOR]
    C = [[collections.Counter(k[0] for k in b["cards"][s]) for s in (0, 1)] for b in B]
    use = collections.Counter((k, n) for c in C for x in c for k, v in x.items() for n in range(1, min(v, 4) + 1))
    F = {k: i for i, k in enumerate(sorted(k for k, n in use.items() if n >= SEEN))}
    if len(B) < 500 or not F:
        return None
    d = len(F)
    ix = [[[F[k, n] for k, v in x.items() for n in range(1, min(v, 4) + 1) if (k, n) in F] for x in c] for c in C]
    st = [[int(s[1] == "b") for s in b["sides"]] for b in B]
    X = np.zeros((len(B), 4 * d + 2), np.float32)
    for i, b in enumerate(B):
        for s, sign in ((0, 1), (1, -1)):
            np.add.at(X[i], [(2 * st[i][s] + st[i][1 - s]) * d + j for j in ix[i][s]], sign)
        X[i, -2], X[i, -1] = 3 * (st[i][0] - st[i][1]), (b["sides"][0][2] - b["sides"][1][2]) / 200
    y = np.array([(b["winner"] == 0) - .5 for b in B])
    w = np.exp(-np.array([(last - b["at"]) / 3600 for b in B]) / FADE)
    A = (X * w[:, None]).T.astype(float) @ X
    A[np.diag_indices_from(A)] += HOLD * w.mean()
    th = np.linalg.solve(A, (X * w[:, None]).T.astype(float) @ y)
    # the average strong rival of each style, so that a team's number is its chance against the people met up there
    field = []
    for o in (0, 1):
        for low, late in ((TOP, FIELD), (STRONG, 24), (0, 10 ** 6)):
            L = [ix[i][s] for i, b in enumerate(B) for s in (0, 1) if st[i][s] == o and b["sides"][s][2] >= low and b["at"] > last - late * 3600]
            if len(L) >= 100 or low == 0:
                break
        field.append(np.bincount([j for z in L for j in z], minlength=d) / max(1, len(L)))
    W, base = [], []
    for s in (0, 1):
        for o in (0, 1):
            W.append([round(float(v), 4) for v in th[(2 * s + o) * d:(2 * s + o + 1) * d]])
            base.append(round(float(3 * (s - o) * th[-2] - field[o] @ th[(2 * o + s) * d:(2 * o + s + 1) * d]), 4))
    return [[k, n] for k, n in F], W, base


def worth(M, st, comp):
    """How much more than half a team wins, against clap and against brawl."""
    keys, W, base = M
    s = 2 * (st == "b")
    return [base[s + o] + sum(w for (k, n), w in zip(keys, W[s + o]) if comp.get(k, 0) >= n) for o in (0, 1)]


def now(battles, patch=0, hours=36):
    last = max(b["at"] for b in battles)
    M = weights(battles, last, patch)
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
            n, e = w @ N, worth(M, st, dict(c)) if M else (0, 0)
            rows.append([st, [z for k, v in c for z in (I[k], v)], *map(int, N[i]), *(round(float(v), 2) for v in S[i]), len(t["p"]),
                         *(round(float(v), 3) for v in e), round(float(n.sum()), 1)])
    rise = []
    if min(size) >= 60:
        for (st, k), (a, b, x, n) in use.items():
            p, q = a / size[0], b / size[1]
            z = (p - q) / np.sqrt((a + b) / sum(size) * (1 - (a + b) / sum(size)) * (1 / size[0] + 1 / size[1]) + 1e-9)
            if abs(z) >= 2 and max(p, q) >= .04:
                rise.append([st, k, round(p, 3), round(q, 3), round(x / (n + 20), 3)])
        rise.sort(key=lambda r: -abs(r[2] - r[3]))
    return dict(at=last, near=NEAR, m=M and [[[I[k], n] for k, n in M[0] if k in I], *[[[w for w, (k, _) in zip(v, M[0]) if k in I] for v in M[1]], M[2]]], w=W, rows=rows, rise=rise[:8], clap=round(mix[0] / sum(mix), 3) if sum(mix) >= 60 else None)
