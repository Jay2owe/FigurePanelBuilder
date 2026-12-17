"""Metadata shared by Fiji, the Python wizard and headless analysis."""
import csv
from pathlib import Path
from unicodedata import category

COLUMNS = ("File","Group","Subject","Section")


def name_lookup(names):
    """Index relative paths and unambiguous short names, preserving source spelling."""
    paths = {}
    short = {}
    for name in names:
        key = name.replace("\\","/")
        if key in paths:
            raise ValueError(f"Ambiguous image path: {key}")
        paths[key] = name
        base = key.rsplit("/",1)[-1]
        short[base] = None if base in short else name
    return {**{k:v for k,v in short.items() if v is not None},**paths}


def restore(value,version):
    """Remove only the protection added by the corresponding Fiji writer."""
    if not value.startswith("'"):
        return value
    if version=="3":
        return value[1:]
    if version=="2":
        for char in value.lstrip("'"):
            if char in "=+-@\t\r\n":
                return value[1:]
            if not char.isspace() and category(char) not in ("Cc","Cf"):
                break
    return value


def use_image(value):
    text = str(value).strip().lower()
    if text not in ("yes","no","1","0","true","false"):
        raise ValueError("Use yes or no in the Use column.")
    return text in ("yes","1","true")


def write_labels(path,rows,*,include_use=False):
    with Path(path).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow([*COLUMNS,"FPBMetadataVersion"]+(["Use"] if include_use else []))
        for name,group,subject,section,*use in rows:
            labels = ["'"+str(text) if text else "" for text in (name,group,subject,section)]
            writer.writerow([*labels,"3"]+([int(use[0])] if include_use else []))


def import_columns(frame):
    """Decode CSV or DataFrame labels without requiring a desktop installation."""
    columns = {key:str(key).strip().lower() for key in frame.columns}
    if "image" not in columns.values():
        columns = {k:("image" if v=="file" else v) for k,v in columns.items()}
    data = frame.rename(columns=columns)
    if data.columns.duplicated().any():
        raise ValueError("Use unique metadata column names.")
    if "fpbmetadataversion" in data:
        versions = data.fpbmetadataversion.astype(str)
        for key in ("image","group","subject","section"):
            if key in data:
                data[key] = [restore(value,version) if isinstance(value,str) else value
                             for value,version in zip(data[key],versions)]
    return data
