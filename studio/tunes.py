"""Compose and play Scout's own background tunes. Every note is written and synthesised here, with no recordings.

studio/music.py runs this in the Kokoro Heart environment, which has NumPy.
"""
import json
from math import ceil, pi
import re
import sys

try:
    import numpy as np
except ImportError:  # The studio reads only the list of moods.
    np = None

RATE = 24000
TAIL = 1.2  # The longest the last chord rings, in seconds.

# A hook is two bars of beat/tone/length. Tones count up the notes of the chord above the player's lowest note, so a
# hook keeps its shape as the harmony moves. + and - step to the neighbour in the scale, ~ slides in from below.
# Rhythms have four steps to a beat: X loud, x normal, o soft. Drum layers join one at a time as the tune grows.
MOODS = dict(
    sneak=dict(
        about="tiptoeing pizzicato, clarinet and finger snaps, for someone up to something",
        bpm=106, swing=.62, keys=(0, 2, 9, 11), leads=(("clarinet", "pizz"), ("pizz", "clarinet")), double="glock",
        a=("i i iv i bVI iv V7 i", "i bVII bVI V7 i iv V7 i"), b=("iv iv i i bVI bVI V7 V7", "bIII bVII i i iv iv V7 V7"),
        hooks=("0/0/.4 .5/1/.4 1/2/.4 2/1~/.3 2.5/1/.8 4/0/.4 4.5/1/.4 5/2/.4 6/3/.4 6.5/2/.9",
               "0/2/.3 1/2+/.3 1.5/2/.3 2.5/1/.3 3/0/.6 4.5/0/.3 5/1/.3 5.5/2/.3 6/1+/.3 6.5/1/.9",
               "0/0/.3 .5/0~/.3 1/0/.3 2/2/.3 2.5/2~/.3 3/2/.3 4/3/.5 5/2/.3 5.5/1/.3 6/0/.9"),
        turns=("0/3/1.3 1.5/2/.4 2/2+/.4 2.5/2/.9 4/1/1.3 5.5/0/.4 6/1/1.4",
               "0/4/.4 .5/3/.4 1.5/3/.4 2/2/.9 3.5/1/.4 4/2/.4 4.5/1/.4 5.5/1/.4 6/0/1.2"),
        comp=("pizz", 58, ("....x.......x...", "....x...o...x.x.")), bass=("bass", ("r.......5.......", "r.....5.r.....l.")),
        drums=(("snap:....x.......x...",), ("block:x..o..x...o.x...", "block:..x...o.x...x.o."), ("shaker:x.o.x.o.x.o.x.oo",)),
        fill="block:........x.x.xxx.", room=.5),
    hop=dict(
        about="bouncy ukulele, marimba, whistling and claps, for cheerful mischief",
        bpm=118, swing=.53, keys=(0, 2, 5, 7), major=True, leads=(("marimba", "whistle"), ("whistle", "marimba")), double="glock",
        a=("I vi IV V I vi ii,V I", "I I IV V I IV V I", "I V vi IV I V IV,V I"), b=("IV IV I I ii ii V V", "vi iii IV I IV I ii V"),
        hooks=("0/0/.4 .5/1/.4 1.5/2/.4 2/2/.4 3/1/.4 3.5/2/.9 5/3/.4 5.5/2/.4 6/1/.4 6.5/0/.9",
               "0/2/.4 .75/2+/.4 1.5/3/.9 3/2/.4 3.5/1/.4 4/2/.4 4.75/1+/.4 5.5/1/.9 7/0/.4 7.5/1/.4",
               "0/3/.4 .5/2/.4 1/3/.4 1.5/4/.9 3/3/.4 4/2/.4 4.5/1/.4 5/2/.4 5.5/3/1.4"),
        turns=("0/4/.9 1.5/3/.4 2/3+/.4 2.5/3/1.3 4/2/.9 5.5/1/.4 6/2/1.5", "0/1/.4 .5/2/.4 1/3/.4 1.5/4/1.4 4/3/.4 4.5/2/.4 5/1/.4 5.5/2/1.9"),
        comp=("uke", 60, ("X...x.o...x.x.o.", "x.o.X.o.x.o.X.oo")), bass=("bass", ("r.....5...8.....", "r.....r.5...3...")),
        drums=(("shaker:o.x.o.x.o.x.o.xo",), ("clap:....x.......x...", "clap:....x.......x..x"), ("kick:x.....x.x.......", "kick:x.....x...x....."),
               ("block:..x..x....x..x..",)), fill="block:x..x..x.x.x.xxxx", room=.45),
    caper=dict(
        about="swinging heist jazz with walking bass, brushes, vibraphone and muted trumpet, for a scheme",
        bpm=148, swing=.65, keys=(0, 2, 5, 10), leads=(("trumpet", "vibes"), ("vibes", "trumpet")), double="vibes",
        a=("i6 i6 iv7 i6 iiø V7 i6 V7", "i6 bVI7 V7 i6 iv7 bVI7 V7 i6"), b=("iv7 iv7 i6 i6 bVI7 bVI7 V7 V7", "bIII bVII7 bIII bVII7 iiø V7 i6 V7"),
        hooks=("0/2/.4 .5/2~/.4 1/2/.9 2.5/1/.4 3/0/.4 4.5/0/.4 5/1/.4 5.5/2/.4 6.5/1/1.1",
               ".5/0/.4 1/1/.4 1.5/2/1.2 3.5/2/.4 4/2+/.4 4.5/2/.4 5/1/.4 5.5/0/1.4",
               "0/3/.4 1/3/.4 1.5/2/.4 2.5/3/1.1 4/2/.4 5/2/.4 5.5/1/.4 6.5/0/1.1"),
        turns=("0/4/1.8 2/3/.4 2.5/3+/.4 3/3/.9 4.5/2/.4 5/3/.4 5.5/2/.4 6/1/1.5", "0/2/.4 .5/3/.4 1/4/.4 1.5/3/.9 3/2/.4 3.5/3/1.3 5.5/2/.4 6/2-/.4 6.5/1/1.1"),
        comp=("guitar", 58, ("X.....x.........", "......x.......x.")), bass=("bass", ("r...3...5...l...|r...8...5...l...", "r...5...8...l...|r...3...5...l...")),
        drums=(("brush:x...X.o.x...X.o.",), ("snap:....x.......x...",), ("hat:x...x..xx...x..x",), ("kick:x.......x.......",)),
        fill="snare:....x..xx..xx.xx", room=.6),
    march=dict(
        about="mock-heroic brass, piccolo, tuba and snare, for grand plans and small results",
        bpm=114, swing=.5, keys=(0, 5, 10, 3), major=True, leads=(("piccolo", "brass"), ("brass", "piccolo")), double="piccolo",
        a=("I I V7 I IV I V7 I", "I IV I V7 I IV V7 I"), b=("V7 I V7 I ii,V7 I II7 V7", "vi iii vi iii IV I II7 V7"),
        hooks=("0/0/.7 .75/0/.2 1/1/.9 2/2/.9 3/1/.9 4/3/1.4 5.5/2/.4 6/1/1.6",
               "0/2/.7 .75/1/.2 1/2/.9 2/3/1.4 3.5/2/.4 4/2+/.9 5/2/.9 6/1/1.6",
               "0/0/.4 .5/1/.4 1/2/.9 2/0/.4 2.5/1/.4 3/2/.9 4/3/.9 5/4/.9 6/3/1.6"),
        turns=("0/3/.7 .75/3/.2 1/3/.7 1.75/2/.2 2/3/.9 3/4/.9 4/3/.7 4.75/2/.2 5/1/.9 6/2/1.6", "0/2/1.8 2/3/.9 3/2/.9 4/1/.4 4.5/1+/.4 5/2/.9 6/1/1.6"),
        comp=("brass", 57, ("....x.......x...", "....x..ox...x..o")), bass=("tuba", ("r.......5.......", "r.......5...3...")),
        drums=(("snare:x..oxooox..oxoxo", "snare:x.ooxo.ox.ooxoxo"), ("drum:x.......x.......",), ("cymbal:....x.......x...",)),
        fill="snare:xoxoxoxoxxxxXxxx", pad="brass", room=.7),
    ticking=dict(
        about="a tense pulse with clock ticks, low plucks and bells, for a secret or a countdown",
        bpm=100, swing=.5, keys=(0, 2, 4, 9), leads=(("vibes", "clarinet"), ("keys", "vibes")), double="glock",
        a=("i i bVI bVI iv iv V7 V7", "i bVI i bVI iv bVI V7 V7"), b=("bVI bVII i i bVI bVII V7 V7", "iv iv bVI bVI bVII bVII V7 V7"),
        hooks=("0/2/1.4 1.5/2+/.4 2/2/.9 3/1/.9 4/0/2.4 7/1/.4 7.5/2/.4", "0/3/.9 1.5/2+/.4 2/2/1.8 5/1/.9 6/2/1.8", "0/0/.4 .5/1/.4 1/2/2 4/2~/.4 4.5/2/.4 5/3/2.4"),
        turns=("0/3/2.8 3/2/.9 4/2+/2.8 7/2/.9", "0/4/1.8 2/3/1.8 4/2/1.4 5.5/3/2.4"),
        comp=("pizz", 60, ("0.1.2.1.0.1.2.1.", "0.12.1.20.12.1.2")), bass=("bass", ("r...r...r...r...", "r..r..r.r..r..r.")),
        drums=(("tick:x...o...x...o...",), ("tick:..o...o...o...oo", "block:......x.......x."), ("shaker:oxooxooxoxooxoxo",), ("kick:x.......x.......",)),
        fill="block:........x.x.x.xx", pad="strings", room=.8),
    tender=dict(
        about="a warm, wistful waltz on soft piano, guitar and music box, for a gentle ending",
        bpm=98, swing=.5, beats=3, keys=(0, 2, 5, 7), major=True, leads=(("keys", "musicbox"), ("musicbox", "keys")), double="musicbox",
        a=("I iii IV I vi ii V I", "I vi IV V iii vi ii,V I"), b=("vi IV I V vi IV ii V", "IV iv I vi ii ii V V"),
        hooks=("0/2/1.4 1.5/1/.4 2/2/.9 3/3/1.8 5/2/.9", "0/0/.9 1/1/.9 2/2/.9 3/2+/1.4 4.5/2/.4 5/1/.9", "0/1/.9 1/2/.4 1.5/2+/.4 2/2/.9 3/1/1.4 4.5/0/.4 5/1/.9"),
        turns=("0/4/1.8 2/3/.9 3/2/1.8 5/1+/.9", "0/3/.9 1/3+/.4 1.5/3/.4 2/2/.9 3/3/2.6"),
        comp=("guitar", 57, ("0.1.2.3.2.1.", "0...2.1.3.2.")), bass=("bass", ("r...........", "r.......5...")),
        drums=(("shaker:....o...o...",), ("brush:x...o...o...",), ("triangle:x...........",)),
        fill="brush:x...x.x.x.x.", pad="strings", room=.9, balance=dict(drums=-15)),
    chase=dict(
        about="a galloping polka on xylophone, clarinet and accordion, for panic and slapstick",
        bpm=162, swing=.5, keys=(2, 4, 7, 9), leads=(("xylophone", "clarinet"), ("clarinet", "xylophone")), double="xylophone",
        a=("i i V7 V7 V7 V7 i i", "i iv i V7 i iv V7 i"), b=("bIII bIII bVII bVII iv i V7 V7", "iv iv i i V7 V7 i V7"),
        hooks=("0/0/.4 .5/1/.4 1/2/.4 1.5/1/.4 2/0/.4 2.5/1/.4 3/2/.8 4/2+/.4 4.5/2/.4 5/1/.4 5.5/2/.4 6/0/.8 7/0/.4",
               "0/3/.4 .5/3~/.4 1/3/.4 1.5/2/.4 2/1/.4 2.5/2/.4 3/3/.8 4/2/.4 4.5/2~/.4 5/2/.4 5.5/1/.4 6/0/1.2",
               "0/2/.4 .5/2/.4 1/2/.4 1.5/3/.4 2/2/.4 2.5/2-/.4 3/1/.8 4/1/.4 4.5/1/.4 5/1/.4 5.5/2/.4 6/1/.8 7/0/.4"),
        turns=("0/3/1.4 1.5/4/.4 2/3/.4 2.5/2/.4 3/1/.8 4/2/1.4 5.5/3/.4 6/2/1.4", "0/4/.4 .5/4~/.4 1/4/.8 2/3/.4 2.5/3~/.4 3/3/.8 4/2/.4 4.5/3/.4 5/2/.4 5.5/1/.4 6/0/1.2"),
        comp=("accordion", 60, ("..x...x...x...x.", "..x...x...x.x.x.")), bass=("tuba", ("r.......5.......", "r...5...r...l...")),
        drums=(("block:x.xxx.xxx.xxx.xx", "block:x.xox.xox.xox.xo"), ("snare:..x...x...x...xo",), ("kick:x.......x.......",), ("tambourine:x.x.x.x.x.x.x.x.",)),
        fill="snare:x.x.x.x.xxxxxxxx", room=.4),
    strut=dict(
        about="a funky strut with plucky keys, claps and a cocky bass, for swagger that won't last",
        bpm=99, swing=.57, grid=.5, dorian=True, keys=(0, 2, 4, 9), leads=(("vibes", "whistle"), ("whistle", "marimba")), double="marimba",
        a=("i7 i7 IV7 i7 i7 i7 IV7 i7", "i7 IV7 i7 bVII,IV7 i7 IV7 bVII i7"), b=("bVI bVII i7 i7 bVI bVII IV7 V7", "IV7 IV7 i7 i7 bVI bVI bVII V7"),
        hooks=("0/2/.2 .25/2/.2 .75/3/.4 1.5/2/.4 2/1/.2 2.5/0/.9 4/2/.2 4.25/2/.2 4.75/3/.4 5.5/4/.9 7/3/.4",
               "0/0/.4 .75/1/.2 1/2/.4 1.75/2+/.2 2/2/.9 3.5/1/.4 4/0/.4 4.75/1/.2 5/2/.4 5.75/1/.2 6/0/.9",
               ".5/3/.2 .75/3/.4 1.5/2/.2 1.75/3/.9 3.5/2/.2 3.75/1/.4 4.5/2/.2 4.75/2/.4 5.5/1/.2 5.75/0/1.2"),
        turns=("0/4/.9 1.25/3/.4 1.75/4/.9 3/3/.4 3.5/2/.4 4/3/1.4 5.75/2/.2 6/1/1.4", "0/2/.4 .75/3/.9 2/4/.4 2.75/3/.9 4/2/.4 4.75/3/.4 5.5/2/.4 6/1/1.4"),
        comp=("clav", 58, ("x..xo.x..ox..x.o", "..x.o.xo..x.o.x.")), bass=("bass", ("r..r..8...5.l...", "r.....r8..5...l.")),
        drums=(("clap:....x.......x...", "snap:....x.......x..."), ("hat:x.o.x.oox.o.x.oo",), ("kick:x.....x..x......", "kick:x..x......x....."), ("shaker:oxoooxoooxoooxoo",)),
        fill="tom:........x..x..xx", room=.35),
)

