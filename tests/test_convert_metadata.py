"""convert_metadata on the formats of the older versions."""

import json

import pytest
from PIL import Image

from image_api import CharacterReferenceClient, RoomReferenceClient
from image_api.convert_metadata import convert, convert_metadata


def look(tag: str, views: list[str], retain: list[str] | None = None) -> dict:
    return {"tag": tag, "views": views, "retain": retain or []}


@pytest.mark.parametrize("old, new", [
    ({"gender": "female", "sources": {}}, []),
    ({"gender": "female", "sources": {"red dress": []}}, [look("red dress", ["front"])]),
    ({"gender": "female", "sources": {"red dress": [], "suit": ["shoes"]}},
     [look("red dress", ["front"]), look("suit", ["front"], ["shoes"])]),
    ({"sources": {"": ["overview"], "day": ["north", "west"]}},
     [look("", ["overview"]), look("day", ["north", "west"])]),
    ({"sources": {"day": [], "": [""]}}, [look("", [""])]),  # an object without a view
    ({"sources": ["from the door"]}, [look("", ["from the door"])]),  # objects before 0.1.0
    ({"sources": []}, []),
])
def test_sources(old, new):
    converted = convert({"a.png": {"prompt": "My prompt", **old}})
    assert converted == {"a.png": {"prompt": "My prompt", **old, "sources": new}}
    assert convert(converted) == converted


def test_scene():
    converted = convert({"cafe.png": {
        "characters": {"Jane": {"tag": "red dress", "views": ["front", "back"]},
                       "Bob": [{"tag": "suit", "views": ["front"]}, look("coat", ["front"], ["clothing"])]},
        "objects": {"kitchen": ["from the door"], "room": {"tag": "night", "views": ["north"]}}}})
    assert converted == {"cafe.png": {
        "characters": {"Jane": [look("red dress", ["front", "back"])],
                       "Bob": [look("suit", ["front"]), look("coat", ["front"], ["clothing"])]},
        "objects": {"kitchen": [look("", ["from the door"])], "room": [look("night", ["north"])]}}}
    assert convert(converted) == converted


def test_files_are_converted_once_with_a_backup(tmp_path, capsys):
    old = {"jane_red dress_front.png": {"name": "Jane", "tag": "red dress", "view": "front"},
           "jane_café_front.png": {"gender": "female", "sources": {"red dress": ["shoes"]}, "description": "in a café"}}
    jane = tmp_path / "story" / "jane"
    jane.mkdir(parents=True)
    path = jane / "metadata.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    convert_metadata(str(tmp_path))
    convert_metadata(str(tmp_path))  # must not replace the backup by the converted file
    assert json.loads((jane / "metadata.json.bak").read_text(encoding="utf-8")) == old
    assert json.loads(path.read_text(encoding="utf-8")) == convert(old)
    assert "Converted" in (shown := capsys.readouterr().out) and "Nothing to convert" in shown


@pytest.mark.parametrize("make, tag, view, old", [
    (lambda path: CharacterReferenceClient("Jane", path, "gallery", gender="female"), "red dress", "back",
     {"red dress": []}),
    (lambda path: RoomReferenceClient("room", path, "gallery"), "day", "west", {"day": ["north"]})])
def test_clients_need_and_read_the_converted_metadata(tmp_path, make, tag, view, old):
    client = make(str(tmp_path))
    source_view = "front" if view == "back" else "north"
    Image.new("RGB", (1, 1)).save(tmp_path / f"{client.name.lower()}_{tag}_{source_view}.png")
    prompt = client.derived_ref_prompt(tag, view, sources={"tag": tag, "views": [source_view]})
    path = tmp_path / "metadata.json"
    images = json.loads(path.read_text(encoding="utf-8"))
    images[f"{client.name.lower()}_{tag}_{view}.png"]["sources"] = old
    path.write_text(json.dumps(images), encoding="utf-8")
    with pytest.raises(ValueError, match="convert_metadata"):
        client.derived_ref_prompt(tag, view)
    convert_metadata(str(tmp_path))
    assert client.derived_ref_prompt(tag, view) == prompt
