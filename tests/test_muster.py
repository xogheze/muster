import copy, gzip, http.server, json, pathlib, random, sys, tempfile, threading, unittest, urllib.parse
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from muster import model, site
from muster.__main__ import build
from muster.collect import collect, join, parse
from muster.store import Store

RAW = json.loads(gzip.open(ROOT / "seed" / "battles.json.gz").read())
CFG = json.loads((ROOT / "config.json").read_text())


def public(i, b):
    """A stored battle in the shape the battleboard uses."""
    at, w, sides, cards = b
    pl = [dict(name=RAW["P"][p], side=s, style={"c": "clap", "b": "brawl"}[st], bot=False) for s, (p, st, e) in enumerate(sides)]
    cs = []
    for s in (0, 1):
        for k in range(0, 80, 4):
            r, wpn = RAW["W"][cards[s][k]].split(":")
            cs.append(dict(side=s, role=r, weapon=wpn, name=RAW["C"][cards[s][k + 1]], rating=cards[s][k + 2], damage=5000.4, healing=10, shielding=20, reduced=30, kills=1, deaths=0))
    return dict(match=f"m{i}", playedAt=at * 1000 + 123, mode="ranked", winner=None if w < 0 else w, players=pl, cards=cs, elo=[[s[2], 20] for s in sides])


ROLES = {"caller", "tank", "heal", "support", "dps"}


class Board(http.server.BaseHTTPRequestHandler):
    battles, fail, hits = [], None, []

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        Board.hits.append((self.command, self.path, self.headers["User-Agent"]))
        q, tail = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}, u.path.rsplit("/", 1)[1]
        code, body = 200, None
        if Board.fail and len(Board.hits) > Board.fail[1]:
            code, body = Board.fail[0], {}
        elif tail == "ladder":
            body = dict(players=[dict(name=n) for n in sorted({p["name"] for b in Board.battles[-60:] for p in b["players"]})])
        elif tail == "killboards":
            L = [b for b in reversed(Board.battles) if not q["player"] or any(p["name"] == q["player"] for p in b["players"])]
            n = int(q["page"]) * 20
            body = dict(battles=[dict(match=b["match"], playedAt=b["playedAt"], players=b["players"]) for b in L[n:n + 20]], total=len(L), per=20)
        else:
            body = next((b for b in Board.battles if b["match"] == tail), None)
            code = 200 if body else 404
        d = json.dumps(body).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(d)


