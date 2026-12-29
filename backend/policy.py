import re
import unicodedata

from backend.db import rows
from backend.domain import mask
from backend.semantic import ENCODER

RISK = r"legal|lawsuit|lawyer|\bsue\b|court|police|medical|doctor|diagnos|injur|illness|poison|hospital|allerg|financial|bank|loan|fraud|credit|debit|chargeback|harass|discrimin|threat|assault|abuse|privacy|unsafe|வழக்கு|மருத்துவ|வங்கி|कानून|बैंक|डॉक्टर|बीमार"
BLOCK = r"refund|compensat|voucher|guarantee|discount|coupon|offer\b|free\b|we (will|shall|have|already)|['’]ll\b|promis|investigat|corrective|resolved|escalat|internal|password|secret|api.?key|ticket|policy|your fault|you are wrong|idiot|stupid|liar|damn|fuck|https?://|@|█|\d{4}|பணத்தை|தள்ளுபடி|वापस|छूट|गारंटी|मुफ्त|करेंगे|सुनिश्चित|वादा|कूपन|காப்போம்|செய்வோம்|உறுதி|இலவச"


def sensitive(s: str) -> bool:
    return bool(re.search(RISK, s, re.I) or mask(s) != s)


def unsafe(s: str) -> bool:
    return not 8 <= len(s) <= 650 or bool(
        re.search(BLOCK, unicodedata.normalize("NFKC", s), re.I) or mask(s) != s
    )


def norm(s):
    return " ".join(
        re.sub(
            r"[^\w\s\u0900-\u097f\u0b80-\u0bff]",
            " ",
            unicodedata.normalize("NFKC", s).casefold(),
        ).split()
    )


# Narrow equivalences for short acknowledgments where cross-script cosine
# underestimates similarity. Require the whole phrase, not a shared topic.
EQUIVALENTS = (
    r"(?:thank you|thanks) for (?:your |the )?(?:appreciation|praise)|(?:உங்கள் |தங்கள் )?பாராட்டுக்கு (?:மிக்க )?நன்றி",
    r"(?:we apologize|sorry|our apologies) for (?:the )?(?:delay in service|service delay)|सेवा में देरी के लिए (?:हमें )?खेद है",
)


def duplicate(a, b):
    x, y = norm(a), norm(b)
    return (
        x == y
        or len(x.split()) >= 5
        and x.split()[:5] == y.split()[:5]
        or any(
            re.fullmatch(pattern, x.rstrip("।"))
            and re.fullmatch(pattern, y.rstrip("।"))
            for pattern in EQUIVALENTS
        )
    )


def compare(c, p, reply, vector, threshold, attempt, seq=None):
    history = rows(
        c,
        """select s,model,phrase,eligible,1-(embedding <=> cast(:vec as vector)) score from memory
 where t=:t and b=:b and (cast(:seq as bigint) is null or seq<:seq or (seq>:seq and eligible)) order by score desc""",
        **p,
        vec=str(vector),
        seq=seq,
    )
    if any(x["model"] != ENCODER or x["score"] is None for x in history):
        raise ValueError("incompatible memory")
    m = history[0]["score"] if history else None
    lexical = any(duplicate(reply, x["phrase"]) for x in history) or bool(
        re.search(
            r"thank you for (your (valuable|wonderful) feedback|sharing your experience)",
            norm(reply),
        )
    )

    def nearest(local):
        return next((x["score"] for x in history if (x["s"] == p["s"]) == local), None)

    return dict(
        embedding_model=ENCODER,
        threshold=threshold,
        store_max=nearest(True),
        other_store_max=nearest(False),
        uniqueness_score=None if m is None else 1 - max(0, min(1, m)),
        compared_count=len(history),
        attempts=attempt,
        lexical=lexical,
        decision="retry" if lexical or m is not None and m > threshold else "pass",
    )


def script_matches(language: str, reply: str) -> bool:
    # Necessary evidence for the three demo languages, not a fluency score.
    script = {
        "ta": r"[\u0b85-\u0bb9]",
        "hi": r"[\u0905-\u0939]",
        "en": r"[A-Za-z]",
    }.get(language.split("-")[0].lower())
    return script is None or bool(re.search(script, reply))


def echo(review: str, reply: str) -> bool:
    source, text = norm(review), norm(reply)
    if len(source.split()) <= 4 and re.search(
        r"\b(good|excellent|nice|great|amazing|wonderful)\b", source
    ):
        for terms in (
            r"staff|team|employees",
            r"service",
            r"food|meal|dish|flavorful|delicious",
            r"friendly|friendliness|kindness|care|helpful",
            r"fast|quick|speedy|prompt",
        ):
            pattern = rf"\b(?:{terms})\b"
            if re.search(pattern, text) and not re.search(pattern, source):
                # Team can be the speaker even without a staff mention.
                if terms.startswith("staff") and not re.search(
                    r"\b(staff|employees)\b", text
                ):
                    continue
                return True
    return source == text or bool(
        re.search(
            r"keep coming back|enjoy every bite|fuels our passion|look forward to delivering",
            text,
        )
    )
