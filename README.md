# Figure Panel Builder

The Python editor supports larger previews, draggable rows and labels, undo and recovery. [Reproduce the reviewed figure in Python](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Python.md#reproduce-reviewed-picks-and-layout).

[Desktop guide](docs/Desktop.md) · **[Python guide](docs/Python.md)** · [FigurePanelBuilder on PyPI](https://pypi.org/project/FigurePanelBuilder/) · [Fiji guide](docs/FIJI.md)

Install with `python -m pip install FigurePanelBuilder`. Run this in Python to try the native package without Fiji.

```python
import FigurePanelBuilder as fpb

result = fpb.run_pipeline(fpb.demo(), output="example-panels",
                          channels=["Nuclei", "Signal"], selection="representative")
print(result.selected)
```

[**Fiji guide**](docs/FIJI.md) - Make a figure with comparable panels. [Read results](docs/FIJI.md#read-and-save-results) | [Automation](docs/FIJI.md#automation) | [Numerical results and CSV](docs/Analysis.md)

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

Start with the six practice images. Assign groups in **Images**, set names and colours in **Channels**, then click a section in **Choose images**. In **Layout**, arrange groups and edit labels. Check the final figure in **Export**. Use **Quick grid** to show every included image or **Open project** to resume a Python or Fiji project. [Follow the illustrated desktop guide](https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Desktop.md).

From Python you can also open the app with `import FigurePanelBuilder as fpb` followed by `fpb.launch()`. The standard installation includes Qt Essentials. Scripts import the desktop library only when launching the app.

## Save and reopen a figure in Fiji

Use **Save project** in the wizard footer to save a `.fpb.xml` project containing image inclusion, metadata, channel order/colours, locked display ranges, chosen sections, calibration/orientation overrides, panel layout and export settings. **Open project** restores that snapshot. Save explicitly after further edits.

Images stay in their source folder. If the folder moves, Open project offers relinking and checks the recorded file contents before accepting replacements. Changed or missing sources produce a clear error. Preview caches are regenerated. Export destinations inside the source folder follow a relinked folder.

Focused check: `mvn -Denforcer.skip=true -Dtest=FigureProjectIOTest,FPBWizardTest,ExportRegressionTest test`.

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21933265.svg)](https://doi.org/10.5281/zenodo.21933265)

Figure Panel Builder is an ImageJ/Fiji plugin for building publication figure panels from a folder
of multi-channel microscopy images. It applies one locked display range per channel across all
compared images, supports representative section selection from editable group/subject/section
metadata, and writes the files needed to reproduce the figure.

The guided workflow ranks animals with either the built-in full-resolution brightest-1% mean
or an exact numeric column from a CSV. A Figure Panel Builder metadata export can be extended with
that numeric column and reused directly, while the final pick is one individual section per group.
Quick Grid is a separate express route: it loads in the
background, derives one cohort range per channel, exports every discovered image, and does not claim
representative-section selection.

Choose Images also plots all channels and groups in one section-level comparison. Each x-axis tick is
a channel, values are z-normalized independently within that channel, and every dot is one section.
Groups retain distinct colours across channels, coloured bars show group means, and the dashed line
shows the overall z-score mean of zero. The chosen section is also shown at section level in its row
mini-plot. Guided exports include the same comparison as `Supporting files/group_quantification.png`
and an auditable `Supporting files/group_quantification.csv` containing raw section values, z scores,
group mean, SD, SEM, minimum and
maximum values. These summaries are descriptive and do not add an inferential test. Animal-level
averaging is still used only for representative-ranking suggestions.

For scale bars, embedded micron calibration is verified per image. The Layout step also accepts
per-image X/Y pixel sizes in µm/px; explicit values override embedded metadata and are recorded as
`user-entered` in `manifest.csv`. Java and macro callers key these values by the relative
`SourceImageId` shown in metadata and manifest files.

LIF containers are expanded into one logical image per Bio-Formats series. In the guided metadata
step, group, subject, and section labels are inferred from each individual series name; an explicit
condition token is preferred, otherwise the animal-name prefix becomes the group. The token roles
remain editable. Metadata and manifest IDs append `#series=N` so two series from the same LIF remain
distinct, and full-resolution export reopens the selected series explicitly.
Other multi-series container formats currently retain first-series behaviour.

Recursive input discovery reserves `Figure Panels/` and `.fpb-export-*` directories for generated
output and skips them, so a recorded macro can replay safely when its output root is inside the
input folder. Cancellation is polled between channels, Z slices, and pixel-processing blocks;
an ImageJ or Bio-Formats open call already in progress must return before cancellation can finish.

## What It Exports

- `figure.png`, `figure.tif`, and `figure.svg`
- Full-resolution per-panel PNGs and one calibrated, channel-only TIFF hyperstack per selected image in `Supporting files/panels/`
- `Supporting files/manifest.csv` with source, calibration, display range, clipping, selection, and output fields
- `Supporting files/selection.csv` with per-subject selection evidence
- `Supporting files/group_quantification.png` and `Supporting files/group_quantification.csv` for cross-group comparison
- Optional `Supporting files/All project images/` exports every logical source image at full resolution as lossless, display-adjusted channel and merge PNGs and/or one calibrated RGB TIFF channel stack per image
- `Supporting files/metadata.csv` with the exact edited labels used for deterministic macro replay
- `Supporting files/methods.txt` and `Supporting files/README.txt` for the output folder

## Use In Fiji

Figure Panel Builder requires [Fiji](https://fiji.sc/) with Bio-Formats. Download `FigurePanelBuilder-0.4.0.jar` from the
[latest GitHub release](https://github.com/Jay2owe/FigurePanelBuilder/releases/latest), copy it into
Fiji's `plugins` folder, restart Fiji, then run
`Plugins > Figure Panel Builder`. The guided wizard supports folder loading, metadata labelling,
channel setup, representative selection, layout, annotation, and export.

For automatic installation and updates, open `Help > Update...`, choose `Manage update sites`,
add an unlisted site named `FigurePanelBuilder` with URL
`https://sites.imagej.net/FigurePanelBuilder/`, enable it, apply the changes, and restart Fiji.
In Images, untick the Use box of any image to leave it out of every later step, so one folder can
serve several figures. Channels starts each colour from the LUT saved in the file, and its arrow
buttons set the panel column order; Quick grid also uses these channel choices, and Back from a
Quick grid layout returns to Channels. Recorded macros replay unticked images as
`exclude_images_b64` and Quick grid channel choices as `channels`, `channel_names_b64` and
`channel_luts`.
Each Choose Images row has four compact icon controls for 90-degree left/right rotation and
horizontal/vertical flipping. The same controls appear over an image while it is hovered in the
Layout canvas. Orientation is stored per logical image and is applied consistently to previews,
individual panels, SVG assets, full-project PNGs and calibrated TIFF stacks.
Layout's external-label editor uses a large full-figure canvas. Click any group title, column label,
or row label to replace its displayed text; drag column and row labels to adjust their distance from
the image grid, or drag the selected label's yellow handle to resize that label type. Visibility,
horizontal/rotated orientation, and numeric size/distance controls remain available at the side.
Group titles can also be renamed directly in the main Layout controls and aligned left, middle, or
right within each group block; the same alignment control remains available in the external-label editor.
The Layout preview is rendered at 2x quality and opens fitted to the canvas; 100%, 150%, and
200% zoom modes are available for detail inspection. Settings scroll beside the figure.
Ctrl+mouse-wheel zooms
continuously around the pointer, dragging pans the canvas, and Shift+wheel scrolls horizontally.

For scripted use, run the plugin with explicit macro options, including one min and max range for
each channel and one pick for each group. Headless operation is available with `hide_display`.

## Java API

```java
FPBParameters params = FPBParameters.builder(folder)
        .channel(1, "DAPI", ChannelColour.BLUE, 120, 4200)
        .pick("Control", "S3")
        .calibration("Control_S3.tif", 0.42, 0.42)
        .outputFolder(output)
        .build();

FPBResult result = FPB.run(params);
FPB.write(result);
```

The API opens no dialogs, requires no active ImageJ image, and writes files only through explicit
export calls.

## Build

```sh
./mvnw clean package
```

The project targets Java 8 bytecode for Fiji compatibility. The only compile-scope dependency is
`net.imagej:ij`; JUnit is test-scoped.

For development checks, install `scripts/contracts-requirements.txt`, then run
`python scripts/verify.py` for the focused checks or `python scripts/verify.py --group release`
for ownership checks and the complete Maven build. These Python tools are development-only;
the Fiji plugin retains its Java-only runtime.

The current [software alignment audit](docs/software-alignment.md) records supported workflows,
performance budgets, verified checks and remaining gaps. To repeat the Fiji runtime check, copy
`src/test/resources/fixtures/basic/Control_S3.tif` into an isolated `input` folder, set
`FPB_SMOKE_HOME` to its parent, and run `scripts/deploy_smoke.groovy` through Fiji with
Java 11 and `--default-gc --mem=512m --headless --console --run`. Outputs go under
`input/AI_Exports`; remove the isolated inputs and outputs after checking `runtime.json`.

Assembled PNG and TIFF figures resize the full-resolution panel images once, directly to the
pixels each cell occupies at the chosen export scale, by area averaging (enlargement repeats
pixels). Increasing export scale adds output pixels; changing dpi sets printed size. Images are
not combined by taking block maxima, and on-screen previews average in the same way, so the
contrast seen while choosing matches the exported PNG and SVG panels.

RGB colour pictures, such as the Echo Revolution's `_Merge.tif` or ImageJ's `_RGB.tif`, hold
only red, green and blue: their original channels were blended when they were saved. Use a
multichannel composite TIFF instead; the Channels step leaves RGB copies out when the folder also
holds channel data.

## License and Citation

Figure Panel Builder is released under the [BSD 3-Clause License](LICENSE). Citation metadata is
provided in [CITATION.cff](CITATION.cff).

> Malcolm, J. (2026). *Figure Panel Builder* (Version 0.4.0)
> [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.24328268