class Collecting(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Board)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        Board.fail, Board.hits, Board.battles = None, [], [public(i, b) for i, b in enumerate(RAW["B"][-600:])]
        self.dir = tempfile.TemporaryDirectory()
        self.db = self.dir.name + "/m.db"
        self.cfg = copy.deepcopy(CFG)
        self.cfg["api"] = f"http://127.0.0.1:{self.srv.server_port}/api/v1/killboards"
        self.cfg["collect"].update(seconds_between_requests=0, battles_per_run=60, top_battles_per_run=30, keep_days=10 ** 5)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.dir.cleanup()

    def run_it(self, seed=1):
        return collect(self.cfg, self.db, random.Random(seed), sleep=lambda s: None, log=lambda *a: None)

    def test_budget_and_no_repeats(self):
        a, b = self.run_it(1), self.run_it(2)
        self.assertEqual(a["new"], 60)
        self.assertLessEqual(b["new"], 30, "the second run in an hour only reads the strongest players")
        self.assertEqual(b["stored"], a["new"] + b["new"])
        self.assertLessEqual(a["requests"], 60 + 5 + 2 + 60 + 45)
        one = [h[1] for h in Board.hits if "/m" in h[1]]
        self.assertEqual(len(one), len(set(one)), "a battle was downloaded twice")
        self.assertTrue(all(h[0] == "GET" and h[2].startswith("Muster") for h in Board.hits))

    def test_stops_when_refused(self):
        for code in (429, 403):
            Board.hits, Board.fail = [], (code, 120)
            r = self.run_it(code)
            self.assertIn(str(code), r["stopped"])
            self.assertEqual(len(Board.hits), 121, "kept asking after being refused")
        self.assertGreater(r["stored"], 0, "battles read before the refusal were lost")

    def test_shared_battles_join_once(self):
        d = pathlib.Path(self.dir.name) / "shared"
        d.mkdir()
        go = lambda: join(self.cfg, self.db, d, log=lambda *a: None)
        self.assertEqual(go()["new"], 0)
        good = Board.battles[:5]
        (d / "a.json").write_text(json.dumps(dict(v=1, battles=good)))
        (d / "b.json").write_text(json.dumps(dict(v=1, battles=good[3:] + Board.battles[5:7] + [dict(good[0], match="z", cards=[]), 7, None])))
        for name, body in (("c.json", "{"), ("d.json", "[]"), ("e.json", '{"battles": 3}'), ("f.json", "[" * 100000)):
            (d / name).write_text(body)
        r = go()
        self.assertEqual((r["new"], r["stored"]), (7, 7))
        self.assertEqual(go()["new"], 0)
        self.assertEqual(Board.hits, [], "joining shared battles must not touch the battleboard")
        self.cfg["collect"]["keep_days"] = 1
        self.assertEqual((go()["new"], go()["stored"]), (0, 0), "battles past their time must not come back from old files")

    def test_battleboard_stays_closed(self):
        self.assertIs(CFG["collect"]["battleboard"], False)

    def test_odd_battles_are_skipped(self):
        ok = Board.battles[0]
        self.assertEqual(len(parse(ok)["cards"][0]), 20)
        for change in (dict(mode="casual"), dict(cards=ok["cards"][:39]), dict(cards=None), dict(elo=[]), dict(players=[dict(ok["players"][0], bot=True), ok["players"][1]])):
            self.assertIsNone(parse({**ok, **change}))
        self.assertIsNone(parse({}))

    def test_real_battle_replaces_its_seed_copy(self):
        from muster.seed import load
        load(ROOT / "seed" / "battles.json.gz", self.db)
        st = Store(self.db)
        n = st.count()
        st.close()
        self.assertEqual(self.run_it()["stored"], n)


