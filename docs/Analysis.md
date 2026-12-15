# Figure Panel Builder | Choose panels and inspect the manifest

For Python, use the [native FigurePanelBuilder package](Python.md). This page uses Groovy in Fiji.

[Use the Fiji interface](FIJI.md) | [Arguments](#arguments) | [Result object](#result-object) | [Worked example](#worked-example) | [Export CSV](#export-csv)

## Quick example

[Install the plugin](FIJI.md#install). [Download Practice.groovy](https://raw.githubusercontent.com/Jay2owe/FigurePanelBuilder/main/demo/Practice.groovy) with **Save link as**. Open the file in the Fiji Script Editor, select **Language > Groovy** and click **Run**. The script creates its own input and prints the row count and first row. It requires no plots.

The script defines `analyze(folder)`. To change settings, edit its opening lines. This is the complete wrapper around the plugin call.

```groovy
def analyze(folder) {
    def options = fpb.FPBParameters.builder(folder)
        .channel(1, "Signal", fpb.render.ChannelColour.BLUE, 0, 220)
        .pick("Control", "S1").pick("Treated", "S2")
        .scaleBarUm(5d).build()
    def result = fpb.FPB.run(options)
    def table = new ij.measure.ResultsTable()
    result.manifest().each { panel ->
        table.incrementCounter()
        table.addValue("Group", panel.group())
        table.addValue("Subject", panel.subject())
        table.addValue("Channel", panel.channelName())
    }
    return [result: result, table: table]
}
```

## Arguments

These are the settings used in this example. Optional alternatives are marked separately.

| Input or setting | Meaning |
| --- | --- |
| `folder` | Directory containing TIFF files named by group and subject. |
| `channel(1, "Signal", BLUE, 0, 220)` | First channel, display name, colour and integer display limits. Pixels outside the range clip in the rendering. |
| `scaleBarUm(5d)` | Five micrometres. Confirm calibration before export. |
| `pick("Control", "S1")` | Choose one subject per group. The second choice is S2 from Treated. |

## Result object

`run.table` is an ImageJ ResultsTable ready for export. It has **4 rows** in this run. `run.result` holds the plugin output, including details outside the table. The following names apply to `r = run.result` unless stated otherwise. Optional outputs may be empty or unavailable.

| Member | Meaning |
| --- | --- |
| `parameters()` | Settings passed to the builder. |
| `metadataTable()` | Parsed image information. |
| `chooserData(), selection()` | Candidate information and the final choice. |
| `selectedSubjects()` | Subjects selected for the figure. |
| `channelRequests(), panelConfig()` | Channel rendering instructions and layout settings. |
| `manifest()` | Panel records. Use sourceFile(), group(), subject(), section(), channelIndex() and channelName() to trace a panel back to its input. |

## Accessing results

Insert these lines immediately after `def run = analyze(folder)` in [the script](../demo/Practice.groovy). Row indices start at zero. Use the exact column heading, including spaces and units.

```groovy
def r = run.result
println r.selectedSubjects()
println r.manifest()[0].sourceFile()
println run.table.getHeadings()
if (run.table.size()) {
    println run.table.getStringValue("Group", 0)
}
```

## Worked example

The example creates four TIFFs in a temporary directory, two subjects per group. Use the manifest to check which subject represents each group. To write panels, add `.outputFolder(output)` before `.build()` with a new File directory and call `fpb.FPB.write(r)`.

Selected columns from the practice CSV. For longer tables the first two rows and last row are shown.

| Group | Subject | Channel |
| --- | --- | --- |
| Control | S1 | Signal |
| Control | S1 | Merge |
| Treated | S2 | Merge |

To inspect all rows, uncomment `table.show("Measurements")` in the script.

## Export CSV

Insert this after the analysis call. The temporary filename prevents overwriting earlier results. The printed path identifies the saved file.

```groovy
def csv = File.createTempFile("measurements-", ".csv", new File(System.getProperty("user.home")))
run.table.saveAs(csv.path)
println csv.path
```

## Use your own data

Save the downloaded script in your home folder. In a **new** Groovy script, load its method without running the practice input. Replace the example paths or window titles with your own.

```groovy
def script = new GroovyShell(this.class.classLoader).parse(new File(System.getProperty("user.home"), "Practice.groovy"))
def folder = new File("/path/to/tiffs")
def run = script.analyze(folder)
def r = run.result
println run.table.size()
```

## Troubleshooting

If an expected subject is absent, inspect parsed names and channel availability in the metadata table.
