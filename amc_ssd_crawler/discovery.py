import asyncio,re
from collections import deque,defaultdict
from contextlib import asynccontextmanager
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
from bs4 import BeautifulSoup
from curl_cffi.requests import AsyncSession
from .models import Candidate
from .utils import canonical_url

SSD_RE=re.compile(r"\b(scheme\s*summary(?:\s*document)?|ssd|scheme\s*details)\b",re.I)
NEGATIVE_RE=re.compile(r"\b(annual\s*report|factsheet|portfolio|application\s*form|key\s*information\s*memorandum|\bkim\b|scheme\s*information\s*document|\bsid\b)\b",re.I)
DOC_HINT_RE=re.compile(r"\.(pdf|xls|xlsx|xml|zip)(?:$|[?#])",re.I)
DOWNLOAD_RE=re.compile(r"(download|document|scheme|summary|ssd|file)",re.I)

class DomainLimiter:
    def __init__(self,n): self.n=n; self.sems=defaultdict(lambda:asyncio.Semaphore(n))
    @asynccontextmanager
    async def __call__(self,host):
        sem=self.sems[host]
        async with sem: yield

class Discoverer:
    def __init__(self,config,global_sem,domain_limiter):
        self.config=config; self.global_sem=global_sem; self.domain_limiter=domain_limiter

    async def _get(self,session,url):
        host=urlsplit(url).netloc.lower(); last=None
        for attempt in range(self.config.retries):
            try:
                async with self.global_sem,self.domain_limiter(host):
                    r=await session.get(url,timeout=self.config.timeout_seconds,allow_redirects=True,impersonate="chrome")
                if r.status_code==429 or 500<=r.status_code<600: raise RuntimeError(f"HTTP {r.status_code}")
                return r
            except Exception as e:
                last=e
                if attempt+1<self.config.retries: await asyncio.sleep(self.config.retry_base_seconds*(2**attempt))
        raise last

    async def _robots(self,session,start_url):
        if not self.config.respect_robots_txt: return None
        p=urlsplit(start_url); url=f"{p.scheme}://{p.netloc}/robots.txt"
        try:
            r=await self._get(session,url)
            if r.status_code!=200:return None
            rp=RobotFileParser(); rp.set_url(url); rp.parse(r.text.splitlines()); return rp
        except Exception:return None

    async def crawl(self,amc,start_url):
        root_host=urlsplit(start_url).netloc.lower(); q=deque([(start_url,0)]); seen=set(); candidates={}; diag=[]
        async with AsyncSession(max_clients=self.config.per_domain_concurrency) as session:
            robots=await self._robots(session,start_url)
            while q and len(seen)<self.config.max_crawl_pages_per_amc and len(candidates)<self.config.max_candidates_per_amc:
                url,depth=q.popleft(); url=canonical_url(url)
                if url in seen:continue
                seen.add(url)
                if robots and not robots.can_fetch("*",url): diag.append({"stage":"robots","url":url,"error":"disallowed by robots.txt"}); continue
                try:
                    r=await self._get(session,url)
                    if r.status_code!=200: diag.append({"stage":"crawl","url":url,"error":f"HTTP {r.status_code}"}); continue
                    ctype=(r.headers.get("content-type") or "").lower()
                    if ctype and "html" not in ctype: continue
                    html=r.text
                except Exception as e: diag.append({"stage":"crawl","url":url,"error":f"{type(e).__name__}: {e}"}); continue
                soup=BeautifulSoup(html,"lxml")
                for a in soup.find_all("a",href=True):
                    href=urljoin(url,a["href"]); text=" ".join(a.stripped_strings); parent=" ".join(a.parent.stripped_strings)[:1000] if a.parent else text
                    attrs=" ".join(filter(None,[a.get("title"),a.get("aria-label"),a.get("download")]))
                    context=" ".join([text,attrs,parent,href]); positive=bool(SSD_RE.search(context)); negative=bool(NEGATIVE_RE.search(context))
                    score=(4 if SSD_RE.search(text+" "+attrs) else 0)+(3 if DOC_HINT_RE.search(href) else 0)+(2 if DOWNLOAD_RE.search(href) else 0)+(1 if SSD_RE.search(parent) else 0)-(4 if negative else 0)
                    if positive and score>=2:
                        key=canonical_url(href); prev=candidates.get(key)
                        c=Candidate(amc,url,href,context[:1500],"html",score)
                        if not prev or c.score>prev.score:candidates[key]=c
                    if depth<self.config.max_crawl_depth and urlsplit(href).netloc.lower()==root_host and (SSD_RE.search(context) or re.search(r"download|document|scheme|disclosure",context,re.I)):
                        q.append((href,depth+1))
        return sorted(candidates.values(),key=lambda x:(-x.score,x.url)),diag

    async def playwright_fallback(self,amc,start_url):
        from playwright.async_api import async_playwright
        found={}; diag=[]
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True); context=await browser.new_context(); page=await context.new_page(); network=[]
            page.on("response",lambda r:network.append((r.url,r.status,r.headers.get("content-type",""))))
            try:
                await page.goto(start_url,wait_until="networkidle",timeout=90000); html=await page.content(); soup=BeautifulSoup(html,"lxml")
                for a in soup.find_all("a",href=True):
                    href=urljoin(start_url,a["href"]); ctx=" ".join(a.parent.stripped_strings) if a.parent else ""; score=4 if SSD_RE.search(ctx) else 0; score+=3 if DOC_HINT_RE.search(href) else 0
                    if score>=3: found[canonical_url(href)]=Candidate(amc,start_url,href,ctx[:1500],"playwright",score)
                for u,status,ctype in network:
                    score=(3 if DOC_HINT_RE.search(u) else 0)+(3 if SSD_RE.search(u) else 0)
                    if score>=3: found[canonical_url(u)]=Candidate(amc,start_url,u,f"network status={status} type={ctype}","network",score)
            except Exception as e: diag.append({"stage":"playwright","url":start_url,"error":f"{type(e).__name__}: {e}"})
            finally: await browser.close()
        return sorted(found.values(),key=lambda x:(-x.score,x.url)),diag
