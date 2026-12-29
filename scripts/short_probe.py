"""Five live drafting calls only. Never saves replies or invokes delivery."""

import time

from backend.db import engine, one
from backend.domain import Review
from backend.policy import duplicate, unsafe
from backend.provider import Failure, infer
from backend.semantic import embed
from scripts.sample import business

if __name__ == "__main__":
    with engine.begin() as c:
        p = one(c, "select profile from brands where t='t1' and b='b1'")["profile"]
    history = []
    for i, text in enumerate(
        ["Good", "Excellent", "Good Staff", "Nice Service", "Very Good Experience"]
    ):
        r = Review(
            business=business(),
            review_id=str(i),
            source="manual",
            review_text=text,
            star_rating=5,
        )
        for _ in range(12):
            try:
                d = infer(
                    r, dict(brand=p, history=history[-3:]), "short-probe-" + str(i)
                )
                break
            except Failure as ex:
                if ex.code not in ("BUSY", "COOLDOWN") or ex.delay > 95:
                    raise SystemExit(ex.code)
                time.sleep(ex.delay)
        else:
            raise SystemExit("Probe timed out")
        phrase = d["reply"]
        v = embed(phrase)
        m = max(
            (sum(x * y for x, y in zip(v, embed(a))) for a in history), default=None
        )
        print(
            text,
            d["sentiment"],
            d["language"],
            phrase,
            m,
            unsafe(phrase),
            any(duplicate(phrase, a) for a in history),
            flush=True,
        )
        if not unsafe(phrase):
            history.append(phrase)
