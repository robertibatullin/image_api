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
    jane.back_ref_prompt(tag="red dress", description="hair in ponytail")
    accept(jane.generate_ref("red dress", "back"))
    jane.side_ref_prompt(tag="red dress", view="left")  # or "right", or "side" for any of them
    accept(jane.generate_ref("red dress", "left"))

    # The same woman in another look, made from one or several of her looks:
    jane.front_ref_prompt(tag="cafe", description="sitting at a cafe table",
                          sources={"red dress": ["clothing", "shoes"], "white dress": ["hairstyle"]})
    jane.generate_ref("cafe", "front")

    # A real photo, or any other image made elsewhere, as a reference:
    jane.add_ref("./photos/IMG_1234.jpg", tag="beach", view="front")  # saved as jane_beach_front.png

These methods call ``base_ref_prompt`` and ``derived_ref_prompt``, which all reference clients have.  A new prompt is
built only of what you pass: nothing is taken from an earlier one.

For scenes made from these images, see ``scene_client``.

The ``..._prompt`` methods only build a prompt, save it in the metadata and return it: nothing is uploaded or paid.
``generate_ref`` sends the saved prompt without asking; to change it, edit it in the metadata file.

Metadata
--------
Each image directory has a ``METADATA_FILE``: file name -> how the image was made.  An image is described under its
fixed name, ``<name>_<tag>_<view>.png`` for a reference and ``<name>.png`` for a scene (``scene_client``), in lower
case.  Underscores only separate the parts, which may contain spaces but no underscores.  Each new prompt overwrites the description, even if you have accepted an image already: it is always that of the latest prompt.  Only ``model`` and
``aspect_ratio`` are kept until the next generation.
``generated_as`` is the original file name of the latest image made from it, null if there is none yet.

