"""Stage a scene from a short description, so a writer picks who and when and never pixels.

A writer says who stands where and which words bring them in. This turns that into the exact items
studio/animate.py draws. crowding() then looks for lettering that covers a face or leaves the frame.
"""
from math import ceil

from . import toon
from .vertical import _width


# Feet positions, in thousandths of the canvas.
SLOTS = dict(off_left=-260, far_left=125, left=235, mid_left=365, centre=500, mid_right=635, right=765, far_right=875,
             off_right=1260)
GROUND = dict(field=655, sea=662, dusk=655, mountains=655, room=662, burst=610, globe=640, map=600, road=540, rails=540)  # People wait on the far verge.
LANES = dict(far=588, near=660)
SIZES = dict(tiny=.6, small=.85, normal=1.3, big=1.7, huge=2.1)
# Height of each drawing at size 1, in pixels, so speech starts above the head.
TALL = dict(figure=375, emu=375, pig=165, ship=300, cannon=100, tent=262, flag=205, crop=85, grave=230, glass=95,
            truck=215, gun=150, camera=275, wheat=140, medal=175, bottle=215, fish=115, kettle=190, shield=262, smoke=170,
            lights=332, wrapped_lights=346, train=202, patrol_ship=246, carton=226, pants=184, peach=110, trawler=250, net=86, cutter=200, axe=200, gramophone=290, submarine=200)
WIDE = dict(figure=150, emu=230, truck=420, ship=390, gun=270, tent=250, grave=230, pig=250, fish=235, kettle=200, shield=165, smoke=90,
            lights=90, wrapped_lights=116, train=840, patrol_ship=400, carton=112, pants=200, peach=110, trawler=560, net=170, cutter=180, axe=200, gramophone=200, submarine=430)
LEFT = {"pig", "emu", "fish"}  # Drawn facing left. Everything else faces right.
ZOOM = dict(wide=470, region=900, close=1500)
CAST = {"who", "slot", "up", "size", "back", "mood", "pose", "facing", "at", "until", "enter", "goes", "talks", "says", "then",
        "crowd", "by", "geo", "ghost", "munch", "hat", "eaten", "flag", "cuts", "sound", "lane"}
SCENE = {"id", "line", "youtube", "tiktok", "uses", "basis", "note", "stamp", "set", "place", "from", "zoom", "colours", "map",
         "cast", "numbers", "labels", "pins", "paper", "bang", "extra"}
SETS = ("field", "sea", "dusk", "road", "rails", "mountains", "room", "burst", "globe", "map")


def _slot(value):
    if type(value) in (int, float) and -400 <= value <= 1400:
        return value
    if value not in SLOTS:
        raise ValueError(f"unknown slot {value}. Use {', '.join(SLOTS)}.")
    return SLOTS[value]


def _stage(scene):
    kind = scene.get("set", "field")
    if kind not in SETS:
        raise ValueError(f"unknown set {kind}. Use {', '.join(SETS)}.")
    if kind in ("sea", "dusk", "road", "rails"):
        return kind, {"kind": "field", kind: True}
    if kind == "burst":
        return kind, dict(kind="burst", colours=scene.get("colours", ["E9C46A", "F0D28A"]))
    if kind == "map":
        return kind, dict(kind="map", land=scene.get("map"))
    if kind == "globe":
        lon, lat = scene["place"]
        near = ZOOM[scene.get("zoom", "region")]
        a, b, far = [*scene.get("from", (lon-35, lat*.6)), min(near, 470)]
        return kind, {"kind": "globe", "from": [a, b, far], "to": [lon, lat, near], "move": [0, .75], "cy": 830}
    return kind, dict(kind=kind)


def _lane(name, kind):
    if kind not in ("road", "rails") or name not in LANES:
        raise ValueError(f"unknown lane {name}. Use near or far, on the road or rails set.")
    return LANES[name]


