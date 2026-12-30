# Mikhail Shishmakov

**Computational biology · Machine learning · Cell biology and immunooncology**

I’m a master’s student in Algorithmic Biology at the Moscow Institute of Physics and Technology (MIPT). I hold a bachelor’s degree in Biology from Lomonosov Moscow State University. My work combines wet lab experience with computational analysis of genomic data.

## Projects

[Machine Learning and Deep Learning](#machine-learning-and-deep-learning) · [Bioinformatics Pipelines and Software Engineering](#bioinformatics-pipelines-and-software-engineering) · [DNA Methylation Analysis](#dna-methylation-analysis) · [Biology and Scientific Communication](#biology-and-scientific-communication)

### Machine Learning and Deep Learning

**[BloodMNIST · Blood cell classification](https://github.com/mikhailshish/mikhailshish/tree/main/machine-learning/bloodmnist-cnn)** · October–December 2026

I compared a baseline convolutional network, residual networks and AlexNet variants in PyTorch to classify blood cells from microscopy images. I selected a residual network at epoch 18 based on validation macro-F1 and kept that choice when another model scored slightly higher on the test set.

| Validation macro-F1 | Test macro-F1 | Test accuracy |
| ---: | ---: | ---: |
| 97.16% | **96.41%** | **96.61%** |

<details>
<summary>Training and evaluation notes</summary>

The selected model used SiLU activations and stochastic gradient descent. I trained each model with one random seed. The files I used lacked donor identifiers, so I could not verify whether any donors appeared in more than one split.

</details>

**[Machine learning labs · MIPT](https://github.com/mikhailshish/mikhailshish/tree/main/machine-learning/classical-machine-learning)** · February–May 2026

Four lab notebooks cover nonparametric regression with Nadaraya–Watson kernel smoothing, ridge regression and SVMs, AdaBoost with decision stumps, and K-means clustering with PCA. Each includes implementation, evaluation and interpretation of the results.

**[Adult Income Classification · MIPT Digital Department](machine-learning/classical-machine-learning/adult-income-classification/)** · 2026

I compared k-nearest neighbors and decision trees, tuned their hyperparameters using stratified cross-validation, and examined the effect of PCA on the UCI Adult benchmark. The selected decision tree achieved **84.38% test accuracy**.

**[Biostatistics and Statistical Computing · MIPT](machine-learning/biostatistics/)** · March 2026

I used bootstrap resampling to compare the Shapiro–Wilk and Anderson–Darling normality tests across different sample sizes and significance levels, illustrating why small samples can obscure departures from normality.

### Bioinformatics Pipelines and Software Engineering

[Coursework overview](https://github.com/mikhailshish/mikhailshish/tree/main/bioinformatics-engineering) · [DevOps source code](https://github.com/mikhailshish/mikhailshish/tree/main/bioinformatics-engineering/devops)

| Area | Work | Tools |
| --- | --- | --- |
| [WGS sequencing pipeline](bioinformatics-engineering/genomic-pipelines/) · October 2026 | Automated paired-end read alignment, whole-genome BAM preparation, regional SNP/indel and STR calling, and QC with Slurm job arrays and dependencies. | BWA-MEM2, SAMtools, DeepVariant, ExpansionHunter, SLURM, Singularity |
| [Genomic data analysis · GIAB trio](bioinformatics-engineering/hail/) · November 2026 | Built a whole-genome Hail VDS and MatrixTable, evaluated relatedness and independently audited 9.46 million ALT-level frequency records. | Hail, DeepVariant, Python, SLURM |
| [Automated CNV calling and genomic data integration](bioinformatics-engineering/airflow/) · December 2026 | Built an Airflow DAG for CNVpytor analysis, verified and reusable TSV/VCF artifacts, and authenticated, idempotent imports into Django; recorded 3,430 CNVs in an HG002 WGS run. | Apache Airflow, CNVpytor, Singularity, Django, PostgreSQL |
| [Genomic sample and variant registry](bioinformatics-engineering/django/) · December 2026 | Built a Django registry for genomic pipeline outputs, VCF/gVCF genotype evidence, versioned marker interpretations and authenticated sample/run dashboards. | Django, PostgreSQL, pysam, Python |
| DevOps | [Containerized a Flask service](https://github.com/mikhailshish/mikhailshish/tree/main/bioinformatics-engineering/devops/docker-flask) with configurable settings and a health endpoint. | Docker, Flask |
| DevOps | [Deployed a multi-service application locally](https://github.com/mikhailshish/mikhailshish/tree/main/bioinformatics-engineering/devops/docker-compose) with a reverse proxy, a persistent visit counter and cached responses. | Docker Compose, Nginx, PostgreSQL, Redis |

### DNA Methylation Analysis

[Research status](https://github.com/mikhailshish/mikhailshish/tree/main/dna-methylation-analysis) · This project is ongoing. The data, analysis code and unpublished results remain confidential.

### Biology and Scientific Communication

**[Oncogenetics · An illustrated guide to cancer biology](biology/)** · [Read the handbook (PDF)](biology/oncogenetics/Oncogenetics.pdf)

A 46-page English-language handbook that I compiled and designed based on Professor Natalia L. Lazarevich's course *Biology of the Tumor Cell* at Lomonosov Moscow State University. It organizes the molecular mechanisms of cancer into eleven illustrated chapters, with selected updates from the scientific literature through 2026.
