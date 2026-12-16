import json
from pathlib import Path
from xml.etree import ElementTree
import numpy as np
import pandas as pd
from PIL import Image
import pytest
import tifffile
import FigurePanelBuilder as fpb


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16])
@pytest.mark.parametrize("limits", [(0, 100), (.1, 99.9), (5, 95)])
def test_large_integer_statistics_match_full_pixel_reference(dtype, limits):
    rng = np.random.default_rng(8)
    source = {name: rng.integers(0, np.iinfo(dtype).max, size=(2, 516, 521), dtype=dtype)
              for name in ["one", "two"]}
    for image in source.values():
        image[1] = 82
    result = fpb.analyze(source, percentiles=limits, brightest_percent=2.3)
    for row in result.measurements.itertuples():
        plane = source[row.image][int(row.channel[-1])-1]
        n = int(np.ceil(plane.size * 2.3 / 100))
        assert row.mean == plane.mean(dtype=float)
        assert row.brightest_mean == np.partition(plane.ravel(), -n)[-n:].mean(dtype=float)
    pooled = np.concatenate([a[0].ravel() for a in source.values()])
    assert result.ranges['Channel 1'] == tuple(np.percentile(pooled, limits, method='inverted_cdf'))
    assert result.ranges['Channel 2'] == (0., 82.)


def test_demo():
    fit = fpb.analyze(fpb.demo(), channels=["Blue","Red"], selection="representative")
    assert len(fit.selected) == 2
    assert fit.measurements.selected.sum() == 4
    assert fit.measurements.shape[0] == 12
    assert fit.to_csv().startswith("image,channel,mean")
    df = fit.to_dataframe()
    df["mean"] = 0
    assert (fit.measurements["mean"] > 0).all()


def test_shared_and_projection(tmp_path):
    stack = np.zeros((2,2,8,8), np.uint16)
    stack[1] = 100
    tifffile.imwrite(tmp_path / "a.ome.tif", stack, metadata={"axes":"ZCYX"})
    tifffile.imwrite(tmp_path / "b.ome.tif", stack*2, metadata={"axes":"ZCYX"})
    r = fpb.analyze(tmp_path, projection="mean")
    assert r.ranges["Channel 1"] == (50,100)
    assert r.measurements["mean"].tolist() == [50,50,100,100]
    for p in ("max","sum"):
        assert fpb.analyze(tmp_path,projection=p).measurements.brightest_mean.tolist() == [100,100,200,200]


def test_subject_balance_and_manual_choice():
    images = {str(i):np.full((4,4),v) for i,v in enumerate([0,0,0,0,0,4,9])}
    meta = pd.DataFrame(dict(image=list(images),group="A",subject=list("aaaaabc")))
    r = fpb.analyze(images,metadata=meta,selection="representative")
    assert r.selected == ["5"]
    assert fpb.analyze(images,metadata=meta,selection={"A":"6"}).selected == ["6"]
    with pytest.raises(ValueError):
        fpb.analyze(images,metadata=meta.iloc[:4])


def test_shared_display(tmp_path):
    a = np.full((10,10), 25)
    r = fpb.quick_grid({"low":a,"high":2*a},tmp_path/"out",ranges={"Channel 1":(0,100)})
    pixels = [np.array(Image.open(p))[0,0,0] for p in sorted((tmp_path/"out/panels").glob("*.tif"))]
    assert pixels == [64,128]
    assert r.measurements["mean"].tolist() == [25,50]


def test_export(tmp_path):
    path = tmp_path/"result"
    result = fpb.run_pipeline(fpb.demo(),path,channels=["Nuclei","Signal"],
        selection="representative",pixel_size_um=0.5,scale_bar_um=10)
    assert len(pd.read_csv(path/"manifest.csv")) == 6
    assert json.loads((path/"settings.json").read_text())["selected"] == result.selected
    assert len(pd.read_csv(path/"measurements.csv")) == 12
    assert len(list((path/"panels").glob("*.tif"))) == 6
    tree = ElementTree.parse(path/"figure.svg")
    assert len(tree.findall(".//{*}image")) == 6
    assert len([e for e in tree.findall(".//{*}rect") if e.get("width")=="40"]) == 6
    with Image.open(path/"figure.png") as im:
        assert im.width > im.height
    with pytest.raises(FileExistsError):
        result.export(path)


@pytest.mark.parametrize("kwargs",[
    {"projection":"median"}, {"axes":"TYX"}, {"ranges":{"Channel 1":(7,1)}},
    {"percentiles":(99,1)}, {"selection":{"Control":"Treated_S1"}}, {"channels":["A"]}])
def test_invalid(kwargs):
    with pytest.raises(ValueError):
        fpb.analyze(fpb.demo(),**kwargs)


def test_invalid_scale():
    with pytest.raises(ValueError, match="pixel_size_um"):
        fpb.analyze(fpb.demo()).render(scale_bar_um=10)


def test_fiji_fixture():
    root = Path(__file__).resolve().parents[2]/"src/test/resources/fixtures/basic"
    if not root.is_dir():
        pytest.skip("Only present in the source repository")
    r = fpb.analyze(root)
    assert len(r.images) == 24
    assert len(r.ranges) == 3


def test_public_import_spelling():
    assert fpb.__name__ == "FigurePanelBuilder"
    assert Path(fpb.__file__).parent.name == "FigurePanelBuilder"


def test_scale_units():
    from FigurePanelBuilder.layout import _font
    font, unicode_units = _font(15)
    if unicode_units:
        assert bytes(font.getmask("µ")) != bytes(font.getmask("\ufffd"))
