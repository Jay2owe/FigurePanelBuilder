# FigurePanelBuilder for Python

Make microscopy panels from TIFF files or NumPy arrays. Lock contrast across images, choose one section per group or keep all images, and export a labelled PNG, an SVG with editable labels, RGB TIFF panels and measurement tables. Runs without Java or Fiji.

Install with Python 3.10 or newer.

```bash
python -m pip install FigurePanelBuilder
```

## Build a figure from synthetic data

```python
import FigurePanelBuilder as fpb

result = fpb.run_pipeline(
    fpb.demo(),
    output="example-panels",
    channels=["Nuclei", "Signal"],
    selection="representative",
    pixel_size_um=0.5,
    scale_bar_um=10,
)
print(result.selected)
print(result.ranges)
print(result.to_dataframe().head())
```

Use a new output folder on each run. The calibration above belongs to this synthetic example. Supply your own horizontal pixel size in micrometres for real images.

![Two synthetic sections rendered with common display limits across rows](https://raw.githubusercontent.com/Jay2owe/FigurePanelBuilder/main/docs/python-demo.png)

## Measure without drawing

```python
import FigurePanelBuilder as fpb

result = fpb.analyze(fpb.demo(), channels=["Nuclei", "Signal"])
signal = result.measurements.query("channel == 'Signal'")
print(signal[["image", "mean", "brightest_mean"]])
result.to_csv("measurements.csv")
```

Replace `fpb.demo()` with a TIFF file, a folder of TIFFs or a dictionary mapping image names to arrays. For arrays, the defaults are YX, CYX and ZCYX. Specify `axes="ZYX"` for a single-channel depth stack. Split time series first.

The Python package covers scripted TIFF and array workflows. Use the [Fiji edition](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/FIJI.md) for the interactive layout editor, Bio-Formats containers and saved Fiji projects.

[Python guide, result fields and examples](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Python.md) · [Source](https://github.com/Jay2owe/FigurePanelBuilder/tree/main/python)
