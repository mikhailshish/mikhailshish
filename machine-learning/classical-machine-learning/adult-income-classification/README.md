# Adult Income Classification

**MIPT Digital Department · May 2026 Mikhail Shishmakov**

A classical machine learning project comparing k-nearest neighbors (kNN) and decision trees on a binary income classification task. I investigated how feature preprocessing, hyperparameter selection and principal component analysis (PCA) affect the performance of both classifiers.

[**Open the notebook**](adult-income-classification.ipynb) · [Dataset](data/data.adult.csv) · [Classical machine learning projects](../)

| Best mean CV accuracy | Best test accuracy | Positive-class F1 | PCA dimensionality |
| :---: | :---: | :---: | :---: |
| 84.47% | **84.38%** | 66.57% | 63 → 29 |

## Dataset and objective

The objective is to predict whether annual income exceeds $50,000 using demographic, employment-related and numerical features from the UCI Adult (Census Income) dataset. This experiment uses the course-provided version of the dataset.

| | Sample count |
| --- | ---: |
| Original records | 16,280 |
| Records after removing incomplete observations | 15,347 |
| Training set (60%) | 9,208 |
| Held-out test set (40%) | 6,139 |

The positive class (`>50K`) represents approximately 26% of the cleaned dataset. In addition to accuracy, I report precision, recall and F1 for this class.

## Experimental workflow

1. **Data cleaning and exploration:** inspect the distributions, remove missing observations, encode the binary target and create a stratified train/test split (random seed 42).
2. **Feature preprocessing:** standardize six numerical features and one-hot encode seven categorical features, yielding 63 features.
3. **Hyperparameter tuning:** compare odd values of *k* from 1 to 31 and maximum tree depths from 1 to 20 using stratified five-fold cross-validation.
4. **Dimensionality reduction:** retain at least 95% of the variance with PCA and repeat the hyperparameter searches.
5. **Final evaluation:** refit each selected model on the training data and evaluate it on the separate test set.

The scaler, encoder and PCA were fitted on the outer training split. In the original experiment, their fitted transformations were fixed during cross-validation; the held-out test data were not used for fitting or tuning.

## Hyperparameter selection

![Cross-validation accuracy of kNN and decision trees, before and after PCA](figures/cv_hyperparameters.png)

*Mean cross-validation accuracy across five folds; shaded bands show the recorded t-based intervals. The decision tree reaches its highest mean accuracy at a depth of 6, while the original kNN peaks at 29 neighbors.*

## Principal component analysis

![Cumulative explained variance as a function of number of principal components](figures/pca_variance.png)

PCA retained **95.37%** of the training-set variance in 29 components, reducing the representation from 63 features by approximately 54%. The reduced representation was then used to train and compare both classifiers again.

## Results

| Model | Selected parameter | Mean CV accuracy | Test accuracy | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **Decision tree** | Depth = 6 | **84.47%** | **84.38%** | **73.86%** | 60.60% | **66.57%** |
| kNN | k = 29 | 83.15% | 83.06% | 69.76% | 60.03% | 64.53% |
| kNN + PCA | k = 25 | 82.91% | 82.91% | 69.19% | 60.28% | 64.43% |
| Decision tree + PCA | Depth = 7 | 82.03% | 82.08% | 66.08% | **62.06%** | 64.01% |

Precision, recall and F1 refer to the positive income class. Metrics are rounded from the recorded notebook outputs.

<p align="center">
  <img src="figures/confusion_matrix.png" width="590" alt="Confusion matrix for the decision tree on the held-out test set">
</p>

The decision tree without PCA achieved the highest mean cross-validation accuracy, test accuracy and positive-class F1. It correctly classified 5,180 of the 6,139 held-out observations. Its lower recall for the minority class also illustrates why accuracy alone is not sufficient when the class distribution is imbalanced.

## Key findings

- PCA substantially reduced the feature space, but did not improve predictive accuracy for either algorithm in this experiment.
- The decision tree performed best with the original features. PCA rotates the feature axes, which may make axis-aligned tree splits less effective.
- Reduced dimensionality decreased the recorded kNN grid-search time from approximately 8.88 to 3.10 seconds (excluding PCA fitting; timings depend on hardware).

## Reproduce the experiment

From this project directory, create a Python environment, install the dependencies and open the notebook using Jupyter or a compatible editor:

```bash
python -m pip install -r requirements.txt
```

The CSV is included locally and the notebook retains the original computational outputs and Russian code comments. All cells were re-executed to verify the reported classification metrics. The figures above were recreated in English from the recorded results.

## Dataset attribution

Becker, B., & Kohavi, R. (1996). *Adult* [Dataset]. UCI Machine Learning Repository. [DOI: 10.24432/C5XW20](https://doi.org/10.24432/C5XW20). The original dataset is distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The included CSV is the course-provided version (16,280 observations and 13 predictors), not the full original UCI dataset. It is included so the coursework can be reproduced. This is an educational benchmark rather than a system intended for making decisions about individuals.
