import re


def natural_key(value):
    """Prefix each number with its digit count for sorting up to 255-char names."""

    def encode(match):
        digits = str(int(match.group()))
        return f"{len(digits):03d}{digits}"

    return re.sub(r"\d+", encode, value.casefold())
