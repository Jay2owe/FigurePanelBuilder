import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageChops
import FigurePanelBuilder as fpb
from FigurePanelBuilder import actions, context


def call(tmp_path, name, **params):
    return actions.dispatch({"action": name, "params": {"source": ":demo:", **params}}, root=tmp_path)


def test_schema_and_defaults(tmp_path):
    assert not actions.discover()["missing"]
    assert actions.discover()["unregistered"] == ["launch"]
    assert actions.dispatch({"action":"demo"})["result"]["images"]["Control_S1"] == [2,128,160]
    direct = fpb.analyze(fpb.demo())
    out = call(tmp_path, "analyze")
    assert out["result"]["measurements"] == direct.measurements.to_dict("records")
    assert out["receipt"]["version"] == fpb.__version__
    assert out["receipt"]["overrides"] == {}
    assert actions.serialize([float("nan"), float("inf")]) == [None, None]
    json.dumps(out, allow_nan=False)
    meta = [dict(image=k, group="all", subject=k) for k in direct.images]
    out = call(tmp_path, "measurements", metadata=meta, selection="representative",
               percentiles=[1, 98], ranges={"Channel 1": [1, 500]})
    assert len(out["result"]["selected"]) == 1
    assert out["result"]["ranges"]["Channel 1"] == [1, 500]
    assert out["receipt"]["overrides"]["percentiles"]["value"] == [1,98]


def test_no_write_and_replay(tmp_path):
    req = {"action":"preview", "params":{"source":":demo:", "output":"a's.png",
           "row_labels":{"Control_S1":"A", "not-a-key":"B"}, "colors":None, "merge":False},
           "reasons":{"merge":"user wants separate channels"}}
    plan = actions.dispatch(req, root=tmp_path, script=True)
    assert not list(tmp_path.iterdir())
    ns = {}
    exec(compile(plan["equivalent_script"], "replay", "exec"), ns)
    preview = Path(ns["response"]["result"]["preview"])
    assert preview.parent == tmp_path
    expected = fpb.analyze(fpb.demo()).render(merge=False, row_labels=req["params"]["row_labels"])
    with Image.open(preview) as actual:
        assert actual.size == expected.size
        assert ImageChops.difference(actual, expected).getbbox() is None
    assert not actions.dispatch(req, root=tmp_path)["ok"]
    req["replace"] = True
    assert actions.dispatch(req, root=tmp_path)["receipt"]["destructive"]


def test_write_guard(tmp_path):
    assert call(tmp_path, "csv")["result"]["csv"].startswith("image,channel")
    csv = tmp_path/"table.csv"
    csv.write_text("old")
    assert not call(tmp_path,"csv",output="table.csv")["ok"]
    assert csv.read_text() == "old"
    assert not call(tmp_path,"preview",output="../escape.png")["ok"]
    assert not call(tmp_path,"quick_grid",output=".")["ok"]
    assert call(tmp_path,"quick_grid",output="all")["result"]["rows"] == 12
    req = {"action":"export","params":{"source":":demo:", "output":"all"}, "replace":True}
    assert not actions.dispatch(req, root=tmp_path)["ok"]


@pytest.mark.parametrize("request_data", [None, [], {}, {"action":[]}, {"action":"missing"},
    {"action":"demo","params":[]}, {"action":"analyze","params":{"source":None}},
    {"action":"demo","params":{"bad-key":None}}, {"action":"demo","params":{"seed":float("nan")}}])
def test_errors(request_data,tmp_path):
    out = actions.dispatch(request_data,root=tmp_path)
    assert not out["ok"] and out["error"]
    json.dumps(out,allow_nan=False)


def test_guide(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "practice" in context.read()
    assert context.search("Unsupported axes")["results"]
    assert context.search("zzzzzz")["results"] == []
    assert not context.read("missing",format="json")["ok"]
    assert not context.search(None)["ok"]
    exec(context.read("practice").split("```python")[1].split("```")[0],{})
    assert Path("practice/figure.png").is_file()
    request = json.loads(context.read("requests").split("```json")[1].split("```")[0])
    response = actions.dispatch(request)
    assert response["result"]["rows"] == 12 and len(response["result"]["selected"]) == 2
    assert Path(response["result"]["preview"]).is_file()
    pkg = Path(fpb.__file__).parent
    guide = json.loads((pkg/"FigurePanelBuilder_context.json").read_text(encoding="utf8"))
    assert guide["topics"] == [context.read(k,format="json") for k in context.topics()]
    assert (pkg/"README_AI.md").is_file()


@pytest.mark.parametrize("client", ["installed"] + [name for name in (".claude", ".codex")
    if (Path(__file__).resolve().parents[1]/name/"skills/figurepanelbuilder").is_dir()])
def test_local_runner(tmp_path,client):
    root = Path(__file__).resolve().parents[1]
    runner = root/client/"skills/figurepanelbuilder/scripts/figurepanelbuilder_runner.py"
    cmd = ["-m", "FigurePanelBuilder.agent_cli"] if client == "installed" else [str(runner)]
    env = dict(os.environ, PYTHONPATH=str(Path(fpb.__file__).parent.parent))
    def run(*args):
        p = subprocess.run([sys.executable,*cmd,*args,"--root",str(tmp_path)],
                           cwd=tmp_path, env=env, capture_output=True, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        out = json.loads(p.stdout)
        assert p.returncode == int(not out["ok"])
        return out
    assert run("discover")["missing"] == []
    assert run("inspect")["result"]["rows"] == 12
    assert run("describe","preview")["defaults"]["merge"]
    assert run("context","search","axes")["results"]
    assert not run("run","{")["ok"]
    request = json.dumps({"action":"csv","params":{"source":":demo:", "output":"new.csv"}})
    assert run("script",request)["ok"] and not list(tmp_path.iterdir())
    assert run("run",request)["ok"] and (tmp_path/"new.csv").exists()

def test_import_without_gui(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(Path(fpb.__file__).parent.parent))
    subprocess.run([sys.executable, "-c",
        "import sys; from FigurePanelBuilder import context, actions; "
        "assert context.read() and actions.discover()['ok']; "
        "assert not any(k.startswith(('PySide6','FigurePanelBuilder.desktop')) for k in sys.modules)"],
        cwd=tmp_path, env=env, check=True, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert not list(tmp_path.iterdir())
