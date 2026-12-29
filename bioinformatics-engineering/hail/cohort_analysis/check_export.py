"""Check column order, three MT genotypes and a multi-base reference block."""
import json
import subprocess
import sys
from pathlib import Path

file, checks = sys.argv[1:]
def query(*args):
    return subprocess.check_output(["bcftools", "query", *args, file], text=True).splitlines()

for site in json.loads(Path(checks).read_text()):
    # Генотипы в контрольном JSON идут в порядке образцов в матрице Hail. Сверяем порядок колонок.
    assert query("-l") == site["samples"]
    region = site["position"] + "-" + site["position"].split(":")[1]
    rows = query("-r", region, "-f", "%POS\t%REF\t%ALT[\t%GT]\n")
    pos = region.split(":")[1].split("-")[0]
    # Сравниваем сами аллели. После merge номера ALT могут отличаться от номеров в MT.
    expected = [[site["alleles"][int(i)] for i in gt.split("/")] for gt in site["MT"]]
    for line in rows:
        p, ref, alt, *gt = line.split("\t")
        # Индекс может вернуть блок, перекрывающий позицию. Ищем сам вариант по POS, REF и ALT.
        if p != pos or ref != site["alleles"][0] or site["alleles"][1] not in alt.split(","):
            continue
        alleles = [ref, *alt.split(",")]
        assert [[alleles[int(i)] for i in g.replace("|", "/").split("/")] for g in gt] == expected
        break
    else:
        raise ValueError(f"Missing variant: {region}")
# Отдельно проверяем наличие многобазного блока с END > POS и хотя бы одним вызовом 0/0.
blocks = query("-r", "chr1:1-1000000", "-f", "%POS\t%INFO/END[\t%GT]\n")
assert any(end != "." and int(end) > int(pos) and "0/0" in gt
           for pos, end, *gt in (r.split("\t") for r in blocks))
print("PASS: sample names, 9 genotypes and reference block with END and 0/0")
