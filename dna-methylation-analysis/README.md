# DNA methylation in pediatric acute leukemia

## 2,000+ leukemia tumor samples

**Mikhail Shishmakov** · Oxford Nanopore sequencing · Computational epigenomics · Classifier in development

**Can genome-wide DNA methylation profiles help distinguish cytogenetic groups of pediatric acute leukemia?** This ongoing research combines unsupervised analysis of methylomes with independently recorded cytogenetic annotations and the development of a supervised classifier for previously unseen patients. The project encompasses **2,000+ leukemia tumor specimens**. Each analysis uses the subset meeting its quality-control and annotation requirements. Detailed cohort composition, subgroup sizes, group-specific findings and unpublished statistics are withheld.

## 🔒 PUBLIC RELEASE AFTER JOURNAL PUBLICATION

> [!IMPORTANT]
> **We intend to make approved project source code and research results publicly available only after our article has been published in a scientific journal, subject to the rights holder’s authorization and applicable data-governance requirements.**
>
> Until then, the code and results remain confidential and access is restricted. Both are the property of **ООО «Биотек-кампус» (Biotech-Campus LLC, Moscow, Russia)**.
>
> Patient-level data will remain confidential. The linked C files are from the publicly available metilene distribution. The numerical example uses synthetic inputs and does not represent patient data or project results. This README is a high-level research overview, not a disclosure of the confidential implementation or findings.

## Research objectives

