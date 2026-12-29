#!/bin/sh
set -eu

output=$1
case "$2" in
    success)
        # Read through the scripts bind and write through the results bind.
        test -s "$(dirname "$0")/run_cnvpytor.sh"
        printf 'singularity-ok\n' > "$output/marker.txt"
        ;;
    exit7) exit 7 ;;
    timeout) sleep 90 ;;
    *) exit 2 ;;
esac
