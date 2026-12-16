"""Read lateral pixel sizes only when physical units are explicit."""
from math import isfinite
import xml.etree.ElementTree as ET


def _microns(value,unit):
    unit = str(unit).casefold().strip().replace("μ","u").replace("µ","u")
    factor = {"um":1,"micron":1,"microns":1,"micrometer":1,"micrometre":1,
              "nm":.001,"mm":1000,"cm":10000,"m":1e6}.get(unit)
    if factor is not None and value is not None:
        size = float(value)*factor
        if isfinite(size) and size>0:
            return size
    return None


def pixel_pair(tif,index):
    try:
        if tif.ome_metadata:
            root = ET.fromstring(tif.ome_metadata)
            image = root.findall("{*}Image")[index]
            pixels = image.find("{*}Pixels")
            if pixels is not None:
                pair = [_microns(pixels.get("PhysicalSize"+axis),
                                 pixels.get("PhysicalSize"+axis+"Unit","µm")) for axis in "XY"]
                if all(pair):
                    return pair
                if any(pair):
                    return None
        unit = (tif.imagej_metadata or {}).get("unit","")
        tags = tif.series[index].pages[0].tags
        if _microns(1,unit) and int(tags.get("ResolutionUnit",1).value if "ResolutionUnit" in tags else 1)==3:
            unit = "cm"
        if not unit:
            return None
        pair = []
        for axis in "XY":
            num,den = tags[axis+"Resolution"].value
            pair.append(_microns(den/num,unit))
        return pair if all(pair) else None
    except (AttributeError,KeyError,ValueError,IndexError,TypeError,ZeroDivisionError,ET.ParseError):
        return None
