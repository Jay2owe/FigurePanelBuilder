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

PALETTE = ("#57D9FF", "#FF659E", "#F6D557", "#8CEF8D", "#B0A8FF")


def format_length(value):
    """Match Fiji's plain decimal scale caption without rounding significant digits."""
    return np.format_float_positional(float(value), trim="-")


def _font(size,bold=False):
    names = (("DejaVuSans-Bold.ttf","arialbd.ttf","LiberationSans-Bold.ttf") if bold else
             ("DejaVuSans.ttf","Arial.ttf","LiberationSans-Regular.ttf"))
    for name in names:
        try:
            return ImageFont.truetype(name, size), True
        except OSError:
            continue
    return ImageFont.load_default(size=size), False


def color_planes(originals, ranges, rgb, merged):
    """Yield one full-resolution RGB plane at a time, including the additive merge."""
    total = None
    for raw, (lo, hi), color in zip(originals, ranges, rgb):
        normalized = raw.astype(float)
        normalized -= lo
        normalized /= (hi-lo)
        np.clip(normalized, 0, 1, out=normalized)
        layer = normalized[..., None] * color
        if merged:
            if total is None:
                total = layer.copy()
            else:
                total += layer
        np.rint(layer, out=layer)
        yield Image.fromarray(layer.astype("uint8"))
    if merged:
        np.rint(total, out=total)
        np.minimum(total, 255, out=total)
        yield Image.fromarray(total.astype("uint8"))


