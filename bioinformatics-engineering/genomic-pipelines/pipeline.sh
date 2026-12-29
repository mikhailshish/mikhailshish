#!/usr/bin/env bash
set -euo pipefail
# paired-end Illumina FASTQ -> WGS BAM -> regional SNP/indel + STR VCF.
# Docker Buildx -> Docker archive -> Singularity SIF -> SLURM sbatch.
# One sample per invocation. Requires a Linux/amd64 SLURM cluster and shared filesystem.
# Mikhail Shishmakov | MIPT | October 2026
# Цель: автоматически превратить парные WGS-чтения в индексированный BAM,
# затем получить варианты на выбранном контиге и собрать QC без ручной отправки каждого задания.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FASTQ_DIR=""; PAIRS_TSV=""; SAMPLE=""; REF=""; REGION="chr22"
RUN_DIR=""; STR_CATALOG=""; TRUTH_VCF=""; TRUTH_BED=""
SELECT_GROUPS=""; EXCLUDE_CHUNKS=""; INDEX_DIR=""
PARTITION="${SLURM_JOB_PARTITION:-}"; MAX_PARALLEL=2; SKIP_STR=0; VALIDATE_ONLY=0

# Справка
usage() {
    cat <<'HELP'
Usage:
  bash pipeline.sh --sample ID --fastq-dir DIR --reference REF.fa \
      --str-catalog CATALOG.json [options]
  bash pipeline.sh --sample ID --pairs-tsv PAIRS.tsv --reference REF.fa \
      --str-catalog CATALOG.json [options]

Required:
  --sample ID             Sample name, e.g. HG002. One biological sample per run.
  --fastq-dir DIR         Paired *.fastq.gz (Illumina _R1_001/_R2_001 or _R1/_R2).
    OR --pairs-tsv FILE   Header optional; RG<TAB>LIBRARY<TAB>R1_PATH<TAB>R2_PATH.
  --reference FILE        Full-genome FASTA with .fai index, GRCh38 for WGS model.
  --str-catalog JSON      ExpansionHunter catalog matching reference assembly.
    OR --skip-str         Do not genotype STRs.

Optional:
  --region CHROM          Variant calling region/contig (default chr22).
  --run-dir DIR           Run output root; default <script_dir>/results/runs/SAMPLE_REGION.
  --partition NAME        SLURM partition (required for submission unless inherited).
  --parallel N            Maximum alignment array tasks at once (default 2).
  --select-groups FILE    RG IDs, one per line; select subset of available read groups.
  --exclude-chunks FILE   TSV: RG<TAB>CHUNK. Drops BOTH R1/R2 chunks by explicit choice.
  --index-dir DIR         Existing/new BWA-MEM2 index directory; default is ref-specific.
  --validate-only         Validate inputs and manifest, do not submit/build.
  --truth-vcf VCF.gz      Sample-matched, same-assembly truth VCF for hap.py.
  --truth-bed BED         High-confidence regions corresponding to truth VCF.
  --help                  Show this message.

The actual read count and coverage depend on selected FASTQ; no automatic 30x claim.
Never use HG002 GIAB truth for unrelated samples.
HELP
}

# Вспомогательные функции
abspath() { realpath -m "$1"; } #переводит путь к файлу в абсолютный
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; } # Функция аварийного завершения скрипта

# Аргументы запуска
while (( $# )); do #пока есть необработанные аргументы продолжаем цикл
    case "$1" in #сравниваем первый текущий аргментов с набором вариантов
        --sample) SAMPLE="${2:?}"; shift 2 ;; #сдвигает позиционные аргументы влево
        --fastq-dir) FASTQ_DIR="${2:?}"; shift 2 ;;
        --pairs-tsv) PAIRS_TSV="${2:?}"; shift 2 ;;
        --reference) REF="${2:?}"; shift 2 ;;
        --region) REGION="${2:?}"; shift 2 ;;
        --run-dir) RUN_DIR="${2:?}"; shift 2 ;;
        --str-catalog) STR_CATALOG="${2:?}"; shift 2 ;;
        --truth-vcf) TRUTH_VCF="${2:?}"; shift 2 ;;
        --truth-bed) TRUTH_BED="${2:?}"; shift 2 ;;
        --select-groups) SELECT_GROUPS="${2:?}"; shift 2 ;;
        --exclude-chunks) EXCLUDE_CHUNKS="${2:?}"; shift 2 ;;
        --index-dir) INDEX_DIR="${2:?}"; shift 2 ;;
        --partition) PARTITION="${2:?}"; shift 2 ;;
        --parallel) MAX_PARALLEL="${2:?}"; shift 2 ;;
        --skip-str) SKIP_STR=1; shift ;; # Флаг без отдельного значения.
        --validate-only) VALIDATE_ONLY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown argument: $1" ;; #если в аргументе ошибка, то скрипт выдаст ошибку
    esac