class Building(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Day one on the first battles, day two with new ones, day three with nonsense results."""
        cls.dir = tempfile.TemporaryDirectory()
        d, cls.log = cls.dir.name, []
        cls.cfg = copy.deepcopy(CFG)
        cls.cfg["train"].update(model_versions=6, min_battles=1000)
        B = [parse(public(i, b)) for i, b in enumerate(RAW["B"]) if all(len(s) == 80 for s in b[3])]
        put = lambda L: [(st := Store(d + "/m.db")), [st.add(b) for b in L], st.close()]
        go = lambda: build(cls.cfg, d + "/m.db", d + "/state", d + "/dist", log=lambda *a: cls.log.append(" ".join(map(str, a))))
        state = lambda: json.loads(pathlib.Path(d + "/state/model.json").read_text())
        put(B[:3000])
        cls.why1, cls.one = go(), state()
        put(B[3000:])
        cls.why2, cls.two = go(), state()
        rng, t = random.Random(3), B[-1]["at"]
        put([dict(b, id=f"x{i}", at=t + 60 + i, winner=rng.randint(0, 1)) for i, b in enumerate(rng.choices(B, k=9000))])
        cls.why3, cls.three = go(), state()
        cls.dist = pathlib.Path(d + "/dist")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_new_battles_grade_the_old_model(self):
        self.assertIsNone(self.why1)
        self.assertIsNone(self.why2)
        self.assertEqual(self.one["live"]["n"], 0)
        self.assertGreater(self.two["live"]["n"], 900)
        self.assertGreater(self.two["live"]["hit"] / self.two["live"]["n"], .5)

    def test_a_worse_model_never_goes_live(self):
        self.assertIsNotNone(self.why3)
        self.assertEqual(self.three["engine"], self.two["engine"])
        self.assertTrue(any("KEEPING THE PREVIOUS MODEL" in l for l in self.log))

    def test_player_files(self):
        idx = json.loads((self.dist / "data.js").read_text().split("const LIVE=")[1].split(";\nconst SCOUT=")[0])["index"]
        self.assertEqual(len({s for _, s in idx}), len(idx))
        for n, s in idx:
            p = json.loads((self.dist / "p" / (s + ".json")).read_text())
            self.assertEqual((p["name"], len(p["squad"]["cards"].split(";"))), (n, 20))

    def test_card_names_agree_everywhere(self):
        for f in (self.dist / "p").glob("*.json"):
            p = json.loads(f.read_text())
            have = {l.split("|")[0] for l in p["cards"].split("\n")}
            self.assertTrue({c[0] for c in p["hist"]["cards"]} <= have, f.name)
            self.assertTrue(all(n == n.upper() and len(n) <= 24 for n in have), f.name)

    def test_counter_opens_one_address_only(self):
        page = (self.dist / "index.html").read_text()
        code = self.cfg["site"]["counter"]
        self.assertIn(f"img-src 'self' data: https://{code}.goatcounter.com/count; font-src 'self'; connect-src 'self';", page)
        self.assertIn("script-src 'self' 'wasm-unsafe-eval';", page)

    def test_numbers_match_the_battles(self):
        n = "Xogheze"
        st = Store(self.dir.name + "/m.db")
        L = [b for b in st.battles() if n in (b["sides"][0][0], b["sides"][1][0])]
        st.close()
        p = json.loads((self.dist / "p" / (site.slug(n) + ".json")).read_text())["squad"]
        self.assertEqual(p["n"], len(L))
        self.assertEqual(sum(int(x) for k in ("cc", "cb", "bc", "bb") for x in p[k].split("-")), len(L))


class Safety(unittest.TestCase):
    def test_special_cards_are_marked(self):
        b = public(0, RAW["B"][-1])
        mine = [c for c in b["cards"] if c["side"] == 0 and c["role"] != "caller"][:3]
        for c, kind in zip(mine, ("guildmaster", "fillall", "goat")):
            c["id"] = "someone-" + kind
        got = parse(b)
        self.assertEqual([k for _, _, k in got["special"]], ["G", "F"])
        st = Store(":memory:")
        st.add(got)
        me = b["players"][0]["name"]
        rows = [l.split("|") for l in site.history(me, list(st.battles()), {"c": {}, "b": {}}, [], st.specials()[me])["cards"].split("\n")]
        self.assertEqual({r[2]: r[0] for r in rows if r[2] in "GF" and r[2]}, {"G": site.card_name(mine[0]["name"]), "F": site.card_name(mine[1]["name"])})

    def test_bad_values_are_refused(self):
        ok = public(0, RAW["B"][0])
        self.assertIsNotNone(parse(ok))
        card = lambda **k: dict(cards=[dict(ok["cards"][0], **k)] + ok["cards"][1:])
        who = lambda n: dict(players=[dict(ok["players"][0], name=n), ok["players"][1]])
        for change in (card(weapon="<img src=x>"), card(weapon="../x"), card(role="admin"), card(rating=1e9), card(rating="nan"), card(damage=float("inf")), card(name="x" * 41), card(name=None),
                       card(side=-1), who(""), who("a\nb"), who("a\u202eb"), who(["x"]), dict(match="../../etc"), dict(match="seed-1"), dict(playedAt=9e15), dict(elo=[[1e12, 0], [1, 0]])):
            self.assertIsNone(parse({**ok, **change}), change)

    def test_every_starting_battle_is_accepted(self):
        full = [b for b in RAW["B"] if all(len(s) == 80 for s in b[3])]
        self.assertEqual(sum(parse(public(i, b)) is None for i, b in enumerate(full)), 0)

    def test_stays_on_the_battleboard(self):
        from muster.collect import Api, SameHost, Stop
        import urllib.request
        with self.assertRaises(ValueError):
            Api("http://bb.packtasmall.fr/api")
        with self.assertRaises(Stop):
            SameHost().redirect_request(urllib.request.Request("https://bb.packtasmall.fr/a"), None, 302, "", {}, "https://evil.example/a")

    def test_page_only_runs_its_own_code(self):
        page = (ROOT / "web" / "index.html").read_text()
        self.assertIn("script-src 'self' 'wasm-unsafe-eval';", page)
        self.assertNotRegex(page, r"<script(?![^>]*src=)")
        self.assertNotRegex(page, r"\son\w+=")
        self.assertNotRegex(page, r"(src|href)=\"(https?:)?//(?!bb\.packtasmall\.fr)")

    def test_rival_teams_are_complete_and_nameless(self):
        R = json.loads((ROOT / "web" / "rivals.json").read_text())
        for s in "cb":
            self.assertGreater(len(R[s]), 40)
            for ambience, cards in R[s]:
                self.assertTrue(0 <= ambience <= 100 and len(cards) == 20 and [c[0] for c in cards].count("caller") == 1)
                for role, weapon, own, w1, w2, rating, stats, fill, stars, gear in cards:
                    self.assertTrue(role in ROLES and own in ROLES | {"pierce"} and 40 <= rating <= 99 and len(stats) == len(fill) == 4)
                    for w in (weapon, w1, w2, *gear.values()):
                        self.assertRegex(w, r"^[a-zA-Z0-9_]*$")

    def test_links_between_cards(self):
        text = site.links((ROOT / "web" / "battle-data.json").read_bytes())
        L = json.loads(text[len("const LINKS="):-2])
        self.assertGreater(len(L), 60)
        self.assertTrue({True, False} == {t["up"] for t in L})
        for t in L:
            self.assertTrue(t["p"] and t["i"] > 0 and t["max"] >= 1 and t["c"] in ("once", "per-carrier", "per-tag", "flip"))
            for n in t["p"] + t["keys"]:
                self.assertRegex(n, r"^[a-z0-9]+$")

    def test_engine_only_calculates(self):
        from muster import engine
        good = (ROOT / "web" / "battle.wasm").read_bytes()
        engine.inspect(good)
        wants = good[:8] + b"\x02\x07\x01\x01a\x01b\x00\x00" + good[8:]
        for bad in (b"<html>", good[:5000], good[:8], wants):
            with self.assertRaises((ValueError, IndexError)):
                engine.inspect(bad)

    def test_engine_update(self):
        from muster import engine
        wasm, data = (ROOT / "web" / "battle.wasm").read_bytes(), (ROOT / "web" / "battle-data.json").read_bytes()
        site_files = {"/": b'<script src="/assets/index-AAAAAAAA.js">', "/assets/index-AAAAAAAA.js": b'import("./demo-BBBBBBBB.js")', "/assets/demo-BBBBBBBB.js": b'from"./client-CCCCCCCC.js"',
                      "/assets/client-CCCCCCCC.js": b'from"./data-DDDDDDDD.js";`/assets/pts_web-EEEEEEEE.wasm`', "/assets/data-DDDDDDDD.js": b"`/assets/data-FFFFFFFF.json`",
                      "/assets/pts_web-EEEEEEEE.wasm": wasm + b"\x00\x02\x01x", "/assets/data-FFFFFFFF.json": data}
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)
            put = lambda: ((out / "battle.wasm").write_bytes(b"old"), (out / "battle-data.json").write_bytes(b"old"))
            run = lambda f: engine.refresh(out, get=f.__getitem__, pause=0, log=lambda *a: None)
            put()
            self.assertTrue(run(site_files))
            self.assertEqual((out / "battle.wasm").read_bytes(), site_files["/assets/pts_web-EEEEEEEE.wasm"])
            for k, v in (("/", b"<h1>maintenance</h1>"), ("/assets/pts_web-EEEEEEEE.wasm", b"<html>"), ("/assets/data-FFFFFFFF.json", b"{}"), ("/assets/data-FFFFFFFF.json", b"<html>")):
                put()
                self.assertFalse(run({**site_files, k: v}))
                self.assertEqual((out / "battle.wasm").read_bytes() + (out / "battle-data.json").read_bytes(), b"oldold")

    def test_results_of_the_hour(self):
        from muster.now import now, worth
        kit = lambda *w: [["caller:golem", "C", 80] + [0] * 6] + [["dps:" + w[i % len(w)], f"D{i}", 80] + [0] * 6 for i in range(19)]
        rng, B = random.Random(1), []
        for i in range(900):  # clap wins with "good" four times in five, and "popular" is on most teams without helping
            good, st = rng.random() < .5, rng.randint(0, 1)
            mine = kit("good" if good else "bad", *(["popular"] if rng.random() < .8 else ["rare"]))
            sides = [(f"a{i}", "c", 1600, 0), (f"b{i}", "cb"[st], 1600, 0)]
            B.append(dict(id=str(i), at=1_800_000_000 + i, winner=int(rng.random() > (.8 if good else .3)), sides=sides, cards=[mine, kit("other")]))
        d = now(B)
        W, M = {w: i for i, w in enumerate(d["w"])}, d["m"]
        names = [[d["w"][i], n] for i, n in M[0]]
        go = lambda *w: worth([names, M[1], M[2]], "c", {k: sum(c[0] == k for c in kit(*w)) for k in {c[0] for c in kit(*w)}})
        self.assertGreater(go("good", "rare")[1] - go("bad", "rare")[1], .2)
        self.assertLess(abs(go("good", "rare")[1] - go("good", "popular")[1]), .1, "a weapon is praised for being common")
        r = next(r for r in d["rows"] if r[0] == "c")
        comp = {d["w"][r[1][i]]: r[1][i + 1] for i in range(0, len(r[1]), 2)}
        # style, weapons, battles vs clap, vs brawl, extra wins vs clap, vs brawl, players, value vs clap, vs brawl, weight: the page reads them in this order
        for q, v in zip(r[7:9], worth([names, M[1], M[2]], "c", comp)):
            self.assertAlmostEqual(q, v, 2)
        self.assertIn("([s,c,nc,nb,sc,sb,pl,ec,eb,w])", (ROOT / "web" / "app.js").read_text())
        few = now(B[:50])
        self.assertIsNone(few["m"])
        self.assertEqual(now(B, patch=B[-1]["at"] + 1)["rows"], [])

    def test_top_fifty(self):
        from muster.top import top
        t = [["caller:golem", "C", 80] + [0] * 6] + [["dps:realm", f"D{i}", 80] + [0] * 6 for i in range(19)]
        B = [dict(id=str(i), at=1_800_000_000 + i, winner=i % 2, sides=[(f"p{i % 70}", "c", 2000 + i % 70, 20), ("low", "b", 1000, -20)], cards=[t, t]) for i in range(140)]
        d = top(B)
        self.assertEqual((len(d["p"]), d["p"][0], "low" in d["p"]), (50, "p69", False))
        self.assertEqual(len(d["b"]), 100)
        # player, when, ELO before, change, style, team, rival's style, won: the page reads them in this order
        self.assertEqual(d["b"][0], [0, 1_800_000_139, 2069, 20, "c", 0, "b", 0])
        self.assertIn("([p,at,e,g,s,c,o,w])", (ROOT / "web" / "app.js").read_text())

    def test_workflow_pins_its_parts(self):
        import re
        for f in (ROOT / ".github" / "workflows").glob("*.yml"):
            for u in re.findall(r"uses: (\S+)", f.read_text()):
                self.assertRegex(u, r"@[0-9a-f]{40}$")

    def test_hostile_names(self):
        self.assertNotIn("</", site.js({"n": "</script><script>alert(1)</script>"}))
        for n in ("../../etc/passwd", "ManK00 ♿", "Бебебее", "", "a/b"):
            self.assertRegex(site.slug(n), r"^[a-z0-9-]+$")
        self.assertNotEqual(site.slug("Бе"), site.slug("бе"))


if __name__ == "__main__":
    unittest.main()
