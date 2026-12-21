import re
import unicodedata

from langdetect import DetectorFactory, LangDetectException, detect_langs

DetectorFactory.seed = 0


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\x00", "")
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def language(text: str) -> str:
    if len(re.findall(r"[^\W\d_]", text)) < 50:
        return "unknown"
    try:
        best = detect_langs(text)[0]
    except LangDetectException:
        return "unknown"
    return best.lang if best.prob >= 0.8 else "unknown"
