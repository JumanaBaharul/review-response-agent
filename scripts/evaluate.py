"""Explicit live synthetic probe. No publication or job creation."""

import time

from backend.db import engine, one
from backend.provider import Failure, infer
from scripts.sample import case

if __name__ == "__main__":
    with engine.begin() as c:
        brand = one(c, "select profile from brands where t='t1' and b='b1'")["profile"]
    for i in range(3):
        r, _ = case(i)
        snap = dict(brand=brand)
        for stage in ("draft", "audit"):
            while True:
                try:
                    v = infer(r, snap, "synthetic-" + str(i))
                    print(i, stage, v, flush=True)
                    if stage == "draft":
                        snap.update(candidate=v["reply"], language=v["language"])
                    break
                except Failure as e:
                    print(e.code, flush=True)
                    if e.code != "COOLDOWN" or e.delay > 90:
                        raise SystemExit(1)
                    time.sleep(e.delay)