LOWEST = dict(clarinet=64, pizz=67, marimba=65, whistle=72, trumpet=65, vibes=67, piccolo=74, brass=62, keys=66, musicbox=74,
              xylophone=70, glock=76)
# Loudness beside the lead, in dB, for each part as a whole.
BALANCE = dict(lead=0, double=-8, comp=-6, bass=-5, pad=-11, drums=-5)
DRUMS = dict(kick=.6, drum=.7, tom=.7, snare=.6, clap=.75, snap=.7, brush=.4, hat=.25, shaker=.3, tambourine=.3, cymbal=.3, triangle=.3,
             tick=.7, block=.7)


# --- Sound ----------------------------------------------------------------------------------

def _hz(note):
    return 440*2**((note-69)/12)


def _ring(f, partials, seconds):
    """Struck or plucked. Each partial is a ratio, a strength and a decay time."""
    t = np.arange(round(seconds*RATE))/RATE
    x = sum(a*np.exp(-t/d)*np.sin(2*pi*f*r*t) for r, a, d in partials if f*r < 10500)
    x[-240:] *= np.linspace(1, 0, 240)
    return x


def _string(f, seconds, spot, tilt, decay, damp, stiff=0.):
    decay *= (440/f)**.4
    return _ring(f, [(k*(1+stiff*k*k)**.5, abs(np.sin(pi*k*spot))/k**tilt, decay/(1+damp*(k-1))) for k in range(1, 40)], seconds)


