# Classical Machine Learning

**MIPT · Machine Learning Coursework · February–May 2026**

Four laboratory notebooks covering the mathematical foundations of supervised and unsupervised learning. My implementations focus on understanding how the algorithms work, selecting hyperparameters, interpreting evaluation metrics, and visualizing model behavior.

## Laboratory notebooks

| Lab | Methods | Selected result from the original experiment |
| --- | --- | --- |
| [01 · Nonparametric Regression and Kernel Classification](01-nonparametric-regression.ipynb) | Nadaraya–Watson, distance metrics, kernel functions, leave-one-out CV | 98.97% best LOOCV Macro-F1 on Wine |
| [02 · Linear Regression and Support Vector Machines](02-linear-regression-and-svm.ipynb) | Ridge regression, pseudoinverse, gradient descent, SVM kernels | 0.000259 test SMAPE (gradient descent); 83.80% and 90.52% best SVM CV accuracy on Chips and Geyser |
| [03 · AdaBoost with Decision Stumps](03-adaboost.ipynb) | Weighted errors, adaptive sample weighting, ensemble decision boundaries | 85.59% training accuracy on Chips after 55 rounds |
| [04 · K-Means Clustering and PCA](04-kmeans-and-pca.ipynb) | K-means from scratch, PCA, Rand and silhouette indices | Rand index 0.9543; silhouette index 0.2849 at k = 3 on Wine |

Each notebook contains an English introduction, methodological sections, the original code and recorded outputs, and a conclusion. The comments in the code remain in Russian.

## Digital Department project · 2026

**[Adult Income Classification](adult-income-classification/)**

A separate applied classification project comparing k-nearest neighbors and decision trees before and after PCA on a course-provided version of the UCI Adult dataset. The selected decision tree achieved **84.38% test accuracy** and 66.57% positive-class F1.

[Project overview and figures](adult-income-classification/) · [Notebook](adult-income-classification/adult-income-classification.ipynb)

## Running the laboratory notebooks

Use Python 3 and a Jupyter-compatible editor. Install the necessary packages:

```bash
python -m pip install numpy pandas matplotlib seaborn scipy scikit-learn
```

The saved outputs are available directly in the notebooks. The four input datasets are included in [`data/`](data/). After cloning the repository, open these notebooks with `machine-learning/classical-machine-learning/` as the working directory and run the cells in order.

| Required file | Used in |
| --- | --- |
| [`data/dataset_wine.arff`](data/dataset_wine.arff) · [Wine dataset (OpenML 187)](https://www.openml.org/d/187) | Labs 01 and 04 |
| [`data/3.txt`](data/3.txt) (course-provided regression dataset) | Lab 02 |
| [`data/chips.csv`](data/chips.csv), [`data/geyser.csv`](data/geyser.csv) (course-provided datasets) | Lab 02; Chips in the recorded Lab 03 experiment |

See [dataset notes and attribution](data/README.md) for provenance and file details. The Adult project has its own dataset, requirements and run instructions in its project directory.

[← Machine Learning and Deep Learning](../) · [Portfolio home](../../)
