"""Stage a complete wizard export before making the new folder visible."""
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import ImageColor

from .layout import compose, color_planes


def quantification(result):
    """Section observations and pooled channel z scores, as in the chooser."""
    data = result.measurements
    if "guiding_value" in data:
        data = data.drop_duplicates("image").assign(channel_index=1,channel=result.settings["guiding_statistic"])
    value = "guiding_value" if "guiding_value" in data else "brightest_mean"
    table = data[["channel_index","channel","group","subject","section","image",value]].copy()
    table.columns = ["ChannelIndex","ChannelName","Group","Subject","Section","SourceImage","SectionValue"]
    table.insert(2,"StatisticName",result.settings["guiding_statistic"])
    by_channel = table.groupby("ChannelIndex").SectionValue
    by_group = table.groupby(["ChannelIndex","Group"])
    overall = by_channel.transform("mean")
    sd = by_channel.transform("std")
    table["ZScore"] = ((table.SectionValue-overall)/sd.where(sd>0)).fillna(0.)
    for label, key in (("N","count"),("Mean","mean"),("SD","std"),("SEM","sem"),("Min","min"),("Max","max")):
        table["Group"+label] = by_group.SectionValue.transform(key)
    table["GroupZMean"] = by_group.ZScore.transform("mean")
    table["OverallN"] = by_channel.transform("count")
    table["OverallMean"] = overall
    table["OverallSD"] = sd
    table["Chosen"] = table.SourceImage.isin(result.selected)
    return table


def save_records(root, result, records, chart, layout, destination, calibration, sources, source, choices):
    import pandas as pd
    from .export_records import write_records, methods_header
    dpi = layout["dpi"]
    support = root/"Supporting files"
    result.to_csv(root/"measurements.csv")
    manifest = pd.DataFrame(records)
    manifest.to_csv(root/"manifest.csv",index=False)
    write_records(support,destination,result,records,calibration,sources,source)
    source_note = ("Source values are flattened RGB display intensities. Original fluorescence channels cannot be recovered. "
                   if result.settings.get("colour_copies") else "")
    source_note = methods_header(result,layout,calibration,choices)+source_note
    if result.settings.get("unguided"):
        data = result.measurements.drop_duplicates("image")
        data[["image","group","subject","section","selected"]].to_csv(support/"section_selection.csv",index=False)
        (support/"methods.txt").write_text(source_note+"Manual selection without a guiding statistic.\n",encoding="utf8")
        return
    if result.settings.get("quick_grid"):
        data = result.measurements.drop_duplicates("image")
        data[["image","group","subject","section","selected"]].to_csv(support/"section_selection.csv",index=False)
        (support/"methods.txt").write_text(
            source_note + f"FigurePanelBuilder {result.settings['version']} Quick grid included every enabled image. "
            "Numbers identify images in source order. No group comparison or representative "
            "selection was performed. Shared channel limits used the 0.1 and 99.9 percentiles "
            "of included images. Exported panels contain display-adjusted RGB values.\n",encoding="utf8")
        return
    table = quantification(result)
    table.to_csv(support/"group_quantification.csv",index=False)
    chart.save(support/"group_quantification.png",dpi=(dpi,dpi))
    metadata = table.drop_duplicates("SourceImage")[["SourceImage","Group","Subject","Section","Chosen"]]
    metadata.to_csv(support/"section_selection.csv",index=False)
    settings = result.settings
    metric = settings["guiding_statistic"]
    metric = (f"mean of the brightest {settings['brightest_percent']:g}% of pixels"
              if "guiding_value" not in result.measurements else f"imported column {metric}")
    source_note += ("Suggestions ranked individual fields by distance from the group mean, "
                    "with equal weight for each field. " if settings.get("rank_fields") else
                    "Suggestions ranked subjects by distance from the group mean after averaging each subject’s sections. ")
    (support/"methods.txt").write_text(
        source_note + f"FigurePanelBuilder {settings['version']} used {settings['projection']} projection for depth stacks. "
        f"Selection mode was {settings['selection']}. The guiding statistic was the {metric}. "
        "Each point represents one included section. Scores use the mean and sample standard deviation "
        "across all included sections within a channel. Constant or single values have score zero. "
        "Horizontal lines mark group means. Black outlines indicate selected sections. "
        "Channel limits and colours were shared across sections. Full-resolution panels and stacks "
        "are display-adjusted RGB images. Use the original scans for intensity measurements.\n",
        encoding="utf8")


