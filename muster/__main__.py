"""python -m muster collect | build | refresh | live   (see README.md)"""
import argparse, json, pathlib, time
from .store import Store

ROOT = pathlib.Path(__file__).resolve().parent.parent


def build(cfg, db, state, out, now=None, log=print):
    from . import model, scout, site
    now, state = now or time.time(), pathlib.Path(state)
    state.mkdir(parents=True, exist_ok=True)
    st = Store(db)
    battles = list(st.battles())
    specials = st.specials()
    st.close()
    D = model.Data(battles[-cfg["train"]["max_battles"]:])
    f = state / "model.json"
    old = json.loads(f.read_text()) if f.exists() else None
    live = old["live"] if old else dict(n=0, hit=0)
    if old:  # grade yesterday's model on battles it had not seen, before anything is retrained
        after = [b for b in battles if b["at"] > old["central"]["to"]]
        g = model.grade(old["central"], model.Data(after)) if after else dict(n=0)
        if g["n"]:
            live = dict(n=live["n"] + g["n"], hit=live["hit"] + round(g["acc"] * g["n"]))
            log(f"live check: {g['acc']:.3f} of {g['n']} new battles called right")
    M = model.Model(D, cfg["train"]["model_versions"], patch=cfg["train"].get("patch", 0))
    checks = M.check()
    why = model.problem(checks, old and old["check"], len(D.dec), cfg["train"]["min_battles"])
    log("check:", {k: (v["n"], round(v["acc"], 3)) for k, v in checks.items()})
    if why and not old:
        raise SystemExit(f"cannot build the first model: {why}")
    if why:
        log(f"KEEPING THE PREVIOUS MODEL: {why}")
        engine, sc, checks, trained = old["engine"], old["scout"], old["check"], old["trained"]
        old.update(live=live, built=int(now))
        old["central"]["to"] = max(b["at"] for b in battles)  # already graded up to here
        f.write_text(json.dumps(old))
    else:
        M.train()
        engine, trained = M.export(skip=set(cfg["players"])), int(now)
        sc = scout.scout(M, cfg, max(b["at"] for b in battles), log)
        f.write_text(json.dumps(dict(built=int(now), engine=engine, scout=sc, check=checks, trained=trained, live=live, central=M.central())))
    site.write(cfg, ROOT, out, battles, D, engine, checks, sc, live, trained, now, json.loads((ROOT / "seed" / "cards.json").read_text()), log, specials)
    return why


def refresh(cfg, db, state, out, now=None, log=print):
    """The site again with the newest battles and the model it already has. Takes about a minute, so it can run every hour."""
    from . import model, site
    now, old = now or time.time(), json.loads((pathlib.Path(state) / "model.json").read_text())
    st = Store(db)
    battles = list(st.battles())
    specials = st.specials()
    st.close()
    D = model.Data(battles[-cfg["train"]["max_battles"]:])
    site.write(cfg, ROOT, out, battles, D, old["engine"], old["check"], old["scout"], old["live"], old["trained"], now, json.loads((ROOT / "seed" / "cards.json").read_text()), log, specials)


def live(cfg, db, out, log=print):
    """Only the two files that say what is winning now, for the repository that holds the shared battles. Takes seconds."""
    from .now import now
    from .site import js
    from .top import top
    st = Store(db)
    battles = list(st.battles(cfg["train"]["max_battles"] * 2))
    st.close()
    out, patch = pathlib.Path(out), cfg["train"].get("patch", 0)
    out.mkdir(parents=True, exist_ok=True)
    (out / "now.json").write_text(js(now(battles, patch)))
    (out / "top.json").write_text(js(top(battles, patch, cfg["collect"].get("top_players", 50))))
    (out / "index.html").write_text("<!DOCTYPE html><title>Muster battles</title><p>Battles shared by the players of <a href=\"../muster/\">Muster</a>.</p>")
    log(f"live files from {len(battles)} battles")


def main():
    a = argparse.ArgumentParser(prog="muster")
    a.add_argument("job", choices=["collect", "build", "refresh", "seed", "live"])
    a.add_argument("--db", default="state/muster.db")
    a.add_argument("--state", default="state")
    a.add_argument("--out", default="dist")
    a = a.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text())
    pathlib.Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    if a.job == "seed" or not pathlib.Path(a.db).exists():
        from .seed import load
        load(ROOT / "seed" / "battles.json.gz", a.db)
    if a.job == "collect":  # sets gathered by hand, such as the first hours of a patch
        from .seed import load
        for f in sorted((ROOT / "seed").glob("extra-*.json.gz")):
            load(f, a.db, f.name[6:-8])
    if a.job == "collect":
        from .collect import collect, join
        join(cfg, a.db, cfg["shared"])
        # the battleboard asks for a sign-in since 30 December 2026: leave this off unless its owners say otherwise
        r = collect(cfg, a.db) if cfg["collect"]["battleboard"] else dict(stopped=None)
        if r["stopped"]:  # the site can still be built from the battles already stored
            print(f"::warning::Collecting stopped early: {r['stopped']}")
    if a.job == "live":
        from .collect import join
        join(cfg, a.db, cfg["shared"])
        live(cfg, a.db, a.out)
    if a.job in ("build", "refresh"):
        (build if a.job == "build" else refresh)(cfg, a.db, a.state, a.out)
        from . import engine
        engine.refresh(a.out)


if __name__ == "__main__":
    main()
