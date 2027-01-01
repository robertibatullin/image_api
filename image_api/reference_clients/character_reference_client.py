"""Reference images of a character: front, back and side views in different looks.

Usage
-----
::

    from image_api import CharacterReferenceClient, accept

    jane = CharacterReferenceClient(name="Jane", image_dir="./jane", postimage_gallery="story_of_jane", gender="female")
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
                          sources=[{"tag": "red dress", "views": ["front"], "retain": ["clothing", "shoes"]},
                                   {"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]}])
    jane.generate_ref("cafe", "front")

    # Her back in this look, made from the back view of another one:
    jane.derived_ref_prompt("cafe", "back", "wearing a black coat", sources={"tag": "red dress", "views": ["back"]})
    jane.generate_ref("cafe", "back")

    # A real photo, or any other image made elsewhere, as a reference:
    jane.add_ref("./photos/IMG_1234.jpg", tag="beach", view="front")  # saved as jane_beach_front.png

These methods call ``base_ref_prompt`` and ``derived_ref_prompt``, which all reference clients have.  A new prompt is
built of what you pass; the description and the sources that you don't pass are taken from the metadata.  So edit
"description" in the metadata file and build the prompt again without a description::

    jane.front_ref_prompt("red dress")

A description that you pass replaces the saved one.

For scenes made from these images, see ``scene_client``.

The ``..._prompt`` methods only build a prompt, save it in the metadata and return it: nothing is uploaded or paid.
``generate_ref`` sends the saved prompt without asking; to change it, edit it in the metadata file.

Metadata
--------
Each image directory has a ``METADATA_FILE``: file name -> how the image was made.  An image is described under its
fixed name, ``<name>_<tag>_<view>.png`` for a reference and ``<name>.png`` for a scene (``scene_client``), in lower
case.  Underscores only separate the parts, which may contain spaces but no underscores.  Each new prompt overwrites the
description, even if you have accepted an image already: it is always that of the latest prompt.  Only ``model`` and
``aspect_ratio`` are kept until the next generation.
``generated_as`` is the original file name of the latest image made from it, null if there is none yet.

Reference images saved by hand under their fixed names work without metadata.  To list them there all the same, see
``build_reference_metadata``.
"""

from PIL import Image

