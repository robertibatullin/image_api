"""Reference images of a character - front, back and side views in different looks - and scenes made from them.

Usage
-----
::

    from image_api.reference_image_client import ReferenceImageClient, generate_scene, scene_prompt

    jane = ReferenceImageClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    prompt = jane.front_ref_prompt(description="30-years old blonde woman in a red dress", tag="red dress")
    print(prompt)
    # In the next cell, edit the prompt if needed, then send it:
    jane.generate_ref("red dress", "front", prompt=prompt.replace("red", "dark red"), model="nano-banana-3")
    # Like it?  Rename the file to jane_red_dress_front.png, else run the cell again.
    jane.back_ref_prompt(tag="red dress", details="hair in ponytail")
    jane.generate_ref("red dress", "back")
    # Rename to jane_red_dress_back.png.

    # The same woman in another look, made from one or several of her looks:
    jane.front_ref_prompt(description="woman in a cafe", tag="cafe",
                          sources={"red dress": ["clothing", "shoes"], "white dress": ["hairstyle"]})
    jane.generate_ref("cafe", "front")

    characters = {jane: {"tag": "red dress", "views": ["front", "back"]}}
    scene_prompt(characters, description="sitting in a cafe at night, with her back reflected in the cafe's window",
                 name="night cafe", image_dir="./scenes")
    generate_scene(characters, name="night cafe", aspect_ratio="16:9", image_dir="./scenes")

The ``..._prompt`` functions only build a prompt, save it in the metadata and return it: nothing is uploaded or paid.
The ``generate_...`` functions send it without asking: the saved prompt, which you may also edit in the metadata file,
or the one you pass as ``prompt``, which is then saved instead.

Metadata
--------
Each image directory has a ``METADATA_FILE``: file name -> how the image was made.  An image is described under its
fixed name, ``<name>_<tag>_<view>.png`` for a reference and ``<name>.png`` for a scene.  Each new prompt overwrites the
description, even if you have accepted an image already: it is always that of the latest prompt.  ``generated_as`` is
the original file name of the latest image made from it, null if there is none yet.

For reference images that have no metadata, build it from their file names: see ``build_reference_metadata``.
"""

import os
from collections.abc import Iterable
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


