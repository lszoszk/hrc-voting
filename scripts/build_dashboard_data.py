"""
Build the compact data payload for the static dashboard.

Only RECORDED votes carry per-country roll-calls, so the country-profile and
bloc/alignment analysis operate on those (~1,705 resolutions). Emits
dashboard/data.js as `window.DATA = {...}` so index.html works from file://
(a <script src> load, not fetch).
"""
import collections
import csv
import json
import re
from datetime import datetime
from pathlib import Path

from tz_countries import TZ_TO_ISO2

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "csv"
OUT = ROOT / "dashboard"


def harvest_date() -> str | None:
    """Day of the newest OHCHR harvest (data/raw/year_*.xml); the site shows it beside the data date."""
    files = list((ROOT / "data" / "raw").glob("year_*.xml"))
    return datetime.fromtimestamp(max(f.stat().st_mtime for f in files)).date().isoformat() if files else None
OUT.mkdir(exist_ok=True)

# UN regional groups (best-effort; editable). Note UN quirks: Cyprus & Turkey
# and Central-Asian states sit in Asia-Pacific; Israel & USA in WEOG.
GROUPS = {
    "WEOG": "AND AUS AUT BEL CAN DNK FIN FRA DEU GER GRC ISL IRL ISR ITA LIE LUX MLT MCO "
            "NLD NZL NOR PRT SMR ESP SWE CHE TUR GBR USA".split(),
    "EEG": "ALB ARM AZE BLR BIH BGR HRV CZE CSK EST GEO HUN LVA LTU MNE MKD POL MDA "
           "ROU RUS SRB SVK SVN UKR YUG DDR SUN SCG".split(),
    "GRULAC": "ATG ARG BHS BRB BLZ BOL BRA CHL COL CRI CUB DMA DOM ECU SLV GRD GTM GUY "
              "HTI HND JAM MEX NIC PAN PRY PER KNA LCA VCT SUR TTO URY VEN".split(),
    "AFRICAN": "DZA AGO BEN BWA BFA BDI CPV CMR CAF TCD COM COG COD CIV DJI EGY GNQ ERI "
               "SWZ ETH GAB GMB GHA GIN GNB KEN LSO LBR LBY MDG MWI MLI MRT MUS MAR MOZ "
               "NAM NER NGA RWA STP SEN SYC SLE SOM ZAF SSD SDN TGO TUN UGA TZA ZMB ZWE".split(),
    "ASIA_PACIFIC": "AFG BHR BGD BTN BRN KHM CHN CYP PRK FJI IND IDN IRN IRQ JPN JOR KAZ "
                    "KWT KGZ LAO LBN MYS MDV MHL FSM MNG MMR NRU NPL OMN PAK PLW PNG PHL "
                    "QAT KOR SAU SGP SLB LKA SYR TJK THA TLS TON TKM TUV ARE UZB VUT VNM "
                    "YEM WSM KIR YMD".split(),
}
ISO2GROUP = {iso: g for g, lst in GROUPS.items() for iso in lst}
GROUP_LABEL = {"WEOG": "Western Europe & Others", "EEG": "Eastern Europe",
               "GRULAC": "Latin America & Caribbean", "AFRICAN": "African",
               "ASIA_PACIFIC": "Asia-Pacific", "": "Other/Unassigned"}

# Display names. The catalogue stores names in caps; str.title() then yields "Bosnia
# And Herzegovina" / "Cote D'Ivoire", which reach the picker, every chart label and
# every CSV export. Fixed here so there is one source of truth for name rendering.
_MINOR = {"and", "of", "the", "in", "to", "for", "on"}
NAME_OVERRIDE = {
    "BIH": "Bosnia and Herzegovina", "CIV": "Côte d'Ivoire", "GNB": "Guinea-Bissau",
    "KOR": "Republic of Korea", "MDA": "Republic of Moldova",
    "STP": "São Tomé and Príncipe", "PRK": "DPR Korea", "COD": "DR Congo",
    "VEN": "Venezuela", "BOL": "Bolivia", "IRN": "Iran", "TZA": "Tanzania",
    "GER": "Germany (FRG)", "DDR": "Germany (GDR)", "LAO": "Laos",
    "SYR": "Syria", "MKD": "North Macedonia", "CSK": "Czechoslovakia",
    "SUN": "Soviet Union", "YUG": "Yugoslavia", "SCG": "Serbia and Montenegro", "YMD": "Democratic Yemen",
}
# States that no longer exist — flagged so the picker can mark them as historical
# rather than listing them as peers of their successors.
HISTORICAL = {"CSK", "SUN", "YUG", "DDR", "GER", "ZAR", "SCG", "YMD"}
# One ISO code spans a change of representation rather than a change of state: the
# China seat passed from the Republic of China to the PRC in October 1971, but the
# catalogue records both as CHN. Surfaced so a "China 1947-2026" series is not read
# as one continuous actor.
REPRESENTATION_BREAK = {"CHN": {"year": 1971,
                                "note": "China's seat passed from the Republic of China "
                                        "to the People's Republic of China in October 1971; "
                                        "the catalogue records both as CHN."}}

