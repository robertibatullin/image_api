"""The old name of CharacterReferenceClient still works, with a warning; the short module paths without one."""

import subprocess
import sys

import pytest

from image_api import CharacterReferenceClient


def test_old_class_name():
    with pytest.warns(DeprecationWarning, match="use CharacterReferenceClient"):
        from image_api import ReferenceImageClient
    assert ReferenceImageClient is CharacterReferenceClient


def test_old_module(monkeypatch):
    monkeypatch.delitem(sys.modules, "image_api.reference_image_client", raising=False)  # it warns when first imported
    with pytest.warns(DeprecationWarning, match="character_reference_client"):
        from image_api.reference_image_client import POSES, ReferenceImageClient
    assert ReferenceImageClient is CharacterReferenceClient
    assert "front" in POSES


@pytest.mark.parametrize("module, cls", [("character_reference_client", "CharacterReferenceClient"),
                                         ("object_reference_client", "ObjectReferenceClient")])
def test_short_module_paths(module, cls):
    """In a new Python, where nothing else has imported the modules."""
    code = (f"import image_api; assert image_api.{module}.{cls} is image_api.{cls}; "
            f"from image_api.{module} import {cls}")
    subprocess.run([sys.executable, "-W", "error:image_api", "-c", code], check=True)
