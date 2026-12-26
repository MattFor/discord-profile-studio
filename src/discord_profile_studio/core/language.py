from collections.abc import Mapping

_texts: dict[str, str] = {}


# The text in the language of the window. The English one is the key, and stays where a language
# has no other. The CLI never picks a language, so its output is English
def tr(text: str, **values: object) -> str:
    text = _texts.get(text, text)
    return text.format(**values) if values else text


def use(texts: Mapping[str, str]) -> None:
    _texts.clear()
    _texts.update(texts)
