"""Original cartoon drawing for fully animated episodes: a globe, maps, mini figures and props.

Every frame is redrawn from scratch and libass fills the shapes. Shapes that don't change between
frames are merged into one event. Local coordinates put an item's feet at 0,0 with y pointing down.
"""
from bisect import bisect_left
from functools import lru_cache
from math import cos, hypot, pi, radians, sin

W, H = 1080, 1920
INK, CREAM, WHITE, GOLD = "1B2430", "FFF6E4", "FFFFFF", "FFCD38"
SEA, DEEP, LAND, COAST = "3C8DAD", "2A6F8E", "F0DDA8", "8A6F43"
RED, BLUE, NAVY, PINK, SKIN = "CF3B33", "3D63B8", "22335C", "F4A3AC", "F6CFAE"
GREEN, LEAF, SKY, WOOD = "93BF6A", "4E8A46", "BFE5EA", "9A6A42"
FONT = "Arial Rounded MT Bold"


# --- Geometry -------------------------------------------------------------------------------

def oval(cx, cy, rx, ry=None):
    ry = rx if ry is None else ry
    k, j = rx*.5523, ry*.5523
    return (f"m {cx-rx} {cy} b {cx-rx} {cy-j} {cx-k} {cy-ry} {cx} {cy-ry} b {cx+k} {cy-ry} {cx+rx} {cy-j} {cx+rx} {cy} "
            f"b {cx+rx} {cy+j} {cx+k} {cy+ry} {cx} {cy+ry} b {cx-k} {cy+ry} {cx-rx} {cy+j} {cx-rx} {cy}")


def box(x, y, w, h, r=0):
    if not r:
        return f"m {x} {y} l {x+w} {y} {x+w} {y+h} {x} {y+h}"
    k, a, b = r*.45, x+w, y+h
    return (f"m {x+r} {y} l {a-r} {y} b {a-k} {y} {a} {y+k} {a} {y+r} l {a} {b-r} b {a} {b-k} {a-k} {b} {a-r} {b} "
            f"l {x+r} {b} b {x+k} {b} {x} {b-k} {x} {b-r} l {x} {y+r} b {x} {y+k} {x+k} {y} {x+r} {y}")


def poly(points):
    (x, y), *rest = points
    return f"m {x} {y} l " + " ".join(f"{a} {b}" for a, b in rest)


def bar(x, y, u, v, w):
    """A straight line of width w, as a filled shape."""
    d = hypot(u-x, v-y) or 1
    a, b = (v-y)/d*w/2, (u-x)/d*w/2
    return poly([(x+a, y-b), (u+a, v-b), (u-a, v+b), (x-a, y+b)])


@lru_cache(4096)
def _tokens(path):
    out, pair = [], []
    for word in path.split():
        if word in "mlb":
            out.append(word)
        else:
            pair.append(float(word))
            if len(pair) == 2:
                out.append(tuple(pair))
                pair = []
    return out


def smooth(points):
    """A closed curve through hand-placed points, so a map outline looks drawn."""
    n = len(points)
    out = f"m {points[0][0]} {points[0][1]} "
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = (points[(i+j) % n] for j in (-1, 0, 1, 2))
        out += f"b {bx+(cx-ax)/6} {by+(cy-ay)/6} {cx-(dx-bx)/6} {cy-(dy-by)/6} {cx} {cy} "
    return out


def place(x, y, size=1, turn=0, squash=1, flip=False):
    """Matrix for an item standing at x,y. A squash keeps its volume, like a rubber toy."""
    c, s = cos(radians(turn)), sin(radians(turn))
    a, d = size*(-1 if flip else 1)*(2-squash), size*squash
    return a*c, a*s, -d*s, d*c, x, y


def within(m, x, y, turn=0, size=1):
    """A part, such as an arm, that turns about a point on its owner."""
    a, b, c, d, e, f = m
    p, q = cos(radians(turn))*size, sin(radians(turn))*size
    return a*p+c*q, b*p+d*q, -a*q+c*p, -b*q+d*p, a*x+c*y+e, b*x+d*y+f


def ease(p):
    p = min(1, max(0, p))
    return p*p*(3-2*p)


def pop(p):
    """Grow from nothing, overshoot a little and settle."""
    if p <= 0:
        return 0
    if p >= 1:
        return 1
    q = p-1
    return 1 + 2.7*q**3 + 1.7*q**2


# --- Drawing surface ------------------------------------------------------------------------

def _bgr(rgb):
    return f"&H{rgb[4:]}{rgb[2:4]}{rgb[:2]}&"


class Pen:
    """Collects one frame, back to front."""

    def __init__(self):
        self.items = []

    def __call__(self, m, path, fill, line=INK, width=5, alpha=0):
        a, b, c, d, e, f = m
        text = " ".join(t if t.__class__ is str else f"{a*t[0]+c*t[1]+e:.1f} {b*t[0]+d*t[1]+f:.1f}"
                        for t in _tokens(path))
        edge = rf"\bord{width*hypot(a, b):.1f}\3c{_bgr(line)}" if line and width else r"\bord0"
        fade = rf"\alpha&H{alpha:02X}&" if alpha else ""
        self.items.append(rf"{{\an7\pos(0,0)\shad0{edge}\1c{_bgr(fill)}{fade}\p1}}{text}")

    def text(self, x, y, size, rgb, literal, turn=0, line=None, width=0):
        edge = rf"\bord{width}\3c{_bgr(line)}" if line else r"\bord0"
        if size >= 2:
            self.items.append(rf"{{\an5\pos({x:.1f},{y:.1f})\fn{FONT}\b0\shad0\fs{size:.1f}\frz{-turn:.1f}{edge}"
                              rf"\1c{_bgr(rgb)}}}{literal}")


FLAT = (1, 0, 0, 1, 0, 0)


# --- Mini figures ---------------------------------------------------------------------------

BODY = "m -62 -34 b -72 -112 -54 -168 0 -168 b 54 -168 72 -112 62 -34 b 30 -22 -30 -22 -62 -34"
COSTUMES = dict(  # coat, trousers, hat
    usa=(BLUE, "E9E4D8", "stripes"), uk=(RED, "EDE6D4", "topper"),
    settler=("B9793F", "46536B", "straw"), soldier=("31508F", "8FA6C9", "kepi"),
    marine=(RED, "2B3448", "shako"), admiral=(NAVY, "F2EFE6", "bicorne"),
    general=(NAVY, "8FA6C9", "plume"), emperor=("33405E", "2B3448", "spike"),
    judge=("3A3A44", "2B2B33", "wig"), minister=("3A3F4C", "2B2F39", "homburg"),
    officer=("9C8653", "7F6D45", "cap"), digger=("9C8653", "7F6D45", "slouch"),
    politician=("6B4A35", "46301F", "bowler"), senator=("2F5D50", "26443C", "hair"), doctor=("F4F6F8", "46536B", "hair"),
    king=("7A2A55", "E9E4D8", "crown"), sailor=("F2EFE6", "26396B", "sailor"))
MOODS = ("calm", "angry", "shock", "happy")
POSES = dict(down=(12, -12), up=(150, -150), point=(12, -95), hips=(38, -38), hold=(70, -70))


def _jack(p, m, x, y, w, h):
    p(m, box(x, y, w, h), "2B3F86", INK, 4)
    for a, b in (((x, y), (x+w, y+h)), ((x, y+h), (x+w, y))):
        p(m, bar(*a, *b, h*.16), WHITE, None)
    p(m, box(x+w*.39, y, w*.22, h), WHITE, None)
    p(m, box(x, y+h*.34, w, h*.32), WHITE, None)
    p(m, box(x+w*.44, y, w*.12, h), RED, None)
    p(m, box(x, y+h*.42, w, h*.16), RED, None)


# Flags made of simple shapes. A nation's figure wears its flag, so any country can join a story.
FLAGS = dict(  # layout, colours
    france=("columns", "2B3F86", WHITE, RED), italy=("columns", "3E8E57", WHITE, RED),
    belgium=("columns", INK, GOLD, RED), ireland=("columns", "3E8E57", WHITE, "E87E2B"),
    germany=("rows", INK, RED, GOLD), netherlands=("rows", RED, WHITE, "2B3F86"),
    russia=("rows", WHITE, "2B3F86", RED), austria=("rows", RED, WHITE, RED), spain=("rows", RED, GOLD, RED),
    denmark=("cross", RED, WHITE, WHITE), sweden=("cross", "2B6CA8", GOLD, GOLD), finland=("cross", WHITE, "2B3F86", "2B3F86"),
    norway=("cross", RED, WHITE, "2B3F86"), iceland=("cross", "2B4F9E", WHITE, RED),
    japan=("disc", WHITE, RED, RED), canada=("leaf", RED, WHITE, RED), australia=("stars", "2B3F86", WHITE, WHITE))


