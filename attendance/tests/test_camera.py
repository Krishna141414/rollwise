import io

import cv2
import numpy as np
import pytest
from PIL import Image

from attendance import camera
from attendance.camera import BadPicture, is_blurry, is_dark, read_picture, within_rate

from .made_up import as_jpeg, draw_face


def test_a_jpeg_becomes_a_picture():
    assert read_picture(as_jpeg(draw_face())).shape == (480, 640, 3)


def image(kind, size=(64, 48)):
    file = io.BytesIO()
    Image.new("RGB", size).save(file, kind)
    return file.getvalue()


@pytest.mark.parametrize(
    "content",
    [b"", b"hello", image("PNG"), b"\xff\xd8\xff\xe0 broken", image("JPEG", (5000, 40)), image("JPEG")[:200]],
    ids=["empty", "text", "png", "broken", "huge", "cut off"],
)
def test_anything_else_is_refused(content):
    with pytest.raises(BadPicture):
        read_picture(content)


def test_a_huge_picture_is_refused_before_it_is_unpacked(monkeypatch):
    monkeypatch.setattr(cv2, "imdecode", lambda *args: pytest.fail("unpacked"))
    with pytest.raises(BadPicture):
        read_picture(image("JPEG", (6000, 6000)))


def test_dark_and_blurry_pictures_of_a_face():
    box = [210, 90, 220, 300]
    good = draw_face()
    assert not is_dark(good, box) and not is_blurry(good, box)
    assert is_dark(draw_face(light=0.15), box)
    assert is_blurry(cv2.GaussianBlur(good, (0, 0), 6), box)
    assert not is_blurry(draw_face(light=0.4), box)  # less light isn't the same as less sharp
    assert is_dark(np.zeros((480, 640, 3), np.uint8))


def test_a_face_box_that_leaves_the_picture_still_works():
    assert not is_dark(draw_face(centre=(20, 60)), [-90, -90, 220, 300])


def test_at_most_eight_pictures_per_second(monkeypatch):
    monkeypatch.setattr(camera.time, "time", lambda: 1000.2)
    assert [within_rate("session:1") for _ in range(10)] == [True] * 8 + [False] * 2
    assert within_rate("session:2")
    monkeypatch.setattr(camera.time, "time", lambda: 1001.1)
    assert within_rate("session:1")
