"""Build the metadata of existing reference images from their file names, so that ReferenceImageClient can use them.

Usage
-----
::

    python -m image_api.build_reference_metadata ./jane

The files must be named as ``ReferenceImageClient`` names them: ``<name>_<tag>_<view>.png``, in lower case, where the
tag may contain underscores and the view is one of ``POSES``.  Any other file is reported and left out.

Only what the name tells is saved: name, tag and view.  Images that are in the metadata already keep their
description.  Then add a ``description`` to each front view by hand: ``scene_prompt`` needs it for its prompt.  You may
also add ``details`` to any view.
"""

import argparse
import os
import re

from image_api.image_web_api_client import UPLOADS_FILE, load_json, save_json
from image_api.reference_image_client import METADATA_FILE, POSES

FILE_NAME = re.compile(rf"([^_\s]+)_([^_\s]+(?:_[^_\s]+)*)_({'|'.join(POSES)})\.png")


def build_metadata(image_dir: str) -> None:
    """Add the reference images of ``image_dir`` that have no metadata yet to its ``METADATA_FILE``."""
    path = os.path.join(image_dir, METADATA_FILE)
    images = load_json(path)
    added = 0
    for file_name in sorted(os.listdir(image_dir)):
        if file_name in images or file_name in (METADATA_FILE, UPLOADS_FILE):
            continue
        if not os.path.isfile(os.path.join(image_dir, file_name)):
            continue
        match = FILE_NAME.fullmatch(file_name)
        if not match or file_name != file_name.lower():  # the client looks for lower-case names only
            print(f"Warning: {file_name} is skipped, its name is not like <name>_<tag>_<view>.png in lower case, "
                  f"with the view {', '.join(POSES)}")
            continue
        name, tag, view = match.groups()
        images[file_name] = {"name": name, "tag": tag.replace("_", " "), "view": view}
        added += 1
    if added:
        save_json(path, images)
    print(f"{added} images added to {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the metadata of reference images from their file names.")
    parser.add_argument("image_dir", help="the directory of the images")
    build_metadata(parser.parse_args().image_dir)
