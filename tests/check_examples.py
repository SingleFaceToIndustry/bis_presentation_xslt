#!/usr/bin/env python3
"""
Test av exempelfilerna mot Stylesheet_BIS-Combined.xsl.

Kör varje fil i examples/ genom stylesheetet och kontrollerar:

  1. Vilka element och attribut i exempelfilen som syns i den genererade HTML:en.
     Varje element/attribut klassas som
       - visas      : värdet syns i utdata
       - indirekt   : värdet syns inte ordagrant, men att ta bort det ändrar utdata
                      (t.ex. en kod som översätts till text, ett belopp som formateras
                      eller ett villkor som styr vad som visas)
       - saknas     : värdet syns inte och utdata blir identisk om det tas bort
       - väntat     : saknas, men sökvägen står i tests/expected_hidden.txt (t.ex. fasta
                      värden som TaxScheme/ID = VAT); räknas inte som fel
  2. Business terms: vilka BT-id som stylesheetsen anropar via LabelName men som saknas
     (eller saknar text) i Headlines-BT_<språk>.xml. Utan post blir ledtexten tom.
  3. Valfritt (--peppol-structure): vilket BT-/tir-id varje saknat element har enligt
     Peppols strukturfiler (structure/syntax i peppol-bis-invoice-3 och poacc-upgrade-3).

Kräver Python 3.8+ och lxml (pip install lxml).

Exempel:
  python tests/check_examples.py
  python tests/check_examples.py --lang en --report tests/rapport.md
  python tests/check_examples.py --peppol-structure ../peppol-bis-invoice-3/structure ../poacc-upgrade-3/structure
  python tests/check_examples.py --output testresultat   # index.html med inbäddade visualiseringar
  python tests/check_examples.py --strict     # exit 1 om något saknas

Exitkod: 0 = inga transformationsfel (och med --strict: inget saknas), 1 = annars.
"""
import argparse
import copy
import fnmatch
import glob
import os
import re
import sys
import time
from collections import OrderedDict, defaultdict

from lxml import etree

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XSL_NS = "http://www.w3.org/1999/XSL/Transform"
NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
PREFIX = {v: k for k, v in NS.items()}
VEFA = "{urn:fdc:difi.no:2017:vefa:structure-1}"
TOKEN = "QZ{:05d}X"


# ---------------------------------------------------------------- transformation

def load_transform(lang):
    """Compile Stylesheet_BIS-Combined.xsl, optionally overriding $lang via an importing wrapper."""
    combined = os.path.join(REPO, "Stylesheet_BIS-Combined.xsl")
    if not lang:
        return etree.XSLT(etree.parse(combined))
    href = "file:///" + combined.replace(os.sep, "/").lstrip("/")
    wrapper = (
        f'<xsl:stylesheet version="1.0" xmlns:xsl="{XSL_NS}">'
        f'<xsl:import href="{href}"/>'
        f"<xsl:variable name=\"lang\" select=\"'{lang}'\"/>"
        "</xsl:stylesheet>"
    )
    base = "file:///" + os.path.join(REPO, "tests", "_lang_wrapper.xsl").replace(os.sep, "/").lstrip("/")
    return etree.XSLT(etree.XML(wrapper.encode(), base_url=base))


def default_lang():
    t = etree.parse(os.path.join(REPO, "user_config.xsl"))
    v = t.find(f"{{{XSL_NS}}}variable[@name='lang']")
    m = re.match(r"^'(.*)'$", (v.get("select") or "").strip()) if v is not None else None
    return m.group(1) if m else "?"


def render_html(transform, doc):
    """Transform and return the generated HTML as a string ('' on failure) and a list of errors."""
    try:
        result = transform(doc)
    except etree.XSLTError as exc:
        return "", [str(exc)]
    errors = [str(e) for e in transform.error_log if e.level_name in ("ERROR", "FATAL")]
    return str(result), errors


def render_text(transform, doc):
    """Transform and return the visible text of the HTML (style/script removed, whitespace collapsed)."""
    try:
        result = transform(doc)
    except etree.XSLTError as exc:
        return "", [str(exc)]
    errors = [str(e) for e in transform.error_log if e.level_name in ("ERROR", "FATAL")]
    root = result.getroot()
    if root is None:
        return str(result), errors
    for el in list(root.iter("style", "script")):
        el.getparent().remove(el)
    text = " ".join(root.itertext()).replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip(), errors


# ---------------------------------------------------------------- example document items

