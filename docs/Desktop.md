# Build a figure in the Python desktop app

Use the five screens below to make a figure from the six practice images, then repeat the steps with your own TIFFs. For the Java plugin, follow the [Fiji guide](FIJI.md). For scripts, see the [Python API](Python.md).

## Open the editor

Install [FigurePanelBuilder](https://pypi.org/project/FigurePanelBuilder/) with Python 3.10 or later. Run these commands in a terminal.

```bash
python -m pip install --upgrade FigurePanelBuilder
python -m FigurePanelBuilder
```

The editor opens with two groups of three synthetic images. **Use demo** reloads them. To practise with the current example, leave the inputs unchanged and select **Next: Channels**.

## 1. Choose images and assign labels

When **Set up channels…** appears during loading, use the first preview to name and colour channels. A reduced preview can appear before all the full images are available. Measurements still use the original pixels. To interrupt the read choose **Stop loading**, then **Retry** or browse to another source. **Stop projection** keeps your previous depth projection.

![The Images screen shows which files are included and their group, subject and section](desktop-images.png)

- Choose **Open image** for a single file or **Browse** for a folder. Tick **Include subfolders** to search nested folders. If the folder includes different channel counts, choose a matching set above the table. Check that its channels are in the same order. When original files are present, the app leaves out flattened colour copies by default. Hover over the notice to see which files were skipped. Separate series in one TIFF appear as separate entries.
- If a file cannot be read, correct the path or restore the file, then choose **Retry**. **Browse** lets you choose another folder.
- Tick **Inspect images** and select a row to view its merged channels. Clear the checkbox to return to the full table.
- **Group** identifies the condition. Give several sections from one individual the same **Subject**. Use **Section** to distinguish them. Double-click a cell to correct it. To change several rows, select them and use **Bulk edit**.
- If a label is missing or two groups differ only in capitalisation, choose **Edit groups** to correct the highlighted cells. For example, change `control` to `Control` to keep a separate `Treated` group. **Use all images as one group** combines every included group, keeps existing subjects and sections, and fills blank subjects from image names. Excluded rows stay unchanged.

![Group spelling warning and the two recovery options](desktop-group-recovery.png)

- For names such as `Control_S1_02.tif`, split on `_` and assign **Group**, **Subject**, **Section** in order. **Subfolder** uses the enclosing folder as the group. For irregular names use **Advanced…** or **Import CSV**.
- **Export CSV** gives you a template. Keep one row for every file including the extension, subfolder and series suffix where shown. The required columns are `File` (or `image`), `Group` and `Subject`. Optional columns are `Section` and `Use` (`yes` or `no`).
- To reuse labels in Fiji, choose **Export CSV** here or open `Supporting files/metadata.csv` after building the figure. Import that file in Fiji with the same source images. Keep the `FPBMetadataVersion` column and any leading apostrophes. They preserve text such as `001`. The Python editor restores your ticks from `Use`. Fiji imports the labels and ignores `Use`, so check the ticked files there.

The desktop reader accepts grayscale TIFF, PNG, JPEG, BMP and GIF images. Use the original channel data for measurements. Choose **RGB copies only** to view flattened red, green and blue pictures separately. If only colour copies are present, the editor opens them directly. Their values measure displayed colour intensities. They cannot recover the original fluorescence channels. The measurements table and exported methods identify these inputs. For time series the desktop uses the first time point.

For LIF, CZI, ND2, OIB, OIF and LSM containers, install Java and point the `FIJI_HOME` environment variable at your Fiji.app folder. Alternatively set `BIOFORMATS_JAR` to the full path of a standalone `bioformats_package.jar`. Install the optional reader in the same environment as the editor.

```bash
python -m pip install "FigurePanelBuilder[bioformats]"
```

For a stack without axis labels, choose **ZYX** if the planes are depth slices or **CYX** if they are channels, then choose **Reload**. X and Y are the image dimensions.

**Quick grid** takes every ticked image straight to Layout. The demo makes two rows of three image groups. Each group has its own channel panels and merge. **Back** returns to Channels and restores the original grouping. Use the full workflow for representative selection and group comparisons.

## 2. Choose channels and colours

![The Channels screen shows the order, names, colours and projection controls](desktop-channels.png)

Use the green switch beside each channel number to include it. Click directly in **Name** to type a label. Leave **Nuclei** and **Signal** enabled for the demo. For an ImageJ TIFF with a saved colour table per channel, the app starts with the colours from the first file. Give enabled channels distinct names. **Merge** is reserved for the combined image. Choose a palette colour or click a swatch to set a custom tint. The arrows move the channel in the figure. **Include merged column** adds the combined image.

Tick **Inspect images** and click a channel name to see that channel across the source images. Drag **Low** and **High** or type values beside the sliders. The preview and sliders follow the same enabled channel. Switching off the last channel clears the preview. Turn one back on to continue.

![The Signal channel renamed Marker with its display limits beside the sliders](desktop-channel-inspection.png)

For depth stacks, **Maximum projection** keeps the brightest pixel at each position. **Mean** averages the slices, **Sum** adds them and **First slice** uses only the first plane. Choosing a projection recalculates measurements and display limits automatically. Your channel names, colours and order stay in place.

**Guiding statistic** controls the suggested selection. The default averages the brightest 1% of pixels per image and channel. To use your own values, select **Numeric CSV column**, choose a file with a `File`, `Filename` or `image` column matching the source names, and choose a numeric column. Supply one value per included image. The comparison chart and group table show the imported value once per image, even when the image has several channels. The original channel measurements remain available. If two files share a name, include their subfolders, for example `left/S1.tif` and `right/S1.tif`.

### Choose by counts from a spreadsheet

1. Download and extract the [practice images and counts](practice-sections.zip).
2. In **Images**, tick **Include subfolders** and **Browse** to the extracted `Practice sections` folder. Choose **Import CSV** and open `labels.csv` from the download.
3. In **Channels**, set **Guiding statistic** to **Numeric CSV column**. Choose **Browse…**, open the same `labels.csv` and select **Count**.
4. Open **Choose images**. The three counts are 1, 18 and 19. Subject **002** has the count closest to the group mean, so the editor suggests `b/S1.tif`. The chart shows the counts on a standardised scale.

![Three Count points above the two image channels, with subject 002 selected and its merged image on the right](desktop-guiding-count.png)

### Choose by a PyFLASH measurement

After measuring the practice images in PyFLASH, open **Results → Open FigurePanelBuilder editor**. Select **Existing result**, choose **Count**, enter **Cell counts** as the save name and choose **Assign conditions**. In **Channels**, check that **Guiding statistic** shows **PyFLASH measurement** and the column is **Count**.

In **Choose images**, new figures from PyFLASH 0.6.0 start with **Rank fields**, matching Java FLASH. Standalone FigurePanelBuilder ranks subjects. Each field contributes once to its group mean. Choose **Use suggestions** to select **1 F1** in A and **02 F2** in B. Tied fields use their list order.

Choose **Rank subjects** to average the fields of each animal first. Each animal contributes once to the group mean. The practice suggestions change to **01 F1** in A and **02 F1** in B. Changing the rule clears manual overrides. The project saves your choice.

The images still show the whole field, even if you counted inside a region. Use **None** in the PyFLASH chooser to start with no suggestions and pick sections yourself.

Choose **Export → Build figure**. When working with images sent from PyFLASH or Python arrays, the export includes an editable `figure.fpb.json` project. To reopen it, send the same images and choose **Open project...** in FigurePanelBuilder. Keep the source images because the settings contain no pixels. To keep a draft before export, choose **Save project...**.

## 3. Compare sections and choose the images to show

To compare sections without changing the selection, click **Inspect larger…** and switch between sections and channels in the two lists. Close the inspector before choosing a section in the grid.

![Inspecting the merged channels of the second control section without changing the picks](desktop-inspector.png)

Read **Suggested** as the recommendation, **Selected** as the current choice and **Manual** as an override. The amber line marks the section you are inspecting. **Log counts** makes small histogram bins easier to see and leaves intensities and rankings unchanged. Drag a display limit for a quick preview. Release it to see the final detail.

![The chooser shows histograms, group scores, section thumbnails and current picks](desktop-selection.png)

**Suggested subjects** lists the closest match to each group mean, followed by up to two alternatives. Each subject contributes its average across sections. Each channel contributes its distance from the group mean divided by the range of subject averages. A constant channel contributes zero. The lowest total wins.

1. Switch from **Control** to **Treated**. The name at the top left changes and the middle grid shows the three Treated images. Click the first row. The **Treated** card under **Current picks** changes from S2 to S1. The **Control** card stays on S1. Each group tab remembers its own scroll position. A dot marks groups with a selection. Use the up and down arrows to move between sections in **One per group**. Click a thumbnail in **Current picks** to jump to that section.
2. Click **Signal** or its histogram to compare just that channel in **Current picks**. Choose **Merge** to see all channels together. New images start with the full intensity range. Adjust **Min** and **Max** to change display contrast across all groups. The blue shaded region marks the active range. **Fit** zooms the histogram to the measured values without changing contrast. This starts on when the values span less than a tenth of the available 8-bit or 16-bit range. Clear **Fit** to see the full range. The group name above the histograms follows the active tab. Choose a channel under **Current picks** to scroll its histogram into view. The controls keep both limits within the channel’s intensity range. Invalid text restores the previous values. Measurements stay the same. **Auto** uses the 0.1 and 99.9 percentiles of included pixels.
3. Use the curved arrows to turn an image or the straight arrows to flip it. **Reset** restores its original orientation. Edits apply to every channel of that image.
4. Select **Use suggestions** to restore one suggested image per group. The demo selects Control S1 and Treated S2.

**One per group** replaces that group's pick. **Manual** lets you add or remove individual sections. **All images** includes every ticked source. Open **Measurements** to see the values behind the suggestions.

### Read the comparison

Each dot represents a section. A black ring marks a current pick. The dashed line at zero marks the channel average across all included sections. A score of +1 is one sample standard deviation above that average. A horizontal line marks each group's mean score. The small profile in each row compares that section across channels with the other sections in its group.

The suggestion averages each subject's sections first. It ranks subjects by distance from their group mean, dividing each channel's distance by its range across subjects and adding the distances. The editor initially chooses the first section of the highest-ranked subject. You can choose a different section by clicking it.

## 4. Arrange groups, label panels and calibrate scale bars

Select **Move** or hold **Shift** while dragging. Drop one image onto another to swap their rows. Drag a label, annotation or scale bar to reposition it. Use **Edit → Undo** to reverse a move, or **Edit → Reset label and annotation positions** to start again. Save as a Python project to keep individual label positions.

![The complete figure changes as you adjust group rows and labels](desktop-layout.png)

In **Group rows**, choose **All in one row**. Select **Treated** and click **Move up**. All Treated images now appear to the left of Control. Choose **One group per row** to stack them in that order.

**Move up** and **Move down** change the list order. Groups on different rows keep their row numbers. Use **Row +** or **Row −** to change a row number. Hold **Ctrl** while clicking to select several groups and change their row numbers together.

In **Images and labels**, select a section and use **Move up** or **Move down** to reorder it within its group. Double-click its **Row label** to replace it. Long horizontal labels wrap at word boundaries when there is space beside the panel. Edit the whole label in one go. Hold **Ctrl** and scroll over the area you want to enlarge. Drag the figure to pan. Choose **Fit** to see the entire figure again. Drag the divider to give the preview or controls more room.

Choose **Zoom → 200%** to inspect fine edges and labels. **2× preview** means the editor draws twice as many pixels in each direction. For example, the 702 × 550 figure above has a 1404 × 1100 preview. Layouts larger than four million pixels use a single-resolution preview to limit memory use. Set **Export scale** on the Export page to change the saved dimensions.

**Cell size (px)** sets the width and height of each square in the figure. Rectangular images keep their proportions. Black space fills the unused part of each square. Scale bars use the width of the image itself. Rotating a panel keeps the surrounding rows in place.

Hover over a panel to show four arrows. The top two rotate the image and the bottom two flip it. All channels and the merge turn together. To undo all turns for that image, choose **Reset** in **Choose images**.

In **Scale bar**, choose a length from the menu or type a custom length in micrometres. Check the calibration before exporting.

### Adjust spacing

![Spacing controls for rows, groups, outer margin and adjacent channels](desktop-spacing.png)

**Inner gap** separates channels within an image. **Group column gap** separates groups placed side by side. **Row gap** separates rows of groups. Within a group, the smaller of **Inner gap** and **Row gap** separates stacked images. **Margin** adds whitespace around the figure. **Cancel** restores your previous settings.

### Edit the text around the panels

![Click a heading, channel or row label in the external label editor](desktop-labels.png)

Choose **External labels…**, click a label in the preview and edit **Text**. **Use original** restores the subject and section for a row. The **Source** column keeps the image name. Use the separate **Show** boxes to hide group titles, column labels or row labels. Drag a channel or row label to change its distance from the image. Drag the yellow handle to resize it. You can rotate the column and row text independently. Changing a display label leaves the measurement column names intact.

If a label ends in `...`, the preview and exported figure use a shortened version. Choose **External labels…** and click it to see the full text. Reduce the font size or widen the cells until the full label appears. Check that you can tell similar names apart before exporting.

### Add annotations and scale bars

![A channel name and calibrated scale bar with yellow drag handles](desktop-annotations.png)

The demo starts with channel names inside the panels. In **Annotations…**, choose a **Mode**. **Image name** combines group, subject and section. Use **Custom** with `{image}` for the source name. For **Custom**, combine text with `{channel}`, `{output}`, `{image}`, `{group}`, `{subject}` or `{section}`. For example, `{subject} {output}` shows the subject followed by the channel name or `Merge`. The colour applies to both the label and the scale bar. Pick a length or type a custom value in micrometres.

Drag the label or bar to move it. The position control reads **Free position** between corners. Turn off **Snap dragged objects to corners** to place it close to the edge without snapping. To return to a corner, choose it in the position control.

![The channel label moved to the centre with snapping still enabled](desktop-free-position.png)

Drag a yellow handle up or down to change the font size or bar thickness. Choose **OK** to apply the changes to the figure or **Cancel** to restore the previous settings.

### Check calibration for the selected images

![Width and height settings for the two selected sections](desktop-calibration.png)

In **Layout**, choose **Calibration…**. Each row represents a selected image. **Original size** shows the width × height of one pixel before rotation. The demo uses a **Shared** size of 0.5 µm per pixel.

**Bar width** shows the length in overview pixels after rotation, before export scaling. **Needs size** means the source has no calibration. **Does not fit** means the bar would be shorter than four pixels, extend into the margins or leave too little room for its caption. Adjust the length or cell size in **Layout**. If **Export** reports **Caption does not fit**, try a smaller font in **Annotations** or move the bar to a corner. The app omits the line and caption together.

New desktop projects start with **Scale bar** on. If only some images have pixel sizes, the preview shows bars on the calibrated images where they fit. **Export** lists each omission and its reason. Turn off **Scale bar** to remove all bars.

To require a bar on every image, clear **Omit scale bars on images without calibration or where the bar does not fit** and choose **Apply**. Resolve any warnings before exporting. Python projects keep their saved setting, including projects made before this option was available.

When you open a Fiji project, **Scale bar** follows the setting saved in Fiji. To keep the requirement for a bar on every image, save as a Python project.

In **Export**, check **Scale bars omitted** for the source names and reasons. The figure keeps the other bars. The export log and `settings.json` list omissions. With **Quantification, manifest and methods** enabled, `manifest.csv` records the bar status for each panel and `Supporting files/methods.txt` lists the affected sources.

1. To use each file’s **Embedded** calibration, clear **Pixel size** in Layout and leave both cells in the row blank.
2. For **Missing pixel size**, check the microscope settings. Double-click the width and height cells and enter both values in µm per pixel. Choose **Apply**. These **Manual** values take priority over the shared size and file metadata. If you don’t know the size, leave that image without a bar.
3. After a quarter-turn, the original height sets the horizontal scale. For example, the first image below uses 0.8 µm per pixel horizontally after rotation.

![The first image uses embedded calibration and the second uses manually entered dimensions](desktop-calibration-mixed.png)

## 5. Export the figure or save measurements

![Choose formats, scale, supporting files and whole-project outputs](desktop-export.png)

Choose **Browse** to select a parent folder. The app creates a figure folder under **Figure Panels**. If that output tree already exists, check the proposed folder and choose **OK** to create a separate export. Repeated names get a number such as `Figure_2`. You can also type the exact path of a new folder. Select the formats you need, then **Build figure**. Use **Cancel export** to stop. The log lists the files written and counts the files in **All project images** separately. Choose **Open folder** to inspect them. If you edit the figure, the file list changes back to a preview. Choose **Build figure** again to save the changes. Existing folders are protected. For just the data, choose **Save measurements only…**. The demo produces 12 measurement rows, two selected images and six panels with the merge enabled.

**Export scale** multiplies the pixel dimensions. At 2× the figure has twice the width and height. **Resolution** sets the printed size at that pixel count. Neither changes the measured intensity values.

| To do this | Choose or open |
| --- | --- |
| Review the assembled figure | PNG or TIFF |
| Edit text and scale bars alongside embedded images | SVG |
| Reuse individual display-adjusted panels | Choose **PNG** and **Individual panels**. Find each channel and merge in `Supporting files/panels`. For images sent from PyFLASH, open `Individual Images` and choose a condition folder instead. |
| Open the chosen images as stacks in Fiji | Choose **TIFF** and **Individual panels**. Open a file such as `Supporting files/panels/WT_M01_S1_channels.tif` in Fiji. Move the channel slider to switch between channels. Each stack keeps the image calibration when available and excludes the merge. The values are display-adjusted RGB. |
| Save the vector figure without separate panels | Choose **SVG** alone and clear the supporting file and entire project options. No separate panels are written. |
| Check selections and group scores | Open `Supporting files` for `selection.csv` (subjects), `section_selection.csv` (images), `group_quantification.csv` and `group_quantification.png`. Quick grid and unguided manual selection omit group comparisons. |
| Trace sources and settings | `manifest.csv`, `measurements.csv`, `settings.json` and `Supporting files/methods.txt` |
| Reuse every included field, even unselected sections | **Entire project** writes full-resolution PNGs or a TIFF stack per field in `Supporting files/All project images`. Each stack has one display-adjusted RGB plane per enabled channel. For example, `WT_M01_S1_Nuclei.png` identifies the group, subject, section and channel. **Full-resolution PNGs** also saves `_Merge.png` even when the layout hides the merge. Match numbered duplicates to source files in `images.csv`. |

Keep the original scans for quantitative work. Display-adjusted exports use the chosen contrast limits and colours.

The comparison chart uses your chosen print resolution. Each dot represents one section. Its height shows how far the section sits from the channel mean in standard deviations. The dashed line marks that mean. Outlined dots show your selections.

![Comparison chart exported from the practice project](desktop-comparison.png)

### Trace a panel back to its source

Turn on **Quantification, manifest and methods** before **Build figure**. Open **Supporting files** inside the new figure folder.

1. In `manifest.csv`, find the group, subject and channel. **SourceImageId** identifies the section or series. **ChannelIndex** counts original channels from zero. A merge has index −1. Use **PanelFile** to find the separate image or stack when one was saved. File paths are absolute, so check them before sharing the table.
2. Check **DisplayMin** and **DisplayMax**. **ClippedLowPct** and **ClippedHighPct** give the percentages of pixels strictly below and above those limits. For a merge, read the contributing channel rows. **PixelWidthUm** and **PixelHeightUm** give the pixel sizes after rotation.
3. Open `selection.csv` to compare subjects. **SectionCount** is the number of included sections. **Value** averages them for one subject and channel. **GroupMean** averages the subject values, giving each subject equal weight. **Deviation** is the signed difference from that mean divided by the range of subject values. It is zero for a constant group. **Suggested** marks the top-ranked subject and **Chosen** marks the subjects you used.
4. Open `section_selection.csv` for the exact images selected. This is the image list previously saved as `selection.csv` by Python. Quick grid and unguided manual selection retain the image list and leave the subject comparison empty.

For example, a subject with section values 10 and 30 contributes 20. With two other subjects at 80 and 50, the subject mean is 50. The first subject's deviation is (20 − 50) / (80 − 20) = −0.5. The section chart weights each section equally, so its mean can differ.

The top-level `manifest.csv` keeps the compact Python panel list and relative paths. Use `Supporting files/methods.txt` to review calibration, display limits and the draft methods paragraph.

## Save and resume a project

Press **F1** for the guide to the current step. **Edit → Undo** and **Redo** move through edits. After an interruption, choose **Edit → Recover draft** and open the entry for your source. Keep the original images available. Save a named project before closing normally.

Choose **Edit → View Python code** to copy the current channel settings, reviewed picks and layout. The code checks the original source and returns a measurement table and a rendered figure. For images supplied as arrays, provide the original mapping as `images` before running the code.

Choose **Save project…** and give the project a new name. Use a Python project (`.fpb.json`) to save an unfinished manual selection or scale bar. You can reopen the draft and finish it before export. **Open project…** restores the channels, selections, orientations, layout and export settings in a separate window. Your current edits and selected step stay in the original window. The second window opens slightly offset on the same screen. If both show the same project name, look for **(2)** in the new title bar. You can compare the saved layout against your work in progress and close either window independently. Keep the original images and any guiding CSV. The project stores settings and source fingerprints, without copying image pixels. If you moved a folder, locate it when prompted. A change to the source pixels or embedded calibration prevents reopening.

**Open project…** accepts Python `.fpb.json` and [Fiji](FIJI.md) `.fpb.xml` projects. Keep the source folder together with its original filenames. Save your edits under a new name. Choose **Fiji project** in the save dialog to continue in Fiji. Use original files, automatic axes, **One per group** or **Quick grid**, a Fiji palette and either maximum projection or the first slice. For manual selections, custom colours or in-memory data choose **FigurePanelBuilder project** to retain the Python settings.

### Reconnect a project to its original images

If the original folder still exists but its contents have changed, choose **Locate original images…** beside the error. Select the original folder or a matching copy with the same filenames and subfolders. For a project made from one image, select the image when prompted.

![The original image differs from the saved project. Locate original images appears beside the error.](desktop-locate-images.png)

If the project uses an external measurement table, choose **Locate original CSV…** and select the unchanged table. You can cancel either picker and continue working in the current project. The new window opens only after the source checks pass.

Check the chosen sections and scale bars in **Layout**. Only the selected images need calibration for a scale bar. Save a new project to remember the new file locations. The old project keeps its original paths.

## Linux desktop requirements

Use a graphical desktop session. If a minimal Debian or Ubuntu installation reports a missing `libEGL.so.1` or Qt platform plugin, install the desktop libraries and reopen the app.

```bash
sudo apt-get update
sudo apt-get install libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libdbus-1-3 libfontconfig1 libxcb-icccm4 libxcb-keysyms1 libxcb-xinerama0 libxcb-shape0 libxcb-render-util0
```