def banner(p, m, name, x, y, w, h):
    if name == "uk":
        return _jack(p, m, x, y, w, h)
    if name == "usa":
        return _stripes(p, m, x, y, w, h)
    layout, a, b, c = FLAGS[name]
    p(m, box(x, y, w, h), a, INK, 4)
    if layout == "columns":
        p(m, box(x+w/3, y, w/3, h), b, None)
        p(m, box(x+w*2/3, y, w/3, h), c, None)
    elif layout == "rows":
        p(m, box(x, y+h/3, w, h/3), b, None)
        p(m, box(x, y+h*2/3, w, h/3), c, None)
    elif layout == "cross":
        for colour, k in ((b, .2), (c, .1)):
            p(m, box(x+w*.36-h*k/2, y, h*k, h), colour, None)
            p(m, box(x, y+h*.5-h*k/2, w, h*k), colour, None)
    elif layout == "disc":
        p(m, oval(x+w/2, y+h/2, h*.3), b, None)
    elif layout == "leaf":
        p(m, box(x+w*.25, y, w*.5, h), b, None)
        half = ((0, -.38), (.07, -.24), (.14, -.27), (.12, -.08), (.22, -.18), (.24, -.1), (.35, -.12), (.3, .02),
                (.36, .06), (.17, .2), (.19, .27), (.02, .24), (.02, .4))
        leaf = [*half, *((-u, v) for u, v in reversed(half[1:]))]
        p(m, poly([(x+w/2+u*h, y+h/2+v*h) for u, v in leaf]), c, None)
    else:
        _jack(p, m, x, y, w*.48, h*.5)
        for u, v, r in ((.24, .76, .1), (.74, .2, .05), (.62, .45, .05), (.86, .4, .05), (.74, .8, .06)):
            star = [(sin(pi*i/7)*r*(1 if i % 2 else .45), -cos(pi*i/7)*r*(1 if i % 2 else .45)) for i in range(14)]
            p(m, poly([(x+w*u+a*h, y+h*v+b*h) for a, b in star]), WHITE, None)


