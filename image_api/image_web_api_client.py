"""A small client for the nanobanana.io image API: send a prompt, wait for the image, save it, show it.

Needs ``requests``, ``pillow`` and ``keyring``.

Usage
-----
::

    from image_api.image_web_api_client import ImageWebAPIClient

    client = ImageWebAPIClient(postimages_gallery="references", destination_dir="images")
    image = client.get_image_nanobanana("nano-banana-2-1", prompt, aspect_ratio="3:4")
    image          # the last expression of a notebook cell displays it

The API keys are read from the Windows Credential Manager, both under the user name
``KEYRING_USERNAME``: nanobanana's under the service ``NANOBANANA_KEYRING_SERVICE``, postimages' under
``POSTIMAGES_KEYRING_SERVICE``.

The API
-------
One task per image (https://nanobanana.io/api-docs/quick-start): ``POST /api/v1/create`` queues it and answers
with its ``task_id``, then ``POST /api/v1/check`` tells whether it is ``processing``, ``completed`` - with the
result URLs - or ``failed``, polled every ``POLL_SECONDS``.  The model decides what else ``input`` takes: for
``nano-banana-2-1``, ``resolution`` is ``1k``, ``2k`` or ``4k`` and ``aspect_ratio`` ``auto``, ``1:1``, ``3:4``,
``16:9``... (https://nanobanana.io/api-docs/nano-banana-2-1).

Reference images
----------------
The API takes them as public HTTPS URLs.  Files on this machine are uploaded to your postimages.org gallery
``postimages_gallery`` first (``upload_to_postimages``)::

    image = client.get_image_nanobanana(..., images=["photo.png", "https://i.postimg.cc/.../dress.png"])

Anyone who has the direct URL can open an uploaded image.
"""

import base64
import hashlib
import io
import os
import time
from dataclasses import dataclass
from xml.etree import ElementTree

import keyring
import requests
from PIL import Image

from image_api.helpers import load_json, save_json

BASE_URL = "https://nanobanana.io/api/v1"

POLL_SECONDS = 5
"""How long to wait between two checks of a task."""

TIMEOUT_SECONDS = 600
"""How long to wait for a task before giving up."""

NANOBANANA_KEYRING_SERVICE = "nanobanana_api_key"
POSTIMAGES_KEYRING_SERVICE = "postimages_api_key"
KEYRING_USERNAME = "ApiKey"
"""Where ``ImageWebAPIClient`` finds the keys in the Windows Credential Manager."""

POSTIMAGES_UPLOAD_URL = "https://api.postimage.org/1/upload"

POSTIMAGES_CLIENT_FIELDS = {
    "o": "2b819584285c102318568238c7d4a4c7",
    "m": "59c2ad4b46b0c1e12d5703302bff0120",
    "version": "1.0.1",
}
"""The client identification postimages requires: it refuses an upload without it.  The API is undocumented; these
constants are the ones its open-source clients send, not secrets of an account."""

LINK_CHECK_TRIES = 3
"""How many times to try an uploaded image's URL: a server of i.postimg.cc ignored over half of the new HTTPS
connections in January 2027."""

UPLOADS_FILE = "postimages_uploads.json"
"""The record of the uploaded images: gallery -> image name -> the file's hash and direct URL."""


