"""Read Fiji FigurePanelBuilder properties and its versioned binary panel configuration."""
from base64 import urlsafe_b64decode
from io import BytesIO
from pathlib import Path
from struct import unpack,calcsize
from xml.etree import ElementTree

from .projects import digest
from .layout import format_length

PALETTE = dict(red="#ff0000",green="#00ff00",blue="#0000ff",magenta="#ff00ff",
               cyan="#00ffff",yellow="#ffff00",grey="#ffffff",white="#ffffff")
MODES = {"NONE":"None","CHANNEL_NAME":"Channel name","IMAGE_NAME":"Image name",
         "GROUP_SUBJECT":"Group + subject","CUSTOM":"Custom"}


def panel_settings(encoded):
    stream = BytesIO(urlsafe_b64decode(encoded+"="*(-len(encoded)%4)))

    def number(fmt="i"):
        return unpack(">"+fmt,stream.read(calcsize(">"+fmt)))[0]

    def string():
        length = number("H")
        data = stream.read(length)
        if len(data)!=length:
            raise ValueError("Truncated Fiji setting.")
        # Java DataOutputStream.writeUTF uses modified UTF-8 with UTF-16 surrogate pairs.
        text = data.replace(b"\xc0\x80",b"\x00").decode("utf8","surrogatepass")
        return text.encode("utf-16-le","surrogatepass").decode("utf-16-le")

    def items():
        n = number()
        if not 0<=n<=10000:
            raise ValueError("Invalid Fiji setting count.")
        return range(n)

    def strings():
        return [string() for _ in items()]

    version = number()
    if not 1<=version<=7:
        raise ValueError(f"Unsupported Fiji layout version {version}.")
    overview,annotated,individual = [number("?") for _ in range(3)]
    grouping,columns = string(),strings()
    width,bar,length,thickness = number(),number("?"),number("d"),number()
    corner = string().replace("_"," ").capitalize()
    rgb = number() & 0xffffff
    ink = {0:"black",0xffffff:"white",0xffff00:"yellow"}.get(rgb,f"#{rgb:06x}")
    mode,custom,size = MODES[string()],string(),number()
    note_corner = string().replace("_"," ").capitalize()
    margin,gap,group_gap,row_gap,heading,channel = [number() for _ in range(6)]
    design = dict(mode=mode if annotated else "None",custom=custom,annotation_size=size,ink=ink,
                  note_corner=note_corner,bar_corner=corner,thickness=thickness,margin=margin,
                  group_gap=group_gap,row_gap=row_gap,heading=heading,channel=channel,
                  label_text={},free_positions={})
    if version>=2:
        design["subject"] = number()
        for key in ("channel_rotation","subject_rotation"):
            design[key] = string().replace("_"," ").capitalize()
        design.update(header_gap=number(),label_gap=number())
    design.update(groups=number("?"),channels=number("?"),subjects=number("?") if version>=3 else True)
    dpi,scale = number(),number()
    for key in ("note","bar"):
        x,y = number("d"),number("d")
        if 0<=x<=1 and 0<=y<=1:
            design["free_positions"][key] = (x,y)
    rows = [strings() for _ in items()]
    labels = {string():string() for _ in items()} if version>=4 else {}
    design["snap"] = number("?") if version>=5 else True
    orientations = {string():string() for _ in items()} if version>=6 else {}
    align = {"LEFT":"Left","CENTER":"Middle","RIGHT":"Right"}[string()] if version>=7 else "Left"
    if stream.read(1):
        raise ValueError("Unexpected extra Fiji panel settings.")
    return dict(design=design,rows=rows,labels=labels,align=align,orientations=orientations,
                width=width,gap=gap,scale=scale,dpi=dpi,length=length,bar=bar,columns=columns)


def read_fiji(path):
    content = path.read_bytes()
    if b"<!ENTITY" in content.upper() or b"\x00" in content:
        raise ValueError("Unsupported XML declaration.")
    root = ElementTree.fromstring(content)
    properties = {e.attrib["key"]:e.text or "" for e in root.findall("entry")}
    if root.tag!="properties" or properties.get("schema")!="1":
        raise ValueError("Unsupported Fiji project.")
    folder = (path.parent/Path(properties["root"].replace("\\","/"))).resolve()
    return dict(source_type="files",source=str(folder),fiji=properties,
                recursive=properties["recursive"]=="true",axes="Auto",statistic=None,
                projection={"Maximum projection":"max","First slice":"first"}[properties["z"]])


