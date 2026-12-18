"""Image discovery and grayscale raster loading for the desktop wizard."""
from PIL import Image
import numpy as np

TIFF = (".tif",".tiff")
RASTER = (".png",".jpg",".jpeg",".bmp",".gif")
MICROSCOPE = (".lif",".czi",".nd2",".oib",".oif",".lsm")
SUFFIXES = TIFF+RASTER+MICROSCOPE
FILTER = "Images ("+" ".join("*"+ext for ext in SUFFIXES)+")"


def image_files(root,recursive):
    """Do not feed an earlier desktop export back into a recursive source scan."""
    if not recursive:
        yield from root.iterdir()
        return
    from os import walk
    from pathlib import Path
    for folder,dirs,files in walk(root):
        here = Path(folder)
        if here!=root and "settings.json" in files and (here/"Supporting files"/"metadata.csv").is_file():
            dirs.clear()
            continue
        for name in files:
            yield here/name


def inspect_folder(root,recursive,axes,checkpoint=None):
    """Inspect TIFF and raster headers without guessing channels from RGB colour copies."""
    from pathlib import Path
    import tifffile
    root = Path(root)
    counts, copies, other = {}, [], []
    for path in sorted(image_files(root,recursive)):
        if checkpoint:
            checkpoint()
        ext = path.suffix.lower()
        if ext not in SUFFIXES or not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        if ext in TIFF:
            with tifffile.TiffFile(path) as tif:
                for i,series in enumerate(tif.series):
                    key = name if len(tif.series)==1 else f"{name}#series={i+1}"
                    if "S" in series.axes and series.shape[series.axes.index("S")] in (3,4):
                        copies.append(key)
                        continue
                    order = axes or series.axes
                    if len(order)!=len(series.shape):
                        raise ValueError(f"Check axes for {key}. Select Auto to read file metadata.")
                    count = series.shape[order.index("C")] if "C" in order else 1
                    counts.setdefault(count,[]).append(key)
        elif ext in RASTER:
            with Image.open(path) as image:
                if color_copy(image):
                    copies.append(name)
                else:
                    counts.setdefault(1,[]).append(name)
        else:
            other.append(name)
    if other:
        counts[0] = other
    return counts,copies


def imagej_palette(tif):
    """Match Fiji's channel colour rule at the brightest point of each lookup table."""
    if not tif.is_imagej or len(tif.series)!=1:
        return []
    tables = (tif.imagej_metadata or {}).get("LUTs")
    if tables is None:
        return []
    tables = np.asarray(tables)
    if tables.ndim==2:
        tables = tables[None]
    if tables.ndim!=3 or tables.shape[1:]!=(3,256):
        return []
    colours = []
    for table in tables:
        rgb = "".join("ff" if v>=128 else "00" for v in table[:,255])
        colours.append("#"+rgb if rgb!="000000" else None)
    return colours


def color_copy(image):
    if image.mode=="P":
        palette = np.array(image.getpalette() or [],dtype=np.uint8).reshape(-1,3)
        return not len(palette) or not (palette==palette[:,:1]).all()
    return image.mode not in {"1","L","I","I;16","I;16L","I;16B"}


def raster(path, *, desktop=False):
    with Image.open(path) as image:
        if color_copy(image):
            if desktop:
                return np.asarray(image.convert("RGB")).transpose(2,0,1)
            raise ValueError(f"{path.name} is a colour picture. Choose original grayscale channel images.")
        if image.mode=="P":
            image = image.convert("L")
        if image.mode=="1":
            image = image.convert("L")
        return np.array(image)


def ordered_tiffs(paths, read, checkpoint, limit=32*1024*1024):
    """Overlap reads only for independent small TIFFs. Yield in source order.

    A worker can decode one series of at most limit bytes. Larger or multi-series
    files are streamed on the caller instead of retaining a whole file in RAM.
    """
    from concurrent.futures import ThreadPoolExecutor
    from collections import deque
    from math import prod
    import tifffile

    def small_file(path):
        checkpoint()
        with tifffile.TiffFile(path) as tif:
            if len(tif.series)!=1:
                return None
            series = tif.series[0]
            if prod(series.shape)*series.dtype.itemsize > limit:
                return None
        checkpoint()
        return list(read(path))

    pending = deque()
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix="image-read") as pool:
        try:
            for path in paths:
                checkpoint()
                pending.append((path,pool.submit(small_file,path)))
                if len(pending)==2:
                    name,job = pending.popleft()
                    result = job.result()
                    checkpoint()
                    yield from read(name) if result is None else result
                    del result,job
            for name,job in pending:
                checkpoint()
                result = job.result()
                yield from read(name) if result is None else result
        finally:
            for _,job in pending:
                job.cancel()
