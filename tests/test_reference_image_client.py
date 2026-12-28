"""ReferenceImageClient and make_scene with the image generation and the uploads faked."""

import json
import os

import pytest
from PIL import Image

from image_api.build_reference_metadata import build_metadata
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_image_client import ReferenceImageClient, make_scene


@pytest.fixture
def calls(monkeypatch):
    """The recorded calls of get_image_nanobanana, all confirmed; the images are saved as task-1.png, task-2.png..."""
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
    monkeypatch.setattr("builtins.input", lambda question: "y")
    return calls


def make_client(tmp_path, name: str, gender: str) -> ReferenceImageClient:
    return ReferenceImageClient(name, gender, str(tmp_path / name.lower()), f"{name.lower()}-gallery")


@pytest.fixture
def jane(calls, tmp_path):
    """Jane with an accepted front view in the red dress."""
    jane = make_client(tmp_path, "Jane", "female")
    jane.make_front_ref("30-years old blonde woman in a red dress", "red dress")
    (tmp_path / "jane" / "task-1.png").rename(tmp_path / "jane" / "jane_red_dress_front.png")
    return jane


def metadata(directory) -> dict:
    return json.loads((directory / "metadata.json").read_text(encoding="utf-8"))


def test_first_front_ref(jane, calls, tmp_path):
    call = calls[0]
    assert (call["model"], call["aspect_ratio"], call["images"]) == ("nano-banana-3", "9:16", None)
    assert call["prompt"].startswith("Full-length photo: 30-years old blonde woman in a red dress. Standing straight")
    saved = metadata(tmp_path / "jane")["jane_red_dress_front.png"]
    assert (saved["tag"], saved["view"], saved["generated_as"]) == ("red dress", "front", "task-1.png")
    assert saved["prompt"] == call["prompt"]


@pytest.mark.parametrize("view", ["back", "side"])
def test_other_views_are_made_from_the_front(jane, calls, tmp_path, view):
    getattr(jane, f"make_{view}_ref")("red dress", details="hair in ponytail")
    assert [os.path.basename(path) for path in calls[1]["images"]] == ["jane_red_dress_front.png"]
    assert f"{view} view of the same female character" in calls[1]["prompt"]
    assert "hair in ponytail" in calls[1]["prompt"]
    assert metadata(tmp_path / "jane")[f"jane_red_dress_{view}.png"]["details"] == "hair in ponytail"


def test_new_look(jane, calls):
    jane.make_front_ref("woman in a white dress", "white dress", source_tag="red dress", retain=["hair", "shoes"])
    assert [os.path.basename(path) for path in calls[1]["images"]] == ["jane_red_dress_front.png"]
    assert "The face, body proportions, hair and shoes should look exactly the same" in calls[1]["prompt"]


def test_retain_needs_source(jane, calls):
    with pytest.raises(ValueError, match="source_tag"):
        jane.make_front_ref("woman in a white dress", "white dress", retain=["hair"])
    assert len(calls) == 1


def test_image_not_renamed(calls, tmp_path):
    bob = make_client(tmp_path, "Bob", "male")
    bob.make_front_ref("man in a suit", "suit")
    with pytest.raises(FileNotFoundError, match="bob_suit_front.png"):
        bob.make_back_ref("suit")
    assert len(calls) == 1


def test_scene(jane, calls, tmp_path):
    jane.make_back_ref("red dress", details="hair in ponytail")
    (tmp_path / "jane" / "task-2.png").rename(tmp_path / "jane" / "jane_red_dress_back.png")
    bob = make_client(tmp_path, "Bob", "male")
    bob.make_front_ref("man in a suit", "suit")
    (tmp_path / "bob" / "task-3.png").rename(tmp_path / "bob" / "bob_suit_front.png")

    make_scene({jane: {"tag": "red dress", "views": ["front", "back"]}, bob: {"tag": "suit", "views": ["front"]}},
               "Jane and Bob in a cafe", "16:9", str(tmp_path / "scenes"))

    scene = calls[-1]
    assert scene["aspect_ratio"] == "16:9"
    assert scene["images"] == ["https://jane-gallery/jane_red_dress_front.png",
                               "https://jane-gallery/jane_red_dress_back.png",
                               "https://bob-gallery/bob_suit_front.png"]
    assert "Photo of Jane and Bob: Jane and Bob in a cafe." in scene["prompt"]
    assert "image 1 (front view) and image 2 (back view, hair in ponytail): 30-years old blonde" in scene["prompt"]
    assert "attached image 3 (front view): man in a suit." in scene["prompt"]
    assert "makeup" not in scene["prompt"]  # naming what a character does not have may make the model draw it
    saved = metadata(tmp_path / "scenes")["task-4.png"]
    assert saved["characters"]["Bob"] == {"tag": "suit", "views": ["front"]}


def test_metadata_built_from_file_names(calls, tmp_path):
    jane = make_client(tmp_path, "Jane", "female")
    (tmp_path / "jane" / "jane_red_dress_front.png").touch()
    build_metadata(jane.image_dir)
    images = metadata(tmp_path / "jane")
    images["jane_red_dress_front.png"]["description"] = "woman in a red dress"  # filled in by hand
    (tmp_path / "jane" / "metadata.json").write_text(json.dumps(images), encoding="utf-8")

    jane.make_back_ref("red dress")
    make_scene({jane: {"tag": "red dress", "views": ["front"]}}, "in a cafe", "16:9", str(tmp_path / "scenes"))

    assert [os.path.basename(path) for path in calls[0]["images"]] == ["jane_red_dress_front.png"]
    assert "attached image 1 (front view): woman in a red dress." in calls[1]["prompt"]


def test_cancelled_ref(jane, calls, tmp_path, monkeypatch, capsys):
    before = metadata(tmp_path / "jane")
    monkeypatch.setattr("builtins.input", lambda question: "n")
    assert jane.make_back_ref("red dress", details="hair in ponytail") is None
    shown = capsys.readouterr().out
    assert "hair in ponytail" in shown and "jane_red_dress_front.png" in shown
    assert len(calls) == 1
    assert metadata(tmp_path / "jane") == before


def test_cancelled_scene(jane, calls, tmp_path, monkeypatch, capsys):
    def upload(self, *paths):
        raise AssertionError("uploaded before the confirmation")

    monkeypatch.setattr(ImageWebAPIClient, "upload_to_postimages", upload)
    answers = iter(["", "n"])  # an unclear answer is asked again
    monkeypatch.setattr("builtins.input", lambda question: next(answers))
    assert make_scene({jane: {"tag": "red dress", "views": ["front"]}}, "in a cafe", "16:9",
                      str(tmp_path / "scenes")) is None
    shown = capsys.readouterr().out
    assert "Photo of Jane: in a cafe." in shown and "jane_red_dress_front.png" in shown
    assert len(calls) == 1
    assert not (tmp_path / "scenes").exists()
