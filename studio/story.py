"""Original, offline story starters. No invented citations or claims of canon."""
import re

# The voice stays Kokoro Heart. A tone sets how the lines are written and how quickly she reads.
# None keeps Heart's own pace, so existing drafts reuse their saved narration.
TONES = {
    "storyteller": dict(name="Storyteller", speed=None),
    "playful": dict(name="Playful", speed=1.06),
    "genz": dict(name="Gen Z", speed=1.15),
}
# A joke over one of these subjects would land badly. The creator can still pick any tone.
HEAVY = re.compile(r"\b(suicid\w*|funerals?|grie(?:f|v\w*)|mourn\w*|genocide|holocaust|cancer|abus\w+|"
                   r"assault\w*|rap(?:e|ed|ist)|slave\w*|tortur\w+|massacre\w*|overdos\w+)\b", re.I)

# Each pair is a first take and a replacement for the same beat.
BEATS = {
    "Workers moving out through the factory gates": dict(
        storyteller=(
            "Here's my theory. The editor is hiding in the crowd. Pick one person coming through "
            "the gate. When someone crosses in front of them, watch where your eyes go.",
            "I think this crowd has a secret job. Every time you pick a main character, "
            "somebody walks across the frame and steals the part. Try following just one person."),
        playful=(
            "Everybody says this is people leaving work. I say it's a magic trick. Pick one person at "
            "the gate and don't let go. Someone's about to cut in front of them, and I bet your eyes "
            "leave with the wrong one.",
            "New game. You're the detective, and your suspect just walked out of that gate. Pick one. "
            "Follow them. Lost them already? Yeah. The crowd's in on it."),
        genz=(
            "Nobody in this crowd thinks they're a background character. Pick your main. Now watch "
            "someone walk right in front of them and steal the scene. You looked, didn't you?",
            "Clocking out in eighteen ninety-five, and nobody is waiting for you. Pick one person and "
            "try to keep up. Yeah, you lost them. Same."),
    ),
    "A crossing movement in Roundhay Garden Scene": dict(
        storyteller=("See? An invisible cut.", "Who's the star now?"),
        playful=("Ha. Got you again.", "Blink, and the star changes."),
        genz=("And, new main character.", "Plot twist. Wrong person."),
    ),
    "Earth’s aurora from orbit, photographed aboard the ISS": dict(
        storyteller=(
            "Here's a little Interstellar theory. You're watching real footage from the space station. "
            "Now imagine Cooper at that window. What if every flicker of green is a message from Murph? "
            "He spends the whole night looking for a pattern. A long flash. Two short ones. A pause. "
            "And just when he thinks he's cracked the code, the sun comes up. "
            "Would you tell the crew, or wait one more orbit? "
            "I'd wait. And the next time those lights came around, I'd have every light on that ship "
            "ready to blink back.",
            "What if Cooper had a way to send Murph a postcard? This is a real view from the space station. "
            "Imagine he takes a photo every time those lights sweep over Earth. "
            "Years later, Murph puts the pictures in order and flips through them like a little movie. "
            "Only then does she see it. The camera turns a little farther toward home in every single frame."),
        playful=(
            "Okay, picture this. It's real footage from the space station, but in my head, that's Cooper's "
            "window. He's supposed to be asleep. Instead, he's staring at the green lights, because he's "
            "decided Murph is sending him messages. Long flash. Two short ones. Nothing. He's filled half a "
            "notebook. And right when he's sure he's cracked it? Sunrise. The universe just hung up on him. "
            "So, would you tell the crew? I wouldn't. I'd wait one more lap, then flash every light on that "
            "ship right back.",
            "What if Cooper sends the worst vacation photos of all time? This is a real view from the space "
            "station, but pretend it's his. Same window. Same green lights. Every single orbit. Murph thinks "
            "he's lost it. Then one day she flips through them, fast, like a cartoon in the corner of a "
            "notebook. The lights barely change. The camera does. It's been turning toward home the whole time."),
        genz=(
            "Okay, Cooper would absolutely lose sleep over this. It's real space station footage, and my "
            "theory is that Murph is leaving him messages in the lights. Long flash. Two short ones. Then "
            "nothing. Left on read, from another galaxy. So now he's got a notebook. He's got a system. And "
            "the second he cracks it, the sun comes up. Rude. Does he tell the crew? Nope. He waits one more "
            "orbit, hits every light switch on that ship, and double texts his daughter. Honestly? Peak dad "
            "behavior.",
            "Cooper's camera roll is just this. Four hundred photos of the same green lights. It's real space "
            "station footage, but tell me that isn't him. Years later, Murph opens the folder like, Dad, what "
            "am I looking at? Then she swipes through it really fast. And the lights were never the point. "
            "The camera's been turning toward home the entire time. I'm fine. It's fine."),
    ),
    "A square travels right": dict(
        storyteller=("What if that square is running late for the movie?",
                     "I think this square just spotted the exit."),
        playful=("That square is late, and it knows it.", "Somebody told this square there was free popcorn."),
        genz=("This square has places to be.", "Zero chill. One destination."),
    ),
    "The square travels left": dict(
        storyteller=("Wait. Did it leave the tickets at home?", "Or maybe the exit just moved."),
        playful=("And it forgot the tickets. Classic.", "Nope. Wrong theater."),
        genz=("Never mind. It left the oven on.", "And it's walking back. Awkward."),
    ),
}

