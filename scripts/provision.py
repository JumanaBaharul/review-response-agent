import json
import secrets
import sys
from pathlib import Path

from argon2 import PasswordHasher

from backend.db import engine, query
from backend.domain import Brand
from backend.excel import INPUT, Workbook
from scripts.sample import business, case


def seed(c, t, user, password, roles):
    query(
        c,
        "insert into actors values (:user,:t,:pw,:roles)",
        user=user,
        t=t,
        pw=PasswordHasher().hash(password),
        roles=roles,
    )
    for i in range(2):
        for s in ["s1", "s2"]:
            b = business(i, s)
            p = Brand(
                schema_version="1.0",
                brand_name=b.brand_name,
                config_version="1",
                tone="Warm and concise" if not i else "Formal and gracious",
                guidelines=["Avoid jargon"],
                templates=["Lead with the specific feedback"],
                vocabulary=[],
                approved_public_facts=[],
                max_similarity=0.90,
                max_regenerations=2,
                supported_languages=["en", "ta", "hi"],
            )
            args = dict(t=t, b=b.brand_id, s=s, user=user)
            query(
                c,
                "insert into brands values(:t,:b,:p) on conflict do nothing",
                **args,
                p=p.model_dump(),
            )
            query(
                c,
                "insert into stores values(:t,:b,:s,:p) on conflict do nothing",
                **args,
                p=b.model_dump(),
            )
            query(c, "insert into grants values(:t,:b,:s,:user)", **args)


if __name__ == "__main__":
    if "samples" in sys.argv:
        Path("samples").mkdir(exist_ok=True)
        w = Workbook()
        w.active.append(INPUT)
        for i in (0, 1, 2, 4):
            r, _ = case(i)
            w.active.append(
                [
                    r.review_id,
                    "001",
                    "Cedar East",
                    "Cedar",
                    "Restaurant",
                    r.review_text,
                    r.star_rating,
                    None,
                    r.review_date,
                ]
            )
        w.active.append(["BAD", None, None, None, None, None, 9])
        w.save("samples/Cedar.xlsx")
    else:
        path = Path("private")
        path.mkdir(exist_ok=True)
        password = secrets.token_urlsafe(20)
        with engine.begin() as c:
            seed(
                c,
                "t1",
                "operator",
                password,
                ["viewer", "editor", "admin", "approver", "publisher", "specialist"],
            )
            with (path / "login.json").open("x") as f:
                json.dump(dict(username="operator", password=password), f)
