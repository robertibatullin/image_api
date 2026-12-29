"""Reference images of an object that reappears in several scenes: a thing, a room, a building...

Usage
-----
::

    from image_api.helpers import accept
    from image_api.object_reference_client import ObjectReferenceClient

    kitchen = ObjectReferenceClient(name="kitchen", image_dir="./kitchen", postimage_gallery="story_of_jane")
    kitchen.ref_prompt("from the door", description="small 1940s kitchen with green tiles, seen from the door")
    accept(kitchen.generate_ref("from the door", aspect_ratio="4:3"))
    kitchen.ref_prompt("from the window", description="a cupboard next to the door", sources=["from the door"])
    accept(kitchen.generate_ref("from the window", aspect_ratio="4:3"))

The views have any names you like.  Your own photo will do as well: save it as ``./kitchen/kitchen_from_the_door.png``
or ``.jpg``, it needs no metadata.

The prompts and the metadata work as those of the characters, see ``character_reference_client``; the fixed name of an image
is ``<name>_<view>.png``.  For scenes made from these images, see ``scene_client``.
"""

import os
from dataclasses import dataclass, field

from PIL import Image

from image_api.helpers import generate, load_metadata, save_prompt, saved_prompt
from image_api.image_web_api_client import ImageWebAPIClient

PHOTO_STYLE = "Shot on a full-frame digital camera, sharp focus, true-to-life color."


@dataclass(eq=False)  # compared by identity: the clients are the keys of SceneClient's objects
class ObjectReferenceClient:
    """Makes or finds the reference images of one object.

    Args:
        name:              The object's name, as the prompts should call it: ``kitchen``, ``Jane's car``...
        image_dir:         The directory of the object's images and metadata, made if missing.
        postimage_gallery: The gallery of your postimages.org account that the references are uploaded to.
        resolution:        ``1k``, ``2k``..., as the model takes it.
    """

    name: str
    image_dir: str
    postimage_gallery: str
    resolution: str = "1k"
    web_client: ImageWebAPIClient = field(init=False, repr=False)

    def __post_init__(self):
        os.makedirs(self.image_dir, exist_ok=True)
        self.web_client = ImageWebAPIClient(self.postimage_gallery, self.image_dir, self.resolution)

    def ref_prompt(self, view: str, description: str | None = None, sources: list[str] | None = None) -> str:
        """Build and save the prompt for a view of the object.

        ``description`` and ``sources`` that are None are taken from the metadata of this view.

        Args:
            view:        Any name of the view: ``front``, ``from the door``...  The prompt tells it only with
                         ``sources``.
            description: Without ``sources``, the object, its surroundings and the viewpoint.  With them, only what the
                         attached images don't show.
            sources:     The views to attach, generated or your own photos.  ``[]`` for the object's first image.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is neither a description nor a source.
            FileNotFoundError: If a source has no image.
        """
        file_name = self._file_name(view)
        saved = load_metadata(self.image_dir, file_name)
        if description is None:
            description = saved.get("description")
        if sources is None:
            sources = saved.get("sources", [])
        if not (description or sources):
            raise ValueError(f"Describe {self.name} in the view '{view}': there is no source to take it from.")
        for source in sources:
            self.reference(source)  # raises if missing
        if sources:
            photos = "photo" if len(sources) == 1 else "photos"
            prompt = f"Photo: another view of {self.name} shown in the attached {photos}: {view}. "
            if description:
                prompt += f"{description[:1].upper()}{description[1:]}. "
            prompt += f"Shapes, materials, colors and details should be exactly the same as in the attached {photos}. "
        else:
            prompt = f"Photo: {description}. "
        prompt += PHOTO_STYLE
        save_prompt(self.image_dir, file_name, {
            "name": self.name, "view": view, "sources": sources, "description": description, "prompt": prompt})
        return prompt

    def generate_ref(self, view: str, aspect_ratio: str | None = None, model: str | None = None) -> Image.Image:
        """Generate a view from its saved prompt and its sources.  This is a paid call.

        Args:
            view:         The view, as given to ``ref_prompt``.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.  If None, the one this view was last
                          made with.
            model:        The nanobanana.io model ID.  If None, the one this view was last made with, or
                          ``DEFAULT_MODEL``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this view, or there is no aspect ratio, neither given nor saved.
            FileNotFoundError: If a source has no image.
        """
        file_name = self._file_name(view)
        metadata = saved_prompt(self.image_dir, file_name)
        aspect_ratio = aspect_ratio or metadata.get("aspect_ratio")
        if not aspect_ratio:
            raise ValueError(f"Give the aspect ratio of the view '{view}' of {self.name}.")
        images = [self.reference(source) for source in metadata["sources"]]
        return generate(self.web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, model, aspect_ratio,
                        images)

    def reference(self, view: str) -> str:
        """The path of the image of a view: the accepted one, or else your own photo, which may be a JPEG.

        Raises:
            FileNotFoundError: If there is no image under the fixed name of the view.
        """
        path = os.path.join(self.image_dir, self._file_name(view))
        for extension in (".png", ".jpg", ".jpeg"):
            candidate = path.removesuffix(".png") + extension
            if os.path.exists(candidate):
                return candidate
        raise FileNotFoundError(f"No view '{view}' of {self.name}: generate and accept it, "
                                f"or save your own photo as {path} (or .jpg)")

    def _file_name(self, view: str) -> str:
        return "_".join(f"{self.name} {view}".lower().split()) + ".png"
