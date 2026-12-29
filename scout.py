"""What is changing among strong players, which weapons carry their weight, and strong comps nobody has played."""
import collections, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
from .model import sig, ROLES


def wr(rows, mine, his=None):
    """wins and losses of the sides that match `mine` against sides that match `his`"""
    w = l = 0
    for r in rows:
        for s in (0, 1):
            if mine(r, s) and (his is None or his(r, 1 - s)):
                w, l = w + (r["w"] == s), l + (r["w"] != s)
    return int(w), int(l)


def label(a, b, now, tz):
    f = lambda t: dt.datetime.fromtimestamp(t, ZoneInfo(tz))
    a, b = f(a), f(b)
    if (b - a).total_seconds() > 36 * 3600:
        return f"{a.day} to {b.day} {b:%b}"
    return f"to {b:%H:%M}, {b.day} {b:%b}"


def scout(M, cfg, now, log=print):
    D, W, strong = M.D, M.D.W, cfg["site"]["strong_elo"]
    skip = set(cfg["players"])
    side = [dict(at=r["at"], st=r["st"][s], w=r["t"][s][0], f=r["t"][s][1], e=r["e"][s], won=r["w"] == s) for r in D.dec for s in (0, 1) if r["name"][s] not in skip]
    R = [r for r in side if r["e"] >= strong and r["at"] >= now - 14 * 86400]
    if len(R) < 400:  # a quiet stretch: widen instead of drawing noise
        R = sorted(side, key=lambda r: -r["e"])[:max(400, len(side) // 3)]
    qs = np.quantile([r["at"] for r in R], np.linspace(0, 1, 6))
    bk = lambda r: min(4, int(np.searchsorted(qs, r["at"], "right")) - 1)
    B = [[r for r in R if bk(r) == k] for k in range(5)]
    late, early = B[3] + B[4], B[0] + B[1]
    share = sum(r["st"] == "c" for r in late) / len(late)
    pct = lambda L, f: float(np.mean([f(r) for r in L])) if L else 0.
    of = lambda L, s: [r for r in L if r["st"] == s]
    tr = {"c": {"share": [pct(b, lambda r: r["st"] == "c") for b in B], "d9": [pct(of(b, "c"), lambda r: r["f"][3] >= 9) for b in B]},
          "b": {"share": [pct(b, lambda r: r["st"] == "b") for b in B]}}

    # ---- setups worth a headline: how common, how that changed, and real results against each style
    name = {"c": "Clap", "b": "Brawl"}
    kinds = [("c", "Nine-DPS clap", lambda f: f[3] >= 9), ("c", "Clap with 7 or 8 DPS", lambda f: f[3] in (7, 8)), ("c", "Five-heal clap", lambda f: f[1] >= 5)]
    kinds += [("b", f"Brawl {'-'.join(map(str, f))}", lambda g, f=f: g == f) for f, _ in collections.Counter(r["f"] for r in side if r["st"] == "b").most_common(4)]
    S = []
    for st, title, ok in kinds:
        mine = lambda r, s: r["st"][s] == st and ok(r["t"][s][1])
        a, b = wr(D.dec, mine, lambda r, s: r["st"][s] == "c"), wr(D.dec, mine, lambda r, s: r["st"][s] == "b")
        u0, u1 = (pct(L, lambda r: r["st"] == st and ok(r["f"])) for L in (early, late))
        se = np.sqrt(max(1e-9, u0 * (1 - u0) / len(early) + u1 * (1 - u1) / len(late)))
        S.append(dict(st=st, name=title, c=a, b=b, use=u1, ch=u1 - u0, sure=abs(u1 - u0) > 2 * se and abs(u1 - u0) >= .03))
    rate, lo = lambda v: v[0] / max(1, sum(v)), lambda v: rate(v) - 1.3 * np.sqrt(.25 / max(1, sum(v)))
    say = lambda v, o: f"Wins {100 * rate(v):.0f}% against {o}, in {sum(v):,} battles."
    up = max((s for s in S if s["sure"] and s["ch"] > 0), key=lambda s: s["ch"], default=None)
    top = max((s for s in S if s is not up), key=lambda s: s["use"])
    lead = [(up, "Rising")] if up else []
    lead.append((top, "Most played" if top["use"] >= max(s["use"] for s in S) else "Common"))
    rest = [s for s in S if all(s is not x for x, _ in lead) and sum(s["c"]) >= 60 and sum(s["b"]) >= 60]
    if rest:
        best = max(rest, key=lambda s: share * lo(s["c"]) + (1 - share) * lo(s["b"]))
        lead.append((best, "Best record" if share * lo(best["c"]) + (1 - share) * lo(best["b"]) > .5 else "Worth knowing"))
    cards = [dict(name=s["name"], tag=t, up=t == "Rising", text=" ".join(say(v, o) for v, o in ((s["c"], "clap"), (s["b"], "brawl")) if sum(v) >= 30) or "Too few battles to judge.") for s, t in lead]
    if up:
        weak = [o for v, o in ((up["c"], "Clap"), (up["b"], "Brawl")) if sum(v) >= 100 and rate(v) + 1.3 * np.sqrt(.25 / sum(v)) < .5]
        good = [o for v, o in ((up["c"], "clap"), (up["b"], "brawl")) if sum(v) >= 100 and lo(v) > .5]
        head = f"{up['name']} is rising. " + (f"{weak[0]} has the edge on it." if weak else f"It has the edge on {good[0]}." if good else "No clear answer to it yet.")
    else:
        head = f"{top['name']} still rules the field."
    table = [[s["name"], list(s["c"]), list(s["b"]), round(s["use"], 3), round(s["ch"], 3)] for s in sorted(S, key=lambda s: -s["use"])]

    # ---- weapon values: first copy against an average weapon of the same role, in points of win chance
    off = {"c": 2, "b": 2 + M.size["c"]}
    wv = {("c", "c"): M.M["cc"][:, 1:], ("b", "b"): M.M["bb"][:, 1:], ("c", "b"): M.M["cb"][:, 2:2 + M.size["c"]], ("b", "c"): M.M["cb"][:, 2 + M.size["c"]:]}
    WI = []
    for s in "cb":
        k = len(M.K[s])
        L1, L0, every = of(late, s), of(early, s), of(side, s)
        for ro in ["caller"] + ROLES:
            I = [(j, i) for j, i in enumerate(M.K[s]) if W[i].startswith(ro + ":")]
            if not I:
                continue
            use, E = np.array([np.mean([r["w"][i] for r in every]) for _, i in I]), {}
            for o in "cb":
                m = wv[(s, o)]
                e = np.stack([m[:, j] + m[:, k + j] for j, _ in I], 1)
                E[o] = 25 * (e - (e * use).sum(1, keepdims=True) / use.sum())
            for q, (j, i) in enumerate(I):
                al = share * E["c"][:, q] + (1 - share) * E["b"][:, q]
                U = [r for r in every if r["w"][i] > 0]
                WI.append([s, W[i], round(float(E["c"][0, q]), 1), round(float(E["b"][0, q]), 1), round(float(al[0]), 1), round(float((al[1:] > 0).mean()), 2),
                           round(pct(L1, lambda r: r["w"][i] > 0), 3), round(pct(L0, lambda r: r["w"][i] > 0), 3), len(U), 0])
    return dict(when=[label(qs[i], qs[i + 1], now, cfg["site"]["timezone"]) for i in range(5)], tr=tr, head=head, lead=cards, table=table, wi=WI,
                fresh=fresh(M, late, share, wv, log), share=share, elo=strong)


def fresh(M, late, share, wv, log):
    """Climb from real lineups one weapon at a time to strong ones that nobody in the sample has played."""
    D, W, rg, out = M.D, M.D.W, np.random.default_rng(1), []
    n = len(W)
    role = [w.split(":")[0] for w in W]
    golem = [i for i in range(n) if W[i].endswith(":golem")]
    pool = {s: [r for r in late if r["st"] == s][-600:] for s in "cb"}
    X = {s: np.array([M.x(s, (r["w"], r["f"], 80.)) for r in pool[s]]) - M.mu[s] for s in "cb" if pool[s]}
    if len(X) < 2:
        return []
    opp, ic = {(s, o): X[o] @ wv[(o, s)].T for s in "cb" for o in "cb"}, M.M["cb"][:, 0]

    def P(s, V):
        V, r = V - M.mu[s], {}
        for o in "cb":
            z = V @ wv[(s, o)].T
            r[o] = sig(z[None] + (0 if s == o else ic if s == "c" else -ic) - opp[(s, o)]).mean(0)
        return r["c"], r["b"], share * r["c"] + (1 - share) * r["b"]

    def vec(s, cn):
        w = np.zeros(n)
        for i, v in cn.items():
            w[i] = v
        f = tuple(int(sum(v for i, v in cn.items() if role[i] == q)) for q in ROLES)
        return M.x(s, (w, f, 80.)), w, f
    for s in "cb":
        cap = {i: v if role[i] == "heal" else min(v, 3) for i, v in M.cap[s].items()}
        seen = np.unique(np.array([r["t"][q][0] for r in D.rows for q in (0, 1) if r["st"][q] == s]), axis=0)
        FS, best = set(M.F[s]), {}
        for j in rg.choice(len(pool[s]), min(60, len(pool[s])), replace=False):
            w0 = pool[s][j]["w"]
            cn = {int(i): int(w0[i]) for i in np.nonzero(w0)[0]}
            if any(i not in cap or v > cap[i] for i, v in cn.items()) or w0[golem].sum() > 2:
                continue
            c = P(s, vec(s, cn)[0])[2][1:]
            q = c.mean() - c.std()
            for _ in range(20):
                b = None
                for a in list(cn):
                    for k in M.K[s]:
                        if k == a or cn.get(k, 0) >= cap[k] or (role[a] == "caller") != (role[k] == "caller"):
                            continue
                        c2 = dict(cn)
                        c2[a] -= 1
                        c2[k] = c2.get(k, 0) + 1
                        if not c2[a]:
                            del c2[a]
                        v, w, f = vec(s, c2)
                        if f not in FS or w[golem].sum() > 2:
                            continue
                        p = P(s, v)[2][1:]
                        z = p.mean() - p.std()
                        if b is None or z > b[0]:
                            b = (z, c2)
                if b is None or b[0] < q + .0005:
                    break
                q, cn = b
                v, w, f = vec(s, cn)
                p, ov = P(s, v), int(np.minimum(seen, w).sum(1).max())
                if ov <= 17:
                    best[tuple(w)] = dict(q=q, st={"c": "clap", "b": "brawl"}[s], comp={W[i]: cn[i] for i in cn}, ov=ov, f="-".join(map(str, f)),
                                          c=round(float(p[0][0]), 3), b=round(float(p[1][0]), 3), p=round(float(p[2][0]), 3),
                                          lo=round(float(np.quantile(p[2][1:], .1)), 3), hi=round(float(np.quantile(p[2][1:], .9)), 3))
        ch = []
        for w, v in sorted(best.items(), key=lambda z: -z[1]["q"]):
            if all(np.minimum(w, c[0]).sum() <= 16 for c in ch):
                ch.append((w, v))
            if len(ch) == 2:
                break
        out += [v for _, v in ch]
    out.sort(key=lambda v: -v["q"])
    out = [v for v in out if v["p"] > .5][:3]
    for v in out:
        v.pop("q")
    log("new comps:", [(v["st"], v["f"], v["p"]) for v in out])
    return out
