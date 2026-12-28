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

## Running the notebooks

Use Python 3 and a Jupyter-compatible editor. Install the necessary packages:

```bash
python -m pip install numpy pandas matplotlib seaborn scipy scikit-learn
```

The saved outputs are available directly in the notebooks. To rerun them, supply the original datasets in the notebooks' working directory.

| Required file | Used in |
| --- | --- |
| [Wine dataset (OpenML 187)](https://www.openml.org/d/187), saved as `dataset_wine.arff` | Labs 01 and 04 |
| `3.txt` (course-provided regression dataset) | Lab 02 |
| `chips.csv`, `geyser.csv` (course-provided datasets) | Lab 02; `chips.csv` in the recorded Lab 03 experiment |

The original course data files are not included in this repository.

[← Machine Learning and Deep Learning](../) · [Portfolio home](../../)
