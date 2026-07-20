"""
Scraper de CASOS (My Case) — Technical Support + New Local Repair.
==================================================================
Extrae info de TEXTO (sin multimedia) de dos pestañas, entrando caso por caso:
  · Technical Support (CaseType=2)  -> detalle CaseInfo
  · New Local Repair  (CaseType=98) -> detalle LocalRepairInfo
Filtra a "My Case" (CaseDataType=0). Genera un Excel con 2 hojas + Errores.

Robustez (igual que el de repuestos): timeouts en todo, try/except por caso,
watchdog anti-estancamiento, checkpoint/reanudación, incidencias con '*'.

Salida: output/casos/casos_info.xlsx  (hojas: Technical Support, New Local Repair, Errores)
        output/casos/errores.txt
Uso:    python dji_cases_scraper.py [max_casos_por_pestaña]
"""
import os, sys, re, json, math, time, threading, datetime
import pandas as pd
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S   # reutiliza login robusto + config

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OUT_DIR = os.path.abspath(os.path.join("output", "casos"))
EXCEL_PATH = os.path.join(OUT_DIR, "casos_info.xlsx")
CKPT_PATH = os.path.join(OUT_DIR, "checkpoint.json")
ERR_PATH = os.path.join(OUT_DIR, "errores.txt")
DONE_FLAG = os.path.join(OUT_DIR, "DONE.flag")

MYCASE = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"
DET_BASE = "https://dealersystem-abroad.dji.com/en/UserCenter/"

PAGE_SIZE = 50
DETAIL_WAIT = 1800     # ms de espera tras cargar un detalle
SAVE_EVERY = 15
WATCHDOG_S = int(os.environ.get("DJI_WATCHDOG", "900"))
MAX_PER_TAB = int(sys.argv[1]) if len(sys.argv) > 1 else None

TABS = [
    {"key": "Technical Support", "caseType": "2", "detail": "CaseInfo",
     "labels": ["Case Type", "Dealer Contact Person", "Created Date", "Case Description"]},
    {"key": "New Local Repair", "caseType": "98", "detail": "LocalRepairInfo",
     "labels": ["Case Type", "Product", "Craft/Camera SN", "Receipt Date Of The Defective Items",
                "Customer Name", "Telephone", "Customer Email", "Created Date",
                "Dealer Contact Person", "Engineer", "Case Description"]},
]

COLS = {
    "Technical Support": ["Caso", "Case Type", "Producto", "SN", "Customer Name", "Customer Email",
                          "Telephone", "Status", "Created Date", "Dealer Contact Person",
                          "Case Description", "Incidencias"],
    "New Local Repair": ["Caso", "Tipo (Garantía)", "Producto", "Craft/Camera SN", "Customer Name",
                         "Customer Email", "Telephone", "Status", "Created Date", "Receipt Date",
                         "Dealer Contact Person", "Engineer", "Case Description", "Incidencias"],
}


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


# ── Watchdog ─────────────────────────────────────────────────────────────
_last = [time.time()]
_stop = [False]


def beat():
    _last[0] = time.time()


def _watchdog():
    while not _stop[0]:
        time.sleep(10)
        if time.time() - _last[0] > WATCHDOG_S:
            log(f"🚨 WATCHDOG: {int(time.time()-_last[0])}s sin progreso → salida (reanudable).")
            os._exit(2)


_NOARG = object()


def safe_eval(pg, js, arg=_NOARG, default=None, what=""):
    try:
        return pg.evaluate(js) if arg is _NOARG else pg.evaluate(js, arg)
    except Exception as e:
        log(f"⚠️  evaluate falló ({what}): {str(e)[:100]}")
        return default


# ── JS ───────────────────────────────────────────────────────────────────
JS_LIST = r"""
async ({caseType, page, pageSize}) => new Promise(resolve => {
  let done=false; const fin=v=>{if(!done){done=true;resolve(v)}};
  setTimeout(()=>fin({success:false,error:'js_timeout'}),40000);
  $.ajax({type:'POST', url:'../UserCenter/GetCasePageList',
    data:{CaseType:caseType, ShowCaseStatus:'', NwStatus:'', Keyword:'', CustomerName:'',
          CustomerEmail:'', BatchNumber:'', CreateTimeBegin:'', CreateTimeEnd:'', SN:'',
          IsCancelCase:'', pageIndex:page, pageSize:pageSize, CaseDataType:'0',
          AgentName:'', NewCaseType:''},
    cache:false, timeout:30000,
    success:r=>fin(r), error:(x,s,e)=>fin({success:false,error:String(e||s)})});
})
"""