def qname(node):
    q = etree.QName(node)
    p = PREFIX.get(q.namespace)
    return f"{p}:{q.localname}" if p else q.localname


def generic_path(el):
    """/Invoice/cac:InvoiceLine/cbc:Note style path without positions; root without prefix."""
    parts = []
    while el is not None and isinstance(el.tag, str):
        parts.append(qname(el))
        el = el.getparent()
    return "/" + "/".join(reversed(parts))


def elements(root):
    return [el for el in root.iter() if isinstance(el.tag, str)]


def collect_items(root):
    """All leaf elements with text and all (non-namespace) attributes, in document order."""
    items = []
    for idx, el in enumerate(elements(root)):
        for a in el.attrib:
            if a.startswith("{"):
                continue
            items.append(dict(idx=idx, attr=a, value=el.get(a), path=generic_path(el) + "/@" + a))
        if len([c for c in el if isinstance(c.tag, str)]) == 0 and (el.text or "").strip():
            items.append(dict(idx=idx, attr=None, value=el.text.strip(), path=generic_path(el)))
    return items


def locate(doc, item, orig_root=None):
    """Return the node in a deep copy corresponding to item (same position in document order)."""
    return elements(doc.getroot())[item["idx"]]


def number_variants(v):
    """Formatted variants of a decimal number, e.g. 21376.00 -> '21 376.00', '21 376,00'."""
    m = re.fullmatch(r"(-?)(\d+)(?:\.(\d+))?", v)
    if not m:
        return []
    sign, ip, dp = m.groups()
    grouped = "{:,}".format(int(ip)).replace(",", " ")
    out = set()
    for intpart in (ip, grouped):
        if dp is not None:
            out |= {f"{sign}{intpart}.{dp}", f"{sign}{intpart},{dp}"}
        else:
            out.add(f"{sign}{intpart}")
    return sorted(out - {v})


# ---------------------------------------------------------------- coverage of one example

def check_example(path, transform):
    doc = etree.parse(path)
    root = doc.getroot()
    html, _ = render_html(transform, doc)
    base, errors = render_text(transform, doc)
    if errors:
        return dict(file=path, errors=errors, items=[], html=html)
    items = collect_items(root)
    values = defaultdict(int)
    for it in items:
        values[it["value"]] += 1

    # 1) token pass: every value replaced by a unique token in one transformation
    tdoc = copy.deepcopy(doc)
    troot = tdoc.getroot()
    for i, it in enumerate(items):
        node = locate(tdoc, it, root)
        tok = TOKEN.format(i)
        if it["attr"]:
            node.set(it["attr"], tok)
        else:
            node.text = tok
    ttext, _ = render_text(transform, tdoc)
    for i, it in enumerate(items):
        if TOKEN.format(i) in ttext:
            it["status"] = "visas"

    # 2) the original value, when distinctive enough, found in the normal output
    for it in items:
        if "status" in it:
            continue
        v = it["value"]
        if len(v) >= 4 and values[v] == 1 and len(v) <= 200:
            if v in base or any(x in base for x in number_variants(v)):
                it["status"] = "visas"

    # 3) removal test: does removing the element/attribute change the output?
    for it in items:
        if "status" in it:
            continue
        rdoc = copy.deepcopy(doc)
        node = locate(rdoc, it, root)
        if it["attr"]:
            del node.attrib[it["attr"]]
        else:
            node.getparent().remove(node)
        rtext, rerr = render_text(transform, rdoc)
        it["status"] = "indirekt" if (rerr or rtext != base) else "saknas"
    return dict(file=path, errors=[], items=items, html=html)


def load_expected(path):
    """[(glob pattern, reason)] from expected_hidden.txt; '#' starts the reason/comment."""
    rules = []
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                pat, _, reason = line.partition("#")
                if pat.strip():
                    rules.append((pat.strip(), reason.strip()))
    return rules


def expected_reason(path, rules):
    for pat, reason in rules:
        if fnmatch.fnmatchcase(path, pat):
            return reason or pat
    return None


# ---------------------------------------------------------------- business terms

def labelname_ids():
    """BT-ID literals passed to LabelName, per stylesheet file."""
    used = defaultdict(set)
    for f in sorted(glob.glob(os.path.join(REPO, "*.xsl"))):
        t = etree.parse(f)
        for wp in t.iter(f"{{{XSL_NS}}}with-param"):
            if wp.get("name") != "BT-ID":
                continue
            call = wp.getparent()
            if call.tag != f"{{{XSL_NS}}}call-template" or call.get("name") != "LabelName":
                continue
            m = re.fullmatch(r"\s*'([^']*)'\s*", wp.get("select") or "")
            used[m.group(1) if m else "(dynamiskt: " + (wp.get("select") or wp.text or "") + ")"].add(os.path.basename(f))
    return used


