"""RoomReferenceClient with the image generation faked."""

import json
import os

import pytest
from PIL import Image

from image_api.helpers import accept
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.room_reference_client import RoomReferenceClient


@pytest.fixture
def calls(monkeypatch):
    """The recorded calls of get_image_nanobanana."""
    calls = []

    def generate(self, model, prompt, aspect_ratio, images=None):
        calls.append({"model": model, "prompt": prompt, "aspect_ratio": aspect_ratio, "images": images})
        path = os.path.join(self.destination_dir, f"task-{len(calls)}.png")
        Image.new("RGB", (1, 1)).save(path)
        image = Image.open(path)
        image.load()
        return image

    monkeypatch.setattr(ImageWebAPIClient, "get_image_nanobanana", generate)
    return calls


@pytest.fixture
def room(calls, tmp_path):
    """A living room with an accepted north view by day."""
    room = RoomReferenceClient("living room", str(tmp_path), "room-gallery")
    room.ref_prompt("day", "north", "living room with two windows ahead")
    accept(room.generate_ref("day", "north", "16:9"))
    return room


def names(paths: list[str]) -> list[str]:
    return [os.path.basename(path) for path in paths]


def test_first_view(room, calls, tmp_path):
    assert calls[0]["prompt"].startswith("Photo: living room with two windows ahead. Time: day. Shot on")
    assert (calls[0]["aspect_ratio"], calls[0]["images"]) == ("16:9", [])
    assert os.path.basename(room.reference("day", "north")) == "living room_day_north.png"
    saved = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["living room_day_north.png"]
    assert (saved["tag"], saved["view"]) == ("day", "north")


def test_other_view_from_several_sources(room, calls, tmp_path):
    Image.new("RGB", (1, 1)).save(tmp_path / "living room_day_from the door.jpg")  # an own photo
    prompt = room.ref_prompt("day", "west", "the fireplace is ahead", sources={"day": ["north", "from the door"]})
    assert prompt.startswith("Photo: another view of the living room shown in the attached image 1 (view: north, "
                             "time: day) and image 2 (view: from the door, time: day). View: west. Time: day. "
                             "The fireplace is ahead. The layout")
    with pytest.raises(ValueError, match="aspect ratio"):
        room.generate_ref("day", "west")
    room.generate_ref("day", "west", "16:9")
    assert names(calls[-1]["images"]) == ["living room_day_north.png", "living room_day_from the door.jpg"]
    assert room.ref_prompt("day", "west") == prompt  # taken from metadata
    room.generate_ref("day", "west")
    assert calls[-1]["aspect_ratio"] == "16:9"


def test_same_view_at_another_time(room):
    prompt = room.ref_prompt("night", "north", sources={"day": ["north"]})
    assert "at another time: night. " in prompt
    assert "exactly the same as in image 1, only the light changes." in prompt
    assert "another view" not in prompt


def test_errors_save_nothing(room, tmp_path):
    for sources in (None, {}, {"day": []}):
        with pytest.raises(ValueError, match="Describe living room"):
            room.ref_prompt("day", "west", sources=sources)
    with pytest.raises(FileNotFoundError, match="living room_day_south.png"):
        room.ref_prompt("day", "west", sources={"day": ["south"]})
    assert list(json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))) == ["living room_day_north.png"]
