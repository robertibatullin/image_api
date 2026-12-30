"""Reference images of a character: front, back and side views in different looks.

Usage
-----
::

    from image_api.helpers import accept
    from image_api.reference_clients.character_reference_client import CharacterReferenceClient

    jane = CharacterReferenceClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    prompt = jane.front_ref_prompt(tag="red dress", description="30-years old blonde woman in a red dress")
    print(prompt)
    # Edit "prompt" in ./jane/metadata.json if needed, then send it:
    front = jane.generate_ref("red dress", "front", model="nano-banana-3")
    accept(front)  # if you like it: renames the file to jane_red dress_front.png.  Else generate it again.
    jane.back_ref_prompt(tag="red dress", details="hair in ponytail")
    accept(jane.generate_ref("red dress", "back"))

    # The same woman in another look, made from one or several of her looks:
    jane.front_ref_prompt(tag="cafe", description="sitting at a cafe table",
                          sources={"red dress": ["clothing", "shoes"], "white dress": ["hairstyle"]})
    jane.generate_ref("cafe", "front")

    # A real photo, or any other image made elsewhere, as a reference:
    jane.add_ref("./photos/IMG_1234.jpg", tag="beach", view="front")  # saved as jane_beach_front.png

What you don't pass to a method is taken from the metadata of the image, if it is described there already:
``jane.front_ref_prompt("cafe")`` builds the same prompt again.  Pass ``""`` or ``{}`` to drop a saved value.

For scenes made from these images, see ``scene_client``.

The ``..._prompt`` methods only build a prompt, save it in the metadata and return it: nothing is uploaded or paid.
``generate_ref`` sends the saved prompt without asking; to change it, edit it in the metadata file.

Metadata
--------
Each image directory has a ``METADATA_FILE``: file name -> how the image was made.  An image is described under its
fixed name, ``<name>_<tag>_<view>.png`` for a reference and ``<name>.png`` for a scene (``scene_client``), in lower
case.  Underscores only separate the parts, which may contain spaces but no underscores.  The old names, with
underscores for the spaces too (``jane_red_dress_front.png``), are still read, with a warning.  Each new
prompt overwrites the description, even if you have accepted an image already: it is always that of the latest prompt.  Only ``model`` and
``aspect_ratio`` are kept until the next generation.
``generated_as`` is the original file name of the latest image made from it, null if there is none yet.

For reference images that have no metadata, build it from their file names: see ``build_reference_metadata``.
"""

import os

from PIL import Image

from image_api.helpers import (
    generate,
    join,
    load_metadata,
    save_prompt,
    saved_prompt,
)
from image_api.reference_clients.reference_client_base import ReferenceClientBase

REFERENCE_ASPECT_RATIO = "9:16"

POSES = {
    "front": "Standing straight frontal against a white backdrop, looking straight into the camera.",
    "back": "Standing straight with the back to the camera against a white backdrop, looking away from the camera.",
    "side": "Standing straight in profile against a white backdrop, looking straight ahead.",
}
"""The views of a character, and how the prompt describes them."""

PHOTO_STYLE = ("Shot on a full-frame digital camera, uniform lighting, sharp focus, "
               "true-to-life color and skin texture.")


