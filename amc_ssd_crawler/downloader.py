import asyncio, hashlib, os, tempfile, zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, unquote
from curl_cffi.requests import AsyncSession
from .filetypes import detect_bytes, detect_path
from .models import FileRecord, ValidationState
from .utils import safe_name
from .validators import validate_and_extract

EXT={"PDF":".pdf","XML":".xml","XLS":".xls","XLSX":".xlsx","ZIP":".zip"}

class Downloader:
    def __init__(self, config, output: Path, global_sem, domain_limiter):
        self.config=config; self.output=output; self.global_sem=global_sem; self.domain_limiter=domain_limiter
        self.session=AsyncSession(max_clients=config.global_http_concurrency)

    async def close(self): await self.session.close()

    async def fetch(self,candidate):
        host=urlsplit(candidate.url).netloc.lower()
        last=None
        for attempt in range(1,self.config.retries+1):
            tmp=None
            try:
                async with self.global_sem, self.domain_limiter(host):
                    r=await self.session.get(candidate.url,stream=True,timeout=self.config.timeout_seconds,allow_redirects=True,impersonate="chrome")
                    if r.status_code==429 or 500<=r.status_code<600:
                        await r.aclose(); raise RuntimeError(f"retryable HTTP {r.status_code}")
                    if r.status_code!=200:
                        await r.aclose(); return [],self._err(candidate,"download",f"HTTP {r.status_code}")
                    clen=r.headers.get("content-length")
                    if clen and clen.isdigit() and int(clen)>self.config.max_file_bytes:
                        await r.aclose(); return [],self._err(candidate,"download","Content-Length exceeds file limit")
                    fd,name=tempfile.mkstemp(prefix="amc_ssd_",suffix=".part"); os.close(fd); tmp=Path(name)
                    total=0
                    with tmp.open("wb") as f:
                        async for chunk in r.aiter_content():
                            total+=len(chunk)
                            if total>self.config.max_file_bytes:
                                await r.aclose(); raise ValueError("stream exceeded file size limit")
                            f.write(chunk)
                    await r.aclose()
                fmt=await asyncio.to_thread(detect_path,tmp)
                if fmt=="UNKNOWN": return [],self._err(candidate,"validation","unsupported/unknown response")
                return await self._store(candidate,str(r.url),tmp,fmt),None
            except Exception as e:
                last=e
                if attempt<self.config.retries:
                    await asyncio.sleep(self.config.retry_base_seconds*(2**(attempt-1)))
            finally:
                if tmp and tmp.exists(): tmp.unlink(missing_ok=True)
        return [],self._err(candidate,"download",f"after {self.config.retries} attempts: {last}")

    def _err(self,c,stage,error): return {"amc":c.amc,"stage":stage,"url":c.url,"error":error}

    async def _store(self,candidate,final_url,tmp,fmt):
        sha=await asyncio.to_thread(_sha256,tmp)
        base=self.output/"downloads"/safe_name(candidate.amc)/sha
        base.mkdir(parents=True,exist_ok=True)
        raw=safe_name(unquote(Path(urlsplit(final_url).path).name))
        suffix=EXT[fmt]; display=raw if raw and "." in raw else f"document{suffix}"
        if not display.lower().endswith(suffix): display+=suffix
        path=base/display
        if not path.exists(): os.replace(tmp,path)
        if fmt=="ZIP": return await self._extract_zip(candidate,final_url,path,sha,0)
        vr=await asyncio.wait_for(asyncio.to_thread(validate_and_extract,path,fmt,self.config),timeout=self.config.parser_timeout_seconds)
        return [FileRecord(candidate.amc,candidate.url,final_url,path,fmt,False,"","",sha,vr.state,vr.schemes,vr.evidence,vr.note)]

    async def _extract_zip(self,candidate,final_url,zpath,zhash,depth):
        out=[]
        if depth>self.config.max_nested_zip_depth:
            return [FileRecord(candidate.amc,candidate.url,final_url,zpath,"ZIP",False,"","",zhash,ValidationState.INCONCLUSIVE,[],"nested ZIP depth exceeded")]
        try:
            with zipfile.ZipFile(zpath) as z:
                infos=z.infolist()
                if len(infos)>self.config.max_zip_members: raise ValueError("too many ZIP members")
                total=sum(i.file_size for i in infos)
                if total>self.config.max_zip_uncompressed_bytes: raise ValueError("ZIP uncompressed size limit exceeded")
                supported=0
                for info in infos:
                    if info.is_dir(): continue
                    if info.flag_bits & 0x1:
                        out.append(FileRecord(candidate.amc,candidate.url,final_url,zpath,"ZIP",False,"",info.filename,zhash,ValidationState.INCONCLUSIVE,[],"encrypted ZIP member")); continue
                    pp=PurePosixPath(info.filename)
                    if pp.is_absolute() or ".." in pp.parts: continue
                    if info.file_size>self.config.max_zip_member_bytes: continue
                    ratio=info.file_size/max(info.compress_size,1)
                    if ratio>self.config.max_zip_ratio: continue
                    mfd,mname=tempfile.mkstemp(prefix="zipmember_",suffix=".part"); os.close(mfd); member_tmp=Path(mname)
                    try:
                        h=hashlib.sha256(); written=0
                        with z.open(info) as src, member_tmp.open("wb") as dst:
                            while True:
                                chunk=src.read(1024*1024)
                                if not chunk: break
                                written+=len(chunk)
                                if written>self.config.max_zip_member_bytes: raise ValueError("ZIP member too large")
                                h.update(chunk); dst.write(chunk)
                        msha=h.hexdigest(); blob=member_tmp.read_bytes()
                        fmt=detect_bytes(blob)
                        if fmt=="ZIP" and depth<self.config.max_nested_zip_depth:
                            nested_dir=self.output/"downloads"/safe_name(candidate.amc)/msha; nested_dir.mkdir(parents=True,exist_ok=True)
                            np=nested_dir/(safe_name(pp.name) or "nested.zip"); os.replace(member_tmp,np)
                            out.extend(await self._extract_zip(candidate,final_url,np,msha,depth+1)); supported+=1; continue
                        if fmt not in {"PDF","XML","XLS","XLSX"}: continue
                        supported+=1; destdir=self.output/"downloads"/safe_name(candidate.amc)/msha; destdir.mkdir(parents=True,exist_ok=True)
                        name=safe_name(pp.name) or f"document{EXT[fmt]}"
                        if not name.lower().endswith(EXT[fmt]): name+=EXT[fmt]
                        dest=destdir/name
                        if not dest.exists(): os.replace(member_tmp,dest)
                        vr=await asyncio.wait_for(asyncio.to_thread(validate_and_extract,dest,fmt,self.config),timeout=self.config.parser_timeout_seconds)
                        out.append(FileRecord(candidate.amc,candidate.url,final_url,dest,fmt,True,zpath.name,info.filename,msha,vr.state,vr.schemes,vr.evidence,vr.note))
                    finally:
                        member_tmp.unlink(missing_ok=True)
                if supported==0:
                    out.append(FileRecord(candidate.amc,candidate.url,final_url,zpath,"ZIP",False,"","",zhash,ValidationState.INCONCLUSIVE,[],"ZIP contains no supported SSD document formats"))
        except Exception as e:
            out.append(FileRecord(candidate.amc,candidate.url,final_url,zpath,"ZIP",False,"","",zhash,ValidationState.INCONCLUSIVE,[],"ZIP error",f"{type(e).__name__}: {e}"))
        return out

def _sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()