done

# Проверяем аргументы запуска
[[ "$SAMPLE" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || die 'Specify safe --sample ID'
[[ "$REGION" =~ ^[A-Za-z0-9_.-]+$ ]] || die '--region must be a contig name (e.g. chr22)'
if (( !VALIDATE_ONLY )); then
    [[ "$PARTITION" =~ ^[A-Za-z0-9_.-]+$ ]] || die 'Specify --partition for your SLURM cluster'
fi
[[ "$MAX_PARALLEL" =~ ^[1-9][0-9]*$ ]] || die '--parallel must be positive'
[[ -n "$REF" && -s "$REF" && -s "${REF}.fai" ]] || die 'Reference FASTA and .fai are required'
if [[ -n "$FASTQ_DIR" && -n "$PAIRS_TSV" ]] || [[ -z "$FASTQ_DIR" && -z "$PAIRS_TSV" ]]; then
    die 'Use exactly one of --fastq-dir and --pairs-tsv' #выбор способа передачи fastq-файлов
fi
[[ "$SKIP_STR" == 1 || -n "$STR_CATALOG" ]] || die 'Supply --str-catalog or --skip-str' #каталог STR-локусов указать
if [[ -n "$TRUTH_VCF" && -z "$TRUTH_BED" ]] || [[ -z "$TRUTH_VCF" && -n "$TRUTH_BED" ]]; then
    die 'Supply BOTH --truth-vcf and --truth-bed'
fi
#Если выбран бенчмаркинг, необходимо передать одновременно: Эталонный VCF — какие варианты действительно присутствуют в образце.
#BED высокодостоверных областей — где сравнение с эталоном допустимо.

# Нормализация путей и проверки
REF="$(abspath "$REF")"; REF_DIR="$(dirname "$REF")"; REF_NAME="$(basename "$REF")"
[[ -z "$FASTQ_DIR" ]] || FASTQ_DIR="$(abspath "$FASTQ_DIR")"
[[ -z "$PAIRS_TSV" ]] || PAIRS_TSV="$(abspath "$PAIRS_TSV")"
[[ -z "$STR_CATALOG" ]] || STR_CATALOG="$(abspath "$STR_CATALOG")"
[[ -z "$TRUTH_VCF" ]] || TRUTH_VCF="$(abspath "$TRUTH_VCF")"
[[ -z "$TRUTH_BED" ]] || TRUTH_BED="$(abspath "$TRUTH_BED")"
[[ -z "$SELECT_GROUPS" ]] || SELECT_GROUPS="$(abspath "$SELECT_GROUPS")"
[[ -z "$EXCLUDE_CHUNKS" ]] || EXCLUDE_CHUNKS="$(abspath "$EXCLUDE_CHUNKS")"
[[ -n "$RUN_DIR" ]] || RUN_DIR="${PROJECT_DIR}/results/runs/${SAMPLE}_${REGION}"
RUN_DIR="$(abspath "$RUN_DIR")" #папка результатов
[[ -n "$INDEX_DIR" ]] || INDEX_DIR="${PROJECT_DIR}/reference/bwa_mem2/$(printf '%s\n' "$REF" | sha256sum | cut -c1-12)"
INDEX_DIR="$(abspath "$INDEX_DIR")"; INDEX_PREFIX="${INDEX_DIR}/ref"; INDEX_DONE="${INDEX_DIR}/index.complete"

for f in "$SELECT_GROUPS" "$EXCLUDE_CHUNKS" "$STR_CATALOG" "$TRUTH_VCF" "$TRUTH_BED" "$PAIRS_TSV"; do
    [[ -z "$f" || -s "$f" ]] || die "Missing or empty file: $f"
done
[[ "$SKIP_STR" == 1 ]] || [[ -s "$STR_CATALOG" ]] || die 'STR catalog is required'
[[ -z "$TRUTH_VCF" || -s "${TRUTH_VCF}.tbi" || -s "${TRUTH_VCF}.csi" ]] || die 'Indexed truth VCF required'
[[ -z "$FASTQ_DIR" || -d "$FASTQ_DIR" ]] || die "Missing FASTQ dir: $FASTQ_DIR"
awk -v chrom="$REGION" '$1==chrom{found=1} END{exit !found}' "${REF}.fai" || die "Region $REGION not in FASTA index"

# Проверка доступности программ
for cmd in python3 realpath sha256sum; do
    command -v "$cmd" >/dev/null || die "Missing executable: $cmd"
done
if (( !VALIDATE_ONLY )); then
    for cmd in docker singularity sbatch scontrol squeue; do
        command -v "$cmd" >/dev/null || die "Missing executable: $cmd"
    done
fi

# Структура выходных файлов
LANE_DIR="$RUN_DIR/lanes"; META_DIR="$RUN_DIR/meta"; LOG_DIR="$RUN_DIR/logs"
WGS_MERGED="$RUN_DIR/wgs/${SAMPLE}.merged.bam"
WGS_BAM="$RUN_DIR/wgs/${SAMPLE}.markdup.bam"
REGION_BAM="$RUN_DIR/bam/${SAMPLE}.${REGION}.bam"
DV_VCF="$RUN_DIR/snp_indel/${SAMPLE}.${REGION}.vcf.gz"
STR_PREFIX="$RUN_DIR/str/${SAMPLE}.${REGION}.str"
STR_VCF="${STR_PREFIX}.vcf"; STR_JSON="${STR_PREFIX}.json"
BENCH_PREFIX="$RUN_DIR/benchmark/${SAMPLE}.${REGION}"
BENCH_CSV="${BENCH_PREFIX}.summary.csv"
QC_REPORT="$RUN_DIR/qc/summary_final.txt"
mkdir -p "$LANE_DIR" "$META_DIR" "$LOG_DIR" "$RUN_DIR"/{wgs,bam,snp_indel,str,benchmark,qc}

# Build a deterministic manifest and reject a changed run input on re-submission.
python3 "$PROJECT_DIR/scripts/prepare_manifest.py" "$FASTQ_DIR" "$PAIRS_TSV" "$SELECT_GROUPS" "$EXCLUDE_CHUNKS" "$META_DIR" "$SAMPLE" "$REF" "$REGION" "$STR_CATALOG" "$TRUTH_VCF" "$TRUTH_BED" "$SKIP_STR"
# Filter a full-genome STR catalog down to the requested contig, preserving locus JSON.
if (( !SKIP_STR )); then
    python3 "$PROJECT_DIR/scripts/filter_str_catalog.py" "$STR_CATALOG" "$META_DIR/str_catalog.region.json" "$REGION"
fi
if [[ -n "$TRUTH_VCF" ]]; then
    awk -v region="$REGION" '$1==region' "$TRUTH_BED" > "$META_DIR/confident_region.bed"
    [[ -s "$META_DIR/confident_region.bed" ]] || die 'No truth BED intervals for region'
fi
if (( VALIDATE_ONLY )); then # Итоги предварительной валидации
    echo 'Validation complete. No Docker images built and no SLURM jobs submitted.'
    exit 0
fi

# Image building is split from computation; no raw FASTQs baked into images.
mkdir -p "$PROJECT_DIR/images" "$INDEX_DIR"
IMAGE_DIR="$PROJECT_DIR/images" #определяем пути к sif-образам
ALIGN_SIF="$IMAGE_DIR/bwa-mem2-samtools_2.3.sif"
SAMTOOLS_SIF="$IMAGE_DIR/samtools_1.24.sif"
DV_SIF="$IMAGE_DIR/deepvariant_1.10.0.sif"
STR_SIF="$IMAGE_DIR/expansionhunter_5.0.0.sif"
HAPPY_SIF="$IMAGE_DIR/happy_0.3.15.sif"

build_sif() { #ключевая функция контейнеризации в нашем пайплайне
    local tag="$1" context="$2" sif="$3" archive
    [[ -s "$sif" ]] && { echo "Reusing SIF: $sif"; return; }
    archive="${sif%.sif}.tar"
    docker buildx build --platform linux/amd64 --load -t "$tag" -f "$context/Dockerfile" "$context"
    docker save -o "$archive" "$tag" #экспортируем Докер-образ в .TAR (тк в наш сервер среде прям доступ Singularity к Docker Daemon проблематичен)
    singularity build "$sif" "docker-archive:${archive}" #создание singluarity-образа из докер-архив-образа
    rm -f "$archive"
}

# Refuse double submissions if controller cannot be consulted.
if ! scontrol ping | grep -q 'is UP'; then die 'SLURM controller is unavailable'; fi
# Jobname convention is run-independent, so prevent overlap via persisted active job list.
ACTIVE="$META_DIR/submitted_jobs.tsv"
if [[ -s "$ACTIVE" ]]; then
    while IFS=$'\t' read -r jid name; do
        [[ "$jid" =~ ^[0-9]+$ ]] || continue
        if squeue -h -j "$jid" -o '%i' | grep -q .; then
            die "Old job still in SLURM ($jid: $name). Resolve it before rerunning."
        fi
    done < "$ACTIVE"
fi
: > "$ACTIVE"

build_sif 'universal-align:2.3' "$PROJECT_DIR/docker/align" "$ALIGN_SIF"
build_sif 'universal-samtools:1.24' "$PROJECT_DIR/docker/bam" "$SAMTOOLS_SIF"
build_sif 'universal-deepvariant:1.10.0' "$PROJECT_DIR/docker/deepvariant" "$DV_SIF"
if (( !SKIP_STR )); then build_sif 'universal-str:5.0.0' "$PROJECT_DIR/docker/str" "$STR_SIF"; fi
if [[ -n "$TRUTH_VCF" ]]; then build_sif 'universal-happy:0.3.15' "$PROJECT_DIR/docker/benchmark" "$HAPPY_SIF"; fi

# Reference-specific BWA index metadata; only reuse an index with a matching signature.
refstat="$(stat -c '%s %Y' "$REF")"
printf '%s\t%s\n' "$REF" "$refstat" > "$META_DIR/reference.signature"
# Index identity checked below only if alignment needs to run.

#экспортируем переменные окружения (это важно для передачи инфы в SLURM-задания)
export PROJECT_DIR SAMPLE REF_DIR REF_NAME REGION RUN_DIR LANE_DIR META_DIR LOG_DIR \
    INDEX_DIR INDEX_PREFIX INDEX_DONE ALIGN_SIF SAMTOOLS_SIF DV_SIF STR_SIF \
    HAPPY_SIF TRUTH_VCF TRUTH_BED \
    WGS_MERGED WGS_BAM REGION_BAM DV_VCF STR_PREFIX STR_VCF STR_JSON \
    BENCH_PREFIX BENCH_CSV QC_REPORT

submit() { #функция для автоматической отправки SLURM-заданий 
    local stage="$1" depend="$2"; shift 2
    local jid dep_args=()
    [[ -z "$depend" ]] || dep_args+=("--dependency=afterok:${depend}")
    jid=$(sbatch --parsable --export=ALL --partition="$PARTITION" "${dep_args[@]}" "$@")
    jid="${jid%%;*}"
    [[ "$jid" =~ ^[0-9]+$ ]] || die "Invalid sbatch response: $jid"
    printf '%s\t%s\n' "$jid" "$stage" >> "$ACTIVE"
    echo "Submitted $stage: $jid" >&2
    printf '%s' "$jid"
}

# Job 1: index full reference, only if there are missing alignments.
MISSING=(); task=0
while IFS=$'\t' read -r rg lb; do
    if [[ -s "$LANE_DIR/${rg}.bam" && -s "$LANE_DIR/${rg}.done" ]]; then
        :
    elif [[ -e "$LANE_DIR/${rg}.bam" || -e "$LANE_DIR/${rg}.done" ]]; then
        die "Partial/incomplete alignment for $rg. Inspect before retrying."
    else
        MISSING+=("$task")
    fi
    ((task+=1))
done < "$META_DIR/groups.tsv"

INDEX_JOB=""; ALIGN_JOB=""; MERGE_JOB=""; MARK_JOB=""; EXTRACT_JOB=""
DV_JOB=""; STR_JOB=""; HAPPY_JOB=""; QC_JOB=""
if (( ${#MISSING[@]} > 0 )) && [[ -s "$INDEX_DONE" ]]; then
    [[ -s "${INDEX_PREFIX}.bwt.2bit.64" ]] || die "BWA index files missing: ${INDEX_PREFIX}.*"
    if [[ -s "$INDEX_DIR/reference.signature" ]]; then
        cmp -s "$META_DIR/reference.signature" "$INDEX_DIR/reference.signature" || \
            die "Existing index signature differs from FASTA: $INDEX_DIR"

    else
        die "Existing index has no reference.signature; choose a new --index-dir"
    fi
fi
if (( ${#MISSING[@]} > 0 )) && [[ ! -s "$INDEX_DONE" ]]; then
    INDEX_JOB=$(submit index '' \
        --output="$LOG_DIR/index_%j.out" --error="$LOG_DIR/index_%j.err" "$PROJECT_DIR/jobs/index.sbatch"
    )
fi

# Job 2: align each chunk directly (no gzip concatenation), then merge chunk BAMs.
if (( ${#MISSING[@]} > 0 )); then
    ARR=$(IFS=,; echo "${MISSING[*]}") # Индексы read groups, требующих выравнивания.
    ALIGN_JOB=$(submit align "$INDEX_JOB" \
        --array="${ARR}%${MAX_PARALLEL}" \
        --output="$LOG_DIR/align_%A_%a.out" --error="$LOG_DIR/align_%A_%a.err" "$PROJECT_DIR/jobs/align.sbatch"
    )
fi

# Job 3: merge read-group BAMs; enforce completeness even if dependency changed.
#Проверка нужно ли объединять BAM файлы
if [[ -s "$WGS_MERGED" && -s "$RUN_DIR/wgs/merge.done" ]]; then
    echo 'Reusing WGS merge'
else
    [[ ! -e "$WGS_MERGED" ]] || die 'Partial merged WGS output exists'
    MERGE_JOB=$(submit merge "$ALIGN_JOB" \
        --output="$LOG_DIR/merge_%j.out" --error="$LOG_DIR/merge_%j.err" "$PROJECT_DIR/jobs/merge.sbatch"
    )
fi

# Job 4: samtools markdup and WGS index. Chunk-level fixmate already added MC/ms.
if [[ -s "$WGS_BAM" && -s "$WGS_BAM.bai" ]]; then
    echo 'Reusing marked WGS BAM'
else #MarkDuplicates запускается только после успешного объединения BAM
    MARK_JOB=$(submit markdup "$MERGE_JOB" \
        --output="$LOG_DIR/markdup_%j.out" --error="$LOG_DIR/markdup_%j.err" "$PROJECT_DIR/jobs/markdup.sbatch"
    )
fi

# Job 5: regional coordinate-sorted BAM, indexed.
if [[ -s "$REGION_BAM" && -s "$REGION_BAM.bai" ]]; then
    echo "Reusing region BAM: $REGION" #проверяем есть ли уже такой региональный ВАМ-файл
else
    EXTRACT_JOB=$(submit extract "$MARK_JOB" \
        --output="$LOG_DIR/extract_%j.out" --error="$LOG_DIR/extract_%j.err" "$PROJECT_DIR/jobs/extract.sbatch"
    )
fi

# Job 6: SNP/indel calling in selected region (default chr22).
if [[ -s "$DV_VCF" && -s "$DV_VCF.tbi" ]]; then
    echo 'Reusing DeepVariant VCF'
else
    DV_JOB=$(submit deepvariant "$EXTRACT_JOB" \
        --output="$LOG_DIR/deepvariant_%j.out" --error="$LOG_DIR/deepvariant_%j.err" "$PROJECT_DIR/jobs/deepvariant.sbatch"
    )
fi

# Job 7: STR genotyping from user-specified matching-assembly catalog (optional).
if (( !SKIP_STR )); then
    if [[ -s "$STR_VCF" && -s "$STR_JSON" ]]; then
        echo 'Reusing STR results'
    else
        STR_JOB=$(submit str "$EXTRACT_JOB" \
            --output="$LOG_DIR/str_%j.out" --error="$LOG_DIR/str_%j.err" "$PROJECT_DIR/jobs/str.sbatch"
        )
    fi
fi

# Job 8: БЭНЧМАРКИНГ SNP/indels с помощью GIAB и hap.py
if [[ -n "$TRUTH_VCF" ]]; then
    if [[ -s "$BENCH_CSV" ]]; then #проверяем не выполнен ли бенчмаркинг ранее
        echo 'Reusing hap.py benchmark'
    else
        HAPPY_JOB=$(submit happy "$DV_JOB" \
            --output="$LOG_DIR/happy_%j.out" --error="$LOG_DIR/happy_%j.err" "$PROJECT_DIR/jobs/benchmark.sbatch"
        )
    fi
fi

# Job 9: final QC only after successful upstream stages.
#Собираем зависимости всех заданий
if [[ -s "$QC_REPORT" ]]; then
    echo "Reusing final report: $QC_REPORT"
else
    deps=()
    for job in "$INDEX_JOB" "$ALIGN_JOB" "$MERGE_JOB" "$MARK_JOB" "$EXTRACT_JOB" "$DV_JOB" "$STR_JOB" "$HAPPY_JOB"; do
        [[ -z "$job" ]] || deps+=("$job")
    done
    dep=""; if (( ${#deps[@]} )); then dep=$(IFS=:; echo "${deps[*]}"); fi
    QC_JOB=$(submit qc "$dep" \
        --output="$LOG_DIR/qc_%j.out" --error="$LOG_DIR/qc_%j.err" "$PROJECT_DIR/jobs/qc.sbatch"
    )
fi
printf '\nSubmitted stages; monitor: squeue -r -u "%s"\n' "${USER:-$(id -un)}"
printf 'Results: %s\n' "$QC_REPORT"
printf 'Logs: %s\n' "$LOG_DIR"
