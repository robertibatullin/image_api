"""ObjectReferenceClient, alone and in scenes, with the image generation and the uploads faked."""

import json
import os

import pytest
from PIL import Image

from image_api.helpers import accept
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.object_reference_client import ObjectReferenceClient
from image_api.reference_clients.room_reference_client import RoomReferenceClient
from image_api.reference_clients.character_reference_client import CharacterReferenceClient
from image_api.scene_client import SceneClient


@pytest.fixture
def calls(monkeypatch):
    """The recorded calls of get_image_nanobanana."""
    calls = []

    def generate(self, model, prompt, aspect_ratio, images=None):
        calls.append({"model": model, "prompt": prompt, "aspect_ratio": aspect_ratio, "images": images})
        os.makedirs(self.destination_dir, exist_ok=True)
        path = os.path.join(self.destination_dir, f"task-{len(calls)}.png")
        Image.new("RGB", (1, 1)).save(path)
        image = Image.open(path)
        image.load()
        return image

    monkeypatch.setattr(ImageWebAPIClient, "get_image_nanobanana", generate)
    monkeypatch.setattr(ImageWebAPIClient, "upload_to_postimages", lambda self, *paths: [
        f"https://{self.postimages_gallery}/{os.path.basename(path)}" for path in paths])
    return calls


@pytest.fixture
def kitchen(calls, tmp_path):
    """A kitchen with an own photo from the door, which has no metadata."""
    kitchen = ObjectReferenceClient("kitchen", str(tmp_path / "kitchen"), "kitchen-gallery")
    Image.new("RGB", (1, 1)).save(tmp_path / "kitchen" / "kitchen_from the door.jpg")
    return kitchen


@pytest.fixture
def characters(calls, tmp_path):
    """Jane with an accepted front view, as given to scene_prompt."""
    jane = CharacterReferenceClient("Jane", "female", str(tmp_path / "jane"), "jane-gallery")
    jane.front_ref_prompt("red dress", "woman in a red dress")
    accept(jane.generate_ref("red dress", "front"))
    return {jane: {"tag": "red dress", "views": ["front"]}}


@pytest.fixture
def scenes(tmp_path):
    return SceneClient(str(tmp_path / "scenes"))


def test_view_from_description(kitchen, calls):
    prompt = kitchen.ref_prompt("top", "small kitchen seen from above")
    assert prompt.startswith("Photo: small kitchen seen from above. Shot on")
    with pytest.raises(ValueError, match="aspect ratio"):
        kitchen.generate_ref("top")
    accept(kitchen.generate_ref("top", "4:3"))
    assert (calls[0]["prompt"], calls[0]["aspect_ratio"], calls[0]["images"]) == (prompt, "4:3", [])
    assert os.path.basename(kitchen.reference("top")) == "kitchen_top.png"
    assert kitchen.ref_prompt("top") == prompt  # taken from metadata
    kitchen.generate_ref("top")
    assert calls[1]["aspect_ratio"] == "4:3"


def test_view_from_own_photo(kitchen, calls):
    prompt = kitchen.ref_prompt("from the window", "a cupboard next to the door", sources=["from the door"])
    assert prompt.startswith("Photo: another view of kitchen shown in the attached photo: from the window. "
                             "A cupboard next to the door. Shapes")
    kitchen.generate_ref("from the window", "4:3")
    assert [os.path.basename(path) for path in calls[0]["images"]] == ["kitchen_from the door.jpg"]


def test_errors_save_nothing(kitchen, tmp_path):
    with pytest.raises(ValueError, match="Describe kitchen"):
        kitchen.ref_prompt("top")
    with pytest.raises(FileNotFoundError, match="kitchen_from the window.png"):
        kitchen.ref_prompt("top", sources=["from the window"])
    assert not (tmp_path / "kitchen" / "metadata.json").exists()


