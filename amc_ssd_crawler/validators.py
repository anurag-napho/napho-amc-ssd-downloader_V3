import re
from pathlib import Path
from .models import ValidationResult, ValidationState

SSD_STRONG = re.compile(r"\bscheme\s+summary\s+document\b|\bscheme\s+summary\b", re.I)
SSD_WEAK = re.compile(r"\bscheme\s+details\b", re.I)
NEGATIVE = re.compile(r"\b(annual report|factsheet|application form|key information memorandum|scheme information document|monthly portfolio)\b", re.I)
LABEL = re.compile(r"^\s*scheme\s*(?:name|title)?\s*[:\-]?\s*$", re.I)
INLINE = re.compile(r"\bscheme\s*(?:name|title)\s*[:\-]\s*(.{4,240})$", re.I)

BAD_SCHEME = re.compile(r"^(scheme|scheme name|name|details|summary|n/?a|nil)$", re.I)

def clean_scheme(v) -> str:
    s = re.sub(r"\s+", " ", str(v or "")).strip(" |:\t\r\n-")
    if len(s) < 4 or len(s) > 250 or BAD_SCHEME.match(s): return ""
    return s

def dedupe(values):
    out=[]; seen=set()
    for v in values:
        s=clean_scheme(v); k=s.casefold()
        if s and k not in seen: seen.add(k); out.append(s)
    return out

def schemes_from_lines(lines):
    out=[]
    for i,line in enumerate(lines):
        line=str(line or "").strip()
        m=INLINE.search(line)
        if m: out.append(m.group(1)); continue
        parts=[p.strip() for p in line.split("|")]
        for j,p in enumerate(parts[:-1]):
            if LABEL.match(p): out.append(parts[j+1])
        if LABEL.match(line) and i+1 < len(lines): out.append(lines[i+1])
    return dedupe(out)

def marker_state(text, schemes, truncated=False):
    strong=bool(SSD_STRONG.search(text)); weak=bool(SSD_WEAK.search(text)); negative=bool(NEGATIVE.search(text))
    if negative and not strong: return ValidationState.INVALID, "negative document markers"
    if strong and schemes and not truncated: return ValidationState.VALIDATED, "SSD marker + structured scheme extraction"
    if strong and schemes and truncated: return ValidationState.PARTIAL, "SSD marker + schemes extracted from bounded scan"
    if strong or weak: return ValidationState.INCONCLUSIVE, "SSD-like marker found but scheme inventory not confidently extracted"
    return ValidationState.INVALID, "SSD markers not found"

def _pdf(path, config):
    import fitz
    doc=fitz.open(path); total=len(doc); limit=total if not config.pdf_max_pages else min(total,config.pdf_max_pages)
    lines=[]
    for i in range(limit): lines.extend(doc[i].get_text().splitlines())
    text="\n".join(lines); schemes=schemes_from_lines(lines)
    state,evidence=marker_state(text,schemes,limit<total)
    return ValidationResult(state,schemes,evidence,f"pages scanned {limit}/{total}")

def _xlsx(path, config):
    import openpyxl
    wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
    lines=[]; schemes=[]; truncated=False
    sheets=wb.worksheets if not config.spreadsheet_max_sheets else wb.worksheets[:config.spreadsheet_max_sheets]
    if len(sheets)<len(wb.worksheets): truncated=True
    for ws in sheets:
        rows=[]
        for idx,row in enumerate(ws.iter_rows(values_only=True),1):
            if config.spreadsheet_max_rows and idx>config.spreadsheet_max_rows: truncated=True; break
            vals=["" if x is None else str(x).strip() for x in row]
            rows.append(vals); lines.append(" | ".join(v for v in vals if v))
        schemes.extend(_schemes_from_grid(rows))
    schemes=dedupe(schemes + schemes_from_lines(lines)); text="\n".join(lines)
    state,evidence=marker_state(text,schemes,truncated)
    return ValidationResult(state,schemes,evidence,"spreadsheet structural extraction")

def _xls(path, config):
    from python_calamine import CalamineWorkbook
    wb=CalamineWorkbook.from_path(str(path)); lines=[]; schemes=[]; truncated=False
    names=wb.sheet_names if not config.spreadsheet_max_sheets else wb.sheet_names[:config.spreadsheet_max_sheets]
    if len(names)<len(wb.sheet_names): truncated=True
    for name in names:
        rows=wb.get_sheet_by_name(name).to_python()
        if config.spreadsheet_max_rows and len(rows)>config.spreadsheet_max_rows: rows=rows[:config.spreadsheet_max_rows]; truncated=True
        schemes.extend(_schemes_from_grid(rows))
        for row in rows: lines.append(" | ".join(str(x).strip() for x in row if x not in (None,"")))
    schemes=dedupe(schemes + schemes_from_lines(lines)); text="\n".join(lines)
    state,evidence=marker_state(text,schemes,truncated)
    return ValidationResult(state,schemes,evidence,"spreadsheet structural extraction")

def _schemes_from_grid(rows):
    out=[]
    for r,row in enumerate(rows):
        vals=[str(x or "").strip() for x in row]
        for c,v in enumerate(vals):
            if LABEL.match(v):
                if c+1<len(vals) and clean_scheme(vals[c+1]): out.append(vals[c+1])
                elif r+1<len(rows) and c<len(rows[r+1]): out.append(rows[r+1][c])
    return out

def _xml(path, config):
    from lxml import etree
    parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,huge_tree=False)
    root=etree.parse(str(path),parser).getroot(); schemes=[]; texts=[]
    for el in root.iter():
        local=str(el.tag).split("}")[-1].lower().replace("_","").replace("-","")
        txt=(el.text or "").strip()
        if txt: texts.append(txt)
        if local in {"schemename","schemetitle","nameofthemescheme","scheme"} and clean_scheme(txt): schemes.append(txt)
        for k,v in el.attrib.items():
            key=str(k).lower().replace("_","").replace("-","")
            if key in {"schemename","schemetitle"}: schemes.append(v)
    text="\n".join(texts); schemes=dedupe(schemes + schemes_from_lines(texts))
    state,evidence=marker_state(text,schemes,False)
    return ValidationResult(state,schemes,evidence,"XML structural extraction")

def validate_and_extract(path: Path, fmt: str, config):
    try:
        if fmt=="PDF": return _pdf(path,config)
        if fmt=="XML": return _xml(path,config)
        if fmt=="XLSX": return _xlsx(path,config)
        if fmt=="XLS": return _xls(path,config)
        return ValidationResult(ValidationState.INVALID,[],"unsupported format")
    except Exception as e:
        return ValidationResult(ValidationState.INCONCLUSIVE,[],"parser error",f"{type(e).__name__}: {e}")
