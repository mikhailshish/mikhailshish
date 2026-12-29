#!/usr/bin/env bash
# Build the trusted definitions via Docker (including rootless Docker), then convert to SIF.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
target=${1:-}
case "$target" in
    cnvpytor) image=cnvpytor-1.3.2.sif ;;
    aligner) image=aligner-bwa-0.7.17.sif ;;
    *) printf 'Usage: %s <cnvpytor|aligner>\n' "$0" >&2; exit 2 ;;
esac
mkdir -p .runtime/sif-build .runtime/images
build_dir=$(mktemp -d "$PWD/.runtime/sif-build/$target.XXXXXX")
python3 - "$target" "$build_dir/Dockerfile" <<'PY'
from pathlib import Path
import sys
name, output = sys.argv[1:]
headers, post, environment = {}, [], []
section = None
for line in Path(f"containers/{name}.def").read_text().splitlines():
    if line.startswith("%"):
        section = line
    elif section is None and ":" in line:
        key, value = line.split(":", 1)
        headers[key] = value.strip()
    elif section == "%post":
        post.append(line.strip())
    elif section == "%environment" and line.strip():
        environment.append(line.strip().removeprefix("export "))
Path(output).write_text(
    f"FROM {headers['From']}\nRUN <<'SIF_POST'\n"
    + "\n".join(post)
    + "\nSIF_POST\n"
    + "".join(f"ENV {setting}\n" for setting in environment)
)
PY
build_network=()
if [ "${HW12_BUILD_NETWORK:-default}" = "host" ]; then
    build_network=(--allow network.host --network host)
fi
docker buildx build "${build_network[@]}" --load -t "hw12-$target:sif-base" "$build_dir"
docker image inspect "hw12-$target:sif-base" --format '{{.Id}}'
docker save "hw12-$target:sif-base" -o "$build_dir/image.tar"
singularity build "$build_dir/$image" "docker-archive:$build_dir/image.tar"
chmod 644 "$build_dir/$image"
sha256sum "$build_dir/$image"
if [ "$target" = cnvpytor ]; then
    singularity exec "$build_dir/$image" cnvpytor --version
    singularity exec "$build_dir/$image" python -c 'from cnvpytor.genome import Genome; assert Genome.check_resources()'
else
    singularity exec "$build_dir/$image" samtools --version | head -2
fi
mv "$build_dir/$image" ".runtime/images/$image"
