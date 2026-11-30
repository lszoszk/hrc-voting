"""file:// smoke test — simulates a colleague double-clicking dashboard/index.html.
Walks every tab, key interactions, all three palettes, the ⌘K palette and the new
heatmap country-sets; fails on any console/page error. Also saves per-tab screenshots
to notes/shots/ for visual review."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "dashboard" / "index.html"
SHOTS = ROOT / "notes" / "shots"
SHOTS.mkdir(parents=True, exist_ok=True)
errors = []

# Four of the assertions below are data figures, and they were written as literals:
# every data refresh moved them and this test started failing on correct output. The
# 2026 HRC-63 harvest moved all four at once. Read them off the build instead — same
# reasoning as check_figures.py, which does it for the prose.
_stats = json.loads((ROOT / "huggingface" / "hrc-voting" / "dataset_stats.json").read_text())
_raw = (ROOT / "dashboard" / "data.js").read_text(encoding="utf-8")
_payload = json.loads(_raw[len("window.DATA = "):].rstrip().rstrip(";"))
_rc = [r for r in _payload["res"] if r.get("body") in ("CHR", "HRC")]
EXP = {
    "records": f"{_stats['resolutions']:,}",                       # 6,442
    "rollcall": f"{len(_rc):,}",                                   # 1,728
    "votes": f"{_stats['votes']:,}",                               # 81,240
    "res_tile": f"{sum(1 for r in _rc if not r.get('am')):,}",     # 1,261 (no amendments)
    "withdrawn": str(next(v["count"] for v in _payload["meta"]["coverage"]["voteTypes"]
                          if v["type"] == "WITHDRAWN")),           # 248
}
EXP["tour"] = f"{EXP['records']}|{EXP['rollcall']}|{EXP['votes']}"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context(viewport={"width": 1440, "height": 1000})
    ctx.add_init_script("try{localStorage.setItem('hrc-tour-done','1')}catch(e){}")  # keep the first-run tour out of the way
    pg = ctx.new_page()
    pg.on("console", lambda m: errors.append(f"[console.{m.type}] {m.text}")
          if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))
    pg.goto(INDEX.as_uri())
    pg.wait_for_timeout(700)

    checks = {}
    checks["DATA loaded"] = pg.evaluate("!!window.DATA && DATA.res.length")
    # privacy: from file:// (offline artifact) GA must NOT load and the consent
    # banner must NOT appear — it only activates on http(s).
    pg.wait_for_timeout(800)
    checks["file:// GA script absent"] = pg.evaluate("!document.querySelector('script[src*=googletagmanager]')")
    checks["file:// page counter absent"] = pg.evaluate("!document.querySelector('script[data-goatcounter]')")
    checks["file:// consent banner absent"] = pg.evaluate("!document.querySelector('.ga-consent')")
    checks["masthead stat"] = pg.evaluate("document.getElementById('hd-stat').textContent")
    checks["overview tiles"] = pg.evaluate("document.querySelectorAll('#ov-tiles .tile').length")
    checks["ov legend"] = pg.evaluate("document.getElementById('ov-legend').textContent.includes('Commission')")
    checks["most divided rows"] = pg.evaluate("document.querySelectorAll('#ov-close .gtr').length")
    checks["hrc line (overview)"] = pg.evaluate("[...document.querySelectorAll('#ov-timeline svg line')].some(l=>l.getAttribute('stroke-dasharray')==='3 3')")
    # global amendments scope: default excludes amendments; counts shift per scope
    checks["scope default"] = pg.evaluate("document.getElementById('g-kind').value")
    checks["tab strip fits (no overflow at 1440)"] = pg.evaluate("(()=>{const t=document.getElementById('tabs');return t.scrollWidth<=t.clientWidth+1&&t.getBoundingClientRect().height<60})()")
    checks["7 tabs + footer methodology link"] = pg.evaluate("document.querySelectorAll('#tabs .tab').length===7&&!!document.getElementById('ft-method')")
    checks["ov tile (res)"] = pg.evaluate("document.querySelector('#ov-tiles .tv').textContent")
    pg.select_option("#g-kind", "all"); pg.wait_for_timeout(400)
    checks["ov tile (all)"] = pg.evaluate("document.querySelector('#ov-tiles .tv').textContent")
    checks["amd pills (all)"] = pg.evaluate("document.querySelectorAll('#ov-close .pill').length")
    pg.select_option("#g-kind", "res"); pg.wait_for_timeout(400)
    pg.screenshot(path=str(SHOTS / "01_overview_paper.png"))
    # single-resolution roll-call overlay (drill-down from a table row)
    pg.evaluate("document.querySelector('#ov-close .reslink').click()")
    pg.wait_for_timeout(200)
    checks["rollcall opens"] = pg.evaluate("document.getElementById('rc-wrap').classList.contains('open')")
    checks["rollcall map paths"] = pg.evaluate("document.querySelectorAll('#rc-map path').length")
    checks["rollcall list cols"] = pg.evaluate("document.querySelectorAll('#rc-lists .rc-col').length")
    pg.evaluate("document.getElementById('rc-close').click()")
    checks["rollcall closes"] = pg.evaluate("!document.getElementById('rc-wrap').classList.contains('open')")

    # General Assembly (Third Committee) scope: the Bodies selector brings the
    # UNDL plenary record in; a session-78 text carries its committee-stage vote.
    pg.select_option("#g-body", "ga"); pg.wait_for_timeout(600)
    checks["ga tile (resolutions)"] = pg.evaluate("document.querySelector('#ov-tiles .tv').textContent")
    checks["ga divided rows"] = pg.evaluate("document.querySelectorAll('#ov-close .gtr').length")
    checks["ga csv has GA column"] = pg.evaluate("CSVDATA.ovtl.headers.includes('GA')")
    checks["ga overview legend + subtitle"] = pg.evaluate("document.getElementById('ov-lg-ga').style.display!=='none'&&document.getElementById('mh-sub').textContent.includes('General Assembly')")
    pg.evaluate("openResolution(RES.findIndex(r=>r.c))"); pg.wait_for_timeout(300)
    checks["ga committee block"] = pg.evaluate("document.getElementById('rc-head').textContent.includes('Third Committee stage')")
    checks["ga related block"] = pg.evaluate("RES.some(r=>r.body==='GA'&&r.rel&&r.rel.length)")
    pg.evaluate("document.getElementById('rc-close').click()")
    pg.click('#ft-method'); pg.wait_for_timeout(400)
    checks["method 14 filled"] = pg.evaluate("document.getElementById('m-ga-res').textContent!=='—'&&document.getElementById('m-ga-res').textContent!==''")
    pg.click('.tab[data-view="overview"]')
    pg.click('.tab[data-view="country"]'); pg.wait_for_timeout(400)
    checks["ga countries: local body default label"] = pg.evaluate("document.querySelector('#c-body option[value=\"\"]').textContent")
    checks["ga countries: CHR option disabled"] = pg.evaluate("document.querySelector('#c-body option[value=CHR]').disabled")
    pg.select_option("#c-country", "TUV"); pg.wait_for_timeout(600)
    checks["ga countries: Tuvalu has votes"] = pg.evaluate("document.querySelectorAll('#c-rows .gtr').length > 100")
    pg.click('.tab[data-view="consensus"]'); pg.wait_for_timeout(500)
    checks["ga consensus: notice, no crash"] = pg.evaluate("document.getElementById('cn-tiles').textContent.includes('recorded votes only')")
    checks["ga years tile"] = pg.evaluate("[...document.querySelectorAll('#ov-tiles .tile')].map(t=>t.textContent).find(t=>/Years/i.test(t))||''")
    pg.click('.tab[data-view="overview"]'); pg.wait_for_timeout(300)
    pg.select_option("#g-kind", "amd"); pg.wait_for_timeout(500)
    checks["ga committee-stage records (amendments scope)"] = pg.evaluate("RES.filter(r=>r.body==='GA'&&r.ck).length")
    checks["ga committee-stage tile"] = pg.evaluate("document.querySelector('#ov-tiles .tv').textContent")
    pg.select_option("#g-kind", "res"); pg.wait_for_timeout(300)
    pg.select_option("#g-body", "hrc"); pg.wait_for_timeout(400)
    pg.click('.tab[data-view="country"]'); pg.wait_for_timeout(400)
    pg.select_option("#c-country", "TUV"); pg.wait_for_timeout(600)
    checks["hrc countries: Tuvalu empty-state note"] = pg.evaluate("document.querySelector('#c-tiles .note') && document.querySelector('#c-tiles .note').textContent.includes('General Assembly')")
    checks["hrc countries: GA option disabled"] = pg.evaluate("document.querySelector('#c-body option[value=GA]').disabled")
    pg.select_option("#c-country", "USA"); pg.wait_for_timeout(300)
    checks["scope back to CHR+HRC"] = pg.evaluate("document.querySelector('#ov-tiles .tv').textContent")

    pg.click('.tab[data-view="country"]')
    # Pin the starting country: the profile now opens on a guess from the browser's
    # time zone, so a run from Warsaw would otherwise "switch" from POL to POL and
    # quietly stop testing the switch at all.
    pg.select_option("#c-country", "USA"); pg.wait_for_timeout(300)
    checks["country rows"] = pg.evaluate("document.querySelectorAll('#c-rows .gtr').length")
    pg.select_option("#c-country", "POL")
    checks["country switch (POL rows)"] = pg.evaluate("document.querySelectorAll('#c-rows .gtr').length")
    checks["country switch actually changed"] = (
        checks["country rows"] != checks["country switch (POL rows)"])
    checks["vote pills"] = pg.evaluate("document.querySelectorAll('#c-rows .pill').length > 0")
    checks["composition rects"] = pg.evaluate("document.querySelectorAll('#c-timeline rect').length")
    checks["align top rows"] = pg.evaluate("document.querySelectorAll('#c-align-top text').length")
    checks["align bot rows"] = pg.evaluate("document.querySelectorAll('#c-align-bot text').length")
    checks["map paths"] = pg.evaluate("document.querySelectorAll('#c-map path').length")
    checks["map dots"] = pg.evaluate("document.querySelectorAll('#c-map circle').length")
    checks["subject col (country)"] = pg.evaluate("[...document.querySelectorAll('#c-head .gtc')].some(x=>x.textContent.includes('Subject'))")
    pg.screenshot(path=str(SHOTS / "02_country.png"))

    pg.click('.tab[data-view="topics"]')
    checks["chip border"] = pg.evaluate(
        "getComputedStyle(document.querySelector('.chip')).borderTopWidth")
    pg.fill("#t-search", "tor")
    pg.wait_for_timeout(150)
    checks["suggest items"] = pg.evaluate("document.querySelectorAll('#t-suggest .sitem[data-s]').length")
    pg.keyboard.press("Enter")
    checks["topic rows"] = pg.evaluate("document.querySelectorAll('#t-rows .gtr').length")
    checks["trend svg"] = pg.evaluate("document.querySelectorAll('#t-trend svg').length")
    checks["trend note"] = pg.evaluate("document.getElementById('t-trendnote').textContent")
    # regional-group toggles (trend + stance)
    pg.click('[data-ttmode="groups"]'); pg.wait_for_timeout(300)
    checks["group trend series"] = pg.evaluate("document.querySelectorAll('#t-trend path').length")
    pg.click('[data-tsmode="groups"]'); pg.wait_for_timeout(300)
    checks["group stance title"] = pg.evaluate("document.getElementById('ts-title').textContent")
    pg.click('[data-ttmode="all"]'); pg.click('[data-tsmode="states"]'); pg.wait_for_timeout(200)
    pg.screenshot(path=str(SHOTS / "03_topics.png"))

    pg.click('.tab[data-view="blocs"]')
    pg.wait_for_timeout(300)
    checks["heat cells (active)"] = pg.evaluate("document.querySelectorAll('#b-heat rect').length")
    for kind in ("agree30", "disagree30"):
        pg.select_option("#b-set", kind)
        pg.wait_for_timeout(400)
        checks[f"heat cells ({kind})"] = pg.evaluate("document.querySelectorAll('#b-heat rect').length")
        checks[f"note ({kind})"] = pg.evaluate("document.getElementById('b-note').textContent")[:60]
    pg.screenshot(path=str(SHOTS / "04_blocs_disagree30.png"))
    pg.select_option("#b-set", "active")
    pg.wait_for_timeout(300)
    # alignment-geometry panels
    checks["mds points"] = pg.evaluate("document.querySelectorAll('#b-mds circle').length")
    checks["mds anchors note"] = pg.evaluate("document.getElementById('b-mds-note').textContent")
    pg.click('#b-mds-xl'); pg.wait_for_timeout(300)
    checks["scatter fullscreen"] = pg.evaluate("document.getElementById('xl-wrap').classList.contains('open') && document.querySelectorAll('#xl-host svg circle').length>100")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    checks["scatter fullscreen closes"] = pg.evaluate("!document.getElementById('xl-wrap').classList.contains('open')")
    checks["cohesion bars"] = pg.evaluate("document.querySelectorAll('#b-cohesion rect').length")
    checks["isolation labels"] = pg.evaluate("document.querySelectorAll('#b-isolation text').length")
    pg.select_option("#b-poleY", "RUS")  # change an anchor
    pg.wait_for_timeout(400)
    checks["mds after anchor change"] = pg.evaluate("document.getElementById('b-mds-note').textContent")
    pg.select_option("#b-poleY", "CHN")

    pg.click('.tab[data-view="consensus"]')
    pg.wait_for_timeout(500)
    checks["consensus flipnote"] = pg.evaluate("document.getElementById('cn-flipnote').textContent")
    checks["consensus strip dots"] = pg.evaluate("document.querySelectorAll('#cn-strips circle').length")
    checks["consensus erosion bars"] = pg.evaluate("document.querySelectorAll('#cn-erosion rect').length")
    checks["hrc line (erosion)"] = pg.evaluate("[...document.querySelectorAll('#cn-erosion svg line')].some(l=>l.getAttribute('stroke-dasharray')==='3 3'&&l.getAttribute('x1')===l.getAttribute('x2'))")
    checks["consensus explorer rows"] = pg.evaluate("document.querySelectorAll('#cn-rows .gtr').length")
    pg.select_option("#g-kind", "all"); pg.wait_for_timeout(400)
    pg.select_option("#cn-mode", "WD")
    pg.wait_for_timeout(300)
    checks["consensus WD filter"] = pg.evaluate("document.getElementById('cn-count').textContent")
    pg.select_option("#cn-mode", ""); pg.select_option("#g-kind", "res"); pg.wait_for_timeout(300)

    pg.click('.tab[data-view="texts"]')
    pg.wait_for_timeout(400)
    checks["texts offline note (file://)"] = pg.evaluate("document.getElementById('tx-status').textContent.includes('online version')")
    pg.click('.tab[data-view="language"]')
    pg.wait_for_timeout(400)
    checks["language offline note (file://)"] = pg.evaluate("document.getElementById('lg-desc').textContent.includes('over HTTP')")

    pg.click('#ft-method')
    checks["method total"] = pg.evaluate("document.getElementById('m-tile-total').textContent")
    checks["method vt rows"] = pg.evaluate("document.querySelectorAll('#m-vt .gtr').length")
    pg.screenshot(path=str(SHOTS / "05_method.png"))

    # ⌘K palette
    pg.keyboard.press("Meta+k")
    checks["cmdk opens"] = pg.evaluate("document.getElementById('k-wrap').classList.contains('open')")
    pg.fill("#k-in", "palestine")
    pg.wait_for_timeout(100)
    checks["cmdk items"] = pg.evaluate("document.querySelectorAll('.kitem').length")
    pg.keyboard.press("Enter")
    checks["cmdk nav -> view"] = pg.evaluate("document.querySelector('.tab.on').dataset.view")

    # palettes
    pg.click('.tab[data-view="overview"]')
    for pal in ("terminal", "ink", "paper"):
        pg.click(f'.palbtn[data-pal="{pal}"]')
        pg.wait_for_timeout(200)
        checks[f"palette {pal}"] = pg.evaluate("document.getElementById('vr').dataset.palette")
        if pal != "paper":
            pg.screenshot(path=str(SHOTS / f"06_overview_{pal}.png"))

    # --- Texts FTS over HTTP (fetch() cannot run on file://) ---
    import functools, http.server, socketserver, threading
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "dashboard"))
    srv = socketserver.TCPServer(("127.0.0.1", 8768), handler)
    srv.allow_reuse_address = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    pgh = ctx.new_page()
    pgh.goto("http://127.0.0.1:8768/index.html"); pgh.wait_for_timeout(800)
    pgh.click('.tab[data-view="texts"]'); pgh.wait_for_timeout(700)
    pgh.fill("#tx-q", "torture"); pgh.wait_for_timeout(1400)
    checks["texts FTS results"] = pgh.evaluate("document.querySelectorAll('.tx-card').length")
    checks["texts FTS highlights"] = pgh.evaluate("document.querySelectorAll('#tx-results mark').length > 10")
    pgh.click('.tab[data-view="language"]'); pgh.wait_for_timeout(700)
    checks["language trend pts"] = pgh.evaluate("document.querySelectorAll('#lg-trend circle').length")
    checks["language ladder rows"] = pgh.evaluate("document.querySelectorAll('#lg-lad-dir .lad-row, #lg-lad-val .lad-row').length")
    # --- deep link from the static country pages: #country=POL opens that profile ---
    pgd = ctx.new_page()
    pgd.goto("http://127.0.0.1:8768/index.html#country=POL"); pgd.wait_for_timeout(1500)
    checks["deep link country"] = pgd.evaluate("document.getElementById('c-country').value==='POL' && document.querySelector('.tab.on').dataset.view==='country'")
    pgd.close()
    pgh.close(); srv.shutdown()

    # --- first-run tour: fresh profile (no localStorage) must auto-open it ---
    ctx2 = b.new_context(viewport={"width": 1440, "height": 1000})
    pg2 = ctx2.new_page()
    pg2.on("pageerror", lambda e: errors.append(f"[tour pageerror] {e}"))
    pg2.on("console", lambda m: errors.append(f"[tour console] {m.text}") if m.type == "error" else None)
    pg2.goto(INDEX.as_uri()); pg2.wait_for_timeout(1300)
    checks["tour auto-opens"] = pg2.evaluate("document.getElementById('tour-wrap').classList.contains('open')")
    checks["tour slides"] = pg2.evaluate("document.querySelectorAll('#tour-slides .tslide').length")
    checks["tour figures"] = pg2.evaluate("[...document.querySelectorAll('#tour-slides .tslide')[0].querySelectorAll('.tour-stats b')].map(b=>b.textContent).slice(0,3).join('|')")
    checks["tour sparkline"] = pg2.evaluate("document.querySelectorAll('#tour-slides svg rect').length > 40")
    checks["tour minimap"] = pg2.evaluate("document.querySelectorAll('#tour-map path').length > 100")
    for _ in range(4):
        pg2.click("#tour-next"); pg2.wait_for_timeout(220)
    pg2.click('.tstart [data-goto="country"]'); pg2.wait_for_timeout(300)
    checks["tour goto view"] = pg2.evaluate("document.querySelector('.tab.on').dataset.view")
    checks["tour closed + flag"] = pg2.evaluate("!document.getElementById('tour-wrap').classList.contains('open') && localStorage.getItem('hrc-tour-done')==='1'")
    pg2.reload(); pg2.wait_for_timeout(900)
    checks["tour stays closed on revisit"] = pg2.evaluate("!document.getElementById('tour-wrap').classList.contains('open')")
    pg2.click("#ft-tour"); pg2.wait_for_timeout(250)
    checks["footer reopens tour"] = pg2.evaluate("document.getElementById('tour-wrap').classList.contains('open')")
    ctx2.close()

    b.close()

print("--- file:// smoke (design build) ---")
for k, v in checks.items():
    print(f"  {k}: {v}")
print(f"\nconsole/page errors: {len(errors)}")
for e in errors[:10]:
    print(" ", e)
ok = (checks["DATA loaded"] and checks["overview tiles"] == 4 and checks["country rows"]
      and checks["country switch actually changed"]
      and checks["map paths"] > 150 and checks["composition rects"] > 50
      and checks["align top rows"] and checks["subject col (country)"]
      and checks["suggest items"] and checks["topic rows"] and checks["trend svg"]
      and checks["heat cells (agree30)"] == 900 and checks["heat cells (disagree30)"] == 900
      and checks["mds points"] > 20 and checks["cohesion bars"] == 10 and checks["isolation labels"] > 40
      and "anchors" in checks["mds anchors note"] and "Russia" in checks["mds after anchor change"]
      and checks["chip border"] == "1px" and checks["cmdk opens"]
      and checks["rollcall opens"] and checks["rollcall map paths"] > 150 and checks["rollcall list cols"] >= 3
      and checks["group trend series"] >= 4 and "regional groups" in checks["group stance title"]
      and checks["texts offline note (file://)"] and checks["texts FTS results"] > 5 and checks["texts FTS highlights"]
      and checks["language offline note (file://)"] and checks["language trend pts"] > 20 and checks["language ladder rows"] > 40
      and checks["tour auto-opens"] and checks["tour slides"] == 5 and checks["tour figures"] == EXP["tour"] and checks["tour sparkline"]
      and checks["tour minimap"] and checks["tour goto view"] == "country"
      and checks["tour closed + flag"] and checks["tour stays closed on revisit"] and checks["footer reopens tour"]
      and checks["scatter fullscreen"] and checks["scatter fullscreen closes"]
      and checks["hrc line (overview)"] and checks["hrc line (erosion)"]
      and checks["scope default"] == "res" and EXP["res_tile"] in checks["ov tile (res)"]
      and EXP["rollcall"] in checks["ov tile (all)"] and checks["amd pills (all)"] >= 5
      and "breakdowns" in checks["consensus flipnote"] and checks["consensus strip dots"] > 100
      and checks["consensus erosion bars"] > 60 and checks["consensus explorer rows"] > 100
      and checks["consensus WD filter"].startswith(EXP["withdrawn"])
      and checks["file:// GA script absent"] and checks["deep link country"] and checks["file:// page counter absent"] and checks["file:// consent banner absent"]
      and checks["palette paper"] == "paper" and not errors)
print("SMOKE:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
