"""Replay explicit desktop choices on the original pixels without importing Qt."""
from dataclasses import replace
import numpy as np

# Transform only the last two axes, keeping raw source planes and measurement IDs.
TRANSFORMS = {
    "normal": lambda a: a,
    "rotate-right": lambda a: np.rot90(a, -1, axes=(-2,-1)),
    "rotate-180": lambda a: a[..., ::-1, ::-1],
    "rotate-left": lambda a: np.rot90(a, 1, axes=(-2,-1)),
    "flip-horizontal": lambda a: a[..., :, ::-1],
    "flip-vertical": lambda a: a[..., ::-1, :],
    "transpose": lambda a: a.swapaxes(-2,-1),
    "anti-transpose": lambda a: a.swapaxes(-2,-1)[..., ::-1, ::-1],
}


def replay(state, *, images=None):
    """Return the measured panel result using the frozen picks in a desktop recipe.

    For an array collection, pass the original name-to-array mapping as images.
    For files and demo data the source is recorded in the recipe.
    """
    from .projects import load_project_file
    source = images if state["source_type"]=="arrays" else state["source"]
    _, base = load_project_file(state,source)
    channels = state["channels"]
    active = [i for i in state["channel_order"] if channels[i][4]]
    names = [n for n in base.images if state["metadata"][n][3]]
    selected = [n for n in state["order"] if n in state["manual"] and n in names]
    if not active or not selected:
        raise ValueError("Choose at least one image and one channel before replay.")
    limits = {channels[i][0].strip():tuple(map(float,channels[i][1:3])) for i in active}
    planes = {n:TRANSFORMS[state["orientations"].get(n,"normal")](base.images[n][active]) for n in names}
    original = base.measurements
    by_channel = {list(base.ranges)[i]:channels[i][0].strip() for i in active}
    data = original[original.image.isin(names) & original.channel.isin(by_channel)].copy()
    data["section"] = ""
    for n in names:
        group,subject,section = [v.strip() for v in state["metadata"][n][:3]]
        if state["grid_groups"]:
            group = subject = state["grid_groups"][n]
            section = ""
        data.loc[data.image==n,["group","subject","section"]] = [group,subject,section]
    data["channel"] = data.channel.map(by_channel)
    data["channel_index"] = data.channel.map({k:i+1 for i,k in enumerate(limits)})
    for i,key in enumerate(("low","high")):
        data[key] = data.channel.map({name:bounds[i] for name,bounds in limits.items()})
    data["_source_order"] = data.image.map({name:i for i,name in enumerate(names)})
    data = data.sort_values(["_source_order","channel_index"]).drop(columns="_source_order")
    data["selected"] = data.image.isin(selected)
    settings = dict(base.settings, **state["display_settings"], channels=list(limits),ranges=limits)
    if "guiding_values" in state:
        data["guiding_value"] = data.image.map(state["guiding_values"])
    return replace(base, images=planes, ranges=limits, measurements=data, selected=selected, settings=settings)


def python_code(state, result):
    """Create a standalone Python recipe that preserves the current decisions."""
    from pprint import pformat
    from .projects import digest
    state = dict(state)
    options = state.pop("options")
    state.pop("destination",None)
    state["manual"] = list(result.selected)
    state["display_settings"] = {k:result.settings[k] for k in
        ("quick_grid","unguided","rank_fields","embedded_measurement","orientations",
         "source_channels","guiding_statistic","selection")}
    if "guiding_value" in result.measurements:
        state["guiding_values"] = result.measurements.set_index("image").guiding_value.to_dict()
    if state["statistic"] and "file" in state["statistic"]:
        stat = state["statistic"]
        from pathlib import Path
        state["statistic"] = dict(stat,sha256=digest(Path(stat["file"])))
    arrays = state["source_type"]=="arrays"
    def literal(value):
        if isinstance(value,dict):
            return {literal(k):literal(v) for k,v in value.items()}
        if isinstance(value,(tuple,list)):
            return type(value)(literal(v) for v in value)
        if isinstance(value,np.generic):
            return value.item()
        return value
    import numpy as np
    state,options = literal(state),literal(options)
    return ("import FigurePanelBuilder as fpb\nfrom math import inf, nan\n\n"
            "# Recheck the original pixels and reproduce the reviewed picks.\n"
            "settings = "+pformat(state,sort_dicts=False)+"\n"
            "layout = "+pformat(options,sort_dicts=False)+"\n\n"
            + ("# images is the original mapping of image names to arrays.\n"
               "result = fpb.replay(settings, images=images)\n" if arrays else
               "result = fpb.replay(settings)\n")
            + "table = result.to_dataframe()\n"
              "figure = result.render(**layout)\n"
              "# result.export('new-figure', **layout)\n")
