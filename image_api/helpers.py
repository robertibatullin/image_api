"""What ``ReferenceImageClient`` and ``SceneClient`` share: the metadata of the images and the generation from it."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from PIL import Image

if TYPE_CHECKING:  # only for the annotations: image_web_api_client imports this module
    from image_api.image_web_api_client import ImageWebAPIClient

DEFAULT_MODEL = "nano-banana-3"

METADATA_FILE = "metadata.json"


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
    """The metadata of ``file_name`` in ``image_dir``, empty if there is none."""
    return load_json(os.path.join(image_dir, METADATA_FILE)).get(file_name, {})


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

    Without ``model``, the one in ``metadata`` is used, or ``DEFAULT_MODEL``.
    """
    model = model or metadata.get("model", DEFAULT_MODEL)
    image = web_client.get_image_nanobanana(model, metadata["prompt"], aspect_ratio, images=images)
    save_metadata(web_client.destination_dir, file_name,
                  {**metadata, "model": model, "generated_as": os.path.basename(image.filename)})
    print(f"If you like the image, rename it to {file_name}")
    return image


def join(items: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def accept(image, file_name):
    """Give an image you like its fixed name, replacing an earlier one."""
    os.replace(image.filename, os.path.join(os.path.dirname(image.filename), file_name))