from image_api.helpers import join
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

    The views are those of ``POSES``.  ``sources`` tell what to retain from each look::

        [{"tag": "red dress", "views": ["front"], "retain": ["clothing"]},
         {"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]}]

    The face and the body proportions are always retained from the first one, whose ``retain`` may be left out.  The
    face is not mentioned if only the back view of that look is attached.

    Args:
        gender: ``female``, ``male``..., as the prompts should call it.  Keyword-only.

    The other arguments are those of ``ReferenceClientBase``, in the same order.
    """

    can_retain = True

    def __init__(self, name: str, image_dir: str, postimage_gallery: str, resolution: str = "1k", *, gender: str):
        super().__init__(name, image_dir, postimage_gallery, resolution)
        self.gender = gender

    def front_ref_prompt(self, tag: str, description: str | None = None,
                         sources: dict | list[dict] | None = None) -> str:
        """Build and save the prompt for the front view of a look, which its other views are made from.

        For a look that the sources show completely, call ``derived_ref_prompt`` without a description.

        Args:
            tag:         The name of this look.
            description: Without ``sources``, the character in this look.  With them, only what the attached images
                         don't show, worded to follow "The same woman as in the attached photo", e.g.
                         ``wearing a white dress``.  If None, taken from the metadata.
            sources:     The looks to make this one from, if any.  If None, taken from the metadata; ``[]`` for none.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, or a source other than the first has nothing to retain.
            FileNotFoundError: If a source does not exist.
        """
        return self.base_ref_prompt(tag, "front", description, sources)

    def back_ref_prompt(self, tag: str, description: str | None = None) -> str:
        """Build and save the prompt for the back view of the look ``tag``, made from its front view.

        Args:
            tag:         The look, as given to ``front_ref_prompt``.
            description: What the front view does not show.  If None, taken from the metadata; ``""`` for nothing.

        Returns:
            The prompt.

        Raises:
            FileNotFoundError: If ``tag`` has no front view.
        """
        return self.derived_ref_prompt(tag, "back", description, {"tag": tag, "views": ["front"]})

    def side_ref_prompt(self, tag: str, view: str = "side", description: str | None = None) -> str:
        """Build and save the prompt for a side view of the look ``tag``, like ``back_ref_prompt``.

        Args:
            tag:         The look, as given to ``front_ref_prompt``.
            view:        ``left`` or ``right``, the side of the body that is seen, or ``side`` for any of them.
            description: As for ``back_ref_prompt``.

        Raises:
            ValueError: If ``view`` is not a side view.
        """
        if view not in SIDE_VIEWS:
            raise ValueError(f"No side view '{view}': it can be {', '.join(SIDE_VIEWS)}.")
        return self.derived_ref_prompt(tag, view, description, {"tag": tag, "views": ["front"]})

    def generate_ref(self, tag: str = "", view: str = "", aspect_ratio: str | None = REFERENCE_ASPECT_RATIO,
                     model: str | None = None) -> Image.Image:
        """Generate a view like ``ReferenceClientBase.generate_ref``, by default with ``REFERENCE_ASPECT_RATIO``."""
        return super().generate_ref(tag, view, aspect_ratio, model)

    def retained(self, looks: list[dict]) -> list[list[str]]:
        """What to retain from each look, as ``looks`` returns them.

        Raises:
            ValueError: If a look other than the first has nothing to retain.
        """
        first, *others = looks
        for look in others:
            if not look["retain"]:
                raise ValueError(f"Nothing to retain from '{look['tag']}' of {self.name}: name it or leave it out.")
        face = [] if set(first["views"]) == {"back"} else ["face"]  # a back view does not show it
        return [[*face, "body proportions", *first["retain"]], *(look["retain"] for look in others)]

    def _build_prompt(self, tag: str, view: str, description: str, sources: list[dict]) -> str:
        if not sources:
            prompt = f"Full-length photo: {description}. "
        elif (len(sources) == 1 and sources[0]["tag"] == tag and view not in sources[0]["views"]
              and not sources[0]["retain"]):  # another view of the same look
            names = {"left": "left side", "right": "right side"}
            views = [names.get(source_view, source_view) for source_view in sources[0]["views"]]
            prompt = (f"Full-length photo: {names.get(view, view)} view of the same {self.gender} character as in the "
                      f"attached {join(views)} view {'photo' if len(views) == 1 else 'photos'}. Body "
                      "proportions, hair, clothing and everything else should be consistent with it. ")
            if description:
                prompt += f"{description}. "
        else:
            prompt = self._new_look(description, sources)
        return f"{prompt}{POSES[view]} {PHOTO_STYLE}"

    def _new_look(self, description: str, sources: list[dict]) -> str:
        person = {"female": "woman", "male": "man"}.get(self.gender, f"{self.gender} character")
        attached = sum(len(look["views"]) for look in sources)
        photos = "photo" if attached == 1 else "photos"
        prompt = f"Full-length photo: The same {person} as in the attached {photos}"
        prompt += f" {description}. " if description else ". "
        number = 0
        for look, retain in zip(sources, self.retained(sources)):
            numbers = [str(number + i) for i in range(1, len(look["views"]) + 1)]
            number += len(numbers)
            photo = ("the attached photo" if attached == 1
                     else f"attached {'photo' if len(numbers) == 1 else 'photos'} {join(numbers)}")
            prompt += f"The {join(retain)} should look exactly the same as in {photo}. "
        return prompt

    def _labels(self, tag: str, view: str) -> dict[str, str]:
        return {**super()._labels(tag, view), "gender": self.gender}

    def _file_name(self, tag: str, view: str) -> str:
        if view not in POSES:
            raise ValueError(f"No view '{view}' of a character: it can be {', '.join(POSES)}.")
        return super()._file_name(tag, view)
