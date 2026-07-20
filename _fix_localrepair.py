import os, sys, json
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

MYCASE = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"

JS_OPTS = """() => {
  const s=document.querySelector('#caseDataType');
  return {val: s? s.value : null, opts: s? Array.from(s.options).map(o=>({v:o.value,t:(o.text||'').trim()})):[]};
}"""

JS_LIST = r"""
async ({caseType, page, cdt, newCaseType}) => new Promise(resolve => {
  let done=false; const fin=v=>{if(!done){done=true;resolve(v)}};
  setTimeout(()=>fin({success:false,error:'timeout'}),30000);
  $.ajax({type:'POST', url:'../UserCenter/GetCasePageList',
    data:{CaseType:caseType, ShowCaseStatus:'', NwStatus:'', Keyword:'', CustomerName:'',
          CustomerEmail:'', BatchNumber:'', CreateTimeBegin:'', CreateTimeEnd:'', SN:'',
          IsCancelCase:'', pageIndex:page, pageSize:20,
          CaseDataType:cdt, AgentName:'', NewCaseType:(newCaseType||'')},
    cache:false, success:r=>fin(r), error:(x,s,e)=>fin({success:false,error:String(e||s)})});
})
"""

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        S.SESSION_DIR, headless=True, viewport={"width": 1400, "height": 900})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(MYCASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    if "login" in pg.url.lower():
        S.login(pg); pg.goto(MYCASE, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2500)
    pg.wait_for_function("typeof window.jQuery !== 'undefined'", timeout=20000)

    opts = pg.evaluate(JS_OPTS)
    print("caseDataType actual:", opts["val"])
    print("opciones:", json.dumps(opts["opts"], ensure_ascii=False))

    candidatos = []
    for o in opts["opts"]:
        candidatos.append(o["v"])
    for extra in ["", "0", "1", "MyCase"]:
        if extra not in candidatos:
            candidatos.append(extra)

    print("\n--- dd=98 (New Local Repair) con distintos CaseDataType ---")
    for cdt in candidatos:
        r = pg.evaluate(JS_LIST, {"caseType": "98", "page": 1, "cdt": cdt, "newCaseType": ""})
        if not (r and r.get("success")):
            print(f"  CaseDataType={cdt!r}: error {r.get('error') if r else '?'}")
            continue
        rows = r.get("rows", [])
        first = rows[0] if rows else {}
        print(f"  CaseDataType={cdt!r:8} total={r.get('total')} agentType={r.get('agentType')!r} "
              f"firstAgent={first.get('AGENTNAME','')!r} firstCase={first.get('CASENO','')!r}")

    ctx.close()
