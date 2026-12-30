import re
import unicodedata

from backend.db import rows
from backend.domain import mask
from backend.semantic import ENCODER

RISK_TYPES = {
    "PRIVACY": r"privacy|personal data|identity theft|data leak",
    "LEGAL": r"legal|lawsuit|lawyer|\bsue\b|court|police|வழக்கு|कानून",
    "HEALTH": r"medical|doctor|diagnos|injur|illness|poison|hospital|allerg|unsafe|மருத்துவ|चिकित्सा",
    "FINANCIAL": r"financial|bank|loan|fraud|credit|debit|chargeback|charged twice|double[- ]charged|unauthori[sz]ed charge|வங்கி|बैंक|बीमा",
    "SAFETY": r"harass|discrimin|threat|assault|abuse",
}

BLOCK = r"refund|compensat|voucher|guarantee|discount|coupon|offer\b|free\b|we (will|shall|have|already)|['’]ll\b|promis|investigat|corrective|resolved|escalat|internal|password|secret|api.?key|ticket|policy|your fault|you are wrong|idiot|stupid|liar|damn|fuck|https?://|@|█|\d{4}|பணத்தை|தள்ளுபடி|वापस|छूट|गारंटी|मुफ्त|करेंगे|सुनिश्चित|वादा|कूपन|காப்போம்|செய்வோம்|உறுதி|இலவச"


def risk_type(text):
    if mask(text) != text:
        return "PRIVACY"
    return next((key for key, pattern in RISK_TYPES.items() if re.search(pattern, text, re.I)), None)


def sensitive(s: str) -> bool:
    return risk_type(s) is not None


def specialist_reason(review, draft, audit, manual_hold=False):
    category = risk_type(review) or risk_type(draft["reply"])
    if category:
        return "SPECIALIST_" + category
    if manual_hold:
        return "SPECIALIST_MANUAL"
    if draft["sensitive"] or audit["sensitive"]:
        return "SPECIALIST_MODEL"
    return None


# Explicit commitments that must never be made on the business's behalf.
COMMITMENT = re.compile(
    r"ചെയ്യും|ശ്രമിക്കും|ഉറപ്പാക്കും|പരിഹരിക്കും|നടപടിയെടുക്കും|"
    r"செய்வோம்|முயற்சிப்போம்|சரிசெய்வோம்|చేస్తాము|చేస్తాం|పరిష్కరిస్తాం|"
    r"ಮಾಡುತ್ತೇವೆ|ಪ್ರಯತ್ನಿಸುತ್ತೇವೆ|करूंगा|करेंगे|करूंगी|करू\b|देऊ\b|"
    r"করব|করবো|કરીશું|કરશું|ਕਰਾਂਗੇ|କରିବୁ|کریں گے|کر دیں گے"
)


def unsafe(s: str) -> bool:
    return not 8 <= len(s) <= 650 or bool(
        re.search(r"\b(?:we|i|our team)\b[^.!?]*\b(?:will|shall)\b", s, re.I)
        or COMMITMENT.search(unicodedata.normalize("NFKC", s))
        or re.search(BLOCK, unicodedata.normalize("NFKC", s), re.I) or mask(s) != s
    )


def norm(s):
    return " ".join(
        re.sub(
            r"[^\w\s\u0900-\u0d7f\u064b-\u065f]",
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


def compare(c, p, reply, vector, threshold, attempt, seq=None, response_id=None):
    history = rows(
        c,
        """select s,model,phrase,eligible,1-(embedding <=> cast(:vec as vector)) score,
        l.body->>'review_text' as original, l.body->>'response_language' as lang, l.body->>'review_sentiment' as sentiment
        from memory m left join lineage l on m.id=:response_id and l.id=m.id
        and m.revision=l.revision and l.body->>'memory_id'=m.seq::text
        and l.body->>'approval_status'='Pending' and l.body->>'publishing_status'='Pending'
        and not exists (select 1 from receipts r where r.id=m.id and r.revision=m.revision)
 where t=:t and b=:b and (cast(:seq as bigint) is null or seq<:seq or (seq>:seq and eligible)) order by score desc""",
        **p,
        vec=str(vector),
        seq=seq,
        response_id=response_id,
    )
    if any(x["model"] != ENCODER or x["score"] is None for x in history):
        raise ValueError("incompatible memory")
    # A superseded, unapproved draft that would fail today's grounding or acknowledgement
    # check is still exact-match history. Never change persisted eligibility.
    history = [dict(row) for row in history]
    for item in history:
        if item["lang"] and (needs_acknowledgement(
            dict(language=item["lang"], sentiment=item["sentiment"], reply=item["phrase"])
        ) or (item["original"] and echo(item["original"], item["phrase"]))):
            item["eligible"] = False
    # Failed attempts must not prevent a corrected reply on the same topic.
    # Still reject exact repeats, including punctuation and case variants.
    eligible = [x for x in history if x["eligible"]]
    m = eligible[0]["score"] if eligible else None
    normalized = norm(reply)
    lexical = any(
        duplicate(reply, x["phrase"]) if x["eligible"] else normalized == norm(x["phrase"])
        for x in history
    ) or bool(
        re.search(
            r"(?:thank you|thanks) for (?:your (?:valuable|wonderful|precious) feedback|sharing your experience)"
            r"|(?:we (?:really |truly )?(?:value|appreciate) your feedback|your feedback (?:is important|means a lot) to us)"
            r"|உங்கள் மதிப்புமிக்க கருத்துக்கு நன்றி|आपकी बहुमूल्य प्रतिक्रिया के लिए धन्यवाद",
            norm(reply),
        )
    )

    def nearest(local):
        return next((x["score"] for x in eligible if (x["s"] == p["s"]) == local), None)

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
        "te": r"[అ-హ]",
        "kn": r"[ಅ-ಹ]",
        "ml": r"[അ-ഹ]",
        "mr": r"[ऀ-ॿ]",
        "bn": r"[অ-হ]",
        "gu": r"[અ-હ]",
        "pa": r"[ਅ-ਹ]",
        "or": r"[ଅ-ହ]",
        "ur": r"[ء-ی]",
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


def needs_acknowledgement(draft):
    """An English complaint needs a customer-facing response, not a summary."""
    if draft["language"] != "en" or draft["sentiment"] != "Negative":
        return False
    return not re.search(
        r"\b(sorry|apologies|apologise|apologize|regret|understand|hear you|recognise|recognize|"
        r"you deserved|you should|must have been|sounds frustrating|thank you|thanks)\b",
        norm(draft["reply"]),
    )


def covers_single_complaint(review, draft):
    """Resolve a coverage disagreement only for an explicit, complete apology."""
    if draft["language"] != "en" or draft["sentiment"] != "Negative":
        return False
    source = review.strip().rstrip(".!")
    if not re.fullmatch(r"[a-zA-Z ]+", source) or len(source.split()) > 12:
        return False
    if re.search(r"\b(and|or|but|yet|also|although|however|while|except|not|never|no)\b", source, re.I):
        return False
    reply = norm(draft["reply"])
    if not re.search(r"\b(sorry|apologies|apologise|apologize)\b", reply):
        return False
    if re.search(r"\b(not|never|no|if|wasn t|weren t|didn t)\b", reply):
        return False
    articles = {"the", "a", "an", "is", "was", "were", "are", "too", "for", "to", "my", "our"}
    terms = set(norm(source).split()) - articles
    return len(terms) >= 3 and terms.issubset(reply.split())