def entries(props,kind):
    count = int(props[kind+"s"])
    if not 0<=count<=100000:
        raise ValueError("Invalid Fiji project size.")
    groups = [{} for _ in range(count)]
    for key,value in props.items():
        if key.startswith(kind+"."):
            _,index,field = key.split(".",2)
            groups[int(index)][field] = value
    return groups


def verify_sources(state,root):
    props = state["fiji"]
    checked = {}
    metadata = {}
    for entry in entries(props,"image"):
        file = (root/entry["path"].replace("\\","/")).resolve()
        name = file.relative_to(root.resolve()).as_posix()
        if file not in checked:
            checked[file] = digest(file)
        if checked[file]!=entry["sha256"]:
            raise ValueError(f"{file.name} differs from the image saved in Fiji.")
        if int(entry["series"])>=0:
            name += "#series="+str(1+int(entry["series"]))
        metadata[name] = [entry[k] for k in ("group","subject","section")]+[entry["included"]=="true"]
    if props.get("statisticCsv"):
        csv = (root/props["statisticCsv"].replace("\\","/")).resolve()
        state["statistic"] = dict(file=str(csv),column=props["statisticColumn"],sha256=props["statisticSha256"])
    state["metadata"] = metadata


def apply_fiji(state,result,root):
    props = state.pop("fiji")
    panel = panel_settings(props["panel"]) if props["panel"] else {}
    names = list(result.images)
    metadata = state["metadata"]
    if set(metadata)!=set(names):
        raise ValueError("Project images differ from this folder. Relink the original source folder.")
    quick = props["quickGrid"]=="true"
    grid = {}
    if quick:
        grid = {e["image"].replace("\\","/"):e["group"] for e in entries(props,"pick")}
        if set(grid)!={n for n in names if metadata[n][3]} or len(set(grid.values()))!=len(grid):
            raise ValueError("The saved Quick grid does not identify each included image.")
        metadata = {n:[grid[n],grid[n],"",True] if n in grid else row for n,row in metadata.items()}
    groups = list(dict.fromkeys(metadata[n][0] for n in names if metadata[n][3]))
    assignments = {group:i+1 for i,row in enumerate(panel.get("rows",[])) for group in row}
    ordered = [group for row in panel.get("rows",[]) for group in row]
    order = sorted(names,key=lambda n: ordered.index(metadata[n][0]) if metadata[n][0] in ordered else len(ordered))
    headings = {}
    captions = {}
    design = panel.get("design",{"bar_corner":"Bottom right","label_text":{}})
    labels = panel.get("labels",{})
    for group in groups:
        headings[group] = (labels.get("GROUP\x1f"+group,group),panel.get("align","Left"))
    for name in names:
        key = "|".join(v for v in [*metadata[name][:3],name] if v)
        captions[name] = labels.get("ROW\x1f"+key,name)
    for key,text in labels.items():
        if key.startswith("COLUMN\x1f"):
            design["label_text"][key.split("\x1f",1)[1]] = text
    calibration = {e["image"].replace("\\","/"):(float(e["width"]),float(e["height"]))
                   for e in entries(props,"calibration")}
    orientations = {e["image"].replace("\\","/"):e["value"] for e in entries(props,"orientation")}
    overrides = {e["group"]:e["image"].replace("\\","/") for e in entries(props,"pick")}
    if set(overrides.values())-set(names):
        raise ValueError("A saved Fiji selection does not match the loaded series.")
    channels = []
    channel_order = []
    defaults = list(PALETTE.values())
    for j,(lo,hi) in enumerate(result.ranges.values()):
        channels.append([f"C{j+1}",str(lo),str(hi),defaults[j%len(defaults)],True])
    for c in entries(props,"channel"):
        j = int(c["index"])
        channel_order.append(j)
        channels[j][0] = c["name"]
        channels[j][3:] = [PALETTE[c["colour"].lower()],c["include"]=="true"]
    for c in entries(props,"range"):
        j = int(c["index"])
        channels[j][:4] = [c["name"],c["min"],c["max"],PALETTE[c["colour"].lower()]]
    channel_order.extend(i for i in range(len(channels)) if i not in channel_order)
    formats = {name:props.get("export."+key,default)=="true" for name,key,default in [
        ("png","png","true"),("tiff","tiff","true"),("svg","svg","true"),("records","records","true"),
        ("panels","panels","true"),("all_png","allPng","false"),("all_tiff","allTiff","false")]}
    output = props.get("export.folder","")
    scale = int(props.get("export.scale",str(panel.get("scale",1))).rstrip("x"))
    length = panel.get("length",100.)
    sizes = {**result.settings["embedded_pixel_sizes_um"],**calibration}
    # An unselected section need not have calibration. For groups without a
    # saved pick the chooser will suggest a section when the project opens.
    required = [n for n in names if metadata[n][3] and
                overrides.get(metadata[n][0],n)==n]
    enabled = panel.get("bar",False) and bool(required) and all(n in sizes for n in required)
    columns = panel.get("columns",[])
    state.update(mode=0 if quick else 1,manual=[],overrides=overrides,orientations=orientations,order=order,
                 captions=captions,calibration=calibration,pixel="",length=format_length(length),formats=formats,
                 destination=str(root/output) if output else "",scale=scale-1,inspect=False,
                 assignments=assignments,headings=headings,group=groups[0] if groups else "",step=3 if quick else 0,
                 grid_groups=grid,grid_previous=dict(mode=1,width=220,length="50",assignments={},
                    overrides={},checked=[]) if quick else None,
                 channels=channels,channel_order=channel_order,
                 options=dict(merge=not columns or "Merge" in columns,panel_width=panel.get("width",260),
                              dpi=int(props.get("export.dpi",panel.get("dpi",300))),gap=panel.get("gap",4),
                              scale_bar_um=length if enabled else None,design=design))

