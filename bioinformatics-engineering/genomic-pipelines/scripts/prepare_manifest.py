import hashlib, json, re, sys
from pathlib import Path
fastq_dir, pairs_tsv, select_path, exclusions_path, dest, sample, ref, region, catalog, truth, bed, skip_str = sys.argv[1:]
dest = Path(dest)
by_rg = {}
# Apply RG selection BEFORE pair validation: unrelated, unselected samples
# or libraries must not block a valid requested subset.
selected=None
if select_path:
    selected={x.strip() for x in Path(select_path).read_text().splitlines() if x.strip() and not x.startswith('#')}
# An explicitly excluded FASTQ chunk can be incomplete: process exclusions
# BEFORE insisting that its R1/R2 files both exist.
excluded=set() #исправление проблемных fastq
if exclusions_path:
    for line in Path(exclusions_path).read_text().splitlines():
        if not line.strip() or line.startswith('#'): continue
        fields=line.split('\t')
        if len(fields)!=2: raise SystemExit('exclude-chunks requires RG<TAB>chunk: '+line)
        if tuple(fields) in excluded: raise SystemExit('Duplicate exclusion: '+line)
        excluded.add(tuple(fields))
pat = re.compile(r'^(?P<rg>.+)_R(?P<mate>[12])(?:_(?P<chunk>\d+))?\.(?:fastq|fq)\.gz$') #автоматическое распознание структуры имён fastq-файлов
def put(rg, lb, chunk, r1, r2): #ЗАПИСЬ ПАРЫ FASTQ
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', rg): raise SystemExit('Invalid RG: '+rg)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', lb): raise SystemExit('Invalid LB: '+lb)
    d=by_rg.setdefault(rg, {'LB':lb, 'chunks':{}})
    if d['LB'] != lb: raise SystemExit('Conflicting libraries for RG: '+rg)
    if chunk in d['chunks']: raise SystemExit('Duplicate chunk: '+rg+':'+chunk)
    d['chunks'][chunk]=(str(Path(r1).resolve()),str(Path(r2).resolve()))
if fastq_dir: #АВТОМАТИЧЕСКИЙ поиск FASTQ
    groups={}
    for f in sorted(Path(fastq_dir).glob('*')):
        m=pat.fullmatch(f.name)
        if not m: continue
        rg, mate, chunk=m['rg'],m['mate'],m['chunk'] or '1'
        if selected is not None and rg not in selected: continue
        if (rg,chunk) in excluded: continue
        d=groups.setdefault((rg,chunk),{})
        if mate in d: raise SystemExit('Duplicate file: '+f.name)
        d[mate]=f
    if not groups: raise SystemExit('No paired FASTQ files found') #ПРОВЕРЯЕм парность R1/R2
    if selected is not None:
        missing=selected-{rg for rg,chunk in groups}
        if missing: raise SystemExit('Unknown selected RGs: '+repr(sorted(missing)))
    for (rg,chunk), p in sorted(groups.items()):
        if set(p)!={'1','2'}:
            present=', '.join('R'+k+'='+v.name for k,v in sorted(p.items()))
            absent=', '.join('R'+k for k in ('1','2') if k not in p)
            raise SystemExit('Unpaired R1/R2: '+rg+':'+chunk+'; present: '+present+'; missing: '+absent)
        lib=re.sub(r'_L\d{3}$','',rg)
        put(rg, lib, chunk, p['1'], p['2'])
else:
    for lineno,line in enumerate(Path(pairs_tsv).read_text().splitlines(),1):
        if not line.strip() or line.startswith('#'): continue
        p=line.split('\t')
        if p[:4]==['RG','LIBRARY','R1_PATH','R2_PATH']: continue
        if len(p)!=4: raise SystemExit('Expected 4 TSV fields at line '+str(lineno))
        rg,lb,r1,r2=p
        if (rg,str(lineno)) in excluded: continue
        base=Path(pairs_tsv).parent
        f1=(base / r1).resolve(); f2=(base / r2).resolve()
        put(rg,lb,str(lineno),f1,f2)
if selected is not None:
    missing=selected-set(by_rg)
    if missing: raise SystemExit('Unknown selected RGs: '+repr(sorted(missing)))
# Keep a transparent audit trail of every intentionally excluded chunk.
rows=[]; annotations=[(rg,chunk,'excluded_by_user') for rg,chunk in sorted(excluded)]; fingerprint=[]; total_pairs=0
for rg,d in sorted(by_rg.items()):
    if selected is not None and rg not in selected:
        annotations.append((rg,'all','not_selected'));continue
    pairs=[]
    for chunk,(r1,r2) in sorted(d['chunks'].items(), key=lambda x:(int(x[0]) if x[0].isdigit() else 999999,x[0])):
        for f in [r1,r2]:
            p=Path(f)
            if not p.is_file() or p.stat().st_size==0:raise SystemExit('Missing FASTQ: '+f)
            fingerprint.append((f,p.stat().st_size,p.stat().st_mtime_ns))
        pairs.append((r1,r2));total_pairs+=1
    if not pairs:raise SystemExit('No intact pairs for selected RG '+rg)
    rows.append((rg,d['LB'],pairs))
if not rows:raise SystemExit('No read groups selected')
refmeta=Path(ref).stat()
fingerprint.extend([('reference',ref,refmeta.st_size,refmeta.st_mtime_ns),
                    ('excluded_chunks',sorted(excluded)),('selected_groups',sorted(selected) if selected is not None else None),
                    ('sample',sample),('region',region),
                    ('skip_str',skip_str)])
for name, file in [('str_catalog',catalog),('truth_vcf',truth),('truth_bed',bed)]:
    if file:
        st=Path(file).stat()
        fingerprint.append((name,file,st.st_size,st.st_mtime_ns))
sha=hashlib.sha256(json.dumps(fingerprint,sort_keys=True).encode()).hexdigest()
marker=dest/'inputs.sha256'
if marker.exists() and marker.read_text().strip()!=sha:
    raise SystemExit('Inputs changed for existing run; choose a NEW --run-dir or restore inputs')
marker.write_text(sha+'\n')
(dest/'groups.tsv').write_text(''.join(f'{rg}\t{lb}\n' for rg,lb,_ in rows))
(dest/'excluded.tsv').write_text('RG\tchunk\treason\n'+''.join('\t'.join(x)+'\n' for x in annotations))
for rg,lb,pairs in rows:
    (dest/(rg+'.pairs.tsv')).write_text(''.join('\t'.join(x)+'\n' for x in pairs))
fastq_dirs=sorted({str(Path(f).parent) for row in rows for pair in row[2] for f in pair})
(dest/'fastq_dirs.txt').write_text('\n'.join(fastq_dirs)+'\n')
print(f'Sample: {sample}; selected read groups: {len(rows)}; paired FASTQ parts: {total_pairs}')
print(f'Input fingerprint: {sha[:16]}; manifest: {dest}/groups.tsv')
