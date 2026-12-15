# FigurePanelBuilder desktop

Build a figure in five steps without opening Fiji or writing a script. [Install FigurePanelBuilder](https://pypi.org/project/FigurePanelBuilder/) with Python 3.10 or later. The desktop app is included from version 0.2.0.

## Open the app

In a terminal, run the following commands.

```bash
python -m pip install --upgrade FigurePanelBuilder
python -m FigurePanelBuilder
```

The app opens with six synthetic images. You can practise the entire workflow with these images. Nothing is written until you choose to save.

## 1. Open images and check the metadata

Choose **Open TIFF** for one file or **Open folder** for all TIFFs in a directory. Each image needs the same channels in the same order. Double-click a group or subject to edit it. Assign sections from the same subject the same subject name.

![Image list, editable group and subject columns and the linked synthetic preview](desktop-images.png)

- **Import metadata CSV** accepts columns named `image`, `group` and `subject`. Include every filename with its extension exactly once.
- **Axes** identifies channel (C), depth (Z), height (Y) and width (X). For a grayscale depth stack, choose ZYX. Choose CYX if each plane is a different channel.
- **Depth** sets the projection. Maximum keeps the brightest value through the stack. Mean averages the values. Sum adds them.
- Choose **Reload with these settings** after changing axes or projection. This recalculates the ranges. Set your display options afterwards.

## 2. Set shared channel colours and contrast

Double-click the name or either limit to edit it. Click the colour swatch to change the tint. **Include merged column** adds a composite at the right.

![Channel names, display limits and colour swatches](desktop-channels.png)

In the demo, change the Signal high limit from 1039 to 750. Both rows brighten together. Use **Reset to cohort ranges** to restore the pooled 0.1 and 99.9 percentiles. Changing the limits leaves measured intensities unchanged.

## 3. Choose images

- **All images** keeps every section.
- **Representative** chooses one section per group. The ranking uses each channel's brightest 1% mean and averages sections within subjects first. [Read the selection rule](Python.md#methods-and-presets).
- **Manual** lets you tick the rows you want to include.

![Selected demo sections and measurements in channel order](desktop-selection.png)

The demo selects Control_S1 and Treated_S2. Compare the same column between rows. The displayed measurements come from projected pixels before contrast adjustment.

## 4. Arrange and annotate the figure

Double-click a **Row label** to edit the annotation without changing the source filename. Choose **Move up** or **Move down** to reorder the selected rows. Adjust the panel width and gap in pixels. Use **Zoom** for close inspection and drag the preview to pan.

![Row labels, spacing and scale bar controls beside the figure](desktop-layout.png)

Turn on **Draw scale bars** only if all displayed images have the same known horizontal pixel size. Enter micrometres per original pixel and the bar length in micrometres. The synthetic calibration of 0.5 µm per pixel is cleared when you open your own images. For different calibrations across rows, use the [Python interface](Python.md#parameters).

## 5. Export

Choose **Browse** to select a parent folder. Edit the proposed new directory if it already exists. Set the print resolution and choose **Export figure**. **Open exported folder** takes you to the saved files.

![Export controls and final preview](desktop-export.png)

| Output | Use |
| --- | --- |
| `figure.png` | Review the complete annotated figure. |
| `figure.svg` | Edit labels and scale bars alongside embedded raster panels. |
| `panels/` | Reuse the individual display-scaled RGB TIFFs without annotations. |
| `manifest.csv` | Match panel positions and labels to source images. |
| `measurements.csv` | Inspect all images, including unselected sections. |
| `settings.json` | Check channel limits, calibration, layout and selected names. |

Use **Save measurements only…** if you only need the table. The demo produces 12 measurement rows and, with representative selection and a merge, six exported panels.

## If the preview does not update

Check the message at the bottom. The high limit must exceed the low limit. Manual selection needs at least one row. Use a shorter bar if it does not fit. The desktop app accepts TIFFs and in-memory arrays. Use the [Fiji plugin](FIJI.md) for microscope containers and Fiji project files.


## Linux desktop requirements

Use a graphical desktop session. If a minimal Debian or Ubuntu installation reports a missing `libEGL.so.1` or Qt platform plugin, install the desktop libraries and reopen the app.

```bash
sudo apt-get update
sudo apt-get install libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libdbus-1-3 libfontconfig1 libxcb-icccm4 libxcb-keysyms1 libxcb-xinerama0 libxcb-shape0 libxcb-render-util0
```
