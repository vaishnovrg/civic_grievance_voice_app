import os
import re
import unicodedata
from typing import Any, TypedDict

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.graph import END, START, StateGraph

WELCOME = "வணக்கம்! நம்மVoice-க்கு வரவேற்கிறோம். உங்கள் பகுதியில் உள்ள பிரச்சினைகளைப் பற்றி என்னிடம் பேசலாம். நான் உதவுகிறேன்."
UNCLEAR = "மன்னிக்கவும், உங்கள் குரல் தெளிவாகக் கேட்கவில்லை. மீண்டும் சொல்ல முடியுமா?"

CATEGORIES = {
    "water": {
        "label": "குடிநீர் பற்றாக்குறை",
        "department": "Chennai Metropolitan Water Supply and Sewerage Board (CMWSSB)",
        "words": ["தண்ணி", "தண்ணீர்", "குடிநீர்", "water", "thanni", "thanneer", "kudineer"],
    },
    "garbage": {
        "label": "குப்பை தேக்கம்",
        "department": "Greater Chennai Corporation - Solid Waste Management",
        "words": ["குப்பை", "garbage", "rubbish", "kuppai", "waste"],
    },
    "sewage": {
        "label": "கழிவுநீர் / சாக்கடை",
        "department": "CMWSSB (sewerage) / GCC (storm-water drains): staff triage required",
        "words": ["சாக்கடை", "கழிவுநீர்", "வடிகால்", "sewage", "drain", "sakkadai", "saakkadai"],
    },
    "road": {
        "label": "சாலை சேதம்",
        "department": "Greater Chennai Corporation - Roads (ownership requires staff verification)",
        "words": ["சாலை", "குழி", "road", "pothole", "roadu", "salai"],
    },
    "streetlight": {
        "label": "தெருவிளக்கு பழுது",
        "department": "Greater Chennai Corporation - Electrical",
        "words": ["தெருவிளக்கு", "தெரு விளக்கு", "street light", "streetlight", "theru vilakku"],
    },
}

# This is a demo locality directory, not address/geospatial validation.
LOCALITIES = {
    "adyar": ("அடையாறு", ["adyar", "adayar", "அடையாறு"]),
    "anna-nagar": ("அண்ணா நகர்", ["anna nagar", "annanagar", "அண்ணா நகர்", "அண்ணாநகர்"]),
    "t-nagar": ("தி. நகர்", ["t nagar", "t. nagar", "tnagar", "தி நகர்", "தி. நகர்", "தியாகராய நகர்"]),
    "velachery": ("வேளச்சேரி", ["velachery", "velacheri", "வேளச்சேரி"]),
    "mylapore": ("மயிலாப்பூர்", ["mylapore", "மயிலாப்பூர்"]),
    "tambaram": ("தாம்பரம்", ["tambaram", "தாம்பரம்"]),
    "perambur": ("பெரம்பூர்", ["perambur", "பெரம்பூர்"]),
    "royapuram": ("ராயபுரம்", ["royapuram", "ராயபுரம்"]),
    "thiruvanmiyur": ("திருவான்மியூர்", ["thiruvanmiyur", "tiruvanmiyur", "திருவான்மியூர்"]),
    "sholinganallur": ("சோழிங்கநல்லூர்", ["sholinganallur", "சோழிங்கநல்லூர்"]),
}
# Tambaram is outside the Chennai-city demo's jurisdiction.
SUPPORTED_LOCALITIES = {key: value for key, value in LOCALITIES.items() if key != "tambaram"}
URGENCIES = {"normal": "சாதாரணம்", "urgent": "அவசரம்"}
STATUSES = {
    "registered": "பதிவு செய்யப்பட்டது",
    "assigned": "பொறுப்பாளர் நியமிக்கப்பட்டார்",
    "in_progress": "பணி நடைபெறுகிறது",
    "resolved": "தீர்க்கப்பட்டது",
}
QUESTIONS = {
    "category": "என்ன பிரச்சினை? குடிநீர், குப்பை, சாக்கடை, சாலை அல்லது தெருவிளக்கு என்று சொல்லுங்கள்.",
    "locality": "சென்னையில் உங்கள் பகுதி பெயர் என்ன? கீழே உள்ள பகுதிகளில் ஒன்றைத் தேர்ந்தெடுக்கலாம்.",
    "street": "உங்கள் தெருவின் பெயர் மற்றும் தேவையான முகவரி விவரத்தைச் சொல்லுங்கள். தனிப்பட்ட தகவல்களைத் தவிர்க்கவும்.",
    "landmark": "அருகில் உள்ள பொது அடையாளம் என்ன? தெரியாவிட்டால் 'தெரியவில்லை' என்று சொல்லுங்கள்.",
    "duration": "எத்தனை நாட்களாக இந்தப் பிரச்சினை உள்ளது? உதாரணம்: 'மூன்று நாட்கள்'.",
    "urgency": "இது சாதாரண புகாரா அல்லது அவசரமானதா? 'சாதாரணம்' அல்லது 'அவசரம்' என்று சொல்லுங்கள். உயிருக்கு ஆபத்து என்றால் 112 அழைக்கவும்.",
}


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).strip(" .,!?:;\"'")


