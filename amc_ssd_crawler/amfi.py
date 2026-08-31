from __future__ import annotations
import csv, json, re
from pathlib import Path

AMFI_URL='https://www.amfiindia.com/otherdata/scheme-details'

def load_master_csv(path: Path):
    by_amc={}
    with path.open(newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            amc=(row.get('amc') or row.get('AMC') or '').strip(); scheme=(row.get('scheme') or row.get('Scheme') or '').strip()
            site=(row.get('official_website') or row.get('website') or '').strip()
            if not amc or not scheme: continue
            x=by_amc.setdefault(amc,{'schemes':[],'official_website':site}); x['schemes'].append(scheme)
            if site: x['official_website']=site
    return by_amc

def clean(s): return re.sub(r'\s+',' ',s or '').strip()
def valid(s): return bool(s and not s.lower().startswith('select '))

async def options(page):
    out=[]
    for sel in ['[role="option"]','[role="listbox"] [role="option"]','[data-radix-collection-item]','li:visible']:
        loc=page.locator(sel)
        for i in range(min(await loc.count(),500)):
            try:
                e=loc.nth(i)
                if await e.is_visible():
                    t=clean(await e.inner_text())
                    if valid(t) and t not in out: out.append(t)
            except Exception: pass
    return out

async def controls(page):
    loc=page.locator('input:visible, [role="combobox"]:visible, button:visible')
    found=[]
    for i in range(min(await loc.count(),80)):
        e=loc.nth(i)
        try:
            txt=' '.join(filter(None,[await e.get_attribute('placeholder'),await e.get_attribute('aria-label'),await e.get_attribute('value'),clean(await e.inner_text())])).lower()
            found.append((e,txt))
        except Exception: pass
    amc=next((e for e,t in found if 'mutual fund' in t),None)
    scheme=next((e for e,t in found if 'scheme name' in t or ('scheme' in t and 'mutual fund' not in t)),None)
    if amc is None or scheme is None:
        ins=page.locator('input:visible')
        if await ins.count()>=2: amc=amc or ins.nth(0); scheme=scheme or ins.nth(1)
    return amc,scheme

async def choose(page,text):
    for l in [page.get_by_role('option',name=text,exact=True),page.get_by_text(text,exact=True)]:
        try:
            if await l.count() and await l.last.is_visible():
                await l.last.click(force=True); await page.wait_for_timeout(600); return True
        except Exception: pass
    return False

async def discover_with_playwright(output_csv: Path, diagnostics_dir: Path|None=None):
    from playwright.async_api import async_playwright
    output_csv.parent.mkdir(parents=True,exist_ok=True); diagnostics_dir=diagnostics_dir or output_csv.parent/'amfi_diagnostics'; diagnostics_dir.mkdir(parents=True,exist_ok=True)
    network=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True); page=await browser.new_page()
        async def capture(r):
            if r.request.resource_type not in {'xhr','fetch'}: return
            x={'url':r.url,'status':r.status,'method':r.request.method,'content_type':r.headers.get('content-type','')}
            try:
                if 'json' in x['content_type'].lower(): x['json']=await r.json()
            except Exception: pass
            network.append(x)
        page.on('response',capture)
        await page.goto(AMFI_URL,wait_until='domcontentloaded',timeout=90000); await page.wait_for_timeout(3000)
        amc_control,scheme_control=await controls(page)
        if amc_control is None or scheme_control is None:
            await page.screenshot(path=str(diagnostics_dir/'page.png'),full_page=True); (diagnostics_dir/'page.html').write_text(await page.content(),encoding='utf-8')
            raise RuntimeError(f'AMFI controls not found. Diagnostics: {diagnostics_dir}')
        await amc_control.click(force=True); await page.wait_for_timeout(500); amcs=await options(page)
        if not amcs:
            await page.screenshot(path=str(diagnostics_dir/'no_options.png'),full_page=True); (diagnostics_dir/'page.html').write_text(await page.content(),encoding='utf-8')
            (diagnostics_dir/'network.json').write_text(json.dumps(network,indent=2,ensure_ascii=False),encoding='utf-8')
            raise RuntimeError(f'AMFI control found but AMC options were not readable. Diagnostics: {diagnostics_dir}')
        print(f'AMFI: found {len(amcs)} AMC options')
        rows=[]; seen=set()
        for n,amc in enumerate(amcs,1):
            amc_control,_=await controls(page); await amc_control.click(force=True); await page.wait_for_timeout(250)
            if not await choose(page,amc): print(f'AMFI [{n}/{len(amcs)}] selection failed: {amc}'); continue
            _,scheme_control=await controls(page)
            if scheme_control is None: print(f'AMFI [{n}/{len(amcs)}] no scheme control: {amc}'); continue
            await scheme_control.click(force=True); await page.wait_for_timeout(500); schemes=[s for s in await options(page) if s!=amc]
            added=0
            for scheme in schemes:
                k=(amc,scheme)
                if k not in seen: seen.add(k); rows.append({'amc':amc,'scheme':scheme}); added+=1
            print(f'AMFI [{n}/{len(amcs)}] {amc}: {added} schemes')
            await page.keyboard.press('Escape')
        (diagnostics_dir/'network.json').write_text(json.dumps(network,indent=2,ensure_ascii=False),encoding='utf-8'); await browser.close()
    if not rows: raise RuntimeError(f'Zero AMC/scheme pairs extracted. Diagnostics: {diagnostics_dir}')
    with output_csv.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=['amc','scheme']); w.writeheader(); w.writerows(rows)
    print(f'AMFI: wrote {len(rows)} AMC/scheme pairs to {output_csv}')
    return rows
