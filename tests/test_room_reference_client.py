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
    room.base_ref_prompt("day", "north", "living room with two windows ahead")
    accept(room.generate_ref("day", "north", "16:9"))
    return room


def names(paths: list[str]) -> list[str]:
    return [os.path.basename(path) for path in paths]


def test_first_view(room, calls, tmp_path):
    assert calls[0]["prompt"].startswith("Photo of a living room, day. living room with two windows ahead. Shot on")
    assert (calls[0]["aspect_ratio"], calls[0]["images"]) == ("16:9", [])
    assert os.path.basename(room.reference("day", "north")) == "living room_day_north.png"
    saved = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))["living room_day_north.png"]
    assert (saved["tag"], saved["view"]) == ("day", "north")


def test_other_view_from_several_sources(room, calls, tmp_path):
    Image.new("RGB", (1, 1)).save(tmp_path / "living room_day_from the door.jpg")  # an own photo
    prompt = room.derived_ref_prompt("day", "west", "the fireplace is ahead",
                                     sources={"tag": "day", "views": ["north", "from the door"]})
    assert prompt.startswith("Photo: another view of the living room shown in the attached image 1 (view: north, "
                             "day) and image 2 (view: from the door, day). View: west, day. "
                             "The layout, all things and their places, the shapes, materials and details should be "
                             "exactly the same as in the attached images, apart from any additions or changes "
                             "described below. The fireplace is ahead. Shot on")
    with pytest.raises(ValueError, match="aspect ratio"):
        room.generate_ref("day", "west")
    room.generate_ref("day", "west", "16:9")
    assert names(calls[-1]["images"]) == ["living room_day_north.png", "living room_day_from the door.jpg"]
    room.generate_ref("day", "west")
    assert calls[-1]["aspect_ratio"] == "16:9"


def test_same_view_changed(room, tmp_path):
    prompt = room.derived_ref_prompt("after the fire", "north", "the walls are black",
                                     sources={"tag": "day", "views": ["north"]})
    assert prompt.startswith(
        "Photo: the living room shown in the attached image 1 (view: north, day). The same view as in image 1, with "
        "exactly the same camera position and framing, changed as follows: after the fire. the walls are black. "
        "Apart from that, the layout, all things")
    Image.new("RGB", (1, 1)).save(tmp_path / "living room_overview.png")
    prompt = room.derived_ref_prompt("new", "overview", "no sofa", sources={"views": ["overview"]})
    assert "The same overview as in image 1, with" in prompt and "changed as follows: no sofa. Apart" in prompt


def test_errors_save_nothing(room, tmp_path):
    for sources in (None, []):
        with pytest.raises(ValueError, match="sources of living room"):
            room.derived_ref_prompt("day", "west", sources=sources)
    with pytest.raises(FileNotFoundError, match="living room_day_south.png"):
        room.derived_ref_prompt("day", "west", sources={"tag": "day", "views": ["south"]})
    assert list(json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))) == ["living room_day_north.png"]


def test_overview(room):
    prompt = room.base_ref_prompt("day", "overview", "cathedral with an altar at the east wall")
    assert prompt.startswith("3D render of a living room. The ceiling is removed")
    assert prompt.endswith("no people. Cathedral with an altar at the east wall.")
    assert "photo" not in prompt.lower()
    assert "NORTH at the top" in prompt and "eye level" not in prompt
    prompt = room.derived_ref_prompt("day", "overview", sources={"tag": "day", "views": ["north"]})
    assert prompt.startswith("3D render: another view of the living room") and "View: overview" not in prompt
    assert "(view: north, day). The layout" in prompt  # the tag of the source only
    assert "described below. Cathedral with an altar at the east wall. The ceiling is removed" in prompt
    assert "photo" not in prompt.lower()


@pytest.mark.parametrize("view, left, right", [("north", "WEST", "EAST"), ("east", "NORTH", "SOUTH"),
                                               ("south", "EAST", "WEST"), ("west", "SOUTH", "NORTH")])
def test_walls_from_the_overview(room, tmp_path, view, left, right):
    Image.new("RGB", (1, 1)).save(tmp_path / "living room_day_overview.png")
    prompt = room.derived_ref_prompt("evening", view, sources={"tag": "day", "views": ["overview"]})
    assert f"image 1 (view: overview). View: {view}, evening. Image 1" in prompt
    assert "Image 1 is a model of the space" in prompt and "eye level" in prompt
    assert (f"at the wall labelled {view.upper()}, with the {left} wall on the left and the {right} wall on the right"
            in prompt)
    prompt = room.derived_ref_prompt("day", "from the door", sources={"tag": "day", "views": ["overview"]})
    assert "labelled FROM" not in prompt


def test_only_the_view_is_mandatory(room, calls):
    with pytest.raises(ValueError, match="needs a view"):
        room.reference("day")
    prompt = room.base_ref_prompt(view="overview", description="a sofa in the middle")
    assert prompt.startswith("3D render of a living room. The ceiling") and prompt.endswith("A sofa in the middle.")
    accept(room.generate_ref(view="overview", aspect_ratio="1:1"))
    assert os.path.basename(room.reference(view="overview")) == "living room_overview.png"
    prompt = room.derived_ref_prompt(view="west", sources={"views": ["overview"]})
    assert "in the attached image 1 (view: overview). View: west. Image 1 is a model" in prompt
    prompt = room.derived_ref_prompt(view="north", sources={"tag": "day", "views": ["north"]})
    assert "(view: north, day). The same view as in image 1" in prompt and "framing. The layout" in prompt


def test_other_images_are_attached(room, calls, tmp_path):
    photo = str(tmp_path / "wedding.png")
    description = "the wedding photo from the attached image hangs above the bed"
    with pytest.raises(FileNotFoundError, match="wedding.png"):
        room.base_ref_prompt(view="overview", description=description, images=[photo])
    Image.new("RGB", (1, 1)).save(photo)
    room.base_ref_prompt(view="overview", description=description, images=[photo])
    accept(room.generate_ref(view="overview", aspect_ratio="1:1"))
    assert calls[-1]["images"] == [photo]

    room.derived_ref_prompt(view="west", sources={"views": ["overview"]}, images=[photo])
    room.derived_ref_prompt(view="west")  # taken from the metadata
    room.generate_ref(view="west", aspect_ratio="16:9")
    assert names(calls[-1]["images"]) == ["living room_overview.png", "wedding.png"]
    room.derived_ref_prompt(view="west", images=[])
    room.generate_ref(view="west")
    assert names(calls[-1]["images"]) == ["living room_overview.png"]


def test_overview_from_a_plan(room, calls, tmp_path):
    drawing = str(tmp_path / "drawing.jpg")
    Image.new("RGB", (1, 1)).save(drawing)
    room.add_ref(drawing, view="plan")
    prompt = room.derived_ref_prompt(view="overview", description="wooden floor", sources={"views": ["plan"]})
    assert prompt.startswith(
        "3D render: another view of the living room shown in the attached image 1 (view: plan). The layout, all things "
        "and their places should be exactly the same as in the attached images, apart from any additions or changes "
        "described below. Wooden floor. Image 1 is a drawn plan, with the north at the top: take only the layout")
    assert "captions and dimensions. The ceiling is removed" in prompt
    room.generate_ref(view="overview", aspect_ratio="1:1")
    assert names(calls[-1]["images"]) == ["living room_plan.png"]
    prompt = room.derived_ref_prompt(view="overview", sources=[{"tag": "day", "views": ["north"]}, {"views": ["plan"]}])
    assert "places, the shapes, materials and details should" in prompt and "Image 2 is a drawn plan" in prompt
