"""Compute shared positions for the wizard, bitmap and vector exports."""
from collections import defaultdict
from math import ceil


def fit_label(text, face, width, shortened, key, *, overflow=False):
    """Fit a display copy, keeping the editable label and source key intact."""
    text = text.strip()
    if not overflow and face.getlength(text) <= width:
        return text
    shortened.add(key)
    suffix = "..."
    if face.getlength(suffix) > width:
        return ""
    # Bound the search for long imported names.
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if face.getlength(text[:mid].rstrip() + suffix) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + suffix


def row_lines(labels, face, width, heights, shortened):
    """Reserve the same wrapping column for every image in a group."""
    words = {name: label.split() for name,label in labels.items()}
    longest = max((ceil(face.getlength(word)) for parts in words.values()
                   for word in parts), default=0)
    widest = max(ceil(face.getlength(label)) for label in labels.values())
    target = min(widest, max(longest, min(96,max(56,width//2))))
    maximum = min(widest, max(target,min(260,max(96,width))))
    line_height = sum(face.getmetrics())
    for limit in [*range(target,maximum,4), maximum]:
        rows = {}
        for name,parts in words.items():
            lines = []
            for word in parts:
                if lines and face.getlength(lines[-1]+" "+word)<=limit:
                    lines[-1] += " "+word
                else:
                    lines.append(word)
            if len(lines)*line_height > max(line_height, heights[name]-2):
                if limit < maximum:
                    break
                count = max(1, heights[name]//line_height)
                if len(lines)>count:
                    lines = lines[:count]
                    lines[-1] = fit_label(lines[-1], face, limit, shortened,
                                          ("subject",name), overflow=True)
            rows[name] = lines or [""]
        else:
            return rows,limit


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
    shortened = set()
    header_height = sum(fonts["channel"].getmetrics())
    if design["channels"]:
        display_titles = [fit_label(t,fonts["channel"],width,shortened,("channel",key))
                          for t,key in zip(display_titles,titles)]
        if rotated:
            header_height = max(header_height, ceil(max(fonts["channel"].getlength(t)
                                                         for t in display_titles)))
    heading_height = sum(fonts["heading"].getmetrics())+4
    labels = {}
    for name, caption in captions.items():
        record = records.loc[name]
        default = " ".join(str(record[k]) for k in ("subject","section") if str(record[k]))
        labels[name] = default if caption==name else caption
    def label_layout(labels):
        if not design["subjects"]:
            return {},0
        face = fonts["subject"]
        if vertical:
            lines = {name:[fit_label(text,face,heights[name],shortened,("subject",name))]
                     for name,text in labels.items()}
            side = sum(face.getmetrics())
        else:
            lines,side = row_lines(labels,face,width,heights,shortened)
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
                title = fit_label(title,fonts["heading"],block,shortened,("heading",group))
                space = block - ceil(fonts["heading"].getlength(title))
                offset = {"Left": 0, "Middle": space//2, "Right": space}[align]
                labels.append((x+offset, top+heading_height//2, title, False, fonts["heading"], ("heading",group), "Horizontal"))
                top += heading_height
            if design["channels"]:
                for j, title in enumerate(display_titles):
                    if rotated and sum(fonts["channel"].getmetrics()) > width:
                        raise ValueError("Reduce column text size or increase panel width.")
                    labels.append((x+side+j*(width+gap)+width//2, top+header_height//2,
                                   title, True, fonts["channel"], ("channel",titles[j]),
                                   design.get("channel_rotation","Horizontal")))
                top += header_height + design["header_gap"]
            for name in groups[group]:
                height = heights[name]
                locations[name] = (x+side, top, x+block)
                if design["subjects"]:
                    face = fonts["subject"]
                    line_height = sum(face.getmetrics())
                    if not vertical and line_height*len(lines[name]) > height:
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
    return right+margin, bottom+margin, locations, labels, shortened