# ISO 3166-1 alpha-2 -> alpha-3, for turning a browser locale region subtag ("pl-PL")
# into an opening country on the Country profile. Read from navigator.language in the
# browser: no network call, no IP, nothing leaves the page — the dashboard promises in
# Methodology 07 that an IP is never sent anywhere, so a geo-IP lookup is out.
# Historical states are deliberately absent: a cs-CZ reader wants Czech Republic, not
# Czechoslovakia. Only pairs whose alpha-3 actually has a roll-call record are emitted.
ISO2_TO_ISO3 = {
    "AF": "AFG", "AO": "AGO", "AL": "ALB", "AE": "ARE", "AR": "ARG", "AM": "ARM",
    "AU": "AUS", "AT": "AUT", "AZ": "AZE", "BI": "BDI", "BE": "BEL", "BJ": "BEN",
    "BF": "BFA", "BD": "BGD", "BG": "BGR", "BH": "BHR", "BS": "BHS", "BA": "BIH",
    "BY": "BLR", "BO": "BOL", "BR": "BRA", "BB": "BRB", "BT": "BTN", "BW": "BWA",
    "CA": "CAN", "CH": "CHE", "CL": "CHL", "CN": "CHN", "CI": "CIV", "CM": "CMR",
    "CD": "COD", "CG": "COG", "CO": "COL", "CV": "CPV", "CR": "CRI", "CU": "CUB",
    "CY": "CYP", "CZ": "CZE", "DE": "DEU", "DJ": "DJI", "DK": "DNK", "DO": "DOM",
    "DZ": "DZA", "EC": "ECU", "EG": "EGY", "ER": "ERI", "ES": "ESP", "EE": "EST",
    "ET": "ETH", "FI": "FIN", "FJ": "FJI", "FR": "FRA", "GA": "GAB", "GB": "GBR",
    "GE": "GEO", "GH": "GHA", "GN": "GIN", "GM": "GMB", "GW": "GNB", "GR": "GRC",
    "GT": "GTM", "HN": "HND", "HR": "HRV", "HU": "HUN", "ID": "IDN", "IN": "IND",
    "IE": "IRL", "IR": "IRN", "IQ": "IRQ", "IS": "ISL", "IL": "ISR", "IT": "ITA",
    "JM": "JAM", "JO": "JOR", "JP": "JPN", "KZ": "KAZ", "KE": "KEN", "KG": "KGZ",
    "KR": "KOR", "KW": "KWT", "LB": "LBN", "LR": "LBR", "LY": "LBY", "LK": "LKA",
    "LS": "LSO", "LT": "LTU", "LU": "LUX", "LV": "LVA", "MA": "MAR", "MD": "MDA",
    "MG": "MDG", "MV": "MDV", "MX": "MEX", "MH": "MHL", "MK": "MKD", "ML": "MLI",
    "ME": "MNE", "MN": "MNG", "MZ": "MOZ", "MR": "MRT", "MU": "MUS", "MW": "MWI",
    "MY": "MYS", "NA": "NAM", "NE": "NER", "NG": "NGA", "NI": "NIC", "NL": "NLD",
    "NO": "NOR", "NP": "NPL", "NZ": "NZL", "PK": "PAK", "PA": "PAN", "PE": "PER",
    "PH": "PHL", "PL": "POL", "PT": "PRT", "PY": "PRY", "QA": "QAT", "RO": "ROU",
    "RU": "RUS", "RW": "RWA", "SA": "SAU", "SD": "SDN", "SN": "SEN", "SL": "SLE",
    "SV": "SLV", "SO": "SOM", "ST": "STP", "SK": "SVK", "SI": "SVN", "SE": "SWE",
    "SZ": "SWZ", "SY": "SYR", "TG": "TGO", "TH": "THA", "TN": "TUN", "TR": "TUR",
    "TZ": "TZA", "UG": "UGA", "UA": "UKR", "UY": "URY", "US": "USA", "UZ": "UZB",
    "VE": "VEN", "VN": "VNM", "ZA": "ZAF", "ZM": "ZMB", "ZW": "ZWE",
}


# Territories and states that never sat on the CHR/HRC, so never appear in the vote
# data the matcher is otherwise built from. Without these, "GOLAN HEIGHTS" (32
# resolutions) reads as a thematic topic.
PLACES = {"PALESTINE", "STATE OF PALESTINE", "PALESTINIANS", "OCCUPIED ARAB TERRITORIES",
          "OCCUPIED PALESTINIAN TERRITORY", "SOUTHERN AFRICA", "KOSOVO", "GOLAN HEIGHTS",
          "WESTERN SAHARA", "IRAN", "SYRIA", "BURMA", "MYANMAR", "SOUTH SUDAN", "YEMEN",
          "TIMOR-LESTE", "EAST TIMOR", "XIZANG", "TIBET", "DARFUR", "CHECHNYA",
          "ABKHAZIA", "CRIMEA", "SREBRENICA", "ZAIRE", "RHODESIA", "NAMIBIA",
          "BOSNIA AND HERZEGOVINA", "REPUBLIC OF KOREA",
          "DEMOCRATIC PEOPLE'S REPUBLIC OF KOREA"}


