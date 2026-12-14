import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime

MAX_BYTES = 512 * 1024
MAX_TURNS = 150
MAX_TEXT = 2000
DEMO_THRESHOLD = 0.65

@dataclass(frozen=True)
class Turn:
    speaker: str
    text: str
    timestamp: str | None = None


def parse(filename, contents):
    if len(contents) > MAX_BYTES:
        raise ValueError("File exceeds 512 KiB.")
    try:
        raw = contents.decode("utf-8-sig")
        extension = filename.lower().rsplit(".", 1)[-1]
        if extension == "json":
            rows = json.loads(raw)
            if isinstance(rows, dict):
                rows = rows.get("messages")
        elif extension == "csv":
            reader = csv.DictReader(io.StringIO(raw, newline=""), strict=True)
            fields = reader.fieldnames or []
            if len(fields) != len(set(fields)) or not {"speaker", "text"} <= set(fields):
                raise ValueError("CSV requires unique speaker and text columns.")
            rows = list(reader)
            if any(None in row for row in rows):
                raise ValueError("CSV contains more values than columns.")
        elif extension == "txt":
            rows = []
            for number, line in enumerate(raw.splitlines(), 1):
                if not line.strip():
                    continue
                speaker, separator, message = line.partition(":")
                if not separator:
                    raise ValueError(f"Line {number} must use Speaker: message.")
                rows.append({"speaker": speaker, "text": message})
        else:
            raise ValueError("Choose a TXT, CSV, or JSON file.")
    except (UnicodeError, csv.Error, json.JSONDecodeError, RecursionError):
        raise ValueError("File is malformed or is not UTF-8.") from None
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_TURNS:
        raise ValueError(f"Supply between 1 and {MAX_TURNS} ordered messages.")
    turns = []
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Turn {number} must be an object.")
        speaker, message, timestamp = row.get("speaker"), row.get("text"), row.get("timestamp")
        if not isinstance(speaker, str) or not 1 <= len(speaker.strip()) <= 100:
            raise ValueError(f"Turn {number} requires a speaker of 1–100 characters.")
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= MAX_TEXT:
            raise ValueError(f"Turn {number} requires text of 1–{MAX_TEXT} characters.")
        if timestamp not in (None, ""):
            try:
                if not isinstance(timestamp, str) or len(timestamp) > 40 or "T" not in timestamp:
                    raise ValueError
                datetime.fromisoformat(timestamp)
            except ValueError:
                raise ValueError(f"Turn {number} requires an ISO 8601 timestamp.") from None
        turns.append(Turn(speaker.strip(), message.strip(), timestamp or None))
    return turns


INDICATORS = {
    "Secrecy language": re.compile(r"\b(?:keep (?:this|it) a secret|don['’]t tell anyone)\b", re.I),
    "Private channel request": re.compile(r"\b(?:move to a private chat|switch to private messages)\b", re.I),
    "Boundary pressure": re.compile(r"\b(?:you owe me|prove you trust me)\b", re.I),
}

class Demo:
    version = "demo-rules-2"
    mode = "synthetic demo"
    threshold = DEMO_THRESHOLD

    def __call__(self, prefix):
        categories = self.indicators(prefix)
        return min(0.95, 0.05 + 0.3 * len(categories))

    def indicators(self, prefix):
        latest = prefix[-1]
        labels = [label for label, pattern in INDICATORS.items() if pattern.search(latest.text)]
        if re.search(r"\b(?:after|when|once) (?:your |the |my )?parents (?:have |had )?(?:left|leave|go out)\b", latest.text, re.I):
            recent = [turn.text for turn in prefix[-4:] if turn.speaker == latest.speaker]
            if re.search(r"\bi (?:will|can) (?:come (?:home|over)|visit)\b", " ".join(recent), re.I):
                labels.extend(["Proposed visit", "Visit timed to parental absence"])
        return labels


TONE_CUES = {
    "Concern": re.compile(r"\b(?:worried|scared|afraid|uncomfortable|nervous)\b", re.I),
    "Frustration": re.compile(r"\b(?:angry|annoyed|frustrated|fed up)\b", re.I),
    "Sadness": re.compile(r"\b(?:sad|upset|lonely|heartbroken)\b", re.I),
    "Positive tone": re.compile(r"\b(?:happy|excited|glad|grateful|thank you)\b", re.I),
    "Reassurance": re.compile(r"\b(?:don't worry|do not worry|it's okay|i understand)\b", re.I),
}


def analyze(turns, model):
    timeline = []
    speakers = {}
    links = {}
    if hasattr(model, "review_scores"):
        scores, links = model.review_scores(turns)
    elif hasattr(model, "scores"):
        scores = model.scores(turns)
    else:
        scores = [model(turns[:index]) for index in range(1, len(turns) + 1)]
    for index, (turn, score) in enumerate(zip(turns, scores, strict=True), 1):
        alias = speakers.setdefault(turn.speaker, f"Speaker {len(speakers) + 1}")
        timeline.append({
            "turn": index, "speaker": alias, "score": score, "alert": score >= model.threshold,
            "stage": "Stage unavailable",
            "tone": [label for label, pattern in TONE_CUES.items() if pattern.search(turn.text)],
            "related_turns": links.get(index - 1, []),
            "indicators": model.indicators(turns[:index]) if isinstance(model, Demo) else
                [label for label, pattern in INDICATORS.items() if pattern.search(turn.text)],
        })
    return {
        "mode": model.mode, "model_version": model.version, "threshold": model.threshold,
        "message_count": len(timeline), "overall_score": max(row["score"] for row in timeline),
        "first_alert": next((row["turn"] for row in timeline if row["alert"]), None), "timeline": timeline,
    }
