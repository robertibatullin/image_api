"""CharacterReferenceClient and SceneClient with the image generation and the uploads faked."""

import json
import os

import pytest
from PIL import Image

from image_api.build_reference_metadata import build_metadata
from image_api.helpers import accept
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.character_reference_client import CharacterReferenceClient
from image_api.scene_client import SceneClient


@pytest.fixture
def calls(monkeypatch):
    """The recorded calls of get_image_nanobanana; the images are saved as task-1.png, task-2.png..."""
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


def make_client(tmp_path, name: str, gender: str) -> CharacterReferenceClient:
    return CharacterReferenceClient(name, gender, str(tmp_path / name.lower()), f"{name.lower()}-gallery")


@pytest.fixture
def jane(calls, tmp_path):
    """Jane with an accepted front view in the red dress."""
    jane = make_client(tmp_path, "Jane", "female")
    jane.front_ref_prompt("red dress", "30-years old blonde woman in a red dress")
    accept(jane.generate_ref("red dress", "front"))
    return jane


def metadata(directory) -> dict:
    return json.loads((directory / "metadata.json").read_text(encoding="utf-8"))


def names(paths: list[str]) -> list[str]:
    return [os.path.basename(path) for path in paths]


def test_first_front_ref(jane, calls, tmp_path):
    call = calls[0]
    assert (call["model"], call["aspect_ratio"], call["images"]) == ("nano-banana-3", "9:16", [])
    assert call["prompt"].startswith("Full-length photo: 30-years old blonde woman in a red dress. Standing straight")
    saved = metadata(tmp_path / "jane")["jane_red dress_front.png"]
    assert (saved["tag"], saved["view"], saved["generated_as"]) == ("red dress", "front", "task-1.png")
    assert (saved["prompt"], saved["model"]) == (call["prompt"], "nano-banana-3")


@pytest.mark.parametrize("view", ["back", "side"])
def test_other_views_are_made_from_the_front(jane, calls, tmp_path, view):
    getattr(jane, f"{view}_ref_prompt")("red dress", details="hair in ponytail")
    jane.generate_ref("red dress", view)
    assert names(calls[1]["images"]) == ["jane_red dress_front.png"]
    assert f"{view} view of the same female character" in calls[1]["prompt"]
    assert "hair in ponytail" in calls[1]["prompt"]
    assert metadata(tmp_path / "jane")[f"jane_red dress_{view}.png"]["details"] == "hair in ponytail"


def test_prompt_is_saved_without_a_call(jane, calls, tmp_path):
    prompt = jane.front_ref_prompt("red dress", "woman in a red dress with a belt")
    assert len(calls) == 1
    saved = metadata(tmp_path / "jane")["jane_red dress_front.png"]  # overwritten, though an image was accepted
    assert (saved["prompt"], saved["generated_as"]) == (prompt, None)
    assert saved["description"] == "woman in a red dress with a belt"


def test_edited_prompt_and_model(jane, calls, tmp_path):
    jane.back_ref_prompt("red dress")
    images = metadata(tmp_path / "jane")
    images["jane_red dress_back.png"]["prompt"] = "My prompt"  # edited by hand
    (tmp_path / "jane" / "metadata.json").write_text(json.dumps(images), encoding="utf-8")
    jane.generate_ref("red dress", "back", model="nano-banana-pro")
    assert (calls[1]["prompt"], calls[1]["model"]) == ("My prompt", "nano-banana-pro")
    saved = metadata(tmp_path / "jane")["jane_red dress_back.png"]
    assert (saved["prompt"], saved["model"], saved["generated_as"]) == ("My prompt", "nano-banana-pro", "task-2.png")
    jane.generate_ref("red dress", "back")  # another attempt with the edited prompt, and the saved model
    assert (calls[2]["prompt"], calls[2]["model"]) == ("My prompt", "nano-banana-pro")


def test_new_look_from_one_source(jane, calls):
    jane.front_ref_prompt("white dress", "woman in a white dress", sources={"red dress": ["hair", "shoes"]})
    jane.generate_ref("white dress", "front")
    assert names(calls[1]["images"]) == ["jane_red dress_front.png"]
    assert ("The face, body proportions, hair and shoes should look exactly the same as in the attached photo."
            in calls[1]["prompt"])


