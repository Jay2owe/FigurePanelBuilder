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

def stack = { title, shift, multiplier ->
    def pixels = new ij.ImageStack(64, 64)
    for (int z = 1; z <= 5; z++) {
        def plane = new ij.process.ShortProcessor(64, 64)
        if (z >= 2 && z <= 4) {
            for (int id = 1; id <= 4; id++) {
                int x = 12 + 32 * ((id - 1) % 2) + shift
                int y = 12 + 32 * ((id - 1) >> 1)
                plane.setValue(id * multiplier)
                plane.setRoi(x, y, 8, 8)
                plane.fill()
                plane.resetRoi()
            }
        }
        pixels.addSlice(plane)
    }
    new ij.ImagePlus(title, pixels)
}
def folder = java.nio.file.Files.createTempDirectory("panels").toFile()
["Control", "Treated"].each { group ->
    [1, 2].each { n ->
        def sample = stack(group, 0, 40 + n)
        sample.getCalibration().setUnit("um")
        ij.IJ.saveAsTiff(sample, new File(folder, group + "_S" + n + ".tif").path)
    }
}

def run = analyze(folder)
def result = run.result
def table = run.table
println table.size()
if (table.size()) println table.getRowAsString(0)
// Uncomment to display or export. Choose an unused filename.
// table.show("Measurements")
// table.saveAs(new File(System.getProperty("user.home"), "measurements.csv").path)
def output = System.getProperty("practice.csv")
if (output) table.saveAs(output)
return table
