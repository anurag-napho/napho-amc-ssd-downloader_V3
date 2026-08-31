from pathlib import Path
from amc_ssd_crawler.validators import schemes_from_lines
from amc_ssd_crawler.audit import compare
from amc_ssd_crawler.filetypes import detect_bytes

def test_scheme_colon(): assert schemes_from_lines(['Scheme Name: Alpha Equity Fund']) == ['Alpha Equity Fund']
def test_scheme_pipe(): assert schemes_from_lines(['Scheme Name | Alpha Equity Fund']) == ['Alpha Equity Fund']
def test_scheme_next_line(): assert schemes_from_lines(['Scheme Name','Alpha Equity Fund']) == ['Alpha Equity Fund']
def test_normalization_collision_is_reported():
    _,_,_,cols=compare(['A & B Fund','A and B Fund'],['A and B Fund'])
    assert cols and cols[0][0]=='AMFI'
def test_pdf_magic(): assert detect_bytes(b'%PDF-1.7\n')=='PDF'
def test_html_not_xml(): assert detect_bytes(b'<html><body>x</body></html>')=='UNKNOWN'