def headline_terms():
    """{lang: {id: (TermName, DisplayName or None)}} for every Headlines-BT_<lang>.xml."""
    out = {}
    for f in sorted(glob.glob(os.path.join(REPO, "Headlines-BT_*.xml"))):
        lang = re.search(r"Headlines-BT_(.+)\.xml$", f).group(1)
        terms = {}
        for bt in etree.parse(f).getroot().iter("BusinessTerm"):
            dn = bt.find("DisplayName")
            terms[bt.get("id")] = ((bt.findtext("TermName") or "").strip(), None if dn is None else (dn.text or "").strip())
        out[lang] = terms
    return out


def check_codelists():
    """Code-list files that exist for some language but not for others: {lang: [missing file]}."""
    files = defaultdict(set)
    for f in glob.glob(os.path.join(REPO, "*_*.xml")):
        m = re.match(r"(.+)_([a-z]{2})\.xml$", os.path.basename(f))
        if m and not m.group(1).startswith("Headlines-BT"):
            files[m.group(1)].add(m.group(2))
    langs = sorted(set().union(*files.values())) if files else []
    return {lg: sorted(f"{base}_{lg}.xml" for base, have in files.items() if lg not in have) for lg in langs}


def check_business_terms():
    used = labelname_ids()
    langs = headline_terms()
    result = OrderedDict()
    for lang, terms in langs.items():
        missing, empty = [], []
        for bid in sorted(used, key=sort_key):
            if bid.startswith("(dynamiskt"):
                continue
            if bid not in terms:
                missing.append(bid)
            else:
                term, display = terms[bid]
                # DisplayName present but empty = intentionally no lead text (see README)
                if display is None and not term:
                    empty.append(bid)
        result[lang] = dict(missing=missing, empty=empty)
    return used, result


def sort_key(s):
    m = re.match(r"([A-Za-z-]*?)(\d+)(.*)", s)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (s, 0, "")


# ---------------------------------------------------------------- optional Peppol BT mapping

def peppol_terms(dirs):
    """{generic path without root prefix: 'BT-x, ...'} from vefa structure syntax files."""
    mapping = {}
    for d in dirs:
        for f in glob.glob(os.path.join(d, "**", "*.xml"), recursive=True):
            try:
                root = etree.parse(f).getroot()
            except etree.XMLSyntaxError:
                continue
            if root.tag != f"{VEFA}Structure":
                continue
            base = os.path.dirname(f)
            for inc in list(root.iter(f"{VEFA}Include")):
                part = etree.parse(os.path.join(base, inc.text.strip())).getroot()
                inc.getparent().replace(inc, part)
            docel = root.find(f"{VEFA}Document")
            if docel is None:
                continue
            rterm = docel.findtext(f"{VEFA}Term").strip().split(":")[-1]

            def walk(node, path):
                for ch in node:
                    if ch.tag not in (f"{VEFA}Element", f"{VEFA}Attribute"):
                        continue
                    term = ch.findtext(f"{VEFA}Term").strip()
                    p = f"{path}/@{term}" if ch.tag == f"{VEFA}Attribute" else f"{path}/{term}"
                    bts = [r.text.strip() for r in ch.findall(f"{VEFA}Reference[@type='BUSINESS_TERM']") if r.text]
                    if bts:
                        mapping.setdefault(p, ", ".join(bts))
                    if ch.tag == f"{VEFA}Element":
                        walk(ch, p)
            walk(docel, "/" + rterm)
    return mapping


# ---------------------------------------------------------------- report

def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


