"""What the reference clients and ``SceneClient`` share: the names and the metadata of the images, the generation."""

from __future__ import annotations

import json
import os
import warnings
from typing import TYPE_CHECKING

from PIL import Image
from PIL.PngImagePlugin import PngInfo

if TYPE_CHECKING:  # only for the annotations: image_web_api_client imports this module
    from image_api.image_web_api_client import ImageWebAPIClient

DEFAULT_MODEL = "nano-banana-3"

METADATA_FILE = "metadata.json"

FIXED_NAME = "fixed_name"
"""The text field of a generated PNG that ``accept`` takes its new name from."""


def fixed_file_name(*parts: str) -> str:
    """The name of an accepted image: ``jane_red dress_front.png`` for ``("Jane", "red dress", "front")``.

    Raises:
        ValueError: If a part contains an underscore, which only separates the parts.
    """
    for part in parts:
        if "_" in part:
            raise ValueError(f"No underscores in '{part}', please: they separate the parts of the file name.  "
                             "Use spaces.")
    return "_".join(" ".join(part.lower().split()) for part in parts) + ".png"


def old_file_name(file_name: str) -> str:
    """What ``fixed_file_name`` was before version 0.0.14: with underscores for the spaces too."""
    return file_name.replace(" ", "_")


def warn_old_name(old: str, new: str) -> None:
    """Warn that something is still found under its old name.  A FutureWarning: Python hides most DeprecationWarnings."""
    warnings.warn(f"The file name {old} is deprecated, rename it to {new}", FutureWarning, stacklevel=3)


def load_json(path: str) -> dict:
    """The dictionary saved in the file ``path``, empty if there is no such file."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, data: dict) -> None:
    """Save ``data`` to the file ``path``, making its directory if missing."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def save_metadata(image_dir: str, file_name: str, metadata: dict) -> None:
    """Save ``metadata`` under ``file_name`` in the ``METADATA_FILE`` of ``image_dir``."""
    path = os.path.join(image_dir, METADATA_FILE)
    save_json(path, {**load_json(path), file_name: metadata})


def load_metadata(image_dir: str, file_name: str) -> dict:
    """The metadata of ``file_name`` in ``image_dir``, also under its old name; empty if there is none."""
    path = os.path.join(image_dir, METADATA_FILE)
    images = load_json(path)
    old_name = old_file_name(file_name)
    if file_name not in images and old_name in images:
        warn_old_name(f"{old_name} in {path}", file_name)
        return images[old_name]
    return images.get(file_name, {})


def save_prompt(image_dir: str, file_name: str, metadata: dict) -> None:
    """Save the metadata of a new prompt, keeping the model and the aspect ratio that the image was made with."""
    saved = load_metadata(image_dir, file_name)
    kept = {key: saved[key] for key in ("model", "aspect_ratio") if key in saved}
    save_metadata(image_dir, file_name, {**kept, **metadata, "generated_as": None})


def saved_prompt(image_dir: str, file_name: str) -> dict:
    """The metadata of ``file_name``, checked to hold a prompt that an image can be generated from."""
    metadata = load_metadata(image_dir, file_name)
    # References without "sources" are from build_reference_metadata or an older version.
    if "prompt" not in metadata or not ("sources" in metadata or "characters" in metadata):
        raise ValueError(f"No prompt to generate {file_name} from in {image_dir}: build it first.")
    return metadata


def generate(web_client: ImageWebAPIClient, file_name: str, metadata: dict, model: str | None, aspect_ratio: str,
             images: list[str]) -> Image.Image:
    """Generate an image from the prompt in ``metadata`` and save what it was made from.

    Without ``model``, the one in ``metadata`` is used, or ``DEFAULT_MODEL``.  ``file_name`` is written into the image
    file, for ``accept``.
    """
    model = model or metadata.get("model", DEFAULT_MODEL)
    image = web_client.get_image_nanobanana(model, metadata["prompt"], aspect_ratio, images=images)
    info = PngInfo()
    info.add_text(FIXED_NAME, file_name)
    image.save(image.filename, "PNG", pnginfo=info)
    image.info[FIXED_NAME] = file_name
    save_metadata(web_client.destination_dir, file_name,
                  {**metadata, "model": model, "generated_as": os.path.basename(image.filename)})
    print(f"If you like the image, accept it or rename it to {file_name}")
    return image


def join(items: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def accept(image: Image.Image) -> None:
    """Give an image you like its fixed name, replacing an earlier one.

    Args:
        image: As returned by ``generate``, or its file opened again with ``Image.open``.

    Raises:
        ValueError: If the image file does not tell its fixed name.
    """
    if FIXED_NAME not in image.info:
        raise ValueError(f"{image.filename} does not tell its fixed name: rename it by hand.")
    image.load()  # closes the file, which Windows can't rename while it is open
    os.replace(image.filename, os.path.join(os.path.dirname(image.filename), image.info[FIXED_NAME]))
