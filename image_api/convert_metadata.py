"""Convert the metadata saved by the versions before 0.2.0, whose references were given in different ways.

Usage
-----
::

    python -m image_api.convert_metadata ./story_of_jane

Every ``METADATA_FILE`` in the directory and its subdirectories is converted.  The original is kept next to it as
``metadata.json.bak``.  Files converted already are left as they are, so it does no harm to run it again.

Only ``sources``, ``characters`` and ``objects`` are changed, into lists of looks, see ``reference_client_base``::

    {"red dress": ["shoes"]}  ->  [{"tag": "red dress", "views": ["front"], "retain": ["shoes"]}]  # a character
    {"day": ["north"]}        ->  [{"tag": "day", "views": ["north"], "retain": []}]               # a room, object...
"""

import argparse
import os
import shutil

from image_api.helpers import METADATA_FILE, load_json, save_json


def _look(tag: str = "", views: list[str] = (), retain: list[str] = ()) -> dict:
    return {"tag": tag, "views": list(views), "retain": list(retain)}


def _converted_looks(looks: dict | list) -> list[dict]:
    """The looks of a character or an object in a scene: one look, a list of them, or only the views."""
    if isinstance(looks, dict):
        looks = [looks]
    if all(isinstance(look, dict) for look in looks):
        return [_look(**look) for look in looks]
    return [_look(views=looks)]


def _converted_sources(sources: dict | list, of_character: bool) -> list[dict]:
    """The sources of a reference: by their tags, what to retain from a character's front view, or else the views."""
    if isinstance(sources, list) or "views" in sources:  # only the views, as first saved for objects, or converted
        return _converted_looks(sources)
    if of_character:
        return [_look(tag, ["front"], retain) for tag, retain in sources.items()]
    return [_look(tag, views) for tag, views in sources.items() if views]


def convert(images: dict) -> dict:
    """The content of a ``METADATA_FILE`` in the new style."""
    converted = {}
    for file_name, metadata in images.items():
        metadata = dict(metadata)
        if "sources" in metadata:  # only characters have a gender
            metadata["sources"] = _converted_sources(metadata["sources"], "gender" in metadata)
        for key in ("characters", "objects"):
            if key in metadata:
                metadata[key] = {name: _converted_looks(looks) for name, looks in metadata[key].items()}
        converted[file_name] = metadata
    return converted


def convert_metadata(directory: str) -> None:
    """Convert every ``METADATA_FILE`` in ``directory`` and its subdirectories."""
    for parent, _, file_names in os.walk(directory):
        if METADATA_FILE not in file_names:
            continue
        path = os.path.join(parent, METADATA_FILE)
        images = load_json(path)
        converted = convert(images)
        if converted == images:
            print(f"Nothing to convert in {path}")
            continue
        shutil.copy2(path, f"{path}.bak")
        save_json(path, converted)
        print(f"Converted {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Convert the metadata of older versions.")
    parser.add_argument("directory", help="the directory of the images, or one that contains several of them")
    convert_metadata(parser.parse_args().directory)
