# FigurePanelBuilder project context

The [Fiji interface](docs/FIJI.md) and [Python package](docs/Python.md) share this repository. Check the [deployment contract](DEPLOY_CONTRACT.md) for release scope and checks. Distribution and import spelling are both `FigurePanelBuilder`.

## Python

Start with the [Python usage guide](python/README_AI.md) or the [portable topic index](python/FigurePanelBuilder_context.json). Use `python -m FigurePanelBuilder.agent_cli discover` to list headless actions.

Run `python -m FigurePanelBuilder` or `FigurePanelBuilder.launch()` for the [standalone desktop app](docs/Desktop.md). Qt is loaded only when requested. Use the same PanelResult renderer for scripted and desktop exports. Keep synthetic calibration separate from real data.

The standalone package in `python/` reads TIFF and NumPy data and requires no Fiji installation. Use `analyze` for values, `quick_grid` for all sections and `run_pipeline` for selection and export. Use `demo()` for practice. Inspect `result.measurements`, `result.selected`, `result.images` and `result.ranges` directly. Use `result.export` for a new figure directory. Treat scale calibration as explicit input.

## Fiji

The Java interface lives in `src/main/java/fpb`. Use [the Groovy guide](docs/Analysis.md) for the plugin API. The wizard handles Bio-Formats, project XML, layout editing and manual choices. Python does not load Fiji projects. Compare the shared range and subject-ranking rules on matched inputs before claiming cross-language equivalence.

## Release boundaries

Python uses the manual GitHub Actions workflow and [PyPI](https://pypi.org/project/FigurePanelBuilder/). Fiji uses Maven, GitHub releases, Zenodo and the ImageJ update site. Their release versions are independent. Never infer a Python version from the Fiji JAR.