def _actor(actor, kind, ground):
    """One entry of the cast as a drawable item, and where its speech starts."""
    unknown = actor.keys() - CAST
    if unknown:
        raise ValueError(f"unknown cast setting {', '.join(sorted(unknown))}.")
    who = actor["who"]
    if who == "train":
        if kind != "rails":
            raise ValueError("a train needs the rails set, so its track stays still.")
        actor = dict({"lane": "near"}, **actor)
    drawing = who if who in TALL and who != "figure" else "figure"
    item = dict(kind=drawing)
    if drawing == "figure":
        item["look"] = who
    for key in ("mood", "pose", "at", "until", "by", "enter", "ghost", "munch", "hat", "eaten", "flag", "cuts", "then"):
        if key in actor:
            item[key] = actor[key]
    size = actor.get("size", .9 if "lane" in actor else "normal")
    size = SIZES[size] if size in SIZES else float(size)
    x, y = _slot(actor.get("slot", "centre")), _lane(actor["lane"], kind) if "lane" in actor else ground
    y -= actor.get("up", 0)
    if actor.get("back"):  # Further away, so smaller and higher.
        size, y = size*.7, y-95
    heading = _slot(actor["goes"]["to"])-x if "goes" in actor else 1 if x < 480 else -1 if x > 520 or drawing in LEFT else 1
    facing = actor.get("facing", "right" if heading >= 0 else "left")
    # Lettering on a ship's or truck's side would mirror, and those read fine either way.
    if drawing in ("figure", "pig", "emu", "gun", "truck", "fish", "cannon", "camera", "train", "patrol_ship", "trawler", "submarine") and (facing == "left") != (drawing in LEFT):
        item["flip"] = True
    if "crowd" in actor:
        n = actor["crowd"]
        if type(n) is not int or not 2 <= n <= 30:
            raise ValueError("a crowd draws 2 to 30 figures.")
        half = x != 500
        columns = min(n, 4 if half else 6, max(2, ceil((n*(1 if half else 2))**.5)))
        rows = ceil(n/columns)
        gap = min((400 if half else 860)/columns, 200)
        size = min(size, gap*1.08/WIDE.get(drawing, 170)*1.12)
        item["crowd"] = [rows, columns, round(gap), n]
        x = (270 if x < 500 else 730) if half else 500
        y -= (rows-1)*gap*.62*1.08/1.92
        item.setdefault("at", .03)
        item.setdefault("by", .6)
    item["size"] = round(size, 3)
    if "geo" in actor:
        item["geo"] = actor["geo"]
        x, y = 500, 830/1.92
    else:
        item.update(x=round(x), y=round(y))
    if "goes" in actor:
        goes = actor["goes"]
        x = _slot(goes["to"])
        y = _lane(goes["lane"], kind) if "lane" in goes else y
        item.update(to=[round(x), round(y)], **{k: goes[j] for k, j in (("go", "at"), ("by", "by")) if j in goes})
        item.setdefault("enter", "none")
    if "at" not in item:
        item.setdefault("enter", "none")
    talks = actor.get("talks", True if actor.get("says") and drawing == "figure" else None)
    if talks and drawing == "figure":
        item["talk"] = talks if talks is not True else (actor["says"][0][0] if actor.get("says") else True)
    sound = actor.get("sound", "thud" if "crowd" in actor else "pop" if "at" in actor and item.get("enter", "pop") == "pop" else None)
    if sound:
        item["sound"] = sound
    if drawing in ("emu", "pig"):  # Speech comes from the head, out in front of the feet.
        x += (84 if drawing == "emu" else 78)*size/1.08*(1 if item.get("flip") else -1)
    hat = 36 if item.get("hat") else 0
    return item, (x, y - (TALL[drawing]+hat)*size/1.92 - 6)


