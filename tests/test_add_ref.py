"""add_ref of the reference clients: images made elsewhere as references."""

import json

import pytest
from PIL import Image

from image_api import CharacterReferenceClient, ObjectReferenceClient, RoomReferenceClient, SceneClient


@pytest.fixture
def photo(tmp_path):
    """A JPEG as phones save it: 3x2 pixels, to be shown turned, as 2x3."""
    path = tmp_path / "IMG_1234.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation
    Image.new("RGB", (3, 2)).save(path, exif=exif)
    return str(path)


@pytest.mark.parametrize("make, labels, file_name, metadata", [
    (lambda path: CharacterReferenceClient("Jane", path, "gallery", gender="female"), ("red dress", "front"),
     "jane_red dress_front.png", {"name": "Jane", "gender": "female", "tag": "red dress", "view": "front"}),
    (lambda path: ObjectReferenceClient("kitchen", path, "gallery"), ("", "from the door"),
     "kitchen_from the door.png", {"name": "kitchen", "tag": "", "view": "from the door"}),
    (lambda path: RoomReferenceClient("living room", path, "gallery"), ("day", "north"),
     "living room_day_north.png", {"name": "living room", "tag": "day", "view": "north"}),
])
def test_add_ref(tmp_path, photo, make, labels, file_name, metadata):
    client = make(str(tmp_path / "refs"))
    path = client.add_ref(photo, *labels)
    assert path == str(tmp_path / "refs" / file_name)
    with Image.open(path) as image:
        assert (image.format, image.size) == ("PNG", (2, 3))
    assert json.loads((tmp_path / "refs" / "metadata.json").read_text(encoding="utf-8")) == {file_name: metadata}
    assert client.reference(*labels) == path
    with pytest.raises(ValueError, match="No prompt"):
        client.generate_ref(*labels)


def test_added_ref_is_a_source_and_goes_to_scenes(tmp_path, photo):
    jane = CharacterReferenceClient("Jane", str(tmp_path / "jane"), "gallery", gender="female")
    jane.add_ref(photo, "beach", "front")
    assert "attached front view" in jane.back_ref_prompt("beach")
    assert "in a cafe" in jane.front_ref_prompt("cafe", "in a cafe", sources={"tag": "beach", "views": ["front"]})
    scenes = SceneClient(str(tmp_path / "scenes"))
    assert "image 1 (front)" in scenes.scene_prompt({jane: {"tag": "beach", "views": ["front"]}}, "sea", "Jane swims")


def test_missing_image_saves_nothing(tmp_path):
    kitchen = ObjectReferenceClient("kitchen", str(tmp_path / "kitchen"), "gallery")
    with pytest.raises(FileNotFoundError):
        kitchen.add_ref(str(tmp_path / "none.jpg"), "top")
    assert not list((tmp_path / "kitchen").iterdir())
