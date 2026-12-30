"""Read a small sample of new public ranked battles from the battleboard.

The game plays far more battles than Muster needs, so this never tries to copy them all. Each run takes the
latest battles of the players Muster follows and of the fifty strongest. About once an hour it adds a random sample
of the rest. There is a fixed budget, one request at a time, and it only ever sends GET requests."""
import http.client, json, pathlib, random, re, time, unicodedata, urllib.error, urllib.parse, urllib.request
from .store import Store
from .top import HOURS, strongest


class Stop(Exception):
    """The server asked us to stop, or cannot be read. End the run and keep what we have."""


MAX_BYTES = 2_000_000
ROLES = {"caller", "tank", "heal", "support", "dps"}


class SameHost(urllib.request.HTTPRedirectHandler):
    """Never follow the battleboard to another site."""
    def redirect_request(self, req, fp, code, msg, headers, new):
        a, b = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(new)
        if (a.scheme, a.netloc) != (b.scheme, b.netloc):
            raise Stop("the battleboard redirected to another site")
        return super().redirect_request(req, fp, code, msg, headers, new)


def text(v, most=40):
    """A name exactly as shown, or ValueError if it is not a short, printable one."""
    if not isinstance(v, str) or not 0 < len(v) <= most or any(unicodedata.category(c) in ("Cc", "Cs", "Co", "Zl", "Zp") for c in v) or re.search("[\u202a-\u202e\u2066-\u2069]", v):
        raise ValueError("unusable name")
    return v


def number(v, low, high):
    v = round(float(v))
    if not low <= v <= high:
        raise ValueError("number out of range")
    return v


class Api:
    def __init__(self, base, contact="", pause=1.0, sleep=time.sleep):
        self.base, self.pause, self.sleep, self.last, self.n = base.rstrip("/"), pause, sleep, 0.0, 0
        u = urllib.parse.urlsplit(base)
        if u.scheme != "https" and u.hostname != "127.0.0.1":
            raise ValueError("the battleboard address must use https")
        self.open = urllib.request.build_opener(SameHost).open
        self.agent = "Muster fan tool" + (f" ({contact})" if contact else "")

    def get(self, path):
        for attempt in range(3):
            wait = self.last + self.pause - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self.last = time.monotonic()
            self.n += 1
            try:
                req = urllib.request.Request(self.base + path, headers={"User-Agent": self.agent, "Accept": "application/json"})
                with self.open(req, timeout=20) as r:
                    raw = r.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("answer too large")
                    return json.loads(raw)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code in (401, 403):
                    raise Stop(f"the battleboard refused the request ({e.code})")
                if e.code == 429:
                    raise Stop("the battleboard asked us to slow down (429)")
                err = f"HTTP {e.code}"
            except (OSError, http.client.HTTPException, ValueError) as e:  # refused, cut off half way, too slow or not JSON
                err = str(e)
            self.sleep(5 * (attempt + 1))
        raise Stop(f"no usable answer after three tries: {err}")

    def battles(self, player="", page=0):
        q = urllib.parse.urlencode(dict(player=player, range="30d", mode="ranked", comp="", page=page))
        return self.get("?" + q) or {}

    def battle(self, bid):
        return self.get("/" + urllib.parse.quote(bid, safe=""))

    def ladder(self):
        return [p["name"] for p in (self.get("/ladder?range=7d") or {}).get("players", [])]


def parse(m, now=None):
    """Turn a battle of the battleboard into a stored one. None if it is not a normal 20 v 20 between two people,
    or if anything in it is not what it should be."""
    try:
        pl = sorted(m["players"], key=lambda p: p["side"])
        if [p["side"] for p in pl] != [0, 1] or any(p.get("bot") for p in pl) or m.get("mode") != "ranked":
            return None
        cards, special = [[], []], []
        kinds = {"guildmaster": "G", "fillall": "F"}
        for c in m["cards"]:
            if c["role"] not in ROLES or not re.fullmatch(r"[a-z0-9_]{1,40}", c["weapon"]) or c["side"] not in (0, 1):
                return None
            kind = kinds.get(str(c.get("id", "")).rsplit("-", 1)[-1])
            if kind:
                special.append((text(pl[c["side"]]["name"]), text(c["name"]), kind))
            cards[c["side"]].append([f"{c['role']}:{c['weapon']}", text(c["name"]), number(c["rating"], 1, 150)] +
                                    [number(c.get(k) or 0, 0, 10 ** 8) for k in ("damage", "healing", "shielding", "reduced", "kills", "deaths")])
        if any(len(s) != 20 or sum(c[0].startswith("caller:") for c in s) != 1 for s in cards):
            return None
        style = {"clap": "c", "brawl": "b"}
        sides = [(text(p["name"]), style[p["style"]], number(m["elo"][i][0], 0, 10000), number(m["elo"][i][1], -1000, 1000)) for i, p in enumerate(pl)]
        if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", m["match"]) or m["match"].startswith("seed-"):
            return None
        at, w = number(m["playedAt"] / 1000, 1.7e9, (now or time.time()) + 3600), m.get("winner")
        return dict(id=m["match"], at=at, winner=w if w in (0, 1) else -1, sides=sides, cards=cards, special=special)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError, OverflowError):
        return None