def stage(scene):
    """The stage and items for one scene of a script."""
    unknown = scene.keys() - SCENE
    if unknown:
        raise ValueError(f"unknown setting {', '.join(sorted(unknown))}.")
    kind, setting = _stage(scene)
    items, speech = [], []
    for actor in sorted(scene.get("cast", []), key=lambda a: (not a.get("back"), {"far": 1, "near": 2}.get(a.get("lane", "near" if a["who"] == "train" else None), 0))):
        item, head = _actor(actor, kind, GROUND[kind])
        items.append(item)
        said = actor.get("says", [])
        for n, (cue, text, *until) in enumerate(said):
            until = until or [s[0] for s in said[n+1:n+2]]  # One bubble at a time from each speaker.
            speech.append(dict(kind="bubble", x=round(head[0]), y=round(max(head[1], 215)), text=text, at=cue, size=.9,
                               **({"until": until[0]} if until else {}), **({"cuts": actor["cuts"]} if "cuts" in actor else {})))
    for text, x, y, *size in scene.get("labels", []):
        items.append(dict(kind="label", text=text, x=x, y=y, size=size[0] if size else .8, enter="none"))
    for pin in scene.get("pins", []):
        if kind != "globe" or not isinstance(pin, dict) or not {"text", "place"} <= pin.keys() <= {"text", "place", "ring", "at", "by", "until", "size", "cuts"}:
            raise ValueError("a pin needs text and a place, on the globe set. It can take ring, at, by, until, size and cuts.")
        items.append(dict(kind="pin", geo=pin["place"], size=pin.get("size", .8), enter="none", **{k: pin[k] for k in pin if k not in ("place", "size")}))
    numbers = scene.get("numbers", [])
    for i, number in enumerate(numbers):
        x = 500 if len(numbers) == 1 else (265, 735)[i % 2]
        items.append(dict(kind="counter", x=x, y=190+110*(i//2), text=number["label"], count=number["count"],
                          at=number["at"], **{k: number[k] for k in ("by", "from", "until", "cuts") if k in number},
                          colour=number.get("colour", ("31508F", "A32B25")[i % 2])))
    if "paper" in scene:
        items.append(dict(kind="paper", x=500, y=GROUND[kind]-10, size=1.15, text=scene["paper"], at=.08, enter="top"))
    if "bang" in scene:
        text, cue, *until = scene["bang"]
        items.append(dict(kind="bang", x=500, y=430, size=.8, text=text, at=cue, sound="boom",
                          **({"until": until[0]} if until else {})))
    return setting, items + speech + scene.get("extra", [])


# --- A look at the finished layout ----------------------------------------------------------

def _boxes(spec, kind, x, y, size):
    """Faces and lettering of one item, as left, top, right, bottom in pixels."""
    if kind == "bubble":
        lines = spec["text"].split("\n")
        each = toon._fit(lines, _width, 66, 620)
        w, h = (max(map(_width, lines))*each+90)*size, (len(lines)*(each+8)+56)*size
        left = min(max(x-w/2, 40), 1040-w)
        return "words", (left, y-h-62*size, left+w, y-62*size)
    if kind == "counter":
        return "words", (x-215*size, y-92*size, x+215*size, y+92*size)
    if kind == "bang":
        return "words", (x-220*size, y-130*size, x+220*size, y+130*size)
    if kind == "paper":
        return "words", (x-190*size, y-470*size, x+190*size, y)
    if kind == "pin":
        kind, y = "label", y-46*size
    if kind == "label":
        w = _width(spec["text"])*toon._fit([spec["text"]], _width, 54, 700)*size
        return "words", (x-w/2, y-30*size, x+w/2, y+30*size)
    if kind == "figure":
        return "face", (x-46*size, y-262*size, x+46*size, y-168*size)
    if kind == "emu":
        side = -1 if spec.get("flip") else 1
        cx = x - 84*size*side
        return "face", (cx-34*size, y-(410 if spec.get("hat") else 352)*size, cx+34*size, y-290*size)
    return None, None


def _name(spec):
    return f"“{' '.join(spec['text'].split())}”" if "text" in spec else spec.get("look", spec["kind"])


def crowding(scene, view=None):
    """Lettering that covers a face, other lettering or the date, or leaves the frame. Takes an animate.Scene."""
    found = {}
    for step in range(1, int(scene.length*4)):
        t, shown = step/4, []
        if scene.stamp:
            shown.append(("words", (540-260, 140, 540+260, 240), "the date"))
        for item in scene.items:
            s = item["spec"]
            if t < item["at"]+.5 or item["until"] is not None and t > item["until"] or "crowd" in s or s["kind"] == "track":
                continue
            if "geo" in s:
                x, y, seen = toon.project((*scene.view(t), scene.stage.get("cy", 800)), *s["geo"])
                if not seen:
                    continue
            else:
                a, b = s.get("to", (s["x"], s["y"])) if t >= item["by"] else (s["x"], s["y"])
                x, y = a*1.08, b*1.92
            sort, area = _boxes(s, s["kind"], x, y, s.get("size", 1))
            if sort:
                shown.append((sort, area, _name(s)))
        for i, (sort, a, name) in enumerate(shown):
            if sort == "words" and (a[0] < 20 or a[2] > 1060 or a[1] < 90 or a[3] > 1390) and name != "the date":
                found.setdefault((name,), f"{name} leaves the frame at {t:.1f} s.")
            for other, b, label in shown[i+1:]:
                wide, high = min(a[2], b[2])-max(a[0], b[0]), min(a[3], b[3])-max(a[1], b[1])
                if "words" in (sort, other) and wide > 12 and high > 12:
                    found.setdefault((name, label), f"{name} and {label} overlap at {t:.1f} s.")
    return list(found.values())
