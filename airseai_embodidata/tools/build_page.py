#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_page.py — turn a folder of review frames into a self-contained judging page.

Why: the judging page has to work from a local file (no server, no CORS), so the picture
list is embedded into the HTML instead of being fetched at run time.

Usage
-----
    python build_page.py --images ./frames --out ./orientation_tool.html

Session id extraction
---------------------
Each file name is scanned for a token that looks like a session id
(`S<yyyymmdd>_<hhmmss>`); anything before or after it is ignored, so
`001_S20260722_171241_w720.jpg`, `S20260722_171241.jpg` and
`frames/S20260722_171241/frame.jpg` all resolve to `S20260722_171241`.

The page exports the exact vocabulary `orientation.py` accepts:
    up | rot90cw | rot90ccw | rot180
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

SESSION_RE = re.compile(r"S\d{8}_\d{6}")


def _match(name: str, pattern: str) -> bool:
    import fnmatch
    return fnmatch.fnmatch(name.lower(), pattern.lower())


def find_images(root: str, pattern: str, recursive: bool) -> list:
    out = []
    if recursive:
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                if _match(name, pattern):
                    out.append(os.path.join(dirpath, name))
    else:
        for name in sorted(os.listdir(root)):
            p = os.path.join(root, name)
            if os.path.isfile(p) and _match(name, pattern):
                out.append(p)
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="build the orientation judging page",
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, help="folder holding one review frame per episode")
    ap.add_argument("--out", required=True, help="path of the HTML page to write")
    ap.add_argument("--pattern", default="*.jpg", help="file pattern (default *.jpg)")
    ap.add_argument("--recursive", action="store_true", help="walk sub-folders too")
    args = ap.parse_args()

    files = find_images(args.images, args.pattern, args.recursive)
    if not files:
        print("no images matched %r under %s" % (args.pattern, args.images))
        return 2

    base = os.path.dirname(os.path.abspath(args.out))
    items, skipped, seen = [], [], set()
    for p in files:
        m = SESSION_RE.search(os.path.basename(p))
        if not m:
            skipped.append(os.path.basename(p))
            continue
        sid = m.group(0)
        if sid in seen:
            skipped.append(os.path.basename(p) + " (duplicate session %s)" % sid)
            continue
        seen.add(sid)
        rel = os.path.relpath(os.path.abspath(p), base).replace("\\", "/")
        items.append({"session_id": sid, "file": rel})

    if not items:
        print("no file name carried a session id; nothing to build")
        return 2

    html = TEMPLATE.replace("__ITEMS__", json.dumps(items, ensure_ascii=False))
    os.makedirs(base, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)

    print("episodes in the page : %d" % len(items))
    print("skipped              : %d" % len(skipped))
    for s in skipped[:10]:
        print("   -", s)
    print("written              :", args.out)
    print("images are referenced, not embedded: keep the folder layout unchanged.")
    return 0


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Frame orientation · choose the rotation that makes the frame upright</title>
<style>
  :root{--bg:#0f1319;--panel:#181e26;--line:#2b343f;--fg:#e9eef4;--dim:#8d9bab;--accent:#4da3ff;--ok:#3ddc84}
  *{box-sizing:border-box}html,body{height:100%;margin:0}
  body{display:flex;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,"Segoe UI",sans-serif;overflow:hidden}
  #left{flex:1;display:flex;align-items:center;justify-content:center;background:#07090c;overflow:hidden}
  #stage{display:flex;align-items:center;justify-content:center;width:100%;height:100%}
  #img{max-width:100%;max-height:100%;transition:transform .12s ease}
  #right{width:370px;min-width:370px;background:var(--panel);border-left:1px solid var(--line);padding:16px;display:flex;flex-direction:column;gap:10px}
  h1{font-size:15px;margin:0}.sub{color:var(--dim);font-size:11.5px}
  .kv{display:flex;justify-content:space-between;font-size:12.5px;color:var(--dim)}.kv b{color:var(--fg)}
  .bar{height:8px;background:#0b0f14;border-radius:5px;overflow:hidden}.bar>div{height:100%;background:var(--ok);width:0}
  .opt{display:block;width:100%;text-align:left;background:#222c37;color:var(--fg);border:1px solid var(--line);
       border-radius:8px;padding:12px;margin-bottom:8px;cursor:pointer;font-size:14px}
  .opt:hover{border-color:var(--accent)}
  .opt.on{background:var(--accent);border-color:var(--accent);color:#04101d;font-weight:700}
  .row{display:flex;gap:8px}.row button{flex:1;background:#222c37;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:9px;cursor:pointer;font-size:12.5px}
  .hint{font-size:11px;color:var(--dim)}kbd{background:#0b0f14;border:1px solid var(--line);border-radius:4px;padding:1px 5px;font-size:11px}
</style>
</head>
<body>
<div id="left"><div id="stage"><img id="img" alt=""></div></div>
<div id="right">
  <div><h1>Frame orientation</h1>
  <div class="sub">Pick the rotation that makes the frame upright. Gravity cues: floor, table edges, text.</div></div>
  <div class="kv"><span>Session</span><b id="sid">-</b></div>
  <div class="kv"><span>Progress</span><b id="prog">0 / 0</b></div>
  <div class="bar"><div id="bar"></div></div>

  <div style="margin-top:6px">
    <button class="opt" data-v="up">1 &middot; already upright, no rotation</button>
    <button class="opt" data-v="rot90cw">2 &middot; rotate 90&deg; clockwise (right)</button>
    <button class="opt" data-v="rot90ccw">3 &middot; rotate 90&deg; counter-clockwise (left)</button>
    <button class="opt" data-v="rot180">4 &middot; rotate 180&deg;</button>
  </div>

  <div class="row"><button id="prev">&larr; Previous (A)</button><button id="next">Next (D) &rarr;</button></div>
  <div class="row"><button id="jump">First unjudged (J)</button></div>
  <div class="row"><button id="export" style="background:#3ddc84;border-color:#3ddc84;color:#04120a;font-weight:700">Export CSV</button></div>
  <div class="hint">The preview shows the rotation you picked applied to the frame. Keys
  <kbd>1</kbd><kbd>2</kbd><kbd>3</kbd><kbd>4</kbd> choose and advance, <kbd>A</kbd>/<kbd>D</kbd> move, <kbd>J</kbd> first unjudged.
  The exported CSV is <code>session_id,orientation</code>, ready for <code>orientation.py --angles</code>.</div>
</div>
<script>
const ITEMS = __ITEMS__;
const KEY = "embodidata_orientation_tool";
const DEG = {"up":0, "rot90cw":90, "rot90ccw":-90, "rot180":180};
let store = {}, i = 0;
try { store = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { store = {}; }
const pos = parseInt(localStorage.getItem(KEY + "_pos") || "0", 10);
if (pos >= 0 && pos < ITEMS.length) i = pos;
function save(){ localStorage.setItem(KEY, JSON.stringify(store)); localStorage.setItem(KEY + "_pos", String(i)); }
function done(){ return ITEMS.filter(it => store[it.session_id]).length; }
function applyRot(v){
  const deg = DEG[v] || 0;
  const img = document.getElementById("img");
  const stage = document.getElementById("stage");
  img.style.transform = "rotate(" + deg + "deg)";
  const side = (deg === 90 || deg === -90);
  img.style.maxWidth = side ? stage.clientHeight + "px" : "100%";
  img.style.maxHeight = side ? stage.clientWidth + "px" : "100%";
}
function render(){
  const it = ITEMS[i];
  document.getElementById("img").src = it.file;
  document.getElementById("sid").textContent = it.session_id;
  document.getElementById("prog").textContent = done() + " / " + ITEMS.length;
  document.getElementById("bar").style.width = (100 * done() / ITEMS.length).toFixed(1) + "%";
  const v = store[it.session_id] || "";
  document.querySelectorAll(".opt").forEach(b => b.classList.toggle("on", b.dataset.v === v));
  applyRot(v);
}
function choose(v){
  store[ITEMS[i].session_id] = v;
  save(); render();
  if (i < ITEMS.length - 1) { setTimeout(() => { i++; save(); render(); }, 320); }
}
document.querySelectorAll(".opt").forEach(b => b.onclick = () => choose(b.dataset.v));
document.getElementById("prev").onclick = () => { i = Math.max(0, i - 1); save(); render(); };
document.getElementById("next").onclick = () => { i = Math.min(ITEMS.length - 1, i + 1); save(); render(); };
document.getElementById("jump").onclick = () => {
  for (let k = 0; k < ITEMS.length; k++) {
    const j = (i + 1 + k) % ITEMS.length;
    if (!store[ITEMS[j].session_id]) { i = j; save(); render(); return; }
  }
};
document.getElementById("export").onclick = () => {
  let out = "session_id,orientation\n";
  ITEMS.forEach(it => { out += it.session_id + "," + (store[it.session_id] || "") + "\n"; });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([out], {type: "text/csv"}));
  a.download = "orientation.csv"; a.click();
};
document.addEventListener("click", ev => { const el = ev.target.closest && ev.target.closest("button"); if (el) el.blur(); }, true);
document.addEventListener("keydown", ev => {
  if (["INPUT","TEXTAREA"].includes(ev.target.tagName)) return;
  const m = {"1":"up","2":"rot90cw","3":"rot90ccw","4":"rot180"};
  if (m[ev.key]) { choose(m[ev.key]); ev.preventDefault(); }
  else if (ev.key === "a" || ev.key === "A") { i = Math.max(0, i - 1); save(); render(); }
  else if (ev.key === "d" || ev.key === "D") { i = Math.min(ITEMS.length - 1, i + 1); save(); render(); }
  else if (ev.key === "j" || ev.key === "J") { document.getElementById("jump").click(); }
});
window.addEventListener("resize", () => applyRot(store[ITEMS[i].session_id] || ""));
render();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main())
