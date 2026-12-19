# FigurePanelBuilder for Python

The Python editor supports larger previews, draggable rows and labels, undo and recovery. [Reproduce the reviewed figure in Python](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Python.md#reproduce-reviewed-picks-and-layout).

Make microscopy panels from TIFF files or NumPy arrays. Lock contrast across images, choose one section per group or keep all images, and export a labelled PNG, an SVG with editable labels, RGB TIFF panels and measurement tables. Runs without Java or Fiji.

Requires Python 3.10 or newer.

## Run without opening the desktop app

Read the [usage guide](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/python/README_AI.md) or load the [structured guide](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/python/FigurePanelBuilder_context.json) in your assistant. Both are included in the Python installation.

```bash
python -m FigurePanelBuilder.agent_cli discover
python -m FigurePanelBuilder.agent_cli inspect
python -m FigurePanelBuilder.agent_cli context requests
```

The first command lists the actions. The second measures six synthetic images and returns 12 rows without writing files. The third shows how to preview a request and export a figure.

```python
from FigurePanelBuilder import context

print(context.read("practice"))
print(context.search("scale bar"))
```

## Open the desktop app

```bash
python -m pip install --upgrade FigurePanelBuilder
python -m FigurePanelBuilder
```

Start with the six practice images. Assign groups in **Images**, set names and colours in **Channels**, then click a section in **Choose images**. In **Layout**, arrange groups and edit labels. Check the final figure in **Export**. If an image has no scale bar, check the reason beside the preview and use **Layout → Calibration** to correct it. Use **Quick grid** to show every included image or **Open project** to resume a Python or Fiji project. [Follow the illustrated desktop guide](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Desktop.md).

From Python you can also open the app with `import FigurePanelBuilder as fpb` followed by `fpb.launch()`. The standard installation includes Qt Essentials. Scripts import the desktop library only when launching the app.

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

The Python package covers scripted TIFF and array workflows. Use the [Fiji edition](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/FIJI.md) for Bio-Formats containers, free placement of annotations and saved Fiji projects.

[Python guide, result fields and examples](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Python.md) · [Source](https://github.com/Jay2owe/FigurePanelBuilder/tree/main/python)