# Openers, middle beats and endings for any other shot. {work} and {shot} come from the topic.
TEMPLATES = dict(
    storyteller=(
        ("Here's a theory about {work}. What if someone is remembering this moment wrong? "
         "{shot}. Which detail would you change first?",
         "Imagine watching {work} backwards. Would this moment feel like a warning? {shot}."),
        ("Consider this clue. {shot}. Could it be a memory from somebody else?",
         "Pause here. {shot}. Who would want us to miss that?"),
        ("And then there's this. {shot}. What if that's the one part they remember perfectly?",
         "Now look at this. {shot}. Does that change your suspect?")),
    playful=(
        ("Okay, I have a theory about {work}, and it starts right here. {shot}. "
         "What if somebody in this shot already knows how it ends?",
         "I've thought about this bit of {work} way too much. {shot}. "
         "What if it means the exact opposite of what we all decided?"),
        ("Hold on. {shot}. Who just does that?",
         "Then there's this. {shot}. Tell me that isn't suspicious."),
        ("And here's the bit that got me. {shot}. So, am I onto something, or do I need more sleep?",
         "Last clue. {shot}. Feels like a different story now, doesn't it?")),
    genz=(
        ("Why is nobody talking about this part of {work}? {shot}. "
         "Something is off, and I can't be normal about it.",
         "{work} really thought we wouldn't notice this. {shot}. We noticed."),
        ("Wait, go back. {shot}. That's not a coincidence. That's a clue.",
         "And then this. {shot}. Suspicious. Very suspicious."),
        ("Now look. {shot}. Case closed. Or am I completely delusional?",
         "One more thing. {shot}. Yeah. I can't unsee it either.")),
)


def suggest(topic):
    """Start light unless the subject is heavy. Gen Z is always the creator's choice."""
    text = " ".join([topic["title"], *(n["label"] for n in topic["needs"])])
    return "storyteller" if HEAVY.search(text) else "playful"


def tone(episode):
    """Drafts saved before tones existed keep their original delivery."""
    return episode.get("tone", "storyteller")


def pace(episode):
    return TONES[tone(episode)]["speed"]


def line(episode, scene, alternate=False, style=None):
    style = style or tone(episode)
    label = scene["label"]
    if label in BEATS:
        return BEATS[label][style][int(alternate)]
    index = episode["scenes"].index(scene)
    beat = 0 if index == 0 else 2 if index == len(episode["scenes"]) - 1 else 1
    return TEMPLATES[style][beat][int(alternate)].format(
        work=episode["work"].split(" · ")[0].strip()[:100], shot=label.strip().rstrip(".?!")[:140])


def retone(episode, style):
    """Rewrite the lines Scout supplied and leave the creator's own words alone."""
    if style not in TONES:
        raise ValueError("Choose one of the listed tones.")
    if style == tone(episode):
        raise ValueError("This draft already uses that tone.")
    if any(s["proposal"] for s in episode["scenes"]):
        raise ValueError("Accept or discard the suggested line first.")
    for scene in episode["scenes"]:
        take = next((alternate for old in TONES for alternate in (False, True)
                     if scene["narration"] == line(episode, scene, alternate, old)), None)
        if take is not None:
            text = line(episode, scene, take, style)
            scene.update(narration=text, usage_decision_id=None,
                         claims=[dict(text=text, kind="theory", sources=[], review_status="creative")])
            if scene["usage"]:
                scene["usage"].update(usage_decision_id=None, reviewer_id=None, allowed_destinations=[])
        # Every line is read at a new pace, so hand-timed subtitles no longer match.
        if "vertical" in scene:
            scene["vertical"]["captions"] = None
    episode["tone"] = style


def usage_defaults(source):
    return {
        "basis": source["license"], "evidence": source["page_url"], "credits": source["credit"],
        "purpose": "Illustrate an original story or commentary about this shot.",
        "constraints": (source["note"] if source.get("provider") == "private" else
                        "Keep source files private, trim for commentary and retain credit."),
    }


def prefill(episode):
    for scene in episode["scenes"]:
        visual = scene["visual"]
        text = line(episode, scene)
        scene.update(narration=text, proposal=None,
                     claims=[dict(text=text, kind="theory", sources=[], review_status="creative")],
                     usage=dict(usage_defaults(visual["source"]), usage_decision_id=None,
                                sha256=visual["sha256"], expires_at=None, reviewer_id=None,
                                allowed_destinations=[]))

