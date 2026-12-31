"""The frame a prompt is wrapped into: ``1940s photo: <prompt> Black and white photo, high contrast, ...``

The head names the genre and the era of the image, the tail says how such an image looks.  The tails are listed in
``framing_tail.csv``, copied from ``character_generator``.  A combination may have several tails, one of which is
drawn; a combination missing there takes the genre's contemporary tail.
"""

import csv
import os
from random import Random

from image_api.helpers import capitalize_first

FRAMING_TABLE = os.path.join(os.path.dirname(__file__), "framing_tail.csv")

CONTEMPORARY = "-"

# The genres which did not exist in every era, and the eras before their oldest one.
TOO_EARLY = {
    "amateur photo": ("1940s", "1930s", "1920s", "1910s", "1900s", "19th century"),
    "reportage photo": ("1920s", "1910s", "1900s", "19th century"),
}


def frame(prompt: str, genre: str = "photo", era: str = CONTEMPORARY) -> str:
    """``prompt`` between the head and the tail of ``genre`` and ``era``.

    The tail is drawn with the prompt as the seed, so the same prompt always takes the same tail.

    Args:
        prompt: What the image shows.
        genre:  ``photo``, ``selfie``, ``movie still``, ``oil painting``..., as listed in ``FRAMING_TABLE``.
        era:    ``2010s``, ``1940s``, ``19th century``..., or ``-`` for a contemporary image.

    Raises:
        ValueError: If there is no such genre or era, or the genre did not exist yet in the era.
    """
    with open(FRAMING_TABLE, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for column, value in (("image_genre", genre), ("image_era", era)):
        known = list(dict.fromkeys(row[column] for row in rows))
        if value not in known:
            raise ValueError(f"Unknown {column} '{value}', expected one of: {', '.join(known)}.")
    if era in TOO_EARLY.get(genre, ()):
        raise ValueError(f"There is no {genre} in the {era}.")

    tails = {}
    for row in rows:
        if row["image_genre"] == genre:
            tails.setdefault(row["image_era"], []).append(row["framing_tail"])
    tail = Random(prompt).choice(tails.get(era) or tails[CONTEMPORARY])
    head = genre if era == CONTEMPORARY else f"{era} {genre}"
    return f"{capitalize_first(head)}: {prompt} {tail}"
