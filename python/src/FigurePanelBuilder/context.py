"""Searchable, offline usage guide. Reading it never opens data or a window."""
from . import __version__

_GUIDE = {
    "overview": ("Choose a workflow", """Install with `python -m pip install FigurePanelBuilder` (Python 3.10+).
Run `python -m FigurePanelBuilder` for the desktop wizard or use the Python calls below without opening it.
For a reviewed layout use Edit → View Python code. The replay action reads the generated settings dictionary as state and requires the same source under the request root or :demo:. For an array collection use fpb.replay(settings, images=images) in Python.
In Images assign group, subject and section. Use Inspect images to see a selected field. In Channels name and tint each channel. In Choose images compare sections, set shared contrast and click a thumbnail to pick a section. Quick grid skips selection and arranges every included image. Layout highlights a row for editing. Export shows the final arrangement. Screen previews are sampled. Measurements and exports use the full projected images.
For headless requests start with `python -m FigurePanelBuilder.agent_cli discover`.
Read a topic with `from FigurePanelBuilder import context` then `print(context.read("practice"))`.
Open project opens .fpb.json or Fiji .fpb.xml in a separate window. Choose a group tab in Choose images to replace the section thumbnails. In Layout, use Calibration to check each selected image. Export lists panels where a scale bar or caption cannot fit or the pixel size is unknown. To require every bar, clear Omit scale bars in Calibration and save as a Python project. Keep the original images and any guiding CSV. For microscope containers install FigurePanelBuilder[bioformats], install Java and set FIJI_HOME to the Fiji.app folder or BIOFORMATS_JAR to bioformats_package.jar."""),
    "practice": ("Build a practice figure", """Use an empty working directory. Six synthetic images have two channels each.
```python
import FigurePanelBuilder as fpb
result = fpb.run_pipeline(fpb.demo(), output="practice", channels=["Nuclei", "Signal"],
                          selection="representative")
assert len(result.selected) == 2
assert len(result.measurements) == 12
print(result.selected, result.ranges)
```
Open `practice/figure.png`. Expect one row per group and columns for both channels and the merge.
The table retains all 12 measurements. Replace `fpb.demo()` with a TIFF or folder path and
use a fresh output name. Set channel names to match the real input. Supply actual calibration for scale bars."""),
    "inputs": ("Read TIFF images and metadata", """Pass a single-series TIFF, a folder of TIFFs (one level, sorted), or a Python dictionary of image names to finite numeric arrays.
Array axes default to YX, CYX or ZCYX for two, three or four dimensions. C is channel, Z is depth and YX is the image plane.
For TIFFs the reader uses the series axes. Set axes explicitly if needed. IYX and QYX are treated as depth stacks.
Select one time point first. Keep the same channel count and order across images.
Use a CSV or DataFrame with image, group and subject columns, exactly one row per image, including file extensions.
Without metadata, the prefix before the first underscore defines the group (otherwise All) and the filename stem identifies the subject."""),
    "selection": ("Measure intensity and select sections", """Use `fpb.analyze(source)` for measurements without rendering. Projection choices are max (default), mean or sum across depth.
The mean of the brightest 1% of projected pixels per channel drives ranking. Set brightest_percent to change that fraction.
Selection defaults to all images. With selection="representative", the program averages section scores by subject and channel within each group.
It minimises summed absolute distances from group channel means, normalised by each channel's subject range (one for a constant channel).
It then chooses the closest section to that subject using the same scaling. Each subject has equal weight.
For manual choices pass a mapping from every group to one of its image names. For example:
```python
import FigurePanelBuilder as fpb
result = fpb.analyze(fpb.demo(), selection={"Control": "Control_S1", "Treated": "Treated_S2"})
print(result.selected)
```"""),
    "results": ("Read PanelResult and save measurements", """```python
import FigurePanelBuilder as fpb
result = fpb.analyze(fpb.demo(), selection="representative")
table = result.to_dataframe()
print(table.loc[table.selected, ["image", "channel", "mean", "brightest_mean"]])
print(result.images[result.selected[0]].shape)
csv_text = result.to_csv()
```
measurements is the full DataFrame, one row per image/channel. to_dataframe() returns a copy.
image, group and subject identify the sample. mean and brightest_mean use unscaled projected pixel values.
axes, shape, dtype and pixel_sha256 describe the input. low and high are shared display limits. selected marks chosen images.
result.selected lists names in figure order. result.images maps every name to a projected channel-height-width array.
result.ranges maps channel labels to low/high pairs. result.settings records version, projection, percentiles, brightest_percent,
selection, axes, channels and ranges. Use result.to_csv("values.csv") to write all rows to a fresh filename.
In direct Python this can replace an existing file."""),
    "render": ("Preview and export a panel grid", """```python
import FigurePanelBuilder as fpb
result = fpb.analyze(fpb.demo(), channels=["A", "B"])
preview = result.render(merge=False)
print(preview.size)
result.export("grid", merge=False)
```
render returns a Pillow RGB image. export creates a new folder. quick_grid(source, output) includes every image.
run_pipeline(source, output) combines analysis and export. Omitting output skips file creation.
The default limits use pooled 0.1 and 99.9 percentiles per channel before selection. Pass ranges={"A": [0, 800]} to fix A.
Pass colors as one RGB colour name or hex string per channel. merge adds a composite for multichannel images.
row_labels maps image names to labels. panel_width and gap set pixel dimensions. dpi sets print resolution.
Use measured pixel_size_um and a matching scale_bar_um in micrometres. Never assume calibration.
Outputs include figure.png, figure.svg, panels/ with RGB TIFFs, manifest.csv mapping panel positions to files,
measurements.csv for the full cohort and settings.json with selection and rendering settings."""),
    "requests": ("Run a headless request", """Use `python -m FigurePanelBuilder.agent_cli describe export` for required inputs and live defaults.
Save this JSON as request.json in an empty working directory.
```json
{"action":"export","params":{"source":":demo:","output":"example","selection":"representative"},"reasons":{"selection":"practice recipe"}}
```
```bash
python -m FigurePanelBuilder.agent_cli script @request.json
python -m FigurePanelBuilder.agent_cli run @request.json
```
Expect ok=true, two selected images, 12 rows and a preview at example/figure.png.
script validates the request without loading images or writing. run and submit execute once.
Use --root to set an existing working directory. Requests accept inline JSON, @file or - for standard input.
Use inspect with a TIFF path to read measurements, or inspect alone for the demo.
demo lists synthetic image shapes. analyze and measurements return rows. csv returns text or writes a .csv output.
preview writes a .png. export and quick_grid require new folders. For these actions source is a relative path or :demo:.
metadata accepts a CSV path or a list of row objects. Include reasons for overrides. Results include a receipt and equivalent_script.
Only pass top-level replace=true after explicit approval for a specific existing PNG or CSV. Replaying that script replaces the file again."""),
    "troubleshooting": ("Resolve input and output errors", """No TIFF images found: point source directly at the folder containing .tif or .tiff files.
Unsupported axes: check the actual dimension order and supply axes, for example ZYX for a depth stack. Extract one time point first.
Metadata must contain every image exactly once: compare the image column to the complete filenames, remove duplicates and include unselected images.
Supply one image for every group: match manual selection keys to group names and values to filenames in each group.
Choose a new output directory: retain the existing export and change output to an unused path.
Scale label does not fit: increase panel_width and verify the bar fits the calibrated field.
A successful run has the expected number of selected names and a measurement row for each image and channel."""),
}


