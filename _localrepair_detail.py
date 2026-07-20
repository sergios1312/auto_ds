import os, sys, json
from playwright.sync_api import sync_playwright
import dji_accessories_scraper as S

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OUT = os.path.abspath("output")
MYCASE = "https://dealersystem-abroad.dji.com/en/UserCenter/MyCase"
BASE = "https://dealersystem-abroad.dji.com/en/UserCenter/"

JS_LIST = r"""
async ({page}) => new Promise(resolve => {
  let done=false; const fin=v=>{if(!done){done=true;resolve(v)}};
  setTimeout(()=>fin({success:false,error:'timeout'}),30000);
  $.ajax({type:'POST', url:'../UserCenter/GetCasePageList',
    data:{CaseType:'98', ShowCaseStatus:'', NwStatus:'', Keyword:'', CustomerName:'',
          CustomerEmail:'', BatchNumber:'', CreateTimeBegin:'', CreateTimeEnd:'', SN:'',
          IsCancelCase:'', pageIndex:page, pageSize:20, CaseDataType:'0', AgentName:'', NewCaseType:''},
    cache:false, success:r=>fin(r), error:(x,s,e)=>fin({success:false,error:String(e||s)})});
})
"""

JS_DETAIL = r"""
() => {
  const out = [];
  document.querySelectorAll('tr').forEach(tr => {
    const c = tr.querySelectorAll('td, th');
    for (let i=0; i+1 < c.length; i+=2) {
      const k=(c[i].innerText||'').trim().replace(/\s+/g,' ');
      const v=(c[i+1].innerText||'').trim().replace(/\s+/g,' ');
      if (k && k.length<60) out.push([k, v.slice(0,140)]);
    }
  });
  return {title:document.title, url:location.href, fields:out,
          textLen: document.body?document.body.innerText.length:0};
}
"""

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        S.SESSION_DIR, headless=True, viewport={"width": 1500, "height": 1000})
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(MYCASE, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    if "login" in pg.url.lower():
        S.login(pg); pg.goto(MYCASE, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2500)
    pg.wait_for_function("typeof window.jQuery !== 'undefined'", timeout=20000)

    res = pg.evaluate(JS_LIST, {"page": 1})
    rows = res.get("rows", [])
    print("total:", res.get("total"), "| agentType:", res.get("agentType"), "| en pág1:", len(rows))
    r0 = rows[0]
    print("\nFila listado (claves):", list(r0.keys()))
    print("Ejemplo:", json.dumps({k: r0[k] for k in list(r0.keys())}, ensure_ascii=False)[:900])

    caseno = r0.get("CASENO")
    url = f"{BASE}LocalRepairInfo?hideBack=1&CASEID={caseno}&Type=0"
    print(f"\nAbriendo detalle: {caseno}\n{url}")
    pg.goto(url, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3500)
    with open(os.path.join(OUT, "_detail_LOCALREPAIR.html"), "w", encoding="utf-8") as f:
        f.write(pg.content())
    try:
        pg.screenshot(path=os.path.join(OUT, "_detail_LOCALREPAIR.png"), full_page=True)
    except Exception:
        pass
    d = pg.evaluate(JS_DETAIL)
    print(f"\nDetalle título: {d['title']} | textLen={d['textLen']}")
    print(f"PARES etiqueta:valor ({len(d['fields'])}):")
    seen = set()
    for k, v in d["fields"]:
        if k in seen:
            continue
        seen.add(k)
        print(f"   {k:40s} = {v}")
    ctx.close()
