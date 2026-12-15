# Figure Panel Builder

[Open the standalone desktop app](Desktop.md)

[Prefer Python? Build a grid without Fiji](Python.md) or [install FigurePanelBuilder from PyPI](https://pypi.org/project/FigurePanelBuilder/).

Make a figure with comparable panels.

[Run in Fiji](#run-in-fiji) | [Read and save results](#read-and-save-results) | [Worked example](#worked-example) | [Automation](#automation) | [Numerical results and CSV](Analysis.md)

## Install

In Fiji open **Help > Update... > Manage update sites**. Enable the site at `https://sites.imagej.net/FigurePanelBuilder/` or add it with **Add unlisted site**. Apply changes and restart Fiji. Check for **Plugins > Figure Panel Builder**.

## Prepare your data

Prepare two images with the same channels and known calibration. Use a separate export folder.

## Run in Fiji

1. Open **Plugins > Figure Panel Builder**.
2. Load the folder and check the proposed labels.
3. Select both images, set channel colours and lock comparable ranges. Arrange the panels, preview and export.

![Channel selection and display controls](../docs/gui-screenshots/03_step2_channels.png)

Channel selection and display controls.

## Settings

Shared display ranges let you compare brightness. Check clipping before adding annotations. Use Quick Grid for a simple arrangement.

## Read and save results

Open figure.png for review or figure.svg for layout work. In Supporting files, manifest.csv records sources and ranges, selection.csv explains selection and panels contains channel TIFFs.

## Worked example

Place two copies of one image side by side with identical ranges. They should look alike. Compare their manifest entries before applying the same settings to two samples.

### Example output

The example creates four TIFFs in a temporary directory, two subjects per group. Use the manifest to check which subject represents each group.

| Group | Subject | Channel |
| --- | --- | --- |
| Control | S1 | Signal |
| Control | S1 | Merge |
| Treated | S2 | Merge |

[Reproduce this table with the practice script](Analysis.md#worked-example).

## Automation

[Run a self-contained Groovy example and export measurements](Analysis.md).

Open **Plugins > Macros > Record...** and select Macro in the Recorder. Complete one guided export. Copy the recorded command, keep the metadata file with the inputs and change the output folder before replaying it.

## Troubleshooting

If one panel looks brighter, check that channel order and display limits match before interpreting it.

## Command reference

- **Plugins > Figure Panel Builder**
