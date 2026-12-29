"""Scenes with one or several characters, made from their reference images and any others, of a room, an object...

Usage
-----
::

    from image_api.reference_image_client import ReferenceImageClient
    from image_api.scene_client import SceneClient

    jane = ReferenceImageClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    scenes = SceneClient(image_dir="./scenes")

    characters = {jane: {"tag": "red dress", "views": ["front", "back"]}}
    scenes.scene_prompt(characters, name="night cafe",
                        description="Jane sits in a cafe at night, her back reflected in the window")
    scenes.generate_scene(characters, name="night cafe", aspect_ratio="16:9")
    # Like it?  Rename the file to night_cafe.png, else run the cell again.

``extras`` are attached after the images of the characters.  Say what they are in ``description``, by their numbers::

    scenes.scene_prompt(characters, name="reading", description="reading a book in the room shown in image 3",
                        extras=["room.png"])

``image_genre`` and ``image_era`` frame the prompt, see ``framing``::

    scenes.scene_prompt(characters, name="night cafe", image_genre="black and white photo", image_era="1940s")

``scene_prompt`` only builds a prompt, saves it in the metadata and returns it: nothing is uploaded or paid.
``generate_scene`` sends the saved prompt without asking; to change it, edit it in the metadata file.  The metadata is
kept as that of the reference images, and what you don't pass for a scene described there is taken from it, see ``reference_image_client``.
"""

import os
from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image

from image_api.framing import CONTEMPORARY, frame
from image_api.helpers import generate, join, load_metadata, save_prompt, saved_prompt
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_image_client import ReferenceImageClient


@dataclass
class SceneClient:
    """Makes scenes from the reference images of their characters.

    Args:
        image_dir:  The directory of the scenes and their metadata, made if missing.
        resolution: ``1k``, ``2k``..., as the model takes it.
    """

    image_dir: str
    resolution: str = "1k"

    def scene_prompt(self, characters: dict[ReferenceImageClient, dict], name: str,
                     description: str | None = None, extras: list[str] | None = None,
                     image_genre: str | None = None, image_era: str | None = None) -> str:
        """Build and save the prompt for a scene.

        Args:
            characters:  The look and the views to attach for each character:
                         ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.
            name:        The name of the scene, which its file name is made from.
            description: What happens in the scene.  With several characters, call them by their names.  Call the
                         ``extras`` by their image numbers.  If None, taken from the metadata of the scene.
            extras:      Other images to attach, of a room, an object...: paths of local files or HTTPS URLs.  They are
                         numbered on after the characters' images, in this order.  If None, taken from the metadata of
                         the scene; ``[]`` for none.
            image_genre: ``photo``, ``selfie``, ``movie still``, ``oil painting``..., see ``framing.frame``.  If None,
                         taken from the metadata of the scene, or ``photo``.
            image_era:   ``2010s``, ``1940s``..., or ``-`` for a contemporary image.  If None, taken from the metadata
                         of the scene, or ``-``.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, neither given nor saved, or ``framing.frame`` refuses the genre
                        or the era.
            FileNotFoundError: If a character has no such reference image, or there is no file at a path in ``extras``.
        """
        file_name = self._file_name(name)
        saved = load_metadata(self.image_dir, file_name)
        if description is None:
            description = saved.get("description")
        if extras is None:
            extras = saved.get("extras", [])
        image_genre = image_genre or saved.get("image_genre", "photo")
        image_era = image_era or saved.get("image_era", CONTEMPORARY)
        for extra in extras:
            if not extra.startswith(("https://", "http://")) and not os.path.isfile(extra):
                raise FileNotFoundError(f"No image to attach at {extra}")
        if not description:
            raise ValueError(f"Describe the scene '{name}'.")
        sentences = []
        number = 0
        for client, look in characters.items():
            views = []
            for view in look["views"]:
                metadata = client.reference(look["tag"], view)[1]
                number += 1
                details = f", {metadata['details']}" if metadata.get("details") else ""
                views.append(f"image {number} ({view} view{details})")
            sentences.append(f"{client.name} is the {client.gender} character shown in the attached {join(views)}.")
        sentences.append(f"{description[:1].upper()}{description[1:]}.")

        images = "image" if number == 1 else "images"
        if extras:  # only the characters' images, not the extras
            images += " " + join([str(n) for n in range(1, number + 1)])
        if len(characters) > 1:
            sentences.append(f"Take only the characters from the attached {images}, not their poses or the white backdrop.")
            sentences.append("Keep the face, body proportions and overall look of each character exactly the same.")
        else:
            sentences.append(f"Take only the character from the attached {images}, not the pose or the white backdrop.")
            sentences.append("Keep the face, body proportions and overall look of the character exactly the same.")
        prompt = frame(" ".join(sentences), image_genre, image_era)
        save_prompt(self.image_dir, file_name, {
            "description": description, "characters": {client.name: look for client, look in characters.items()},
            "extras": extras, "image_genre": image_genre, "image_era": image_era, "prompt": prompt})
        return prompt

    def generate_scene(self, characters: Iterable[ReferenceImageClient], name: str,
                       aspect_ratio: str | None = None, model: str | None = None) -> Image.Image:
        """Generate a scene from its saved prompt, its characters' reference images and its extras.  A paid call.

        Args:
            characters:   The clients of the characters, in any order; the dictionary given to ``scene_prompt`` will do.
                          Their looks and views are those saved by ``scene_prompt``.
            name:         The name of the scene, as given to ``scene_prompt``.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.  If None, the one the scene was last
                          made with.
            model:        The nanobanana.io model ID.  If None, the one the scene was last made with, or
                          ``DEFAULT_MODEL``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this scene, or there is no aspect ratio, neither given nor saved.
            KeyError: If the client of one of its characters is not given.
            FileNotFoundError: If a character has no such reference image, or an extra is missing.
        """
        file_name = self._file_name(name)
        metadata = saved_prompt(self.image_dir, file_name)
        aspect_ratio = aspect_ratio or metadata.get("aspect_ratio")
        if not aspect_ratio:
            raise ValueError(f"Give the aspect ratio of the scene '{name}'.")
        clients = {client.name: client for client in characters}
        # In the saved order, which the image numbers in the prompt follow.
        looks = [(clients[character], look) for character, look in metadata["characters"].items()]
        paths = [[client.reference(look["tag"], view)[0] for view in look["views"]] for client, look in looks]
        # Each character's own client uploads its references: it knows which of them are in the gallery already.
        urls = [url for (client, _), views in zip(looks, paths)
                for url in client.web_client.upload_to_postimages(*views)]
        web_client = ImageWebAPIClient(looks[0][0].postimage_gallery, self.image_dir, self.resolution)
        images = urls + metadata.get("extras", [])  # web_client uploads the local ones
        return generate(web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, model, aspect_ratio, images)

    @staticmethod
    def _file_name(name: str) -> str:
        return "_".join(name.lower().split()) + ".png"
