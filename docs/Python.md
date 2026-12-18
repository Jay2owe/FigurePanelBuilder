# run_pipeline — build microscopy panels in Python
<!-- function: run_pipeline -->

## Overview

For the graphical workflow, see [FigurePanelBuilder desktop](Desktop.md). The desktop samples images for quick inspection. The Python renderer and exports use the full projected images. Use the desktop to reopen a Fiji project and check individual scale bars. For a scripted figure, pass measured pixel sizes and a scale bar length to `render` or `export`. To launch the editor from a script or notebook, use the following.

```python
import FigurePanelBuilder as fpb

window = fpb.launch()  # starts with synthetic data
```

Pass a TIFF path, folder or named array dictionary to `fpb.launch(source)` to start with your own data. In a standalone script the call returns after the window closes. When a Qt application is already running, it returns the window immediately. The latest valid preview is available as `window.result`.

[Install from PyPI](https://pypi.org/project/FigurePanelBuilder/) and use a script or notebook to create a figure from TIFFs or NumPy arrays. The same display limits apply to every row of a channel. For interactive editing and microscope containers, follow the [Python desktop guide](Desktop.md) or the [Fiji guide](FIJI.md).

```bash
python -m pip install FigurePanelBuilder
```

## Quick example

```python
import FigurePanelBuilder as fpb

images = fpb.demo()
result = fpb.run_pipeline(images, channels=["Nuclei", "Signal"],
                          selection="representative")
print(result.selected)
```

This example selects `Control_S1` and `Treated_S2`. No files are written until you supply an output folder or call `export`.

## Syntax

```python
result = fpb.run_pipeline(
    source, output=None, axes=None, channels=None, metadata=None,
    projection="max", percentiles=(0.1, 99.9), ranges=None,
    selection="all", brightest_percent=1, colors=None, merge=True,
    pixel_size_um=None, scale_bar_um=None, panel_width=320, gap=8, dpi=300, row_labels=None,
)
```

## Parameters

| Argument | How to choose it |
| --- | --- |
| `source` | A TIFF path, a folder of TIFFs (top level only), or a dictionary of named arrays. Each image must have the same channel count and order. |
| `output` | A new directory for the complete export. Omit for measurements alone. |
| `axes` | Z is depth, C is channel, Y and X are height and width. Arrays default to YX, CYX or ZCYX. TIFFs use their axes, with generic IYX and QYX stacks treated as ZYX. Set explicitly if needed. |
| `channels` | Unique names in input order. Defaults to Channel 1, Channel 2 and so on. |
| `metadata` | CSV path or DataFrame with one row per image and columns `image` (or `File`), `group`, `subject` and optionally `section`. Match TIFF filenames including the extension. Column names are case-insensitive. Without a table the prefix before the first underscore gives the group, otherwise All. The filename stem gives the subject. |
| `projection` | Collapse depth by maximum, mean or sum before measurement. |
| `percentiles` | Lower and upper percentiles of all projected pixels in a channel, including unselected sections. The default clips each tail at 0.1%. |
| `ranges` | Override specific channels, for example `{"Signal": (0, 1200)}`. The tuple contains intensities, not percentiles. |
| `selection` | All images, a representative per group, or a group-to-image dictionary. |
| `brightest_percent` | Percentage of the brightest projected pixels used for ranking. Rounds the number of pixels up. |
| `colors`, `merge` | Supply one RGB hex string or Pillow colour name per channel. The default uses white for one channel or a repeating five-colour palette. The final column adds channels and clips at 255. Use `merge=False` to omit it. |
| `pixel_size_um`, `scale_bar_um` | Set the horizontal micrometres per input pixel and desired bar length in micrometres. Calibration can be a number or dictionary keyed by image. TIFF calibration is not inferred. |
| `row_labels` | Map image names to annotations, for example `{"Control_S1": "Control"}`. Source names stay in the manifest. |
| `panel_width`, `gap`, `dpi` | Width and gap in pixels, and print resolution in dots per inch. Each panel retains its image aspect ratio. |

## Methods and presets

- `projection="max"` retains the brightest value along Z. Use `"mean"` for an average or `"sum"` for totals. Compare summed images only when sampling is comparable.
- `selection="all"` includes every section. `"representative"` first averages section measurements within each subject. It ranks subjects by the sum of absolute distances from the group mean divided by each channel's subject range. Constant channels contribute zero. The section closest to the selected subject's mean is shown. Ties use alphabetical order.
- `selection={"Control": "Control_S1", "Treated": "Treated_S3"}` selects specific images. Supply every group.

## Returns

A `PanelResult` gives direct access to the data used to make the figure.

| Member | Contents |
| --- | --- |
| `result.measurements` | pandas DataFrame with one row per image and channel. Includes unselected images. |
| `result.selected` | Ordered image names used for the figure rows. |
| `result.ranges` | Dictionary mapping channel names to shared lower and upper limits. |
| `result.images` | Dictionary of unscaled projected arrays in CYX order. Index channels from zero. |
| `result.settings` | Measurement options, channel names, resolved limits and package version. |
| `result.to_dataframe()` | Independent copy of the measurement table. |
| `result.to_csv(path)` | Write all rows. Omit the path to return CSV text. |
| `result.render(...)` | Pillow RGB image. Accepts the display arguments from colors through row_labels. |
| `result.export(path, ...)` | Save the complete figure and return the directory path. Pass the desired display options again for a new export. |

Each row identifies the **image**, **group**, **subject**, **channel** and whether it was **selected**. **mean** and **brightest_mean** are measured before contrast adjustment. **low** and **high** are display limits. **axes**, **shape**, **dtype** and **pixel_sha256** describe the input array and fingerprint its pixel bytes.

## Accessing results

```python
table = result.to_dataframe()
print(table.loc[table.selected, ["image", "channel", "brightest_mean"]])
print(result.ranges["Signal"])
plane = result.images[result.selected[0]][1]
print(plane.shape)
```

## Worked examples

### Reproduce reviewed picks and layout

Use the `settings` and `layout` dictionaries from **Edit → View Python code** in the [desktop editor](Desktop.md). The generated `settings` include the resolved choices. Keep the source files in place. A saved project on its own does not contain these two dictionaries in this form.

```python
import FigurePanelBuilder as fpb

result = fpb.replay(settings)
print(result.selected)
print(result.ranges)
table = result.to_dataframe()
figure = result.render(**layout)
```

For an array collection, use `fpb.replay(settings, images=images)` with the original mapping of names to arrays. The result is a `PanelResult`. Replay checks the source fingerprints and keeps the reviewed selection. To rank a different dataset, use `fpb.analyze` on that dataset.

### Compare every section without creating a figure

```python
import FigurePanelBuilder as fpb

data = fpb.demo(seed=42)
r = fpb.analyze(data, channels=["Nuclei", "Signal"])
print(r.measurements.groupby("channel")["mean"].mean())
```

The six two-channel images produce 12 rows. The Control_S1 nuclei channel has mean intensity 76.99 and brightest-1% mean 741.61, rounded to two decimals.

### Use your own files and a metadata table

You can use a FigurePanelBuilder metadata CSV from Fiji or the Python editor directly. Pass the CSV path to preserve identifiers with leading zeros. For versioned exports from the Python editor, rows with `Use` set to `0` are excluded from measurements, ranking and display ranges. Fiji files without `Use` include every listed image.

For two TIFF stacks called `a.tif` and `b.tif`, save the following table as `sections.csv`.

```csv
image,group,subject
a.tif,Control,S1
b.tif,Treated,S2
```

```python
import FigurePanelBuilder as fpb

grid = fpb.quick_grid("images", metadata="sections.csv", axes="ZCYX",
                      channels=["Nuclei", "Signal"], projection="mean")
grid.export("all-sections", colors=["cyan", "magenta"])
```

## Visualisation

```python
import FigurePanelBuilder as fpb

result = fpb.analyze(fpb.demo(), channels=["Nuclei", "Signal"],
                     selection="representative")
preview = result.render(pixel_size_um=0.5, scale_bar_um=10)
preview.save("preview.png")
```

![Two synthetic groups with nuclei in cyan, signal in pink and the additive merge on the right](python-demo.png)

The example uses a synthetic calibration of 0.5 micrometres per pixel. The shared Signal limits are 13 and 1039. Changing the display colours or limits leaves measured intensities unchanged.

## Exporting results

```python
output = result.export("selected-panels", pixel_size_um=0.5, scale_bar_um=10)
print(output / "figure.svg")
result.to_csv("all-measurements.csv")
```

Open `figure.png` for review or `figure.svg` for editable labels and embedded raster images. The `panels` folder contains original-size, display-scaled RGB TIFFs without annotations. Use `manifest.csv` to identify each panel's source, row and column. Keep `measurements.csv` and `settings.json` with the original images.

## Interpretation

A representative panel illustrates one section. Use all independent subjects for statistical comparisons. Measure unscaled data, since display images clip intensities and rescale to eight bits.

## Common problems

- Split multi-series files, RGB samples and time points into named channel arrays before analysis. For compressed TIFFs that need an extra decoder, install `imagecodecs`.
- For repeated sections from one subject, supply metadata so that subject receives one vote.
- If a bar does not fit, check the horizontal calibration and shorten the bar. Use a new directory for each export.
- Projections are held in memory. For a large collection, use consistent explicit ranges across smaller batches.

## Related functions

`fpb.demo(seed=42)` makes synthetic inputs. `fpb.analyze` takes measurement arguments only. `fpb.quick_grid` runs the pipeline with all images selected. [Fiji automation](Analysis.md) describes the separate Java interface.

## References

[Python package](https://pypi.org/project/FigurePanelBuilder/) · [Source and licence](https://github.com/Jay2owe/FigurePanelBuilder/tree/main/python)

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