@pytest.mark.parametrize("gender, person", [("female", "woman"), ("male", "man"), ("robot", "robot character")])
def test_derived_look_names_the_person(jane, gender, person):
    jane.gender = gender
    prompt = jane.front_ref_prompt("cafe", "sitting in a cafe", sources={"red dress": []})
    assert prompt.startswith(f"Full-length photo: The same {person} as in the attached photo sitting in a cafe. ")


def test_new_look_from_several_sources(jane, calls):
    jane.front_ref_prompt("white dress", "wearing a white dress", sources={"red dress": []})
    accept(jane.generate_ref("white dress", "front"))
    jane.front_ref_prompt("cafe", "in a cafe", sources={"white dress": ["hairstyle"], "red dress": ["clothing"]})
    jane.generate_ref("cafe", "front")
    assert calls[2]["prompt"].startswith("Full-length photo: The same woman as in the attached photos in a cafe. ")
    assert names(calls[2]["images"]) == ["jane_white dress_front.png", "jane_red dress_front.png"]
    assert ("The face, body proportions and hairstyle should look exactly the same as in attached photo 1. "
            "The clothing should look exactly the same as in attached photo 2." in calls[2]["prompt"])


def test_new_look_without_description(jane, calls, tmp_path):
    prompt = jane.front_ref_prompt("copy", sources={"red dress": ["clothing"]})
    assert prompt.startswith("Full-length photo: The same woman as in the attached photo. "
                             "The face, body proportions and clothing should look exactly")
    assert metadata(tmp_path / "jane")["jane_copy_front.png"]["description"] is None
    jane.generate_ref("copy", "front")
    assert calls[1]["prompt"] == prompt


@pytest.mark.parametrize("sources", [None, {}])
def test_first_look_needs_a_description(jane, tmp_path, sources):
    with pytest.raises(ValueError, match="cafe"):
        jane.front_ref_prompt("cafe", sources=sources)
    assert list(metadata(tmp_path / "jane")) == ["jane_red dress_front.png"]


def test_second_source_needs_something_to_retain(jane):
    with pytest.raises(ValueError, match="white dress"):
        jane.front_ref_prompt("cafe", "woman in a cafe", sources={"red dress": [], "white dress": []})


def test_missing_source_saves_nothing(jane, tmp_path):
    with pytest.raises(FileNotFoundError, match="jane_white dress_front.png"):
        jane.front_ref_prompt("cafe", "woman in a cafe", sources={"white dress": ["hairstyle"]})
    assert list(metadata(tmp_path / "jane")) == ["jane_red dress_front.png"]


def test_image_not_renamed(calls, tmp_path):
    bob = make_client(tmp_path, "Bob", "male")
    bob.front_ref_prompt("suit", "man in a suit")
    bob.generate_ref("suit", "front")
    with pytest.raises(FileNotFoundError, match="bob_suit_front.png"):
        bob.back_ref_prompt("suit")


def test_accept_takes_any_attempt_opened_again(jane, tmp_path):
    older = jane.generate_ref("red dress", "front").filename
    jane.generate_ref("red dress", "front")
    jane.front_ref_prompt("red dress", "woman in a red dress with a belt")
    accept(Image.open(older))  # the file itself tells its fixed name
    assert sorted(os.listdir(tmp_path / "jane")) == ["jane_red dress_front.png", "metadata.json", "task-3.png"]


