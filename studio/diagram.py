"""Original explanatory diagrams for the vertical cut, drawn from labels and positions.

A map moves labelled pieces around a plan. A timeline reveals moments in order. Each one is
marked as an illustration and never counts as footage. Keep studio/web/diagram.js in step.
"""
from math import hypot

KINDS = ("map", "timeline")
SHAPES = ("person", "object", "place")
LIMITS = dict(map=(1, 8, 16), timeline=(2, 6, 26))  # Fewest items, most items, longest label.
FIELDS = {"kind", "title", "span_ms", "start_ms", "end_ms", "items"}
ITEM = dict(map={"label", "accent", "at_ms", "done_ms", "shape", "x", "y", "to_x", "to_y"},
            timeline={"label", "accent", "at_ms"})
MIN_MS = 1000      # Shorter than this can't be read.
FOOTAGE_MS = 1000  # The real shot stays on screen for at least this long, or half of a shorter shot.
FADE_MS = 180
CLEAR = 72         # Pixels between the centre of a moving piece and its trail.
TAG = "ILLUSTRATION"

INK, NAVY, LINE = "10191E", "173340", "2F5865"
CREAM, GOLD, SEA = "FFF8EF", "FFCD38", "89BAC1"
TOP, SIZE = 270, 1080  # The same square panel that holds a full shot.


def _text(value, limit):
    return isinstance(value, str) and value.strip() and len(value) <= limit and value.isprintable()


def _whole(*values):
    return all(type(v) is int for v in values)


