"""The win model: ridge logistic regressions per matchup, refitted with reweighted players to know how sure it is."""
import base64, collections
import numpy as np
from scipy.optimize import minimize

ROLES = ["tank", "heal", "support", "dps"]
BANDS = [0, 1000, 1200, 1400, 1600, 1800, 2100, 9999]
CODE = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
sig = lambda z: 1 / (1 + np.exp(-np.clip(z, -30, 30)))
LN = np.log(10) / 400


class Data:
    """Decided battles as arrays. W lists every role:weapon seen."""
    def __init__(self, battles):
        self.all = battles
        self.W = sorted({c[0] for b in battles for s in b["cards"] for c in s})
        self.P = sorted({s[0] for b in battles for s in b["sides"]})
        wi, pi = {w: i for i, w in enumerate(self.W)}, {p: i for i, p in enumerate(self.P)}
        ro = np.array([ROLES.index(w.split(":")[0]) if w.split(":")[0] in ROLES else -1 for w in self.W])
        self.rows = []
        for b in battles:
            t = []
            for s in (0, 1):
                w = np.bincount([wi[c[0]] for c in b["cards"][s]], minlength=len(self.W)).astype(float)
                t.append((w, tuple(int(w[ro == k].sum()) for k in range(4)), float(np.mean([c[2] for c in b["cards"][s]]))))
            self.rows.append(dict(at=b["at"], w=b["winner"], st=[x[1] for x in b["sides"]], e=[x[2] for x in b["sides"]],
                                  p=[pi[x[0]] for x in b["sides"]], name=[x[0] for x in b["sides"]], t=t))
        self.dec = [r for r in self.rows if r["w"] >= 0]


def fit(X, y, L, sw=None, prior=None, start=None):
    sw = np.ones(len(y)) if sw is None else sw
    prior = np.zeros(X.shape[1]) if prior is None else prior

    def f(v):
        z = X @ v
        return np.sum(sw * (np.logaddexp(0, z) - y * z)) + .5 * np.sum(L * (v - prior) ** 2), X.T @ (sw * (sig(z) - y)) + L * (v - prior)
    return minimize(f, prior if start is None else start, jac=True, method="L-BFGS-B").x