For reference images that have no metadata, build it from their file names: see ``build_reference_metadata``.
"""

from PIL import Image

from image_api.helpers import join, load_metadata
from image_api.reference_clients.reference_client_base import ReferenceClientBase

REFERENCE_ASPECT_RATIO = "9:16"

POSES = {
    "front": "Standing straight frontal against a white backdrop, looking straight into the camera.",
    "back": "Standing straight with the back to the camera against a white backdrop, looking away from the camera.",
    "side": "Standing straight in profile against a white backdrop, looking straight ahead.",
    "left": ("Standing straight in profile against a white backdrop, the left side of the body to the camera, "
             "facing the left edge of the image, looking straight ahead."),
    "right": ("Standing straight in profile against a white backdrop, the right side of the body to the camera, "
              "facing the right edge of the image, looking straight ahead."),
}
"""The only views of a character, and how the prompt describes them."""

SIDE_VIEWS = ("side", "left", "right")

PHOTO_STYLE = ("Shot on a full-frame digital camera, uniform lighting, sharp focus, "
               "true-to-life color and skin texture.")


class CharacterReferenceClient(ReferenceClientBase):
    """Makes the reference images of one character.

    The views are those of ``POSES``.  ``sources`` tell what to retain from the front views of other looks:
    ``{"red dress": ["clothing"], "white dress": ["hairstyle"]}``.  The face and the body proportions are always
    retained from the first one, its list may be empty.

    Args:
        gender: ``female``, ``male``..., as the prompts should call it.

    The other arguments are those of ``ReferenceClientBase``.
    """

    def __init__(self, name: str, gender: str, image_dir: str, postimage_gallery: str, resolution: str = "1k"):
        super().__init__(name, image_dir, postimage_gallery, resolution)
        self.gender = gender

    def front_ref_prompt(self, tag: str, description: str, sources: dict[str, list[str]] | None = None) -> str:
        """Build and save the prompt for the front view of a look, which its other views are made from.

        For a look that the sources show completely, call ``derived_ref_prompt`` without a description.

        Args:
            tag:         The name of this look.
            description: Without ``sources``, the character in this look.  With them, only what the attached images
                         don't show, worded to follow "The same woman as in the attached photo", e.g.
                         ``wearing a white dress``.
            sources:     The looks to make this one from, if any.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, or a source other than the first has nothing to retain.
            FileNotFoundError: If a source has no front view.
        """
        return self.base_ref_prompt(tag, "front", description, sources)

    def back_ref_prompt(self, tag: str, description: str = "") -> str:
        """Build and save the prompt for the back view of the look ``tag``, made from its front view.

        Args:
            tag:         The look, as given to ``front_ref_prompt``.
            description: What the front view does not show.

        Returns:
            The prompt.

        Raises:
            FileNotFoundError: If ``tag`` has no front view.
        """
        return self.derived_ref_prompt(tag, "back", description, {tag: []})

    def side_ref_prompt(self, tag: str, view: str = "side", description: str = "") -> str:
        """Build and save the prompt for a side view of the look ``tag``, like ``back_ref_prompt``.

        Args:
            tag:         The look, as given to ``front_ref_prompt``.
            view:        ``left`` or ``right``, the side of the body that is seen, or ``side`` for any of them.
            description: What the front view does not show.

        Raises:
            ValueError: If ``view`` is not a side view.
        """
        if view not in SIDE_VIEWS:
            raise ValueError(f"No side view '{view}': it can be {', '.join(SIDE_VIEWS)}.")
        return self.derived_ref_prompt(tag, view, description, {tag: []})

    def generate_ref(self, tag: str, view: str, model: str | None = None) -> Image.Image:
        """Generate a view like ``ReferenceClientBase.generate_ref``, always with ``REFERENCE_ASPECT_RATIO``."""
        return super().generate_ref(tag, view, REFERENCE_ASPECT_RATIO, model)

    def reference(self, tag: str, view: str) -> tuple[str, dict]:
        """The path and the metadata of a reference image.

        Raises:
            ValueError: If ``view`` is not one of ``POSES``.
            FileNotFoundError: If there is no image under its fixed name, or it has no metadata.
        """
        path = self._find_image(tag, view)
        file_name = self._file_name(tag, view)
        metadata = load_metadata(self.image_dir, file_name)
        if not metadata:
            raise FileNotFoundError(f"No metadata of {file_name} in {self.image_dir}: add the image with add_ref, or "
                                    "run build_reference_metadata")
        return path, metadata

    def _build_prompt(self, tag: str, view: str, description: str, sources: dict[str, list[str]]) -> str:
        if not sources:
            prompt = f"Full-length photo: {description}. "
        elif view != "front" and list(sources) == [tag]:
            side = f"{view} side" if view in ("left", "right") else view
            prompt = (f"Full-length photo: {side} view of the same {self.gender} character as in the attached front "
                      "view photo. Body proportions, hair, clothing and everything else should be consistent with it. ")
            if description:
                prompt += f"{description}. "
        else:
            prompt = self._new_look(description, sources)
        return f"{prompt}{POSES[view]} {PHOTO_STYLE}"

    def _new_look(self, description: str, sources: dict[str, list[str]]) -> str:
        person = {"female": "woman", "male": "man"}.get(self.gender, f"{self.gender} character")
        photos = "photo" if len(sources) == 1 else "photos"
        prompt = f"Full-length photo: The same {person} as in the attached {photos}"
        prompt += f" {description}. " if description else ". "
        for number, (source_tag, retain) in enumerate(sources.items(), start=1):
            if number == 1:
                retain = ["face", "body proportions", *retain]
            elif not retain:
                raise ValueError(f"Nothing to retain from '{source_tag}': name it or leave the source out.")
            photo = "the attached photo" if len(sources) == 1 else f"attached photo {number}"
            prompt += f"The {join(retain)} should look exactly the same as in {photo}. "
        return prompt

    def _attached(self, sources: dict[str, list[str]]) -> list[tuple[str, str]]:
        return [(tag, "front") for tag in sources]

    def _labels(self, tag: str, view: str) -> dict[str, str]:
        return {**super()._labels(tag, view), "gender": self.gender}

    def _file_name(self, tag: str, view: str) -> str:
        if view not in POSES:
            raise ValueError(f"No view '{view}' of a character: it can be {', '.join(POSES)}.")
        return super()._file_name(tag, view)
