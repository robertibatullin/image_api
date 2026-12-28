"""Reference images of a character - front, back and side views in different looks - and scenes made from them.

Usage
-----
::

    from image_api.reference_image_client import ReferenceImageClient, make_scene

    jane = ReferenceImageClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    jane.make_front_ref(description="30-years old blonde woman in a red dress", tag="red dress")
    # Like it?  Rename the file to jane_red_dress_front.png, else run the cell again.
    jane.make_back_ref(tag="red dress", details="hair in ponytail")
    # Rename to jane_red_dress_back.png.

    # The same woman in another look:
    jane.make_front_ref(description="woman in a white dress", tag="white dress",
                        source_tag="red dress", retain=["hair", "makeup", "shoes"])

    make_scene({jane: {"tag": "red dress", "views": ["front", "back"]}},
               description="sitting in a cafe at night, with her back reflected in the cafe's window",
               aspect_ratio="16:9", image_dir="./scenes")

Each call shows the prompt and the attached images first, and asks whether to send them.  If you cancel, nothing is
uploaded, generated or saved, and the call returns None.

Metadata
--------
Each image directory has a ``METADATA_FILE``: file name -> how the image was made.  A reference is described under
its fixed name, ``<name>_<tag>_<view>.png``, and each new attempt overwrites the description: it is always that of
the latest attempt, whose original file name is kept as ``generated_as``.

For reference images that have no metadata, build it from their file names: see ``build_reference_metadata``.
"""

import os
from dataclasses import dataclass, field

from PIL import Image

from image_api.image_web_api_client import ImageWebAPIClient, load_json, save_json

DEFAULT_MODEL = "nano-banana-3"

REFERENCE_ASPECT_RATIO = "9:16"

METADATA_FILE = "metadata.json"

POSES = {
    "front": "Standing straight frontal against a white backdrop, looking straight into the camera.",
    "back": "Standing straight with the back to the camera against a white backdrop, looking away from the camera.",
    "side": "Standing straight in profile against a white backdrop, looking straight ahead.",
}
"""The views of a character, and how the prompt describes them."""

PHOTO_STYLE = ("Shot on a full-frame digital camera, uniform lighting, sharp focus, "
               "true-to-life color and skin texture.")


@dataclass(eq=False)  # compared by identity, so that the clients can be the keys of make_scene's characters
class ReferenceImageClient:
    """Makes the reference images of one character.

    Args:
        name:              The character's name.
        gender:            ``female``, ``male``..., as the prompts should call it.
        image_dir:         The directory of the character's images and metadata, made if missing.
        postimage_gallery: The gallery of your postimages.org account that the references are uploaded to.
        model:             The nanobanana.io model ID.
        resolution:        ``1k``, ``2k``..., as the model takes it.
    """

    name: str
    gender: str
    image_dir: str
    postimage_gallery: str
    model: str = DEFAULT_MODEL
    resolution: str = "1k"
    web_client: ImageWebAPIClient = field(init=False, repr=False)

    def __post_init__(self):
        os.makedirs(self.image_dir, exist_ok=True)
        self.web_client = ImageWebAPIClient(self.postimage_gallery, self.image_dir, self.resolution)

    def make_front_ref(self, description: str, tag: str, source_tag: str | None = None,
                       retain: list[str] | None = None) -> Image.Image | None:
        """Generate the front view of a look, which its other views are made from.

        Args:
            description: The character in this look.
            tag:         The name of this look.
            source_tag:  The look whose front view shows the same character; none for the character's first image.
            retain:      What to keep from ``source_tag`` besides the face and the body proportions.

        Returns:
            The image, saved in ``image_dir`` under a temporary name, or None if you cancel.

        Raises:
            ValueError: If ``retain`` is given without ``source_tag``.
            FileNotFoundError: If ``source_tag`` has no front view.
        """
        if retain and not source_tag:
            raise ValueError("retain needs source_tag: the look to retain it from.")
        prompt = f"Full-length photo: {description}. "
        if source_tag:
            retained = _join(["face", "body proportions", *(retain or [])])
            prompt += f"The {retained} should look exactly the same as in the attached photo. "
        return self._make_ref("front", tag, prompt, source_tag,
                              description=description, retain=retain or [])

    def make_back_ref(self, tag: str, details: str | None = None) -> Image.Image | None:
        """Generate the back view of the look ``tag`` from its front view.

        Args:
            tag:     The look, as given to ``make_front_ref``.
            details: What the front view does not show.

        Returns:
            The image, saved in ``image_dir`` under a temporary name, or None if you cancel.

        Raises:
            FileNotFoundError: If ``tag`` has no front view.
        """
        return self._make_view("back", tag, details)

    def make_side_ref(self, tag: str, details: str | None = None) -> Image.Image | None:
        """Generate the side view of the look ``tag`` from its front view, like ``make_back_ref``."""
        return self._make_view("side", tag, details)

    def reference(self, tag: str, view: str) -> tuple[str, dict]:
        """The path and the metadata of a reference image.

        Raises:
            FileNotFoundError: If it is not generated, or not renamed to its fixed name.
        """
        file_name = self._file_name(tag, view)
        path = os.path.join(self.image_dir, file_name)
        metadata = load_json(os.path.join(self.image_dir, METADATA_FILE)).get(file_name)
        if metadata is None or not os.path.exists(path):
            raise FileNotFoundError(f"No {view} view of {self.name} in '{tag}': generate it, "
                                    f"then rename the image you like to {path}")
        return path, metadata

    def _make_view(self, view: str, tag: str, details: str | None) -> Image.Image | None:
        prompt = (f"Full-length photo: {view} view of the same {self.gender} character as in the attached front view "
                  "photo. Body proportions, hair, clothing, shoes and everything else should be consistent with it. ")
        if details:
            prompt += f"Details: {details}. "
        return self._make_ref(view, tag, prompt, tag, details=details)

    def _make_ref(self, view: str, tag: str, prompt: str, source_tag: str | None,
                  **metadata) -> Image.Image | None:
        """Generate a view from ``prompt`` and the front view of ``source_tag``, and save its metadata."""
        images = [self.reference(source_tag, "front")[0]] if source_tag else None
        prompt += f"{POSES[view]} {PHOTO_STYLE}"
        if not _confirm_sending(prompt, images or []):
            return None
        image = self.web_client.get_image_nanobanana(self.model, prompt, REFERENCE_ASPECT_RATIO, images=images)
        file_name = self._file_name(tag, view)
        _save_metadata(self.image_dir, file_name, image, {
            "name": self.name, "gender": self.gender, "tag": tag, "view": view, "source_tag": source_tag, **metadata,
            "model": self.model, "prompt": prompt})
        print(f"If you like the image, rename it to {file_name}")
        return image

    def _file_name(self, tag: str, view: str) -> str:
        return "_".join(f"{self.name} {tag} {view}".lower().split()) + ".png"


