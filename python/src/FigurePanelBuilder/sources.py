"""Image discovery and grayscale raster loading for the desktop wizard."""
from PIL import Image
import numpy as np

TIFF = (".tif",".tiff")
RASTER = (".png",".jpg",".jpeg",".bmp",".gif")
MICROSCOPE = (".lif",".czi",".nd2",".oib",".oif",".lsm")
SUFFIXES = TIFF+RASTER+MICROSCOPE
FILTER = "Images ("+" ".join("*"+ext for ext in SUFFIXES)+")"


def raster(path):
    with Image.open(path) as image:
        if image.mode not in {"1","L","I","I;16","I;16L","I;16B","P"}:
            raise ValueError(f"{path.name} is a colour picture. Choose original grayscale channel images.")
        if image.mode=="P":
            palette = np.array(image.getpalette() or [],dtype=np.uint8).reshape(-1,3)
            if not len(palette) or not (palette==palette[:,:1]).all():
                raise ValueError(f"{path.name} has a colour palette. Choose grayscale channel images.")
            image = image.convert("L")
        if image.mode=="1":
            image = image.convert("L")
        return np.array(image)
