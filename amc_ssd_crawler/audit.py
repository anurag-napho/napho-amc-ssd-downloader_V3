import csv,json
from pathlib import Path
from .utils import normalize_scheme
from .models import ValidationState

def _groups(values):
    d={}
    for x in values:d.setdefault(normalize_scheme(x),[]).append(x)
    return d

def compare(expected,found):
    e=_groups(expected);f=_groups(found); ek=set(e);fk=set(f)
    matched=sorted(ek&fk);missing=sorted(ek-fk);extra=sorted(fk-ek)
    collisions=[]
    for k,v in sorted(e.items()):
        if len(v)>1:collisions.append(("AMFI",k,v))
    for k,v in sorted(f.items()):
        if len(v)>1:collisions.append(("SSD",k,v))
    return [e[k][0] for k in matched],[e[k][0] for k in missing],[f[k][0] for k in extra],collisions

def write_reports(results,out:Path):
    audit=out/"audit";audit.mkdir(parents=True,exist_ok=True);summary=[];diffs=[];files=[];errors=[];collisions=[]
    for r in sorted(results,key=lambda x:x.amc.casefold()):
        validated=[x for x in r.files if x.validation_state==ValidationState.VALIDATED]
        partial=[x for x in r.files if x.validation_state in {ValidationState.PARTIAL,ValidationState.INCONCLUSIVE}]
        found=sorted({s for x in validated for s in x.schemes},key=str.casefold)
        matched,missing,extra,cols=compare(r.expected_schemes,found)
        authoritative=bool(validated) and not partial
        fmts={x.format for x in validated};zip_found=any(x.from_zip or x.format=="ZIP" for x in r.files)
        if not validated and partial: status="Review required - SSD parsing inconclusive"
        elif not validated: status="SSD not found/validated"
        elif not authoritative: status="Review required - partial/inconclusive file also found"
        elif missing or extra: status=f"{len(missing)} missing, {len(extra)} extra"
        else: status="All schemes matched"
        summary.append({"AMC":r.amc,"Schemes on AMFI":len(r.expected_schemes),"Schemes extracted from validated SSD":len(found),"Missing from SSD":len(missing) if authoritative else "","Extra in SSD":len(extra) if authoritative else "","Valid SSD PDF":"Yes" if "PDF" in fmts else "No","Valid SSD XLS":"Yes" if "XLS" in fmts else "No","Valid SSD XLSX":"Yes" if "XLSX" in fmts else "No","Valid SSD XML":"Yes" if "XML" in fmts else "No","SSD ZIP Found":"Yes" if zip_found else "No","Validation":"VALIDATED" if authoritative else ("INCONCLUSIVE" if partial else "INVALID/NOT FOUND"),"Final Status":status})
        if authoritative:
            for s in missing:diffs.append({"AMC":r.amc,"Scheme Name":s,"Problem":"Missing from AMC SSD"})
            for s in extra:diffs.append({"AMC":r.amc,"Scheme Name":s,"Problem":"Not found in AMFI list"})
        for side,key,vals in cols:collisions.append({"AMC":r.amc,"Source":side,"Normalized Name":key,"Original Names":" | ".join(vals)})
        for x in sorted(r.files,key=lambda y:(y.format,str(y.path))): files.append({"AMC":r.amc,"File":str(x.path),"Format":x.format,"From ZIP":"Yes" if x.from_zip else "No","ZIP Member":x.zip_member,"Validation":x.validation_state.value,"Schemes Extracted":len(x.schemes),"Source URL":x.source_url,"Final URL":x.final_url,"SHA256":x.sha256,"Evidence":x.evidence,"Note":x.error})
        errors.extend(r.errors)
        for d in r.discovery_diagnostics:errors.append({"amc":r.amc,**d})
    _csv(audit/"01_amc_summary.csv",summary);_csv(audit/"02_scheme_differences.csv",sorted(diffs,key=lambda x:(x["AMC"].casefold(),x["Scheme Name"].casefold())),["AMC","Scheme Name","Problem"]);_csv(audit/"03_ssd_files.csv",files);_csv(audit/"04_errors.csv",errors,["amc","stage","url","error"]);_csv(audit/"05_name_collisions.csv",collisions,["AMC","Source","Normalized Name","Original Names"])
    (audit/"run_manifest.json").write_text(json.dumps({"amcs":len(results),"reports":["01_amc_summary.csv","02_scheme_differences.csv","03_ssd_files.csv","04_errors.csv","05_name_collisions.csv"]},indent=2),encoding="utf-8")

def _csv(path,rows,fields=None):
    if fields is None:fields=list(rows[0].keys()) if rows else []
    with path.open("w",newline="",encoding="utf-8-sig") as f:
        if not fields:return
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");w.writeheader();w.writerows(rows)
