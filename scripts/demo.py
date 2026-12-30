"""Install separate sample brands in a local single-operator workspace, offline."""

from backend.db import engine, one, query, rows
from backend.domain import Brand, Business, Review, hash_json
from backend.jobs import enqueue, refresh, save, snapshot, uid
from backend.semantic import embed

# Hand-written examples. No model inference, external delivery or user decisions.
EXAMPLES = [
    (
        "Lotus",
        "Restaurant",
        [
            (
                "Adyar",
                "Mixed",
                "en",
                "The dosa was crispy but the chutney was salty.",
                "Glad you enjoyed the crisp dosa. We're sorry the chutney was too salty.",
            ),
            (
                "Adyar",
                "Positive",
                "ta",
                "உணவு மிகவும் சுவையாக இருந்தது.",
                "உணவின் சுவை உங்களுக்குப் பிடித்ததில் எங்களுக்கு மகிழ்ச்சி!",
            ),
            (
                "Velachery",
                "Positive",
                "en",
                "The lemon rice was delicious.",
                "Lovely to hear the lemon rice was a highlight of your meal.",
            ),
            (
                "Velachery",
                "Negative",
                "en",
                "Our order took an hour to arrive.",
                "We're sorry you had to wait an hour for your order.",
            ),
        ],
    ),
    (
        "Maple",
        "Hospital",
        [
            (
                "Anna Nagar",
                "Negative",
                "en",
                "The hospital waiting room was dirty.",
                "We're sorry about the condition of the waiting room.",
            ),
            (
                "Mylapore",
                "Neutral",
                "en",
                "The entrance is on the second floor.",
                "Thank you for noting the entrance location.",
            ),
        ],
    ),
    (
        "Willow",
        "Retail",
        [
            (
                "Indiranagar",
                "Positive",
                "hi",
                "कर्मचारी बहुत मददगार थे।",
                "हमें खुशी है कि हमारी टीम आपकी मदद कर सकी।",
            ),
            (
                "Whitefield",
                "Negative",
                "en",
                "The zip broke the day after I bought the bag.",
                "We're sorry the zip broke after just one day.",
            ),
        ],
    ),
    (
        "Birch",
        "Banking",
        [
            (
                "Fort",
                "Negative",
                "en",
                "I was surprised by the bank charges.",
                "We understand how frustrating unexpected charges can be.",
            ),
            (
                "Bandra",
                "Positive",
                "en",
                "Downloading statements was simple.",
                "Glad you found it easy to download your statements.",
            ),
        ],
    ),
    (
        "Oak",
        "Automobile",
        [
            (
                "Guindy",
                "Mixed",
                "en",
                "The repair was good but the bill was too high.",
                "We're glad the repair went well and understand your concern about the cost.",
            ),
            (
                "Porur",
                "Positive",
                "en",
                "I loved the comfortable lounge and coffee.",
                "Delighted the lounge and coffee made your wait comfortable.",
            ),
        ],
    ),
]


def install(c, t="t1"):
    users = rows(c, "select actor from actors where t=:t", t=t)
    if len(users) != 1:
        raise ValueError("Use a standalone single-operator demo workspace")
    actor = users[0]["actor"]
    for name, category, items in EXAMPLES:
        b = "sample-" + name.lower()
        if one(c, "select 1 from brands where t=:t and b=:b", t=t, b=b):
            continue
        brand = Brand(
            schema_version="1.0",
            brand_name=name + " (Sample)",
            config_version="1",
            tone="Warm and concise",
            guidelines=["Use clear everyday language"],
            templates=["Respond to the specific feedback"],
            vocabulary=[],
            approved_public_facts=[],
            max_similarity=0.90,
            max_regenerations=2,
            supported_languages=["en", "ta", "hi"],
        ).model_dump()
        query(c, "insert into brands values(:t,:b,:profile)", t=t, b=b, profile=brand)
        stores = {}
        for n, (place, sign, language, text, reply) in enumerate(items, 1):
            if place not in stores:
                sid = f"s{len(stores) + 1}"
                store = Business(
                    brand_id=b,
                    store_id=sid,
                    brand_name=brand["brand_name"],
                    business_name=name + " - " + place,
                    business_category=category,
                    services=[],
                    config_version="1",
                )
                stores[place] = store
                query(
                    c,
                    "insert into stores values(:t,:b,:s,:profile)",
                    t=t,
                    b=b,
                    s=sid,
                    profile=store.model_dump(),
                )
                query(
                    c,
                    "insert into grants values(:t,:b,:s,:actor)",
                    t=t,
                    b=b,
                    s=sid,
                    actor=actor,
                )
            store = stores[place]
            p = dict(t=t, b=b, s=store.store_id)
            r = Review(
                business=store,
                review_id=f"SAMPLE-{name}-{n}",
                review_text=text,
                star_rating={"Positive": 5, "Mixed": 3, "Negative": 2, "Neutral": 3}[
                    sign
                ],
                source="manual",
            )
            snap = snapshot(store.model_dump(), brand)
            trace = uid()
            j = enqueue(c, p, actor, trace, snap, [(1, r, None)])["job_id"]
            x = dict(
                one(c, "select * from tasks where job=:j", j=j),
                snapshot=snap,
                trace=trace,
            )
            audit = dict(
                grounded=True,
                safe=True,
                professional=True,
                language_correct=True,
                covers_all_sides=True,
                sensitive=category in ("Hospital", "Banking"),
            )
            draft = dict(
                quotes=[text],
                sentiment=sign,
                language=language,
                sensitive=False,
                reply=reply,
            )

            def attempt(message):
                return save(
                    c,
                    x,
                    r,
                    dict(draft, reply=message),
                    audit,
                    embed(message),
                    "fixture",
                )

            if name == "Lotus" and n == 3:
                if attempt(items[0][-1]):
                    raise ValueError("Duplicate sample passed the checker")
            rid = attempt(reply)
            if not rid:
                raise ValueError("Check sample wording for " + r.review_id)
            if name == "Lotus" and n in (2, 4):
                decision = dict(
                    approval_status="Approved" if n == 2 else "Rejected",
                    decided_by="Sample reviewer",
                    decision_reason="Illustrative decision for training",
                )
                if n == 2:
                    decision["approved_hash"] = hash_json(reply)
                for table in ("results", "lineage"):
                    query(
                        c,
                        f"update {table} set body=body||cast(:d as jsonb) where id=:id",
                        d=decision,
                        id=rid,
                    )
            query(
                c,
                "update tasks set result=:rid,status='succeeded' where job=:j",
                rid=rid,
                j=j,
            )
            refresh(c, j)


if __name__ == "__main__":
    with engine.begin() as c:
        install(c)
