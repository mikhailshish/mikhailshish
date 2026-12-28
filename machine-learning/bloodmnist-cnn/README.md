# BloodMNIST · Blood cell classification with CNNs

I developed and evaluated convolutional neural networks that classify individual blood cells in microscopy images. The project compares a simple CNN, four configurations of a custom residual CNN, and three transfer-learning configurations of ImageNet-pretrained AlexNet.

[**Open the complete Jupyter notebook**](final_project_20_epochs_with_conclusions.ipynb) · [Dataset](https://medmnist.com/) · [Figure sources](figures/README.md)

### Results at a glance

| Validation Macro-F1 | Test Macro-F1 | Test accuracy | Trainable parameters |
| :---: | :---: | :---: | :---: |
| **97.16%** | **96.41%** | **96.61%** | **112,456** |

The best model by validation Macro-F1 was my residual CNN with SiLU activation and SGD with momentum (B4, epoch 18). It outperformed every tested AlexNet configuration on the test split while requiring roughly 485 times fewer **trainable** parameters than C0, the best-performing AlexNet variant on that split.

## Dataset and preprocessing

BloodMNIST contains eight classes of peripheral blood cells. I used the 128 × 128 RGB release with the official training, validation and test splits. Before training, I verified the dataset checksum and removed exact cross-split image duplicates, retaining the test split first, followed by validation and training.

| Training | Validation | Test |
| ---: | ---: | ---: |
| 11,951 | 1,711 | 3,421 |

![Examples of the eight blood cell types in BloodMNIST](figures/cells.png)

*Representative training images from BloodMNIST. All models receive full-size images with ImageNet normalization; random horizontal flips are applied during training only.*

## Network architecture

The custom residual CNN contains two convolutional stages with residual blocks and batch normalization, followed by global average pooling, dropout and an eight-class linear classifier. I compared ReLU and SiLU activations, as well as Adam and SGD with momentum.

![Architecture of the selected ResidualCNN B4](figures/architecture.png)

## Experimental results

All eight configurations were trained for 20 epochs using a shared data split and random seed. I selected each checkpoint by validation Macro-F1, an important metric here because it gives each cell type equal weight regardless of its frequency.

![Validation and test Macro-F1 across the eight model configurations](figures/comparison.png)

| ID | Architecture | Activation | Optimizer | Best epoch | Val. Macro-F1 | Test Macro-F1 |
| --- | --- | --- | --- | ---: | ---: | ---: |
| A | Baseline CNN | ReLU | Adam | 20 | 91.69% | 90.60% |
| B1 | Residual CNN | ReLU | Adam | 16 | 96.39% | 96.36% |
| B2 | Residual CNN | SiLU | Adam | 17 | 96.64% | 96.14% |
| B3 | Residual CNN | ReLU | SGD | 12 | 96.67% | 96.70% |
| **B4** | **Residual CNN** | **SiLU** | **SGD** | **18** | **97.16%** | **96.41%** |
| C2 | AlexNet · 2 frozen hidden FC layers | ReLU | Adam | 20 | 90.99% | 89.73% |
| C1 | AlexNet · 1 frozen hidden FC layer | ReLU | Adam | 20 | 94.74% | 92.30% |
| C0 | AlexNet · 0 frozen hidden FC layers | ReLU | Adam | 18 | 95.68% | 94.30% |

The convolutional feature extractor was frozen in all AlexNet variants. B3 achieved the highest observed test Macro-F1, but B4 remains the selected model because checkpoint and model selection were based on the validation split.

## Error analysis

![Confusion matrix of B4 evaluated on the test set](figures/confusion.png)

The selected checkpoint correctly classified 3,305 of 3,421 test images. Immature granulocytes were the most challenging class (recall of 89.64%), with neutrophils being their most frequent incorrect prediction. Morphological similarities at different stages of granulopoiesis may help explain these errors.

![Examples of incorrectly classified blood cells](figures/examples.png)

*Three misclassified examples from the test set. Looking at individual errors helps put the aggregate metrics into biological context.*

## Reproducing the experiments

The notebook includes dataset downloading and checksum validation, cross-split duplicate checks, architecture and optimizer tests, training, checkpoint recovery, model comparison and error analysis. The saved notebook outputs document the original experiment.

From this directory, create an environment and install the recorded dependencies:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Open [the notebook](final_project_20_epochs_with_conclusions.ipynb) in a Jupyter-compatible editor (such as VS Code with the Jupyter extension), select the `.venv` Python kernel, and run all cells. The environment instructions target macOS and Linux. The notebook automatically selects CUDA, Apple MPS or CPU as available. An internet connection is required to download the dataset and pretrained AlexNet weights. Data and model checkpoints are created locally in `data/` and `.cache/`.

The original experiments used Python 3.12 and Apple MPS. Device-specific PyTorch installation requirements and reproducibility may vary.

## Limitations

- One random seed was used; variability across repeated runs was not measured.
- Cross-split hashing detects exact pixel duplicates, but the absence of donor identifiers prevents verification of patient-level independence.
- Architectural changes and changes to optimizer settings were not fully isolated. The same test set was also used in an earlier three-epoch report.
- The reported metrics apply to this dataset; external or clinical validation was not performed.

## Dataset attribution

BloodMNIST is part of [MedMNIST v2 (Yang et al.)](https://doi.org/10.1038/s41597-022-01721-8) and is derived from the [peripheral blood cell image collection by Acevedo et al.](https://doi.org/10.17632/snkd93bnjr.1). Image examples are used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [figure notes](figures/README.md) for individual figure sources.

---

[← Machine Learning and Deep Learning](../) · [Portfolio home](../../)