| Scale of analysis | Research question |
| --- | --- |
| [Genome-wide profiles](#sample-structure) | How does genomic window resolution affect representation of methylation patterns? |
| [Sample neighborhoods](#sample-structure) | Can unsupervised structure be related to independently established cytogenetic annotations? |
| [Individual CpG sites and regions](#regional-methylation) | How can coordinated methylation differences across neighboring CpG sites be identified and assessed? |
| [Regulatory context](#regulatory-interpretation) | How can public regulatory annotations and published ChIP-seq data inform follow-up studies of gene regulation? |
| [Statistical software](#statistical-audit-of-metilene) | How can multiple-testing adjustments be independently checked using synthetic inputs and public code? |

We plan to [integrate RNA-seq, ChIP-seq and ATAC-seq results](#planned-integration-with-rna-seq-chip-seq-and-atac-seq) to investigate how these patterns relate to gene regulation. Predictive performance on new patients remains to be evaluated.

[Clinical context](#clinical-context) · [Classifier](#classifier-development) · [Workflow](#analysis-workflow) · [Clustering](#sample-structure) · [Regional analysis](#regional-methylation) · [Statistical audit](#statistical-audit-of-metilene) · [Validation](#validation-and-next-steps) · [References](#references)

## Clinical context

The distribution of acute leukemia changes with age. [Acute lymphoblastic leukemia (ALL)](https://www.cancer.org/cancer/types/leukemia-in-children/key-statistics.html) predominates in children and adolescents, while [acute myeloid leukemia (AML)](https://www.cancer.gov/types/leukemia/research) is the most common acute leukemia in adults. This matters when evaluating a classifier. A model can achieve high overall accuracy by favoring the most common group and still miss rarer subtypes.

| Clinical category | Why it matters for classification |
| --- | --- |
| [B-cell and T-cell ALL](https://www.cancer.gov/types/leukemia/hp/child-all-treatment-pdq) | Recognizing a lymphoid lineage is only the first step. We want to know whether methylation can distinguish cytogenetic groups within a lineage. |
| Acute myeloid leukemia (AML) | The age distribution makes it important to evaluate performance in the intended pediatric population. |
| [Mixed-phenotype acute leukemia (MPAL)](https://pubmed.ncbi.nlm.nih.gov/40117899/) | Evidence of more than one lineage illustrates why a classifier should be able to flag uncertain cases for review. |

These categories illustrate the clinical problem. The exact prediction labels and their frequencies remain private.

### How early could a methylation profile be informative?

Nanopore sequencing makes it possible to analyze reads as they accumulate. A classifier that works with partial methylation profiles could provide an early indication of subtype while the laboratory completes confirmatory testing.

[Steinicke et al., *Nature Genetics* (2025), Figure 7a](https://www.nature.com/articles/s41588-025-02321-z/figures/7) illustrates this potential in the first adult case from the prospective MARLIN study.

| Elapsed time in the published case | Information available |
| --- | --- |
| **96 minutes** | MARLIN produced a methylation-class prediction after 56 minutes of sample processing and 40 minutes of nanopore sequencing. |
| **4 days** | The clinical team established the final diagnosis using conventional testing, including molecular and cytogenetic findings. |

The early prediction and the final diagnosis answered different questions. **These times come from an external study.** Our pediatric classifier is under development. We have yet to establish its turnaround time or clinical utility.

## Classifier development

**Can we predict a cytogenetic group for a patient the model has never seen?** We are developing a supervised multiclass classifier using methylation profiles paired with established cytogenetic annotations. The first comparison will test whether nonlinear models improve on simpler approaches when many genomic features are correlated.

### Models under consideration

| Model | Status | What we want to learn |
| --- | --- | --- |
| **Random Forest** | Planned | How well does combining trees trained on resampled observations and random feature subsets capture nonlinear methylation patterns? |
| **XGBoost** | Planned | Can regularized boosting recover interactions between genomic regions that improve recall in less frequent groups? |
| **CatBoost** | Planned | How does a second boosting implementation perform on the same numerical features and patient splits? |
| **Multilayer perceptron (MLP)** | Planned | Does a neural network learn useful combinations of methylation features beyond those captured by tree ensembles? |
| **Elastic-net multinomial logistic regression** | Candidate baseline | How much can a regularized linear model explain when nearby windows are correlated? |
| **Linear support vector machine (SVM)** | Candidate baseline | Are the groups separable by linear boundaries in a high-dimensional feature space? |
| **SVM with radial basis function (RBF) kernel** | Planned | Can nonlinear decision boundaries improve subtype discrimination compared with linear SVM? |
| **Nearest shrunken centroids** | Additional candidate | Can a compact set of group-specific methylation patterns support competitive predictions? |

### How we plan to compare models

- **Compare linear and RBF SVM.** Tune the regularization parameter `C` for both models and the kernel parameter `gamma` for RBF SVM within the training folds. Compare their performance on the same scaled methylation features or training-derived principal components.
- **Use the same patient splits for every model.** Keep all specimens from a patient in one fold. Fit imputation, scaling, feature selection and any PCA transformation on training data only. Tune models in inner folds and estimate performance in held-out outer folds.
- **Check for information leakage.** If candidate DMRs become predictors, repeat region discovery within each training fold. Selecting regions once using all patient labels would give the model access to information from the evaluation set.
- **Look beyond accuracy.** Compare macro-F1, per-group precision and recall, and confusion matrices. For models that report probabilities or can be calibrated, assess calibration on training-derived validation splits and quantify abstention across confidence thresholds.
- **Test earlier predictions.** Evaluate progressively sparser profiles to see how much information is needed for a stable prediction. A prospective timing study would also need to include DNA extraction, library preparation, sequencing, processing and review.

## Analysis workflow

I use Python and Linux command-line tools to turn Oxford Nanopore methylation calls into two complementary representations. Fixed genomic windows support sample comparisons. Individual CpG profiles preserve the local detail needed to find candidate regions without imposing window boundaries.

```mermaid
flowchart TD
    A["Nanopore sequencing and bedMethyl files"] --> B["5mC filtering and sample QC"]
    B --> C["Select eligible samples"]
    C --> D["Aggregate and check genomic windows"]
    C --> E["Single-CpG profiles by group"]
    D --> F["Variable windows, centering and PCA"]
    F --> G["Clustering and visualization"]
    G --> H["Compare with cytogenetic labels"]
    D --> I["Patient-level split"]
    I --> J["Fit features and compare classifiers"]
    E --> K["Candidate DMRs with metilene"]
    K --> L["Statistical audit and annotation"]
```

The supervised branch starts with per-sample measurements. Sample-independent coordinate definitions may be established in advance, but cross-sample availability filtering, feature selection, imputation and other learned transformations are fitted only within the training patients of each fold. The exploratory clustering branch can use the full analysis subset because its purpose is to describe sample structure.

| Research question | Analytical approach | What remains open |
| --- | --- | --- |
| How should samples with uneven coverage be compared? | Coverage-weighted methylation matrices and genomic window representations. | How sensitive are the patterns to coverage, missingness and technical batches? |
| Do similar methylomes correspond to known groups? | Sample graphs, Leiden clustering and comparison with cytogenetic annotations. | Which relationships are stable under resampling and in independent data? |
| Where do groups differ? | Differentially methylated region (DMR) discovery and regulatory annotation. | Which regional differences replicate in independent cohorts? |
| Can these features support prediction? | Developing a classifier based on existing cytogenetic annotations. | How well would a model generalize to previously unseen patients? |

## From CpG calls to comparable profiles

I work with per-site modification counts in [bedMethyl format](https://software-docs.nanoporetech.com/modkit/intro_pileup.html). I focus on 5-methylcytosine (5mC) at CpG sites and keep it distinct from 5-hydroxymethylcytosine (5hmC).

**Why separate these modifications?** A [published study in AML](https://pubmed.ncbi.nlm.nih.gov/28039446/) linked lower 5hmC levels to alterations in TET2 or IDH1/2. Combining both modifications into one feature could obscure differences in how each varies across samples. The primary analysis therefore uses 5mC as the modification of interest.

| Check | Why it matters |
| --- | --- |
| Sample identity and metadata | Reconcile sample records with patient-level annotations and apply documented exclusions consistently. |
| Reference genome and coordinates | Check that CpG positions agree with the reference sequence before intersecting intervals from different sources. |
| Valid coverage and CpG counts | Distinguish a window supported by many sites from one dominated by reads at a few sites. |
| Cross-sample availability | Limit the influence of windows observed in only a small fraction of samples. Missing coverage carries different information from a measured zero. |
| Global methylation and variability | Examine sample-wide shifts alongside local variation before interpreting the leading principal components. |

For each sample, I pool counts within a genomic window $W$ to calculate the coverage-weighted methylation fraction $\beta_W$.

$$
\beta_W = \frac{\sum_{i \in W} m_i}{\sum_{i \in W} c_i}
$$

Here, $m_i$ counts valid 5mC calls at CpG $i$ and $c_i$ counts all valid calls at that site. A window with no valid calls has an undefined fraction. A covered window with no 5mC calls has a fraction of zero.

This estimator gives more weight to sites with deeper coverage. It answers a different question from the simple mean of per-site fractions, which weights every CpG equally. I retain the number of contributing CpGs and the total coverage alongside each estimate so I can check what supports it.

## Sample structure

I compared broad and fine genomic windows. Broad windows pool more observations but can dilute localized differences. Finer windows preserve local detail at the cost of more variable coverage. I also examined how centering each sample and selecting variable windows changed the structure of the data.

| Method | Role in the analysis |
| --- | --- |
| Principal component analysis (PCA) | Summarize correlated windows and examine how major axes relate to global methylation and coverage. |
| K-means and Gaussian mixture models (GMMs) | Compare assignment to the nearest cluster center with probabilistic membership in overlapping groups. |
| Agglomerative clustering | Examine how sample groups merge across a hierarchy of similarities. |
| UMAP and t-SNE | Visualize local neighborhoods and inspect samples whose annotations differ from those of nearby samples. |
| Nearest-neighbor graph and Leiden | Define communities in principal-component space and compare partitions across clustering resolutions. |
| Adjusted Rand index (ARI) and normalized mutual information (NMI) | Measure agreement between clusters and cytogenetic labels on the annotated subset. |

**Why compare clusters with labels after clustering?** Cytogenetic annotations provide an external reference for interpreting the graph. They do not determine its edges. A compact group on a two-dimensional map can look convincing even when its membership changes with preprocessing or clustering resolution.

I also examine agreement from both directions. A cluster can consist almost entirely of one cytogenetic group while capturing only a small fraction of that group's patients. Looking at cluster purity alongside the fraction of the group recovered makes that distinction visible.

## Regional methylation

For predefined group comparisons, I use **metilene** on single-CpG methylation fractions. Its segmentation procedure searches for contiguous regions with differences between groups. The regional analysis uses the two-dimensional Kolmogorov–Smirnov test (2D-KS). I use the raw 2D-KS p-value as the starting point for the statistical audit.

I keep three questions separate when reviewing a candidate DMR.

| Question | Evidence I examine | Interpretation |
| --- | --- | --- |
| How large is the difference? | Group means and their signed difference, $\Delta\beta = \bar{\beta}_A - \bar{\beta}_B$ | A positive value means higher methylation in group A. Reversing the comparison reverses the sign. |
| How consistent is the pattern? | Per-sample distributions, individual CpG profiles and coverage | A regional average can conceal heterogeneous samples or a small number of influential sites. |
| How strong is the statistical evidence? | Raw 2D-KS p-values, the testing family and independently checked adjustments | Effect size and statistical significance answer different questions. A region can pass an effect-size filter without passing an FDR threshold. |

### Regulatory interpretation

I intersect candidate regions with transcript-specific promoters and published transcription factor binding peaks from ChIP-seq. I examine gains and losses of methylation separately and distinguish individual regions, region–promoter associations and unique genes. One region can overlap several alternative promoters of the same gene.

A useful distinction is whether the **same genomic interval** overlaps a DMR, a binding peak and a promoter. A broad peak can touch a DMR at one end and a promoter at the other without any bases shared by all three. I distinguish these cases when prioritizing candidates.

Published binding data provide context from a separate experiment. An overlap suggests a hypothesis to test. Establishing binding in these samples or an effect on gene expression requires additional evidence.

## Statistical audit of metilene

In a separate synthetic test of publicly available metilene v0.2.8 C routines, I reproduced an apparent ranking error. The demonstration below uses invented values and is independent of the confidential cohort.

### How a sorting decision changes BH correction

A useful diagnostic check is whether an adjusted p-value lies below its corresponding raw p-value. Such a result violates a basic property of the standard Benjamini–Hochberg (BH) procedure.

For a family of $M$ tests, sort the raw p-values in ascending order. The BH adjustment at rank $i$ takes the smallest scaled value from that rank onward, capped at one.

$$
p^{\mathrm{BH}}_{(i)} = \min\left(1, \min_{j \ge i} \frac{M}{j}p_{(j)}\right).
$$

Every later p-value is at least as large as $p_{(i)}$, and every multiplier $M/j$ is at least one. The adjusted value therefore cannot fall below $p_{(i)}$ **if the ordering is correct**.

In the archived v0.2.8 implementation, the BH routine sorts p-values, scales them by rank and takes a running minimum from the end of the list. The comparator treats two double-precision values as equal when their absolute difference is at most `FLT_EPSILON * FLT_MIN`. On the test platform, this is about $1.4 \times 10^{-45}$. Distinct p-values below that scale can trade places during sorting. The running minimum can then propagate a smaller value to the wrong test.

### A synthetic reproduction

I tested the archived `cmp_dbl`, `quickSort` and `benjamini_hochberg_correction` functions in a small C test harness with replacement memory and stack helpers. The test uses two invented p-values and a family size of two. I checked the expected values independently with [SciPy's BH implementation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.false_discovery_control.html).

| Raw p-value in input order | Standard BH | Archived C routines |
| ---: | ---: | ---: |
| `1e-80` | `2e-80` | `1e-80` |
| `1e-60` | `1e-60` | `1e-80` |

For the second input, the archived routines returned an adjusted value **smaller than the raw value**. Reversing the input order produced the correct adjustment for both tests. A valid BH implementation gives each hypothesis the same adjusted value regardless of input order.

This demonstrates a failure in the archived routines for these inputs. It does not establish that every release or compiled binary behaves identically, or that the issue changes any particular biological conclusion.

### Original release and C source

The [University of Leipzig release page](https://legacy.bioinf.uni-leipzig.de/Software/metilene/Downloads/) lists the [authors' v0.2.8 source archive](http://www.bioinf.uni-leipzig.de/Software/metilene/metilene_v02-8.tar.gz). The legacy site or pinned file views can be unavailable; the [public metilene fork](https://gitlab.leibniz-fli.de/kriege/metilene) provides an alternative entry point. The file links below point directly to the [v0.2.8 import preserved in Konstantin Riege's GitLab fork](https://gitlab.leibniz-fli.de/kriege/metilene/-/commit/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708). They are pinned to that revision.

| Source file | What to inspect |
| --- | --- |
| [`src/mtc.c`, lines 94–109](https://gitlab.leibniz-fli.de/kriege/metilene/-/blob/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/mtc.c#L94-109) · [raw C](https://gitlab.leibniz-fli.de/kriege/metilene/-/raw/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/mtc.c) | Christian Otto's BH routine passes `cmp_dbl` to the sorter and applies the reverse running minimum. |
| [`src/sort.c`, lines 27–80](https://gitlab.leibniz-fli.de/kriege/metilene/-/blob/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/sort.c#L27-80) · [raw C](https://gitlab.leibniz-fli.de/kriege/metilene/-/raw/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/sort.c) | Steve Hoffmann's comparator and quicksort show how unequal values can compare as ties and exchange positions. |
| [`src/metseg.c`, lines 2552–2568](https://gitlab.leibniz-fli.de/kriege/metilene/-/blob/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/metseg.c#L2552-2568) · [raw C](https://gitlab.leibniz-fli.de/kriege/metilene/-/raw/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/metseg.c) | Frank Jühling and Steve Hoffmann's output logic calls the correction routine before applying the final methylation-difference filter. |

### Implications for statistical validation

The potential defect concerns adjusted significance; it does not by itself establish an error in segment boundaries or raw regional tests. The regional multiple-testing adjustment has been recalculated independently. No study-specific raw or adjusted values, region counts or biological conclusions are disclosed here.

Recalculating BH on the printed rows alone would miss an important detail. The archived implementation supplies a [separate test count](https://gitlab.leibniz-fli.de/kriege/metilene/-/blob/2458f7a053ba7b3a6ae3e4a73ea9308d77f39708/src/mtc.c#L35-52) to the correction routine, and the final output filter can omit regions that participated in ranking. The number of printed rows therefore cannot be assumed to equal the number of hypotheses.

For comparison, when only a subset of p-values is available, [R's `p.adjust`](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) with a justified larger test count treats missing BH p-values as one. That gives a conservative sensitivity check for the retained values. It cannot reconstruct the missing ranks or resolve the separate question of statistical calibration after data-driven segmentation.

## Validation and next steps

### Planned integration with RNA-seq, ChIP-seq and ATAC-seq

We plan to integrate our DNA methylation findings with **RNA-seq, ChIP-seq and ATAC-seq** results. Our initial annotation used published ChIP-seq peaks. The next question is whether several types of molecular evidence point to the same regulatory regions and genes.

| Assay | Question for the joint analysis |
| --- | --- |
| **RNA-seq** | Do genes linked to candidate methylation changes also differ in expression between groups? |
| **ChIP-seq** | Which candidate regions show evidence of transcription factor binding or relevant histone modifications in comparable cell populations? |
| **ATAC-seq** | Do differences in DNA methylation coincide with changes in chromatin accessibility at the same sites? |

Where matched samples are available, we will test whether these signals vary together across patients. For data from separate cohorts, we will compare group-level patterns. Agreement across assays will help prioritize hypotheses for experimental testing.

### Additional validation priorities

| Priority | Planned evaluation |
| --- | --- |
| Technical variability | Compare neighborhoods and principal components with sequencing runs, processing batches, coverage and available measures of sample composition. |
| Stability of sample structure | Repeat feature selection and clustering under resampling. Track which samples consistently remain neighbors. |
| Regulatory enrichment | Compare observed overlaps with a background drawn from regions that could actually be assessed, accounting for features such as CpG density and interval length. |
| Prediction stability | Determine how frequently a confident early classification changes as additional sequencing data arrive. |
| Independent validation | Test whether candidate patterns transfer to a separate cohort and investigate regulatory hypotheses with complementary molecular data. |

The classifier is a research tool. Clinical use would require independent validation and prospective evaluation in the intended population.

## References

- Steinicke T. L. et al. (2025). [Rapid epigenomic classification of acute leukemia](https://doi.org/10.1038/s41588-025-02321-z). *Nature Genetics*.
- Jühling F. et al. (2016). [metilene: fast and sensitive calling of differentially methylated regions from bisulfite sequencing data](https://doi.org/10.1101/gr.196394.115). *Genome Research*.
- Benjamini Y. and Hochberg Y. (1995). [Controlling the false discovery rate](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x). *Journal of the Royal Statistical Society, Series B*.
- Traag V. A., Waltman L. and van Eck N. J. (2019). [From Louvain to Leiden](https://doi.org/10.1038/s41598-019-41695-z). *Scientific Reports*.

[Portfolio](../)