def test_scene_with_objects_and_extras(kitchen, characters, scenes, calls):
    objects = {kitchen: ["from the door"]}
    extra = "https://example.com/cup.png"
    prompt = scenes.scene_prompt(characters, "breakfast", "Jane drinks from the cup in image 3", extras=[extra],
                                 objects=objects)
    assert "image 1 (front). Kitchen is shown in the attached image 2 (from the door). Jane drinks" in prompt
    assert "Take only the character from the attached image 1, not" in prompt
    assert "details of kitchen exactly the same." in prompt
    scenes.generate_scene(characters, "breakfast", "16:9", objects=objects)
    assert calls[-1]["prompt"] == prompt
    assert calls[-1]["images"] == ["https://jane-gallery/jane_red dress_front.png",  # as numbered in the prompt
                                   "https://kitchen-gallery/kitchen_from the door.jpg", extra]


def test_saved_objects_are_not_dropped_silently(kitchen, characters, scenes):
    scenes.scene_prompt(characters, "breakfast", "Jane has breakfast", objects={kitchen: ["from the door"]})
    with pytest.raises(KeyError, match="kitchen"):
        scenes.generate_scene(characters, "breakfast", "16:9")
    with pytest.raises(ValueError, match="kitchen"):
        scenes.scene_prompt(characters, "breakfast")
    assert "itchen" not in scenes.scene_prompt(characters, "breakfast", objects={})


def test_scene_saved_before_objects_existed(characters, scenes, calls, tmp_path):
    scenes.scene_prompt(characters, "cafe", "in a cafe")
    path = tmp_path / "scenes" / "metadata.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["cafe.png"]["objects"]
    path.write_text(json.dumps(saved), encoding="utf-8")
    scenes.generate_scene(characters, "cafe", "16:9")
    assert calls[-1]["images"] == ["https://jane-gallery/jane_red dress_front.png"]


def test_scene_without_characters(kitchen, scenes, calls):
    objects = {kitchen: ["from the door"]}
    prompt = scenes.scene_prompt({}, "empty", "the kitchen at night", objects=objects)
    assert "character" not in prompt
    scenes.generate_scene({}, "empty", "16:9", objects=objects)
    assert calls[-1]["images"] == ["https://kitchen-gallery/kitchen_from the door.jpg"]
    with pytest.raises(ValueError, match="characters or the objects"):
        scenes.scene_prompt({}, "nothing", "a night")


def test_old_photo_name_is_read_with_a_warning(kitchen, tmp_path):
    photo = tmp_path / "kitchen" / "kitchen_from the door.jpg"
    photo.rename(tmp_path / "kitchen" / "kitchen_from_the_door.jpg")
    with pytest.warns(FutureWarning, match="rename it to kitchen_from the door.jpg"):
        assert os.path.basename(kitchen.reference("from the door")) == "kitchen_from_the_door.jpg"


def test_scene_with_a_room_and_an_object(kitchen, characters, scenes, calls, tmp_path):
    room = RoomReferenceClient("living room", str(tmp_path / "room"), "room-gallery")
    Image.new("RGB", (1, 1)).save(tmp_path / "room" / "living room_night_north.png")
    objects = {room: {"tag": "night", "views": ["north"]}, kitchen: ["from the door"]}
    prompt = scenes.scene_prompt(characters, "evening", "Jane reads", objects=objects)
    assert ("Living room is shown in the attached image 2 (night, north). "
            "Kitchen is shown in the attached image 3 (from the door).") in prompt
    scenes.generate_scene(characters, "evening", "16:9", objects=objects)
    assert calls[-1]["images"] == ["https://jane-gallery/jane_red dress_front.png",
                                   "https://room-gallery/living room_night_north.png",
                                   "https://kitchen-gallery/kitchen_from the door.jpg"]
    with pytest.raises(FileNotFoundError, match="living room_day_north.png"):
        scenes.scene_prompt(characters, "morning", "Jane reads", objects={room: {"tag": "day", "views": ["north"]}})