def encode_panel(state,columns,groups):
    from base64 import urlsafe_b64encode
    from struct import pack
    from PIL import ImageColor
    out = BytesIO()

    def number(value,fmt="i"):
        out.write(pack(">"+fmt,value))

    def string(value):
        units = value.encode("utf-16-be")
        text = "".join(chr(int.from_bytes(units[i:i+2],"big")) for i in range(0,len(units),2))
        data = text.encode("utf8","surrogatepass").replace(b"\x00",b"\xc0\x80")
        number(len(data),"H")
        out.write(data)

    def strings(values):
        number(len(values))
        for v in values:
            string(v)

    def mapping(values):
        number(len(values))
        for k,v in values.items():
            string(k)
            string(v)

    options = state["options"]
    d = options["design"]
    if (options["panel_width"]>1200 or options["dpi"]<72 or not 8<=d["annotation_size"]<=96
            or not all(6<=d[k]<=96 for k in ("heading","channel","subject"))):
        raise ValueError("Sizes exceed Fiji limits. Save as a Python project to keep these settings.")
    number(7)
    out.write(bytes((1,1,0)))
    string("GROUP")
    strings(columns)
    number(options["panel_width"])
    number(options["scale_bar_um"] is not None,"?")
    number(float(state["length"] or 100),"d")
    number(d["thickness"])
    string(d["bar_corner"].upper().replace(" ","_"))
    out.write(bytes((255,*ImageColor.getrgb(d["ink"]))))
    string(next(k for k,v in MODES.items() if v==d["mode"]))
    string(d["custom"])
    number(d["annotation_size"])
    string(d["note_corner"].upper().replace(" ","_"))
    for v in (d["margin"],options["gap"],d["group_gap"],d["row_gap"],d["heading"],d["channel"],d["subject"]):
        number(v)
    for key in ("channel_rotation","subject_rotation"):
        string(d[key].upper().replace(" ","_"))
    number(d["header_gap"])
    number(d["label_gap"])
    out.write(bytes((d["groups"],d["channels"],d["subjects"])))
    number(options["dpi"])
    number(state["scale"]+1)
    for key in ("note","bar"):
        for v in d["free_positions"].get(key,(-1,-1)):
            number(v,"d")
    rows = {}
    for group in groups:
        rows.setdefault(state["assignments"][group],[]).append(group)
    number(len(rows))
    for row in sorted(rows):
        strings(rows[row])
    labels = {"COLUMN\x1f"+k:v for k,v in d["label_text"].items()}
    alignments = set()
    for group in groups:
        text,align = state["headings"].get(group,(group,"Left"))
        alignments.add(align)
        if text!=group:
            labels["GROUP\x1f"+group] = text
    if len(alignments)>1:
        raise ValueError("Fiji uses one alignment for every group. Save different alignments as a Python project.")
    for name,label in state["captions"].items():
        if label!=name:
            group = state["grid_groups"].get(name)
            row = [group,group,""] if group else state["metadata"][name][:3]
            key = "|".join(v for v in [*row,name] if v)
            labels["ROW\x1f"+key] = label
    mapping(labels)
    number(d["snap"],"?")
    mapping(state["orientations"])
    string({"Left":"LEFT","Middle":"CENTER","Right":"RIGHT"}[alignments.pop()])
    return urlsafe_b64encode(out.getvalue()).decode("ascii").rstrip("=")


