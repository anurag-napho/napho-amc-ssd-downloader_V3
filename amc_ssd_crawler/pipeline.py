import asyncio
from pathlib import Path
from .models import AMCResult,ValidationState
from .discovery import Discoverer,DomainLimiter
from .downloader import Downloader
from .audit import write_reports

async def run(master,config,output:Path):
    global_sem=asyncio.Semaphore(config.global_http_concurrency); amc_sem=asyncio.Semaphore(config.amc_workers); domains=DomainLimiter(config.per_domain_concurrency)
    discoverer=Discoverer(config,global_sem,domains); downloader=Downloader(config,output,global_sem,domains)

    async def download_candidates(result,candidates):
        queue=asyncio.Queue()
        for c in candidates: queue.put_nowait(c)
        async def worker():
            while True:
                try:c=queue.get_nowait()
                except asyncio.QueueEmpty:return
                try:
                    records,err=await downloader.fetch(c)
                    if err:result.errors.append(err)
                    result.files.extend(records)
                finally:queue.task_done()
        n=min(max(1,config.per_domain_concurrency),len(candidates))
        await asyncio.gather(*(worker() for _ in range(n)))

    async def one(amc,info):
        async with amc_sem:
            result=AMCResult(amc,info["schemes"]); site=info.get("official_website") or config.official_websites.get(amc,"")
            if not site: result.errors.append({"amc":amc,"stage":"input","url":"","error":"official website missing"}); return result
            candidates,diag=await discoverer.crawl(amc,site); result.discovery_diagnostics.extend(diag)
            await download_candidates(result,candidates)
            usable=any(f.validation_state==ValidationState.VALIDATED for f in result.files)
            if config.playwright_fallback and not usable:
                pcands,pdiag=await discoverer.playwright_fallback(amc,site); result.discovery_diagnostics.extend(pdiag)
                existing={c.url for c in candidates}; pcands=[c for c in pcands if c.url not in existing]
                await download_candidates(result,pcands)
            if not result.files: result.errors.append({"amc":amc,"stage":"discovery","url":site,"error":"no supported SSD files obtained after static + browser discovery"})
            # Metadata dedupe only; content-addressed storage already prevents overwrite.
            unique=[]; seen=set()
            for f in result.files:
                key=(f.sha256,f.format,f.zip_member)
                if key in seen:continue
                seen.add(key);unique.append(f)
            result.files=unique
            return result
    try:
        results=await asyncio.gather(*(one(amc,info) for amc,info in master.items()))
    finally: await downloader.close()
    write_reports(results,output); return results
