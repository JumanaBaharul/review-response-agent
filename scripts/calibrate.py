import numpy as np

from backend.semantic import embed

dev = [
    (
        1,
        "Glad our staff made you feel welcome.",
        "We're glad our team made you feel at home.",
    ),
    (
        1,
        "We regret the long wait for your order.",
        "Sorry you had to wait so long for your order.",
    ),
    (1, "உங்கள் பாராட்டுக்கு நன்றி.", "Thank you for your appreciation."),
    (1, "सेवा में देरी के लिए खेद है।", "We apologize for the delay in service."),
    (
        1,
        "We appreciate your kind words about our service.",
        "We appreciate your lovely words about our service.",
    ),
    (0, "Glad you enjoyed your visit.", "Your encouragement means a lot to our team."),
    (
        0,
        "Thanks for praising the staff.",
        "Thanks for telling us about the parking issue.",
    ),
    (0, "உங்கள் கருத்துக்கு நன்றி.", "உணவு உங்களுக்கு பிடித்ததில் மகிழ்ச்சி."),
    (0, "आपके सुझाव के लिए धन्यवाद।", "देरी के लिए हमें खेद है।"),
    (0, "Your kind words made our day.", "We hope to welcome you back soon."),
    (
        0,
        "We're sorry the room was noisy despite the comfortable bed.",
        "We're sorry the meal arrived cold despite the friendly service.",
    ),
]
hold = [
    (1, "Our apologies for the billing mistake.", "We're sorry for the billing error."),
    (1, "We are happy you enjoyed the food.", "खाना आपको पसंद आया, हमें खुशी है।"),
    (
        0,
        "We value your comments about pricing.",
        "We appreciate your compliments about cleanliness.",
    ),
    (0, "Your recommendation made us smile.", "Glad our quick checkout helped."),
]


def score(pairs):
    return [(y, round(float(np.dot(embed(a), embed(b))), 5)) for y, a, b in pairs]


def metrics(p, t):
    return sum(y and m > t for y, m in p), sum(not y and m > t for y, m in p)


if __name__ == "__main__":
    p = score(dev)
    print(p)
    # zero false blocks, highest recall, lowest threshold on ties
    grid = [i / 100 for i in range(75, 101)]
    t = max((v for v in grid if metrics(p, v)[1] == 0), key=lambda v: metrics(p, v)[0])
    print(t, metrics(p, t))
    h = score(hold)
    print(h, metrics(h, t))