def join(cfg, path, folder, log=print):
    """Add the battles players shared: files with their own battles, written by the addon. Each battle goes through the same
    checks as one read from the battleboard, and a file that is not right never stops the rest."""
    st, new, bad = Store(path), 0, 0
    old = time.time() - cfg["collect"]["keep_days"] * 86400
    for f in sorted(pathlib.Path(folder).glob("*.json")):
        try:
            if f.is_symlink() or f.stat().st_size > MAX_BYTES:
                raise ValueError("not a usable file")
            L = json.loads(f.read_bytes())["battles"]
            if not isinstance(L, list):
                raise ValueError("no list of battles")
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            bad += 1
            continue
        for m in L[:2000]:
            b = parse(m) if isinstance(m, dict) else None
            if not b:
                bad += 1
            elif b["at"] > old and not st.has(b["id"]):
                st.add(b)
                new += 1
    st.prune(cfg["collect"]["keep_days"])
    n = st.count()
    st.close()
    log(f"{new} shared battles added, {bad} not usable, {n} stored")
    return dict(new=new, bad=bad, stored=n)


def collect(cfg, path, rng=None, sleep=time.sleep, log=print):
    c, rng = cfg["collect"], rng or random.Random()
    api, st = Api(cfg["api"], cfg.get("contact", ""), c["seconds_between_requests"], sleep), Store(path)
    todo, got, bad, stopped = [], 0, 0, None

    def queue(page, todo=todo):
        for b in page.get("battles", []):
            if not any(p.get("bot") for p in b.get("players", [])) and b["match"] not in seen and not st.has(b["match"]):
                seen.add(b["match"])
                todo.append(b["match"])
                when[b["match"]] = b.get("playedAt") or 0
    seen, when, full = set(), {}, time.time() - st.note("sample") > 50 * 60
    try:
        for name in cfg["players"]:
            queue(api.battles(name))
        # the strongest fifty: the ten the battleboard lists and whoever else has the most ELO in the stored battles
        best, rest = [], []
        for name in list(dict.fromkeys(api.ladder() + strongest(st.latest(time.time() - HOURS * 3600), c["top_players"])))[:c["top_players"] + 10]:
            queue(api.battles(name), best)
        best.sort(key=lambda b: -when[b])
        budget = c["top_battles_per_run"]
        if full:
            budget = c["battles_per_run"]
            first = api.battles()
            # the part of the list that covers the last hour or so
            per, total = first.get("per") or 20, first.get("total") or 0
            t = [b["playedAt"] for b in first.get("battles", [])]
            hour = min(max(1, total // per), int(3.6e6 / max(1, (t[0] - t[-1]) if len(t) > 1 else 3.6e6)) + 1)
            queue(first, rest)
            for pg in rng.sample(range(1, hour + 1), min(hour, c["random_pages_per_run"])):
                queue(api.battles(page=pg), rest)
            rng.shuffle(rest)
            best = best[:max(c["top_battles_per_run"], budget - len(todo) - len(rest))]
        todo += best + rest
        for bid in todo[:budget]:
            b = parse(api.battle(bid) or {})
            if b:
                st.add(b)
                got += 1
            else:
                st.skip(bid)
                bad += 1
            if (got + bad) % 25 == 0:
                st.db.commit()
        if full:
            st.note("sample", time.time())
    except Stop as e:
        stopped = str(e)
    old = st.prune(c["keep_days"])
    n = st.count()
    st.close(vacuum=old > 500)
    log(f"{got} new battles, {bad} skipped, {old} expired, {n} stored, {api.n} requests" + (f". Stopped early: {stopped}" if stopped else ""))
    return dict(new=got, skipped=bad, stored=n, requests=api.n, stopped=stopped)
