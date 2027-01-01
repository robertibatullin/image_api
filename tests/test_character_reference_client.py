"""CharacterReferenceClient and SceneClient with the image generation and the uploads faked."""

import inspect
import json
import os

import pytest
from PIL import Image

from image_api.build_reference_metadata import build_metadata
from image_api.helpers import accept
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.character_reference_client import CharacterReferenceClient
from image_api.reference_clients.object_reference_client import ObjectReferenceClient
from image_api.reference_clients.reference_client_base import ReferenceClientBase
from image_api.reference_clients.room_reference_client import RoomReferenceClient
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
    return CharacterReferenceClient(name, str(tmp_path / name.lower()), f"{name.lower()}-gallery", gender=gender)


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


@pytest.mark.parametrize("view, phrase", [("back", "back"), ("side", "side"), ("left", "left side"),
                                          ("right", "right side")])
def test_other_views_are_made_from_the_front(jane, calls, tmp_path, view, phrase):
    if view == "back":
        jane.back_ref_prompt("red dress", description="hair in ponytail")
    else:
        jane.side_ref_prompt("red dress", view, description="hair in ponytail")
    jane.generate_ref("red dress", view)
    assert names(calls[1]["images"]) == ["jane_red dress_front.png"]
    assert f"{phrase} view of the same female character" in calls[1]["prompt"]
    assert "hair in ponytail" in calls[1]["prompt"]
    assert metadata(tmp_path / "jane")[f"jane_red dress_{view}.png"]["description"] == "hair in ponytail"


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


def edit_description(directory, file_name: str, description: str) -> None:
    """Change a description in the metadata file, as if by hand."""
    images = metadata(directory)
    images[file_name]["description"] = description
    (directory / "metadata.json").write_text(json.dumps(images), encoding="utf-8")


def test_prompts_are_rebuilt_from_an_edited_description(jane, tmp_path):
    directory = tmp_path / "jane"
    edit_description(directory, "jane_red dress_front.png", "woman in a long red dress")
    prompt = jane.front_ref_prompt("red dress")
    assert prompt.startswith("Full-length photo: woman in a long red dress. Standing")
    assert metadata(directory)["jane_red dress_front.png"]["prompt"] == prompt

    for view, build in (("back", jane.back_ref_prompt), ("left", lambda tag: jane.side_ref_prompt(tag, "left"))):
        assert "ponytail" in jane.derived_ref_prompt("red dress", view, "hair in ponytail",
                                                     {"tag": "red dress", "views": ["front"]})
        edit_description(directory, f"jane_red dress_{view}.png", "hair in a bun")
        prompt = build("red dress")
        assert "hair in a bun. " in prompt and "ponytail" not in prompt
    assert "bun" not in jane.back_ref_prompt("red dress", "")  # an empty one drops the saved one

    jane.front_ref_prompt("cafe", "in a cafe", sources={"tag": "red dress", "views": ["front"], "retain": ["shoes"]})
    edit_description(directory, "jane_cafe_front.png", "in a bar")
    for prompt in (jane.front_ref_prompt("cafe"), jane.derived_ref_prompt("cafe", "front")):  # the sources are kept
        assert "as in the attached photo in a bar. The face, body proportions and shoes should" in prompt
    assert jane.front_ref_prompt("cafe", sources=[]).startswith("Full-length photo: in a bar. Standing")


def test_scene_is_rebuilt_from_an_edited_description(jane, tmp_path):
    scenes = SceneClient(str(tmp_path / "scenes"))
    characters = {jane: {"tag": "red dress", "views": ["front"]}}
    scenes.scene_prompt(characters, "cafe", "in a cafe")
    edit_description(tmp_path / "scenes", "cafe.png", "in a bar")
    prompt = scenes.scene_prompt(characters, "cafe")
    assert "In a bar." in prompt and "cafe" not in prompt


@pytest.mark.parametrize("method", ["__init__", "base_ref_prompt", "derived_ref_prompt", "generate_ref", "add_ref",
                                    "reference"])
@pytest.mark.parametrize("client", [CharacterReferenceClient, ObjectReferenceClient, RoomReferenceClient])
def test_same_order_of_arguments_in_all_clients(client, method):
    def positional(cls):
        return [name for name, parameter in inspect.signature(getattr(cls, method)).parameters.items()
                if parameter.kind is not parameter.KEYWORD_ONLY]
    assert positional(client) == positional(ReferenceClientBase)


def test_aspect_ratio_of_a_character(jane, calls):
    jane.generate_ref("red dress", "front", "3:4", "nano-banana-pro")
    assert (calls[-1]["aspect_ratio"], calls[-1]["model"]) == ("3:4", "nano-banana-pro")
    jane.generate_ref("red dress", "front")
    assert calls[-1]["aspect_ratio"] == "9:16"


