"""Load the battles the project started with, so the site works from the first minute."""
import gzip, json
from .store import Store


def load(src, db):
    d = json.loads(gzip.open(src).read())
    st = Store(db)
    for i, (at, w, sides, cards) in enumerate(d["B"]):
        if any(len(s) != 80 for s in cards):
            continue
        cs = [[[d["W"][s[k]], d["C"][s[k + 1]], s[k + 2]] + [None] * 6 for k in range(0, 80, 4)] for s in cards]
        st.add(dict(id=f"seed-{i}", at=at, winner=w, sides=[(d["P"][p], s, e, None) for p, s, e in sides], cards=cs))
    n = st.count()
    st.close()
    print("seeded", n, "battles")
