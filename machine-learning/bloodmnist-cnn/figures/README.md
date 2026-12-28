# Figure notes

The images come from the peripheral blood cell collection by [Acevedo et al.](https://doi.org/10.17632/snkd93bnjr.1), distributed as BloodMNIST in [MedMNIST v2](https://doi.org/10.1038/s41597-022-01721-8) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The panels use the original notebook examples with new layouts and English labels.

| Figure | Source and interpretation |
| --- | --- |
| [Cell types](cells.png) | The first training example of each class after checking for cross-split duplicates. Counts refer to the training set. |
| [Network](architecture.png) | B4 as implemented in the notebook. Dimensions follow height × width × channels. PyTorch uses channels first internally. |
| [Model comparison](comparison.png) | Macro-F1 percentages at each model’s best validation epoch. The open circles show validation scores, the filled circles show test scores. |
| [Confusion matrix](confusion.png) | Test counts for the selected checkpoint. Recall is the diagonal count divided by the row total. |
| [Examples of errors](examples.png) | The first three misclassified images in test-set order. |

[Back to the project](../)