def write_channel(writer, image, labels, pixel):
    resolution = {}
    metadata = {"Labels":list(labels)}
    if pixel:
        # Each TIFF resolution is the ratio of two unsigned 32-bit integers.
        # ImageJ can also use the physical unit from the stack description.
        limit = 2**32-1
        for factor,tag,unit in ((10000,"CENTIMETER","um"),(1,"NONE","um"),(.001,"NONE","nm")):
            values = tuple(factor/size for size in pixel)
            if all(1/limit <= value <= limit for value in values):
                resolution = dict(resolution=values,resolutionunit=tag)
                metadata["unit"] = unit
                break
        else:
            raise ValueError("Pixel dimensions cannot be represented in the TIFF stack. Check Calibration.")
    writer.write(np.asarray(image),contiguous=True,photometric="rgb",
                 metadata=metadata,
                 **resolution)


def reserve(value, used, suffix=""):
    name = value
    if name.casefold() in used:
        name += suffix
    n = 2
    while name.casefold() in used:
        name = f"{value}{suffix}_{n}"
        n += 1
    used.add(name.casefold())
    return name


def panel_names(result, png, tiff, merge):
    """Reserve PNG names before stack names, as Fiji FigureWriter does."""
    def safe(value, fallback):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", str(value).strip() or fallback)
        return re.sub("_+", "_", name).lstrip(".")[:140] or "File"

    labels = result.measurements.drop_duplicates("image").set_index("image")
    used, bases, files = set(), {}, {}
    folder = Path("Supporting files") / "panels"
    channels = list(result.ranges)
    if merge and len(channels) > 1:
        channels.append("Merge")
    for key in result.selected:
        row = labels.loc[key]
        base = safe(row.group, "Unassigned") + "_" + safe(row.subject, "Unknown")
        if str(row.section).strip():
            base += "_" + safe(row.section, "Section")
        bases[key] = base[:115]
        if png:
            for column, channel in enumerate(channels, 1):
                stem = reserve(bases[key] + "_" + safe(channel, "Panel")[:75], used)
                files[key, column] = folder / (stem + ".png")
    if tiff:
        for key, base in bases.items():
            files[key, "stack"] = folder / (reserve(base + "_channels", used) + ".tif")
    return files


def project_names(metadata, channels):
    """Fiji stems, with case-insensitive collision checks across the whole folder."""
    def safe(value):
        return re.sub(r"[^A-Za-z0-9._-]", "_", value.strip()) or "panel"

    bases, pngs = set(), set()
    for group, subject, section in metadata:
        stem = safe(group) + "_" + safe(subject)
        if section.strip():
            stem += "_" + safe(section)
        base = reserve(stem[:115], bases)
        merge = reserve(base + "_Merge", pngs)
        names = [reserve(base + "_" + safe(label)[:75], pngs, f"_C{number}")
                 for label, number in channels]
        yield base, names + [merge]


def project_images(root, result, options, choices, calibration, checkpoint, advance, metadata_rows):
    import tifffile
    import pandas as pd
    folder = root/"All project images"
    folder.mkdir()
    colors = [ImageColor.getrgb(c) for c in options["colors"]]
    count = len(colors)
    index = []
    labels = {row[0]:row[1:4] for row in metadata_rows}
    channels = list(zip(result.ranges, result.settings["source_channels"], strict=True))
    names = project_names((labels[key] for key in result.images), channels)
    for name, planes in result.images.items():
        checkpoint()
        base, pngs = next(names)
        stack = folder/(base+"_channels.tif")
        pixel = calibration.get(name)
        index.append(dict(image=name,prefix=base,width_um=pixel[0] if pixel else None,
                          height_um=pixel[1] if pixel else None))
        merged = choices["all_png"]
        with (tifffile.TiffWriter(stack, imagej=True) if choices["all_tiff"] else nullcontext()) as writer:
            layers = color_planes(planes,result.ranges.values(),colors,merged)
            for j, image in enumerate(layers):
                checkpoint()
                if choices["all_png"]:
                    image.save(folder/(pngs[j]+".png"))
                if writer and j<count:
                    write_channel(writer,image,result.ranges,pixel)
        advance(f"Exported {name}")
    pd.DataFrame(index).to_csv(folder/"images.csv",index=False)


def flash_segment(value,fallback):
    """Keep readable labels while escaping unsafe filename characters as FLASH does."""
    from pathlib import PureWindowsPath
    def encode(c):
        if c in '\\/:*?"<>|%' or ord(c)<32 or 127<=ord(c)<=159:
            return "".join(f"%{b:02X}" for b in c.encode("utf8"))
        return c
    name="".join(map(encode,value.strip() or fallback))[:140]
    name=name.encode("utf8")[:210].decode("utf8","ignore")
    if name.endswith(("."," ")):
        name=name[:-1]+f"%{ord(name[-1]):02X}"
    return "_"+name if PureWindowsPath(name).is_reserved() else name


