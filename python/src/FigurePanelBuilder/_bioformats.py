"""Optional Bio-Formats reader, isolated from the editor's process and Qt runtime."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

import numpy as np


def read_series(path):
    with tempfile.TemporaryDirectory(prefix="FigurePanelBuilder-") as folder:
        proc = subprocess.run([sys.executable,str(Path(__file__).resolve()),str(path.resolve()),folder],
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                              capture_output=True)
        report = Path(folder)/"series.json"
        if proc.returncode or not report.exists():
            error = Path(folder)/"error.txt"
            detail = error.read_text(encoding="utf8") if error.exists() else "Check the Java installation."
            raise ValueError(f"{path.name} could not be opened with Bio-Formats. {detail}")
        records = json.loads(report.read_text(encoding="utf8"))
        for i,record in enumerate(records):
            planes = np.load(Path(folder)/f"{i}.npy",allow_pickle=False)
            yield i,len(records),planes,record


def classpath():
    jar = os.environ.get("BIOFORMATS_JAR")
    if jar and Path(jar).is_file():
        return [str(Path(jar).resolve())]
    home = os.environ.get("FIJI_HOME")
    locations = ([Path(home)] if home else []) + [
        Path.home()/"Fiji.app", Path("/Applications/Fiji.app"),Path("/opt/Fiji.app")]
    for root in locations:
        jars = root/"jars"
        if (jars/"bio-formats").is_dir():
            return [str(jars/"*"),str(jars/"bio-formats"/"*")]
    raise ValueError("Set FIJI_HOME to the Fiji.app directory or BIOFORMATS_JAR to bioformats_package.jar.")


def extract(path,folder):
    try:
        import jpype
    except ImportError:
        raise ValueError('Install the optional reader with python -m pip install "FigurePanelBuilder[bioformats]"') from None
    jpype.startJVM("-Djava.awt.headless=true","-Xmx768m","-XX:ActiveProcessorCount=2",classpath=classpath())
    java = jpype.JClass
    java("loci.common.DebugTools").setRootLevel("ERROR")
    reader = java("loci.formats.ImageReader")()
    metadata = java("loci.formats.MetadataTools").createOMEXMLMetadata()
    reader.setMetadataStore(metadata)
    reader.setFlattenedResolutions(False)
    units = java("ome.units.UNITS")
    fmt = java("loci.formats.FormatTools")
    records = []
    try:
        reader.setId(str(path))
        for i in range(reader.getSeriesCount()):
            reader.setSeries(i)
            if reader.isRGB() or reader.getPixelType() not in (fmt.UINT8,fmt.UINT16):
                raise ValueError("Choose original 8-bit or 16-bit channel images, not a merged RGB picture.")
            dtype = np.dtype("u1" if reader.getPixelType()==fmt.UINT8 else
                             "<u2" if reader.isLittleEndian() else ">u2")
            shape = (reader.getSizeZ(),reader.getSizeC(),reader.getSizeY(),reader.getSizeX())
            data = np.lib.format.open_memmap(folder/f"{i}.npy",mode="w+",dtype=dtype.newbyteorder("="),shape=shape)
            for z in range(shape[0]):
                for c in range(shape[1]):
                    plane = reader.openBytes(reader.getIndex(z,c,0))
                    data[z,c] = np.frombuffer(bytes(plane),dtype).reshape(shape[2:])
            del data
            x,y = metadata.getPixelsPhysicalSizeX(i),metadata.getPixelsPhysicalSizeY(i)
            pair = None
            if x is not None and y is not None:
                values = [v.value(units.MICROMETER) for v in (x,y)]
                if all(v is not None and np.isfinite(float(v)) and float(v)>0 for v in values):
                    pair = [float(v) for v in values]
            records.append(dict(pixel=pair,frames=reader.getSizeT()))
    finally:
        reader.close()
    (folder/"series.json").write_text(json.dumps(records),encoding="utf8")


if __name__=="__main__":
    output = Path(sys.argv[2])
    try:
        extract(Path(sys.argv[1]),output)
    except Exception as exc:
        (output/"error.txt").write_text(str(exc),encoding="utf8")
        raise SystemExit(1)
