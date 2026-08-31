import argparse,asyncio
from pathlib import Path
from .config import Config
from .amfi import load_master_csv,discover_with_playwright
from .pipeline import run

def main():
    p=argparse.ArgumentParser(); p.add_argument('--amfi-csv',default='data/amfi_amc_schemes.csv'); p.add_argument('--output',default='output'); p.add_argument('--config'); p.add_argument('--discover-amfi',action='store_true'); a=p.parse_args()
    output=Path(a.output); output.mkdir(parents=True,exist_ok=True); csv_path=Path(a.amfi_csv)
    if a.discover_amfi:
        rows=asyncio.run(discover_with_playwright(csv_path,output/'amfi_diagnostics'))
        print(f'Done: {len(set(r["amc"] for r in rows))} AMCs, {len(rows)} AMC/scheme pairs.')
        return
    master=load_master_csv(csv_path); config=Config.load(a.config)
    if not master: raise SystemExit('AMFI master CSV is empty or missing required amc/scheme columns')
    asyncio.run(run(master,config,output)); print(f'Done. See {output / "audit" / "01_amc_summary.csv"}')
if __name__=='__main__': main()
