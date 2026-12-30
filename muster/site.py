"""Build the website: copy web/, and write the data files its pages read."""
import collections, datetime as dt, json, pathlib, re, shutil, unicodedata
from zoneinfo import ZoneInfo
import numpy as np
from .model import sig, ROLES, LN

NAMES = {"golem": "Golem", "hoj": "HOJ", "mace_1h": "1H Mace", "aria": "Dawnsong", "ga": "GA", "sob": "SoB", "bms": "BMS", "ifb": "IFB"}
RL = {"caller": "c", "tank": "t", "heal": "h", "support": "s", "dps": "d"}
STY = {"c": "clap", "b": "brawl"}
js = lambda o: json.dumps(o, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/").replace("\u2028", " ").replace("\u2029", " ")


def card_name(n):
    """Card names as the page keeps them: capitals, no separators, 24 characters."""
    return re.sub(r"[|;\n]", "", n).upper()[:24]


def slug(name):
    """A safe file name for any player name. Two names can never share one."""
    a = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")[:30]
    h = 0
    for ch in name.encode():
        h = (h * 31 + ch) % 0xFFFFFF
    return f"{a or 'p'}-{h:06x}"


def pretty(w, known):
    return known.get(w) or NAMES.get(w) or w.replace("_", " ").title()


def combo(ws):
    return "+".join((str(v) if v > 1 else "") + w for w, v in sorted(collections.Counter(ws).items()))


def tables(battles, limit=40):
    """Results of every formation and every weapon combo, per style: wins and losses against clap and brawl, and players."""
    T = {s: {k: {} for k in ["formation", "caller"] + ROLES} for s in "cb"}
    for b in battles:
        if b["winner"] < 0:
            continue
        for s in (0, 1):
            name, st = b["sides"][s][:2]
            o, won, ro = b["sides"][1 - s][1], b["winner"] == s, collections.defaultdict(list)
            for c in b["cards"][s]:
                r, w = c[0].split(":")
                ro[r].append(w)
            for k, key in [("formation", "-".join(str(len(ro[r])) for r in ROLES))] + [(r, combo(ro[r])) for r in ["caller"] + ROLES]:
                if key:
                    e = T[st][k].setdefault(key, [0, 0, 0, 0, set()])
                    e[(0 if o == "c" else 2) + (not won)] += 1
                    e[4].add(name)
    return {STY[s]: {k: ";".join(f"{n}|{','.join(map(str, v[:4]))},{len(v[4])}" for n, v in sorted(t.items(), key=lambda z: -sum(z[1][:4]))[:limit]) for k, t in T[s].items()} for s in "cb"}


def per_card(battles, keep):
    """Damage per DPS weapon, and what each card does with each weapon. Needs battles stored with full card stats."""
    O, C = {s: collections.defaultdict(lambda: [0, 0, 0, 0]) for s in "cb"}, {}
    for b in battles:
        for s in (0, 1):
            name, st = b["sides"][s][:2]
            for rw, card, rating, dmg, heal, shield, red, kills, deaths in b["cards"][s]:
                if dmg is None:
                    break
                r, w = rw.split(":")
                if r == "dps":
                    o = O[st][w]
                    for i, v in enumerate((1, dmg, kills, deaths)):
                        o[i] += v
                c = C.setdefault((card_name(card), st + RL[r], w), [0, 0, set(), 0, 0, 0, 0])
                c[0], c[1] = max(c[0], rating), c[1] + 1
                c[2].add(name)
                c[3] += {"caller": dmg, "dps": dmg, "heal": heal, "support": shield, "tank": red + shield}[r]
                c[4] += kills
                c[5] += b["winner"] == s
                c[6] += b["winner"] == 1 - s
    out = {STY[s]: ";".join(f"{w}|{o[1] / o[0] / 1000:.1f}|{o[2] / o[0]:.2f}|{100 * o[3] / o[0]:.0f}" for w, o in sorted(O[s].items(), key=lambda z: -z[1][1] / z[1][0]) if o[0] >= 60) for s in "cb"}
    rows = [f"{n}|{sr}|{w}|{c[0]}|{c[1]}|{len(c[2])}|{c[3] / c[1] / 1000:.1f}|{c[4] / c[1]:.1f}|{c[5]}-{c[6]}" for (n, sr, w), c in sorted(C.items(), key=lambda z: -z[1][1]) if c[1] >= 20 and c[5] + c[6]]
    return out, rows[:keep], sum(c[1] for c in C.values()) // 40


def history(name, B, weapon_role, fixed, special=None):
    """Everything the page needs about one player, from that player's battles (oldest first)."""
    cards, L, elo, recs, own = {}, {}, [], {k: [0, 0, 0] for k in ("cc", "cb", "bc", "bb")}, []
    for b in B:
        s = 0 if b["sides"][0][0] == name else 1
        st, e, d = b["sides"][s][1:]
        o, oe = b["sides"][1 - s][1:3]
        res = 2 if b["winner"] < 0 else int(b["winner"] != s)  # 0 won, 1 lost, 2 draw
        elo.append(e)
        last = e + (d or 0)
        recs[st + o][res] += 1
        own.append(res)
        ent = []
        for c in b["cards"][s]:
            r, w = c[0].split(":")
            k = (card_name(c[1]), st, r == "caller")
            cards.setdefault(k, {})[w] = c[2]
            ent.append((k, r, w))
        x = L.setdefault((st, tuple(sorted(map(str, ent)))), dict(st=st, e=ent, c=[0, 0, 0], b=[0, 0, 0], s={"c": 0., "b": 0.}, at=0, n=0))
        x[o][res] += 1
        x["s"][o] += (1, 0, .5)[res] - float(sig(.25 * (e - oe) * LN))
        x["at"], x["n"] = b["at"], x["n"] + 1
    ck, elo = list(cards), elo + [last]
    order = sorted(L.values(), key=lambda x: -x["at"])
    keep = {id(x) for x in sorted(L.values(), key=lambda x: -x["n"])[:20]} | {id(x) for x in order[:10]}
    hist = dict(elo=last, cards=[[c[0], c[1], int(c[2]), cards[c]] for c in ck],
                L=[[x["st"], [[ck.index(c), r[0], w] for c, r, w in x["e"]], x["c"], x["b"], [round(x["s"]["c"], 2), round(x["s"]["b"], 2)], x["at"]] for x in order if id(x) in keep])
    wld = lambda v: "-".join(map(str, v))
    cur, ten = order[0], own[-10:]
    pts = [elo[i] for i in sorted(set(np.linspace(0, len(elo) - 1, min(60, len(elo))).round().astype(int).tolist()))]
    new = B[-1]["cards"][0 if B[-1]["sides"][0][0] == name else 1]
    note = f"Used in {cur['n']} of the battles Muster has seen." if cur["n"] > 1 else "First time Muster has seen this exact team."
    if len(own) < 30:
        note += " Few battles so far, so read little into the record."
    squad = dict(style=STY[cur["st"]], n=len(own), now=last, peak=max(elo), **{k: wld(v) for k, v in recs.items()}, cur=wld([cur["c"][i] + cur["b"][i] for i in range(3)]),
                 l10=wld([ten.count(i) for i in range(3)]), pts=pts if len(pts) > 1 else pts * 2,
                 cards=";".join(f"{RL[c[0].split(':')[0]]} {card_name(c[1])}|{c[0].split(':')[1]}|{c[2]}" for c in new), note=note)
    return dict(name=name, squad=squad, hist=hist, cards=roster(cards, weapon_role, fixed, special))


def roster(cards, weapon_role, fixed, special=None):
    """Card lines for the simulator. A card plays its own weapons at full rating; any other weapon shows its aptitude for that role."""
    out = {}
    for l in fixed:
        p = l.split("|")
        if len(p) >= 6:
            p[0] = card_name(p[0])
            out[(p[0], p[1], p[2] == "C")] = (p + [""])[:7]
    for (n, st, call), ws in cards.items():
        r = max(ws.values())
        own = [w for w, v in ws.items() if v == r][:2]
        apt = ["", "", "", ""]
        for w, v in ws.items():
            q = weapon_role[st].get(w)
            if not call and v < r and q in ROLES:
                apt[["tank", "support", "dps", "heal"].index(q)] = str(max(5, min(100, round((v / r - .68) / .32 * 100))))
        old = out.get((n, st, call))
        if old:
            old[5] = str(max(int(old[5]), r))
            if not old[6] and any(apt):
                old[6] = "/".join(apt)
        else:
            out[(n, st, call)] = [n, st, "C" if call else "", own[0], own[1] if len(own) > 1 else "", str(r), "/".join(apt) if any(apt) else ""]
    kind = {card_name(c): k for c, k in (special or {}).items()}
    for (n, _, call), v in out.items():
        if not call and n in kind:
            v[2] = kind[n]
    return "\n".join("|".join(v) for v in out.values())


def shapes(D):
    """Real results of clap teams by number of heals, 1H Arcanes and caller, and a few warnings the lab shows."""
    z = lambda: [0, 0, 0, 0]
    H, A, C, w0, d6 = collections.defaultdict(z), collections.defaultdict(z), collections.defaultdict(z), z(), z()
    ix = {w: i for i, w in enumerate(D.W)}
    has = lambda t, w: int(t[0][ix[w]]) if w in ix else 0
    for r in D.dec:
        for s in (0, 1):
            if r["st"][s] != "c":
                continue
            t, i = r["t"][s], (0 if r["st"][1 - s] == "c" else 2) + (r["w"] != s)
            H[t[1][1]][i] += 1
            A[has(t, "tank:arcane_1h")][i] += 1
            for w in ("golem", "hoj"):
                C[w][i] += has(t, "caller:" + w)
            w0[i] += not has(t, "dps:witchwork")
            d6[i] += t[1][3] <= 6
    ok = lambda T: {k: v for k, v in T.items() if sum(v) >= 40}
    return dict(hr={"c": ok(H)}, ar=ok(A), cr=ok(C), nowitch=[w0[0] + w0[2], w0[1] + w0[3]], six=[d6[0] + d6[2], d6[1] + d6[3]])


def links(engine_data):
    """Who gets along with whom, from the game's own data: the links that raise or lower a team's ambience."""
    norm = lambda n: re.sub(r"[^a-z0-9]", "", str(n).lower())
    tags = json.loads(json.loads(engine_data)["tags.json"])["tags"]
    keep = {(t["kind"], t["name"]): sorted({norm(p) for p in t["players"]}) for t in tags}
    out = []
    for t in tags:
        g, c, who = t["gate"], t["proc"], lambda o: keep.get((o.get("tagKind"), o.get("tag")), [])
        if g["type"] not in ("count", "players", "players-and-tag", "count-and-players", "count-and-tag") or c["type"] not in ("once", "per-carrier", "per-tag", "flip") or not float(t["impact"]):
            continue
        out.append(dict(up=t["kind"] == "buff", i=abs(float(t["impact"])), p=keep[(t["kind"], t["name"])], min=int(g.get("min") or 0), keys=[norm(k) for k in g.get("keys", [])], any=g.get("mode") == "any",
                        tag=who(g) if g["type"].endswith("-and-tag") else None, c=c["type"], max=int(c.get("max") or 5), ct=who(c) if c["type"] == "per-tag" else None))
    return f"const LINKS={js(out)};\n"


def write(cfg, root, out, battles, D, engine, checks, sc, live, trained, now, seed_cards, log=print, specials=None):
    root, out = pathlib.Path(root), pathlib.Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(root / "web", out)
    (out / "p").mkdir()
    tz = ZoneInfo(cfg["site"]["timezone"])
    known = json.loads((root / "seed" / "names.json").read_text())
    weapon_role = {s: {} for s in "cb"}
    for s in "cb":
        n = collections.Counter(c[0] for b in battles for q in (0, 1) if b["sides"][q][1] == s for c in b["cards"][q])
        for k, _ in n.most_common():
            r, w = k.split(":")
            if r != "caller":
                weapon_role[s].setdefault(w, r)
    outs, cards, full = per_card(battles, 700)
    if full < 500:  # until enough battles carry card stats, keep the tables the project started with
        outs, cards = seed_cards["out"], seed_cards["cards"].strip().split("\n")
    by = collections.defaultdict(list)
    for b in battles:
        for q in (0, 1):
            by[b["sides"][q][0]].append(b)
    mine = [p for p in cfg["players"] if p in by]
    rest = sorted((p for p in by if p not in mine and not p.startswith("Rival ") and len(by[p]) >= cfg["site"]["min_battles_for_player_page"]), key=lambda p: -len(by[p]))[:cfg["site"]["max_player_pages"]]
    index = []
    for p in mine + rest:
        f = root / "seed" / "collections" / (slug(p) + ".txt")
        h = history(p, by[p], weapon_role, f.read_text().strip().split("\n") if f.exists() else [], (specials or {}).get(p))
        index.append([p, slug(p)])
        (out / "p" / (slug(p) + ".json")).write_text(js(h))
    last = dt.datetime.fromtimestamp(max(b["at"] for b in battles), tz)
    counter = cfg["site"].get("counter") or ""
    if counter and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,48}[a-z0-9]", counter):
        raise ValueError("site.counter must be the GoatCounter code alone, such as my-site")
    LIVE = dict(counter=counter, battles=len(battles), decided=len(D.dec), players=len(by), to=f"{last.day} {last:%b %Y}, {last:%H:%M}", check=checks, live=live, trained=trained,
                index=index, bands=len(engine["bands"]), nd=engine["nd"], pool=max(sum(len(p[s].split(";")) for s in "cb") for p in engine["pool"]), **shapes(D))
    ws = {k.split(":")[1] for s in "cb" for k in engine["k"][s]} | {w for s in "cb" for w in weapon_role[s]}
    data = dict(names={**known, **{w: pretty(w, known) for w in ws}}, ft={STY[s]: engine["k"][s] for s in "cb"}, tab=tables(battles), out=outs, cards="\n".join(cards), squad={})
    (out / "data.js").write_text(f"const DATA={js(data)};\nconst LIVE={js(LIVE)};\nconst SCOUT={js(sc)};\nconst STARTERS={{}};\nconst HIST={{}};\n")
    (out / "engine-data.js").write_text(f"const ENG={js(engine)};\n")
    # Complete teams met in real battles, without the names of the players or of their cards.
    (out / "links.js").write_text(links((root / "web" / "battle-data.json").read_bytes()))
    from .now import now as current
    (out / "now.json").write_text(js(current(battles, cfg["train"].get("patch", 0))))
    from .top import top
    (out / "top.json").write_text(js(top(battles, cfg["train"].get("patch", 0), cfg["collect"].get("top_players", 50))))
    battle = {"brawl_edge": 1.1, **cfg.get("battle", {})}
    (out / "rivals.json").write_text(js({**json.loads((root / "web" / "rivals.json").read_text()), "brawlEdge": battle["brawl_edge"]}))
    v = str(int(now))
    page = (out / "index.html").read_text()
    if counter:  # the browser may ask this one address for an invisible image, and still runs no code but ours
        rule = "img-src 'self' data:"
        if page.count(rule) != 1:
            raise ValueError("the image rule of the page has changed")
        page = page.replace(rule, f"{rule} https://{counter}.goatcounter.com/count")
    (out / "index.html").write_text(re.sub(r'(src="[a-z-]+\.js)"', rf'\1?v={v}"', page))
    (out / ".nojekyll").write_text("")
    log(f"site: {len(battles)} battles, {len(index)} players, data {(out / 'data.js').stat().st_size // 1024} KB")