def _noise(rng, seconds, low, high, decay, attack=.001):
    n = round(seconds*RATE)
    f = np.fft.rfftfreq(n, 1/RATE)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n))/(1+(low/np.maximum(f, 1))**4)/(1+(f/high)**6), n)
    t = np.arange(n)/RATE
    return x/np.abs(x).max()*np.minimum(1, t/attack)*np.exp(-t/decay)


def _blow(f, seconds, strengths, attack, release=.05, wobble=.004, rate=5.5, breath=0., scoop=0., rng=None):
    """Held for as long as the note lasts. Upper partials open after the lower ones."""
    n = round((seconds+release)*RATE)
    t = np.arange(n)/RATE
    bend = 1 + wobble*np.minimum(1, t/.35)*np.sin(2*pi*rate*t) - scoop*np.exp(-t/.03)
    phase = 2*pi*np.cumsum(f*bend)/RATE
    env = np.minimum(1, t/attack)*np.minimum(1, (n-1-np.arange(n))/(release*RATE))*(.8+.2*np.exp(-t/.15))
    x = sum(a*env**(1+.12*k)*np.sin((k+1)*phase) for k, a in enumerate(strengths) if f*(k+1) < 10500)
    return x + breath*env*_noise(rng, n/RATE, f, 4*f, 9) if breath else x