HTML_CSS = """
body{font-family:Segoe UI,Helvetica,Arial,sans-serif;margin:24px auto;max-width:1200px;color:#222;padding:0 16px}
h1{font-size:1.6em}h2{margin-top:2em;border-bottom:1px solid #ccc;padding-bottom:4px}h3{margin-top:1.4em}
table{border-collapse:collapse;margin:8px 0}th,td{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top;font-size:.9em}
th{background:#f3f3f2}td.num{text-align:right}code{font-size:.9em;background:#f6f6f6;padding:0 3px}
.ok{color:#2e7d32}.warn{color:#b26a00}.err{color:#c62828;font-weight:bold}
iframe{width:100%;height:900px;border:1px solid #999;background:#fff}
details{margin:8px 0}summary{cursor:pointer;font-weight:600}nav a{margin-right:12px}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="exempelfiler (standard: examples/*.xml)")
    ap.add_argument("--lang", help="språkkod att rendera med (standard: värdet i user_config.xsl)")
    ap.add_argument("--peppol-structure", nargs="+", metavar="DIR",
                    help="kataloger med Peppols strukturfiler, för BT-id på saknade element")
    ap.add_argument("--report", help="skriv rapporten (markdown) till denna fil")
    ap.add_argument("--output", metavar="DIR",
                    help="skriv index.html (rapport med inbäddade visualiseringar), rapport.md och "
                         "visualiseringarna (html/<exempel>.html) till denna katalog")
    ap.add_argument("--strict", action="store_true", help="exit 1 om något element eller BT saknas")
    ap.add_argument("--expected", default=os.path.join(REPO, "tests", "expected_hidden.txt"),
                    help="fil med sökvägsmönster som får saknas (standard: tests/expected_hidden.txt)")
    args = ap.parse_args()

    files = args.files or sorted(glob.glob(os.path.join(REPO, "examples", "*.xml")))
    lang = args.lang or default_lang()
    transform = load_transform(args.lang)
    bt_map = peppol_terms(args.peppol_structure) if args.peppol_structure else {}
    expected = load_expected(args.expected)
    run_time = time.strftime('%Y-%m-%d %H:%M')

    # ------------------------------------------------------------ collect results
    failed = False
    any_missing = False
    results = []
    for f in files:
        t0 = time.time()
        res = check_example(f, transform)
        res["name"] = os.path.basename(f)
        res["html_name"] = os.path.splitext(res["name"])[0] + ".html"
        if res["errors"]:
            failed = True
            print(f"{res['name']}: TRANSFORMATIONSFEL", file=sys.stderr)
            results.append(res)
            continue
        items = res["items"]
        for i in items:
            if i["status"] == "saknas":
                r = expected_reason(i["path"], expected)
                if r:
                    i["status"], i["reason"] = "väntat", r
        cnt = {s: sum(1 for i in items if i["status"] == s) for s in ("visas", "indirekt", "saknas", "väntat")}
        relevant = len(items) - cnt["väntat"]
        res["cnt"] = cnt
        res["pct"] = 100.0 * (cnt["visas"] + cnt["indirekt"]) / relevant if relevant else 100.0
        missing = OrderedDict()
        for i in items:
            if i["status"] == "saknas":
                missing.setdefault(i["path"], []).append(i["value"])
        res["missing"] = missing
        if missing:
            any_missing = True
        results.append(res)
        print(f"{res['name']}: {len(items)} st, visas {cnt['visas']}, indirekt {cnt['indirekt']}, "
              f"väntat {cnt['väntat']}, saknas {cnt['saknas']} ({time.time() - t0:.1f} s)", file=sys.stderr)

    used, bt = check_business_terms()
    n_used = len([u for u in used if not u.startswith("(")])
    dyn = [u for u in used if u.startswith("(")]
    codelists = check_codelists()
    for r in bt.values():
        if r["missing"] or r["empty"]:
            any_missing = True
    if any(codelists.values()):
        any_missing = True

    def short(v):
        return v if len(v) <= 60 else v[:57] + "..."

    # ------------------------------------------------------------ markdown
    out = []
    w = out.append
    w("# Test av exempelfiler mot Stylesheet_BIS-Combined.xsl\n")
    w(f"Språk: `{lang}`. Körd {run_time}.\n")
    w("Klassning: **visas** = värdet syns i utdata; **indirekt** = syns inte ordagrant men påverkar utdata "
      "(kod som översätts, formaterat belopp, villkor); **saknas** = syns inte och påverkar inte utdata; "
      "**väntat** = saknas men står i `tests/expected_hidden.txt`.\n")
    if args.output:
        w("Visualiseringarna finns i `index.html` och i katalogen `html/` bredvid den här rapporten.\n")
    w("## Element och attribut\n")
    w("Täckning = (visas + indirekt) / (totalt − väntat).\n")
    w("| Fil | Totalt | Visas | Indirekt | Väntat | Saknas | Täckning |" + (" Visualisering |" if args.output else "")
      + "\n|---|---|---|---|---|---|---|" + ("---|" if args.output else ""))
    for res in results:
        link = f" [{res['html_name']}](html/{res['html_name']}) |" if args.output and res["html"] else (" |" if args.output else "")
        if res["errors"]:
            w(f"| {res['name']} | TRANSFORMATIONSFEL | | | | | |" + link)
        else:
            c = res["cnt"]
            w(f"| {res['name']} | {len(res['items'])} | {c['visas']} | {c['indirekt']} | {c['väntat']} | "
              f"{c['saknas']} | {res['pct']:.0f} % |" + link)
    for res in results:
        if res["errors"]:
            w(f"\n## {res['name']}\n\nTransformationsfel:\n\n" + "\n".join(f"- {e}" for e in res["errors"]))
        elif res["missing"]:
            w(f"\n## {res['name']} – saknas i utdata ({res['cnt']['saknas']} st, {len(res['missing'])} unika sökvägar)\n")
            w("| Sökväg | BT | Exempelvärde | Antal |\n|---|---|---|---|" if bt_map else
              "| Sökväg | Exempelvärde | Antal |\n|---|---|---|")
            for p, vals in res["missing"].items():
                v = short(vals[0]).replace("|", "\\|")
                w(f"| `{p}` | {bt_map.get(p, '')} | {v} | {len(vals)} |" if bt_map else f"| `{p}` | {v} | {len(vals)} |")
    w("\n## Business terms (ledtexter)\n")
    w(f"Stylesheetsen anropar LabelName med {n_used} olika BT-id. "
      "Ett id som saknas i Headlines-BT_<språk>.xml ger tom ledtext (ingen fallback). "
      "Tom TermName utan DisplayName räknas också som saknad; tom DisplayName är avsiktligt och räknas inte.\n")
    if dyn:
        w("Dynamiska anrop som inte kan kontrolleras statiskt: " + ", ".join(f"`{d}`" for d in dyn) + "\n")
    w("| Språk | Saknas | Tom text |\n|---|---|---|")
    for lg, r in bt.items():
        w(f"| {lg} | {len(r['missing'])} | {len(r['empty'])} |")
    for lg, r in bt.items():
        if r["missing"] or r["empty"]:
            w(f"\n### {lg}\n")
            for bid in r["missing"]:
                w(f"- saknas: `{bid}` (används i {', '.join(sorted(used[bid]))})")
            for bid in r["empty"]:
                w(f"- tom text: `{bid}` (används i {', '.join(sorted(used[bid]))})")
    w("\n## Kodlistor per språk\n")
    w("Kodlistfiler som finns för något språk men saknas för ett annat. En saknad fil som stylesheetet läser "
      "med document() gör att transformationen avbryts för det språket.\n")
    w("| Språk | Saknade filer |\n|---|---|")
    for lg, miss in codelists.items():
        w(f"| {lg} | {', '.join(miss) if miss else '–'} |")
    report = "\n".join(out) + "\n"

    # ------------------------------------------------------------ html (index + visualisations)
    if args.output:
        html_dir = os.path.join(args.output, "html")
        os.makedirs(html_dir, exist_ok=True)
        for res in results:
            if res["html"]:
                with open(os.path.join(html_dir, res["html_name"]), "w", encoding="utf-8") as fh:
                    fh.write(res["html"])
        h = []
        a = h.append
        a(f"<!DOCTYPE html><html lang='sv'><head><meta charset='utf-8'><title>Test av exempelfiler ({esc(lang)})</title>"
          f"<style>{HTML_CSS}</style></head><body>")
        a(f"<h1>Test av exempelfiler mot Stylesheet_BIS-Combined.xsl</h1><p>Språk: <code>{esc(lang)}</code>. Körd {esc(run_time)}.</p>")
        a("<p><b>visas</b> = värdet syns i utdata; <b>indirekt</b> = syns inte ordagrant men påverkar utdata; "
          "<b>saknas</b> = syns inte och påverkar inte utdata; <b>väntat</b> = saknas men står i "
          "<code>tests/expected_hidden.txt</code>. Täckning = (visas + indirekt) / (totalt − väntat).</p>")
        a("<nav>" + "".join(f"<a href='#{esc(r['name'])}'>{esc(r['name'])}</a>" for r in results)
          + "<a href='#bt'>Business terms</a><a href='#kodlistor'>Kodlistor</a></nav>")
        a("<h2>Sammanfattning</h2><table><tr><th>Fil</th><th>Totalt</th><th>Visas</th><th>Indirekt</th>"
          "<th>Väntat</th><th>Saknas</th><th>Täckning</th></tr>")
        for res in results:
            if res["errors"]:
                a(f"<tr><td><a href='#{esc(res['name'])}'>{esc(res['name'])}</a></td><td colspan='6' class='err'>TRANSFORMATIONSFEL</td></tr>")
            else:
                c = res["cnt"]
                cls = "ok" if c["saknas"] == 0 else "warn"
                a(f"<tr><td><a href='#{esc(res['name'])}'>{esc(res['name'])}</a></td><td class='num'>{len(res['items'])}</td>"
                  f"<td class='num'>{c['visas']}</td><td class='num'>{c['indirekt']}</td><td class='num'>{c['väntat']}</td>"
                  f"<td class='num {cls}'>{c['saknas']}</td><td class='num'>{res['pct']:.0f} %</td></tr>")
        a("</table>")
        for res in results:
            a(f"<h2 id='{esc(res['name'])}'>{esc(res['name'])}</h2>")
            if res["errors"]:
                a("<p class='err'>Transformationsfel:</p><ul>" + "".join(f"<li>{esc(e)}</li>" for e in res["errors"]) + "</ul>")
            else:
                c = res["cnt"]
                a(f"<p>{len(res['items'])} element/attribut: visas {c['visas']}, indirekt {c['indirekt']}, "
                  f"väntat {c['väntat']}, <span class='{'ok' if c['saknas'] == 0 else 'warn'}'>saknas {c['saknas']}</span>.</p>")
                if res["missing"]:
                    a(f"<details open><summary>Saknas i utdata ({len(res['missing'])} unika sökvägar)</summary><table><tr><th>Sökväg</th>"
                      + ("<th>BT</th>" if bt_map else "") + "<th>Exempelvärde</th><th>Antal</th></tr>")
                    for p, vals in res["missing"].items():
                        a(f"<tr><td><code>{esc(p)}</code></td>" + (f"<td>{esc(bt_map.get(p, ''))}</td>" if bt_map else "")
                          + f"<td>{esc(short(vals[0]))}</td><td class='num'>{len(vals)}</td></tr>")
                    a("</table></details>")
                exp = [i for i in res["items"] if i["status"] == "väntat"]
                if exp:
                    a(f"<details><summary>Väntat dolda ({len(exp)})</summary><table><tr><th>Sökväg</th><th>Skäl</th></tr>"
                      + "".join(f"<tr><td><code>{esc(i['path'])}</code></td><td>{esc(i.get('reason', ''))}</td></tr>"
                                for i in exp) + "</table></details>")
            if res["html"]:
                a(f"<h3>Visualisering</h3><p><a href='html/{esc(res['html_name'])}' target='_blank'>Öppna i eget fönster</a></p>"
                  f"<iframe src='html/{esc(res['html_name'])}' title='{esc(res['name'])}' loading='lazy'></iframe>")
        a(f"<h2 id='bt'>Business terms (ledtexter)</h2><p>Stylesheetsen anropar LabelName med {n_used} olika BT-id. "
          "Ett id som saknas i Headlines-BT_&lt;språk&gt;.xml ger tom ledtext.</p>"
          "<table><tr><th>Språk</th><th>Saknas</th><th>Tom text</th></tr>")
        for lg, r in bt.items():
            a(f"<tr><td>{esc(lg)}</td><td class='num'>{len(r['missing'])}</td><td class='num'>{len(r['empty'])}</td></tr>")
        a("</table>")
        for lg, r in bt.items():
            if r["missing"] or r["empty"]:
                a(f"<h3>{esc(lg)}</h3><ul>"
                  + "".join(f"<li>saknas: <code>{esc(b)}</code> ({esc(', '.join(sorted(used[b])))})</li>" for b in r["missing"])
                  + "".join(f"<li>tom text: <code>{esc(b)}</code> ({esc(', '.join(sorted(used[b])))})</li>" for b in r["empty"])
                  + "</ul>")
        a("<h2 id='kodlistor'>Kodlistor per språk</h2><table><tr><th>Språk</th><th>Saknade filer</th></tr>"
          + "".join(f"<tr><td>{esc(lg)}</td><td>{esc(', '.join(m)) if m else '–'}</td></tr>" for lg, m in codelists.items())
          + "</table></body></html>")
        with open(os.path.join(args.output, "index.html"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(h))
        with open(os.path.join(args.output, "rapport.md"), "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"Resultat skrivet till {os.path.join(args.output, 'index.html')}", file=sys.stderr)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"Rapport skriven till {args.report}", file=sys.stderr)
    if not args.report and not args.output:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(report)
    sys.exit(1 if failed or (args.strict and any_missing) else 0)


if __name__ == "__main__":
    main()
