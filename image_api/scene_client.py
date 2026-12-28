"""Scenes with one or several characters, made from their reference images.

Usage
-----
::

    from image_api.reference_image_client import ReferenceImageClient
    from image_api.scene_client import SceneClient

    jane = ReferenceImageClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    scenes = SceneClient(image_dir="./scenes")

    characters = {jane: {"tag": "red dress", "views": ["front", "back"]}}
    scenes.scene_prompt(characters, name="night cafe",
                        description="sitting in a cafe at night, with her back reflected in the cafe's window")
    scenes.generate_scene(characters, name="night cafe", aspect_ratio="16:9")
    # Like it?  Rename the file to night_cafe.png, else run the cell again.

``scene_prompt`` only builds a prompt, saves it in the metadata and returns it: nothing is uploaded or paid.
``generate_scene`` sends the saved prompt without asking; to change it, edit it in the metadata file.  The metadata is
kept as that of the reference images, and what you don't pass for a scene described there is taken from it, see ``reference_image_client``.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image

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
                     description: str | None = None) -> str:
        """Build and save the prompt for a scene.

        Args:
            characters:  The look and the views to attach for each character:
                         ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.
            name:        The name of the scene, which its file name is made from.
            description: What happens in the scene.  With several characters, call them by their names.  If None,
                         taken from the metadata of the scene.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, neither given nor saved.
            FileNotFoundError: If a character has no such reference image.
        """
        file_name = self._file_name(name)
        if description is None:
            description = load_metadata(self.image_dir, file_name).get("description")
        if not description:
            raise ValueError(f"Describe the scene '{name}'.")
        prompt = f"Photo of {join([client.name for client in characters])}: {description}."
        number = 0
        for client, look in characters.items():
            views = []
            for view in look["views"]:
                metadata = client.reference(look["tag"], view)[1]
                number += 1
                details = f", {metadata['details']}" if metadata.get("details") else ""
                views.append(f"image {number} ({view} view{details})")
            prompt += f" {client.name} is the {client.gender} character shown in the attached {join(views)}."
        prompt += " Take only the characters from the attached images, not their poses or the white backdrop."
        prompt += " Keep the face, body proportions and overall look of each character exactly the same."
        save_prompt(self.image_dir, file_name, {
            "description": description, "characters": {client.name: look for client, look in characters.items()},
            "prompt": prompt})
        return prompt

    def generate_scene(self, characters: Iterable[ReferenceImageClient], name: str,
                       aspect_ratio: str | None = None, model: str | None = None) -> Image.Image:
        """Generate a scene from its saved prompt and the reference images of its characters.  This is a paid call.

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
            FileNotFoundError: If a character has no such reference image.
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
        return generate(web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, model, aspect_ratio, urls)

    @staticmethod
    def _file_name(name: str) -> str:
        return "_".join(name.lower().split()) + ".png"
