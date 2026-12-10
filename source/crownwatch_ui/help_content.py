"""The native reader and the offline HTML use the same local help content."""
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
import unicodedata


def docs_directory():
    source = Path(__file__).resolve().parents[1]
    return Path(getattr(sys, '_MEIPASS', source)) / 'docs'


def asset_directory():
    return docs_directory() / 'compatibility'


@lru_cache(maxsize=1)
def guide_content():
    return json.loads((asset_directory() / 'guide.json').read_bytes())


def step_figures(topic):
    if 'pictures' in topic:
        return dict(topic['pictures'])
    if 'image' in topic:
        return {topic['image_after']: topic['image']}
    return {}


@dataclass(frozen=True)
class ManualSection:
    key: str
    title: str
    introduction: str
    entries: tuple[tuple[str, str], ...]


def parse_manual(value):
    """Read the chapter headings, lead paragraphs and two-column control tables."""
    sections = []
    headings = list(re.finditer(r'^## (.+)$', value, re.MULTILINE))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(value)
        lines = value[heading.end():end].strip().splitlines()
        start = next((i for i, line in enumerate(lines) if line.startswith('|')), len(lines))
        lead = '\n'.join(lines[:start]).strip()
        entries = tuple(tuple(cell.strip() for cell in line.strip('|').split('|'))
                        for line in lines[start + 2:] if line.startswith('|'))
        if not entries or any(len(row) != 2 or not all(row) for row in entries):
            raise ValueError('The manual chapter needs a two-column control table.')
        sections.append(ManualSection(f's{index}', heading[1], lead, entries))
    if not sections:
        raise ValueError('The manual contains no chapters.')
    return tuple(sections)


@lru_cache(maxsize=1)
def manual_content():
    return parse_manual((docs_directory() / '使用说明书.md').read_text(encoding='utf-8'))


def search_key(value):
    return unicodedata.normalize('NFKC', value).casefold()
