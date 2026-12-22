"""Made-up people: embeddings for the rules, and a cartoon face that the real detector accepts."""
import cv2
import numpy as np

SKIN = (140, 170, 215)
HAIR = (30, 35, 45)

def person(number: int, noise: float = 0.0) -> np.ndarray:
    """A made-up embedding. The same number is the same person, and noise makes it another photo of them."""
    vector = np.random.default_rng(number).normal(size=128)
    vector /= np.linalg.norm(vector)
    if noise:
        other = np.random.default_rng(int(noise * 1000) + number + 5000).normal(size=128)
        vector = vector + noise * other / np.linalg.norm(other)
    return (vector / np.linalg.norm(vector)).astype(np.float32)


def draw_face(turn: float = 0.0, width: int = 220, light: float = 1.0, centre=(320, 240), frame=None) -> np.ndarray:
    """No photo of anybody is needed. turn is in radians. Above 0 is towards the person's own left, which is the right side of the picture."""
    picture = np.full((480, 640, 3), 185, np.float32) if frame is None else frame.astype(np.float32)
    scale = width / 168

    def point(x, y, depth=0):
        moved = x * np.cos(turn) + depth * np.sin(turn)
        return int((centre[0] + moved * scale) * 16), int((centre[1] + y * scale) * 16)

    def oval(x, y, depth, width, height, colour, line=-1, start=0, end=360):
        axes = (int(width * scale * 16), int(height * scale * 16))
        cv2.ellipse(picture, point(x, y, depth), axes, 0, start, end, colour, line, cv2.LINE_AA, 4)

    def shape(points, colour):
        cv2.fillPoly(picture, [np.array([point(*p) for p in points], np.int32)], colour, cv2.LINE_AA, 4)

    def shade(amount):
        return tuple(min(channel * amount, 255) for channel in SKIN)

    oval(0, 230, 0, 150, 90, (120, 70, 60))
    shape([(-38, 90), (38, 90), (46, 170), (-46, 170)], shade(0.62))
    oval(0, -22, 0, 104, 124, HAIR)
    half = [(88, -40), (86, 20), (74, 66), (48, 104), (20, 124)]
    shape([(30, -100), (70, -84), *half, *[(-x, y) for x, y in reversed(half)], (-70, -84), (-30, -100)], SKIN)
    for side in (-1, 1):
        oval(side * 37, -14, 75, 25, 15, shade(0.8))
        oval(side * 37, -12, 78, 19, 9, (238, 238, 240))
        oval(side * 37, -12, 80, 8, 8.5, (45, 60, 90))
        oval(side * 37, -12, 80, 4, 4.5, (10, 10, 10))
        oval(side * 37, -13, 80, 21, 11, (25, 25, 30), max(int(3 * scale), 1), 190, 350)
        oval(side * 37, -30, 80, 25, 9, HAIR, max(int(6 * scale), 1), 200, 340)
    shape([(-7, -16, 92), (7, -16, 92), (19, 34, 100), (0, 44, 118), (-19, 34, 100)], shade(0.8))
    shape([(-4, -16, 96), (4, -16, 96), (7, 32, 118), (-7, 32, 118)], shade(1.12))
    for side in (-1, 1):
        oval(side * 9, 41, 108, 5, 3.4, shade(0.4))
    oval(0, 74, 86, 30, 9, (95, 90, 170))
    oval(0, 72, 88, 30, 5, (55, 45, 105), max(int(3 * scale), 1), 0, 180)

    picture = cv2.GaussianBlur(picture, (0, 0), max(1.2 * scale, 0.6)) * light
    picture += np.random.default_rng(1).normal(0, 2.5, picture.shape)
    return np.clip(picture, 0, 255).astype(np.uint8)


def as_jpeg(picture: np.ndarray) -> bytes:
    return cv2.imencode(".jpg", picture)[1].tobytes()