@dataclass
class ImageWebAPIClient:
    """Generates images with nanobanana.io, hosting the local reference images on postimages.org.

    Args:
        postimages_gallery: The gallery of your postimages.org account that local images are uploaded to.
        destination_dir:    The directory the generated images are saved to, made if missing.
        resolution:         ``1k``, ``2k`` or ``4k``, as the model takes it.
    """

    postimages_gallery: str
    destination_dir: str
    resolution: str = "1k"

    def upload_to_postimages(self, *image_paths: str) -> list[str]:
        """Upload images to ``postimages_gallery`` and return their direct URLs.

        The API cannot list a gallery, so the uploads are recorded in ``UPLOADS_FILE`` in ``destination_dir``.  An
        unchanged file is not uploaded again, unless its URL answers 404 by now.  If
        another image of the same name was uploaded before, you are asked whether to replace it or to use its URL.
        The client cannot delete either (the delete link in the API's answer is a 404, as of December 2026): a
        replaced image stays until you delete it on the website.

        postimages may scale the image behind the direct URL down.  Measured in December 2026: a landscape image
        to 1280 px of width, a portrait or square one to 800 px of height.

        Args:
            *image_paths: The image files.

        Returns:
            The direct URLs, in the order of ``image_paths``.

        Raises:
            requests.HTTPError: If the request fails.
            requests.Timeout: If postimages does not answer.
            RuntimeError: If a key is not saved, or postimages refuses an image (a bad key, an unsupported file).
        """
        api_key = self._load_api_key(POSTIMAGES_KEYRING_SERVICE)
        record_path = os.path.join(self.destination_dir, UPLOADS_FILE)
        record = load_json(record_path)
        uploads = record.setdefault(self.postimages_gallery, {})
        urls = []
        for path in image_paths:
            name = os.path.splitext(os.path.basename(path))[0]
            with open(path, "rb") as f:
                content = f.read()
            sha256 = hashlib.sha256(content).hexdigest()
            gallery_name = name.replace("_", "-").replace(" ", "-")  # postimages renames the images so
            uploaded = uploads.get(gallery_name)
            if uploaded and self._is_dead_link(uploaded["url"]):
                print(f"No image at {uploaded['url']} any more.")
                uploaded = None
            if uploaded and (uploaded["sha256"] == sha256 or not self._confirm_replacing(path, uploaded["url"])):
                print(f"Using the uploaded image for {path}: {uploaded['url']}")
                urls.append(uploaded["url"])
                continue
            print(f"Uploading image {path} to postimages...")
            url = self._post_to_postimages(api_key, path, content, gallery_name)
            urls.append(url)
            uploads[gallery_name] = {"sha256": sha256, "url": url}
            save_json(record_path, record)
            print(f"Image {path} uploaded successfully to postimages. Web link: {url}")
        return urls

    @staticmethod
    def _is_dead_link(url: str) -> bool:
        """Whether ``url`` answers 404, tried up to ``LINK_CHECK_TRIES`` times if it does not answer."""
        for attempt in range(1, LINK_CHECK_TRIES + 1):
            try:
                return requests.head(url, timeout=60).status_code == 404
            except requests.Timeout:
                print(f"No answer from {url} (try {attempt} of {LINK_CHECK_TRIES}).")
                if attempt == LINK_CHECK_TRIES:
                    raise

    def _post_to_postimages(self, api_key: str, path: str, content: bytes, gallery_name: str) -> str:
        """Upload ``content``, read from ``path``, under ``gallery_name`` and return its direct URL."""
        # Without optsize=0 every image is resized to 1024 px, small ones are enlarged.
        response = requests.post(POSTIMAGES_UPLOAD_URL, timeout=120, data={
            "key": api_key, "gallery": self.postimages_gallery, "name": gallery_name,
            "type": os.path.splitext(path)[1].lstrip("."), "image": base64.b64encode(content), "optsize": "0",
            **POSTIMAGES_CLIENT_FIELDS})
        response.raise_for_status()
        # A refusal is HTTP 200 too: only the answer's "success" tells.
        answer = ElementTree.fromstring(response.content)
        if answer.get("success") != "1":
            raise RuntimeError(f"postimages refused {path}: {answer.findtext('error')}")
        return answer.findtext("links/hotlink")

    @staticmethod
    def _confirm_replacing(path: str, url: str) -> bool:
        """Ask whether to upload ``path`` in place of the different image of the same name at ``url``."""
        while True:
            answer = input(f"A different image named like {path} is in the gallery: {url}\n"
                           "[r]eplace it, or [u]se the existing one? ").strip().lower()
            if answer in ("r", "u"):
                return answer == "r"

    def get_image_nanobanana(self, model: str, prompt: str, aspect_ratio: str,
                             images: list[str] | None = None, **kwargs) -> Image.Image:
        """Generate one image from ``prompt``, save it to ``destination_dir`` and return it.

        Args:
            model:        The model ID: ``nano-banana-2-1``, ``nano-banana-2``, ``nano-banana-pro``...
            prompt:       What to draw.
            aspect_ratio: ``1:1``, ``3:4``, ``16:9``..., as the model takes it.
            images:       The reference images: public HTTPS URLs, or paths of local files, mixed in any order.
            **kwargs:     The model's other ``input`` fields, as its doc names them.

        Returns:
            The image, loaded and saved as a PNG under the task's ID: the last expression of a notebook cell displays it.

        Raises:
            requests.HTTPError: If the API refuses a request (a bad key, no credits left, a bad parameter).
            RuntimeError: If a key is not saved, or the task or an upload to postimages fails.
            TimeoutError: If it is not done within ``TIMEOUT_SECONDS``.
        """
        api_key = self._load_api_key(NANOBANANA_KEYRING_SERVICE)
        if images:
            kwargs["images"] = self._public_urls(images)
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        task = self._post("create", headers, {"model": model, "input": {
            "prompt": prompt, "resolution": self.resolution, "aspect_ratio": aspect_ratio, **kwargs}})
        task_id = task["task_id"]
        print(f"nanobanana called (task {task_id}), waiting for the response...")
        url = self._wait(task_id, headers)[0]
        print(f"nanobanana is done, downloading the image: {url}")
        os.makedirs(self.destination_dir, exist_ok=True)
        path = os.path.join(self.destination_dir, f"{task_id}.png")
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        Image.open(io.BytesIO(response.content)).save(path, "PNG")
        print(f"Image saved to {path}")
        image = Image.open(path)
        image.load()
        return image

    def _public_urls(self, images: list[str]) -> list[str]:
        """``images`` in the same order, with the local files uploaded and replaced by their URLs."""
        paths = [image for image in images if not image.startswith(("https://", "http://"))]
        if not paths:
            return images
        urls = iter(self.upload_to_postimages(*paths))
        return [next(urls) if image in paths else image for image in images]

    @staticmethod
    def _load_api_key(service: str) -> str:
        """The API key saved in the Windows Credential Manager under ``service`` and ``KEYRING_USERNAME``."""
        key = keyring.get_password(service, KEYRING_USERNAME)
        if not key:
            raise RuntimeError(f"No API key in the Credential Manager: save it under the service "
                               f"'{service}' with the user name '{KEYRING_USERNAME}'.")
        return key

    @staticmethod
    def _post(endpoint: str, headers: dict, body: dict) -> dict:
        """The ``data`` of the API's answer to ``body`` at ``endpoint``."""
        response = requests.post(f"{BASE_URL}/{endpoint}", headers=headers, json=body, timeout=60)
        if not response.ok:
            raise requests.HTTPError(f"{endpoint}: HTTP {response.status_code}: {response.text}", response=response)
        return response.json()["data"]

    @staticmethod
    def _wait(task_id: str, headers: dict) -> list[str]:
        """The result URLs of the task, checked every ``POLL_SECONDS`` until it is done."""
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            task = ImageWebAPIClient._post("check", headers, {"task_id": task_id})
            if task["status"] == "completed":
                return task["data"]["results"]
            if task["status"] == "failed":
                raise RuntimeError(f"Task {task_id} failed: {task.get('failed_reason')}")
        raise TimeoutError(f"Task {task_id} is not done after {TIMEOUT_SECONDS} s.")