class Model:
    """Feature layout per style: weapon counts, first/second/third copy flags, formation flags, average rating."""
    def __init__(self, D, versions=60, seed=7, patch=0):
        """patch: when the game last changed. Battles from before it count half."""
        self.D, self.nd, self.patch = D, versions, patch
        cnt, fc = {s: collections.Counter() for s in "cb"}, {s: collections.Counter() for s in "cb"}
        for r in D.dec:
            for s in (0, 1):
                for i in np.nonzero(r["t"][s][0])[0]:
                    cnt[r["st"][s]][i] += 1
                fc[r["st"][s]][r["t"][s][1]] += 1
        n = {s: sum(fc[s].values()) for s in "cb"}
        self.fc = fc
        # the page stores a lineup with one character per card, so at most 62 weapons per style
        self.K = {s: sorted(int(i) for i, c in cnt[s].most_common(len(CODE)) if c >= max(8, .001 * n[s])) for s in "cb"}
        self.F = {s: sorted(f for f, c in fc[s].items() if c >= max(25, .003 * n[s])) for s in "cb"}
        self.size = {s: 4 * len(self.K[s]) + len(self.F[s]) + 1 for s in "cb"}
        self.mu = {s: np.mean([self.x(s, r["t"][q]) for r in D.dec for q in (0, 1) if r["st"][q] == s], 0) for s in "cb"}
        self.rng, self.M = np.random.default_rng(seed), {}

    def x(self, st, t):
        w = t[0][self.K[st]]
        return np.concatenate([w, w >= 1, w >= 2, w >= 3, [t[1] == f for f in self.F[st]], [t[2] - 80]]).astype(float)

    def lam(self, st):
        return np.r_[np.full(4 * len(self.K[st]), 100.), np.full(len(self.F[st]), 10.), 30.]

    def table(self, name, rows=None):
        """Design matrix, result, penalties and players of one matchup: cc, bb or cb (clap side first)."""
        X, y, pl = [], [], []
        for r in self.D.dec if rows is None else rows:
            st = r["st"][0] + r["st"][1]
            if st != name and not (name == "cb" and st == "bc"):
                continue
            a, b = (1, 0) if name == "cb" and st == "bc" else (0, 1)
            e = (r["e"][a] - r["e"][b]) * LN
            xa, xb = self.x(name[0], r["t"][a]) - self.mu[name[0]], self.x(name[1], r["t"][b]) - self.mu[name[1]]
            X.append(np.r_[1, e, xa, -xb] if name == "cb" else np.r_[e, xa - xb])
            y.append(float(r["w"] == a))
            pl.append((r["p"][a], r["p"][b]))
        L = np.r_[.01, 1, 1.7 * self.lam("c"), 1.7 * self.lam("b")] if name == "cb" else np.r_[1, (2.5 if name == "cc" else 1) * self.lam(name[0])]
        return np.array(X), np.array(y), L, np.array(pl)

    def age(self, name):
        """How much each battle of a matchup counts, in the order of its table."""
        same = lambda r: (r["st"][0] + r["st"][1]) in ((name, "bc") if name == "cb" else (name,))
        return np.array([1. if r["at"] >= self.patch else .5 for r in self.D.dec if same(r)])

    def train(self):
        for name in ("cc", "bb", "cb"):
            X, y, L, pl = self.table(name)
            old = self.age(name)
            w, n, dr = fit(X, y, L, old), old.sum(), []
            for _ in range(self.nd):
                u = self.rng.exponential(1, len(self.D.P))
                sw = u[pl[:, 0]] * u[pl[:, 1]] * old
                p0 = self.rng.normal(0, 1 / np.sqrt(L))
                p0[:2 if name == "cb" else 1] = 0
                dr.append(fit(X, y, L, sw * n / sw.sum(), p0, w))
            dr = np.array(dr)
            self.M[name] = np.vstack([w, dr + w - dr.mean(0)])
            if name == "cc":  # clap mirrors carry little signal, so their effects are halved. The caller's weapon is the exception
                k = len(self.K["c"])
                cal = {j for j, i in enumerate(self.K["c"]) if self.D.W[i].startswith("caller:")}
                self.M[name] *= np.array([1 if 1 <= c <= 4 * k and (c - 1) % k in cal else .5 for c in range(len(w))])
        return self

    def check(self, folds=8, seeds=2):
        """How often it calls battles between players it has not seen, and how good the confident calls are."""
        out = {}
        for name in ("cb", "bb", "cc"):
            X, y, L, pl = self.table(name)
            Z, Q = [], []
            for sd in range(seeds):
                g = np.random.default_rng(sd).integers(0, folds, len(self.D.P))
                for k in range(folds):
                    te = (g[pl] == k).any(1)
                    if 5 <= te.sum() < len(y) - 50:
                        Z.append(X[te] @ fit(X[~te], y[~te], L))
                        Q.append(y[te])
            p, q = sig(np.concatenate(Z)), np.concatenate(Q)
            c, h = np.maximum(p, 1 - p), (p > .5) == (q > .5)
            top = c >= np.quantile(c, .8)
            out[name] = dict(n=len(y), acc=float(h.mean()), ll=float(-np.mean(q * np.log(p) + (1 - q) * np.log(1 - p))),
                             said=float(c[top].mean()), won=float(h[top].mean()))
        return out

    def central(self):
        """Just enough to call future battles, so tomorrow's run can grade today's model."""
        return dict(W=self.D.W, K=self.K, F={s: [list(f) for f in self.F[s]] for s in "cb"}, mu={s: self.mu[s].round(5).tolist() for s in "cb"},
                    w={k: v[0].round(5).tolist() for k, v in self.M.items()}, to=max(r["at"] for r in self.D.rows))

    def export(self, skip=()):
        """The data file the page's simulator reads."""
        D, rng = self.D, np.random.default_rng(11)
        q = lambda A: base64.b64encode(np.round(np.clip(A, -6, 6) * 5000).astype("<i2").tobytes()).decode()
        pool = [{"c": [], "b": []} for _ in BANDS[:-1]]
        mix = np.zeros((len(pool), 2))
        nr = len(D.dec)
        # newest battles first, so opponents are what people play now
        for i in np.argsort([-r["at"] for r in D.dec]) if nr else []:
            r = D.dec[i]
            for s in (0, 1):
                g, st = max(0, int(np.searchsorted(BANDS, r["e"][s], "right")) - 1), r["st"][s]
                if r["name"][s] in skip:
                    continue
                mix[g][st == "b"] += 1
                w, L = r["t"][s][0], pool[g][st]
                if len(L) < (120 if st == "c" else 90) and all(k in self.K[st] for k in np.nonzero(w)[0]):
                    L.append("".join(CODE[self.K[st].index(k)] * int(w[k]) for k in np.nonzero(w)[0]) + str(round(r["t"][s][2], 1)))
        for st in "cb":  # a band with too few lineups borrows from its neighbours
            for g in range(len(pool)):
                for d in range(1, len(pool)):
                    if len(pool[g][st]) >= 15:
                        break
                    for h in (g - d, g + d):
                        if 0 <= h < len(pool):
                            pool[g][st] += pool[h][st][:15]
        cap = {s: {i: 1 for i in self.K[s]} for s in "cb"}
        for s in "cb":
            for i in self.K[s]:
                v = [r["t"][q_][0][i] for r in D.dec for q_ in (0, 1) if r["st"][q_] == s]
                cap[s][i] = max([k for k in range(1, 7) if sum(z >= k for z in v) >= max(12, .0015 * len(v))] or [1])
        self.cap = cap
        return {"cap": {s: [cap[s][i] for i in self.K[s]] for s in "cb"}, "k": {s: [D.W[i] for i in self.K[s]] for s in "cb"},
                "f": {s: ["-".join(map(str, f)) for f in self.F[s]] for s in "cb"}, "mu": {s: self.mu[s].round(4).tolist() for s in "cb"},
                "nd": self.nd, "m": {k: q(v) for k, v in self.M.items()}, "bands": BANDS,
                "mix": [round(float((m[0] + 3) / (m.sum() + 5)), 2) for m in mix], "pool": [{s: ";".join(p[s]) for s in "cb"} for p in pool],
                "fc": {s: {"-".join(map(str, f)): c for f, c in self.fc[s].items()} for s in "cb"}}