def country_subject_matcher(raw_names):
    """Predicate: does this catalogued subject tag name a country situation?

    Matches against the RAW catalogued spellings of state names, never the display
    names — see raw_names at the call site. Shared with scripts/prepare_hf_dataset.py so
    the Hugging Face package classifies subjects exactly as the dashboard does.
    """
    cnames = {n for names in raw_names.values() for n in names if n} | PLACES

    def is_country_subject(s):
        u = (s or "").upper().strip()
        if not u:
            return False
        if u in cnames:
            return True
        # e.g. "HUMAN RIGHTS - BELARUS", "ISRAEL - ARAB COUNTRIES", "DARFUR (SUDAN)"
        return any(len(c) > 5 and c in u for c in cnames)

    return is_country_subject


def body_code(r):
    b = r["body"]
    if "General Assembly" in b:
        return "GA"
    return "HRC" if "Council" in b else "CHR"


def load_ga():
    """General Assembly (Third Committee) rows in the CHR/HRC CSV shape.

    Plenary votes come from scripts/ga/parse_undl.py, the committee-stage votes
    from scripts/ga/parse_sr_votes.py. Returns (res_rows, vote_rows, committee)
    where committee maps a resolution record_id to its Third Committee vote
    event and per-State codes. Absent files mean no GA rows.
    """
    ga_res = CSV / "ga_resolutions.csv"
    if not ga_res.exists():
        return [], [], {}
    res_rows, vote_rows = [], []
    for r in csv.DictReader(open(ga_res, encoding="utf-8")):
        res_rows.append({
            "record_id": "ga" + r["undl_id"], "symbol": r["symbol"], "title": r["title"], "statement": "",
            "date": r["date"], "year": r["year"], "body": "General Assembly", "collection": "UNDL voting data",
            "vote_type": "RECORDED", "meeting": r["meeting"], "meeting_type": "PLENARY MEETING",
            "agenda_item_no": "", "agenda_item_title": r["agenda_title"].split("|")[0].strip(),
            "agenda_symbol": "", "agenda_subject": r["subjects"].split("|")[0].strip(),
            "main_sponsors": "", "draft": r["draft"],
            "yes": r["yes"], "no": r["no"], "abstain": r["abstain"], "nonvoting": r["nonvoting"],
            "total": r["total"], "n_rollcall": r["n_rollcall"],
            "url_resolution": "https://docs.un.org/en/" + r["symbol"],
            "url_draft": "https://docs.un.org/en/" + r["draft"].split("|")[0] if r["draft"] else "",
            "record_url": r["record_url"], "session": r["session"], "c3_source": r["c3_source"],
        })
    for v in csv.DictReader(open(CSV / "ga_votes_long.csv", encoding="utf-8")):
        vote_rows.append({**v, "record_id": "ga" + v["undl_id"]})
    committee = {}
    ev_path = CSV / "ga_committee_events.csv"
    if ev_path.exists():
        by_draft = {}
        for e in csv.DictReader(open(ev_path, encoding="utf-8")):
            if e["kind"] != "draft" or not e["draft_symbol"]:
                continue
            # a symbol inferred from the surrounding text is trusted only when the
            # record itself calls the vote one on "the draft resolution"
            if e.get("symbol_source") == "context" and "draft resolution" not in e["subject"].lower():
                continue
            by_draft[e["draft_symbol"].upper()] = e          # a later re-vote replaces an earlier one
        codes = collections.defaultdict(dict)
        for v in csv.DictReader(open(CSV / "ga_committee_votes.csv", encoding="utf-8")):
            if v["iso3"]:
                codes[v["event_id"]][v["iso3"]] = v["vote"]
        by_base = {re.sub(r"/REV\.\d+$", "", k): e for k, e in by_draft.items()}   # L.22 ↔ L.22/Rev.1
        for r in res_rows:
            first = r["draft"].split("|")[0].strip().upper()
            e = (by_draft.get(first) or by_draft.get(re.sub(r"/ADD\.\d+$", "", first))
                 or by_base.get(re.sub(r"/(ADD|REV)\.\d+$", "", first)))
            if e:
                committee[r["record_id"]] = {"event": e, "codes": codes.get(e["event_id"], {})}
        # Every other recorded vote the Committee took — amendments, separate votes on
        # paragraphs, procedural motions, and drafts that never reached a plenary vote —
        # becomes a committee-stage record of its own (amendment scope, body GA), with
        # the Committee's roll-call as its vote and a link to the parent resolution.
        matched_events = {cv["event"]["event_id"] for cv in committee.values()}
        res_by_base = {}
        for r in res_rows:
            if r["draft"].startswith("A/C.3/"):
                res_by_base.setdefault(re.sub(r"/(ADD|REV)\.\d+$", "", r["draft"].split("|")[0].strip().upper()), r)
        for e in csv.DictReader(open(ev_path, encoding="utf-8")):
            cd = codes.get(e["event_id"], {})
            if e["event_id"] in matched_events or len(cd) < 20 or e["kind"] == "unknown":
                continue
            syms = [s.upper() for s in re.findall(r"A/C\.3/\d+/L\.\d+(?:/REV\.\d+)?", e["subject"], re.I)] + [e["draft_symbol"].upper()]
            parent = next((res_by_base[re.sub(r"/(ADD|REV)\.\d+$", "", s)] for s in syms
                           if re.sub(r"/(ADD|REV)\.\d+$", "", s) in res_by_base), None)
            try:
                date = datetime.strptime(e["meeting_date"], "%d %B %Y").strftime("%Y-%m-%d")
            except ValueError:
                date = ""
            year = date[:4] if date else str(1945 + int(e["session"]))
            label = {"amendment": "Amendment", "paragraph": "Separate vote on a paragraph",
                     "motion": "Procedural motion", "draft": "Draft resolution (committee stage only)"}[e["kind"]]
            rid = "gc" + e["event_id"]
            res_rows.append({
                "record_id": rid, "symbol": e["draft_symbol"] or e["sr_symbol"],
                "title": label + ": " + (e["subject"] or "recorded vote"), "statement": "",
                "date": date, "year": year, "body": "General Assembly", "collection": "Third Committee summary records",
                "vote_type": "RECORDED", "meeting": e["sr_symbol"], "meeting_type": "COMMITTEE MEETING",
                "agenda_item_no": "", "agenda_item_title": parent["agenda_item_title"] if parent else "",
                "agenda_symbol": "", "agenda_subject": parent["agenda_subject"] if parent else "",
                "main_sponsors": "", "draft": e["draft_symbol"],
                "yes": e["n_yes"], "no": e["n_no"], "abstain": e["n_abstain"], "nonvoting": "", "total": "",
                "n_rollcall": str(len(cd)), "url_resolution": "",
                "url_draft": "https://docs.un.org/en/" + e["draft_symbol"] if e["draft_symbol"] else "",
                "record_url": "https://docs.un.org/en/" + e["sr_symbol"], "session": e["session"], "c3_source": "draft",
                "am_flag": "1", "ck": e["kind"], "parent_id": parent["record_id"] if parent else "",
            })
            for iso, code in cd.items():
                vote_rows.append({"record_id": rid, "symbol": e["draft_symbol"], "date": date, "year": year,
                                  "body": "General Assembly", "vote_type": "RECORDED", "seq": "", "iso3": iso,
                                  "country": iso, "vote": code})
    # igov (sessions 79+): the Committee's vote totals for texts whose summary record
    # is not out yet — totals only, no per-State list.
    for path in sorted((ROOT / "data" / "raw" / "ga").glob("igov_c3_*.json")):
        try:
            items = json.load(open(path, encoding="utf-8")).get("result") or []
        except (OSError, ValueError):
            continue
        by_l = {}
        for it in items:
            stages = it.get("PR_Stage") or []
            l_syms = {str(st.get("DocSymbol", "")).upper() for st in stages if str(st.get("DocSymbol", "")).upper().startswith("A/C.3/")}
            for st in stages:
                if st.get("StageName") == "Adoption by Main Committee" and st.get("Voting") == "Yes":
                    for ls in l_syms:
                        by_l[re.sub(r"/REV\.\d+$", "", ls)] = st
        for r in res_rows:
            if r["record_id"] in committee or r.get("ck"):
                continue                      # committee-stage records carry their own vote
            first = re.sub(r"/(ADD|REV)\.\d+$", "", r["draft"].split("|")[0].strip().upper())
            st = by_l.get(first)
            if st:
                committee[r["record_id"]] = {"event": {
                    "n_yes": st.get("VoteY", 0), "n_no": st.get("VoteN", 0), "n_abstain": st.get("VoteAbstain", 0),
                    "sr_symbol": "", "meeting_date": str(st.get("StageD", ""))[:10], "as_amended": 1 if st.get("DocAmended") == "Yes" else 0,
                    "session": r["session"], "source": "igov", "meeting_no": str(st.get("MeetingNo", ""))}, "codes": {}}
    return res_rows, vote_rows, committee