def _note(kind, note, seconds, rng):
    f = _hz(note)
    if kind == "pizz":
        x = _string(f, .7, .2, 1.3, .17, .25)
        return x + .25*np.abs(x).max()*_noise(rng, .7, 250, 1500, .008)
    if kind == "uke":
        x = _string(f, 1., .28, 1.1, .4, .16)
        return x + .12*np.abs(x).max()*_noise(rng, 1., 2000, 6000, .005)
    if kind == "guitar":
        return _string(f, 1.6, .2, 1.4, .7, .13)
    if kind == "clav":
        return _string(f, min(.5, seconds+.12), .1, .8, .3, .1)
    if kind == "bass":  # The overtones carry it on a phone, which can't play the note itself.
        x = _string(f, 1., .22, .9, .28, .08)
        return np.tanh(2.2*x/np.abs(x).max()) + .15*_noise(rng, 1., 500, 2500, .006)
    if kind == "keys":
        return _string(f, 1.9, .12, 1.7, .8, .2, .0004)
    if kind in ("marimba", "xylophone", "glock", "vibes", "musicbox"):
        seconds, partials = dict(
            marimba=(.9, [(1, 1, .3), (3.93, .3, .07), (9.3, .1, .025)]), xylophone=(.6, [(1, 1, .17), (3, .5, .07), (6.1, .22, .04)]),
            glock=(1.4, [(1, 1, .6), (2.76, .35, .25), (5.4, .15, .12)]), vibes=(1.9, [(1, 1, .8), (4, .28, .25), (10, .07, .05)]),
            musicbox=(1.6, [(1, 1, .6), (2, .15, .3), (5.1, .22, .1)]))[kind]
        x = _ring(f, [(r, a, d*(440/f)**.4) for r, a, d in partials], seconds)
        if kind == "vibes":
            x *= 1 - .22*(1+np.sin(2*pi*5.2*np.arange(len(x))/RATE))/2
        return x + .1*np.abs(x).max()*_noise(rng, seconds, 1200, 4000, .005)
    if kind == "clarinet":
        return _blow(f, seconds, (1, .04, .5, .04, .26, .03, .13, .02, .05), .022, wobble=.003)
    if kind == "whistle":
        return _blow(f, seconds, (1, .06, .02), .03, wobble=.008, rate=5.8, breath=.08, scoop=.04, rng=rng)
    if kind == "piccolo":
        return _blow(f, seconds, (1, .35, .1, .04), .025, wobble=.006, rate=6, breath=.05, rng=rng)
    if kind == "trumpet":
        return _blow(f, seconds, [np.exp(-((k*f-1500)/900)**2)+.2/k for k in range(1, 16)], .018, wobble=.005, scoop=.015)
    if kind == "brass":
        return _blow(f, seconds, [1/k**.9 for k in range(1, 13)], .03, wobble=.003)
    if kind == "tuba":
        return _blow(f, seconds, (1, .9, .75, .55, .4, .25, .15, .08), .018, wobble=0)
    reeds = dict(accordion=((-5, 5), .7, .015, .04), strings=((-7, 1, 8), 1.25, .14, .25))[kind]
    return sum(_blow(f*2**(c/1200), seconds, [1/k**reeds[1] for k in range(1, 12)], reeds[2], reeds[3], rate=5+c/20) for c in reeds[0])


