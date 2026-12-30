"""Scenes made from the reference images of characters and objects.

Usage
-----
::

    from image_api.helpers import accept
    from image_api.reference_clients.character_reference_client import CharacterReferenceClient
    from image_api.scene_client import SceneClient

    jane = CharacterReferenceClient(name="Jane", gender="female", image_dir="./jane", postimage_gallery="story_of_jane")
    scenes = SceneClient(image_dir="./scenes")

    characters = {jane: {"tag": "red dress", "views": ["front", "back"]}}
    scenes.scene_prompt(characters, name="night cafe",
                        description="Jane sits in a cafe at night, her back reflected in the window")
    scene = scenes.generate_scene(characters, name="night cafe", aspect_ratio="16:9")
    accept(scene)  # if you like it: renames the file to night cafe.png.  Else generate it again.

``objects`` are the things, rooms and buildings with reference images of their own, see ``ObjectReferenceClient``.  Call
them by their names in ``description``.  For a scene without characters, pass ``{}`` for them::

    kitchen = ObjectReferenceClient(name="kitchen", image_dir="./kitchen", postimage_gallery="story_of_jane")
    objects = {kitchen: ["from the door", "from the window"]}
    scenes.scene_prompt(characters, name="breakfast", description="Jane has breakfast in the kitchen", objects=objects)
    scenes.generate_scene(characters, name="breakfast", aspect_ratio="16:9", objects=objects)

A room (``RoomReferenceClient``) is an object with a tag, given like the look of a character::

    objects = {living_room: {"tag": "night", "views": ["north"]}, kitchen: ["from the door"]}

``extras`` are the older way to attach objects, kept for compatibility: plain paths or URLs, attached last.  Say what
they are in ``description``, by their numbers::

    scenes.scene_prompt(characters, name="reading", description="reading a book in the room shown in image 3",
                        extras=["room.png"])

``image_genre`` and ``image_era`` frame the prompt, see ``framing``::

    scenes.scene_prompt(characters, name="night cafe", image_genre="black and white photo", image_era="1940s")

``scene_prompt`` only builds a prompt, saves it in the metadata and returns it: nothing is uploaded or paid.
``generate_scene`` sends the saved prompt without asking; to change it, edit it in the metadata file.  The metadata is
kept as that of the reference images, and what you don't pass for a scene described there is taken from it, see ``character_reference_client``.
"""

import os
from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image

from image_api.framing import CONTEMPORARY, frame
from image_api.helpers import fixed_file_name, generate, join, load_metadata, save_prompt, saved_prompt
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.character_reference_client import CharacterReferenceClient
from image_api.reference_clients.object_reference_client import ObjectReferenceClient
from image_api.reference_clients.room_reference_client import RoomReferenceClient


def _object_references(client: ObjectReferenceClient | RoomReferenceClient,
                       look: list[str] | dict) -> list[tuple[str, str]]:
    """How the prompt calls each view of an object, and its path.  A plain list of views has the empty tag."""
    if not isinstance(look, dict):
        look = {"tag": "", "views": look}
    tags = [look["tag"]] if look["tag"] else []
    return [(", ".join([*tags, view]), client.reference(*tags, view)) for view in look["views"]]


