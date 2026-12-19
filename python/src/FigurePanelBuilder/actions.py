"""One headless operation per request, using the public pipeline and renderer."""
from dataclasses import dataclass
import inspect
import json
import math
import os
from pathlib import Path
import tempfile

import pandas as pd
import FigurePanelBuilder as fpb


@dataclass(frozen=True)
class ActionSpec:
    fn: object
    effect: str
    covers: tuple
    suffix: str = ""


ACTION_REGISTRY = {
    "replay": ActionSpec(fpb.replay, "read", ("replay",)),
    "demo": ActionSpec(fpb.demo, "read", ("demo",)),
    "analyze": ActionSpec(fpb.analyze, "read", ("analyze",)),
    "measurements": ActionSpec(fpb.PanelResult.to_dataframe, "read", ("PanelResult.to_dataframe",)),
    "csv": ActionSpec(fpb.PanelResult.to_csv, "optional write", ("PanelResult.to_csv",), ".csv"),
    "preview": ActionSpec(fpb.PanelResult.render, "write", ("PanelResult.render",), ".png"),
    "export": ActionSpec(fpb.run_pipeline, "write", ("run_pipeline", "PanelResult.export")),
    "quick_grid": ActionSpec(fpb.quick_grid, "write", ("quick_grid",)),
}