def topics():
    return list(_GUIDE)


def read(topic="overview", *, format="text"):
    if not isinstance(topic, str) or topic not in _GUIDE or format not in ("text", "json"):
        error = "Use text or json and choose a topic from " + ", ".join(topics())
        return error if format == "text" else dict(ok=False, error=error, suggestions=topics())
    title, content = _GUIDE[topic]
    if topic == "overview":
        content += "\n\n" + "\n".join(f"- {k} - {v[0]}" for k, v in _GUIDE.items() if k != topic)
    related = ["inputs", "results", "render"] if topic in ("practice", "selection") else ["overview"]
    if format == "json":
        return dict(ok=True, version=__version__, topic=topic, title=title, content=content,
                    prerequisites=[], related=related if topic != "overview" else topics()[1:])
    return title + "\n\n" + content


def search(query, *, limit=5):
    if not isinstance(query, str) or not query.strip() or type(limit) is not int or limit < 1:
        return dict(ok=False, error="Supply search words and a positive integer limit", results=[])
    terms = set(query.lower().split())
    hits = []
    for key, (title, body) in _GUIDE.items():
        score = sum(3 * (t in title.lower()) + (t in body.lower()) for t in terms)
        if score:
            hits.append((score, dict(topic=key, title=title, description=next(
                (line for line in body.splitlines() if any(t in line.lower() for t in terms)), title))))
    return dict(ok=True, results=[hit for _, hit in sorted(hits, key=lambda x: -x[0])[:limit]])
