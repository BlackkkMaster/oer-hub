import re

import snowballstemmer

RUSSIAN_STEMMER = snowballstemmer.stemmer("russian")
WORD_PATTERN = re.compile(r"[\w]+", re.UNICODE)


def stems(text):
    words = WORD_PATTERN.findall(text.casefold().replace("ё", "е"))
    return RUSSIAN_STEMMER.stemWords(words)


def indexed_terms(*parts):
    words = set(stem for part in parts for stem in stems(part or ""))
    return " " + " ".join(sorted(words)) + " " if words else ""
