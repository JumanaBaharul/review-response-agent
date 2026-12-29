from backend.domain import Business, Review


def business(i=0, s="s1"):
    name = ["Cedar", "Marigold"][i]
    return Business(
        brand_id=f"b{i + 1}",
        store_id=s,
        brand_name=name,
        business_name=name + (" East" if s == "s1" else " West"),
        business_category="Restaurant" if not i else "Hotel",
        gbp_location_id=f"0{i}{s[-1]}",
        services=[],
        config_version="1",
    )


def case(i):
    return Review(
        business=business(),
        source="manual",
        review_date="2026-12-01",
        review_id=f"Demo-{i}",
        star_rating=[3, 5, 2, 5, 5][i],
        review_text=[
            "Quick service, high prices.",
            "ஊழியர்கள் மிகவும் அன்பாக இருந்தார்கள்.",
            "खाना ठंडा था और बहुत देर से आया।",
            "Good Staff",
            "Excellent",
        ][i],
    ), None