def _stripes(p, m, x, y, w, h):
    p(m, box(x, y, w, h), WHITE, INK, 4)
    for i in range(0, 7, 2):
        p(m, box(x, y+h*i/7, w, h/7), RED, None)
    p(m, box(x, y, w*.45, h*4/7), "2B3F86", None)
    for i in range(6):
        p(m, oval(x+w*(.08+.14*(i % 3)), y+h*(.16+.24*(i//3)), h*.035), WHITE, None)


def _hat(p, m, hat):
    if hat == "straw":
        p(m, "m -50 -258 b -48 -322 48 -322 50 -258", "EBC565")
        p(m, box(-50, -274, 100, 16), "A5482F", None)
        p(m, oval(0, -256, 98, 15), "EBC565")
    elif hat == "kepi":
        p(m, "m -56 -248 l -50 -296 b -20 -310 28 -310 44 -292 l 56 -248", "26396B")
        p(m, "m -56 -250 b -20 -242 20 -242 56 -250 l 56 -262 b 20 -254 -20 -254 -56 -262", GOLD, None)
        p(m, "m 0 -246 b 34 -256 84 -248 90 -232 b 60 -240 30 -240 0 -238", INK, INK, 3)
    elif hat == "shako":
        p(m, "m -54 -248 l -46 -336 b -20 -344 20 -344 46 -336 l 54 -248", "2A2D36")
        p(m, oval(0, -294, 17, 21), GOLD, INK, 3)
        p(m, oval(0, -350, 11, 15), WHITE, INK, 3)
        p(m, "m -46 -246 b -20 -230 20 -230 46 -246", INK, INK, 3)
    elif hat in ("bicorne", "plume"):
        if hat == "plume":
            for i, x in enumerate((-46, -20, 8, 36)):
                p(m, oval(x, -346-6*(i % 2), 20, 30), WHITE, INK, 4)
        p(m, "m -118 -254 b -66 -268 -58 -344 0 -344 b 58 -344 66 -268 118 -254 b 62 -230 -62 -230 -118 -254", "1F2740")
        p(m, "m -108 -254 b -60 -240 60 -240 108 -254 b 60 -232 -60 -232 -108 -254", GOLD, None)
        p(m, oval(26, -296, 14), GOLD, INK, 3)
    elif hat == "stripes":
        p(m, box(-46, -372, 92, 116, 5), WHITE)
        for x in (-46, -10, 27):
            p(m, box(x, -370, 19, 84), RED, None)
        p(m, box(-47, -290, 94, 32), "2B3F86", None)
        for x in (-26, 0, 26):
            p(m, oval(x, -274, 6), WHITE, None)
        p(m, oval(0, -256, 78, 13), WHITE)
    elif hat == "topper":
        p(m, box(-46, -334, 92, 78, 6), "2A2D36")
        p(m, box(-46, -278, 92, 18), RED, None)
        p(m, oval(0, -256, 78, 13), "2A2D36")
    elif hat == "homburg":
        p(m, "m -48 -262 b -52 -330 -22 -336 0 -322 b 22 -336 52 -330 48 -262", "2A2D36")
        p(m, box(-48, -282, 96, 17), "6A6F7D", None)
        p(m, "m -82 -262 b -60 -244 60 -244 82 -262 b 60 -258 -60 -258 -82 -262", "2A2D36")
    elif hat == "bowler":
        p(m, "m -52 -262 b -54 -340 54 -340 52 -262", "4A3324")
        p(m, box(-52, -280, 104, 16), "2B1F17", None)
        p(m, oval(0, -260, 80, 12), "4A3324")
    elif hat == "hair":
        p(m, "m -62 -222 b -72 -300 60 -306 63 -222 b 44 -262 4 -262 -30 -256 b -46 -252 -56 -240 -62 -222", "8A5A33")
    elif hat == "cap":
        p(m, "m -56 -252 l -68 -296 b -30 -322 30 -322 68 -296 l 56 -252", "9C8653")
        p(m, box(-56, -270, 112, 20), "6B4526", None)
        p(m, oval(0, -286, 12), GOLD, INK, 3)
        p(m, "m -44 -250 b -20 -228 20 -228 44 -250", INK, INK, 3)
    elif hat == "slouch":
        p(m, "m -46 -262 b -48 -334 48 -334 46 -262", "B49A63")
        p(m, box(-46, -278, 92, 16), "6B4526", None)
        p(m, "m -92 -254 b -40 -270 30 -270 48 -262 l 62 -322 b 84 -300 76 -262 58 -248 b 10 -240 -50 -238 -92 -254", "B49A63")
    elif hat == "crown":
        p(m, "m -50 -250 l -60 -330 -28 -296 0 -342 28 -296 60 -330 50 -250", GOLD)
        for x, c in ((-26, RED), (0, "3D63B8"), (26, RED)):
            p(m, oval(x, -268, 8), c, INK, 3)
    elif hat == "sailor":
        p(m, "m -58 -262 b -70 -312 70 -312 58 -262", "F2EFE6")
        p(m, box(-58, -272, 116, 22, 6), "26396B")
    elif hat in FLAGS:  # A knitted hat in the flag's main colour.
        a, b = FLAGS[hat][1:3]
        p(m, oval(0, -330, 19), b)
        p(m, "m -58 -256 b -62 -334 62 -334 58 -256", a)
        p(m, box(-64, -270, 128, 26, 10), b)
    elif hat == "spike":
        p(m, "m -7 -312 l 0 -376 7 -312", GOLD, INK, 4)
        p(m, "m -60 -246 b -62 -330 62 -330 60 -246", "2A2D36")
        p(m, "m -24 -284 l 0 -302 24 -284 12 -262 -12 -262", GOLD, INK, 3)
        p(m, "m -62 -248 b -30 -234 30 -234 62 -248 l 56 -236 b 30 -224 -30 -224 -56 -236", GOLD, INK, 3)
    else:
        for x, y in ((-56, -196), (-62, -226), (-50, -256), (-22, -274), (12, -276), (42, -262), (60, -232), (58, -200)):
            p(m, oval(x, y, 22), "ECE9E0", INK, 4)


def figure(p, m, t, look="settler", mood="calm", pose="down", talk=False, seed=0, still=False):
    """A peg-doll character. Eyes blink, and the mouth moves while talk is set."""
    coat, legs, hat = COSTUMES.get(look) or ("E9E4D8", "46536B", look)
    p(m, oval(0, 2, 82, 13), INK, None, 0, 0x90)
    for x in (-40, 8):
        p(m, box(x, -44, 32, 44, 8), legs)
    left, right = POSES[pose]
    wave = 0 if still else 7*sin(t*7+seed)*(pose in ("up", "point"))
    for x, turn in ((-54, left+wave), (54, right+wave)):
        arm = within(m, x, -140, turn)
        p(arm, box(-15, -8, 30, 74, 15), coat)
        p(arm, oval(0, 70, 15), SKIN, INK, 4)
    p(m, BODY, coat)
    if look in ("soldier", "marine"):
        p(m, bar(-44, -142, 40, -52, 13), WHITE, None)
        p(m, bar(44, -142, -40, -52, 13), WHITE, None)
        p(m, box(-61, -62, 122, 15), "2B2B33" if look == "soldier" else WHITE, None)
        p(m, oval(0, -55, 11), GOLD, INK, 2)
    elif look in ("admiral", "general", "emperor"):
        for x in (-52, 52):
            p(m, oval(x, -144, 24, 11), GOLD, INK, 4)
        for y in (-126, -100, -74, -48):
            p(m, oval(-13, y, 5), GOLD, None)
            p(m, oval(13, y, 5), GOLD, None)
        if look == "emperor":
            p(m, bar(-44, -146, 50, -44, 18), "E87E2B", None)
            p(m, oval(-30, -84, 11), GOLD, INK, 3)
    elif look == "settler":
        for x in (-28, 28):
            p(m, box(x-6, -158, 12, 126), "6B4526", None)
    elif look == "uk" or look in FLAGS:
        a, b, c, d, e, f = m  # A shirt reads the same way round whichever way its owner faces.
        shirt = (-a, -b, c, d, e, f) if a*d < b*c else m
        banner(p, shirt, look, -36 if look == "uk" else -44, -128, 72 if look == "uk" else 88, 84 if look == "uk" else 64)
    elif look == "usa":
        p(m, "m -22 -164 l 22 -164 14 -40 -14 -40", WHITE, None)
        p(m, "m 0 -156 l -28 -170 -28 -140 0 -154 28 -140 28 -170", RED, INK, 3)
    elif look in ("officer", "digger"):
        p(m, box(-61, -66, 122, 15), "6B4526", None)
        p(m, box(-9, -68, 18, 19, 3), GOLD, INK, 3)
        for x in (-44, 14):
            p(m, box(x, -126, 30, 26, 4), "8A7647", INK, 3)
        if look == "officer":
            p(m, bar(-40, -152, 38, -66, 12), "6B4526", None)
    elif look in ("minister", "politician", "senator"):
        p(m, "m -24 -164 l 24 -164 0 -84", WHITE, None)
        tie = dict(minister=RED, politician=GOLD, senator="3D63B8")[look]
        p(m, "m -8 -160 l 8 -160 11 -104 0 -88 -11 -104", tie, INK, 3)
    elif look == "king":
        p(m, "m -24 -164 b -34 -120 -34 -80 -30 -32 l 30 -32 b 34 -80 34 -120 24 -164", "F2EFE6", INK, 3)
        for x, y in ((-8, -130), (10, -98), (-10, -66)):
            p(m, oval(x, y, 4, 7), INK, None)
    elif look == "doctor":
        p(m, bar(0, -100, 0, -36, 4), "9AA4AF", None)
        p(m, box(18, -84, 30, 26, 4), WHITE, "9AA4AF", 4)
        p(m, box(30, -98, 6, 22, 2), "3D63B8", INK, 2)  # A pen. The red cross is a protected emblem.
        p(m, "m -30 -162 b -34 -100 -8 -92 0 -92 b 8 -92 34 -100 30 -162 l 22 -162 b 24 -110 6 -101 0 -101 b -6 -101 -24 -110 -22 -162", "2B2F39", None)
        p(m, oval(0, -88, 11), "9AA4AF", INK, 3)
    elif look == "sailor":
        p(m, "m -40 -164 l 40 -164 0 -104", "26396B", INK, 3)
    elif look == "judge":
        p(m, "m -14 -160 l 14 -160 20 -112 -20 -112", WHITE, INK, 3)
    if look in ("admiral", "general"):
        for x in (-56, 56):
            p(m, oval(x, -206, 16, 30), "ECE9E0", INK, 4)
    p(m, oval(0, -216, 60, 58), SKIN)
    shut = not still and (t+seed*1.7) % 3.4 < .12
    wide = 1.45 if mood == "shock" else 1
    for x in (-21, 21):
        p(m, oval(x, -218, 7*wide, 1.5 if shut else 10*wide), INK, None)
        if mood == "angry":
            p(m, bar(x*1.8, -248, x*.4, -234, 8), INK, None)
        elif mood == "shock":
            p(m, bar(x*1.7, -248, x*.5, -254, 7), INK, None)
    if look in ("emperor", "usa"):
        if look == "emperor":
            for x in (-46, 46):
                p(m, oval(x, -190, 21, 29), "ECE9E0", INK, 4)
            p(m, "m 0 -200 b -22 -208 -50 -196 -58 -176 b -34 -178 -14 -178 0 -186 "
                 "b 14 -178 34 -178 58 -176 b 50 -196 22 -208 0 -200", "ECE9E0", INK, 4)
        else:
            p(m, "m -18 -172 l 18 -172 0 -128", "ECE9E0", INK, 4)
    open_ = 4 + 9*abs(sin(t*13+seed)) if talk else 11 if mood == "shock" else 0
    if open_:
        p(m, oval(0, -184, 11, open_), "6B1F24", INK, 3)
    elif look != "emperor":
        lift = dict(happy=10, angry=-9).get(mood, 2)
        p(m, f"m -17 -186 b -8 {-186+lift} 8 {-186+lift} 17 -186 b 8 {-180+lift} -8 {-180+lift} -17 -186", INK, INK, 2)
    _hat(p, m, hat)


def pig(p, m, t, mood="calm", ghost=False, munch=False, seed=0, still=False):
    skin, edge, nod = ("FBE3E6" if ghost else PINK), INK, 0
    if munch and not still:
        nod = 7*abs(sin(t*9))
    if ghost:
        flap = 0 if still else 16*sin(t*8)
        for x, s in ((-20, 1), (24, -1)):
            wing = within(m, x, -118, s*(-28+flap))
            p(wing, "m 0 0 b -20 -70 -90 -90 -116 -62 b -100 -56 -96 -44 -92 -36 b -76 -36 -70 -26 -66 -18 b -46 -22 -24 -12 0 0"
              if s == 1 else
              "m 0 0 b 20 -70 90 -90 116 -62 b 100 -56 96 -44 92 -36 b 76 -36 70 -26 66 -18 b 46 -22 24 -12 0 0", WHITE)
    else:
        p(m, oval(0, 2, 118, 13), INK, None, 0, 0x90)
    curl = 0 if still else 5*sin(t*11+seed)
    p(m, f"m 100 -86 b 126 {-104+curl} 140 {-74+curl} 122 -70 b 112 -68 112 {-88+curl} 132 -92 "
         f"b 122 {-80+curl} 118 -84 124 -80 b 134 {-88+curl} 116 -98 104 -76", skin, edge, 4)
    for x in (-62, -30, 34, 66):
        p(m, box(x-13, -34, 26, 34, 6), skin)
    p(m, oval(4, -80, 106, 62), skin)
    head = within(m, -78, -92, -nod)
    for x in (-34, 18):
        p(head, f"m {x-10} -46 l {x+2} -84 {x+30} -52", "E78C97", edge, 4)
    p(head, oval(-8, -12, 56, 52), skin)
    p(head, oval(-36, 4, 27, 21), "E78C97", edge, 4)
    for x in (-45, -27):
        p(head, oval(x, 4, 4.5, 7), INK, None)
    for x in (-32, 6):
        if ghost:
            p(head, f"m {x-9} -22 b {x-4} -32 {x+4} -32 {x+9} -22 b {x+4} -27 {x-4} -27 {x-9} -22", INK, INK, 2)
        else:
            p(head, oval(x, -26, 6.5, 9 if mood != "shock" else 12), INK, None)
            if mood == "shock":
                p(head, bar(x-11, -46, x+11, -50, 6), INK, None)
    if ghost:
        p(head, oval(-6, -102, 46, 12), GOLD, None)
        p(head, oval(-6, -102, 32, 5.5), "FFF3BE", None)


def emu(p, m, t, mood="calm", munch=False, hat=None, seed=0, still=False, run=False):
    """Faces left, like the pig. The hat is any costume's hat."""
    coat, dark, shin = "7A5C41", "57402D", "A48B6C"
    p(m, oval(4, 2, 92, 12), INK, None, 0, 0x90)
    for x, s in ((-14, 1), (30, -1)):
        swing = 34*sin(t*17+seed)*s if run and not still else 0
        leg = within(m, x, -108, swing)
        p(leg, bar(0, 0, 4, 54, 17), shin)
        p(within(leg, 4, 52, max(0, -swing)*.9), "m -8 -2 l 8 -2 7 46 18 58 -34 58 -8 44", shin)
    p(m, "m -78 -168 b -72 -226 30 -240 84 -196 b 122 -176 134 -128 116 -92 l 98 -104 92 -78 72 -96 58 -70 36 -92 "
         "14 -70 -6 -92 -30 -74 -44 -98 b -74 -112 -84 -140 -78 -168", coat)
    for x, y, u in ((-20, -176, 26), (24, -190, 30), (62, -164, 30), (10, -138, 28), (52, -126, 26)):
        p(m, bar(x, y, x+u, y+20, 7), dark, None)
    dip = 58 + 9*abs(sin(t*9)) if munch and not still else 58 if munch else 4*sin(t*3+seed)*(not still)
    neck = within(m, -58, -178, -dip)
    p(neck, "m -26 6 b -36 -50 -44 -90 -40 -140 l -8 -140 b -8 -90 6 -50 30 -6", "6C7F92")
    p(neck, "m -30 6 l -20 -28 -6 -8 6 -34 14 -4 34 -14 28 22", coat, None)
    head = within(neck, -26, -148, dip*.35)
    for x, turn in ((4, -14), (10, 6), (15, 26)):
        p(within(head, x, -18, turn), "m -4 0 l 0 -26 4 0", dark, INK, 3)
    p(head, oval(0, 0, 31, 27), "6C7F92")
    gape = 9 if mood in ("shock", "angry") else 0
    p(head, f"m -24 {gape/2} l -68 {10+gape} -22 {16+gape/2}", "3B3431", INK, 4)
    p(head, "m -22 -8 b -44 -8 -64 0 -72 8 l -22 9", "4A4F5A", INK, 4)
    shut = not still and (t+seed*1.7) % 3.1 < .12
    p(head, oval(-6, -6, 12, 2 if shut else 14 if mood == "shock" else 12), "F3C04B", INK, 3)
    if not shut:
        p(head, oval(-9, -6, 5, 6), INK, None)
    if mood == "angry":
        p(head, bar(-24, -14, 8, -24, 8), INK, None)
    if hat:
        _hat(p, within(head, 4, 104, 4, .52), hat)


# --- Props ----------------------------------------------------------------------------------

def ship(p, m, t, flag="uk", seed=0, still=False, **_):
    for x, h in ((-92, 250), (4, 300), (98, 240)):
        p(m, box(x-5, -h, 10, h-70), WOOD, INK, 4)
        for low, high, w in ((92, .52, 86), (.56, .86, 66)):
            a, b = (low if low > 1 else h*low), h*high
            p(m, f"m {x-w/2-6} {-a} b {x-w/2-22} {-(a+b)/2} {x-w/2-16} {-b+6} {x-w/2+4} {-b} l {x+w/2} {-b} "
                 f"b {x+w/2-8} {-(a+b)/2} {x+w/2-2} {-a+6} {x+w/2+8} {-a}", CREAM, INK, 4)
    p(m, "m -186 -86 l 176 -86 192 -104 172 -18 b 120 0 -110 0 -150 -18", "3B3431")
    p(m, "m -176 -66 l 184 -66 180 -46 -166 -46", CREAM, None)
    for x in range(-140, 170, 40):
        p(m, box(x-8, -63, 16, 14), INK, None)
    banner(p, m, flag, 150, -190, 74, 48)
    p(m, box(146, -196, 6, 104), WOOD, INK, 3)
    foam = 0 if still else 6*sin(t*3+seed)
    for x in (-150, -60, 30, 120):
        p(m, oval(x+foam, -4, 50, 9), WHITE, None, 0, 0x38)


def patrol_ship(p, m, t, flag="uk", seed=0, still=False, **_):
    """A grey twentieth-century ship, for coast guards and navies. The bow is on the right."""
    p(m, box(-5, -246, 10, 130), "5A606D", INK, 3)
    p(m, bar(-34, -214, 34, -214, 6), "5A606D", INK, 3)
    p(m, box(-112, -152, 58, 70, 8), "7F8894")
    p(m, box(-112, -152, 58, 18), INK, None)
    p(m, box(-46, -148, 112, 66, 8), "C3CAD1")
    for x in (-32, 0, 32):
        p(m, box(x, -136, 22, 22, 4), "2A4A5C", INK, 3)
    p(m, box(92, -104, 40, 24, 8), "7F8894")
    p(m, bar(126, -96, 172, -106, 9), "7F8894", INK, 3)
    p(m, "m -190 -84 l 206 -84 160 -16 b 110 0 -110 0 -164 -12", "9AA4AF")
    p(m, "m -180 -34 l 172 -34 160 -16 b 110 0 -110 0 -164 -12", "8C3A34", None)
    banner(p, m, flag, -184, -150, 66, 42)
    p(m, box(-188, -156, 6, 74), "5A606D", INK, 3)
    foam = 0 if still else 6*sin(t*3+seed)
    for x in (-150, -60, 30, 120):
        p(m, oval(x+foam, -4, 50, 9), WHITE, None, 0, 0x38)


def trawler(p, m, t, flag="uk", seed=0, still=False, eaten=False, **_):
    """A fishing boat with its net out behind. `eaten` means the net has been cut away. The bow is on the right."""
    if not eaten:
        p(m, bar(-150, -170, -300, -20, 4), "4A2D20", None)
        net(p, within(m, -330, 6), t)
    p(m, box(-154, -250, 9, 180), WOOD, INK, 3)
    p(m, bar(-150, -240, 40, -150, 4), "4A2D20", None)
    p(m, box(20, -168, 96, 84, 8), CREAM)
    p(m, box(12, -182, 112, 18, 6), RED)
    for x in (34, 74):
        p(m, box(x, -148, 28, 26, 4), "2A4A5C", INK, 3)
    p(m, "m -186 -96 l -40 -84 60 -84 190 -116 150 -16 b 100 0 -100 0 -160 -12", "2F6B62")
    p(m, "m -172 -38 l 160 -40 150 -16 b 100 0 -100 0 -160 -12", "8C3A34", None)
    banner(p, m, flag, -145, -250, 66, 42)
    foam = 0 if still else 6*sin(t*3+seed)
    for x in (-130, -40, 50, 120):
        p(m, oval(x+foam, -4, 46, 9), WHITE, None, 0, 0x38)


def net(p, m, t, **_):
    """A bag of net with fish in it."""
    p(m, "m -78 -70 b -40 -92 40 -92 78 -70 b 92 10 40 62 0 62 b -40 62 -92 10 -78 -70", "E8D9B0", INK, 5, 0x30)
    for x, y in ((-24, 14), (30, -20)):
        fish(p, within(m, x, y, 0, .42), t, still=True)
    for x in (-48, -16, 16, 48):
        p(m, bar(x*1.35, -80, x*.55, 52, 4), "6B412D", None)
    for y, w in ((-48, 80), (-14, 78), (20, 58)):
        p(m, bar(-w, y, w, y, 4), "6B412D", None)


def cutter(p, m, t, **_):
    """The hook a coast guard ship towed to cut a trawl line. The line runs up and to the right."""
    p(m, bar(6, -150, 150, -260, 6), "4A2D20", None)
    p(m, "m -12 -150 l 14 -150 14 -52 b 14 6 -78 6 -78 -52 l -96 -46 -66 -96 -40 -44 -54 -50 b -52 -24 -12 -24 -12 -52", "9AA4AF")
    p(m, oval(1, -152, 17), "7F8894")


def axe(p, m, t, still=False, **_):
    """A fire axe turning end over end, as if somebody has thrown it."""
    a = within(m, 0, -100, 35 if still else -(t*400 % 360))
    p(a, box(-9, -96, 18, 192, 8), "B9793F", INK, 5)
    p(a, "m 12 -88 l -50 -104 b -76 -78 -76 -48 -50 -24 l 12 -40 40 -64", RED, INK, 5)
    p(a, "m -50 -104 b -76 -78 -76 -48 -50 -24 l -38 -28 b -58 -52 -58 -76 -38 -101", "D9DEE4", INK, 4)


def gramophone(p, m, t, still=False, **_):
    """Plays a record. Notes drift up from the horn."""
    p(m, box(-74, -66, 148, 66, 8), WOOD)
    p(m, oval(-8, -72, 62, 13), "2B2B33")
    p(m, oval(-8, -74, 18, 4), RED, None)
    p(m, bar(52, -70, 40, -140, 12), GOLD)
    p(m, "m 30 -136 b 0 -170 -60 -170 -104 -262 b -40 -300 40 -290 86 -236 b 60 -200 58 -160 50 -132", GOLD)
    p(m, "m -104 -262 b -40 -300 40 -290 86 -236 b 30 -214 -50 -222 -104 -262", "B98B2E")
    for i in range(2):
        rise = (i/2 + (.3 if still else t*.5)) % 1
        x, y, fade = -60+90*i+14*sin(t*3+i), -300-90*rise, int(200*rise)
        p(m, oval(x, y, 13, 10), INK, None, 0, fade)
        p(m, box(x+8, y-46, 5, 46), INK, None, 0, fade)
        p(m, box(x+8, y-46, 22, 9), INK, None, 0, fade)


def submarine(p, m, t, seed=0, still=False, **_):
    """The bow is on the right."""
    p(m, box(-6, -196, 8, 60), "4A4F5A", INK, 3)
    p(m, box(-6, -200, 34, 12, 4), "4A4F5A", INK, 3)
    p(m, box(-46, -150, 96, 70, 14), "4A4F5A")
    p(m, "m -200 -50 l -236 -92 -236 -4", "3A3F49")
    p(m, "m -200 -46 b -170 -104 120 -104 190 -46 b 120 4 -170 4 -200 -46", "5A606D")
    for x in (-90, -20, 50, 116):
        p(m, oval(x, -48, 13), "CFE6EA", INK, 4)


def cannon(p, m, t, **_):
    p(within(m, -6, -56, -14), "m -52 -24 l 96 -17 b 106 -16 106 16 96 17 l -52 24 b -76 14 -76 -14 -52 -24", "4A4F5A")
    p(m, "m -76 -8 l 18 -52 34 -30 -60 0", WOOD)
    p(m, oval(0, -32, 34), WOOD)
    p(m, oval(0, -32, 21), "C79A66", INK, 3)
    p(m, oval(0, -32, 7), INK, None)


def tent(p, m, t, flag="usa", seed=0, still=False, **_):
    p(m, "m -120 0 l 0 -150 120 0", CREAM)
    p(m, "m -32 0 l 0 -100 32 0", "B9A98A", INK, 4)
    p(m, box(-4, -262, 8, 114), WOOD, INK, 3)
    banner(p, m, flag, 4, -258, 92, 58)


def flag(p, m, t, flag="usa", **_):
    p(m, box(-5, -200, 10, 200, 4), WOOD, INK, 4)
    banner(p, m, flag, 5, -196, 122, 76)


def crop(p, m, t, eaten=False, seed=0, **_):
    p(m, oval(0, 2, 56, 15), "7A5230", INK, 4)
    if eaten:
        p(m, oval(-6, -2, 26, 8), INK, None)
        return
    for turn in (-46, -16, 16, 46):
        p(within(m, 0, -6, turn), "m 0 0 b -22 -26 -16 -62 0 -76 b 16 -62 22 -26 0 0", LEAF, INK, 4)
    for x in (-22, 20):
        p(m, oval(x, 0, 16, 12), "D9A566", INK, 4)


def grave(p, m, t, **_):
    """The pig's headstone, snout and all. Never for a person."""
    p(m, "m -92 0 l -92 -150 b -92 -250 92 -250 92 -150 l 92 0", "B9BEC4")
    p(m, oval(0, 0, 130, 20), LEAF, INK, 4)
    p(m, oval(0, -146, 38, 29), PINK, INK, 4)
    for x in (-13, 13):
        p(m, oval(x, -146, 6, 10), INK, None)
    for x, c in ((-110, RED), (-86, GOLD), (104, WHITE)):
        p(m, bar(x, 0, x, -34, 5), LEAF, None)
        p(m, oval(x, -40, 13), c, INK, 3)


def glass(p, m, t, **_):
    p(m, "m -32 -92 l 32 -92 26 0 -26 0", "E9F4F5")
    p(m, "m -29 -54 l 29 -54 26 -4 -26 -4", "D98E2B", None)


def truck(p, m, t, seed=0, still=False, run=False, **_):
    """Faces right, with an open back for a gun or a passenger."""
    bounce = 0 if still or not run else 7*abs(sin(t*19))
    up = within(m, 0, -bounce)
    p(m, oval(0, 4, 215, 15), INK, None, 0, 0x90)
    p(up, box(-206, -112, 226, 64, 6), "7C7350")
    for x in (-160, -106, -52):
        p(up, box(x, -108, 7, 56), "5E573B", None)
    p(up, "m 20 -48 l 20 -194 b 24 -204 30 -206 38 -206 l 104 -206 126 -126 196 -118 b 210 -114 212 -100 212 -48", "7C7350")
    p(up, "m 42 -184 l 92 -184 108 -128 42 -128", "CFE6EA", INK, 4)
    p(up, oval(205, -88, 13), GOLD, INK, 4)
    for x in (-136, 142):
        wheel = within(m, x, -40, t*520 if run and not still else 0)
        p(wheel, oval(0, 0, 44), "2B2B33")
        p(wheel, oval(0, 0, 21), "B9A98A", INK, 4)
        p(wheel, bar(-17, 0, 17, 0, 6), INK, None)


def gun(p, m, t, **_):
    """A Lewis gun on its stand, pointing right."""
    for x in (-54, 48):
        p(m, bar(-4, -92, x, 0, 11), "4A4F5A", INK, 4)
    top = within(m, -4, -100, -5)
    p(top, "m -118 -6 l -70 -14 -70 14 -118 26", WOOD)
    p(top, box(-72, -17, 84, 32, 5), "3A3F4A")
    p(top, box(10, -15, 112, 28, 13), "5A606D")
    p(top, box(120, -7, 26, 12), "3A3F4A", INK, 4)
    p(top, oval(-18, -24, 44, 13), "2B2F39")


def camera(p, m, t, still=False, **_):
    """A hand-cranked film camera."""
    for x in (-58, 0, 58):
        p(m, bar(0, -128, x, 0, 10), WOOD, INK, 4)
    p(m, box(-48, -214, 96, 90, 8), "3A3F4A")
    for x in (-26, 28):
        p(m, oval(x, -238, 31), "2B2F39")
        p(m, oval(x, -238, 10), "B9A98A", INK, 3)
    p(m, "m 48 -190 l 88 -204 88 -146 48 -160", "5A606D")
    crank = within(m, 0, -168, 0 if still else t*400)
    p(crank, bar(0, 0, 0, 34, 7), "B9A98A", INK, 3)
    p(crank, oval(0, 36, 8), RED, INK, 3)


def wheat(p, m, t, eaten=False, seed=0, still=False, **_):
    p(m, oval(0, 2, 60, 12), "A9843D", INK, 4)
    for i, x in enumerate((-40, -20, 0, 20, 40)):
        stalk = within(m, x, 0, x*.22 + (0 if still else 3*sin(t*2+seed+i)))
        if eaten:
            p(stalk, bar(0, 0, 0, -24-5*(i % 2), 7), "C99A3C", INK, 3)
            continue
        p(stalk, bar(0, 0, 0, -84, 6), "C99A3C", INK, 3)
        for y in (-84, -100, -116):
            p(stalk, oval(-8, y, 9, 12), "EBC565", INK, 3)
            p(stalk, oval(8, y, 9, 12), "EBC565", INK, 3)
        p(stalk, oval(0, -130, 8, 13), "EBC565", INK, 3)


def medal(p, m, t, **_):
    p(m, "m -34 -170 l -4 -170 16 -84 -10 -76", RED)
    p(m, "m 34 -170 l 4 -170 -16 -84 10 -76", "3D63B8")
    p(m, oval(0, -46, 46), GOLD)
    p(m, oval(0, -46, 33), "FFE08A", "C99A3C", 4)
    p(m, poly([(sin(pi*i/5)*(24 if i % 2 == 0 else 10), -46-cos(pi*i/5)*(24 if i % 2 == 0 else 10)) for i in range(10)]), "C99A3C", None)


def bottle(p, m, t, **_):
    p(m, "m -34 0 l -34 -112 b -34 -138 -13 -142 -13 -166 l -13 -196 13 -196 13 -166 b 13 -142 34 -138 34 -112 l 34 0", "B5722E")
    p(m, box(-16, -212, 32, 20, 4), INK)
    p(m, box(-34, -92, 68, 54), CREAM, INK, 4)
    p(m, bar(-20, -72, 20, -72, 6), "B9A98A", None)
    p(m, bar(-20, -56, 12, -56, 6), "B9A98A", None)


def fish(p, m, t, seed=0, still=False, **_):
    """Faces left."""
    tail = within(m, 72, -52, 0 if still else 14*sin(t*8+seed))
    p(tail, "m -8 0 l 52 -40 40 0 52 40", "6F8FA3")
    p(m, "m -106 -50 b -70 -104 30 -104 80 -52 b 30 0 -70 0 -106 -50", "8FB0C2")
    p(m, "m -14 -88 l 24 -116 34 -80", "6F8FA3")
    p(m, oval(-66, -60, 10), WHITE, INK, 4)
    p(m, oval(-68, -60, 4), INK, None)
    p(m, "m -100 -42 b -92 -36 -84 -36 -76 -40", "8FB0C2", INK, 4)


def kettle(p, m, t, **_):
    p(m, "m -58 -108 b -52 -186 52 -186 58 -108 l 42 -108 b 38 -164 -38 -164 -42 -108", "2B2F39")
    p(m, "m 56 -66 l 104 -122 120 -110 72 -26", "4A4F5A")
    p(m, "m -70 0 b -92 -60 -72 -118 0 -118 b 72 -118 92 -60 70 0", "5A606D")
    p(m, oval(0, -120, 30, 9), "2B2F39")
    p(m, oval(0, -134, 9), GOLD, INK, 3)


def shield(p, m, t, **_):
    """A coat of arms in plain shapes, not a copy of any country's."""
    p(m, "m -78 -180 l 78 -180 78 -84 b 78 -34 34 -8 0 4 b -34 -8 -78 -34 -78 -84", CREAM, INK, 7)
    for x, y, c in ((-66, -168, RED), (-20, -168, "3D63B8"), (26, -168, GOLD), (-66, -106, GOLD), (-20, -106, RED), (26, -106, "3D63B8")):
        p(m, box(x, y, 40, 54, 5), c, INK, 3)
    p(m, "m -34 -44 b -22 -28 -10 -20 0 -16 b 10 -20 22 -28 34 -44", "3E8E57", INK, 3)
    p(m, poly([(sin(pi*i/7)*(38 if i % 2 == 0 else 19), -222-cos(pi*i/7)*(38 if i % 2 == 0 else 19)) for i in range(14)]), GOLD, INK, 4)


def lights(p, m, t, **_):
    """A traffic light on its post."""
    p(m, oval(0, 2, 46, 9), INK, None, 0, 0x90)
    p(m, box(-8, -170, 16, 172), "5A606D")
    p(m, box(-42, -330, 84, 178, 16), "2B2F39")
    for y, colour in ((-296, RED), (-241, GOLD), (-186, "4FAE5B")):
        p(m, oval(0, y, 22), colour, INK, 4)


def wrapped_lights(p, m, t, **_):
    """The same light, hidden in a tied black bag until the day it is needed."""
    p(m, oval(0, 2, 46, 9), INK, None, 0, 0x90)
    p(m, box(-8, -170, 16, 172), "5A606D")
    p(m, "m -50 -326 b -30 -352 30 -352 50 -326 l 58 -170 b 40 -146 -40 -146 -58 -170", "23262E")
    for x in (-24, 4, 28):
        p(m, bar(x, -318, x*1.25, -186, 5), "4A4F5A", None)
    p(m, box(-24, -166, 48, 18, 6), GOLD, INK, 4)


def train(p, m, t, **_):
    """An engine and a carriage. The engine leads to the right. The rails belong to the stage, so they stay still."""
    for left, colour, windows in ((-400, "B5533C", (-370, -280, -190, -100)), (12, "8F3B2B", (40, 130))):
        p(m, box(left, -200, 376, 160, 14), colour)
        for x in windows:
            p(m, box(x, -170, 64, 58, 8), "CFE6EA", INK, 4)
    p(m, "m 262 -170 l 336 -170 b 356 -160 366 -130 368 -112 l 262 -112", "CFE6EA", INK, 4)
    p(m, box(-24, -84, 36, 14), INK, None)
    p(m, oval(384, -70, 12), GOLD, INK, 4)
    for x in (-330, -110, 80, 310):
        p(m, oval(x, -34, 30), "2B2B33")
        p(m, oval(x, -34, 12), "B9A98A", None)


def _keep_right(p, m, x, y, size):
    """A plain H with an arrow, for Sweden's 1967 switch. Not a copy of the campaign's own logo."""
    k = within(m, x, y, 0, size)
    for path in (bar(-26, -34, -26, 34, 13), bar(26, -34, 26, 34, 13), bar(-26, 0, 26, 0, 13)):
        p(k, path, "3D63B8", None)
    p(k, "m 20 -52 l 58 -34 20 -16", GOLD, INK, 3)


def carton(p, m, t, **_):
    """A milk carton with the logo on it."""
    p(m, "m -56 -150 l 56 -150 36 -206 -36 -206", "E4EEF2")
    p(m, box(-40, -226, 80, 24, 5), WHITE)
    p(m, box(-56, -152, 112, 152, 6), WHITE)
    p(m, box(-56, -30, 112, 30, 6), "3D63B8")
    _keep_right(p, m, 0, -88, 1)


def pants(p, m, t, **_):
    """A pair of underpants with the logo on them, held up by nobody."""
    p(m, "m -96 -170 l 96 -170 104 -96 b 70 -92 34 -62 26 -18 l -26 -18 b -34 -62 -70 -92 -104 -96", WHITE)
    p(m, box(-99, -184, 198, 26, 8), "3D63B8")
    _keep_right(p, m, 0, -100, .8)


def peach(p, m, t, **_):
    p(m, "m 0 -84 b 48 -100 66 -60 52 -28 b 40 0 14 2 0 0 b -14 2 -40 0 -52 -28 b -66 -60 -48 -100 0 -84", "F2A15F")
    p(m, "m 0 -84 b -16 -60 -14 -30 0 -2", "F2A15F", "C9713B", 4)
    p(m, "m 2 -86 b 14 -116 46 -116 58 -104 b 44 -86 20 -80 2 -86", LEAF, INK, 4)


def smoke(p, m, t, seed=0, still=False, **_):
    """Puffs that rise and thin out."""
    for i in range(4):
        rise = (i/4 + (0 if still else t*.55)) % 1
        r = 14+24*rise
        p(m, oval(18*sin(i*2.1+seed)+12*rise, -20-130*rise, r), "6A6F7D", None, 0, int(40+190*rise))


PROPS = dict(ship=ship, cannon=cannon, tent=tent, flag=flag, crop=crop, grave=grave, glass=glass, truck=truck, gun=gun,
             camera=camera, wheat=wheat, medal=medal, bottle=bottle, fish=fish, kettle=kettle,
             shield=shield, smoke=smoke, lights=lights, wrapped_lights=wrapped_lights, train=train,
             patrol_ship=patrol_ship, carton=carton, pants=pants, peach=peach,
             trawler=trawler, net=net, cutter=cutter, axe=axe, gramophone=gramophone, submarine=submarine)
LOOKS = {*COSTUMES, *FLAGS}


# --- Lettering ------------------------------------------------------------------------------

def _fit(lines, width, size, room):
    return min(size, room / max(map(width, lines)))


def paper(p, m, size, text, literal, width):
    p(m, "m -190 -470 l 190 -470 190 0 b 120 22 40 -18 -40 6 b -110 24 -160 10 -190 0", CREAM)
    lines = text.split("\n")
    each = _fit(lines, width, 62, 300)
    for i, line in enumerate(lines):
        x, y = _at(m, 0, -404 + i*(each+14))
        p.text(x, y, each*size, INK, literal(line))
    for i in range(3):
        p(m, bar(-140, -236+i*44, 140 - 60*(i == 2), -236+i*44, 7), "B9A98A", None)
    p(m, oval(112, -58, 32), RED)
    p(m, "m -140 -58 b -110 -96 -90 -20 -60 -58 b -40 -84 -20 -40 10 -62 b -20 -30 -46 -68 -62 -48 b -90 -10 -112 -82 -140 -58",
      INK, None)


def _at(m, x, y):
    return m[0]*x+m[2]*y+m[4], m[1]*x+m[3]*y+m[5]


def bubble(p, x, y, size, text, literal, width, tail=0):
    """Speech, with its tail pointing down at x,y. tail slants it towards the speaker."""
    if size <= .02:
        return
    m, lines = place(x, y, size), text.split("\n")
    each = _fit(lines, width, 66, 620)
    w, h = max(map(width, lines))*each + 90, len(lines)*(each+8) + 56
    left = min(max(-w/2, (40-x)/max(size, .3)), (1040-x)/max(size, .3)-w)
    p(m, f"m {tail*46-26} -80 l {tail*46+30} -80 0 0", WHITE)
    p(m, box(left, -h-62, w, h, 44), WHITE)
    p(m, f"m {tail*46-20} -86 l {tail*46+24} -86 {tail*42} -46 {tail*36} -56", WHITE, None)
    for i, line in enumerate(lines):
        a, b = _at(m, left+w/2, -h-62 + 28 + (each+8)*(i+.5))
        p.text(a, b, each*size, INK, literal(line))


def bang(p, x, y, size, text, literal, width):
    spikes = 14
    def star(r, s):
        return poly([(sin(pi*i/spikes)*(r if i % 2 else s), -cos(pi*i/spikes)*(r if i % 2 else s))
                     for i in range(2*spikes)])
    m = place(x, y, size, -7)
    p(m, star(270, 400), RED, INK, 8)
    p(m, star(215, 315), GOLD, INK, 5)
    p.text(x, y, _fit([text], width, 150, 420)*size, WHITE, literal(text), -7, INK, round(9*size, 1))


def counter(p, x, y, size, label, number, literal, width, colour=INK):
    m = place(x, y, size)
    p(m, box(-215, -92, 430, 184, 26), colour, WHITE, 6)
    p.text(x, y-22*size, 104*size, GOLD, literal(number))
    p.text(x, y+56*size, _fit([label], width, 42, 380)*size, WHITE, literal(label))


def label(p, x, y, size, text, literal, width, rgb=INK, line=CREAM):
    p.text(x, y, _fit([text], width, 54, 700)*size, rgb, literal(text), 0, line, round(8*size, 1))


def stamp(p, text, size, literal, width):
    """The date, top centre and clear of the buttons on the right."""
    each = 54
    w = width(text)*each + 80
    m = place(540, 190, size, -2)
    p(m, box(-w/2, -46, w, 92, 14), RED, WHITE, 6)
    p.text(540, 190, each*size, WHITE, literal(text), -2)


@lru_cache(64)
def _route(points):
    """A curve through the points, with the distance travelled at each step."""
    points = [(x*1.08, y*1.92) for x, y in points]
    ends, path = [points[0], *points, points[-1]], []
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
        for i in range(12):
            u = i/12
            path.append(tuple(.5*(2*q + (r-p)*u + (2*p-5*q+4*r-s)*u*u + (3*q-p-3*r+s)*u**3)
                              for p, q, r, s in zip(a, b, c, d)))
    path.append(points[-1])
    far = [0]
    for (x, y), (u, v) in zip(path, path[1:]):
        far.append(far[-1] + hypot(u-x, v-y))
    return path, far


def track(p, points, progress, colour):
    """Dashes appear along a route, such as a border being drawn."""
    path, far = _route(tuple(map(tuple, points)))
    def spot(s):
        i = min(max(1, bisect_left(far, s)), len(far)-1)
        u = (s-far[i-1]) / max(far[i]-far[i-1], 1e-6)
        return [a+(b-a)*u for a, b in zip(path[i-1], path[i])]
    s = 0
    while s < far[-1]*progress:
        p(FLAT, bar(*spot(s), *spot(min(s+32, far[-1])), 15), colour, INK, 4)
        s += 52


# --- Stages ---------------------------------------------------------------------------------

# Hand-placed longitude and latitude points, simplified for this cartoon. Not a survey, and no borders.
WORLD = """
-168 65.6 -162 66.5 -166 68.3 -156.5 71.3 -141 69.6 -135 69 -128 70 -115 68 -108 68 -96 68.3 -94 71.5 -90 69 -86 68 -82 69.5 -81.5 67 -86 66.3 -87 64.5 -93 62 -94.5 59 -92.5 57 -88 56.5 -82.3 55.2 -82 53 -80 51.3 -79 52 -79 54.5 -76.6 57 -78.5 58.8 -77.5 62.4 -73.5 62.4 -70 61 -69.5 59 -66 58.8 -64.5 60.3 -62 57.5 -57.5 54.6 -56 52.5 -59.5 50.3 -66 50.2 -70 47 -64.3 48.8 -65 47.3 -63.5 46 -61 45.4 -65.5 43.5 -66.5 44.8 -70 43.7 -70.7 42 -70 41.7 -74 40.6 -75.5 38.5 -76 37 -75.6 35.3 -78 34 -81 31.8 -81.3 29.5 -80.1 26.5 -80.6 25.2 -81.8 26.2 -82.7 28 -84 30 -86 30.4 -89.3 30.3 -89.2 29.1 -94.5 29.5 -97 27.8 -97.5 25 -97.8 22 -96 19.2 -94.3 18.2 -91.5 18.5 -90.4 21 -87 21.5 -87.6 19 -88.5 16 -83.3 15 -83.7 11 -81.5 9 -79.5 9.6 -77.4 8.6 -80.4 7.4 -83 8.4 -85.8 10.5 -87.7 13 -92 14.5 -95 16.1 -99.8 16.8 -105.5 20.2 -105.5 22.7 -109.4 26 -112.5 29.8 -114.7 31.7 -113 28.5 -110 23.2 -112.2 25.5 -115 28 -117.2 32.7 -120.6 34.5 -122.4 37.2 -124.3 40.3 -124 44.5 -124.6 48.3 -122.8 49 -127.5 51 -130.3 54.5 -134 58 -139.7 59.6 -146 60.8 -151.5 59.3 -158 56.5 -164.5 54.6 -158 58.6 -162 59 -165.5 61.5 -161 64.5 -166 64.6
-61.5 66.6 -68 70 -78 72.8 -89 73 -85 70 -78 70 -73 67.5 -73 65 -78 64.5 -66 62 -68 63.7 -64.5 64
-117 69 -105 69 -105 73 -118 72.5
-90 77 -92 81 -75 83 -62 82.5 -78 76.3
-59 47.6 -53 46.7 -53 48.5 -55.5 51.5 -57.5 50.5
-73 78.2 -60 82 -32 83.6 -12 81.5 -19 77 -22 70.5 -32 68 -40 65 -43.5 60 -49 61.5 -54 67 -51 69.5 -55 71 -61 75.8
-84.9 21.9 -80 23.1 -74.3 20.2 -77.6 19.9
-74.4 18.4 -72.8 19.9 -68.4 18.6 -71.5 17.7
-128.3 50.7 -125.2 50.2 -123.3 48.4 -125.5 48.7
-77.3 8.6 -71.7 12.4 -62 10.7 -57 6 -51.5 4.2 -50 0 -44 -2.6 -35.2 -5.5 -35 -9 -39 -14 -39.5 -19 -42 -23 -48.5 -26 -53.5 -34 -58.4 -34 -57 -38 -62.2 -39 -65 -42 -67.5 -46 -69 -51 -68 -55 -74 -52 -75.5 -47 -73.5 -40 -71.5 -33 -70.2 -19 -76 -14 -81.2 -6 -80 -2.5 -77.5 3.5
-5.7 50.1 1.4 51.2 1.7 52.7 .2 53 -1.5 55 -2 57.6 -3.2 58.6 -5 58.6 -6.2 56.6 -4.8 54.7 -3 54 -4.6 53.2 -4.2 52.3 -5.2 51.8 -3 51.4
-10 51.6 -6.3 52.2 -6 53.5 -5.6 54.6 -7.4 55.3 -10 54.2 -9 53
-24 65.5 -22.5 66.4 -16 66.5 -13.6 65 -18.5 63.4 -22.7 63.9
-9 37 -8.8 43.2 -1.6 43.4 -1.2 46 -4.7 48.4 -1.6 48.7 1.6 50.9 4.7 53 8.5 53.7 8.2 57 10.6 57.7 10.9 54.3 14.2 54 19 54.4 21 57 24 57.2 23.5 59.2 30 59.9 23 59.9 21.3 61.5 25.3 65 22 65.7 17.3 61.7 18.7 60 16.5 56.5 12.8 55.5 10.8 59 7.5 58 5 61 11 64.5 16 68.7 25.7 71 31 70 41 67 33 66.6 38 64 44 66 44 68.4 54 68.3 60 69 67 69 68.5 72.7 73 71.5 80 73.5 104 77.7 113 73.7 130 71 140 72.5 160 69.7 170 70 180 68.9 190 66 177.5 62.5 170.5 60 163 59.8 162 56 156.7 51 156 57 163.5 62 156 61 151 59.3 142 59 135.3 54.7 141 53 140.3 48 135 43.5 129.7 41 129.4 36 126.3 34.5 126.5 37.8 121.5 39.5 118 39 122.5 37 119.3 35 121.8 31.5 120 26 113.5 22.2 108 21.5 106 19 109.2 12 105 8.7 102.5 12 100 13.4 99.3 9.2 103.5 1.4 100.5 5 98.5 8.5 97.5 16.5 94.3 16 91.5 22.5 87 21.3 80.2 15.5 80 12 77.5 8 73 17 72.5 21.5 69 22.3 66.7 25 57 26.7 51 28 48 30 51 24.5 56.3 26 59.8 22.5 55 17 45 12.8 42.7 16 39 21.5 35 28 32.5 30 34.5 31.5 36 36.5 30.5 36.5 27 37.5 26.5 40.3 31 41.2 41.5 41.7 37.5 45 39 47.2 33.5 46 33.5 44.5 30.5 46.3 28.5 43.5 28 41.3 23.7 40.5 24 37.8 21.7 36.8 19.4 41 13.7 45.6 12.5 44 18.4 40 16.5 38.2 15.6 40 8.9 44.4 3.2 43.2 3 41.7 -.4 39 -2.2 36.8 -5.6 36
-6 35.8 10.5 37.3 11 33.7 20 31 20 32.7 32.3 31.2 34 27 37.3 20.8 43.3 11.7 51.2 11.8 47 4.5 40 -3 40.7 -14.8 35 -20 35.5 -24 32.5 -28 27 -33.6 19.5 -34.7 17 -29 12 -17.5 13.5 -10 9.5 -1 9.5 4 4.5 6.3 -7.5 4.4 -13.3 9 -17.4 14.7 -16.2 22 -13 27.8 -9.7 30
44 -25 47 -25 50.4 -15.5 49 -12 44 -17
130 31.5 131 34 137 37.2 140 40.5 141.8 45.4 145.3 43.3 141 41 142 39.5 140.7 35.7 135.5 33.6
95.5 5.5 104 -2 106 -6 102 -4.5
109 1.5 117 7 118 1 115.5 -4 110 -3
131 -1 141 -2.7 150.5 -10.5 138 -8.3
114 -22 122 -18 130.5 -11.7 137 -12 136 -15 140.8 -17.5 142.5 -10.8 146 -19 153 -25.5 153 -31 150 -37.5 146.4 -39 140.5 -38 138 -33 131.5 -31.5 124 -33 118 -35 115 -34.3
173 -34.5 178.5 -37.7 175 -41.5 171 -44.5 166.5 -46 172.5 -40.6
"""


def _ring(line):
    """Points on the unit sphere, close enough together that long coasts curve with the globe."""
    n = [float(v) for v in line.split()]
    points, out = list(zip(n[::2], n[1::2])), []
    for (a, b), (c, d) in zip(points, points[1:] + points[:1]):
        steps = max(1, int(max(abs(c-a), abs(d-b)) // 3))
        for i in range(steps):
            lon, lat = radians(a+(c-a)*i/steps), radians(b+(d-b)*i/steps)
            out.append((cos(lat)*sin(lon), sin(lat), cos(lat)*cos(lon)))
    return out


RINGS = [_ring(line) for line in WORLD.strip().splitlines()]


def _turn(lon, lat):
    a, b = radians(lon), radians(lat)
    sa, ca, sb, cb = sin(a), cos(a), sin(b), cos(b)
    def turn(x, y, z):
        u, w = x*ca - z*sa, x*sa + z*ca
        return u, y*cb - w*sb, y*sb + w*cb
    return turn


def project(view, lon, lat):
    """Screen position of a place and whether it faces us."""
    a, b = radians(lon), radians(lat)
    x, y, z = _turn(view[0], view[1])(cos(b)*sin(a), sin(b), cos(b)*cos(a))
    return 540 + x*view[2], view[3] - y*view[2], z > .08


def pin(p, view, lon, lat, size, text, literal, width, ring=0, grown=1):
    """A named dot that stays on its place as the globe turns. `ring` draws a limit that many degrees around it."""
    x, y, seen = project(view, lon, lat)
    if not seen:
        return
    if ring:
        spots = [project(view, lon + ring*grown*sin(pi*i/24)/cos(radians(lat)), lat + ring*grown*cos(pi*i/24)) for i in range(48)]
        for i in range(0, 48, 2):
            (a, b, _), (c, d, _) = spots[i], spots[i+1]
            p(FLAT, bar(a, b, c, d, 11), GOLD, INK, 3)
    p(FLAT, oval(x, y, 15*size), RED, WHITE, 5)
    label(p, x, y-46*size, size, text, literal, width, WHITE, INK)


def globe(p, view, t):
    lon, lat, r, cy = view
    p(FLAT, box(0, 0, W, H), "131C33", None)
    for i in range(90):  # Stars at fixed, scattered positions.
        x, y = i*397 % 1080, i*i*83 % 1920
        p(FLAT, oval(x, y, 1.6 + i % 3), "8FA3C7" if i % 4 else WHITE, None)
    p(FLAT, oval(540, cy, r*1.05), "5FB4CC", None, 0, 0xB8)
    p(FLAT, oval(540, cy, r), SEA, None)
    turn, land = _turn(lon, lat), []
    for ring in RINGS:
        points = [turn(*v) for v in ring]
        if all(z < 0 for _, _, z in points):
            continue
        flat = []
        for x, y, z in points:
            k = r / max(hypot(x, y), 1e-6) if z < 0 else r  # Hidden coast slides along the rim.
            spot = (round(540+x*k, 1), round(cy-y*k, 1))
            if not flat or hypot(spot[0]-flat[-1][0], spot[1]-flat[-1][1]) > 1.5:
                flat.append(spot)
        if len(flat) > 2:
            land.append(poly(flat))
    if land:
        p(FLAT, " ".join(land), LAND, COAST, 3)
    k = r*.5523  # Shade the lower right, away from the light.
    p(FLAT, f"m {540+r*.7071} {cy-r*.7071} b {540+r*1.098} {cy-r*.3166} {540+r*1.098} {cy+r*.3166} {540+r*.7071} {cy+r*.7071} "
            f"b {540+r*.3166} {cy+r*1.098} {540-r*.3166} {cy+r*1.098} {540-r*.7071} {cy+r*.7071} "
            f"b {540-r*.05} {cy+r*.92} {540+r*.92} {cy+r*.2} {540+r*.7071} {cy-r*.7071}", INK, None, 0, 0xC8)


def chart(p, t, land):
    """A made-up plan of coasts given in thousandths of the canvas."""
    p(FLAT, box(0, 0, W, H), SEA, None)
    for i in range(44):
        x, y = i*271 % 1040, i*i*61 % 1880
        dx = 5*sin(t*1.6+i)
        p(FLAT, f"m {x+dx:.0f} {y} b {x+dx+14:.0f} {y-12} {x+dx+26:.0f} {y-12} {x+dx+40:.0f} {y} "
                f"b {x+dx+26:.0f} {y-7} {x+dx+14:.0f} {y-7} {x+dx:.0f} {y}", "79BBD0", None)
    for points in land:
        shape = smooth([(x*1.08, y*1.92) for x, y in points])
        p((1, 0, 0, 1, 0, 16), shape, DEEP, None)
        p(FLAT, shape, LAND, COAST, 6)


def field(p, t, sea=False, dusk=False, road=False, rails=False):
    sky, far, near = ("E9B48C", "A97E72", "7E8A5A") if dusk else (SKY, "A9CF86", GREEN)
    p(FLAT, box(0, 0, W, H), sky, None)
    p(FLAT, oval(850, 420, 92), "FFE08A" if not dusk else "F7D9A0", None)
    for i, (x, y, s) in enumerate(((180, 360, 1), (520, 350, .7), (960, 560, .85))):
        x += 14*sin(t*.4+i*2)
        for dx, dy, r in ((-60, 0, 44), (0, -24, 60), (62, 0, 46)):
            p(FLAT, oval(round(x+dx*s, 1), y+dy*s, r*s), WHITE, None, 0, 0x30)
    if sea:
        p(FLAT, box(0, 800, W, 420), SEA, None)
        for i in range(22):
            x, y = i*193 % 1060, 830 + i*i*37 % 360
            p(FLAT, oval(round(x+8*sin(t*2+i), 1), y, 30, 3.5), "A6D3E0", None)
        p(FLAT, "m 0 1190 b 260 1150 520 1220 800 1180 b 920 1164 1010 1176 1080 1188 l 1080 1240 0 1240", CREAM, None)
        p(FLAT, "m 0 1216 b 260 1176 520 1246 800 1206 b 920 1190 1010 1202 1080 1214 l 1080 1920 0 1920", near, None)
    else:
        p(FLAT, "m 0 900 b 200 780 420 800 600 890 b 780 800 940 790 1080 880 l 1080 1100 0 1100", far, None)
        p(FLAT, "m 0 1010 b 300 960 700 1040 1080 990 l 1080 1920 0 1920", near, None)
    if road:  # Seen from its near side. shots.LANES says where wheels touch.
        p(FLAT, box(0, 1048, W, 244), "5C616B", None)
        for y in (1056, 1276):
            p(FLAT, box(0, y, W, 7), WHITE, None, 0, 0x50)
        for x in range(20, W, 180):
            p(FLAT, box(x, 1160, 100, 10), WHITE, None)
    if rails:  # Two lines across the whole frame, one for each way.
        for y in (1129, 1267):
            p(FLAT, box(0, y-16, W, 34), "B9A98A", None)
            for x in range(12, W, 60):
                p(FLAT, box(x, y-10, 26, 24), "6B412D", None)
            p(FLAT, box(0, y-6, W, 8), "5C616B", None)
    for i in range(26):
        x, y = 30 + i*211 % 1030, 1290 + i*i*43 % 600
        p(FLAT, f"m {x} {y} l {x+5} {y-22} {x+10} {y} {x+17} {y-16} {x+20} {y}", LEAF, None, 0, 0x50)


def mountains(p, t):
    """Snowy peaks. The tallest climbs from the lower left, so people can stand on its slope."""
    p(FLAT, box(0, 0, W, H), "D5E6EE", None)
    for i, (x, y, s) in enumerate(((200, 330, .9), (860, 430, 1))):
        x += 14*sin(t*.4+i*2)
        for dx, dy, r in ((-60, 0, 44), (0, -24, 60), (62, 0, 46)):
            p(FLAT, oval(round(x+dx*s, 1), y+dy*s, r*s), WHITE, None, 0, 0x30)
    def peak(x, y, left, right, rock, shade):
        base = 1300
        def at(side, down):  # A spot on the slope, `down` pixels below the top.
            foot = left if side < 0 else right
            return x+(foot-x)*down/(base-y), y+down
        p(FLAT, poly([(left, base), (x, y), (right, base)]), rock, INK, 5)
        p(FLAT, poly([(x, y), (right, base), (x+(right-x)*.35, base), (x+20, y+(base-y)*.45)]), shade, None)
        cap = (base-y)*.3
        (a, b), (c, d) = at(-1, cap), at(1, cap)
        p(FLAT, poly([(a, b), (x, y), (c, d), (x+(c-x)*.55, d-cap*.28), (x+(c-x)*.2, d+cap*.12), (x-(x-a)*.35, d-cap*.2), (x-(x-a)*.62, d+cap*.1)]), WHITE, INK, 5)
    peak(180, 780, -190, 560, "93A7B8", "8499AB")
    peak(960, 730, 560, 1330, "93A7B8", "8499AB")
    peak(700, 620, 95, 1230, "7F94A7", "6F8497")
    p(FLAT, "m 0 1250 b 240 1200 520 1262 780 1224 b 900 1208 1000 1214 1080 1230 l 1080 1920 0 1920", "A9C0CE", None)
    p(FLAT, "m 0 1250 b 240 1200 520 1262 780 1224 b 900 1208 1000 1214 1080 1230 l 1080 1262 b 1000 1246 900 1240 780 1256 b 520 1294 240 1232 0 1282", WHITE, None)
    for i in range(34):  # Light snow, always falling.
        x, y = i*337 % 1080, (i*i*71 + t*(90+i % 5*18)) % 1920
        p(FLAT, oval(round(x+10*sin(t*1.5+i), 1), round(y, 1), 5+i % 3), WHITE, None, 0, 0x30)


def room(p, t):
    p(FLAT, box(0, 0, W, H), "7D4F38", None)
    for x in range(0, W, 135):
        p(FLAT, box(x, 0, 7, 1180), "6B412D", None)
    p(FLAT, box(330, 330, 420, 470, 10), SKY, "4A2D20", 20)
    p(FLAT, "m 331 700 b 430 640 520 650 590 690 b 650 650 700 650 749 670 l 749 799 331 799", GREEN, None)
    p(FLAT, box(532, 330, 16, 470), "4A2D20", None)
    p(FLAT, box(330, 556, 420, 16), "4A2D20", None)
    p(FLAT, box(0, 1180, W, 740), "5B3826", None)
    p(FLAT, box(0, 1168, W, 22), "4A2D20", None)


def burst(p, t, colours):
    a, b = colours
    p(FLAT, box(0, 0, W, H), a, None)
    for i in range(12):
        u = 2*pi*i/12 + t*.12
        p(FLAT, poly([(540, 820), (round(540+1600*cos(u), 1), round(820+1600*sin(u), 1)),
                      (round(540+1600*cos(u+pi/12), 1), round(820+1600*sin(u+pi/12), 1))]), b, None)
