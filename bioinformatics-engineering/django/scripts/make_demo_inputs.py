import argparse
import json
from pathlib import Path

import pysam

from registry.traits import MARKERS
from registry.variants import GRCH38_LENGTHS

SAMPLE = "SYNTH-01"
LINE_WIDTH = 80


def write_a_lines(output, count):
    line = b"A" * LINE_WIDTH + b"\n"
    blocks, remainder = divmod(count, 4096)
    chunk = line * 4096
    for _ in range(blocks):
        output.write(chunk)
    if remainder:
        output.write(line * remainder)


def write_reference(path):
    # The caller validates chromosome lengths. BGZF keeps the artificial reference small.
    markers = {marker.contig: marker for marker in MARKERS}
    with pysam.BGZFile(str(path), "wb", index=None) as output:
        for contig, length in GRCH38_LENGTHS.items():
            marker = markers[contig]
            output.write(f">{contig}\n".encode())
            preceding, offset = divmod(marker.pos - 1, LINE_WIDTH)
            write_a_lines(output, preceding)
            width = min(LINE_WIDTH, length - preceding * LINE_WIDTH)
            output.write(b"A" * offset + marker.ref.encode() + b"A" * (width - offset - 1) + b"\n")
            following, tail = divmod(length - preceding * LINE_WIDTH - width, LINE_WIDTH)
            write_a_lines(output, following)
            if tail:
                output.write(b"A" * tail + b"\n")
    pysam.faidx(str(path))


def write_variants(path, rows):
    header = [
        "##fileformat=VCFv4.3",
        *(f"##contig=<ID={name},length={length}>" for name, length in GRCH38_LENGTHS.items()),
        '##ALT=<ID=NON_REF,Description="Any possible alternate allele">',
        '##INFO=<ID=END,Number=1,Type=Integer,Description="Inclusive block end">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">',
        '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">',
        '##FORMAT=<ID=MIN_DP,Number=1,Type=Integer,Description="Minimum block depth">',
        f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{SAMPLE}",
    ]
    with pysam.BGZFile(str(path), "wb", index=None) as output:
        for line in (*header, *rows):
            output.write((line + "\n").encode())
    pysam.tabix_index(str(path), preset="vcf")


def main():
    parser = argparse.ArgumentParser(description="Generate an artificial registry demo dataset.")
    parser.add_argument("--output", type=Path, default=Path("demo-data"))
    directory = parser.parse_args().output.resolve()
    directory.mkdir(parents=True, exist_ok=False)

    reference = directory / "synthetic.fa.gz"
    vcf = directory / "synthetic.vcf.gz"
    gvcf = directory / "synthetic.g.vcf.gz"
    write_reference(reference)
    write_variants(
        vcf,
        (
            "chr2\t10\t.\tA\tT\t50\tPASS\t.\tGT:GQ:DP\t0/1:40:18",
            "chr16\t48224287\t.\tC\tT\t50\tPASS\t.\tGT:GQ:DP\t0/1:45:22",
        ),
    )
    write_variants(
        gvcf,
        ("chr2\t135851070\t.\tA\t<NON_REF>\t.\t.\tEND=135851076\tGT:GQ:MIN_DP\t0/0:50:30",),
    )
    manifest = {
        "assembly": "GRCh38",
        "reference": str(reference),
        "project": {"code": "synthetic-demo", "name": "Synthetic registry demo"},
        "pipeline": {"name": "Synthetic fixture", "version": "1", "steps": ["Fixture generation"]},
        "jobs": [
            {
                "key": "synthetic-demo-run",
                "participant": SAMPLE,
                "sample": SAMPLE,
                "vcf": str(vcf),
                "gvcf": str(gvcf),
                "notes": "Artificial data for testing the import and marker rules.",
            }
        ],
    }
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(manifest_path)


if __name__ == "__main__":
    main()