@dataclass(eq=False)  # compared by identity, so that the clients can be the keys of scene_prompt's characters
class ReferenceImageClient:
    """Makes the reference images of one character.

    Args:
        name:              The character's name.
        gender:            ``female``, ``male``..., as the prompts should call it.
        image_dir:         The directory of the character's images and metadata, made if missing.
        postimage_gallery: The gallery of your postimages.org account that the references are uploaded to.
        resolution:        ``1k``, ``2k``..., as the model takes it.
    """

    name: str
    gender: str
    image_dir: str
    postimage_gallery: str
    resolution: str = "1k"
    web_client: ImageWebAPIClient = field(init=False, repr=False)

    def __post_init__(self):
        os.makedirs(self.image_dir, exist_ok=True)
        self.web_client = ImageWebAPIClient(self.postimage_gallery, self.image_dir, self.resolution)

    def front_ref_prompt(self, description: str, tag: str, sources: dict[str, list[str]] | None = None) -> str:
        """Build and save the prompt for the front view of a look, which its other views are made from.

        Args:
            description: The character in this look.
            tag:         The name of this look.
            sources:     The looks whose front views to attach, and what to retain from each:
                         ``{"red dress": ["clothing"], "white dress": ["hairstyle"]}``.  The face and the body
                         proportions are always retained from the first one, its list may be empty.  None for the
                         character's first image.

        Returns:
            The prompt.

        Raises:
            ValueError: If a source other than the first has nothing to retain.
            FileNotFoundError: If a source has no front view.
        """
        prompt = f"Full-length photo: {description}. "
        for number, (source_tag, retain) in enumerate((sources or {}).items(), start=1):
            if number == 1:
                retain = ["face", "body proportions", *retain]
            elif not retain:
                raise ValueError(f"Nothing to retain from '{source_tag}': name it or leave the source out.")
            photo = "the attached photo" if len(sources) == 1 else f"attached image {number}"
            prompt += f"The {_join(retain)} should look exactly the same as in {photo}. "
        return self._save_prompt("front", tag, prompt, sources or {}, description=description)

    def back_ref_prompt(self, tag: str, details: str | None = None) -> str:
        """Build and save the prompt for the back view of the look ``tag``, made from its front view.

        Args:
            tag:     The look, as given to ``front_ref_prompt``.
            details: What the front view does not show.

        Returns:
            The prompt.

        Raises:
            FileNotFoundError: If ``tag`` has no front view.
        """
        return self._view_prompt("back", tag, details)

    def side_ref_prompt(self, tag: str, details: str | None = None) -> str:
        """Build and save the prompt for the side view of the look ``tag``, like ``back_ref_prompt``."""
        return self._view_prompt("side", tag, details)

    def generate_ref(self, tag: str, view: str, prompt: str | None = None,
                     model: str = DEFAULT_MODEL) -> Image.Image:
        """Generate a view from its saved prompt and the front views of its sources.  This is a paid call.

        Args:
            tag:    The look, as given to the prompt method.
            view:   ``front``, ``back`` or ``side``.
            prompt: The edited prompt, saved instead of the one in the metadata; none to send that one.
            model:  The nanobanana.io model ID.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this view.
            FileNotFoundError: If a source has no front view.
        """
        file_name = self._file_name(tag, view)
        metadata = _saved_prompt(self.image_dir, file_name)
        images = [self.reference(source_tag, "front")[0] for source_tag in metadata["sources"]]
        return _generate(self.web_client, file_name, metadata, prompt, model, REFERENCE_ASPECT_RATIO, images)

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

    def _view_prompt(self, view: str, tag: str, details: str | None) -> str:
        prompt = (f"Full-length photo: {view} view of the same {self.gender} character as in the attached front view "
                  "photo. Body proportions, hair, clothing, shoes and everything else should be consistent with it. ")
        if details:
            prompt += f"Details: {details}. "
        return self._save_prompt(view, tag, prompt, {tag: []}, details=details)

    def _save_prompt(self, view: str, tag: str, prompt: str, sources: dict[str, list[str]], **metadata) -> str:
        """Complete ``prompt`` with the pose and the style, save it in the metadata of the view and return it."""
        for source_tag in sources:
            self.reference(source_tag, "front")  # raises if missing
        prompt += f"{POSES[view]} {PHOTO_STYLE}"
        _save_metadata(self.image_dir, self._file_name(tag, view), {
            "name": self.name, "gender": self.gender, "tag": tag, "view": view, "sources": sources, **metadata,
            "prompt": prompt, "generated_as": None})
        return prompt

    def _file_name(self, tag: str, view: str) -> str:
        return "_".join(f"{self.name} {tag} {view}".lower().split()) + ".png"


def scene_prompt(characters: dict[ReferenceImageClient, dict], description: str, name: str, image_dir: str) -> str:
    """Build and save the prompt for a scene with one or several characters.

    Args:
        characters:  The look and the views to attach for each character:
                     ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.
        description: What happens in the scene.  With several characters, call them by their names.
        name:        The name of the scene, which its file name is made from.
        image_dir:   The directory of the scenes and their metadata, made if missing.

    Returns:
        The prompt.

    Raises:
        FileNotFoundError: If a character has no such reference image.
    """
    prompt = f"Photo of {_join([client.name for client in characters])}: {description}."
    number = 0
    for client, look in characters.items():
        views = []
        for view in look["views"]:
            metadata = client.reference(look["tag"], view)[1]
            number += 1
            details = f", {metadata['details']}" if metadata.get("details") else ""
            views.append(f"image {number} ({view} view{details})")
        character = client.reference(look["tag"], "front")[1]["description"]
        prompt += (f" {client.name} is the {client.gender} character shown in the attached {_join(views)}: {character}."
                   f" Keep the face, body proportions and overall look of {client.name} exactly the same.")
    prompt += " Take only the characters from the attached images, not their poses or the white backdrop."
    _save_metadata(image_dir, _scene_file_name(name), {
        "description": description, "characters": {client.name: look for client, look in characters.items()},
        "prompt": prompt, "generated_as": None})
    return prompt