class CharacterReferenceClient(ReferenceClientBase):
    """Makes the reference images of one character.

    Args:
        gender: ``female``, ``male``..., as the prompts should call it.

    The other arguments are those of ``ReferenceClientBase``.
    """

    def __init__(self, name: str, gender: str, image_dir: str, postimage_gallery: str, resolution: str = "1k"):
        super().__init__(name, image_dir, postimage_gallery, resolution)
        self.gender = gender

    def front_ref_prompt(self, tag: str, description: str | None = None,
                         sources: dict[str, list[str]] | None = None) -> str:
        """Build and save the prompt for the front view of a look, which its other views are made from.

        ``description`` and ``sources`` that are None are taken from the metadata of this view.

        Args:
            tag:         The name of this look.
            description: Without ``sources``, the character in this look.  With them, only what the attached images
                         don't show, worded to follow "The same woman as in the attached photo", e.g.
                         ``wearing a white dress``; ``""`` if they show everything.
            sources:     The looks whose front views to attach, and what to retain from each:
                         ``{"red dress": ["clothing"], "white dress": ["hairstyle"]}``.  The face and the body
                         proportions are always retained from the first one, its list may be empty.  ``{}`` for the
                         character's first image.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is neither a description nor a source, or a source other than the first has nothing to
                        retain.
            FileNotFoundError: If a source has no front view.
        """
        saved = load_metadata(self.image_dir, self._file_name(tag, "front"))
        if description is None:
            description = saved.get("description")
        if sources is None:
            sources = saved.get("sources", {})
        if not (description or sources):
            raise ValueError(f"Describe {self.name} in '{tag}': there is no source to take the character from.")
        if sources:
            person = {"female": "woman", "male": "man"}.get(self.gender, f"{self.gender} character")
            photos = "photo" if len(sources) == 1 else "photos"
            prompt = f"Full-length photo: The same {person} as in the attached {photos}"
            prompt += f" {description}. " if description else ". "
        else:
            prompt = f"Full-length photo: {description}. "
        for number, (source_tag, retain) in enumerate(sources.items(), start=1):
            if number == 1:
                retain = ["face", "body proportions", *retain]
            elif not retain:
                raise ValueError(f"Nothing to retain from '{source_tag}': name it or leave the source out.")
            photo = "the attached photo" if len(sources) == 1 else f"attached photo {number}"
            prompt += f"The {join(retain)} should look exactly the same as in {photo}. "
        return self._save_prompt("front", tag, prompt, sources, description=description)

    def back_ref_prompt(self, tag: str, details: str | None = None) -> str:
        """Build and save the prompt for the back view of the look ``tag``, made from its front view.

        Args:
            tag:     The look, as given to ``front_ref_prompt``.
            details: What the front view does not show.  If None, taken from the metadata of this view.

        Returns:
            The prompt.

        Raises:
            FileNotFoundError: If ``tag`` has no front view.
        """
        return self._view_prompt("back", tag, details)

    def side_ref_prompt(self, tag: str, details: str | None = None) -> str:
        """Build and save the prompt for the side view of the look ``tag``, like ``back_ref_prompt``."""
        return self._view_prompt("side", tag, details)

    def generate_ref(self, tag: str, view: str, model: str | None = None) -> Image.Image:
        """Generate a view from its saved prompt and the front views of its sources.  This is a paid call.

        Args:
            tag:   The look, as given to the prompt method.
            view:  ``front``, ``back`` or ``side``.
            model: The nanobanana.io model ID.  If None, the one this view was last made with, or ``DEFAULT_MODEL``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this view.
            FileNotFoundError: If a source has no front view.
        """
        file_name = self._file_name(tag, view)
        metadata = saved_prompt(self.image_dir, file_name)
        images = [self.reference(source_tag, "front")[0] for source_tag in metadata["sources"]]
        return generate(self.web_client, file_name, metadata, model, REFERENCE_ASPECT_RATIO, images)

    def add_ref(self, image_path: str, tag: str, view: str) -> str:
        """Make a reference of a real photo, or any other image made elsewhere, without a description and a prompt.

        A PNG copy is saved in ``image_dir`` under its fixed name, replacing an earlier image and its metadata.

        Args:
            image_path: The image file.
            tag:        The look.
            view:       ``front``, ``back``, ``side`` or any other name.  The other views and looks are made from
                        ``front`` only, scenes from any view.

        Returns:
            The path of the reference.

        Raises:
            FileNotFoundError: If there is no file at ``image_path``.
        """
        return self._add_image(image_path, self._file_name(tag, view), {
            "name": self.name, "gender": self.gender, "tag": tag, "view": view})

    def reference(self, tag: str, view: str) -> tuple[str, dict]:
        """The path and the metadata of a reference image.

        Raises:
            FileNotFoundError: If it is not generated, or not renamed to its fixed name.
        """
        file_name = self._file_name(tag, view)
        path = self._find_image(file_name)
        metadata = load_metadata(self.image_dir, file_name)
        if not metadata or not path:
            raise FileNotFoundError(f"No {view} view of {self.name} in '{tag}': generate it, "
                                    f"then rename the image you like to {os.path.join(self.image_dir, file_name)}, "
                                    "or add your own with add_ref")
        return path, metadata

    def _view_prompt(self, view: str, tag: str, details: str | None) -> str:
        if details is None:
            details = load_metadata(self.image_dir, self._file_name(tag, view)).get("details")
        prompt = (f"Full-length photo: {view} view of the same {self.gender} character as in the attached front view "
                  "photo. Body proportions, hair, clothing and everything else should be consistent with it. ")
        if details:
            prompt += f"{details}. "
        return self._save_prompt(view, tag, prompt, {tag: []}, details=details)

    def _save_prompt(self, view: str, tag: str, prompt: str, sources: dict[str, list[str]], **metadata) -> str:
        """Complete ``prompt`` with the pose and the style, save it in the metadata of the view and return it."""
        for source_tag in sources:
            self.reference(source_tag, "front")  # raises if missing
        prompt += f"{POSES[view]} {PHOTO_STYLE}"
        save_prompt(self.image_dir, self._file_name(tag, view), {
            "name": self.name, "gender": self.gender, "tag": tag, "view": view, "sources": sources, **metadata,
            "prompt": prompt})
        return prompt