def _hit(kind, rng):
    t = np.arange(round(.4*RATE))/RATE
    if kind in ("kick", "drum", "tom"):
        top, end, decay = dict(kick=(230, 70, .07), drum=(190, 85, .12), tom=(330, 170, .1))[kind]
        sweep = np.sin(2*pi*np.cumsum(end+(top-end)*np.exp(-t/.03))/RATE)
        return np.tanh(1.8*sweep*np.exp(-t/decay)) + .25*_noise(rng, .4, 600, 3500, .006)
    if kind == "snare":
        return .8*_noise(rng, .4, 1100, 7500, .055) + .5*np.exp(-t/.04)*(np.sin(2*pi*210*t)+.6*np.sin(2*pi*340*t))
    if kind == "clap":
        x = _noise(rng, .4, 900, 3800, .07)*.7
        for at in (.011, .023):
            x += np.roll(_noise(rng, .4, 900, 3800, .009), round(at*RATE))
        return x
    if kind == "snap":
        return _noise(rng, .4, 1700, 4200, .02) + .5*np.exp(-t/.011)*np.sin(2*pi*(2150+60*rng.standard_normal())*t)
    if kind in ("tick", "block"):
        f = dict(tick=2300, block=880)[kind]*rng.choice((1, .84))
        return _ring(f, [(1, 1, .014 if kind == "tick" else .03), (1.62, .6, .012), (2.9, .25, .006)], .2)
    if kind == "triangle":
        return _ring(4150, [(1, 1, .5), (1.27, .7, .4), (1.9, .5, .25)], 1.4)
    low, high, decay, attack = dict(brush=(1500, 7000, .06, .012), hat=(6500, 11000, .025, .001), shaker=(4200, 10000, .028, .012),
                                    tambourine=(5500, 11000, .05, .002), cymbal=(3500, 11000, .16, .002))[kind]
    return _noise(rng, .7 if kind == "cymbal" else .4, low, high, decay, attack)


# --- Harmony --------------------------------------------------------------------------------

def _chord(name, mood):
    """Semitones above the key note, and the scale that fits around them."""
    sign, numeral, extra = re.fullmatch(r"(b?)([ivIV]+)(.*)", name).groups()
    root = dict(i=0, ii=2, iii=4, iv=5, v=7, vi=9, vii=11)[numeral.lower()] - bool(sign)
    tones = [0, 4 if numeral.isupper() else 3, 6 if extra == "ø" else 7] + {"7": [10], "ø": [10], "6": [9]}.get(extra, [])
    tones = [(root+t) % 12 for t in tones]
    major = mood.get("major")
    scale = {0, 2, 4, 5, 7, 9, 11} if major else {0, 2, 3, 5, 7, 9 if mood.get("dorian") else 8, 10}
    for t in set(tones)-scale:  # A borrowed note replaces the one it was altered from.
        scale.discard((t+1) % 12 if major and t != 6 else (t-1) % 12)
    return tones, scale | set(tones)


