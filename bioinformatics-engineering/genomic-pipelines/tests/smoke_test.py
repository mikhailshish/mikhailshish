"""Small input-manifest and mocked Slurm scheduling checks; no bioinformatics tools run."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class PipelineSmokeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        shutil.copytree(PROJECT, self.project, ignore=shutil.ignore_patterns(
            "images", "reference", "results", "__pycache__", ".git"
        ))
        self.data = self.root / "reads"
        self.data.mkdir()
        self.ref = self.root / "synthetic.fa"
        self.ref.write_text(">chr22\nACGT\n")
        Path(str(self.ref) + ".fai").write_text("chr22\t4\t7\t4\t5\n")
        for group in ("sample_L001", "sample_L002"):
            for mate in (1, 2):
                with gzip.open(self.data / f"{group}_R{mate}_001.fastq.gz", "wt") as fh:
                    fh.write("@read\nACGT\n+\nIIII\n")
        self.base = ["bash", str(self.project / "pipeline.sh"), "--sample", "SYNTH",
                     "--fastq-dir", str(self.data), "--reference", str(self.ref),
                     "--run-dir", str(self.root / "run")]
        self.run_dir = self.root / "run"

    def run_pipeline(self, extra, env=None, ok=True):
        result = subprocess.run(self.base + extra, text=True, capture_output=True, env=env)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_validation_and_input_change(self):
        self.run_pipeline(["--skip-str", "--validate-only"])
        groups = (self.run_dir / "meta/groups.tsv").read_text().splitlines()
        self.assertEqual(len(groups), 2)
        self.assertFalse((self.project / "images").exists())
        self.run_pipeline(["--skip-str", "--validate-only"])
        with open(self.data / "sample_L001_R1_001.fastq.gz", "ab") as fh:
            fh.write(b"changed")
        result = self.run_pipeline(["--skip-str", "--validate-only"], ok=False)
        self.assertIn("Inputs changed", result.stderr)

    def test_unpaired_and_explicit_exclusion(self):
        (self.data / "sample_L001_R2_001.fastq.gz").unlink()
        result = self.run_pipeline(["--skip-str", "--validate-only"], ok=False)
        self.assertIn("Unpaired R1/R2", result.stderr)
        excludes = self.root / "exclude.tsv"
        excludes.write_text("sample_L001\t001\n")
        self.run_pipeline(["--skip-str", "--validate-only", "--exclude-chunks", str(excludes)])
        self.assertEqual(len((self.run_dir / "meta/groups.tsv").read_text().splitlines()), 1)

    def test_mocked_slurm_dependencies_with_str_and_benchmark(self):
        catalog = self.root / "catalog.json"
        catalog.write_text(json.dumps([
            {"LocusId": "locus_chr22", "ReferenceRegion": "chr22:0-2"},
            {"LocusId": "locus_chr1", "ReferenceRegion": "chr1:0-2"},
        ]))
        truth = self.root / "truth.vcf.gz"
        truth.write_bytes(b"synthetic placeholder")
        Path(str(truth) + ".tbi").write_bytes(b"placeholder")
        bed = self.root / "truth.bed"
        bed.write_text("chr22\t0\t4\n")
        bindir = self.root / "bin"
        bindir.mkdir()
        fake = {
            "docker": 'if [[ "$1" == save ]]; then echo mock > "$3"; fi',
            "singularity": 'if [[ "$1" == build ]]; then echo mock > "$2"; fi',
            "scontrol": 'echo "Slurmctld is UP"',
            "squeue": 'exit 0',
            "sbatch": 'echo "$*" >> "$MOCK_SUBMISSIONS"; wc -l < "$MOCK_SUBMISSIONS"',
        }
        submissions = self.root / "submissions.txt"
        for name, body in fake.items():
            f = bindir / name
            f.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body + "\n")
            f.chmod(0o755)
        env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                   MOCK_SUBMISSIONS=str(submissions))
        self.run_pipeline(["--partition", "test", "--str-catalog", str(catalog),
                           "--truth-vcf", str(truth), "--truth-bed", str(bed)], env=env)
        rows = submissions.read_text().splitlines()
        self.assertEqual(len(rows), 9)
        for row, name in zip(rows, ["index", "align", "merge", "markdup", "extract",
                                     "deepvariant", "str", "benchmark", "qc"]):
            self.assertTrue(row.endswith(f"/jobs/{name}.sbatch"), row)
        self.assertIn("--array=0,1%2", rows[1])
        for row, dep in [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 5), (7, 6)]:
            self.assertIn(f"--dependency=afterok:{dep} ", rows[row])
        self.assertIn("--dependency=afterok:1:2:3:4:5:6:7:8 ", rows[-1])
        filtered = json.loads((self.run_dir / "meta/str_catalog.region.json").read_text())
        self.assertEqual([x["LocusId"] for x in filtered], ["locus_chr22"])


if __name__ == "__main__":
    unittest.main()
