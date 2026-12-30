"""Battle storage: one SQLite file, one row per ranked battle."""
import json, sqlite3, time, zlib

SCHEMA = """
CREATE TABLE IF NOT EXISTS battle(
  id TEXT PRIMARY KEY, at INTEGER NOT NULL, winner INTEGER NOT NULL,
  p0 TEXT NOT NULL, s0 TEXT NOT NULL, e0 INTEGER NOT NULL, d0 INTEGER,
  p1 TEXT NOT NULL, s1 TEXT NOT NULL, e1 INTEGER NOT NULL, d1 INTEGER,
  cards BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS battle_at ON battle(at);
CREATE INDEX IF NOT EXISTS battle_p0 ON battle(p0);
CREATE INDEX IF NOT EXISTS battle_p1 ON battle(p1);
CREATE TABLE IF NOT EXISTS note(k TEXT PRIMARY KEY, v INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS special(player TEXT NOT NULL, card TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(player, card));
CREATE TABLE IF NOT EXISTS skipped(id TEXT PRIMARY KEY, at INTEGER NOT NULL);
"""


def pack(cards):
    return zlib.compress(json.dumps(cards, separators=(",", ":"), ensure_ascii=False).encode(), 6)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def has(self, bid):
        q = "SELECT 1 FROM battle WHERE id=? UNION SELECT 1 FROM skipped WHERE id=?"
        return self.db.execute(q, (bid, bid)).fetchone() is not None

    def add(self, b):
        """b: id, at (seconds), winner (0, 1 or -1 for a draw), sides [(name, 'c'|'b', elo before, delta)] * 2,
        cards [[role:weapon, card, rating, damage, healing, shielding, reduced, kills, deaths] * 20] * 2.
        The last six are None when unknown.
        special, when given: (player, card, 'G' Guild Master or 'F' Fill All). The game allows one of each in a team."""
        (n0, s0, e0, d0), (n1, s1, e1, d1) = b["sides"]
        self.db.executemany("INSERT OR REPLACE INTO special VALUES(?,?,?)", b.get("special", []))
        if not b["id"].startswith("seed-"):  # the starting battles have no public id, so match them by time and players
            self.db.execute("DELETE FROM battle WHERE id LIKE 'seed-%' AND at BETWEEN ? AND ? AND p0=? AND p1=?", (b["at"] - 1, b["at"] + 1, n0, n1))
        self.db.execute("INSERT OR IGNORE INTO battle VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (b["id"], b["at"], b["winner"], n0, s0, e0, d0, n1, s1, e1, d1, pack(b["cards"])))

    def note(self, k, v=None):
        """A number to remember between runs, such as when something was last done."""
        if v is not None:
            self.db.execute("INSERT OR REPLACE INTO note VALUES(?,?)", (k, int(v)))
        r = self.db.execute("SELECT v FROM note WHERE k=?", (k,)).fetchone()
        return r[0] if r else 0

    def specials(self):
        """player -> {card: kind}"""
        out = {}
        for p, c, k in self.db.execute("SELECT player, card, kind FROM special"):
            out.setdefault(p, {})[c] = k
        return out

    def latest(self, since):
        """name -> (ELO after the last battle, when) for everyone seen since then"""
        out = {}
        for at, p0, e0, d0, p1, e1, d1 in self.db.execute("SELECT at, p0, e0, d0, p1, e1, d1 FROM battle WHERE at>=? ORDER BY at", (int(since),)):
            out[p0], out[p1] = (e0 + (d0 or 0), at), (e1 + (d1 or 0), at)
        return out

    def skip(self, bid):
        self.db.execute("INSERT OR IGNORE INTO skipped VALUES(?,?)", (bid, int(time.time())))

    def battles(self, limit=None):
        """Oldest first. With a limit, the newest ones."""
        q = "SELECT * FROM battle ORDER BY at DESC, id" + (f" LIMIT {int(limit)}" if limit else "")
        rows = self.db.execute(q).fetchall()
        for r in reversed(rows):
            yield dict(id=r[0], at=r[1], winner=r[2], sides=[(r[3], r[4], r[5], r[6]), (r[7], r[8], r[9], r[10])],
                       cards=json.loads(zlib.decompress(r[11])))

    def count(self):
        return self.db.execute("SELECT count(*) FROM battle").fetchone()[0]

    def prune(self, keep_days, now=None):
        cut = int((now or time.time()) - keep_days * 86400)
        n = self.db.execute("DELETE FROM battle WHERE at<?", (cut,)).rowcount
        self.db.execute("DELETE FROM skipped WHERE at<?", (cut,))
        return n

    def close(self, vacuum=False):
        self.db.commit()
        if vacuum:
            self.db.execute("VACUUM")
        self.db.close()