def _pitch(token, low, key, tones, scale):
    count, step = re.fullmatch(r"(r|\d)([-+~]?)", token).groups()
    low += key
    ladder = [n for n in range(low, low+30) if (n-key) % 12 in tones[:3]]
    note = next(n for n in ladder if (n-key) % 12 == tones[0]) if count == "r" else ladder[int(count)]
    if step == "~":
        return note-1
    if step:
        way = 1 if step == "+" else -1
        note += way
        while (note-key) % 12 not in scale:
            note += way
    return note


def _deep(note):
    """The same note in the bass, from E below the stave."""
    return 40 + (note-40) % 12


def _hook(text):
    return [(float(at), tone, float(length)) for at, tone, length in (word.split("/") for word in text.split())]


def layout(bars):
    """Share the bars between an opening, a tune, an answer, a quiet break and a bigger return."""
    if bars < 16:
        parts = [("intro", 2), ("A", 4), ("break", 2), ("return", bars-8)] if bars >= 12 else [("intro", 2)]*(bars > 4) + [("A", bars-2*(bars > 4))]
        return parts
    best = None
    for intro in (2, 4):
        for a in (4, 8):
            for b in (4, 8):
                for pause in (2, 4):
                    for last in (4, 8):
                        more = bars-intro-a-b-pause-last
                        cost = 8-a + 8-b + .9*(8-last) + (4-pause) + (intro == 2)*.5 + .6*(more % 8 > 0)*min(more % 8, 8-more % 8) + .3*(more > 0)
                        if more >= 0 and (best is None or cost < best[0]):
                            best = cost, intro, a, b, more, pause, last
    _, intro, a, b, more, pause, last = best
    middle = [("again" if n % 2 else "solo", min(8, more-8*n)) for n in range(ceil(more/8))]
    return [("intro", intro), ("A", a), ("B", b), *middle, ("break", pause), ("return", last)]


# Which parts play in each section, how many drum layers, and how hard.
PARTS = dict(intro=("comp", 1, 1.3), A=("lead comp bass", 2, .9), B=("lead comp bass pad", 3, 1.), solo=("lead bass", 2, .85),
             again=("lead double comp bass", 3, 1.), **{"break": ("double comp", 1, 1.2), "return": ("lead double comp bass pad", 9, 1.15)})


