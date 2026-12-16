"""Render a cohort with a single lookup table per channel."""
import base64
from io import BytesIO
from html import escape
import json
import math
import tempfile
from collections.abc import Mapping
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont
import numpy as np
import pandas as pd

PALETTE = ("#57D9FF", "#FF659E", "#F6D557", "#8CEF8D", "#B0A8FF")


def _font(size):
    for name in ("DejaVuSans.ttf", "Arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size), True
        except OSError:
            continue
    return ImageFont.load_default(size=size), False


def compose(result, colors, merge, pixel_size_um, scale_bar_um, width, gap, dpi, row_labels=None, *, design=None, preview=None, areas=None):
    for key, value, minimum in (("panel_width", width, 96), ("gap", gap, 0), ("dpi", dpi, 1)):
        if type(value) is not int or value < minimum:
            raise ValueError(f"{key} must be an integer >= {minimum}")
    labels = list(result.ranges)
    if colors is None:
        colors = ["white"] if len(labels) == 1 else [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
    if isinstance(colors, str) or len(colors) != len(labels):
        raise ValueError("Supply one color per channel")
    rgb = [ImageColor.getrgb(c) for c in colors]
    if any(len(c) != 3 for c in rgb):
        raise ValueError("Use RGB colors without transparency")
    merged = merge and len(labels) > 1
    titles = labels + (["Merge"] if merged else [])
    size = min(22, max(13, width // 15))
    font, _ = _font(size)
    margin = max(12, gap)
    header = size * 2 + margin
    names = result.selected
    row_labels = row_labels or {}
    captions = {n: row_labels.get(n, n) for n in names}
    row_width = math.ceil(max(font.getlength(n) for n in captions.values())) + 2 * margin
    heights = [max(1, round(width * a.shape[1] / a.shape[2])) for a in
               (result.images[n] for n in names)]
    w = row_width + (width + gap) * len(titles) - gap + margin
    h = header + sum(heights) + gap * (len(names)-1) + margin
    if design:
        from .arrangement import arrange
        w, h, positions, external = arrange(result, titles, captions, dict(zip(names, heights)),
                                             width, gap, design, _font)
    if w*h > 150_000_000:
        raise ValueError("Reduce the panel width or select fewer images.")
    canvas = Image.new("RGB", (w,h), "white")
    draw = ImageDraw.Draw(canvas)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w/dpi}in" height="{h/dpi}in" viewBox="0 0 {w} {h}">',
           '<rect width="100%" height="100%" fill="white"/>']

    def text(x, y, label, center=False, fill="#202834", face=font):
        anchor = "middle" if center else "start"
        draw.text((x,y), label, font=face, anchor="mm" if center else "lm", fill=fill)
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" dominant-baseline="central" '
                   f'font-family="sans-serif" font-size="{face.size}" fill="{fill}">{escape(label)}</text>')

    if design:
        for left, middle, label, center, face in external:
            text(left, middle, label, center, face=face)
    for j, title in enumerate([] if design else titles):
        if font.getlength(title) > width - 4:
            raise ValueError("Shorten channel names or increase panel_width")
        text(row_width + j * (width + gap) + width//2, header//2, title, True)
    y = header
    panels = []
    for i, (name, height) in enumerate(zip(names, heights)):
        if design:
            row_width, y, right = positions[name]
        else:
            right = w-2
            text(margin, y + height//2, captions[name])
        originals = result.images[name]
        px = pixel_size_um[name] if isinstance(pixel_size_um, Mapping) else pixel_size_um
        if px is not None and (not math.isfinite(px) or px <= 0):
            raise ValueError("pixel_size_um must be positive")
        if scale_bar_um is not None:
            if px is None or not math.isfinite(scale_bar_um) or scale_bar_um <= 0:
                raise ValueError("Scale bars require positive scale_bar_um and pixel_size_um")
            length = round(width * scale_bar_um / (px * originals.shape[2]))
            if not 1 <= length <= width - 24 or height < 55:
                raise ValueError(f"Scale bar does not fit {name}")
        if areas is not None:
            areas.append((name, (max(0,row_width-1) if design else 1, y-1, min(w-1,right), min(h-1,y+height))))
        if preview is not None:
            originals = [preview(name, k, min(width, 480)) for k in range(len(labels))]
        layers = []
        for raw, (lo, hi), color in zip(originals, result.ranges.values(), rgb):
            normalized = np.clip((raw.astype(float)-lo)/(hi-lo), 0, 1)
            layers.append(normalized[..., None] * color)
        if merged:
            layers.append(np.sum(layers, axis=0))
        for j, (title, layer) in enumerate(zip(titles, layers)):
            original = Image.fromarray(np.rint(layer).clip(0,255).astype("uint8"))
            panel = original.resize((width,height), Image.Resampling.LANCZOS)
            x = row_width + j*(width+gap)
            canvas.paste(panel,(x,y))
            if preview is None:
                buf = BytesIO()
                panel.save(buf, format="PNG")
                payload = base64.b64encode(buf.getvalue()).decode("ascii")
                svg.append(f'<image x="{x}" y="{y}" width="{width}" height="{height}" xlink:href="data:image/png;base64,{payload}"/>')
            if design and design["annotation"]:
                record = result.measurements.loc[result.measurements.image == name].iloc[0]
                note = design["annotation"]
                for token, value in dict(channel=title, image=name, group=record.group,
                                         subject=record.subject, section=record.section).items():
                    note = note.replace("{" + token + "}", str(value))
                face = _font(design["annotation_size"])[0]
                corner = design["note_corner"]
                span = math.ceil(face.getlength(note))
                if span > width-12 or face.size > height-12:
                    raise ValueError("Shorten the annotation or reduce its font size.")
                left = x+6 if corner.endswith("left") else x+width-span-6
                inset = face.size//2+6
                if scale_bar_um and corner == design["bar_corner"]:
                    inset += 40
                if inset+face.size//2 > height:
                    raise ValueError("Use different corners for the annotation and scale bar.")
                text(left, y+(inset if corner.startswith("Top") else height-inset),
                     note, fill=design["ink"], face=face)
            if scale_bar_um is not None:
                face, unicode_units = _font(min(16,size))
                caption = f"{scale_bar_um:g} " + ("µm" if unicode_units else "um")
                box = max(length, math.ceil(face.getlength(caption))) + 12
                if box > width - 8:
                    raise ValueError("Scale label does not fit")
                cx = x + width - 5 - box//2
                corner = design["bar_corner"] if design else "Bottom right"
                if corner.endswith("left"):
                    cx = x + 5 + box//2
                bottom = y+41 if corner.startswith("Top") else y+height
                thickness = design["thickness"] if design else 3
                for left, top, rw, rh, color in [
                    (cx-box//2, bottom-41, box, 36, "black"),
                    (cx-length//2, bottom-11-thickness, length, thickness, "white")]:
                    draw.rectangle((left,top,left+rw-1,top+rh-1), fill=color)
                    svg.append(f'<rect x="{left}" y="{top}" width="{rw}" height="{rh}" fill="{color}"/>')
                text(cx, bottom-27, caption, True, "white", face)
            panels.append((original,dict(image=name, row_label=captions[name], channel=title, row=i+1, column=j+1,
                            file=f"panels/r{i+1:03}_c{j+1:02}.tif", pixel_size_um=px,
                            color=colors[j] if j < len(colors) else "additive")))
        y += height + gap
    svg.append("</svg>")
    layout = dict(colors=list(colors), merge=merge, pixel_size_um=pixel_size_um,
                  scale_bar_um=scale_bar_um, panel_width=width, gap=gap, dpi=dpi, row_labels=captions)
    if design:
        layout["design"] = design
    return canvas, "\n".join(svg), panels, layout


def write(result, path, bundle):
    if path.exists():
        raise FileExistsError(f"Choose a new output directory: {path}")
    canvas, svg, panels, layout = bundle
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        root = Path(temp) / "figure"
        (root / "panels").mkdir(parents=True)
        dpi = layout["dpi"]
        canvas.save(root / "figure.png", dpi=(dpi,dpi))
        (root / "figure.svg").write_text(svg, encoding="utf8")
        result.to_csv(root / "measurements.csv")
        for image, row in panels:
            image.save(root / row["file"])
        pd.DataFrame([row for _, row in panels]).to_csv(root / "manifest.csv", index=False)
        config = {**result.settings, **layout, "selected":result.selected}
        (root / "settings.json").write_text(json.dumps(config, indent=2, allow_nan=False), encoding="utf8")
        root.rename(path)
    return path
