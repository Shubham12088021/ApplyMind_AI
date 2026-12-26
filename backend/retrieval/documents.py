"""Clean source fields while retaining offsets into the original field."""
from dataclasses import dataclass
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import re

from . import embeddings
from .settings import SOURCES


class VisibleText(HTMLParser):
    blocks = {"p", "br", "li", "div", "section", "h1", "h2", "h3", "tr", "ul"}
    inline = {"a", "b", "i", "strong", "em", "span", "code", "pre", "u", "s", "small", "sub", "sup",
              "html", "body", "main", "ol", "table", "td", "th", "h4", "h5", "h6", "img", "hr"}

    def __init__(self, raw):
        super().__init__(convert_charrefs=False)
        self.lines = [0, *(m.end() for m in re.finditer("\n", raw))]
        self.characters = []
        self.spans = []
        self.hidden = 0
        self.feed(raw)
        self.close()

    def source_offset(self):
        row, col = self.getpos()
        return self.lines[row - 1] + col

    def handle_data(self, value):
        if not self.hidden:
            begin = self.source_offset()
            self.characters.extend(value)
            self.spans.extend((begin+i, begin+i+1) for i in range(len(value)))

    def handle_entityref(self, name):
        if not self.hidden:
            literal = "&" + name + ";"
            decoded = unescape(literal)
            self.characters.extend(decoded)
            start = self.source_offset()
            self.spans.extend([(start, start+len(literal))] * len(decoded))

    def handle_charref(self, name):
        self.handle_entityref("#" + name)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in self.blocks:
            self.handle_data("\n")
        elif tag not in self.inline:
            # Preserve technical notation such as vector<int> inside descriptions.
            self.handle_data(self.get_starttag_text())

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden-1)
        elif tag in self.blocks:
            self.handle_data("\n")


def clean(raw):
    parser = VisibleText(raw)
    visible = "".join(parser.characters)
    words, offsets, seen = [], [], set()
    for line in re.finditer(r"[^\r\n]+", visible):
        key = " ".join(line[0].split()).casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        for word in re.finditer(r"\S+", line[0]):
            begin, end = line.start()+word.start(), line.start()+word.end()
            if words:
                offsets.append(parser.spans[begin])
            words.append(word[0])
            offsets.extend(parser.spans[begin:end])
    return " ".join(words), offsets


@dataclass
class Chunk:
    source: str
    text: str
    original: str
    digest: str
    start: int
    end: int
    tokens: int


def chunks(app, settings):
    seen = set()
    for source in SOURCES:
        raw = getattr(app, source)
        if isinstance(raw, list):
            raw = ", ".join(dict.fromkeys(raw))
        if not raw:
            continue
        text, positions = clean(raw)
        if not text:
            continue
        from .settings import cloud_enabled
        if cloud_enabled():
            # Byte-bounded windows leave ample room for the hosted model's 512 token limit.
            start = 0
            while start < len(text):
                end = min(len(text), start+min(settings.chunk_size_tokens, 480))
                while len(text[start:end].encode("utf-8")) > 480:
                    end -= 1
                excerpt = text[start:end]
                digest = sha256(excerpt.encode()).hexdigest()
                if digest not in seen:
                    seen.add(digest)
                    begin, finish = positions[start][0], positions[end-1][1]
                    yield Chunk(source, excerpt, raw[begin:finish], digest, begin, finish, len(excerpt.encode("utf-8")))
                if end == len(text):
                    break
                start = max(start+1, end-settings.chunk_overlap_tokens)
            continue
        model = embeddings.load_model()
        tokenizer = model.tokenizer
        size = min(settings.chunk_size_tokens, model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False))
        overlap = min(settings.chunk_overlap_tokens, size-1)
        offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, truncation=False,
                            verbose=False)["offset_mapping"]
        start = 0
        while start < len(offsets):
            end = min(start + size, len(offsets))
            while True:
                left, right = offsets[start][0], offsets[end-1][1]
                excerpt = text[left:right]
                length = len(tokenizer(excerpt, add_special_tokens=False)["input_ids"])
                if length <= size or end == start + 1:
                    break
                end -= 1
            digest = sha256(excerpt.encode()).hexdigest()
            if digest not in seen:
                seen.add(digest)
                begin, finish = positions[left][0], positions[right-1][1]
                yield Chunk(source, excerpt, raw[begin:finish], digest, begin, finish, length)
            if end == len(offsets):
                break
            start = max(start+1, end-overlap)
