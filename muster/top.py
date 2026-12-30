"""The fifty strongest players and what they field, battle by battle, for the Scout screen.

The battleboard only lists the first ten, so the rest come from the battles already stored: whoever finished their
last battle with the most ELO. The page works out the changes itself, because it can also hold fresher battles than these."""
import collections

HOURS = 36


def strongest(latest, n):
    """latest: name -> (ELO after the last battle, when)"""
    return [p for p, _ in sorted(latest.items(), key=lambda z: (-z[1][0], z[0]))[:n]]


def top(battles, patch=0, n=50):
    last, seen = max(b["at"] for b in battles), {}
    B = [b for b in battles if b["at"] >= max(patch, last - HOURS * 3600)]
    for b in sorted(B, key=lambda b: b["at"]):
        for p, _, e, d in b["sides"]:
            seen[p] = (e + (d or 0), b["at"])
    P = strongest(seen, n)
    I, W, C, rows = {p: i for i, p in enumerate(P)}, {}, {}, []
    for b in B:
        for s in (0, 1):
            p, st, e, d = b["sides"][s]
            if p not in I:
                continue
            c = collections.Counter(k[0] for k in b["cards"][s])
            key = tuple(z for k, v in sorted(c.items()) for z in (W.setdefault(k, len(W)), v))
            rows.append([I[p], b["at"], e, d or 0, st, C.setdefault(key, len(C)), b["sides"][1 - s][1], .5 if b["winner"] < 0 else int(b["winner"] == s)])
    rows.sort(key=lambda r: -r[1])
    return dict(at=last, p=P, w=list(W), c=[list(k) for k in C], b=rows[:2500])