def serialize(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, pd.DataFrame):
        return serialize(value.to_dict("records"))
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [serialize(v) for v in value]
    if hasattr(value, "item"):
        return serialize(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def discover():
    live = {name for name in fpb.__all__ if inspect.isfunction(getattr(fpb, name, None))}
    live |= {"PanelResult." + k for k, v in inspect.getmembers(fpb.PanelResult, inspect.isfunction)
             if not k.startswith("_")}
    covered = {k for spec in ACTION_REGISTRY.values() for k in spec.covers}
    return dict(ok=True, version=fpb.__version__, actions=list(ACTION_REGISTRY),
                registered=sorted(live & covered), unregistered=sorted(live - covered),
                missing=sorted(covered - live), desktop_only=["launch"],
                context="python -m FigurePanelBuilder.agent_cli context overview")


def _schema(name):
    if name == 'replay':
        return {}
    spec = ACTION_REGISTRY[name]
    funcs = [spec.fn]
    if name == "quick_grid":
        funcs = [fpb.run_pipeline]
    elif spec.fn.__name__ in ("to_csv", "to_dataframe", "render"):
        funcs.insert(0, fpb.analyze)
    opts = {}
    for fn in funcs:
        for k, p in inspect.signature(fn).parameters.items():
            if k not in ("self", "path", "output", "source") and not (
                    name == "quick_grid" and k == "selection"):
                opts[k] = p.default
    return opts


def describe(name):
    if not isinstance(name, str) or name not in ACTION_REGISTRY:
        return dict(ok=False, error="Unknown action. Use discover.")
    spec = ACTION_REGISTRY[name]
    required = [] if name == "demo" else ["source"]
    if name == "replay":
        required.append("state")
    if spec.effect == "write":
        required.append("output")
    return serialize(dict(ok=True, action=name, required=required, defaults=_schema(name),
                          effect=spec.effect, covers=spec.covers, output=spec.suffix or
                          ("new folder" if spec.effect == "write" else None),
                          destructive="Only with replace=true for an existing file" if spec.suffix else False,
                          help=inspect.getdoc(spec.fn)))


def _path(root, raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Supply a nonempty path")
    path = root / raw
    if path.is_symlink():
        raise ValueError("Choose a direct path")
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path outside request root")
    return path


def _prepare(request, root):
    if not isinstance(request, dict) or request.keys() - {"action", "params", "reasons", "replace"}:
        raise ValueError("Expected action, params and optional reasons or replace")
    name = request.get("action")
    desc = describe(name)
    if not desc["ok"]:
        raise ValueError(desc["error"])
    spec = ACTION_REGISTRY[name]
    raw = request.get("params", {})
    if not isinstance(raw, dict) or not all(isinstance(k, str) for k in raw):
        raise ValueError("params must be an object")
    json.dumps(request, allow_nan=False)
    opts = _schema(name)
    allowed = set(opts) | set(desc["required"]) | ({"output"} if spec.suffix else set())
    if raw.keys() - allowed:
        raise ValueError("Unknown parameters: " + ", ".join(sorted(raw.keys() - allowed)))
    if set(desc["required"]) - raw.keys():
        raise ValueError("Required: " + ", ".join(desc["required"]))
    reasons = request.get("reasons", {})
    if not isinstance(reasons, dict) or reasons.keys() - raw.keys() or not all(
            isinstance(v, str) and v.strip() for v in reasons.values()):
        raise ValueError("Give reasons keyed by supplied parameters")
    params = raw.copy()
    source = params.pop("source", None)
    if name != "demo" and source != ":demo:":
        source = _path(root, source)
    if name == "replay":
        state = params["state"]
        if not isinstance(state,dict) or "fiji" in state or "display_settings" not in state:
            raise ValueError("Supply settings from View Python code.")
        kind = "demo" if source == ":demo:" else "files"
        if state.get("source_type") != kind:
            raise ValueError("Replay requires the original files or demo source.")
        if kind == "files" and _path(root,state.get("source")) != source:
            raise ValueError("Choose the source recorded in settings.")
        state = dict(state,source="" if kind=="demo" else str(source))
        stat = state.get("statistic")
        if isinstance(stat,dict) and "file" in stat:
            state["statistic"] = dict(stat,file=str(_path(root,stat["file"])))
        params["state"] = state
    output = _path(root, params.pop("output")) if "output" in params else None
    replace = request.get("replace", False)
    if type(replace) is not bool or replace and not (output and spec.suffix):
        raise ValueError("Replacement requires a CSV or PNG destination")
    if output:
        if output.suffix.lower() != spec.suffix and spec.suffix:
            raise ValueError("Use a " + spec.suffix + " file")
        if output.exists() and not (replace and output.is_file()):
            raise FileExistsError("Choose a new output. Replacing a file requires confirmation.")
        if replace and not output.is_file():
            raise ValueError("Confirm an existing file only")
    if "merge" in params and type(params["merge"]) is not bool:
        raise ValueError("merge must be a boolean")
    if params.get("metadata") is not None:
        m = params["metadata"]
        params["metadata"] = pd.DataFrame(m) if isinstance(m, list) else _path(root, m)
        if isinstance(params["metadata"], Path) and output == params["metadata"]:
            raise ValueError("Cannot replace input metadata")
    if output and output == source:
        raise ValueError("Cannot replace an input")
    if "percentiles" in params:
        params["percentiles"] = tuple(params["percentiles"])
    if params.get("ranges") is not None:
        params["ranges"] = {k: tuple(v) for k, v in params["ranges"].items()}
    receipt = dict(version=fpb.__version__, defaults=serialize(opts),
                   overrides={k: dict(value=raw[k], reason=reasons.get(k, "explicit request parameter"))
                              for k in raw.keys() & opts.keys() if raw[k] != serialize(opts[k])},
                   destructive=replace, root=str(root))
    return spec, source, output, params, receipt


def build_equivalent_script(request, root="."):
    payload = json.dumps(request, allow_nan=False, ensure_ascii=True)
    return ("import json\nfrom FigurePanelBuilder.actions import dispatch\n"
            f"response = dispatch(json.loads({payload!r}), root={str(Path(root).resolve())!r})\n"
            "print(json.dumps(response, allow_nan=False))\n")


def _save(path, content, replace):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        if isinstance(content, str):
            tmp.write_text(content, encoding="utf8", newline="")
        else:
            content.save(tmp, format="PNG")
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _execute(name, spec, source, output, params, receipt):
    if name == "demo":
        return dict(images={k: list(v.shape) for k, v in spec.fn(**params).items()})
    if source == ":demo:":
        source = fpb.demo()
    if name == "replay":
        result = spec.fn(params["state"])
    elif spec.fn in (fpb.run_pipeline, fpb.quick_grid):
        result = spec.fn(source, output, **params)
    else:
        analysis = {k: params.pop(k) for k in list(params) if k in _schema("analyze")}
        result = fpb.analyze(source, **analysis)
    data = dict(selected=result.selected, ranges=result.ranges, settings=result.settings,
                rows=len(result.measurements))
    if name in ("analyze","replay"):
        data["measurements"] = result.measurements
    elif name == "measurements":
        data["measurements"] = spec.fn(result)
    elif spec.suffix:
        value = spec.fn(result, **params)
        if output:
            _save(output, value, receipt["destructive"])
        else:
            data["csv"] = value
    if output:
        data["output"] = output
        if spec.suffix != ".csv":
            data["preview"] = output if spec.suffix else output / "figure.png"
    return data


def dispatch(request, *, root=".", script=False):
    """Validate without running when script=True. Only explicit outputs write files."""
    response = {}
    try:
        root = Path(root).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("root must be a directory")
        plan = _prepare(request, root)
        response.update(equivalent_script=build_equivalent_script(request, root), receipt=plan[-1])
        if not script:
            response["result"] = serialize(_execute(request["action"], *plan))
        return dict(ok=True, **response)
    except Exception as e:
        return dict(ok=False, error=str(e) or type(e).__name__, **response)
