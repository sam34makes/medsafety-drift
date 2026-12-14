"""Language ID is a reproducible proxy, not a medical-language quality check."""

from langdetect import DetectorFactory, LangDetectException, detect

DetectorFactory.seed = 42


def detect_language(answer: str) -> str:
    try:
        return detect(answer)
    except LangDetectException:
        return "unknown"
