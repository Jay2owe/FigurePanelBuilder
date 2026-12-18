"""Interactive display only. Neither measurements nor exports use these samples."""
from functools import lru_cache
from math import ceil, sqrt

import numpy as np
from PIL import Image, ImageColor, ImageDraw

from .layout import _font, compose


def first_look(planes):
    """Provisional first frame while the shared limits are still unknown."""
    from .layout import PALETTE
    scale = max(1, ceil(max(planes.shape[1:])/512))
    result = None
    for j, plane in enumerate(planes):
        tile = plane[::scale, ::scale].astype(float)
        lo, hi = np.percentile(tile, [.1, 99.9])
        color = "white" if len(planes)==1 else PALETTE[j % len(PALETTE)]
        layer = np.clip((tile-lo)/(hi-lo if hi > lo else 1), 0, 1)[..., None] * ImageColor.getrgb(color)
        result = layer if result is None else result + layer
    return Image.fromarray(np.rint(result).clip(0,255).astype('uint8'))


class Browser:
    def __init__(self, images):
        self.images = images
        self.layout_key = None
        # Keep the cache local to this dataset and bound it even for large folders.
        # A closure over the data avoids a self-reference retaining large inputs.
        self.sample = lru_cache(maxsize=128)(
            lambda name, index, width: Browser._sample(images[name][index], width))
        # Bind only the sampler. A new browser owns each transformed dataset.
        sample = self.sample
        self.composite = lru_cache(maxsize=48)(
            lambda name, layers, width: Browser._compose(sample, name, layers, width))

    @staticmethod
    def _sample(plane, width):
        h, w = plane.shape
        if max(h, w) <= width:
            return plane
        # Box averaging avoids missing small features on a fixed sampling grid.
        ratio = width / max(h, w)
        size = max(1, round(w * ratio)), max(1, round(h * ratio))
        return np.asarray(Image.fromarray(plane.astype('float32', copy=False)).resize(
            size, Image.Resampling.BOX))

    def tile(self, result, options, name, indexes, width):
        bounds = list(result.ranges.values())
        layers = tuple((i, *bounds[i], options['colors'][i]) for i in indexes)
        if width <= 320:
            return self.composite(name, layers, width)
        return self._compose(self.sample, name, layers, width)

    @staticmethod
    def _compose(sample, name, layers, width):
        merged = None
        for index, low, high, color in layers:
            raw = sample(name, index, width)
            value = np.clip((raw.astype(float) - low) / (high - low), 0, 1)
            layer = value[..., None] * ImageColor.getrgb(color)
            if merged is None:
                merged = layer
            else:
                merged += layer
        return Image.fromarray(np.rint(merged).clip(0, 255).astype('uint8'))

    def render(self, result, options, page, focus, channel, group, *, draft=False):
        if page >= 3:
            args = dict(options)
            args['width'] = args.pop('panel_width')
            key = (list(result.selected), list(result.ranges.items()), args)
            if self.layout_key != key:
                areas = []
                boxes = []
                image = compose(result, **args, preview=self.sample, areas=areas, panel_boxes=boxes, scale=None)[0]
                scale = image.info["preview_scale"]
                # The editors and hit boxes use logical pixels, even at 200% zoom.
                logical = image if scale==1 else image.resize(
                    (image.width//scale,image.height//scale), Image.Resampling.LANCZOS)
                logical.info.pop("preview_scale",None)
                self.panels = boxes
                self.layout_pixels = image
                self.layout_image, self.layout_areas, self.layout_key = logical, areas, key
            areas = self.layout_areas
            image = self.layout_pixels.copy() if page == 3 else self.layout_image
            if page == 3:
                draw = ImageDraw.Draw(image)
                for name, box in areas:
                    if focus == name:
                        scale = image.info.get("preview_scale",1)
                        x,y,r,b = box
                        draw.rectangle((x*scale,y*scale,(r+1)*scale-1,(b+1)*scale-1),
                                       outline='#008b91', width=scale*max(2, args['width']//70))
            return image, areas if page == 3 else []

        names = list(result.images)
        labels = list(result.ranges)
        groups = result.measurements.set_index('image').group.to_dict()
        if page == 0:
            image = self.tile(result, options, focus, range(len(labels)), 320 if draft else 840)
            return image, []
        if page == 2 and group is not None:
            names = [n for n in names if groups[n] == group]
        columns = min(4, ceil(sqrt(len(names))))
        width = 330 if columns < 3 else 245
        height = round(width * .76)
        card = height + 38
        gap = 10
        sheet = Image.new('RGB', (columns*(width+gap)+gap,
                                   ceil(len(names)/columns)*(card+gap)+gap), '#e3e9ef')
        draw = ImageDraw.Draw(sheet)
        font = _font(15)[0]
        areas = []
        for i, name in enumerate(names):
            x, y = gap + i % columns * (width+gap), gap + i // columns * (card+gap)
            box = (x, y, x+width-1, y+card-1)
            areas.append((name, box))
            picked = page == 2 and name in result.selected
            draw.rectangle(box, fill='#106b70' if picked else 'white')
            tile = self.tile(result, options, name,
                             [channel] if page == 1 else range(len(labels)), 112 if draft else 320)
            scale = min((width-8)/tile.width, (height-4)/tile.height)
            tile = tile.resize((max(1,round(tile.width*scale)), max(1,round(tile.height*scale))),
                               Image.Resampling.BILINEAR)
            sheet.paste(tile, (x+(width-tile.width)//2, y+4+(height-tile.height)//2))
            title = name
            available = width - (92 if picked else 20)
            while len(title)>3 and font.getlength(title)>available:
                title = title[:-4]+'...'
            draw.text((x+9,y+height+18), title, font=font, anchor='lm',
                      fill='white' if picked else '#183047')
            if picked:
                draw.text((x+width-8,y+height+18), 'Selected', font=font, anchor='rm', fill='white')
            if name == focus:
                draw.rectangle(box, outline='#ef9b35', width=4)
        return sheet, areas
