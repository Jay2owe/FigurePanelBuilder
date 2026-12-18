"""Native, in-memory measurement and shared-contrast microscopy panels."""

from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Mapping
import hashlib
import math
import numpy as np
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

__version__ = "0.5.1rc1"
__all__ = ["analyze", "run_pipeline", "quick_grid", "demo", "PanelResult", "launch", "replay"]

from .replay import replay


def demo(seed=42):
    """Return six synthetic CYX sections with two fluorescence channels."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:128, :160]
    images = {}
    for group, gain in [("Control", 1.0), ("Treated", 1.65)]:
        for i in range(1, 4):
            a = rng.normal(25, 4, (2, *x.shape))
            for _ in range(33):
                cx, cy = rng.uniform(5, 155), rng.uniform(5, 123)
                d = ((x-cx)/rng.uniform(2, 4))**2 + ((y-cy)/rng.uniform(2, 4))**2
                a[0] += rng.uniform(300, 800) * np.exp(-d/2)
                a[1] += gain * rng.uniform(50, 400) * np.exp(-((np.sqrt(d)-2)**2)/0.6)
            images[f"{group}_S{i}"] = a.round().clip(0, 65535).astype(np.uint16)
    return images


def _read(source, axes, recursive=False, calibration=None, desktop=False, frames=None, source_names=None, palettes=None, colour_copies=None,
          checkpoint=None, overview=None):
    if isinstance(source, Mapping):
        if not source:
            raise ValueError("No images supplied")
        for name, a in source.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Use nonempty image names")
            a = np.asarray(a)
            yield name, a, axes or {2:"YX", 3:"CYX", 4:"ZCYX"}.get(a.ndim, "")
        return
    from .sources import TIFF, RASTER, MICROSCOPE, SUFFIXES, raster, image_files
    root = Path(source)
    paths = [root] if root.is_file() else sorted(
        p for p in (image_files(root,recursive) if desktop and source_names is None else
                    root.rglob("*") if recursive else root.iterdir()) if p.is_file() and p.suffix.lower() in (SUFFIXES if desktop else TIFF))
    if source_names is not None and root.is_dir():
        wanted = {name.split("#series=")[0] for name in source_names}
        paths = [p for p in paths if p.relative_to(root).as_posix() in wanted]
    if not paths:
        raise ValueError("No supported images found" if desktop else "No TIFF images found")
    def read(path, calibration, frames, palettes, colour_copies):
        base = path.relative_to(root).as_posix() if recursive and root.is_dir() else path.name
        if path.suffix.lower() in RASTER:
            array = raster(path,desktop=desktop)
            if array.ndim==3:
                colour_copies.add(base)
            yield base,array,"CYX" if array.ndim==3 else (axes or "YX")
            return
        if path.suffix.lower() in MICROSCOPE:
            from ._bioformats import read_series
            for i,count,array,info in read_series(path):
                name = base if count==1 else f"{base}#series={i+1}"
                if info["frames"]>1 and not desktop:
                    raise ValueError("Select one time point and pass its channel data as an array.")
                if frames is not None and info["frames"]>1:
                    frames[name] = info["frames"]
                if calibration is not None and info["pixel"]:
                    calibration[name] = info["pixel"]
                yield name,array,axes or "ZCYX"
            return
        import tifffile
        with tifffile.TiffFile(path) as tif:
            from .calibration import pixel_pair
            if palettes is not None:
                from .sources import imagej_palette
                palette = imagej_palette(tif)
                if palette:
                    palettes[base] = palette
            for index, series in enumerate(tif.series):
                name = base if len(tif.series)==1 else f"{base}#series={index+1}"
                if source_names is not None and name not in source_names:
                    continue
                pair = pixel_pair(tif,index)
                if calibration is not None and pair:
                    calibration[name] = pair
                order = axes or series.axes
                if overview and path==paths[0] and index==0 and len(series.levels)>1 and "S" not in order and "T" not in order:
                    from math import prod
                    levels = [s for s in series.levels[1:] if s.axes==series.axes and
                              prod(s.shape)*s.dtype.itemsize <= 16*1024**2]
                    if levels:
                        level = min(levels,key=lambda s:abs(max(s.shape)-512))
                        overview(name,level.asarray(maxworkers=1),order)
                checkpoint()
                array = series.asarray(maxworkers=1) if parallel else series.asarray()
                if desktop and "S" in series.axes and series.shape[series.axes.index("S")] in (3,4):
                    if "C" in series.axes:
                        raise ValueError(f"{name} has both colour samples and channel planes. Choose the original channel images.")
                    colour_copies.add(name)
                    order = series.axes.replace("S","C")
                    array = array.take([0,1,2],axis=order.index("C"))
                if desktop and "T" in order:
                    axis = order.index("T")
                    if frames is not None and array.shape[axis]>1:
                        frames[name] = array.shape[axis]
                    array = array.take(0,axis=axis)
                    order = order.replace("T","")
                yield name, array, order



    checkpoint = checkpoint or (lambda: None)
    parallel = desktop and len(paths)>1 and all(p.suffix.lower() in TIFF for p in paths)
    if parallel:
        from .sources import ordered_tiffs

        def isolated(path):
            # Update shared metadata in the consumer thread, never in workers.
            info = ({}, {}, {} if palettes is not None else None, set())
            for item in read(path,*info):
                yield item,info

        for item,info in ordered_tiffs(paths, isolated, checkpoint):
            for output,part in zip((calibration,frames,palettes,colour_copies),info):
                if output is not None:
                    output.update(part)
            yield item
    else:
        for path in paths:
            checkpoint()
            yield from read(path,calibration,frames,palettes,colour_copies)


def _project(a, axes, projection):
    axes = axes.upper()
    if axes in ("IYX", "QYX"):
        axes = "ZYX"
    if (len(axes) != a.ndim or len(set(axes)) != len(axes)
            or not set("YX") <= set(axes) <= set("ZCYX")):
        raise ValueError(f"Unsupported axes {axes!r}. Select one time point and specify Z, C, Y, X.")
    if not a.size or a.dtype.kind not in "uif" or not np.isfinite(a).all():
        raise ValueError("Expected nonempty finite real image data")
    for axis in "ZC":
        if axis not in axes:
            a = a[None]
            axes = axis + axes
    a = a.transpose(*(axes.index(c) for c in "ZCYX"))
    if projection == "first":
        return a[0].copy()
    return {"max": np.max, "mean": np.mean, "sum": np.sum}[projection](a, axis=0)


def _metadata(names, metadata):
    import pandas as pd
    if metadata is None:
        return pd.DataFrame([
            dict(image=n, group=n.split("_")[0] if "_" in n else "All",
                 subject=Path(n).stem) for n in names])
    df = metadata
    keys = ["image", "group", "subject"]
    if not set(keys) <= set(df):
        raise ValueError("Metadata requires image, group and subject columns")
    if df[keys].isna().any().any() or any(df[k].astype(str).str.strip().eq("").any() for k in keys):
        raise ValueError("Blank image, group or subject")
    if "section" in df:
        keys.append("section")
        df["section"] = df["section"].fillna("")
    df = df[keys].astype(str)
    if df.image.duplicated().any() or set(df.image) != set(names):
        raise ValueError("Metadata must contain every image exactly once")
    return df.set_index("image").loc[names].reset_index()


def _rank_subjects(rows):
    """Rank channel means by summed range-normalised distance, breaking ties by subject."""
    means = rows.groupby(["subject", "channel"]).brightest_mean.mean().unstack()
    span = (means.max() - means.min()).replace(0, 1)
    distance = ((means - means.mean()).abs() / span).sum(axis=1)
    return distance.sort_values(kind="stable").index.tolist(), means, span


def _rank_fields(rows):
    """FLASH averages normalised channel distances, breaking ties in field order."""
    values = rows.pivot(index="image",columns="channel",values="brightest_mean")
    values = values.loc[rows.image.unique(),rows.channel.unique()]
    span = (values.max()-values.min()).replace(0,1)
    center = values.apply(lambda column: sum(column)/len(column))
    distance = ((values-center).abs()/span).mean(axis=1)
    return distance.sort_values(kind="stable").index.tolist(), values, span


def _select(data, selection):
    if selection == "all":
        return list(data.image.unique())
    chosen = []
    groups = data.group.unique()
    if isinstance(selection, Mapping):
        if set(selection) != set(groups):
            raise ValueError("Supply one image for every group")
    elif selection != "representative":
        raise ValueError("Use all, representative or a group-to-image mapping")
    for group, rows in data.groupby("group", sort=False):
        if isinstance(selection, Mapping):
            image = selection[group]
            if image not in set(rows.image):
                raise ValueError(f"{image} is not in {group}")
        else:
            ranked, means, span = _rank_subjects(rows)
            subject = ranked[0]
            sections = rows[rows.subject == subject].pivot(
                index="image", columns="channel", values="brightest_mean")
            image = ((sections - means.loc[subject]).abs() / span).sum(axis=1).idxmin()
        chosen.append(image)
    return chosen


@dataclass
class PanelResult:
    """Projected planes, measurements and rendering settings for a single cohort."""
    measurements: "pd.DataFrame"
    ranges: dict
    selected: list
    settings: dict
    images: dict = field(repr=False)

    def to_dataframe(self):
        """Return one row per input and channel, including unselected images."""
        return self.measurements.copy()

    def to_csv(self, path=None):
        """Write the full measurement table, or return CSV text without a path."""
        return self.measurements.to_csv(path, index=False)

    def render(self, *, colors=None, merge=True, pixel_size_um=None, scale_bar_um=None,
               panel_width=320, gap=8, dpi=300, row_labels=None, design=None):
        """Return a Pillow RGB preview without writing files."""
        from .layout import compose
        return compose(self, colors, merge, pixel_size_um, scale_bar_um, panel_width, gap, dpi, row_labels, design=design)[0]

    def export(self, output, *, colors=None, merge=True, pixel_size_um=None, scale_bar_um=None,
               panel_width=320, gap=8, dpi=300, row_labels=None, design=None):
        """Write the figure and reproducibility files to a new directory."""
        from .layout import compose, write
        return write(self, Path(output), compose(self, colors, merge, pixel_size_um,
                                               scale_bar_um, panel_width, gap, dpi, row_labels, design=design))


def analyze(source, *, axes=None, channels=None, metadata=None, projection="max",
            percentiles=(0.1, 99.9), ranges=None, selection="all", brightest_percent=1):
    """Project images and measure unscaled pixels. No display or export required."""
    return _analyze(source, axes=axes, channels=channels, metadata=metadata, projection=projection,
                    percentiles=percentiles, ranges=ranges, selection=selection,
                    brightest_percent=brightest_percent)


def _analyze(source, *, axes=None, channels=None, metadata=None, projection="max",
             percentiles=(0.1, 99.9), ranges=None, selection="all", brightest_percent=1,
             progress=None, recursive=False, desktop=False, source_names=None, checkpoint=None, overview=None):
    if projection not in ("max", "mean", "sum", "first"):
        raise ValueError("projection must be max, mean, sum or first")
    low, high = percentiles
    if not 0 <= low < high <= 100 or not 0 < brightest_percent <= 100:
        raise ValueError("Invalid percentiles or brightest_percent")
    images, records = {}, []
    counts = {}
    excluded = set()
    if metadata is not None:
        import pandas as pd
        from .metadata_csv import import_columns, use_image
        metadata = import_columns(metadata.copy() if isinstance(metadata,pd.DataFrame)
                                  else pd.read_csv(metadata,dtype=str,keep_default_na=False))
        if {"image","use","fpbmetadataversion"} <= set(metadata):
            if metadata.image.duplicated().any():
                raise ValueError("Metadata must contain every image exactly once")
            use = metadata["use"].map(use_image)
            excluded = set(metadata.loc[~use,"image"])
            metadata = metadata.loc[use].copy()
    labels = None
    calibration, frames, palettes = {}, {}, {}
    colour_copies = set()
    for name, a, order in _read(source, axes, recursive, calibration, desktop, frames, source_names, palettes if desktop else None, colour_copies, checkpoint, overview):
        if source_names is not None and name not in source_names and name.partition("#series=")[0] not in source_names:
            continue
        if name in excluded:
            excluded.remove(name)
            calibration.pop(name,None)
            colour_copies.discard(name)
            continue
        planes = _project(a, order, projection)
        if labels is None:
            labels = ([f"Channel {j+1}" for j in range(len(planes))]
                      if channels is None else list(channels))
            if (isinstance(channels, str) or not labels or len(set(labels)) != len(labels)
                    or any(not isinstance(c, str) or not c.strip() for c in labels)):
                raise ValueError("Provide unique channel names as a sequence")
        if len(planes) != len(labels):
            raise ValueError(f"{name}: channel count does not match")
        images[name] = planes
        if progress is not None:
            progress(name, planes, len(images))
        digest = hashlib.sha256(np.ascontiguousarray(a).view(np.uint8)).hexdigest()
        for c, plane in zip(labels, planes):
            n = max(1, math.ceil(plane.size * brightest_percent / 100))
            if plane.dtype.kind == "u" and plane.itemsize <= 2 and plane.size >= 262144:
                # Exact integer counts avoid partitioning and pooling large copies.
                bins = np.bincount(plane.ravel(), minlength=65536)
                if c not in counts:
                    counts[c] = bins.copy()
                elif counts[c] is not None:
                    counts[c] += bins
                values = np.arange(len(bins), dtype=np.int64)
                mean = float(values @ bins) / plane.size
                cutoff = int(np.searchsorted(bins.cumsum(), plane.size - n + 1))
                excess = (values[cutoff:] - cutoff) @ bins[cutoff:]
                brightest = float(int(excess) + n * cutoff) / n
            else:
                counts[c] = None
                top = np.partition(plane.ravel(), -n)[-n:]
                mean = float(plane.mean(dtype=float))
                brightest = float(top.mean(dtype=float))
            records.append(dict(image=name, channel=c, mean=mean,
                                brightest_mean=brightest, axes=order,
                                shape="x".join(map(str, a.shape)), dtype=str(a.dtype),
                                pixel_sha256=digest))
    if excluded:
        raise ValueError("Metadata must contain every image exactly once")
    if not images and metadata is not None and metadata.empty:
        raise ValueError("Include at least one image in the metadata table.")
    if not images:
        raise ValueError("The saved image series could not be found.")
    import pandas as pd
    data = pd.DataFrame(records).merge(_metadata(list(images), metadata), on="image",
                                       how="left", validate="many_to_one")
    selected = _select(data, selection)
    data["selected"] = data.image.isin(selected)
    ranges = {} if ranges is None else ranges
    if set(ranges) - set(labels):
        raise ValueError("Unknown channel in ranges")
    limits = {}
    for index, label in enumerate(labels):
        if label in ranges:
            lo, hi = map(float, ranges[label])
        else:
            if counts[label] is not None:
                cumulative = counts[label].cumsum()
                ranks = np.maximum(1, np.ceil(np.asarray([low, high], dtype=float) / 100 * cumulative[-1]))
                lo, hi = map(float, np.searchsorted(cumulative, ranks))
                if lo == hi:
                    occupied = np.flatnonzero(counts[label])
                    lo, hi = float(occupied[0]), float(occupied[-1])
            else:
                pooled = np.concatenate([a[index].ravel() for a in images.values()])
                lo, hi = map(float, np.percentile(pooled, [low, high], method="inverted_cdf"))
                if lo == hi:
                    lo, hi = float(pooled.min()), float(pooled.max())
            if lo == hi:
                lo, hi = min(0., lo), max(1., hi)
        if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
            raise ValueError(f"Invalid range for {label}")
        limits[label] = (lo, hi)
    data["low"] = data.channel.map({k:v[0] for k,v in limits.items()})
    data["high"] = data.channel.map({k:v[1] for k,v in limits.items()})
    settings = dict(version=__version__, projection=projection, percentiles=list(percentiles),
                    brightest_percent=brightest_percent, selection=selection, axes=axes,
                    channels=labels, ranges=limits, embedded_pixel_sizes_um=calibration)
    if colour_copies:
        if colour_copies!=set(images):
            raise ValueError("Open colour copies separately from original channel images.")
        settings["colour_copies"] = True
        data["source_type"] = "Flattened RGB"
    if palettes:
        settings["imagej_palettes"] = palettes
    if frames:
        settings["first_frame_only"] = frames
    return PanelResult(data, limits, selected, settings, images)


def run_pipeline(source, output=None, *, axes=None, channels=None, metadata=None,
                 projection="max", percentiles=(0.1, 99.9), ranges=None, selection="all",
                 brightest_percent=1, colors=None, merge=True, pixel_size_um=None,
                 scale_bar_um=None, panel_width=320, gap=8, dpi=300, row_labels=None, design=None):
    """Measure the cohort, select sections, and optionally export a labelled grid."""
    result = analyze(source, axes=axes, channels=channels, metadata=metadata,
                     projection=projection, percentiles=percentiles, ranges=ranges,
                     selection=selection, brightest_percent=brightest_percent)
    if output is not None:
        result.export(output, colors=colors, merge=merge, pixel_size_um=pixel_size_um,
                      scale_bar_um=scale_bar_um, panel_width=panel_width, gap=gap, dpi=dpi, row_labels=row_labels, design=design)
    return result


def quick_grid(source, output=None, **options):
    """Include every image in input order, sharing contrast across the cohort."""
    return run_pipeline(source, output, selection="all", **options)


def launch(source=None):
    """Open the desktop wizard. Without a source it starts with synthetic data.

    In an existing Qt session the window is returned immediately. Otherwise
    this runs the application event loop until the window closes.
    """
    # All desktop sessions measure a dataset (the practice set if none was
    # supplied). Overlap table imports with Qt, leaving API imports lightweight.
    import sys
    if "pandas" not in sys.modules:
        from threading import Thread
        Thread(target=__import__, args=("pandas",), name="panel-tables").start()
    from .desktop import launch as start
    return start(source)
