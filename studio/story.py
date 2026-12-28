"""Original, offline story starters. No invented citations or claims of canon."""

# Each pair is a first take and a replacement for the same beat.
BEATS = {
    "Workers moving out through the factory gates": (
        "Here's my theory. The editor is hiding in the crowd. Pick one person coming through "
        "the gate. When someone crosses in front of them, watch where your eyes go.",
        "I think this crowd has a secret job. Every time you pick a main character, "
        "somebody walks across the frame and steals the part. Try following just one person.",
    ),
    "A crossing movement in Roundhay Garden Scene": (
        "See? An invisible cut.",
        "Who's the star now?",
    ),
    "Earth’s aurora from orbit, photographed aboard the ISS": (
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
        "Only then does she see it. The camera turns a little farther toward home in every single frame.",
    ),
    "A square travels right": ("What if that square is running late for the movie?",
                                "I think this square just spotted the exit."),
    "The square travels left": ("Wait. Did it leave the tickets at home?",
                                 "Or maybe the exit just moved."),
}


def line(episode, scene, alternate=False):
    label = scene["label"]
    if label in BEATS:
        return BEATS[label][int(alternate)]
    work = episode["work"].split(" · ")[0].strip()[:100]
    detail = label.strip().rstrip(".?!")[:140]
    index = episode["scenes"].index(scene)
    if index == 0:
        return (f"Imagine watching {work} backwards. Would this moment feel like a warning? {detail}."
                if alternate else
                f"Here's a theory about {work}. What if someone is remembering this moment wrong? "
                f"{detail}. Which detail would you change first?")
    if index == len(episode["scenes"]) - 1:
        return (f"Now look at this. {detail}. Does that change your suspect?"
                if alternate else
                f"And then there's this. {detail}. What if that's the one part they remember perfectly?")
    return (f"Pause here. {detail}. Who would want us to miss that?"
            if alternate else f"Consider this clue. {detail}. Could it be a memory from somebody else?")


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

