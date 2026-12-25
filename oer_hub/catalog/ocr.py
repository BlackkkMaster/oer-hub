"""Bound OCR work per page, independent of HTTP uploads."""

import subprocess


def recognize_page(data, number):
    image = subprocess.run(
        [
            "pdftoppm",
            "-f",
            str(number),
            "-l",
            str(number),
            "-singlefile",
            "-scale-to",
            "2200",
            "-gray",
            "-",
        ],
        input=data,
        capture_output=True,
        check=True,
        timeout=30,
    )
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "rus+eng"],
        input=image.stdout,
        capture_output=True,
        check=True,
        timeout=90,
    )
    return result.stdout.decode("utf-8").strip()
