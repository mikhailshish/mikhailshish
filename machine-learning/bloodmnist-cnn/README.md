# BloodMNIST · Blood cell classification

I compared a baseline convolutional network, residual networks and AlexNet variants in PyTorch to classify blood cells from microscopy images. I selected a residual network at epoch 18 based on validation macro-F1 and kept that choice when another model scored slightly higher on the test set.

| Validation macro-F1 | Test macro-F1 | Test accuracy |
| ---: | ---: | ---: |
| 97.16% | **96.41%** | **96.61%** |

<details>
<summary>Training and evaluation notes</summary>

The selected model used SiLU activations and stochastic gradient descent. I trained each model with one random seed. The files I used lacked donor identifiers, so I could not verify whether any donors appeared in more than one split.

</details>

[Machine learning](../) · [Portfolio](../../)