JS_EXTRACT = r"""
(labels) => {
  const norm = s => (s||'').trim().replace(/\s+/g,' ').replace(/:$/,'').trim();
  const isLabel = (v) => { const n = norm(v); return labels.some(L => n === L || n.startsWith(L + ':')); };
  const nodes = Array.from(document.querySelectorAll('td,th,div,span,label,dt,dd,p,b,strong'));
  const getVal = (label) => {
    let t = nodes.find(el => el.children.length===0 && norm(el.innerText)===label);
    if (!t) t = nodes.find(el => el.children.length===0 &&
        norm(el.innerText).replace(/[：:]/g,'')===label);
    if (t) {
      const td = t.closest('td,th');
      let cand = td && td.nextElementSibling ? (td.nextElementSibling.innerText||'').trim() : '';
      if (cand && !isLabel(cand)) return cand;
      cand = t.nextElementSibling ? (t.nextElementSibling.innerText||'').trim() : '';
      if (cand && !isLabel(cand)) return cand;
    }
    return null;
  };
  const out = {};
  for (const l of labels) out[l] = getVal(l);

  // SN sin enmascarar desde la tabla "Returned Items List / SN" (casos CAS)
  let snTable = '';
  for (const tbl of document.querySelectorAll('table')) {
    const hr = tbl.querySelector('tr');
    if (!hr) continue;
    const hs = Array.from(hr.querySelectorAll('th,td')).map(e => norm(e.innerText));
    const snIdx = hs.indexOf('SN');
    const itIdx = hs.findIndex(h => /Returned Items/i.test(h));
    if (snIdx >= 0 && itIdx >= 0) {
      for (const r of Array.from(tbl.querySelectorAll('tr')).slice(1)) {
        const c = r.querySelectorAll('td');
        if (c.length > snIdx) { const v = (c[snIdx].innerText||'').trim(); if (v) { snTable = v; break; } }
      }
      if (snTable) break;
    }
  }
  out['__SN_TABLE__'] = snTable;
  return out;
}
"""


# ── Helpers ──────────────────────────────────────────────────────────────
def fmt_date(v):
    if not v:
        return ""
    m = re.search(r"/Date\((\d+)", str(v))
    if m:
        try:
            return datetime.datetime.utcfromtimestamp(int(m.group(1)) / 1000).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return ""
    return str(v)


def clean(s):
    return (str(s).strip() if s not in (None, "undefined") else "")


def first_token(s):
    s = clean(s)
    return s.split()[0] if s else ""


def sn_from_desc(desc):
    m = re.search(r"(?:S\s*/?\s*N|SERIE|SERIAL\s*NUMBER|SERIAL|IMEI)\s*[:：#]?\s*([A-Za-z0-9]{8,})",
                  clean(desc), re.I)
    return m.group(1) if m else ""


