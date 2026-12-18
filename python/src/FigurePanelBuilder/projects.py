"""Portable, non-executable wizard settings linked to original images."""
from collections.abc import Mapping
from pathlib import Path
import hashlib
import json
import os
from tempfile import NamedTemporaryFile

from . import _analyze, demo


def fingerprints(result):
    return {r.image:[r.pixel_sha256,r.shape,r.dtype,r.axes] for r in
            result.measurements.drop_duplicates("image").itertuples()}


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            sha.update(block)
    return sha.hexdigest()


def read_project(path):
    if path.stat().st_size > 16*1024*1024:
        raise ValueError("This project exceeds the 16 MiB metadata limit.")
    if path.name.lower().endswith(".fpb.xml"):
        from .fiji_project import read_fiji
        return read_fiji(path)
    state = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(state,dict) or state.get("schema")!="FigurePanelBuilder/1":
        raise ValueError("Choose a FigurePanelBuilder Python project.")
    return state


def save_project_file(path,state):
    if path.exists() or path.is_symlink():
        raise FileExistsError("Choose a new project name. Existing projects are protected.")
    if state["statistic"] and "values" in state["statistic"] and path.name.lower().endswith(".fpb.xml"):
        raise ValueError("Save an embedded PyFLASH measurement as a Python figure project.")
    if state["statistic"] and "file" in state["statistic"]:
        state["statistic"]["sha256"] = digest(Path(state["statistic"]["file"]))
    if path.name.lower().endswith(".fpb.xml"):
        if any(name.startswith("label:") for name in state["options"].get("free_positions",{})):
            raise ValueError("Save a Python project (.fpb.json) to keep individual label positions.")
        from .fiji_project import fiji_bytes
        data = fiji_bytes(path,state)
    else:
        data = json.dumps(state,indent=2,allow_nan=False).encode("utf8")
    if len(data)>16*1024*1024:
        raise ValueError("Project settings exceed the 16 MiB metadata limit.")
    with NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            if os.name=="nt":
                tmp.rename(path)
            else:
                os.link(tmp,path)
        finally:
            stream.close()
            tmp.unlink(missing_ok=True)
    return path


class StatisticSourceError(ValueError):
    """The saved numeric table needs to be located or restored."""


def load_project_file(state,source):
    if state["source_type"]=="demo":
        source = None
    elif state["source_type"]=="arrays":
        if not isinstance(source,Mapping):
            raise ValueError("Open the original array collection before loading this project.")
    else:
        source = Path(source)
    if "fiji" in state:
        from .fiji_project import verify_sources
        verify_sources(state,source)
    stat = state["statistic"]
    if stat and "file" in stat:
        try:
            actual = digest(Path(stat["file"]))
        except OSError as exc:
            raise StatisticSourceError("Cannot read the saved guiding statistic CSV.") from exc
        if actual!=stat["sha256"]:
            raise StatisticSourceError("The guiding statistic CSV has changed. Restore the original file.")
    result = _analyze(demo() if source is None else source,recursive=state["recursive"],desktop=True,source_names=state["metadata"],
                      percentiles=(0,100),projection=state["projection"],axes=None if state["axes"]=="Auto" else state["axes"],
                      channels=["Nuclei","Signal"] if source is None else None)
    if "fiji" in state:
        from .fiji_project import apply_fiji
        apply_fiji(state,result,source)
        state["embedded"] = result.settings.get("embedded_pixel_sizes_um",{})
        state["fingerprints"] = fingerprints(result)
    if state.get("embedded",{})!=result.settings.get("embedded_pixel_sizes_um",{}):
        raise ValueError("Source pixel calibration changed. Restore the original metadata.")
    if fingerprints(result)!=state["fingerprints"]:
        raise ValueError("Source images changed. Restore the original pixels, file names and axes.")
    n = len(result.ranges)
    if sorted(state["channel_order"])!=list(range(n)) or len(state["channels"])!=n:
        raise ValueError("The project channel order is invalid.")
    if sorted(state["order"])!=sorted(result.images) or set(state["metadata"])!=set(result.images):
        raise ValueError("The project source list is invalid.")
    return source,result
