"""All client classes and public helpers can be imported from the package itself."""

import inspect

import image_api
from image_api import framing, helpers, image_web_api_client, reference_clients, scene_client


def test_flat_imports():
    public = set(reference_clients.__all__)
    for module in (framing, helpers, image_web_api_client, scene_client):
        public |= {name for name, item in vars(module).items() if not name.startswith("_")
                   and (inspect.isfunction(item) or inspect.isclass(item)) and item.__module__ == module.__name__}
    assert public == set(image_api.__all__)
    assert all(hasattr(image_api, name) for name in public)
