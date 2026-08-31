import io, zipfile

def detect_bytes(data: bytes) -> str:
    head = data[:16]
    if head.startswith(b"%PDF-"): return "PDF"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"): return "XLS"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = {n.lower() for n in z.namelist()}
                if "xl/workbook.xml" in names: return "XLSX"
                return "ZIP"
        except zipfile.BadZipFile:
            return "UNKNOWN"
    stripped = data.lstrip(b"\xef\xbb\xbf\x00\t\r\n ")
    if stripped.startswith(b"<"):
        try:
            from lxml import etree
            root = etree.fromstring(data)
            tag = str(root.tag).lower()
            if "html" not in tag: return "XML"
        except Exception: pass
    return "UNKNOWN"

def detect_path(path) -> str:
    from pathlib import Path
    p=Path(path)
    with p.open('rb') as f: head=f.read(16)
    if head.startswith(b'%PDF-'): return 'PDF'
    if head.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'): return 'XLS'
    if head.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(p) as z:
                names={n.lower() for n in z.namelist()}
                return 'XLSX' if 'xl/workbook.xml' in names else 'ZIP'
        except zipfile.BadZipFile:return 'UNKNOWN'
    try:
        from lxml import etree
        parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,huge_tree=False)
        root=etree.parse(str(p),parser).getroot(); tag=str(root.tag).lower()
        return 'XML' if 'html' not in tag else 'UNKNOWN'
    except Exception:return 'UNKNOWN'