def fiji_bytes(path,state):
    import os
    from uuid import uuid4
    if state["source_type"]!="files" or state["axes"]!="Auto":
        raise ValueError("Fiji projects require original image files with automatic axes. Save as a Python project.")
    grid = state["grid_groups"]
    if state["mode"]!=1 and not grid:
        raise ValueError("For Fiji interchange choose One per group or Quick grid. Save a Python project for other selections.")
    if state["projection"] not in ("max","first"):
        raise ValueError("Fiji supports maximum projection and first slice. Save as a Python project.")
    source = Path(state["source"])
    root = source if source.is_dir() else source.parent

    def relative(p,base):
        try:
            return Path(os.path.relpath(p,base)).as_posix()
        except ValueError:
            return str(p)

    z = "Maximum projection" if state["projection"]=="max" else "First slice"
    stat = state["statistic"]
    props = dict(schema=1,root=relative(root,path.parent),revision=str(uuid4()),recursive=state["recursive"],
                 z=z,savedZ=z,quickGrid=bool(grid),channelsDetected=len(state["channels"]),
                 statistic="brightest_1pct",statisticCsv=relative(stat["file"],root) if stat else "",
                 statisticColumn=stat["column"] if stat else "")
    if stat:
        props["statisticSha256"] = stat["sha256"]

    def add(key,rows):
        props[key+"s"] = len(rows)
        for i,row in enumerate(rows):
            for field,v in row.items():
                props[f"{key}.{i}.{field}"] = v

    images,picks,groups,calibrations = [],[],[],[]
    checked = {}
    for i,(name,(group,subject,section,included)) in enumerate(state["metadata"].items()):
        file,_,index = name.partition("#series=")
        if file not in checked:
            checked[file] = digest(root/file)
        images.append(dict(path=file,series=int(index)-1 if index else -1,
                           seriesCount=sum(n.startswith(file+"#series=") for n in state["metadata"]),
                           seriesName="Series "+index if index else "",group=group,subject=subject,
                           section=section,included=included,reason="",sha256=checked[file]))
        if name in state["manual"] and included:
            if grid:
                group = subject = grid[name]
                section = ""
            picks.append(dict(group=group,subject=subject,section=section,image=name,index=i))
        pair = state["calibration"].get(name)
        if not pair and state["pixel"].strip():
            pair = [float(state["pixel"])]*2
        if pair:
            calibrations.append(dict(image=name,width=pair[0],height=pair[1]))
    for name in state["order"]:
        if state["metadata"][name][3] and name in state["manual"]:
            groups.append(grid.get(name,state["metadata"][name][0]))
    add("image",images)
    add("pick",picks)
    add("calibration",calibrations)
    add("orientation",[dict(image=k,value=v) for k,v in state["orientations"].items()])
    channels,ranges,columns = [],[],[]
    for j in state["channel_order"]:
        name,lo,hi,color,enabled = state["channels"][j]
        palette = next((k for k,v in PALETTE.items() if v==color.lower()),None)
        if not palette:
            raise ValueError("Custom tints require a Python project. Choose a Fiji palette colour.")
        channels.append(dict(index=j,name=name,colour=palette,include=enabled))
        if enabled:
            low,high = float(lo),float(hi)
            if not (low.is_integer() and high.is_integer() and 0<=low<high<=65535):
                raise ValueError("Fiji limits must be whole numbers between 0 and 65535.")
            ranges.append(dict(index=j,name=name,colour=palette,min=int(low),max=int(high)))
            columns.append(name)
    if state["options"]["merge"] and len(columns)>1:
        columns.append("Merge")
    add("channel",channels)
    add("range",ranges)
    props["panel"] = encode_panel(state,columns,groups)
    for k,v in state["formats"].items():
        props["export."+{"all_png":"allPng","all_tiff":"allTiff"}.get(k,k)] = v
    props["export.folder"] = relative(state["destination"],root) if state["destination"] else ""
    props["export.dpi"] = state["options"]["dpi"]
    props["export.scale"] = f"{state['scale']+1}x"
    tree = ElementTree.Element("properties")
    for k,v in props.items():
        entry = ElementTree.SubElement(tree,"entry",key=k)
        entry.text = str(v).lower() if type(v)==bool else str(v)
    ElementTree.indent(tree)
    return (b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<!DOCTYPE properties SYSTEM "http://java.sun.com/dtd/properties.dtd">\n'
            + ElementTree.tostring(tree,encoding="utf8",xml_declaration=False))