def has_phrase(text: str, phrase: str) -> bool:
    if phrase.isascii():
        return re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", text) is not None
    return phrase in text


def matching_categories(text: str) -> list[str]:
    normalized = normalize(text)
    if normalized in CATEGORIES:
        return [normalized]
    return [
        key for key, data in CATEGORIES.items()
        if any(has_phrase(normalized, word) for word in data["words"])
    ]


def parse_locality(text: str) -> str | None:
    normalized = normalize(text)
    if normalized in LOCALITIES:
        return normalized
    matches = [
        key for key, (_, aliases) in LOCALITIES.items()
        if any(has_phrase(normalized, alias) for alias in aliases)
    ]
    return matches[0] if len(matches) == 1 else None


def parse_duration(text: str) -> str | None:
    normalized = normalize(text)
    numbers = ("ஒரு", "இரண்டு", "மூன்று", "மூணு", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது", "பத்து",
               "one", "two", "three", "four", "five", "oru", "rendu", "moonu", "naalu")
    pattern = (
        r"(?<!\w)(?:\d+|" + "|".join(numbers) + r")\s*"
        r"(?:days?|weeks?|months?|hours?|நாட்கள்|நாளாக|நாளா|நாள்|நாலா|வாரங்கள்|வாரம்|மாதங்கள்|மாதம்|மணி நேரம்|மணி|naala|naal)"
    )
    match = re.search(pattern, normalized)
    if match:
        return match.group()
    if normalized in ("today", "இன்று", "இன்னைக்கு", "நேற்று", "நேத்துல இருந்து", "yesterday", "தெரியவில்லை"):
        return text.strip()
    return None


class Turn(TypedDict):
    state: dict[str, Any]
    text: str
    reply: str
    action: str


def summary(draft: dict[str, Any]) -> str:
    return (
        f"பிரச்சினை: {CATEGORIES[draft['category']]['label']}. "
        f"பகுதி: {LOCALITIES[draft['locality']][0]}. "
        f"தெரு: {draft['street']}. அடையாளம்: {draft['landmark']}. "
        f"காலம்: {draft['duration']}. முக்கியத்துவம்: {URGENCIES[draft['urgency']]}. "
        "தெரு முகவரி குடிமகன் அளித்தது; பணியாளர் சரிபார்ப்பு தேவை. "
        "இது அரசு பதிவு அல்ல; செயல்விளக்கப் பதிவு மட்டுமே."
    )