def _footage(start, end, shot_ms):
    """Milliseconds of the shot left visible, and the least a scene may show."""
    return min(start, shot_ms) + max(0, shot_ms - end), min(FOOTAGE_MS, shot_ms // 2)


def validate(d, duration_ms, shot_ms):
    if d is None:
        return
    if not isinstance(d, dict) or d.keys() != FIELDS or d["kind"] not in KINDS:
        raise ValueError("Choose a map or a timeline for the diagram.")
    if not _text(d["title"], 36):
        raise ValueError("Give the diagram a title of up to 36 characters.")
    start, end = d["start_ms"], d["end_ms"]
    if not _whole(start, end, d["span_ms"]) or d["span_ms"] != duration_ms or not 0 <= start < end <= duration_ms:
        raise ValueError("Keep the diagram inside its scene.")
    if end - start < MIN_MS:
        raise ValueError("Show the diagram for at least 1 second.")
    shown, least = _footage(start, end, shot_ms)
    if shown < least:
        raise ValueError(f"Leave at least {least/1000:g} s of the real shot visible around the diagram.")
    kind, items = d["kind"], d["items"]
    fewest, most, longest = LIMITS[kind]
    if not isinstance(items, list) or not fewest <= len(items) <= most:
        raise ValueError(f"Use {fewest} to {most} {'pieces' if kind == 'map' else 'moments'}.")
    last = start
    for n, item in enumerate(items, 1):
        name = f"{'Piece' if kind == 'map' else 'Moment'} {n}"
        if not isinstance(item, dict) or item.keys() != ITEM[kind] or type(item["accent"]) is not bool:
            raise ValueError(f"{name} is incomplete.")
        if not _text(item["label"], longest):
            raise ValueError(f"{name} needs a label of up to {longest} characters.")
        if not _whole(item["at_ms"]) or not start <= item["at_ms"] < end:
            raise ValueError(f"{name} must appear while the diagram is on screen.")
        if kind == "timeline":
            if item["at_ms"] < last:
                raise ValueError(f"{name} appears before the one above it.")
            last = item["at_ms"]
            continue
        if item["shape"] not in SHAPES:
            raise ValueError(f"{name} must be a person, object or place.")
        if not _whole(item["done_ms"]) or not item["at_ms"] < item["done_ms"] <= end:
            raise ValueError(f"{name} must arrive after it appears and before the diagram ends.")
        if not all(_whole(item[k]) and 0 <= item[k] <= 1000 for k in ("x", "y", "to_x", "to_y")):
            raise ValueError(f"{name} needs positions between 0% and 100%.")


def fit(d, duration_ms, shot_ms):
    """Stretch saved timings when a new line, trim or tone changes the scene's length.

    Returns None if the scene no longer has room. That keeps the editor open and shows the footage.
    """
    if d is None:
        return None
    span, a, b = d["span_ms"], d["start_ms"], d["end_ms"]
    start, end = (t * duration_ms // span for t in (a, b))
    shown, least = _footage(start, end, shot_ms)
    if shown < least:
        start = least
    if end - start < MIN_MS:
        return None
    def move(t):
        return start + (t - a) * (end - start) // (b - a)
    items = []
    for item in d["items"]:
        item = dict(item, at_ms=min(move(item["at_ms"]), end - 1))
        if "done_ms" in item:
            item["done_ms"] = min(end, max(move(item["done_ms"]), item["at_ms"] + 1))
        items.append(item)
    return dict(d, span_ms=duration_ms, start_ms=start, end_ms=end, items=items)


# --- Drawing. Every path starts at 0,0 and fills its box, so libass centres it on its position. ---

def _box(w, h, r=0):
    if not r:
        return f"m 0 0 l {w} 0 {w} {h} 0 {h}"
    k = round(r * .45)  # Bezier handles for a rounded corner.
    return (f"m {r} 0 l {w-r} 0 b {w-k} 0 {w} {k} {w} {r} l {w} {h-r} b {w} {h-k} {w-k} {h} {w-r} {h} "
            f"l {r} {h} b {k} {h} 0 {h-k} 0 {h-r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def _circle(r):
    d, k = 2*r, round(r*.448)
    return (f"m 0 {r} b 0 {k} {k} 0 {r} 0 b {d-k} 0 {d} {k} {d} {r} "
            f"b {d} {d-k} {d-k} {d} {r} {d} b {k} {d} 0 {d-k} 0 {r}")


PATHS = dict(
    person=("m 23 31 b 23 14 37 0 54 0 b 71 0 85 14 85 31 b 85 48 71 62 54 62 b 37 62 23 48 23 31 "
            "m 0 132 b 0 92 20 74 54 74 b 88 74 108 92 108 132"),
    object="m 48 0 l 96 48 l 48 96 l 0 48",
    place=_box(300, 200, 26))
HALF = dict(person=66, object=48, place=100)  # Half the height of each shape.


def place(shape, x, y):
    """Plan coordinates, 0 to 1000 each way, to canvas pixels. Shapes and labels stay in frame."""
    cx, cy = 90 + 900*x//1000, TOP + 110 + 800*y//1000
    return (min(900, max(180, cx)), cy) if shape == "place" else (cx, cy)


def _colour(rgb):
    return f"&H{rgb[4:6]}{rgb[2:4]}{rgb[:2]}&"


def _fitted(label, width, maximum, room):
    """Type size and half width for one line of text."""
    size = min(maximum, int(room / max(1, width(label))))
    return size, round(width(label) * size / 2)


POP = r"\fscx50\fscy50\t(0,150,\fscx112\fscy112)\t(150,250,\fscx100\fscy100)"
DOTS = " ".join(f"m {x} {y} l {x+4} {y} {x+4} {y+4} {x} {y+4}"
                for y in range(0, 961, 60) for x in range(0, 1021, 60))


class _Canvas:
    """Collects ASS events as layer, style, start, end and content on the episode clock."""

    def __init__(self, d, offset, duration_ms):
        self.first, self.last, self.offset = d["start_ms"], d["end_ms"], offset
        # A fade at the edge of the scene would flash the picture underneath.
        self.enter = FADE_MS if self.first else 0
        self.leave = FADE_MS if self.last < duration_ms else 0
        self.events = []

    def add(self, layer, style, start, tags, content, enter=None, end=None):
        end = self.last if end is None else end
        fade = rf"\fad({self.enter if enter is None else enter},{self.leave if end == self.last else 0})"
        self.events.append((layer, style, self.offset + start, self.offset + end, "{" + tags + fade + "}" + content))

    def shape(self, layer, start, where, rgb, path, tags="", align=5, **timing):
        self.add(layer, "Mark", start, rf"\an{align}{where}\bord0\shad0\1c{_colour(rgb)}{tags}\p1", path, **timing)

    def text(self, layer, start, where, rgb, size, content, tags="", align=5, **timing):
        self.add(layer, "Mark", start, rf"\an{align}{where}\b1\bord4\shad0\fs{size}\1c{_colour(rgb)}{tags}",
                 content, **timing)

    def pulse(self, start, x, y, radius=60, growth=210):
        """One ring spreads from a highlighted item as it lands."""
        end = min(start + 700, self.last)
        if end - start >= 200:
            self.shape(5, start, rf"\pos({x},{y})", GOLD, _circle(radius), enter=0, end=end,
                       tags=rf"\1a&HFF&\bord6\3c{_colour(GOLD)}\t(0,{end-start},\fscx{growth}\fscy{growth}\3a&HFF&)")


def events(d, start_ms, duration_ms, top_captions, literal, width):
    """The complete drawing. literal and width are the cut's own text escaping and measuring."""
    c = _Canvas(d, start_ms, duration_ms)
    c.shape(3, c.first, r"\pos(0,0)", INK, _box(1080, 1920), align=7)
    gap = 40 if top_captions else 0  # Keep the plan's edge clear of subtitles above it.
    c.shape(3, c.first, rf"\pos(0,{TOP+gap})", NAVY, _box(SIZE, SIZE-gap), align=7)
    c.shape(3, c.first, rf"\pos(28,{TOP+88})", LINE, DOTS, align=7)
    tag_y, title_y = (1424, 1502) if top_captions else (118, 196)
    # The new title waits until the plan has covered the old one.
    named = c.first + c.enter
    c.text(8, named, rf"\pos(540,{tag_y})", SEA, 40, TAG, r"\fsp7\bord0", enter=120 if c.enter else 0)
    size, _ = _fitted(d["title"], width, 64, 900)
    c.add(8, "Title", named, rf"\an5\pos(540,{title_y})\fs{size}", literal(d["title"]), enter=120 if c.enter else 0)
    (_timeline if d["kind"] == "timeline" else _map)(c, d["items"], literal, width)
    return c.events


def _map(c, items, literal, width):
    for item in items:
        shape, at, done = item["shape"], item["at_ms"], item["done_ms"]
        (ax, ay), (bx, by) = place(shape, item["x"], item["y"]), place(shape, item["to_x"], item["to_y"])
        moves = (ax, ay) != (bx, by)
        pop = min(250, (done - at) // 4)  # Appear, then set off.

        def path(x, y, u, v):
            return rf"\move({x},{y},{u},{v},{pop},{done-at})" if moves else rf"\pos({x},{y})"
        room = shape == "place"
        rgb = GOLD if item["accent"] else CREAM if shape == "person" else SEA
        if room:
            c.shape(4, at, path(ax, ay, bx, by), "1F4653", PATHS[shape], rf"\bord5\3c{_colour(rgb)}", enter=160)
        else:
            c.shape(6, at, path(ax, ay, bx, by), rgb, PATHS[shape], rf"\bord5\3c{_colour(INK)}" + POP, enter=90)
        size, half = _fitted(item["label"], width, 44 if room else 48, 260 if room else 340)
        drop = 40 - HALF[shape] if room else HALF[shape] + 38
        def inside(x):
            return min(1056 - half, max(24 + half, x))
        c.text(5 if room else 7, at, path(inside(ax), ay+drop, inside(bx), by+drop),
               GOLD if item["accent"] else CREAM, size, literal(item["label"]), enter=160)
        if moves:
            # Dots appear behind the piece and stop short of where it lands.
            distance = hypot(bx-ax, by-ay)
            count = int(distance // 38)
            for i in range(count):
                share = i / count
                clear = share + CLEAR/distance
                if clear > 1:
                    break
                c.shape(5, at + pop + round((done-at-pop)*clear), enter=0, rgb=rgb, path=_circle(5),
                        where=rf"\pos({round(ax+(bx-ax)*share)},{round(ay+(by-ay)*share)})")
        if item["accent"] and not room:
            c.pulse(done if moves else at + pop, bx, by)


def _timeline(c, items, literal, width):
    x, step = 190, SIZE // len(items)
    for i, item in enumerate(items):
        at, y, rgb = item["at_ms"], TOP + step//2 + step*i, GOLD if item["accent"] else CREAM
        if i:
            c.shape(4, at, rf"\pos({x},{y-step+44})", SEA, _box(8, step-88), r"\fscy0\t(0,260,\fscy100)",
                    align=8, enter=0)
        c.shape(6, at, rf"\pos({x},{y})", rgb, _circle(28 if item["accent"] else 20), POP, enter=90)
        size, _ = _fitted(item["label"], width, 62, 700)
        c.text(7, at, rf"\pos({x+80},{y})", rgb, size, literal(item["label"]), align=4, enter=200)
        if item["accent"]:
            c.pulse(at + 250, x, y, 36, 180)  # Stay clear of the label.