@dataclass
class SceneClient:
    """Makes scenes from the reference images of their characters and objects.

    Args:
        image_dir:  The directory of the scenes and their metadata, made if missing.
        resolution: ``1k``, ``2k``..., as the model takes it.
    """

    image_dir: str
    resolution: str = "1k"

    def scene_prompt(self, characters: dict[CharacterReferenceClient, dict], name: str,
                     description: str | None = None, extras: list[str] | None = None,
                     image_genre: str | None = None, image_era: str | None = None,
                     objects: dict[ObjectReferenceClient | RoomReferenceClient, list[str] | dict] | None = None
                     ) -> str:
        """Build and save the prompt for a scene.

        Args:
            characters:  The look and the views to attach for each character:
                         ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.
            name:        The name of the scene, which its file name is made from.
            description: What happens in the scene.  With several characters, call them by their names.  Call the
                         ``extras`` by their image numbers.  If None, taken from the metadata of the scene.
            extras:      Other images to attach: paths of local files or HTTPS URLs.  They are numbered on after the
                         images of the characters and the objects, in this order.  If None, taken from the metadata of
                         the scene; ``[]`` for none.
            image_genre: ``photo``, ``selfie``, ``movie still``, ``oil painting``..., see ``framing.frame``.  If None,
                         taken from the metadata of the scene, or ``photo``.
            image_era:   ``2010s``, ``1940s``..., or ``-`` for a contemporary image.  If None, taken from the metadata
                         of the scene, or ``-``.
            objects:     The views to attach for each object: ``{kitchen: ["from the door", "from the window"]}``, for a
                         room with its tag: ``{living_room: {"tag": "night", "views": ["north"]}}``.
                         They are not taken from the metadata: a scene saved with objects needs them again, or ``{}``
                         to drop them.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, neither given nor saved, there are neither characters nor objects,
                        the objects of the saved scene are not given, or ``framing.frame`` refuses the genre or the era.
            FileNotFoundError: If a character or an object has no such reference image, or there is no file at a path
                               in ``extras``.
        """
        file_name = fixed_file_name(name)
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
        if objects is None and saved.get("objects"):
            raise ValueError(f"The scene '{name}' was saved with {join(list(saved['objects']))}: "
                             "give the objects again, or {} to drop them.")
        objects = objects or {}
        if not (characters or objects):
            raise ValueError(f"Give the characters or the objects of the scene '{name}'.")
        sentences = []
        number = 0
        for client, look in characters.items():
            views = []
            for view in look["views"]:
                client.reference(look["tag"], view)  # raises if missing
                number += 1
                views.append(f"image {number} ({view})")
            sentences.append(f"{client.name} is the {client.gender} character shown in the attached {join(views)}.")
        character_images = number
        for client, look in objects.items():
            views = []
            for label, _ in _object_references(client, look):  # raises if missing
                number += 1
                views.append(f"image {number} ({label})")
            sentences.append(f"{client.name[:1].upper()}{client.name[1:]} is shown in the attached {join(views)}.")
        sentences.append(f"{description[:1].upper()}{description[1:]}.")

        images = "image" if character_images == 1 else "images"
        if objects or extras:  # only the characters' images
            images += " " + join([str(n) for n in range(1, character_images + 1)])
        if len(characters) > 1:
            sentences.append(f"Take only the characters from the attached {images}, not their poses or the white backdrop.")
            sentences.append("Keep the face, body proportions and overall look of each character exactly the same.")
        elif characters:
            sentences.append(f"Take only the character from the attached {images}, not the pose or the white backdrop.")
            sentences.append("Keep the face, body proportions and overall look of the character exactly the same.")
        for client in objects:
            sentences.append(f"Keep the shapes, materials, colors and details of {client.name} exactly the same.")
        prompt =frame(" ".join(sentences), image_genre, image_era)
        save_prompt(self.image_dir, file_name, {
            "description": description, "characters": {client.name: look for client, look in characters.items()},
            "objects": {client.name: look for client, look in objects.items()},
            "extras": extras, "image_genre": image_genre, "image_era": image_era, "prompt": prompt})
        return prompt

    def generate_scene(self, characters: Iterable[CharacterReferenceClient], name: str,
                       aspect_ratio: str | None = None, model: str | None = None,
                       objects: Iterable[ObjectReferenceClient | RoomReferenceClient] = ()) -> Image.Image:
        """Generate a scene from its saved prompt and the images of its characters, objects and extras.  A paid call.

        Args:
            characters:   The clients of the characters, in any order; the dictionary given to ``scene_prompt`` will do.
                          Their looks and views are those saved by ``scene_prompt``.
            name:         The name of the scene, as given to ``scene_prompt``.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.  If None, the one the scene was last
                          made with.
            model:        The nanobanana.io model ID.  If None, the one the scene was last made with, or
                          ``DEFAULT_MODEL``.
            objects:      The clients of the objects, like ``characters``.

        Returns:
            The image, saved in ``image_dir`` under a temporary name.

        Raises:
            ValueError: If no prompt was built for this scene, or there is no aspect ratio, neither given nor saved.
            KeyError: If the client of one of its characters or objects is not given.
            FileNotFoundError: If a character or an object has no such reference image, or an extra is missing.
        """
        file_name = fixed_file_name(name)
        metadata = saved_prompt(self.image_dir, file_name)
        aspect_ratio = aspect_ratio or metadata.get("aspect_ratio")
        if not aspect_ratio:
            raise ValueError(f"Give the aspect ratio of the scene '{name}'.")
        clients = {client.name: client for client in characters}
        object_clients = {client.name: client for client in objects}
        # In the saved order, which the image numbers in the prompt follow.
        references = [(clients[character], [clients[character].reference(look["tag"], view)[0] for view in look["views"]])
                      for character, look in metadata["characters"].items()]
        references += [(object_clients[thing], [path for _, path in _object_references(object_clients[thing], look)])
                       for thing, look in metadata.get("objects", {}).items()]
        # Each one's own client uploads its references: it knows which of them are in the gallery already.
        urls = [url for client, paths in references for url in client.web_client.upload_to_postimages(*paths)]
        web_client = ImageWebAPIClient(references[0][0].postimage_gallery, self.image_dir, self.resolution)
        images = urls + metadata.get("extras", [])  # web_client uploads the local ones
        return generate(web_client, file_name, {**metadata, "aspect_ratio": aspect_ratio}, model, aspect_ratio, images)