def advance(turn: Turn) -> Turn:
    state = dict(turn["state"])
    draft = dict(state.get("draft", {}))
    stage = state.get("stage", "category")
    text = turn["text"].strip()
    normalized = normalize(text)
    action = "none"
    reply = ""
    if normalized in ("cancel", "ரத்து", "ரத்து செய்"):
        return {"state": {"stage": "category", "draft": {}}, "text": text,
                "reply": "வரைவு ரத்து செய்யப்பட்டது. " + QUESTIONS["category"], "action": "none"}
    if stage == "complete":
        return {"state": state, "text": text, "reply": "புகார் ஏற்கனவே பதிவு செய்யப்பட்டது. புதிய புகாருக்கு 'புதிய புகார்' பொத்தானை அழுத்துங்கள்.", "action": "none"}
    if stage not in ("category", "review") and normalized == state.get("last_input"):
        return {"state": state, "text": text,
        "reply": "உங்கள் முந்தைய பதில் உள்ளது. " + QUESTIONS[stage], "action": "none"}
    if stage == "review":
        if normalized in ("ஆம்", "ஆமாம்", "சரி", "yes", "confirm", "aam", "aama", "seri"):
            action = "register"
            reply = ""
        elif normalized in ("இல்லை", "no", "மாற்று", "திருத்து", "edit"):
            state = {"stage": "category", "draft": {}}
            reply = "பதிவு செய்யவில்லை. விவரங்களை மீண்டும் பெறுகிறேன். " + QUESTIONS["category"]
        else:
            reply = "பதிவு செய்ய 'ஆம்' அல்லது திருத்த 'இல்லை' என்று மட்டும் சொல்லுங்கள்."
        return {"state": state, "text": text, "reply": reply, "action": action}
    if not any(char.isalnum() for char in text):
        reply = UNCLEAR
    elif stage == "category":
        matches = matching_categories(text)
        if len(matches) != 1:
            reply = ("ஒரு நேரத்தில் ஒரு பிரச்சினையை மட்டும் தெரிவிக்கவும். " if len(matches) > 1 else "பிரச்சினையை அடையாளம் காண முடியவில்லை. ") + QUESTIONS["category"]
        else:
            draft["category"] = matches[0]
            duration = parse_duration(text)
            if duration:
                draft["duration"] = duration
            stage = "locality"
    elif stage == "locality":
        locality = parse_locality(text)
        if locality in SUPPORTED_LOCALITIES:
            draft["locality"] = locality
            stage = "street"
        else:
            reply = "இந்த செயல்விளக்கத்தில் பட்டியலிலுள்ள சென்னை பகுதிகளை மட்டுமே சரிபார்க்க முடியும். " + QUESTIONS["locality"]
    elif stage in ("street", "landmark"):
        if len(text) < 3 or len(text) > 200:
            reply = "3 முதல் 200 எழுத்துகளுக்குள் விவரத்தைச் சொல்லுங்கள். " + QUESTIONS[stage]
        else:
            draft[stage] = text
            stage = ("urgency" if "duration" in draft else "duration") if stage == "landmark" else "landmark"
    elif stage == "duration":
        duration = parse_duration(text)
        if duration:
            draft["duration"] = duration
            stage = "urgency"
        else:
            reply = "கால அளவைப் புரிந்துகொள்ள முடியவில்லை. " + QUESTIONS["duration"]
    elif stage == "urgency":
        if normalized in ("normal", "சாதாரணம்", "சாதாரண", "saadharanam"):
            draft["urgency"] = "normal"
            stage = "review"
        elif normalized in ("urgent", "அவசரம்", "அவசரமானது", "avasaram"):
            draft["urgency"] = "urgent"
            stage = "review"
        else:
            reply = QUESTIONS["urgency"]
    state = {"stage": stage, "draft": draft, "last_input": normalized}
    if not reply:
        if stage == "review":
            reply = summary(draft)
            action = "review"
        else:
            reply = QUESTIONS[stage]
    return {"state": state, "text": text, "reply": reply, "action": action}


builder = StateGraph(Turn)
builder.add_node("guided_conversation", advance)
builder.add_edge(START, "guided_conversation")
builder.add_edge("guided_conversation", END)
conversation = builder.compile()