def make_scene(characters: dict[ReferenceImageClient, dict], description: str, aspect_ratio: str, image_dir: str,
               model: str = DEFAULT_MODEL, resolution: str = "1k") -> Image.Image | None:
    """Generate a scene with one or several characters from their reference images.

    Args:
        characters:   The look and the views to attach for each character:
                      ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.
        description:  What happens in the scene.  With several characters, call them by their names.
        aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.
        image_dir:    The directory of the scenes and their metadata, made if missing.
        model:        The nanobanana.io model ID.
        resolution:   ``1k``, ``2k``..., as the model takes it.

    Returns:
        The image, saved in ``image_dir``, or None if you cancel.

    Raises:
        FileNotFoundError: If a character has no such reference image.
    """
    paths = {}
    prompt = f"Photo of {_join([client.name for client in characters])}: {description}."
    number = 0
    for client, look in characters.items():
        paths[client] = []
        views = []
        for view in look["views"]:
            path, metadata = client.reference(look["tag"], view)
            paths[client].append(path)
            number += 1
            details = f", {metadata['details']}" if metadata.get("details") else ""
            views.append(f"image {number} ({view} view{details})")
        character = client.reference(look["tag"], "front")[1]["description"]
        prompt += (f" {client.name} is the {client.gender} character shown in the attached {_join(views)}: {character}."
                   f" Keep the face, body proportions and overall look of {client.name} exactly the same.")
    prompt += " Take only the characters from the attached images, not their poses or the white backdrop."
    if not _confirm_sending(prompt, [path for client in characters for path in paths[client]]):
        return None

    # Each character's own client uploads its references: it knows which of them are in the gallery already.
    urls = [url for client in characters for url in client.web_client.upload_to_postimages(*paths[client])]
    gallery = next(iter(characters)).postimage_gallery
    image = ImageWebAPIClient(gallery, image_dir, resolution).get_image_nanobanana(
        model, prompt, aspect_ratio, images=urls)
    _save_metadata(image_dir, os.path.basename(image.filename), image, {
        "description": description, "aspect_ratio": aspect_ratio,
        "characters": {client.name: look for client, look in characters.items()}, "model": model, "prompt": prompt})
    return image


def _confirm_sending(prompt: str, images: list[str]) -> bool:
    """Show ``prompt`` and the paths of the attached ``images``, and ask whether to send them to nanobanana."""
    print(f"Prompt: {prompt}")
    for number, path in enumerate(images, start=1):
        print(f"Image {number}: {path}")
    while True:
        answer = input("Send it to nanobanana? [y]es or [n]o: ").strip().lower()
        if answer in ("y", "n"):
            return answer == "y"


def _save_metadata(image_dir: str, file_name: str, image: Image.Image, metadata: dict) -> None:
    """Describe ``image`` under ``file_name`` in the ``METADATA_FILE`` of ``image_dir``."""
    path = os.path.join(image_dir, METADATA_FILE)
    images = load_json(path)
    images[file_name] = {**metadata, "generated_as": os.path.basename(image.filename)}
    save_json(path, images)


def _join(items: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)
