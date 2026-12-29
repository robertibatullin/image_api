"""The old names of CharacterReferenceClient still work, with a warning."""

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