def overview_geometry(shape, cell, font_size):
    """Image bounds, label scale and inset in the square overview cell."""
    h,w = shape
    factor = cell / max(w,h)
    width = max(1,int(w*factor+.5))
    height = max(1,int(h*factor+.5))
    style = min(1.,max(.6,width/w))
    return width,height,style,int(max(8,font_size//2)*style+.5)


def overview_bar(source_width, pixel_size, length_um, width, inset):
    pixels = width * length_um / (pixel_size * source_width)
    if not math.isfinite(pixels) or pixels > width:
        return None
    length = int(pixels+.5)
    return length if 4 <= length <= width-2*inset else None


def bar_placement(width,height,style,inset,length,length_um,font_size,bar_size,corner,position):
    """Place the complete line and its caption inside the image, before rendering any channel."""
    thickness = max(1,int(bar_size*style+.5))
    if position is not None:
        fx,fy = position
        bx = max(0,min(width-length,int(width*fx+.5)))
        by = max(0,min(height-thickness,int(height*fy+.5)))
        below = by+thickness//2 < height//2
    else:
        bx = inset if corner.endswith("left") else width-inset-length
        below = corner.startswith("Top")
        by = inset if below else height-inset-thickness
    face = _font(int(max(8,int(font_size*.78+.5))*style+.5),True)[0]
    caption = f"{format_length(length_um)} um"
    span = math.ceil(face.getlength(caption))
    ascent,descent = face.getmetrics()
    line = ascent+descent
    tx = min(width-span,max(0,bx+int((length-span)/2)))
    top = by+thickness+max(1,int(3*style+.5)) if below else by-max(1,int(4*style+.5))-line
    if span>width or by<0 or by+thickness>height or top<0 or top+line>height:
        return None
    return bx,by,thickness,tx,top+line//2,caption,face


def preview_scale(width, height):
    # Bound the extra backing store for large Quick grids. Exports use their own scale.
    return 2 if width*height <= 4_000_000 else 1


def compose(result, colors, merge, pixel_size_um, scale_bar_um, width, gap, dpi, row_labels=None, *, design=None, preview=None, areas=None, panel_boxes=None,
            scale=1, panel_sink=None, include_svg=True, checkpoint=None):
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
    cell = width
    if design:
        # Java's overview reserves a square even for rotated or non-square images.
        # Keep the native aspect ratio for the image box and its annotations.
        heights = [cell] * len(names)
        from .arrangement import arrange
        w, h, positions, external, shortened = arrange(result, titles, captions, dict(zip(names, heights)),
                                             width, gap, design, _font)
    if preview is not None and scale is None:
        scale = preview_scale(w,h)
    if type(scale) is not int or not 1 <= scale <= 4:
        raise ValueError("Choose an export scale from 1 to 4.")
    if w*h*scale*scale > 150_000_000:
        raise ValueError("Reduce the panel width or select fewer images.")
    canvas = Image.new("RGB", (w*scale,h*scale), "white")
    if preview is not None:
        canvas.info["preview_scale"] = scale
    draw = ImageDraw.Draw(canvas)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w*scale/dpi}in" height="{h*scale/dpi}in" viewBox="0 0 {w} {h}">',
           '<rect width="100%" height="100%" fill="white"/>']

    def text(x, y, label, center=False, fill="#202834", face=font):
        anchor = "middle" if center else "start"
        bold = "bold" in face.getname()[1].lower()
        weight = 'font-weight="bold" ' if bold else ''
        raster_face = face if scale == 1 else _font(face.size*scale,bold)[0]
        draw.text((x*scale,y*scale), label, font=raster_face, anchor="mm" if center else "lm", fill=fill)
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" dominant-baseline="central" '
                   f'{weight}font-family="sans-serif" font-size="{face.size}" fill="{fill}">{escape(label)}</text>')

    controls = {"labels":[], "overlays":[]}
    if design:
        for left, middle, label, center, face, key, rotation in external:
            span = math.ceil(face.getlength(label))
            dx, dy = design.get("free_positions", {}).get("label:" + ":".join(key), (0,0))
            left, middle = left+round(dx), middle+round(dy)
            if rotation=="Horizontal":
                text(left, middle, label, center, face=face)
                bounds = (left-span/2 if center else left, middle-face.size/2, span, face.size)
            else:
                direction = -90 if rotation=="Rotate left" else 90
                bold = key[0]=="channel"
                weight = 'font-weight="bold" ' if bold else ''
                raster_face = _font(face.size*scale,bold)[0]
                tile = Image.new("RGBA", (math.ceil(raster_face.getlength(label))+6, (face.size+6)*scale))
                ImageDraw.Draw(tile).text((tile.width//2,tile.height//2),label,font=raster_face,
                                          fill="#202834",anchor="mm")
                tile = tile.rotate(-direction,expand=True)
                canvas.paste(tile,(left*scale-tile.width//2,middle*scale-tile.height//2),tile)
                svg.append(f'<text transform="translate({left} {middle}) rotate({direction})" '
                           f'text-anchor="middle" dominant-baseline="central" font-family="sans-serif" '
                           f'{weight}font-size="{face.size}" fill="#202834">{escape(label)}</text>')
                bounds = (left-face.size/2,middle-span/2,face.size,span)
            if (dx or dy) and (bounds[0] < 0 or bounds[1] < 0 or
                               bounds[0]+bounds[2] > w or bounds[1]+bounds[3] > h):
                raise ValueError("A moved label falls outside the figure. Undo or reset positions.")
            # The editor should move and resize a wrapped caption as one label.
            if key[0]=="subject" and controls["labels"] and controls["labels"][-1][0]==key:
                _,(x0,y0,w0,h0) = controls["labels"].pop()
                x1,y1,w1,h1 = bounds
                x,y = min(x0,x1),min(y0,y1)
                bounds = (x,y,max(x0+w0,x1+w1)-x,max(y0+h0,y1+h1)-y)
            controls["labels"].append((key,bounds))
        if preview is not None:
            canvas.info["controls"] = controls
            canvas.info["shortened_labels"] = sorted(shortened)
    for j, title in enumerate([] if design else titles):
        if font.getlength(title) > width - 4:
            raise ValueError("Shorten channel names or increase panel_width")
        text(row_width + j * (width + gap) + width//2, header//2, title, True)
    y = header
    panels = []
    omitted = {}
    partial = bool(design and design.get("allow_partial_bars"))
    for i, (name, height) in enumerate(zip(names, heights)):
        if design:
            row_width, y, right = positions[name]
            width,height,style,inset_px = overview_geometry(
                result.images[name].shape[-2:],cell,design["annotation_size"])
        else:
            right = w-2
            text(margin, y + height//2, captions[name])
        if checkpoint:
            checkpoint()
        originals = result.images[name]
        px = pixel_size_um[name] if isinstance(pixel_size_um, Mapping) else pixel_size_um
        if px is not None and (not math.isfinite(px) or px <= 0):
            raise ValueError("pixel_size_um must be positive")
        draw_bar = scale_bar_um is not None
        if draw_bar:
            if (px is None and not partial) or not math.isfinite(scale_bar_um) or scale_bar_um <= 0:
                raise ValueError("Scale bars require positive scale_bar_um and pixel_size_um")
            if design:
                length = None if px is None else overview_bar(originals.shape[2],px,scale_bar_um,width,inset_px)
                placement = None if length is None else bar_placement(
                    width,height,style,inset_px,length,scale_bar_um,design["annotation_size"],
                    design["thickness"],design["bar_corner"],design.get("free_positions",{}).get("bar"))
                if placement is None:
                    if not partial and length is not None:
                        raise ValueError(f"Scale label does not fit {name}. Reduce the label size or move the bar.")
                    if not partial:
                        raise ValueError(f"Scale bar does not fit {name}. Check Layout → Calibration.")
                    omitted[name] = ("Missing pixel size" if px is None else
                                     "Bar does not fit" if length is None else "Caption does not fit")
                    draw_bar = False
            else:
                length = round(width * scale_bar_um / (px * originals.shape[2]))
            if not design and (not 1 <= length <= width - 24 or height < 55):
                raise ValueError(f"Scale bar does not fit {name}")
        if areas is not None:
            areas.append((name, (max(0,row_width-1) if design else 1, y-1, min(w-1,right), min(h-1,y+(cell if design else height)))))
        if preview is not None:
            originals = [preview(name, k, min(cell*scale, 960)) for k in range(len(labels))]
        layers = color_planes(originals, result.ranges.values(), rgb, merged)
        row_top = y
        for j, (title, original) in enumerate(zip(titles, layers)):
            if checkpoint:
                checkpoint()
            panel = original.resize((width*scale,height*scale), Image.Resampling.LANCZOS)
            x = row_width + j*(cell+gap)
            if design:
                if (width,height)!=(cell,cell):
                    draw.rectangle((x*scale,row_top*scale,(x+cell)*scale-1,(row_top+cell)*scale-1),fill="black")
                    svg.append(f'<rect x="{x}" y="{row_top}" width="{cell}" height="{cell}" fill="black"/>')
                x += (cell-width)//2
                y = row_top + (cell-height)//2
            if panel_boxes is not None:
                panel_boxes.append((name,(x,y,x+width,y+height)))
            canvas.paste(panel,(x*scale,y*scale))
            if preview is None and include_svg:
                buf = BytesIO()
                panel.save(buf, format="PNG")
                payload = base64.b64encode(buf.getvalue()).decode("ascii")
                svg.append(f'<image x="{x}" y="{y}" width="{width}" height="{height}" xlink:href="data:image/png;base64,{payload}"/>')
            first = i==0 and j==0
            free = design.get("free_positions",{}) if design else {}
            if first:
                controls["panel"] = (x,y,x+width,y+height)
            if design and design["annotation"]:
                record = result.measurements.loc[result.measurements.image == name].iloc[0]
                note = design["annotation"]
                for token, value in dict(channel=title, output=title, image=name, group=record.group,
                                         subject=record.subject, section=record.section).items():
                    note = note.replace("{" + token + "}", str(value))
                note = " ".join(note.split())
                face = _font(int(design["annotation_size"]*style+.5),True)[0]
                corner = design["note_corner"]
                span = math.ceil(face.getlength(note))
                if span > width-12 or face.size > height-12:
                    raise ValueError("Shorten the annotation or reduce its font size.")
                left = x+inset_px if corner.endswith("left") else x+width-span-inset_px
                inset = face.size//2+inset_px
                if draw_bar and not ("bar" in free or "note" in free) and corner == design["bar_corner"]:
                    inset += 40
                if inset+face.size//2 > height:
                    raise ValueError("Use different corners for the annotation and scale bar.")
                center_y = y+(inset if corner.startswith("Top") else height-inset)
                if "note" in free:
                    fx,fy = free["note"]
                    left = x+min(width-span,int(width*fx+.5))
                    center_y = y+min(height-face.size,int(height*fy+.5))+face.size//2
                if first:
                    controls["note"] = (left-x,center_y-y-face.size//2,span,face.size)
                if preview is not None:
                    controls["overlays"].append(("note",(left,center_y-face.size//2,span,face.size),(x,y,width,height)))
                text(left,center_y,note,fill=design["ink"],face=face)
            if draw_bar and design:
                bx,by,thickness,tx,ty,caption,face = placement
                if first:
                    controls["bar"] = (bx,by,length,thickness)
                if preview is not None:
                    controls["overlays"].append(("bar",(x+bx,y+by,length,thickness),(x,y,width,height)))
                ink = design["ink"]
                draw.rectangle(((x+bx)*scale,(y+by)*scale,(x+bx+length)*scale-1,
                                (y+by+thickness)*scale-1),fill=ink)
                svg.append(f'<rect x="{x+bx}" y="{y+by}" width="{length}" height="{thickness}" fill="{ink}"/>')
                text(x+tx,y+ty,caption,fill=ink,face=face)
            elif draw_bar:
                face, unicode_units = _font(min(16,size))
                caption = f"{format_length(scale_bar_um)} " + ("µm" if unicode_units else "um")
                box = max(length, math.ceil(face.getlength(caption))) + 12
                if box > width - 8:
                    raise ValueError("Scale label does not fit")
                cx = x + width - 5 - box//2
                bottom = y+height
                if first:
                    controls["bar"] = (cx-x-box//2,bottom-y-41,box,36)
                thickness = 3
                for left, top, rw, rh, color in [
                    (cx-box//2, bottom-41, box, 36, "black"),
                    (cx-length//2, bottom-11-thickness, length, thickness, "white")]:
                    draw.rectangle((left*scale,top*scale,(left+rw)*scale-1,(top+rh)*scale-1), fill=color)
                    svg.append(f'<rect x="{left}" y="{top}" width="{rw}" height="{rh}" fill="{color}"/>')
                text(cx, bottom-27, caption, True, "white", face)
            record = dict(image=name, row_label=captions[name], channel=title, row=i+1, column=j+1,
                            file=f"panels/r{i+1:03}_c{j+1:02}.tif", pixel_size_um=px,
                            color=colors[j] if j < len(colors) else "additive")
            if partial and scale_bar_um is not None:
                record["scale_bar"] = omitted.get(name,"Drawn")
            if panel_sink:
                panel_sink(original,record)
            elif preview is None:
                panels.append((original,record))
        y += height + gap
    svg.append("</svg>")
    layout = dict(colors=list(colors), merge=merge, pixel_size_um=pixel_size_um,
                  scale_bar_um=scale_bar_um, panel_width=cell, gap=gap, dpi=dpi, row_labels=captions)
    if design:
        layout["design"] = design
    if omitted:
        canvas.info["omitted_bars"] = layout["omitted_bars"] = omitted
    return canvas, "\n".join(svg), panels, layout


def write(result, path, bundle):
    import pandas as pd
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
