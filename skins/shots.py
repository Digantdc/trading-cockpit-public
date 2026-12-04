#!/usr/bin/env python3
"""Headless-Chrome driver (CDP) for checking skins by eye and by measurement.

    python3 skins/shots.py steps.json [--base http://127.0.0.1:8799/] [--out DIR]

steps.json is a list of steps, each a dict with any of:
    {"mode": "dark"|"light"}            emulate the OS appearance (the app's Auto follows it)
    {"goto": "#home", "load": 5}        first time a full load, afterwards a hash change
    {"skin": "synthwave"}               the real path: open the picker, click the card, close it
    {"js": "...", "print": true}        evaluate (promises awaited); print the JSON result (first 3000 chars)
    {"js": "...", "save": "out.jsonl"}  ... or append the whole result to a file, one JSON per line
    {"jsfile": "skins/audit.js"}        evaluate a file (e.g. the contrast auditor)
    {"wait": 1.5}
    {"shot": "name", "clip": [x,y,w,h], "scale": 0.5}   PNG into --out ("clipjs": "…" computes the clip in the page)
    {"size": [390, 844]}                viewport

A throwaway Chrome profile is used, so nothing touches the owner's browser. Needs the python
`websockets` package and Google Chrome. Read-only against the site: it only loads pages.
"""
import asyncio, base64, json, os, shutil, subprocess, sys, time, urllib.request
import websockets

import tempfile

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("SHOTS_PORT", "9377"))
BASE = "http://127.0.0.1:8799/"
OUT = os.path.join(tempfile.gettempdir(), "skin-shots")


class CDP:
    def __init__(self, ws):
        self.ws, self.n, self.events = ws, 0, []

    async def call(self, method, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    async def js(self, expr):
        r = await self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError("JS: " + json.dumps(r["exceptionDetails"])[:600])
        return r.get("result", {}).get("value")


async def run(steps):
    os.makedirs(OUT, exist_ok=True)
    prof = tempfile.mkdtemp(prefix="skin-shots-prof-")
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={prof}",
                             "--window-size=1440,900", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
                             "--disable-extensions", "--mute-audio", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        target = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=1))
                target = next((t for t in tabs if t.get("type") == "page"), None)
                if target:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not target:
            raise SystemExit("chrome did not come up")
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as ws:
            c = CDP(ws)
            await c.call("Page.enable")
            await c.call("Runtime.enable")
            w, h = 1440, 900
            await c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
            loaded = False
            for st in steps:
                if "size" in st:
                    w, h = st["size"]
                    await c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=st.get("dpr", 1), mobile=False)
                if "mode" in st:
                    await c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": st["mode"]}])
                    await asyncio.sleep(0.9)
                if "goto" in st:
                    if not loaded or st.get("reload"):
                        await c.call("Page.navigate", url=BASE + st.get("query", "") + st["goto"])
                        loaded = True
                        await asyncio.sleep(st.get("load", 5.0))
                    else:
                        await c.js(f"location.hash = {json.dumps(st['goto'])}; 1")
                        await asyncio.sleep(st.get("load", 2.6))
                if "skin" in st:   # the real path: open the picker, click the card, close it
                    await c.js("(async()=>{const b=document.getElementById('skin-btn'); b.click(); await new Promise(r=>setTimeout(r,150));"
                               f"document.querySelector('.sk-card[data-skin-id=\"{st['skin']}\"]').click();"
                               "await new Promise(r=>setTimeout(r,150)); document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})); return 1;})()")
                    await asyncio.sleep(st.get("settle", 1.3))
                if "jsfile" in st:
                    await c.js(open(st["jsfile"], encoding="utf8").read())
                if "js" in st:
                    val = await c.js(st["js"])
                    if st.get("print"):
                        print("js>", json.dumps(val)[:3000])
                    if st.get("save"):        # one JSON value per line, for results too long to print
                        with open(st["save"], "a", encoding="utf8") as f:
                            f.write(json.dumps(val) + "\n")
                if "wait" in st:
                    await asyncio.sleep(st["wait"])
                if "shot" in st:
                    params = {"format": "png"}
                    if "clipjs" in st:      # a clip computed in the page: JS returning [x, y, w, h]
                        st = dict(st, clip=await c.js(st["clipjs"]))
                    if "clip" in st:
                        x, y, cw, ch = st["clip"]
                        params["clip"] = {"x": x, "y": y, "width": cw, "height": ch, "scale": st.get("scale", 1)}
                    elif "scale" in st:
                        params["clip"] = {"x": 0, "y": 0, "width": w, "height": h, "scale": st["scale"]}
                    r = await c.call("Page.captureScreenshot", **params)
                    path = os.path.join(OUT, st["shot"] + ".png")
                    with open(path, "wb") as f:
                        f.write(base64.b64decode(r["data"]))
                    print("shot", path)
            errs = [e for e in c.events if e.get("method") == "Runtime.exceptionThrown"]
            if errs:
                print("PAGE EXCEPTIONS:", len(errs), json.dumps(errs[0])[:700])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--base" in args:
        BASE = args[args.index("--base") + 1]
    if "--out" in args:
        OUT = args[args.index("--out") + 1]
    asyncio.run(run(json.load(open(args[0]))))