def ensure_mycase(pg):
    for attempt in range(1, 4):
        try:
            pg.goto(MYCASE, wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass
        pg.wait_for_timeout(2000)
        if "login" in pg.url.lower():
            log(f"🔐 Login (intento {attempt}/3)...")
            log("   Login: " + ("OK" if S.login(pg) else "FALLÓ"))
            continue
        try:
            pg.wait_for_function("typeof window.jQuery !== 'undefined'", timeout=20000)
            return True
        except Exception:
            log(f"⚠️  MyCase sin jQuery (intento {attempt}/3)...")
    return False


def fetch_list(pg, caseType, page):
    return safe_eval(pg, JS_LIST, {"caseType": caseType, "page": page, "pageSize": PAGE_SIZE},
                     default=None, what=f"GetCasePageList p{page}")


def enumerate_list(pg, caseType):
    rows, agentType, total = [], "0", 0
    r = None
    for tries in range(3):
        r = fetch_list(pg, caseType, 1)
        if r and r.get("success"):
            break
        log(f"   ↻ recuperando MyCase ({tries+1}/3)...")
        ensure_mycase(pg)
    if not (r and r.get("success")):
        return [], "0", -1
    total = int(r.get("total", 0))
    agentType = str(r.get("agentType", "0"))
    rows += r.get("rows", [])
    n_pages = max(1, math.ceil(total / PAGE_SIZE))
    for p in range(2, n_pages + 1):
        rr = fetch_list(pg, caseType, p)
        if rr and rr.get("success"):
            rows += rr.get("rows", [])
        else:
            log(f"   ⚠️  listado pág {p}/{n_pages} falló (se reintenta una vez)")
            rr = fetch_list(pg, caseType, p)
            if rr and rr.get("success"):
                rows += rr.get("rows", [])
        beat()
    return rows, agentType, total


def extract_detail(pg, url, labels):
    pg.goto(url, wait_until="domcontentloaded", timeout=30000)
    pg.wait_for_timeout(DETAIL_WAIT)
    low = pg.url.lower()
    if "notauthority" in low or "login" in low:
        raise RuntimeError("no autorizado / sesión")
    return safe_eval(pg, JS_EXTRACT, labels, default={}, what="detalle") or {}


def build_tech(L, D):
    sn = clean(D.get("__SN_TABLE__")) or sn_from_desc(D.get("Case Description")) or clean(L.get("SN"))
    return {
        "Caso": clean(L.get("CASENO")),
        "Case Type": clean(D.get("Case Type")) or clean(L.get("CaseTypeName")),
        "Producto": clean(L.get("NAMEEN")),
        "SN": sn,
        "Customer Name": clean(L.get("CUSTOMERNAME")),
        "Customer Email": clean(L.get("CUSTOMEREMAIL")),
        "Telephone": clean(L.get("TELEPHONE")) or clean(L.get("CUSTOMERTEL")),
        "Status": clean(L.get("CaseStatusName")) or clean(L.get("LocalStatusName")),
        "Created Date": clean(D.get("Created Date")) or fmt_date(L.get("CREATETIME")),
        "Dealer Contact Person": clean(D.get("Dealer Contact Person")),
        "Case Description": clean(D.get("Case Description")),
        "Incidencias": "",
    }


def build_local(L, D):
    return {
        "Caso": clean(L.get("CASENO")),
        "Tipo (Garantía)": clean(L.get("CaseTypeName")) or clean(D.get("Case Type")),
        "Producto": clean(D.get("Product")) or clean(L.get("NAMEEN")),
        "Craft/Camera SN": first_token(D.get("Craft/Camera SN")) or clean(L.get("SN")),
        "Customer Name": clean(D.get("Customer Name")) or clean(L.get("CUSTOMERNAME")),
        "Customer Email": clean(D.get("Customer Email")) or clean(L.get("CUSTOMEREMAIL")),
        "Telephone": clean(D.get("Telephone")),
        "Status": clean(L.get("CaseStatusName")),
        "Created Date": clean(D.get("Created Date")) or fmt_date(L.get("CREATETIME")),
        "Receipt Date": clean(D.get("Receipt Date Of The Defective Items")),
        "Dealer Contact Person": clean(D.get("Dealer Contact Person")),
        "Engineer": clean(D.get("Engineer")) or clean(L.get("EngineerName")),
        "Case Description": clean(D.get("Case Description")),
        "Incidencias": "",
    }


BUILDERS = {"Technical Support": build_tech, "New Local Repair": build_local}


# ── Persistencia ─────────────────────────────────────────────────────────
def load_ckpt():
    if os.path.exists(CKPT_PATH):
        try:
            d = json.load(open(CKPT_PATH, encoding="utf-8"))
            return d.get("data", {}), d.get("errores", []), set(d.get("done_tabs", []))
        except Exception:
            pass
    return {}, [], set()


def save_ckpt(data, errores, done_tabs):
    try:
        tmp = CKPT_PATH + ".bak"
        json.dump({"data": data, "errores": errores, "done_tabs": sorted(done_tabs)},
                  open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, CKPT_PATH)
    except Exception as e:
        log(f"⚠️  checkpoint no guardado: {str(e)[:70]}")


def write_excel(data, errores):
    try:
        tmp = EXCEL_PATH[:-5] + "._tmp.xlsx"
        with pd.ExcelWriter(tmp, engine="openpyxl") as xw:
            for key in ("Technical Support", "New Local Repair"):
                df = pd.DataFrame(data.get(key, []), columns=COLS[key])
                df.to_excel(xw, sheet_name=key, index=False)
            df_err = pd.DataFrame(errores, columns=["caso", "tipo", "detalle"]) if errores \
                else pd.DataFrame(columns=["caso", "tipo", "detalle"])
            df_err.rename(columns={"caso": "Caso", "tipo": "Tipo", "detalle": "Detalle"}).to_excel(
                xw, sheet_name="Errores", index=False)
        os.replace(tmp, EXCEL_PATH)
    except Exception as e:
        log(f"⚠️  Excel no escrito (reintento luego): {str(e)[:80]}")


def write_err_txt(errores):
    try:
        with open(ERR_PATH, "w", encoding="utf-8") as f:
            f.write(f"Incidencias casos — {time.strftime('%Y-%m-%d %H:%M:%S')} — total {len(errores)}\n")
            for e in errores:
                f.write(f"* [{e.get('tipo','')}] {e.get('caso','')}: {e.get('detalle','')}\n")
    except Exception:
        pass


# ── Main ─────────────────────────────────────────────────────────────────
def process_tab(pg, tab, data, errores):
    key, caseType, detail, labels = tab["key"], tab["caseType"], tab["detail"], tab["labels"]
    builder = BUILDERS[key]
    data.setdefault(key, [])
    done = {r["Caso"] for r in data[key]}

    if not ensure_mycase(pg):
        log(f"  ❌ {key}: no se pudo abrir MyCase.")
        return False
    rows, agentType, total = enumerate_list(pg, caseType)
    if total < 0:
        log(f"  ❌ {key}: no se pudo listar.")
        return False
    log(f"  📋 {key}: {total} casos (listados {len(rows)}). Ya hechos: {len(done)}")
    if MAX_PER_TAB:
        rows = rows[:MAX_PER_TAB]
        log(f"     (limitado a {len(rows)} para esta corrida)")

    for i, L in enumerate(rows, 1):
        caseno = clean(L.get("CASENO"))
        if not caseno or caseno in done:
            continue
        beat()
        url = f"{DET_BASE}{detail}?hideBack=1&CASEID={caseno}&Type={agentType}"
        try:
            D = extract_detail(pg, url, labels)
            row = builder(L, D)
        except Exception as e:
            row = builder(L, {})
            row["Incidencias"] = "* detalle falló: " + str(e)[:60]
            errores.append({"caso": caseno, "tipo": "detalle_fallo", "detalle": str(e)[:90]})
        data[key].append(row)
        done.add(caseno)
        if len(data[key]) % SAVE_EVERY == 0:
            save_ckpt(data, errores, set())
            write_excel(data, errores)
            log(f"     {key}: {len(data[key])} casos procesados...")
    log(f"  ✔ {key}: {len(data[key])} casos en total.")
    return True


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    data, errores, done_tabs = load_ckpt()
    if data:
        log(f"↻ Reanudando: " + ", ".join(f"{k}={len(v)}" for k, v in data.items()) +
            f" | {len(errores)} incidencias | tabs hechas={sorted(done_tabs)}")

    threading.Thread(target=_watchdog, daemon=True).start()
    log(f"🛡  Watchdog activo ({WATCHDOG_S}s).")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            S.SESSION_DIR, headless=True, viewport={"width": 1400, "height": 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        for tab in TABS:
            if tab["key"] in done_tabs:
                log(f"  {tab['key']}: pestaña ya completa, saltando.")
                continue
            log(f"▶ Procesando pestaña: {tab['key']}")
            try:
                ok = process_tab(pg, tab, data, errores)
            except Exception as e:
                log(f"  ⚠️  {tab['key']} excepción: {str(e)[:100]} → continuo")
                errores.append({"caso": "-", "tipo": "excepcion_tab", "detalle": f"{tab['key']}: {str(e)[:80]}"})
                ok = False
            if ok and not MAX_PER_TAB:
                done_tabs.add(tab["key"])
            save_ckpt(data, errores, done_tabs)
            write_excel(data, errores)
            write_err_txt(errores)

        if MAX_PER_TAB is None and all(t["key"] in done_tabs for t in TABS):
            try:
                open(DONE_FLAG, "w", encoding="utf-8").write(time.strftime("%Y-%m-%d %H:%M:%S"))
                log("🏁 DONE.flag escrito.")
            except Exception:
                pass

        _stop[0] = True
        ctx.close()

    write_excel(data, errores)
    write_err_txt(errores)
    log("=" * 60)
    for k in ("Technical Support", "New Local Repair"):
        log(f"   {k}: {len(data.get(k, []))} casos")
    log(f"   Incidencias: {len(errores)}")
    log(f"   Excel: {EXCEL_PATH}")
    log("=" * 60)


if __name__ == "__main__":
    main()