def test_new_look_from_one_source(jane, calls):
    jane.front_ref_prompt("white dress", "woman in a white dress",
                          sources={"tag": "red dress", "views": ["front"], "retain": ["hair", "shoes"]})
    jane.generate_ref("white dress", "front")
    assert names(calls[1]["images"]) == ["jane_red dress_front.png"]
    assert ("The face, body proportions, hair and shoes should look exactly the same as in the attached photo."
            in calls[1]["prompt"])


@pytest.mark.parametrize("gender, person", [("female", "woman"), ("male", "man"), ("robot", "robot character")])
def test_derived_look_names_the_person(jane, gender, person):
    jane.gender = gender
    prompt = jane.front_ref_prompt("cafe", "sitting in a cafe", sources={"tag": "red dress", "views": ["front"]})
    assert prompt.startswith(f"Full-length photo: The same {person} as in the attached photo sitting in a cafe. ")


def test_new_look_from_several_sources(jane, calls):
    jane.front_ref_prompt("white dress", "wearing a white dress", sources={"tag": "red dress", "views": ["front"]})
    accept(jane.generate_ref("white dress", "front"))
    jane.front_ref_prompt("cafe", "in a cafe",
                          sources=[{"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]},
                                   {"tag": "red dress", "views": ["front"], "retain": ["clothing"]}])
    jane.generate_ref("cafe", "front")
    assert calls[2]["prompt"].startswith("Full-length photo: The same woman as in the attached photos in a cafe. ")
    assert names(calls[2]["images"]) == ["jane_white dress_front.png", "jane_red dress_front.png"]
    assert ("The face, body proportions and hairstyle should look exactly the same as in attached photo 1. "
            "The clothing should look exactly the same as in attached photo 2." in calls[2]["prompt"])


def test_back_from_the_back_of_another_look(jane, calls, tmp_path):
    (tmp_path / "jane" / "jane_red dress_back.png").touch()
    back = {"tag": "red dress", "views": ["back"]}
    prompt = jane.derived_ref_prompt("cafe", "back", "in a black coat", sources=back)
    assert prompt.startswith("Full-length photo: The same woman as in the attached photo in a black coat. The body "
                             "proportions should look exactly the same as in the attached photo. Standing straight with "
                             "the back to the camera")
    assert "face" not in prompt  # the attached photo does not show it
    jane.generate_ref("cafe", "back")
    assert names(calls[-1]["images"]) == ["jane_red dress_back.png"]
    assert metadata(tmp_path / "jane")["jane_cafe_back.png"]["sources"] == [{**back, "retain": []}]


def test_several_views_of_a_source(jane, calls, tmp_path):
    for file_name in ("red dress_back", "white dress_front"):
        (tmp_path / "jane" / f"jane_{file_name}.png").touch()
    red = {"tag": "red dress", "views": ["front", "back"]}
    prompt = jane.derived_ref_prompt("cafe", "left", sources=[red, {"tag": "white dress", "views": ["front"],
                                                                    "retain": ["hairstyle"]}])
    assert ("The face and body proportions should look exactly the same as in attached photos 1 and 2. "
            "The hairstyle should look exactly the same as in attached photo 3." in prompt)
    jane.generate_ref("cafe", "left")
    assert names(calls[-1]["images"]) == ["jane_red dress_front.png", "jane_red dress_back.png",
                                          "jane_white dress_front.png"]
    prompt = jane.derived_ref_prompt("red dress", "left", sources=red)
    assert "left side view of the same female character as in the attached front and back view photos. Body" in prompt


@pytest.mark.parametrize("sources", [{"red dress": ["clothing"]}, {"tag": "red dress"}, {"views": []}, ["front"],
                                     {"views": "front"}, {"views": ["front"], "retain": "hair"}])
def test_not_a_look(jane, tmp_path, sources):
    with pytest.raises(ValueError, match="Not a look of Jane"):
        jane.derived_ref_prompt("cafe", "front", sources=sources)
    with pytest.raises(ValueError, match="Not a look of Jane"):
        SceneClient(str(tmp_path / "scenes")).scene_prompt({jane: sources}, "cafe", "in a cafe")
    assert list(metadata(tmp_path / "jane")) == ["jane_red dress_front.png"]


def test_new_look_without_description(jane, calls, tmp_path):
    prompt = jane.derived_ref_prompt("copy", "front",
                                     sources={"tag": "red dress", "views": ["front"], "retain": ["clothing"]})
    assert prompt.startswith("Full-length photo: The same woman as in the attached photo. "
                             "The face, body proportions and clothing should look exactly")
    assert metadata(tmp_path / "jane")["jane_copy_front.png"]["description"] == ""
    jane.generate_ref("copy", "front")
    assert calls[1]["prompt"] == prompt


@pytest.mark.parametrize("sources", [None, []])
def test_mandatory_description_and_sources(jane, tmp_path, sources):
    with pytest.raises(ValueError, match="sources"):
        jane.derived_ref_prompt("cafe", "front", "in a cafe", sources=sources)
    with pytest.raises(ValueError, match="description"):
        jane.front_ref_prompt("cafe", "", sources=sources)
    assert list(metadata(tmp_path / "jane")) == ["jane_red dress_front.png"]


def test_second_source_needs_something_to_retain(jane):
    with pytest.raises(ValueError, match="white dress"):
        jane.front_ref_prompt("cafe", "woman in a cafe",
                              sources=[{"tag": "red dress", "views": ["front"]},
                                       {"tag": "white dress", "views": ["front"]}])


def test_missing_source_saves_nothing(jane, tmp_path):
    with pytest.raises(FileNotFoundError, match="jane_white dress_front.png"):
        jane.front_ref_prompt("cafe", "woman in a cafe",
                              sources={"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]})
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
    jane.back_ref_prompt("red dress", description="hair in ponytail")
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
    assert saved["characters"]["Bob"] == [{"tag": "suit", "views": ["front"], "retain": []}]
    assert (saved["aspect_ratio"], saved["generated_as"]) == ("16:9", "task-4.png")


def test_scene_combines_looks_of_a_character(jane, calls, tmp_path):
    for tag, view in (("red dress", "back"), ("white dress", "front")):
        (tmp_path / "jane" / f"jane_{tag}_{view}.png").touch()
    bob = make_client(tmp_path, "Bob", "male")
    (tmp_path / "bob" / "bob_suit_front.png").touch()
    looks = [{"tag": "red dress", "views": ["front", "back"], "retain": ["clothing"]},
             {"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]}]
    scenes = SceneClient(str(tmp_path / "scenes"))
    prompt = scenes.scene_prompt({jane: looks}, "cafe", "in a cafe")
    assert ("Jane is the female character shown in the attached image 1 (front), image 2 (back) and image 3 (front). "
            "Jane's face, body proportions and clothing should look exactly the same as in images 1 and 2. "
            "Jane's hairstyle should look exactly the same as in image 3. In a cafe." in prompt)
    assert "overall look" not in prompt  # it would contradict taking parts from different looks
    assert metadata(tmp_path / "scenes")["cafe.png"]["characters"] == {"Jane": looks}
    scenes.generate_scene([jane], "cafe", "16:9")
    assert names(calls[-1]["images"]) == ["jane_red dress_front.png", "jane_red dress_back.png",
                                          "jane_white dress_front.png"]

    prompt = scenes.scene_prompt({jane: looks, bob: {"tag": "suit", "views": ["front"]}}, "joke", "Bob tells a joke")
    assert "Bob is the male character shown in the attached image 4 (front). Bob tells a joke." in prompt
    assert "Keep the face, body proportions and overall look of Bob exactly the same." in prompt


def test_second_look_in_a_scene_needs_something_to_retain(jane, tmp_path):
    (tmp_path / "jane" / "jane_white dress_front.png").touch()
    looks = [{"tag": "red dress", "views": ["front"]}, {"tag": "white dress", "views": ["front"]}]
    with pytest.raises(ValueError, match="white dress"):
        SceneClient(str(tmp_path / "scenes")).scene_prompt({jane: looks}, "cafe", "in a cafe")
    assert not (tmp_path / "scenes" / "metadata.json").exists()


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


def test_image_saved_by_hand_needs_no_metadata(calls, tmp_path):
    jane = make_client(tmp_path, "Jane", "female")
    (tmp_path / "jane" / "jane_red dress_front.jpg").touch()
    assert os.path.basename(jane.reference("red dress", "front")) == "jane_red dress_front.jpg"
    jane.back_ref_prompt("red dress")
    jane.generate_ref("red dress", "back")
    assert names(calls[0]["images"]) == ["jane_red dress_front.jpg"]


def test_model_is_taken_from_metadata(jane, calls):
    jane.generate_ref("red dress", "front", model="nano-banana-pro")
    jane.front_ref_prompt("red dress", "woman in a red dress")  # a new prompt keeps the model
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


def test_no_underscores_in_names(jane):
    with pytest.raises(ValueError, match="red_dress"):
        jane.front_ref_prompt("red_dress", "woman in a red dress")


def test_only_known_views(jane, tmp_path):
    for call in (lambda: jane.base_ref_prompt("red dress", "top", "a woman"), lambda: jane.reference("red dress", "top"),
                 lambda: jane.derived_ref_prompt("red dress", "top", sources={"tag": "red dress", "views": ["front"]}),
                 lambda: jane.add_ref(str(tmp_path / "jane" / "jane_red dress_front.png"), "red dress", "top")):
        with pytest.raises(ValueError, match="No view 'top'"):
            call()
    with pytest.raises(ValueError, match="No side view 'front'"):
        jane.side_ref_prompt("red dress", "front")


def test_tag_is_optional(jane, calls):
    jane.front_ref_prompt("", "a woman")
    accept(jane.generate_ref(view="front"))
    assert os.path.basename(jane.reference(view="front")) == "jane_front.png"
    jane.back_ref_prompt("")
    jane.generate_ref(view="back")
    assert names(calls[-1]["images"]) == ["jane_front.png"]
