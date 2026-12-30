"""Keep the battle test on the combat engine the game uses today. The copy in web/ is the fallback for any surprise."""
import json, pathlib, re, time, urllib.request

HOST = "https://packtasmall.fr"
LIMIT = {".js": 3_000_000, ".wasm": 12_000_000, ".json": 6_000_000, "": 1_000_000}
NEED = {"memory", "pts_alloc", "pts_engine_new", "pts_out_len", "pts_out_ptr", "pts_simulate"}


def get(path):
    """One public file of the game's website. Redirects to any other site are refused."""
    r = urllib.request.urlopen(urllib.request.Request(HOST + path, headers={"User-Agent": "Muster (+https://github.com/xogheze/muster)"}), timeout=30)
    with r:
        if not re.match(r"https://(www\.)?packtasmall\.fr/", r.geturl()):
            raise ValueError("redirected to another site")
        top = LIMIT[pathlib.PurePosixPath(path).suffix]
        body = r.read(top + 1)
    if len(body) > top:
        raise ValueError(f"{path} is larger than expected")
    return body


def number(b, i):
    v = s = 0
    while True:
        x = b[i]
        v |= (x & 127) << s
        i, s = i + 1, s + 7
        if x < 128:
            return v, i
        if s > 35:
            raise ValueError("bad number")


def inspect(b):
    """Names a WebAssembly file offers. It must ask the browser for nothing: with no imports it can only calculate."""
    if b[:8] != b"\0asm\1\0\0\0":
        raise ValueError("not a WebAssembly file")
    i, names = 8, set()
    while i < len(b):
        kind = b[i]
        size, i = number(b, i + 1)
        end = i + size
        if end > len(b):
            raise ValueError("cut short")
        if kind == 2 and number(b, i)[0]:
            raise ValueError("the engine asks for something from outside")
        if kind == 7:
            n, j = number(b, i)
            for _ in range(n):
                k, j = number(b, j)
                names.add(b[j:j + k].decode())
                _, j = number(b, j + k + 1)
        i = end
    if not NEED <= names:
        raise ValueError("the engine no longer offers what the battle test uses")
    return names


def find(get, wait=lambda: None):
    """Follow the site's own files down to the engine and its data."""
    def step(path, pattern):
        wait()
        m = re.search(pattern, get(path).decode("utf-8", "replace"))
        if not m:
            raise ValueError(f"{path} no longer leads to the engine")
        return "/assets/" + m[1]
    index = step("/", r"/assets/(index-[\w-]{8}\.js)")
    demo = step(index, r"\b(demo-[\w-]{8}\.js)")
    client = step(demo, r"\b(client-[\w-]{8}\.js)")
    wasm = step(client, r"/assets/(pts_web-[\w-]{8}\.wasm)")
    info = step(client, r"\b(data-[\w-]{8}\.js)")
    return wasm, step(info, r"/assets/(data-[\w-]{8}\.json)")


def refresh(out, get=get, pause=1.0, log=print):
    """Replace the engine in the built site if today's one can be read and passes every check."""
    out, wait = pathlib.Path(out), lambda: time.sleep(pause)
    try:
        wasm, data = find(get, wait)
        wait()
        w = get(wasm)
        wait()
        d = get(data)
        inspect(w)
        if not {"weapons.json", "balance.json", "spells.json"} <= set(json.loads(d)):
            raise ValueError("the engine data has changed shape")
        from .site import links
        friends = links(d)
    except Exception as e:
        log(f"engine: keeping the stored copy ({type(e).__name__}: {e})")
        return False
    same = (out / "battle.wasm").read_bytes() == w and (out / "battle-data.json").read_bytes() == d
    (out / "battle.wasm").write_bytes(w)
    (out / "battle-data.json").write_bytes(d)
    # the page warns that the simulator is old unless this run could read today's
    (out / "links.js").write_text(friends + "const ENGINE_TODAY=1;\n")
    log("engine: " + ("the stored copy is up to date" if same else "updated to the one the game uses today"))
    return not same