def test_accept_scene(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    scenes.scene_prompt(characters, "night cafe", "in a cafe")
    accept(scenes.generate_scene(characters, "night cafe", "16:9"))
    assert sorted(os.listdir(tmp_path / "scenes")) == ["metadata.json", "night cafe.png"]


def test_renaming_by_hand(jane, tmp_path):
    image = jane.generate_ref("red dress", "front")
    os.replace(image.filename, tmp_path / "jane" / "jane_red dress_front.png")
    jane.back_ref_prompt("red dress")


def test_accept_needs_the_fixed_name(tmp_path):
    Image.new("RGB", (1, 1)).save(tmp_path / "other.png")
    with pytest.raises(ValueError, match="rename it by hand"):
        accept(Image.open(tmp_path / "other.png"))


def test_scene_needs_the_reference_images(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    with pytest.raises(FileNotFoundError, match="jane_red dress_back.png"):
        scenes.scene_prompt({jane: {"tag": "red dress", "views": ["front", "back"]}}, "cafe", "in a cafe")
    assert not (tmp_path / "scenes" / "metadata.json").exists()


def test_scene(jane, calls, tmp_path):
    jane.back_ref_prompt("red dress", details="hair in ponytail")
    accept(jane.generate_ref("red dress", "back"))
    bob = make_client(tmp_path, "Bob", "male")
    bob.front_ref_prompt("suit", "man in a suit")
    accept(bob.generate_ref("suit", "front"))
    scenes = tmp_path / "scenes"

    client = SceneClient(str(scenes))
    prompt = client.scene_prompt({jane: {"tag": "red dress", "views": ["front", "back"]},
                                  bob: {"tag": "suit", "views": ["front"]}},
                                 "Night cafe", "Jane and Bob in a cafe")
    assert len(calls) == 3
    assert metadata(scenes)["night cafe.png"]["prompt"] == prompt
    client.generate_scene([bob, jane], "Night cafe", "16:9", model="nano-banana-pro")

    scene = calls[-1]
    assert (scene["aspect_ratio"], scene["model"], scene["prompt"]) == ("16:9", "nano-banana-pro", prompt)
    assert scene["images"] == ["https://jane-gallery/jane_red dress_front.png",  # as numbered in the prompt
                               "https://jane-gallery/jane_red dress_back.png",
                               "https://bob-gallery/bob_suit_front.png"]
    assert prompt.startswith("Photo: Jane is the female character shown in the attached image 1")
    assert ". Bob is" in prompt and ". Jane and Bob in a cafe. Take only" in prompt
    assert "image 1 (front) and image 2 (back)." in prompt
    assert "attached image 3 (front)." in prompt
    assert "ponytail" not in prompt  # details are for the reference views only
    assert "blonde" not in prompt and "man in a suit" not in prompt  # the images show the characters
    assert "makeup" not in prompt  # naming what a character does not have may make the model draw it
    saved = metadata(scenes)["night cafe.png"]
    assert saved["characters"]["Bob"] == {"tag": "suit", "views": ["front"]}
    assert (saved["aspect_ratio"], saved["generated_as"]) == ("16:9", "task-4.png")


def test_metadata_built_from_file_names(calls, tmp_path):
    jane = make_client(tmp_path, "Jane", "female")
    (tmp_path / "jane" / "jane_red dress_front.png").touch()
    build_metadata(jane.image_dir)
    with pytest.raises(ValueError, match="jane_red dress_front.png"):  # it has no prompt
        jane.generate_ref("red dress", "front")
    images = metadata(tmp_path / "jane")
    images["jane_red dress_front.png"]["description"] = "woman in a red dress"  # filled in by hand
    (tmp_path / "jane" / "metadata.json").write_text(json.dumps(images), encoding="utf-8")

    jane.back_ref_prompt("red dress")
    jane.generate_ref("red dress", "back")
    prompt = SceneClient(str(tmp_path / "scenes")).scene_prompt(
        {jane: {"tag": "red dress", "views": ["front"]}}, "cafe", "in a cafe")

    assert names(calls[0]["images"]) == ["jane_red dress_front.png"]
    assert "attached image 1 (front)." in prompt


def test_front_prompt_is_rebuilt_from_metadata(jane):
    prompt = jane.front_ref_prompt("white dress", "wearing a white dress", sources={"red dress": ["hair"]})
    assert jane.front_ref_prompt("white dress") == prompt
    assert "attached photo" not in jane.front_ref_prompt("white dress", sources={})
    assert "white dress" not in jane.front_ref_prompt("white dress", "", sources={"red dress": []})


def test_details_are_taken_from_metadata(jane):
    prompt = jane.back_ref_prompt("red dress", details="hair in ponytail")
    assert jane.back_ref_prompt("red dress") == prompt
    assert "ponytail" not in jane.back_ref_prompt("red dress", details="")


def test_model_is_taken_from_metadata(jane, calls):
    jane.generate_ref("red dress", "front", model="nano-banana-pro")
    jane.front_ref_prompt("red dress")  # a new prompt keeps the model
    jane.generate_ref("red dress", "front")
    assert calls[-1]["model"] == "nano-banana-pro"


def test_scene_is_rebuilt_from_metadata(jane, calls, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    with pytest.raises(ValueError, match="cafe"):
        scenes.scene_prompt(characters, "cafe")
    prompt = scenes.scene_prompt(characters, "cafe", "in a cafe")
    with pytest.raises(ValueError, match="aspect ratio"):
        scenes.generate_scene(characters, "cafe")
    scenes.generate_scene(characters, "cafe", "16:9", model="nano-banana-pro")
    assert scenes.scene_prompt(characters, "cafe") == prompt
    scenes.generate_scene(characters, "cafe")
    assert (calls[-1]["aspect_ratio"], calls[-1]["model"]) == ("16:9", "nano-banana-pro")


def test_scene_with_extras(jane, calls, tmp_path):
    room = str(tmp_path / "room.png")
    Image.new("RGB", (1, 1)).save(room)
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    prompt = scenes.scene_prompt(characters, "cafe", "reading in the room shown in image 2", extras=[room])
    assert "Take only the character from the attached image 1, not" in prompt
    assert scenes.scene_prompt(characters, "cafe") == prompt  # the extras are taken from metadata
    scenes.generate_scene(characters, "cafe", "16:9")
    assert calls[-1]["prompt"] == prompt
    assert calls[-1]["images"] == ["https://jane-gallery/jane_red dress_front.png", room]

    assert "attached image, not" in scenes.scene_prompt(characters, "cafe", extras=[])
    scenes.generate_scene(characters, "cafe")
    assert names(calls[-1]["images"]) == ["jane_red dress_front.png"]


def test_missing_extra_saves_nothing(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    with pytest.raises(FileNotFoundError, match="room.png"):
        scenes.scene_prompt({jane: {"tag": "red dress", "views": ["front"]}}, "cafe", "reading", extras=["room.png"])
    assert not (tmp_path / "scenes" / "metadata.json").exists()

def test_scene_genre_and_era(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    prompt = scenes.scene_prompt(characters, "cafe", "in a cafe", image_genre="movie still", image_era="1940s")
    assert prompt.startswith("1940s movie still: Jane is")
    assert prompt.endswith("Black and white film noir still, hard low-key lighting, deep shadows.")
    assert scenes.scene_prompt(characters, "cafe") == prompt  # taken from metadata
    assert scenes.scene_prompt(characters, "cafe", image_era="-").startswith("Movie still: ")
    with pytest.raises(ValueError, match="image_genre"):
        scenes.scene_prompt(characters, "cafe", image_genre="cartoon")
    assert metadata(tmp_path / "scenes")["cafe.png"]["image_genre"] == "movie still"


@pytest.mark.parametrize("old", ["image", "metadata", "both"])
def test_old_names_are_read_with_a_warning(jane, calls, tmp_path, old):
    directory = tmp_path / "jane"
    if old in ("image", "both"):
        (directory / "jane_red dress_front.png").rename(directory / "jane_red_dress_front.png")
    if old in ("metadata", "both"):
        path = directory / "metadata.json"
        path.write_text(path.read_text(encoding="utf-8").replace("jane_red dress_front", "jane_red_dress_front"),
                        encoding="utf-8")
    with pytest.warns(FutureWarning, match="rename it to jane_red dress_front.png"):
        jane.back_ref_prompt("red dress")
        jane.generate_ref("red dress", "back")
    image = "jane_red dress_front.png" if old == "metadata" else "jane_red_dress_front.png"
    assert names(calls[-1]["images"]) == [image]


def test_old_scene_metadata_is_read(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    prompt = scenes.scene_prompt(characters, "night cafe", "in a cafe")
    path = tmp_path / "scenes" / "metadata.json"
    path.write_text(path.read_text(encoding="utf-8").replace("night cafe.png", "night_cafe.png"), encoding="utf-8")
    with pytest.warns(FutureWarning, match="night cafe.png"):
        assert scenes.scene_prompt(characters, "night cafe") == prompt


def test_no_underscores_in_names(jane):
    with pytest.raises(ValueError, match="red_dress"):
        jane.front_ref_prompt("red_dress", "woman in a red dress")