def generate_scene(characters: Iterable[ReferenceImageClient], name: str, aspect_ratio: str, image_dir: str,
                   prompt: str | None = None, model: str = DEFAULT_MODEL, resolution: str = "1k") -> Image.Image:
    """Generate a scene from its saved prompt and the reference images of its characters.  This is a paid call.

    Args:
        characters:   The clients of the characters, in any order; the dictionary given to ``scene_prompt`` will do.
                      Their looks and views are those saved by ``scene_prompt``.
        name:         The name of the scene, as given to ``scene_prompt``.
        aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.
        image_dir:    The directory of the scenes, as given to ``scene_prompt``.
        prompt:       The edited prompt, saved instead of the one in the metadata; none to send that one.
        model:        The nanobanana.io model ID.
        resolution:   ``1k``, ``2k``..., as the model takes it.

    Returns:
        The image, saved in ``image_dir`` under a temporary name.

    Raises:
        ValueError: If no prompt was built for this scene.
        KeyError: If the client of one of its characters is not given.
        FileNotFoundError: If a character has no such reference image.
    """
    file_name = _scene_file_name(name)
    metadata = _saved_prompt(image_dir, file_name)
    clients = {client.name: client for client in characters}
    # In the saved order, which the image numbers in the prompt follow.
    looks = [(clients[character], look) for character, look in metadata["characters"].items()]
    paths = [[client.reference(look["tag"], view)[0] for view in look["views"]] for client, look in looks]
    # Each character's own client uploads its references: it knows which of them are in the gallery already.
    urls = [url for (client, _), views in zip(looks, paths) for url in client.web_client.upload_to_postimages(*views)]
    web_client = ImageWebAPIClient(looks[0][0].postimage_gallery, image_dir, resolution)
    return _generate(web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, prompt, model, aspect_ratio,
                     urls)


def _scene_file_name(name: str) -> str:
    return "_".join(name.lower().split()) + ".png"


def _saved_prompt(image_dir: str, file_name: str) -> dict:
    """The metadata of ``file_name``, checked to hold a prompt that an image can be generated from."""
    metadata = load_json(os.path.join(image_dir, METADATA_FILE)).get(file_name, {})
    # References without "sources" are from build_reference_metadata or an older version.
    if "prompt" not in metadata or not ("sources" in metadata or "characters" in metadata):
        raise ValueError(f"No prompt to generate {file_name} from in {image_dir}: build it first.")
    return metadata


def _generate(web_client: ImageWebAPIClient, file_name: str, metadata: dict, prompt: str | None, model: str,
              aspect_ratio: str, images: list[str]) -> Image.Image:
    """Generate an image from ``prompt``, or else from the one in ``metadata``, and save what it was made from."""
    metadata = {**metadata, "prompt": prompt or metadata["prompt"], "model": model, "generated_as": None}
    _save_metadata(web_client.destination_dir, file_name, metadata)  # an edited prompt is kept even if the call fails
    image = web_client.get_image_nanobanana(model, metadata["prompt"], aspect_ratio, images=images)
    _save_metadata(web_client.destination_dir, file_name,
                   {**metadata, "generated_as": os.path.basename(image.filename)})
    print(f"If you like the image, rename it to {file_name}")
    return image


def _save_metadata(image_dir: str, file_name: str, metadata: dict) -> None:
    """Save ``metadata`` under ``file_name`` in the ``METADATA_FILE`` of ``image_dir``."""
    path = os.path.join(image_dir, METADATA_FILE)
    save_json(path, {**load_json(path), file_name: metadata})


def _join(items: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)
