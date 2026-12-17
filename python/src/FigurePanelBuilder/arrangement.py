"""Compute shared positions for the wizard, bitmap and vector exports."""
from collections import defaultdict
from math import ceil


def row_lines(labels, face, width, heights):
    """Fit whole words beside panels while retaining the complete label."""
    words = {name: label.split() for name,label in labels.items()}
    longest = max((ceil(face.getlength(word)) for parts in words.values()
                   for word in parts), default=0)
    target = max(longest, min(96,max(56,width//2)))
    maximum = max(target,min(260,max(96,width)))
    for limit in range(target,maximum+1,4):
        rows = {}
        for name,parts in words.items():
            lines = []
            for word in parts:
                if lines and face.getlength(lines[-1]+" "+word)<=limit:
                    lines[-1] += " "+word
                else:
                    lines.append(word)
            if len(lines)*(face.size+3)>heights[name]:
                break
            rows[name] = lines or [""]
        else:
            return rows
    # Very short panels may have space for only one line.
    return {name:[label] for name,label in labels.items()}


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
    fonts = {key: font(design[key],key!="subject")[0] for key in ("heading", "channel", "subject")}
    vertical = design.get("subject_rotation","Horizontal")!="Horizontal"
    rotated = design.get("channel_rotation","Horizontal")!="Horizontal"
    display_titles = [design.get("label_text",{}).get(title,title) for title in titles]
    header_height = (ceil(max(fonts["channel"].getlength(t) for t in display_titles))+4
                     if rotated else design["channel"])
    heading_height = sum(fonts["heading"].getmetrics())+4
    if not rotated:
        header_height = sum(fonts["channel"].getmetrics())
    labels = {}
    for name, caption in captions.items():
        record = records.loc[name]
        default = " ".join(str(record[k]) for k in ("subject","section") if str(record[k]))
        labels[name] = default if caption==name else caption
    def label_layout(labels):
        if vertical or not design["subjects"]:
            lines = {name:[text] for name,text in labels.items()}
        else:
            lines = row_lines(labels,fonts["subject"],width,heights)
        side = ceil(max((fonts["subject"].getlength(line) for values in lines.values()
                         for line in values), default=0)) if design["subjects"] else 0
        if side and vertical:
            side = max(map(len,lines.values()))*(design["subject"]+3)
        return lines,side+label_gap if side else 0

    layouts = {group: label_layout({n:labels[n] for n in names}) for group,names in groups.items()}
    inner_gap = min(gap, design["row_gap"])
    locations, labels = {}, []
    y = margin
    right = 0
    for row in sorted(rows):
        x = margin
        bottom = y
        for group in rows[row]:
            lines,side = layouts[group]
            block = side + len(titles) * (width + gap) - gap
            top = y
            if design["groups"]:
                title, align = design["headings"].get(group, (group, "Left"))
                space = block - ceil(fonts["heading"].getlength(title))
                if space < 0:
                    raise ValueError("Shorten the group title or widen the panels.")
                offset = {"Left": 0, "Middle": space//2, "Right": space}[align]
                labels.append((x+offset, top+heading_height//2, title, False, fonts["heading"], ("heading",group), "Horizontal"))
                top += heading_height
            if design["channels"]:
                for j, title in enumerate(display_titles):
                    if (design["channel"] if rotated else fonts["channel"].getlength(title)) > width-4:
                        raise ValueError("Shorten the channel name or widen the panels.")
                    labels.append((x+side+j*(width+gap)+width//2, top+header_height//2,
                                   title, True, fonts["channel"], ("channel",titles[j]),
                                   design.get("channel_rotation","Horizontal")))
                top += header_height + design["header_gap"]
            for name in groups[group]:
                height = heights[name]
                locations[name] = (x+side, top, x+block)
                if design["subjects"]:
                    face = fonts["subject"]
                    line_height = face.size + 3
                    if ((not vertical and line_height*len(lines[name]) > height) or
                            (vertical and any(face.getlength(line)>height-4 for line in lines[name]))):
                        raise ValueError("Reduce subject text size or increase panel width.")
                    for k, line in enumerate(lines[name]):
                        cy = top + (height + line_height*(2*k+1-len(lines[name])))//2
                        cx = x+side-label_gap-ceil(face.getlength(line))
                        if vertical:
                            cx = x+side-label_gap-line_height//2-k*line_height
                            cy = top+height//2
                        labels.append((cx,cy,line,vertical,face,("subject",name),
                                       design.get("subject_rotation","Horizontal")))
                top += height + inner_gap
            bottom = max(bottom, top-inner_gap)
            right = max(right, x+block)
            x += block + design["group_gap"]
        y = bottom + design["row_gap"]
    return right+margin, bottom+margin, locations, labels
