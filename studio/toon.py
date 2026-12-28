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
    judge=("3A3A44", "2B2B33", "wig"))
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
    coat, legs, hat = COSTUMES[look]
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
    elif look == "uk":
        _jack(p, m, -36, -128, 72, 84)
    elif look == "usa":
        p(m, "m -22 -164 l 22 -164 14 -40 -14 -40", WHITE, None)
        p(m, "m 0 -156 l -28 -170 -28 -140 0 -154 28 -140 28 -170", RED, INK, 3)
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
    (_jack if flag == "uk" else _stripes)(p, m, 150, -190, 74, 48)
    p(m, box(146, -196, 6, 104), WOOD, INK, 3)
    foam = 0 if still else 6*sin(t*3+seed)
    for x in (-150, -60, 30, 120):
        p(m, oval(x+foam, -4, 50, 9), WHITE, None, 0, 0x38)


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
    (_jack if flag == "uk" else _stripes)(p, m, 4, -258, 92, 58)


def flag(p, m, t, flag="usa", **_):
    p(m, box(-5, -200, 10, 200, 4), WOOD, INK, 4)
    (_jack if flag == "uk" else _stripes)(p, m, 5, -196, 122, 76)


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


PROPS = dict(ship=ship, cannon=cannon, tent=tent, flag=flag, crop=crop, grave=grave, glass=glass)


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


def field(p, t, sea=False, dusk=False):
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
    for i in range(26):
        x, y = 30 + i*211 % 1030, 1290 + i*i*43 % 600
        p(FLAT, f"m {x} {y} l {x+5} {y-22} {x+10} {y} {x+17} {y-16} {x+20} {y}", LEAF, None, 0, 0x50)


def room(p, t):
    p(FLAT, box(0, 0, W, H), "7D4F38", None)
    for x in range(0, W, 135):
        p(FLAT, box(x, 0, 7, 1180), "6B412D", None)
    p(FLAT, box(330, 330, 420, 470, 10), SKY, "4A2D20", 20)
    p(FLAT, box(331, 690, 418, 109), SEA, None)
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
