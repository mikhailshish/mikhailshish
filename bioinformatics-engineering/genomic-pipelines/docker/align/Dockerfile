FROM quay.io/biocontainers/bwa-mem2:2.3--he70b90d_0 AS bwa
FROM quay.io/biocontainers/samtools:1.24--h9dcdb79_1
COPY --from=bwa /usr/local/bin/bwa-mem2* /usr/local/bin/
WORKDIR /work
RUN bwa-mem2 version && samtools --version | head -n 2
