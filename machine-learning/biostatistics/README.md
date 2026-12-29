# Biostatistics and Statistical Computing

**March 2026 - Mikhail Shishmakov MIPT**

## Comparing the Shapiro–Wilk and Anderson–Darling tests

Normality tests are frequently used to examine distributional assumptions in biological data analysis. A non-significant result, however, does not necessarily mean that the observations come from a normal distribution. This coursework experiment examines how the ability to detect a non-normal distribution changes with sample size.

[**Open the notebook**](Biostatistics_MIPT.ipynb) · [Machine Learning and Deep Learning](../)

## Experimental design

Two synthetic reference samples were generated: 113 observations from a standard normal distribution and 114 from an exponential distribution with scale 1. For each reference sample, 50 bootstrap replicates were drawn for every combination of resampled size (5, 20, 50 or 90) and significance level (0.05 or 0.01).

| Test | Decision rule |
| --- | --- |
| Shapiro–Wilk | Reject normality if the p-value is below the significance level |
| Anderson–Darling | Reject normality if the test statistic exceeds the corresponding critical value |

The measured quantity is the empirical proportion of non-rejections for the normal reference and the proportion of rejections for the exponential reference.

## Results

![Comparison of normality tests across bootstrap sample sizes and significance levels](figures/normality-test-performance.png)

At the 5% significance level, the empirical rejection rates for the exponential reference were:

| Resampled size | Shapiro–Wilk | Anderson–Darling |
| ---: | ---: | ---: |
| 5 | 22% | 22% |
| 20 | 82% | 78% |
| 50 | 100% | 100% |
| 90 | 100% | 100% |

These results are conditional on the two finite reference samples and 50 replicates per setting; they are not exact population-level power estimates. The experiment demonstrates why non-rejection is not proof of normality, particularly when biological sample sizes are small.

## Reproduce the experiment

Install the dependencies and open the notebook in a Jupyter-compatible editor with this project as the working directory.

```bash
python -m pip install -r requirements.txt
```

All data are generated in the notebook from a fixed random seed. The table and chart share the same bootstrap results. SciPy is pinned to the tested version because the Anderson–Darling critical-value interface used in this coursework is being deprecated.
