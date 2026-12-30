"""Build the metadata of existing reference images from their file names, so that CharacterReferenceClient can use them.

Usage
-----
::

    python -m image_api.build_reference_metadata ./jane

The files must be named as ``CharacterReferenceClient`` names them: ``<name>_<tag>_<view>.png``, in lower case, where the
view is one of ``POSES``.  The old names, with underscores for the spaces in the tag, are read with a warning.  Any
other file is reported and left out.

Only what the name tells is saved: name, tag and view.  Images that are in the metadata already keep their
description.
"""

import argparse
import os
import re

from image_api.helpers import METADATA_FILE, fixed_file_name, load_json, old_file_name, save_json, warn_old_name
from image_api.image_web_api_client import UPLOADS_FILE
from image_api.reference_clients.character_reference_client import POSES

FILE_NAME = re.compile(rf"([^_]+)_(.+)_({'|'.join(POSES)})\.png")


def build_metadata(image_dir: str) -> None:
    """Add the reference images of ``image_dir`` that have no metadata yet to its ``METADATA_FILE``."""
    path = os.path.join(image_dir, METADATA_FILE)
    images = load_json(path)
    added = 0
    for file_name in sorted(os.listdir(image_dir)):
        if file_name in images or old_file_name(file_name) in images or file_name in (METADATA_FILE, UPLOADS_FILE):
            continue
        if not os.path.isfile(os.path.join(image_dir, file_name)):
            continue
        match = FILE_NAME.fullmatch(file_name)
        if match:
            name, tag, view = match.groups()
            tag = tag.replace("_", " ")
            fixed_name = fixed_file_name(name, tag, view)
        if not match or file_name not in (fixed_name, old_file_name(fixed_name)):  # the client looks for these only
            print(f"Warning: {file_name} is skipped, its name is not like <name>_<tag>_<view>.png in lower case, "
                  f"with the view {', '.join(POSES)}")
            continue
        if file_name != fixed_name:
            warn_old_name(file_name, fixed_name)
        images[file_name] = {"name": name, "tag": tag, "view": view}
        added += 1
    if added:
        save_json(path, images)
    print(f"{added} images added to {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the metadata of reference images from their file names.")
    parser.add_argument("image_dir", help="the directory of the images")
    build_metadata(parser.parse_args().image_dir)
