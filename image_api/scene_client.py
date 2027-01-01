"""Scenes made from the reference images of characters and objects.

Usage
-----
::

    from image_api import CharacterReferenceClient, SceneClient, accept

    jane = CharacterReferenceClient(name="Jane", image_dir="./jane", postimage_gallery="story_of_jane", gender="female")
    scenes = SceneClient(image_dir="./scenes")

    characters = {jane: {"tag": "red dress", "views": ["front", "back"]}}
    scenes.scene_prompt(characters, name="night cafe",
                        description="Jane sits in a cafe at night, her back reflected in the window")
    scene = scenes.generate_scene(characters, name="night cafe", aspect_ratio="16:9")
    accept(scene)  # if you like it: renames the file to night cafe.png.  Else generate it again.

To combine several looks of a character, list them and say what to retain from each.  As in the ``sources`` of a
reference, the face and the body proportions are always retained from the first one, whose ``retain`` may be left out::

    characters = {jane: [{"tag": "red dress", "views": ["front", "back"], "retain": ["clothing"]},
                         {"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]}]}

``objects`` are the things, rooms, areas and buildings with reference images of their own, see
``ObjectReferenceClient``.  Call them by their names in ``description``.  For a scene without characters, pass
``{}`` for them::

    kitchen = ObjectReferenceClient(name="kitchen", image_dir="./kitchen", postimage_gallery="story_of_jane")
    objects = {kitchen: {"views": ["from the door", "from the window"]}}
    scenes.scene_prompt(characters, name="breakfast", description="Jane has breakfast in the kitchen", objects=objects)
    scenes.generate_scene(characters, name="breakfast", aspect_ratio="16:9", objects=objects)

They are given like the characters, but without ``retain``.  An empty tag may be left out::

    objects = {living_room: {"tag": "night", "views": ["north"]}, kitchen: {"views": ["from the door"]}}

``image_genre`` and ``image_era`` frame the prompt, see ``framing``::

    scenes.scene_prompt(characters, name="night cafe", image_genre="black and white photo", image_era="1940s")

``scene_prompt`` only builds a prompt, saves it in the metadata and returns it: nothing is uploaded or paid.
``generate_scene`` sends the saved prompt without asking; to change it, edit it in the metadata file.  The metadata is
kept as that of the reference images, see ``character_reference_client``.  The description, the genre and the era that
you don't pass for a scene described already are taken from its metadata, where you can edit them.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image

from image_api.framing import CONTEMPORARY, frame
from image_api.helpers import (
    capitalize_first,
    fixed_file_name,
    generate,
    join,
    load_metadata,
    load_prompt_metadata,
    save_prompt_metadata,
)
from image_api.image_web_api_client import ImageWebAPIClient
from image_api.reference_clients.character_reference_client import CharacterReferenceClient
from image_api.reference_clients.reference_client_base import ReferenceClientBase


def _is_combined(looks: list[dict]) -> bool:
    """Whether the prompt has to say what to retain from each look, instead of the overall look."""
    return len(looks) > 1 or any(look["retain"] for look in looks)


def _build_prompt(characters: dict[CharacterReferenceClient, list[dict]],
                  objects: dict[ReferenceClientBase, list[dict]], description: str) -> str:
    """The prompt for a scene, not framed yet, without checking that the reference images exist."""
    sentences = []
    number = 0
    for client, looks in characters.items():
        images = []
        retained = []
        for look, retain in zip(looks, client.retained(looks)):
            numbers = []
            for view in look["views"]:
                number += 1
                numbers.append(str(number))
                images.append(f"image {number} ({view})")
            retained.append(f"{client.name}'s {join(retain)} should look exactly the same as in "
                            f"{'image' if len(numbers) == 1 else 'images'} {join(numbers)}.")
        sentences.append(f"{client.name} is the {client.gender} character shown in the attached {join(images)}.")
        if _is_combined(looks):
            sentences += retained
    character_images = number
    for client, looks in objects.items():
        images = []
        for look in looks:
            for view in look["views"]:
                number += 1
                label = ", ".join(label for label in (look["tag"], view) if label)
                images.append(f"image {number} ({label})" if label else f"image {number}")
        sentences.append(f"{capitalize_first(client.name)} is shown in the attached {join(images)}.")
    sentences.append(f"{capitalize_first(description)}.")

    attached = "image" if character_images == 1 else "images"
    if objects:  # only the characters' images
        attached += " " + join([str(n) for n in range(1, character_images + 1)])
    if len(characters) > 1:
        sentences.append(f"Take only the characters from the attached {attached}, not their poses or the white backdrop.")
        kept = "each character"
    elif characters:
        sentences.append(f"Take only the character from the attached {attached}, not the pose or the white backdrop.")
        kept = "the character"
    whole = [client.name for client, looks in characters.items() if not _is_combined(looks)]
    if whole:
        if len(whole) < len(characters):
            kept = join(whole)
        sentences.append(f"Keep the face, body proportions and overall look of {kept} exactly the same.")
    for client in objects:
        sentences.append(f"Keep the shapes, materials, colors and details of {client.name} exactly the same.")
    return " ".join(sentences)


@dataclass
class SceneClient:
    """Makes scenes from the reference images of their characters and objects.

    Args:
        image_dir:  The directory of the scenes and their metadata, made if missing.
        resolution: ``1k``, ``2k``..., as the model takes it.
    """

    image_dir: str
    resolution: str = "1k"

    def scene_prompt(self, characters: dict[CharacterReferenceClient, dict | list[dict]], name: str,
                     description: str | None = None,
                     image_genre: str | None = None, image_era: str | None = None,
                     objects: dict[ReferenceClientBase, dict | list[dict]] | None = None) -> str:
        """Build and save the prompt for a scene.

        Args:
            characters:  The look and the views to attach for each character:
                         ``{jane: {"tag": "red dress", "views": ["front", "back"]}}``.  Or several looks, with what
                         to retain from each: ``{jane: [{"tag": "red dress", "views": ["front"], "retain":
                         ["clothing"]}, {"tag": "white dress", "views": ["front"], "retain": ["hairstyle"]}]}``.
            name:        The name of the scene, which its file name is made from.
            description: What happens in the scene.  With several characters, call them by their names.  If None,
                         taken from the metadata of the scene.
            image_genre: ``photo``, ``selfie``, ``movie still``, ``oil painting``..., see ``framing.frame``.  If None,
                         taken from the metadata of the scene, or ``photo``.
            image_era:   ``2010s``, ``1940s``..., or ``-`` for a contemporary image.  If None, taken from the metadata
                         of the scene, or ``-``.
            objects:     The look or the looks of each object, like ``characters`` but without ``retain``:
                         ``{living_room: {"tag": "night", "views": ["north"]}, kitchen: {"views": ["from the door"]}}``.
                         They are not taken from the metadata: a scene saved with objects needs them again, or ``{}``
                         to drop them.

        Returns:
            The prompt.

        Raises:
            ValueError: If there is no description, neither given nor saved, there are neither characters nor objects,
                        the objects of the saved scene are not given, a look is not allowed, a look other
                        than the first one of a character has nothing to retain, or ``framing.frame`` refuses the
                        genre or the era.
            FileNotFoundError: If a character or an object has no such reference image.
        """
        file_name = fixed_file_name(name)
        saved = load_metadata(self.image_dir, file_name)
        if description is None:
            description = saved.get("description")
        image_genre = image_genre or saved.get("image_genre", "photo")
        image_era = image_era or saved.get("image_era", CONTEMPORARY)
        if not description:
            raise ValueError(f"Describe the scene '{name}'.")
        if objects is None and saved.get("objects"):
            raise ValueError(f"The scene '{name}' was saved with {join(list(saved['objects']))}: "
                             "give the objects again, or {} to drop them.")
        characters = {client: client.looks(looks) for client, looks in characters.items()}
        objects = {client: client.looks(looks) for client, looks in (objects or {}).items()}
        if not (characters or objects):
            raise ValueError(f"Give the characters or the objects of the scene '{name}'.")
        for client, looks in [*characters.items(), *objects.items()]:
            if not looks:
                raise ValueError(f"Give the looks of {client.name} in the scene '{name}'.")
            client.reference_paths(looks)  # raises if missing
        prompt = frame(_build_prompt(characters, objects, description), image_genre, image_era)
        save_prompt_metadata(self.image_dir, file_name, {
            "description": description, "characters": {client.name: looks for client, looks in characters.items()},
            "objects": {client.name: looks for client, looks in objects.items()},
            "image_genre": image_genre, "image_era": image_era, "prompt": prompt})
        return prompt

    def generate_scene(self, characters: Iterable[CharacterReferenceClient], name: str,
                       aspect_ratio: str | None = None, model: str | None = None,
                       objects: Iterable[ReferenceClientBase] = ()) -> Image.Image:
        """Generate a scene from its saved prompt and the images of its characters and objects.  A paid call.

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
            FileNotFoundError: If a character or an object has no such reference image.
        """
        file_name = fixed_file_name(name)
        metadata = load_prompt_metadata(self.image_dir, file_name, model, aspect_ratio)
        clients = {client.name: client for client in characters}
        object_clients = {client.name: client for client in objects}
        # In the saved order, which the image numbers in the prompt follow.
        references = [(clients[character], clients[character].reference_paths(looks))
                      for character, looks in metadata["characters"].items()]
        references += [(object_clients[thing], object_clients[thing].reference_paths(looks))
                       for thing, looks in metadata.get("objects", {}).items()]
        # Each one's own client uploads its references: it knows which of them are in the gallery already.
        urls = [url for client, paths in references for url in client.web_client.upload_to_postimages(*paths)]
        web_client = ImageWebAPIClient(references[0][0].postimage_gallery, self.image_dir, self.resolution)
        return generate(web_client, file_name, metadata, urls)
