"""What `tools/cards.py` draws of baudio: the wave of a sound, made of bars."""
from solid import Scene, box

NAME = "baudio"
TITLE = "baudio: the wave of a sound, with blood"
LINES = [["Sound that has a place."], ["Audio for games."], [["pure Blood"], ", no C code."]]
LAST = ["after ", ["miniaudio"], "."]

# How loud it is, from left to right.
WAVE = [0.35, 0.8, 0.5, 1.3, 2.1, 1.2, 2.6, 3.5, 2.0, 2.9, 1.5, 2.3, 1.0, 1.6, 0.6, 0.9, 0.35]


def picture(x, y, k):
    scene = Scene(x - 6, y - 14, 43 * k, yaw=26, pitch=14, far=30, pen=0.95 * k)
    for i, loud in enumerate(WAVE):
        a = (i - (len(WAVE) - 1) / 2) * 0.78
        depth = scene.solid(box((a, 0, 0), (0.56, 2 * loud, 0.9)), tone=0.06 if i % 2 else -0.04, line=3.0)
        if loud > 0.9:
            scene.drip((a - 0.04, -loud, 0.45), 12 + 34 * ((i * 5) % 7) / 7, 6.5, depth)
        if loud > 1.9:
            scene.drip((a + 0.02, loud, 0.45), 40 + 12 * (i % 4), 7, depth)
    scene.pool(6.3, 1.9, y=-4.3, at=(0, 0.2), seed=6)
    return scene.svg()


def mark():
    scene = Scene(50, 47, 17, yaw=30, pitch=20, far=400, flat=True, pen=0.62)
    for i, loud in enumerate((0.7, 1.55, 2.35, 1.2, 0.6)):
        a = (i - 2) * 1.22
        depth = scene.solid(box((a, 0, 0), (0.86, 2 * loud, 1.1)), depth=i, tone=0.12)
        if i in (0, 2, 3):
            scene.drip((a, -loud, 0.55), (13, 0, 9, 20)[i], 5.6, depth)
    return scene.svg()
