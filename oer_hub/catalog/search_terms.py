import re

import snowballstemmer

WORD_PATTERN = re.compile(r"[\w]+", re.UNICODE)


def stems(text):
    words = WORD_PATTERN.findall(text.casefold().replace("ё", "е"))
    # Snowball mutates a scratch buffer. Do not share it between requests.
    return snowballstemmer.stemmer("russian").stemWords(words)


def indexed_terms(*parts):
    words = set(stem for part in parts for stem in stems(part or ""))
    return " " + " ".join(sorted(words)) + " " if words else ""
