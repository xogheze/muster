"""Load the battles the project started with, so the site works from the first minute."""
import gzip, json
from .store import Store


def load(src, db, tag=""):
    """tag: a name for a set that joins a database already in use. It is added once, without the battles already there."""
    st, mark = Store(db), f"loaded-{tag}"
    if tag and st.has(mark):
        return st.close()
    d = json.loads(gzip.open(src).read())
    there = {(a // 2, p, q) for a, p, q in st.db.execute("SELECT at, p0, p1 FROM battle")} if tag else ()
    for i, (at, w, sides, cards) in enumerate(d["B"]):
        if any(len(s) != 80 for s in cards):
            continue
        if tag and any((t // 2, *(d["P"][s[0]] for s in sides)) in there for t in (at - 1, at, at + 1)):
            continue
        cs = [[[d["W"][s[k]], d["C"][s[k + 1]], s[k + 2]] + [None] * 6 for k in range(0, 80, 4)] for s in cards]
        st.add(dict(id=f"seed-{tag}{i}", at=at, winner=w, sides=[(d["P"][p], s, e, None) for p, s, e in sides], cards=cs))
    if tag:  # far enough ahead that the clean-up of old rows never forgets it
        st.db.execute("INSERT OR IGNORE INTO skipped VALUES(?,?)", (mark, 4102444800))
    n = st.count()
    st.close()
    print("seeded", n, "battles")
