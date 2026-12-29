"""Require a passing regional audit and independently known control values."""
import json
import sys
from pathlib import Path


def main():
    report = json.loads(Path(sys.argv[1]).read_text())
    control = report.get("frequency_comparison", {}).get("chr1_10055_T_C", {})
    expected = dict(locus="chr1:10055", REF="T", ALT="C", AC=0, AN=2, called=1)
    if (
        report.get("mode") != "regional"
        or report.get("status") != "PASS"
        or report.get("source") != sys.argv[2]
        or report.get("interval") != dict(contig="chr1", start=1, end=1_000_000,
                                         coordinates="1-based inclusive")
        or any(control.get(k) != v for k, v in expected.items())
        or control.get("AF") != "0.0000e+00"
        or control.get("call_rate") != "3.3333e-01"
    ):
        raise SystemExit(f"Regional launch gate FAIL: {control!r}")
    print("Regional launch gate PASS: chr1:10055 T>C agrees with independent gVCFs")


if __name__ == "__main__":
    main()