def display_name(iso, raw):
    if iso in NAME_OVERRIDE:
        return NAME_OVERRIDE[iso]
    words = raw.strip().title().split()
    out = [w if i == 0 or w.lower() not in _MINOR else w.lower()
           for i, w in enumerate(words)]
    return " ".join(out)


def main():
    res_rows = list(csv.DictReader(open(CSV / "resolutions.csv", encoding="utf-8")))
    vote_rows = list(csv.DictReader(open(CSV / "votes_long.csv", encoding="utf-8")))
    ga_res, ga_votes, ga_committee = load_ga()
    res_rows += ga_res
    vote_rows += ga_votes

    def has_totals(r):
        return r["yes"].isdigit() and (int(r["yes"]) + int(r["no"]) + int(r["abstain"])) > 0

    def has_rollcall(r):
        return r["n_rollcall"].isdigit() and int(r["n_rollcall"]) > 0

    # Roll-call rows with no official totals means a truncated catalogue entry, not a
    # vote. OHCHR catalogued A/HRC/63/L.38 — an amendment its sponsors withdrew — with
    # 8 per-country rows numbered 11-18 (Cote d'Ivoire..Egypt, alphabetically
    # contiguous) and no 996 totals, where a 63rd-session roll-call runs to 47 members:
    # rows 1-10 and 19-47 are simply absent. 8 of 47 supports none of the measures
    # computed here, so it stays in the catalogue as WITHDRAWN and out of the roll-call
    # set. Listed rather than filtered by rule, so the next one has to be looked at.
    PARTIAL_ROLLCALL = {"A/HRC/63/L.38"}
    unexpected = sorted({r["symbol"] for r in res_rows
                         if has_rollcall(r) and not has_totals(r)} - PARTIAL_ROLLCALL)
    if unexpected:
        raise SystemExit(
            "roll-call rows but no official totals, which PARTIAL_ROLLCALL does not "
            f"cover: {unexpected}\nCheck the MARCXML 967/996 fields for each. If it is "
            "another truncated entry, add it to PARTIAL_ROLLCALL with a note; if the "
            "totals are genuinely missing from an otherwise complete roll-call, this "
            "rule is what needs changing.")

    # recorded resolutions only (those with a roll-call, minus the truncated entries)
    recorded = [r for r in res_rows
                if has_rollcall(r) and r["symbol"] not in PARTIAL_ROLLCALL]
    idx = {r["record_id"]: i for i, r in enumerate(recorded)}

    # ---- coverage stats over ALL 6,346 resolutions (for the Methodology tab) ----

    vote_type_counts = collections.Counter(r["vote_type"] for r in res_rows)
    vote_type_rollcall = collections.Counter(
        r["vote_type"] for r in recorded)
    vote_types = [{"type": t or "(blank)", "count": c,
                   "hasRollcall": vote_type_rollcall.get(t, 0)}
                  for t, c in vote_type_counts.most_common()]

    body_all = collections.Counter(body_code(r) for r in res_rows)

    no_rollcall_rows = [r for r in res_rows if r["record_id"] not in idx]
    totals_no_rollcall = sum(1 for r in no_rollcall_rows if has_totals(r))
    neither = len(no_rollcall_rows) - totals_no_rollcall

    def decade(y):
        return (y // 10) * 10
    dec_all = collections.Counter(
        decade(int(r["year"])) for r in res_rows if r["year"].isdigit())
    dec_rec = collections.Counter(
        decade(int(r["year"])) for r in recorded if r["year"].isdigit())
    decades = [{"decade": d, "all": dec_all[d], "recorded": dec_rec.get(d, 0)}
               for d in sorted(dec_all)]

    n_subjects_all = len({r["agenda_subject"].strip() for r in res_rows
                          if r["agenda_subject"].strip()})

    def clean_item(s):
        return s.strip().rstrip(" -").strip()

    # ---- resAll: ALL 6,346 resolutions, lean rows for the Consensus tab ----
    import re
    VT_CODE = {
        "ADOPTED WITHOUT VOTE": "C",
        "RECORDED": "V",
        "NON-RECORDED": "NR",
        "NON-RECORDED, adopted unanimously": "NRU",
        "WITHDRAWN": "WD",
        "NOT CONSIDERED": "NC",
        "NON-RECORDED, no voting information available": "NRX",
        "RECORDED, adopted at a closed meeting": "VC",
    }

    def trim_title(t):
        # strip catalogue boilerplate: "... : resolution / adopted by ..." etc.
        return re.sub(r"\s*:\s*(draft\s+)?(resolution|decision|amendment)s?\s*/.*$",
                      "", t.strip(), flags=re.I).strip()

    def is_amendment(r):
        # two independent catalogue signals; union of both (agree on 717/731)
        return bool(r.get("am_flag") == "1"
                    or re.search(r":\s*amendment", r["title"], re.I)
                    or re.match(r"\s*amendment", r.get("draft", ""), re.I))

    res_all = []
    for r in res_rows:
        if body_code(r) == "GA":
            continue        # the GA file holds recorded votes only, not a full catalogue
        row = {
            "id": r["record_id"], "sym": r["symbol"], "t": trim_title(r["title"]),
            "year": int(r["year"]) if r["year"].isdigit() else None,
            "body": body_code(r),
            "subj": r["agenda_subject"].strip(),
            "vt": VT_CODE.get(r["vote_type"], "O"),
        }
        if not is_amendment(r) and re.search(r"A/HRC/(RES|DEC|PRST)/", r["symbol"]):
            # the draft L. symbol this text was adopted from: the Texts search finds the
            # final text when someone types the draft's symbol
            sess = r["symbol"].split("/")[-2]
            drafts = re.findall(r"A/HRC/(?:S-)?\d+/L\.\d+(?:/Rev\.\d+)?", r["url_draft"] + " " + r["draft"])
            drafts = [d for d in drafts if d.split("/")[2] == sess] or drafts
            if drafts:
                row["dr"] = drafts[0]
        if is_amendment(r):
            row["am"] = 1
            if r.get("amends_draft"):
                row["ad"] = r["amends_draft"]
            if r.get("final_symbol"):
                row["fin"] = r["final_symbol"]
        if r["yes"].isdigit() and (int(r["yes"]) + int(r["no"]) + int(r["abstain"])) > 0:
            row["y"], row["n"], row["a"] = int(r["yes"]), int(r["no"]), int(r["abstain"])
        res_all.append(row)

    res = [{
        "id": r["record_id"], "sym": r["symbol"], "title": r["title"],
        "year": int(r["year"]) if r["year"].isdigit() else None,
        "date": r["date"].strip(),                    # HRC: adoption date from OHCHR's session page where it has one, else 269$a
        **({"cd": r["catalogue_date"]} if r.get("catalogue_date") and r["catalogue_date"] != r["date"] else {}),
        "body": body_code(r),
        "subj": r["agenda_subject"].strip(),          # 991$d controlled subject tag
        "item": clean_item(r["agenda_item_title"]),   # 991$c formal agenda item
        "spon": r["main_sponsors"].strip(),           # 500$a main sponsors
        "mtg": r["meeting"].strip(),                   # 952$a meeting adopted at
        "urlR": r["url_resolution"].strip(),          # 856$u resolution on undocs
        "urlD": r["url_draft"].strip(),                # 856$u draft on undocs
        "y": int(r["yes"]) if r["yes"].isdigit() else None,
        "n": int(r["no"]) if r["no"].isdigit() else None,
        "a": int(r["abstain"]) if r["abstain"].isdigit() else None,
        **({"am": 1} if is_amendment(r) else {}),
        # HRC amendment -> the draft it amended and the final text that draft became
        # (parse_marcxml.link_amendments); an amendment never gets a RES symbol itself
        **({"ad": r["amends_draft"]} if r.get("amends_draft") else {}),
        **({"fin": r["final_symbol"]} if r.get("final_symbol") else {}),
        **({"c": {"y": int(ga_committee[r["record_id"]]["event"]["n_yes"]),
                  "n": int(ga_committee[r["record_id"]]["event"]["n_no"]),
                  "a": int(ga_committee[r["record_id"]]["event"]["n_abstain"]),
                  "sr": ga_committee[r["record_id"]]["event"]["sr_symbol"],
                  "date": ga_committee[r["record_id"]]["event"]["meeting_date"],
                  "am": int(ga_committee[r["record_id"]]["event"]["as_amended"]),
                  **({"igov": ga_committee[r["record_id"]]["event"]["meeting_no"]} if ga_committee[r["record_id"]]["event"].get("source") == "igov" else {})}}
           if r["record_id"] in ga_committee else {}),
        **({"src": r["c3_source"]} if r.get("c3_source") == "agenda" else {}),
        **({"ck": r["ck"]} if r.get("ck") else {}),                 # committee-stage record: amendment / paragraph / motion / draft
    } for r in recorded]
    rec_index = {r["record_id"]: i for i, r in enumerate(recorded)}
    sym_index = {r["symbol"]: i for i, r in enumerate(recorded)}
    for row in res:
        if row.get("fin") in sym_index:
            row["finI"] = sym_index[row["fin"]]                      # the final text was itself a recorded vote
    for i, r in enumerate(recorded):
        if r.get("parent_id") in rec_index:
            res[i]["par"] = rec_index[r["parent_id"]]                # the resolution the committee vote belongs to

    # Cross-organ bridge: the same text often travels between the Council and the
    # Assembly (e.g. "The right to development"). Link a GA resolution to CHR/HRC
    # resolutions whose catalogued title shares most of its words, and vice versa,
    # so a roll-call page can show the other organ's votes on the same subject.
    STOP = {"the", "of", "and", "on", "in", "to", "for", "a", "an", "its", "by", "with", "as", "at",
            "human", "rights", "resolution", "adopted", "general", "assembly", "council", "commission",
            "situation", "question", "report", "reports", "draft", "decision"}
    def title_tokens(t):
        t = re.sub(r"\s*:\s*(draft\s+)?(resolution|decision)s?\s*/.*$", "", t or "", flags=re.I)
        return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 2}
    toks = [title_tokens(r["title"]) for r in recorded]
    ga_idx = [i for i, r in enumerate(recorded) if body_code(r) == "GA" and not is_amendment(r)]
    oh_idx = [i for i, r in enumerate(recorded) if body_code(r) != "GA" and not is_amendment(r)]
    related = collections.defaultdict(list)
    for i in ga_idx:
        a = toks[i]
        if len(a) < 2:
            continue
        for j in oh_idx:
            b = toks[j]
            if len(b) < 2:
                continue
            jac = len(a & b) / len(a | b)
            if jac >= 0.6:
                related[i].append((jac, j))
                related[j].append((jac, i))
    for i, lst in related.items():
        lst.sort(key=lambda x: (-x[0], -(recorded[x[1]]["year"].isdigit() and int(recorded[x[1]]["year"]))))
        res[i]["rel"] = [j for _, j in lst[:8]]
    n_bridged = sum(1 for i in ga_idx if i in related)

    # Third Committee stage roll-calls, same parallel-array shape as `votes`.
    cvotes = {}
    for rid, cv in ga_committee.items():
        ri = idx.get(rid)
        if ri is None:
            continue
        for iso, code in cv["codes"].items():
            cvotes.setdefault(iso, {"r": [], "v": ""})
            cvotes[iso]["r"].append(ri)
            cvotes[iso]["v"] += code

    # per-country vote matrix + latest display name
    votes = {}        # iso3 -> {"r":[resIdx...], "v":"codes"}
    latest_name = {}  # iso3 -> (year, display name)
    raw_names = {}    # iso3 -> {every catalogued spelling}, for subject matching
    res_tally = collections.defaultdict(collections.Counter)  # ri -> Counter(code)
    code_map = {"Y": "Y", "N": "N", "A": "A", ".": ".", "": "-"}
    dropped, excluded = [], []
    for v in vote_rows:
        iso = v["iso3"]
        if not iso:
            dropped.append((v["record_id"], v["symbol"]))   # malformed 967, no country
            continue
        if v["record_id"] not in idx:        # record kept out of the roll-call set
            excluded.append(v["symbol"])     # (PARTIAL_ROLLCALL) — not a data fault
            continue
        ri = idx[v["record_id"]]
        code = code_map.get(v["vote"], "-")
        votes.setdefault(iso, {"r": [], "v": ""})
        votes[iso]["r"].append(ri)
        votes[iso]["v"] += code
        res_tally[ri][code] += 1
        yr = int(v["year"]) if v["year"].isdigit() else 0
        if iso not in latest_name or yr >= latest_name[iso][0]:
            latest_name[iso] = (yr, display_name(iso, v["country"]))
        # Every spelling the catalogue ever used for this state, kept RAW. Subject tags
        # are matched against these, never against display names: shortening SYR to
        # "Syria" for the picker silently dropped "SYRIAN ARAB REPUBLIC" — the exact
        # string the catalogue uses — out of the match set, and re-filed the largest
        # country-situation topic in the data (57 resolutions) as thematic.
        raw_names.setdefault(iso, set()).add(v["country"].strip().upper())

    # reconciliation: roll-call tally (967) vs official totals (996), recorded only
    reconciled, mismatched = 0, 0
    for ri, r in enumerate(recorded):
        if not (r["yes"].isdigit() and r["no"].isdigit() and r["abstain"].isdigit()):
            continue
        t = res_tally[ri]
        if (t["Y"] == int(r["yes"]) and t["N"] == int(r["no"])
                and t["A"] == int(r["abstain"])):
            reconciled += 1
        else:
            mismatched += 1

    # country stats
    countries = []
    for iso, d in sorted(votes.items()):
        codes = d["v"]
        yrs = [res[ri]["year"] for ri in d["r"] if res[ri]["year"]]
        countries.append({
            "iso3": iso,
            "name": latest_name[iso][1],
            "group": ISO2GROUP.get(iso, ""),
            "n": len(codes),
            "y": codes.count("Y"), "no": codes.count("N"), "a": codes.count("A"),
            "absent": codes.count("."), "blank": codes.count("-"),
            "first": min(yrs) if yrs else None,
            "last": max(yrs) if yrs else None,
            **({"hist": 1} if iso in HISTORICAL else {}),
            **({"repBreak": REPRESENTATION_BREAK[iso]} if iso in REPRESENTATION_BREAK else {}),
        })

    # --- subject index (topic chips) with country-situation detection ---
    is_country_subject = country_subject_matcher(raw_names)

    subj_counts = collections.Counter(r["subj"] for r in res if r["subj"])
    subjects = [{"name": s, "n": n, "cs": is_country_subject(s)}
                for s, n in subj_counts.most_common()]

    # guess maps, pruned to states that actually have a roll-call record here
    have = {c["iso3"] for c in countries if not c.get("hist")}
    iso2_map = {a2: a3 for a2, a3 in ISO2_TO_ISO3.items() if a3 in have}
    unmapped = sorted(have - set(iso2_map.values()))
    tz_map = {z: c for z, c in TZ_TO_ISO2.items() if c in iso2_map}

    ga_recorded = [r for r in recorded if body_code(r) == "GA" and not r.get("ck")]
    ga_conly = [r for r in recorded if r.get("ck")]
    ga_sessions = sorted({int(r["session"]) for r in ga_recorded if r.get("session", "").isdigit()})
    ga_meta = {
        "resolutions": len(ga_recorded),
        "votes": sum(1 for v in vote_rows if v["record_id"].startswith("ga")),
        "sessionMin": ga_sessions[0] if ga_sessions else None,
        "sessionMax": ga_sessions[-1] if ga_sessions else None,
        "byDraft": sum(1 for r in ga_recorded if r.get("c3_source") == "draft"),
        "byAgenda": sum(1 for r in ga_recorded if r.get("c3_source") == "agenda"),
        "committee": len(ga_committee),
        "bridged": n_bridged,
        "committeeSessions": sorted({int(cv["event"]["session"]) for cv in ga_committee.values() if cv["codes"]}),
        "committeeTotalsOnly": sum(1 for cv in ga_committee.values() if not cv["codes"]),
        "committeeOnly": len(ga_conly),
        "committeeOnlyByKind": dict(collections.Counter(r["ck"] for r in ga_conly)),
        "committeeOnlyVotes": sum(1 for v in vote_rows if v["record_id"].startswith("gc")),
    }
    # coverage of the summary-record stage: draft-attributed resolutions of the sessions
    # whose records were harvested, and how many of them found their committee roll-call
    sr_sessions = {int(cv["event"]["session"]) for cv in ga_committee.values() if cv["codes"]}
    if sr_sessions:
        eligible = [r for r in ga_recorded if r.get("c3_source") == "draft"
                    and r.get("session", "").isdigit() and min(sr_sessions) <= int(r["session"]) <= max(sr_sessions)]
        ga_meta["committeeCoverage"] = {"eligible": len(eligible),
                                        "matched": sum(1 for r in eligible if ga_committee.get(r["record_id"], {}).get("codes"))}
    payload = {
        "meta": {
            "nResolutions": len(res),
            "nCountries": len(countries),
            "yearMin": min(r["year"] for r in res if r["year"]),
            "yearMax": max(r["year"] for r in res if r["year"]),
            "harvested": harvest_date(),
            "groupLabels": GROUP_LABEL,
            "coverage": {
                "totalResolutions": len(res_rows),
                "recordedResolutions": len(recorded),
                "voteTypes": vote_types,
                "bodyAll": dict(body_all),
                "totalsNoRollcall": totals_no_rollcall,
                "neitherTotalsNorRollcall": neither,
                "decades": decades,
                "nSubjectsAll": n_subjects_all,
                "nSubjectsRecorded": len(subjects),
                "reconciled": reconciled,
                "mismatched": mismatched,
                "ga": ga_meta,
            },
        },
        "res": res,
        "countries": countries,
        "votes": votes,
        "cvotes": cvotes,
        "subjects": subjects,
        "resAll": res_all,
        "iso2": iso2_map,
        "tz": tz_map,
    }

    js = "window.DATA = " + json.dumps(payload, separators=(",", ":"),
                                       ensure_ascii=False) + ";\n"
    (OUT / "data.js").write_text(js, encoding="utf-8")
    size = (OUT / "data.js").stat().st_size
    unassigned = [c["iso3"] for c in countries if not c["group"]]
    print(f"data.js written: {size/1024:.0f} KB")
    print(f"  {len(res)} resolutions, {len(countries)} countries")
    print(f"  GA committee-stage records: {ga_meta['committeeOnly']} {ga_meta['committeeOnlyByKind']}, {ga_meta['committeeOnlyVotes']} State votes")
    print(f"  GA (Third Committee): {ga_meta['resolutions']} resolutions, {ga_meta['votes']} plenary votes, "
          f"{ga_meta['committee']} with a committee-stage roll-call, {n_bridged} linked to a CHR/HRC text by title")
    print(f"  roll-call rows: {sum(c['n'] for c in countries)} of {len(vote_rows)} in CSV")
    print(f"  unassigned to a UN group ({len(unassigned)}): {unassigned}")
    print(f"  locale map: {len(iso2_map)} alpha-2 codes"
          + (f"; NO alpha-2 for {unmapped}" if unmapped else "; every state covered"))
    print(f"  timezone map: {len(tz_map)} zones -> {len(set(tz_map.values()))} states")
    if dropped:
        print(f"  DROPPED {len(dropped)} malformed roll-call row(s) (no iso3): {dropped}")
    if excluded:
        print(f"  EXCLUDED {len(excluded)} row(s) on records held out of the roll-call "
              f"set: {sorted(collections.Counter(excluded).items())}")


if __name__ == "__main__":
    main()