def grade(old, D):
    """How a stored model called the battles played after it was trained."""
    ix = {w: i for i, w in enumerate(D.W)}
    hit = n = 0
    for r in D.dec:
        if r["at"] <= old["to"]:
            continue
        st = r["st"][0] + r["st"][1]
        a, b = (1, 0) if st == "bc" else (0, 1)
        name = "cb" if st == "bc" else st

        def x(s, t):
            w = np.array([t[0][ix[old["W"][i]]] if old["W"][i] in ix else 0 for i in old["K"][s]])
            return np.concatenate([w, w >= 1, w >= 2, w >= 3, [list(t[1]) == f for f in old["F"][s]], [t[2] - 80]]).astype(float) - np.array(old["mu"][s])
        e, xa, xb, w = (r["e"][a] - r["e"][b]) * LN, x(name[0], r["t"][a]), x(name[1], r["t"][b]), np.array(old["w"][name])
        z = np.r_[1, e, xa, -xb] @ w if name == "cb" else np.r_[e, xa - xb] @ w
        hit += (z > 0) == (r["w"] == a)
        n += 1
    return dict(n=n, acc=hit / n if n else None)


def problem(new, last, n, minimum):
    """Why a freshly trained model must not go live, or None."""
    if n < minimum:
        return f"only {n} decided battles, {minimum} needed"
    if new["cb"]["ll"] > np.log(2):
        return "clap against brawl is called worse than a coin flip"
    for k in ("cb", "bb"):
        if last and new[k]["acc"] < last[k]["acc"] - .04:
            return f"{k} accuracy fell from {last[k]['acc']:.3f} to {new[k]['acc']:.3f}"
    return None