def flash_folders(root,result):
    groups=result.measurements.drop_duplicates("image").set_index("image").group
    folders={}
    used=set()
    for image in result.selected:
        base=flash_segment(str(groups[image]),"Condition")
        name=base
        index=1
        while name.casefold() in used:
            index+=1
            name=f"{base}_{index}"
        used.add(name.casefold())
        folder=root/"Individual Images"/name
        folder.mkdir(parents=True)
        folders[image]=folder
    return folders


def export_bundle(path, result, options, choices, calibration, chart, cancel, progress, sources, source, *, project=None, metadata_rows=None):
    import tifffile
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Choose a new output directory: {path}")
    formats = [f for f in ("png","tiff","svg") if choices[f]]
    if not formats:
        raise ValueError("Choose at least one figure format.")
    entire = choices["all_png"] or choices["all_tiff"]
    per_row = len(result.ranges)+int(options["merge"] and len(result.ranges)>1)
    total = len(result.selected)*per_row + len(formats) + int(choices["records"]) + 1
    if entire:
        total += len(result.images)
    completed = 0

    def checkpoint():
        if cancel.is_set():
            raise InterruptedError("Export cancelled. No figure folder was created.")

    def advance(message):
        nonlocal completed
        completed += 1
        progress(message, completed, total)
        checkpoint()

    path.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        root = Path(temp)/"figure"
        support = root/"Supporting files"
        support.mkdir(parents=True)
        panel_png = choices["panels"] and choices["png"]
        panel_tiff = choices["panels"] and choices["tiff"]
        grouped=panel_png and project and project.get("flash_export")
        folders=flash_folders(root,result) if grouped else {}
        panel_paths = {}
        if (panel_png and not grouped) or panel_tiff:
            (support/"panels").mkdir()
            panel_paths = panel_names(result, panel_png and not grouped, panel_tiff, options["merge"])
        records = []
        writer = None

        def receive(image, record):
            nonlocal writer
            key = record["image"]
            record["file"] = ""
            if panel_png:
                if grouped:
                    slot=record["column"]-1
                    filename="Merge.png"
                    if slot<len(result.ranges):
                        number=result.settings["source_channels"][slot]
                        filename=f"C{number}_"+flash_segment(record["channel"],"Channel")+".png"
                    png=folders[key]/filename
                else:
                    png = root / panel_paths[key, record["column"]]
                image.save(png)
                record["png"] = record["file"] = png.relative_to(root).as_posix()
            # compose emits the enabled channels in order, followed by the optional merge.
            column = record["column"]
            if panel_tiff and column <= len(result.ranges):
                stack = panel_paths[key, "stack"]
                if column == 1:
                    writer = handles.enter_context(tifffile.TiffWriter(root/stack,imagej=True))
                write_channel(writer,image,result.ranges,calibration.get(record["image"]))
                record["stack"] = stack.as_posix()
                record["stack_channel"] = column
                if not panel_png:
                    record["file"] = stack.as_posix()
                if column == len(result.ranges):
                    handles.close()
                    writer = None
            records.append(record)
            advance(f"Rendered {record['image']} · {record['channel']}")

        args = dict(options)
        args["width"] = args.pop("panel_width")
        with ExitStack() as handles:
            canvas,svg,_,layout = compose(result,**args,scale=choices["scale"],panel_sink=receive,
                                          include_svg=choices["svg"],checkpoint=checkpoint)
        for fmt in formats:
            checkpoint()
            if fmt=="svg":
                (root/"figure.svg").write_text(svg,encoding="utf8")
            else:
                suffix = "tif" if fmt=="tiff" else fmt
                canvas.save(root/f"figure.{suffix}",dpi=(layout["dpi"],)*2)
            advance("Saved "+fmt.upper())
        del canvas,svg
        if choices["records"]:
            save_records(root,result,records,chart,layout,path,calibration,sources,source,choices)
            advance("Saved measurements and methods")
        from .metadata_csv import write_labels
        if metadata_rows is None:
            metadata = result.measurements.drop_duplicates("image")[["image","group","subject","section"]]
            metadata_rows = list(metadata.itertuples(index=False,name=None))
            write_labels(support/"metadata.csv",metadata_rows)
        else:
            write_labels(support/"metadata.csv",metadata_rows,include_use=True)
        if entire:
            project_images(support,result,options,choices,calibration,checkpoint,advance,metadata_rows)
        if project is not None:
            from .projects import save_project_file
            save_project_file(root/"figure.fpb.json",project)
        config = {**result.settings,**layout,"selected":result.selected,"export":choices,
                  "oriented_pixel_sizes_um":calibration}
        (root/"settings.json").write_text(json.dumps(config,indent=2,allow_nan=False),encoding="utf8")
        checkpoint()
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Choose a new output directory: {path}")
        root.rename(path)
        progress("Export complete",total,total)
    return path
