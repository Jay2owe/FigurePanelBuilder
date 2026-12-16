"""Compute shared positions for the wizard, bitmap and vector exports."""
from collections import defaultdict
from math import ceil


def arrange(result, titles, captions, heights, width, gap, design, font):
    records = result.measurements.drop_duplicates("image").set_index("image")
    groups = defaultdict(list)
    for name in result.selected:
        groups[str(records.loc[name, "group"])].append(name)
    rows = defaultdict(list)
    for index, group in enumerate(groups):
        rows[design["rows"].get(group, index)].append(group)
    margin = design["margin"]
    label_gap = design["label_gap"]
    fonts = {key: font(design[key])[0] for key in ("heading", "channel", "subject")}
    lines = {}
    for name, caption in captions.items():
        record = records.loc[name]
        lines[name] = ([str(record[k]) for k in ("subject", "section") if str(record[k])]
                       if caption == name else [caption])
    side = ceil(max((fonts["subject"].getlength(line) for values in lines.values()
                     for line in values), default=0)) + label_gap if design["subjects"] else 0
    block = side + len(titles) * (width + gap) - gap
    locations, labels = {}, []
    y = margin
    right = 0
    for row in sorted(rows):
        x = margin
        bottom = y
        for group in rows[row]:
            top = y
            if design["groups"]:
                title, align = design["headings"].get(group, (group, "Left"))
                space = block - ceil(fonts["heading"].getlength(title))
                if space < 0:
                    raise ValueError("Shorten the group title or widen the panels.")
                offset = {"Left": 0, "Middle": space//2, "Right": space}[align]
                labels.append((x+offset, top+design["heading"]//2, title, False, fonts["heading"]))
                top += design["heading"] + label_gap
            if design["channels"]:
                for j, title in enumerate(titles):
                    if fonts["channel"].getlength(title) > width-4:
                        raise ValueError("Shorten the channel name or widen the panels.")
                    labels.append((x+side+j*(width+gap)+width//2, top+design["channel"]//2,
                                   title, True, fonts["channel"]))
                top += design["channel"] + design["header_gap"]
            for name in groups[group]:
                height = heights[name]
                locations[name] = (x+side, top, x+block)
                if design["subjects"]:
                    face = fonts["subject"]
                    line_height = face.size + 3
                    if line_height*len(lines[name]) > height:
                        raise ValueError("Reduce subject text size or increase panel width.")
                    for k, line in enumerate(lines[name]):
                        cy = top + (height + line_height*(2*k+1-len(lines[name])))//2
                        labels.append((x+side-label_gap-ceil(face.getlength(line)),cy,line,False,face))
                top += height + design["row_gap"]
            bottom = max(bottom, top-design["row_gap"])
            right = max(right, x+block)
            x += block + design["group_gap"]
        y = bottom + design["group_gap"]
    return right+margin, bottom+margin, locations, labels