def compose(mood, rng, bars):
    """Write the whole tune as notes: part, instrument, pitch, bar, beat, length in beats and strength."""
    def pick(options):
        return options[int(rng.integers(len(options)))]
    beats, notes = mood.get("beats", 4), []
    steps = beats*4
    key = (pick(mood["keys"])+5) % 12 - 5
    lift = pick((0, 2, 2) if mood.get("major") else (0, 1, 2))
    leads, lines = pick(mood["leads"]), dict(A=pick(mood["a"]), B=pick(mood["b"]))
    order = rng.permutation(len(mood["hooks"]))
    hooks, turn = [_hook(mood["hooks"][n]) for n in order], [_hook(mood["turns"][n]) for n in rng.permutation(len(mood["turns"]))]
    drums = [pick(layer).split(":") for layer in mood["drums"]]
    strum, below = list(rng.permutation(list(mood["comp"][2]))), list(rng.permutation(list(mood["bass"][1])))
    sections = layout(bars)
    total = sum(n for _, n in sections)

    # Harmony first, so a bass line can lean into the next bar.
    chords, home = [], []
    for kind, count in sections:
        line = lines["B" if kind in ("B", "solo") else "A"].split()
        line = (line*ceil(count/8))[-count:]
        if kind == "break":
            line[-1] = "V7"
        chords += [[_chord(name, mood) for name in bar.split(",")] for bar in line]
        home += [key + (lift if kind == "return" else 0)]*count
        if kind == "break":
            home[-1] = key+lift
    chords.append([_chord("i" if not mood.get("major") else "I", mood)])
    home.append(home[-1])

    def chord_at(bar, beat):
        both = chords[bar]
        return both[min(len(both)-1, int(beat*len(both)/beats))]

    def melody(part, instrument, phrase, bar, strength, octave=0, until=9e9):
        for at, tone, length in phrase:
            b, beat = bar+int(at//beats), at % beats
            if b >= total or at >= until:
                continue
            note = _pitch(tone, LOWEST[instrument], home[b], *chord_at(b, beat)) + 12*octave
            notes.append((part, instrument, note, b, beat, length, strength*(1.1 if beat % 1 == 0 else .92)))

    def rhythm(part, text, bar, play, stop=None):
        for s, mark in enumerate(text):
            if mark != "." and (stop is None or s < stop):
                play(mark, bar, s/4, {"X": 1.2, "o": .55}.get(mark, 1.))

    start = 0
    for index, (kind, count) in enumerate(sections):
        parts, layers, push = PARTS[kind]
        lead = leads[kind in ("B", "solo")]
        first, second = (turn[0], turn[-1]) if kind == "B" else (hooks[-1], hooks[0]) if kind == "solo" else (hooks[0], hooks[1])
        cadence = [n for n in second if n[0] < beats] + [(beats, "r", 1.4 if beats == 4 else 1.9)]
        for bar in range(start, start+count):
            into, final = bar-start, bar == start+count-1
            tag = bar == total-1  # Stop for a breath, then land on the last chord together.
            stop = steps//2 if tag else steps*3//4 if kind == "break" and final else None
            if "lead" in parts and into % 2 == 0:
                phrase = cadence if into >= count-2 else second if into//2 % 4 == 2 else first
                if phrase is first and into//2 % 4 == 1 and rng.random() < .6:  # The second time round, answer it.
                    at, tone, length = first[-1]
                    phrase = [*first[:-1], (at, "2" if tone[0] in "01" else "1", length)]
                melody("lead", lead, phrase, bar, push)
                if "double" in parts:
                    other = mood["double"] if mood["double"] != lead else leads[1]
                    melody("double", other, phrase, bar, push)
            if kind == "intro" and into == count-2:
                melody("double", mood["double"], first, bar, .7)
            if kind == "break" and into % 2 == 0:  # Only a scrap of the tune, with room around it.
                melody("double", mood["double"], first, bar, .8, until=beats*.9)
            if "comp" in parts or kind == "intro":
                def chop(mark, bar, beat, strength):
                    name, low, _ = mood["comp"]
                    tones, _ = chord_at(bar, beat)
                    voicing = [n for n in range(low+home[bar], low+home[bar]+24) if (n-home[bar]) % 12 in tones]
                    length = 1.5 if name == "guitar" else .3
                    if mark.isdigit():
                        notes.append(("comp", name, voicing[int(mark)], bar, beat, length, strength*(1.1 if beat % 1 == 0 else .85)))
                        return
                    chosen = voicing[:3] if len(tones) == 3 else [voicing[n] for n in (0, 1, 3)]
                    for n, note in enumerate(chosen if beat % 1 == 0 else chosen[::-1]):
                        notes.append(("comp", name, note, bar, beat+n*(.02 if name in ("uke", "guitar") else .004), length, strength))
                text = strum[kind in ("B", "return", "solo") and into % 4 != 3]
                if kind == "break" and not text[0].isdigit():
                    text = "0...2...1...2..."[:steps]
                rhythm("comp", text, bar, lambda m, b, at, v: chop(m, b, at, v*push), stop)
            if "bass" in parts or kind == "intro" and into >= count/2:
                def low(mark, bar, beat, strength):
                    tones, _ = chord_at(bar, beat)
                    at = _deep(tones[0]+home[bar])
                    if mark == "l":
                        aim = _deep(chords[bar+1][0][0][0]+home[bar+1])
                        at = aim + (1 if at > aim else -1)
                    else:
                        at += {"r": 0, "8": 12, "3": (tones[1]-tones[0]) % 12, "5": (tones[2]-tones[0]) % 12}[mark]
                    notes.append(("bass", mood["bass"][0], at, bar, beat, .8 if mood["bass"][0] == "bass" else .55, strength))
                line = below[kind in ("B", "return")].split("|")
                rhythm("bass", line[into % len(line)], bar, lambda m, b, at, v: low(m, b, at, v*push), stop)
            if "pad" in parts and mood.get("pad"):
                tones, _ = chord_at(bar, 0)
                for note in [n for n in range(60+home[bar], 80+home[bar]) if (n-home[bar]) % 12 in tones[1:3]][:2]:
                    notes.append(("pad", mood["pad"], note, bar, 0, beats*.5 if tag else beats*.95, push))
            fills = final and kind not in ("intro", "break") and not tag
            for n, (name, text) in enumerate(drums[:layers]):
                hold = steps//2 if fills and n else stop
                rhythm("drums", text, bar, lambda m, b, at, v, name=name: notes.append(("drums", name, None, b, at, 0, v*push)), hold)
            if fills or tag:
                name, text = mood["fill"].split(":")
                text = "."*(steps//2) + ("..x.x..."[:steps-steps//2] if tag else text[steps//2:])
                rhythm("drums", text, bar, lambda m, b, at, v: notes.append(("drums", name, None, b, at, 0, v*push)))
            if into == 0 and kind in ("B", "return", "again"):
                notes.append(("drums", "cymbal", None, bar, 0, 0, 1.6))
        start += count

    # The last chord, everyone at once.
    tones, scale = chords[total][0]
    key = home[total]
    notes.append(("lead", leads[0], _pitch("r", LOWEST[leads[0]], key, tones, scale), total, 0, .9, 1.2))
    notes.append(("bass", mood["bass"][0], _deep(key), total, 0, .9, 1.2))
    for n, note in enumerate([n for n in range(mood["comp"][1]+key, 90) if (n-key) % 12 in tones[:3]][:4]):
        notes.append(("comp", mood["comp"][0], note, total, n*.02, .9, 1.2))
    notes += [("drums", name, None, total, 0, 0, 1.2) for name in ("cymbal", drums[0][0])]
    return notes


# --- Performance ----------------------------------------------------------------------------

def _tone(x, low, order=4):
    f = np.fft.rfftfreq(len(x), 1/RATE)
    return np.fft.irfft(np.fft.rfft(x)/(1+(low/np.maximum(f, 1))**order), len(x))


def _loudness(x):
    """Level while the part is playing, without the deep notes a phone leaves out."""
    size = RATE//5
    x = _tone(x, 200)
    power = np.array([np.mean(x[i:i+size]**2) for i in range(0, max(1, len(x)-size//2), size)])
    return np.sqrt(np.mean(power[power > power.max()*.02])) if power.max() > 0 else 0


def perform(mood, rng, bars, bar, length):
    """Play the notes with small human slips in time and strength. bar is in seconds, length in samples."""
    beats, swing, grid = mood.get("beats", 4), mood["swing"], mood.get("grid", 1)
    beat, cache = bar/beats, {}
    parts = {name: np.zeros(length+2*RATE) for name in BALANCE}
    for part, kind, note, at, inside, held, strength in compose(mood, rng, bars):
        whole, off = divmod(inside, grid)
        off /= grid
        inside = (whole + (2*off*swing if off < .5 else swing + (2*off-1)*(1-swing)))*grid
        slip = .004 if part in ("drums", "bass") else .008
        first = max(0, round((at*bar + inside*beat + min(.02, max(-.02, slip*rng.standard_normal())))*RATE))
        if part == "drums":
            key = kind, int(rng.integers(4))
            if key not in cache:
                x = _hit(kind, rng)
                cache[key] = x/np.abs(x).max()*DRUMS[kind]
        else:
            seconds = round(held*beat/.04)*.04
            key = kind, note, seconds
            if key not in cache:
                x = _note(kind, note, max(.08, seconds), rng)
                size = RATE//25
                cache[key] = x/max(np.sqrt(np.mean(x[i:i+size]**2)) for i in range(0, min(len(x), RATE//2), size))
        x = cache[key][:len(parts[part])-first]
        parts[part][first:first+len(x)] += x*strength*(1+.1*max(-2, min(2, rng.standard_normal())))
    mix = np.zeros(length+2*RATE)
    for name, x in parts.items():
        level = _loudness(x)
        if level:
            mix += x/level*10**(mood.get("balance", BALANCE).get(name, BALANCE[name])/20)
    # A small room holds the parts together.
    n = round(mood["room"]*RATE)
    room = _tone(rng.standard_normal(n), 400)*np.exp(-6*np.arange(n)/n)
    room /= np.sqrt(np.sum(room**2))
    size = len(mix)+n
    wet = np.fft.irfft(np.fft.rfft(mix, size)*np.fft.rfft(room, size), size)[:len(mix)]
    mix = _tone(mix + .28*wet, 110)
    mix /= _loudness(mix)
    return (4*np.tanh(mix/4))[:length]  # Round off the sharpest hits, so none has to be clipped later.


def bed(name, seed, length, plays, tail=TAIL):
    """The tune in the stretches it may play, and silence between them. It picks up on a beat after each stop,
    and always reaches its last chord at the end."""
    mood, rng = MOODS[name], np.random.default_rng(seed)
    beat = 60/mood["bpm"]*rng.uniform(.97, 1.03)
    bar = beat*mood.get("beats", 4)
    sizes = [(b-a)/RATE for a, b in plays]
    tail = min(tail, .35*sizes[-1])
    if len(plays) == 1:  # Stretch the tempo a hair so whole bars fit.
        bars = max(2, 2*round((sizes[0]-tail)/bar/2))
        bar = (sizes[0]-tail)/bars
        beat, starts = bar/mood.get("beats", 4), [0.]
    else:
        starts, now = [], 0.
        for size in sizes[:-1]:
            starts.append(now)
            now = ceil((now+size)/bar-1e-6)*bar
        bars = max(2, 2*ceil((now+sizes[-1]-tail)/bar/2-1e-6))
        starts.append(bars*bar+tail-sizes[-1])
    tune = perform(mood, rng, bars, bar, round((bars*bar+tail)*RATE)+1)
    out = np.zeros(length)
    for n, ((a, b), at) in enumerate(zip(plays, starts)):
        wait = 0 if n == 0 else round((-at % beat)*RATE)  # Come back in on a beat.
        if wait >= b-a:
            wait = 0
        first = round(at*RATE)+wait
        x = tune[first:first+b-a-wait].copy()
        rise, fall = RATE//100 if n else 48, round(.6*tail*RATE) if n == len(plays)-1 else RATE//4
        rise, fall = min(rise, len(x)//4), min(fall, len(x)//2)
        x[:rise] *= np.linspace(0, 1, rise)
        x[-fall:] *= np.linspace(1, 0, fall)
        out[a+wait:a+wait+len(x)] = x
    return out*.1


if __name__ == "__main__":
    task = json.load(sys.stdin)
    sound = bed(task["mood"], task["seed"], task["length"], task["plays"], task["tail"])
    sys.stdout.buffer.write((sound.clip(-1, 1)*32767).round().astype("<i2").tobytes())
