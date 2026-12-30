"""The old names of the reference clients and their modules still work, with a warning."""

import importlib
import sys

import pytest

import image_api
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
def test_moved_modules(monkeypatch, module, cls):
    monkeypatch.delitem(sys.modules, f"image_api.{module}", raising=False)
    with pytest.warns(DeprecationWarning, match=f"use image_api.reference_clients.{module}"):
        moved = importlib.import_module(f"image_api.{module}")
    assert getattr(moved, cls) is getattr(image_api, cls)
