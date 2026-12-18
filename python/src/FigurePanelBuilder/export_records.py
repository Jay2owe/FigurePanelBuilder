"""Fiji-compatible audit tables for the desktop export."""
from pathlib import Path
import re

import numpy as np

from . import _rank_subjects, _rank_fields
from .layout import format_length


PANEL_COLUMNS = (
    "Group Subject Section SourceFile SourceImageId ZMode ChannelIndex ChannelName LUT "
    "PanelFile WidthPx HeightPx PixelWidthUm PixelHeightUm CalibrationSource DisplayMin "
    "DisplayMax RangeSource ClippedLowPct ClippedHighPct StatisticName StatisticValue "
    "GroupMean GroupRank SuggestedSubject ChosenSubject SelectionMethod Grouping"
).split()
SUBJECT_COLUMNS = (
    "Group Subject SectionCount ChannelName StatisticName Value GroupMean Deviation "
    "AggregationUnit Suggested Chosen"
).split()
NA = "not available"



def methods_header(result, layout, calibration, choices):
    from datetime import datetime
    settings = result.settings
    quick = settings.get("quick_grid")
    guided = not (quick or settings.get("unguided"))
    picks = result.measurements.drop_duplicates("image").set_index("image").loc[result.selected]
    bar = layout.get("scale_bar_um")
    lines = ["FIGURE PANEL BUILDER - RECORD",
             f"Generated {datetime.now().astimezone().isoformat(timespec='seconds')}",
             f"Python version of FigurePanelBuilder {settings['version']}", "",
             f"Cell size (px)  {layout['panel_width']}",
             f"Export scale  {choices['scale']}x",
             f"Print resolution  {layout['dpi']} dpi",
             "Scale bar  "+(f"{format_length(bar)} micrometres" if bar else "off"),
             f"Depth handling  {settings['projection']}",
             "Selection method  "+("Quick grid" if quick else settings["selection"]),
             "Guiding statistic  "+(settings["guiding_statistic"] if guided else "none"),
             "", "SHARED DISPLAY RANGES"]
    for (name,(lo,hi)),colour in zip(result.ranges.items(),layout["colors"]):
        lines.append(f"{name}  {lo:g} to {hi:g}  {colour}")
    lines.extend(["", "SELECTED IMAGES AND PIXEL SIZE AFTER ROTATION"])
    for name,row in picks.iterrows():
        size = calibration.get(name)
        units = f"{size[0]:g} x {size[1]:g} micrometres per pixel" if size else "uncalibrated"
        lines.append(f"{name}  {row.group}  {row.subject}  {row.section}  {units}")
    if layout.get("omitted_bars"):
        lines.extend(["", "SCALE BARS OMITTED"])
        lines.extend(f"{name}  {reason}" for name,reason in layout["omitted_bars"].items())
    return "\n".join(lines+["","SUGGESTED METHODS TEXT",""])


def subject_records(result):
    import pandas as pd
    """Report suggestions at the same unit as the chooser."""
    settings = result.settings
    rows, ranks = [], {}
    if not settings.get("quick_grid") and not settings.get("unguided"):
        metric = settings["guiding_statistic"]
        data = result.measurements
        if "guiding_value" in data:
            data = data.drop_duplicates("image")
            data = data.assign(channel=metric, brightest_mean=data.guiding_value)
        for group, subset in data.groupby("group", sort=False):
            if settings.get("rank_fields"):
                order,values,span = _rank_fields(subset)
                center = values.apply(lambda column: sum(column)/len(column))
                labels = subset.drop_duplicates("image").set_index("image").subject
                for index,image in enumerate(order,1):
                    ranks[group,image] = (index,labels[order[0]])
                    for channel,value in values.loc[image].items():
                        rows.append((group,labels[image],1,channel,metric,value,center[channel],
                                     (value-center[channel])/span[channel],"field",
                                     "yes" if index==1 else "no","yes" if image in result.selected else "no",image))
                continue
            order, means, span = _rank_subjects(subset)
            center = means.mean()
            deviation = (means-center)/span
            counts = subset.groupby(["subject","channel"]).image.nunique()
            selected = set(subset.loc[subset.image.isin(result.selected),"subject"])
            for index, subject in enumerate(order,1):
                ranks[group,subject] = (index, order[0])
                for channel in subset.channel.unique():
                    rows.append((group,subject,counts[subject,channel],channel,metric,
                                 means.loc[subject,channel],center[channel],deviation.loc[subject,channel],
                                 "subject","yes" if index==1 else "no","yes" if subject in selected else "no"))
    columns = SUBJECT_COLUMNS+(["SourceImage"] if settings.get("rank_fields") else [])
    return pd.DataFrame(rows,columns=columns),ranks


def source_path(source, name):
    if not isinstance(source,(str,Path)):
        return NA
    root = Path(source).absolute()
    return str(root / re.sub(r"#series=\d+$","",name) if root.is_dir() else root)


def write_records(support, destination, result, panels, calibration, sources, source):
    import pandas as pd
    settings = result.settings
    quick = settings.get("quick_grid")
    manual = settings.get("unguided")
    data = result.measurements
    subjects,ranks = subject_records(result)
    subjects.to_csv(support/"selection.csv",index=False)
    by_subject = {(r.Group,getattr(r,"SourceImage",r.Subject),r.ChannelName):r for r in subjects.itertuples()}
    images = data.drop_duplicates("image").set_index("image")
    metric = settings["guiding_statistic"] if not quick and not manual else "none"
    method = "none" if quick else "manual" if manual else settings["selection"]
    rows = []
    for panel in panels:
        key = panel["image"]
        meta = images.loc[key]
        group,subject = meta.group,meta.subject
        unit = key if settings.get("rank_fields") else subject
        rank,suggested = ranks.get((group,unit),(NA,"none" if quick else NA))
        channel = panel["channel"]
        slot = panel["column"]-1
        planes = result.images[key]
        height,width = planes.shape[-2:]
        sx,sy = calibration.get(key,(NA,NA))
        if slot < len(result.ranges):
            index = settings["source_channels"][slot]-1
            low,high = result.ranges[channel]
            plane = planes[slot]
            below = 100*np.count_nonzero(plane<low)/plane.size
            above = 100*np.count_nonzero(plane>high)/plane.size
            origin = "cohort_percentile_0.1_99.9" if quick else "locked"
            colour = sources["colours"][slot]
        else:
            index,colour = -1,"merge"
            low = high = below = above = NA
            origin = "component channel ranges"
        value = by_subject.get((group,unit,metric if "guiding_value" in data else channel))
        output = str((destination/panel["file"]).absolute()) if panel["file"] else NA
        rows.append((group,subject,meta.section,source_path(source,key),key,settings["projection"],
                     index,channel,colour,output,width,height,sx,sy,sources["calibration"].get(key,NA),
                     low,high,origin,below,above,metric,value.Value if value else NA,
                     value.GroupMean if value else NA,rank,suggested,"none" if quick else subject,
                     method,"none" if quick else "metadata"))
    pd.DataFrame(rows,columns=PANEL_COLUMNS).to_csv(support/"manifest.csv",index=False)
