import json, sys
from pathlib import Path
src,dst,region=sys.argv[1:]
records=json.loads(Path(src).read_text())
if not isinstance(records,list): raise SystemExit('Invalid ExpansionHunter JSON catalog')
subset=[]
for rec in records:
    loc=rec.get('ReferenceRegion',[])
    loc=[loc] if isinstance(loc,str) else loc
    if loc and all(x.startswith(region+':') for x in loc): subset.append(rec)
if not subset: raise SystemExit('STR catalog has no loci for '+region)
Path(dst).write_text(json.dumps(subset,indent=2)+'\n')
print(f'STR catalog: {len(subset)} loci in {region}')
