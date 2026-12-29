"""
Finds wanted fragrances in swap subreddit listings

Reads a listing the way a buyer would: only what is offered counts, so WTB posts, sold
or struck-through lines, trade wish lists and "inspired by" mentions are left out.
"""

import html
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional

STRUCK = '\x00'

TITLE_TAG = re.compile(r'\b(wts|wtb|wtt|iso)\b', re.IGNORECASE)
CLOSED_FLAIR = re.compile(r'sold|closed|complete|announcement', re.IGNORECASE)
STRIKETHROUGH = re.compile(r'~~(?:(?!~~|\n\s*\n).)+~~', re.DOTALL)
MARKDOWN_LINK = re.compile(r'\[([^\]]*)\]\([^)]*\)')
URL = re.compile(r'https?://\S+')
PRICE = re.compile(r'\$\s*\d|\d\s*\$|\b\d+\s*(?:usd|shipped)\b', re.IGNORECASE)
SOLD = re.compile(r'\bSOLD\b|^\W*(?i:sold)\b|\b(?i:sold)\W*$|\b(?i:no longer available)\b')
NOT_SOLD = re.compile(r'\b(?:not|un)\s*sold\b|\bsold\s+(?:separately|together|as|by|out)\b', re.IGNORECASE)

# Text after one of these is what the seller wants, not what they have
WANTED_IN_RETURN = re.compile(
    r"\b(?:iso|in search of|wtb|want to buy|wish ?list|looking for|interested in|"
    r"(?:will|would|i['’]d|only ones i['’]d)\s+consider|trad(?:e|es|ing)\b[^.$|]{0,80}?\bfor)\b",
    re.IGNORECASE)
LIST_FOLLOWS = re.compile(r':\W*$|\blist\W*$|\b(?:below|following)\b', re.IGNORECASE)
SALE_HEADER = re.compile(r'^\W*(?:for sale|for trade|fs|wts|wtt|selling|available)\b', re.IGNORECASE)

# Text after one of these names the fragrance a dupe copies
COPY_OF = re.compile(
    r'\b(?:inspired by|inspiration|inspo|(?:dupe|clone|copy|impression|version) (?:of|for)|smells like|similar to)\b',
    re.IGNORECASE)
PARENTHESES = re.compile(r'\(([^()]*)\)')

# Words that describe a bottle rather than name it
DESCRIPTORS = frozenset(
    'a and approx approximately authentic batch bnib bnwt bottle bottles box boxed brand cap com conus '
    'decant decants edc edp edt extrait fp free full fullness imgur in included left like missing ml mls '
    'new nib no obo off only or oz parfum partial pics picture pictures pres presentation price sealed '
    'ship shipped shipping sold spray sprayed sprays test tested tester usd used with without x'.split())


def normalize(text: str) -> str:
    """Lowercase, drop accents and apostrophes, and turn other punctuation into spaces"""
    text = unicodedata.normalize('NFKD', html.unescape(text))
    text = ''.join(char for char in text if not unicodedata.combining(char)).lower()
    text = re.sub(r"['’‘`´]", '', text).replace('&', ' and ')
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


def _phrase_pattern(phrase: str) -> Optional[re.Pattern]:
    """Match a phrase as whole words, with or without the spaces: "BR540" also finds "BR 540" """
    tokens = re.findall(r'[a-z]+|\d+', normalize(phrase))
    if not tokens:
        return None
    # Sizes are often glued on ("Percival75ml"), so only the same kind of character blocks the end
    end = r'(?!\d)' if tokens[-1].isdigit() else r'(?![a-z])'
    return re.compile(r'(?<![a-z0-9])' + ' ?'.join(tokens) + end)


def _patterns(text: str) -> List[re.Pattern]:
    """Compile every spelling in a /-separated list"""
    return [pattern for pattern in map(_phrase_pattern, text.split('/')) if pattern]


@dataclass
class WantedFragrance:
    """One want-list entry, written as "Brand / Alias - Name / Alias !skip" """
    entry: str
    label: str
    names: List[re.Pattern]
    brands: List[re.Pattern]
    excluded: List[re.Pattern]

    @classmethod
    def parse(cls, entry: str) -> Optional['WantedFragrance']:
        """Parse a want-list entry; returns None when it has no fragrance name"""
        excluded = [p for word in re.findall(r'!(\S+)', entry) for p in _patterns(word)]
        text = re.sub(r'!\S+', '', entry).strip()
        parts = re.split(r'\s+[-–—](?:\s+|$)', text, maxsplit=1)
        brand, name = parts if len(parts) == 2 else ('', parts[0])

        names = _patterns(name)
        if not names:
            return None
        label = ' '.join(part.split('/')[0].strip() for part in (brand, name) if part)
        return cls(entry=entry.strip(), label=label, names=names, brands=_patterns(brand), excluded=excluded)

    def named_in(self, line: str) -> bool:
        """Check if a line offers this fragrance"""
        line = self._without_copied_names(line)
        text = normalize(line)
        return any(p.search(text) for p in self.names) and not any(p.search(text) for p in self.excluded)

    def brand_in(self, text: str) -> bool:
        """Check if the brand is mentioned; always true when the entry has no brand"""
        return not self.brands or any(p.search(text) for p in self.brands)

    def _without_copied_names(self, line: str) -> str:
        """Drop the original's name from a dupe's line: "Grand Amber (MFK Grand Soir)" """
        def keep_or_drop(match: re.Match) -> str:
            before = normalize(line[:match.start()])
            for brand in self.brands:
                before = brand.sub(' ', before)
            other_name = [w for w in before.split() if w.isalpha() and w not in DESCRIPTORS]
            if other_name and any(p.search(normalize(match.group(1))) for p in self.names):
                return ' '
            return match.group(0)

        line = PARENTHESES.sub(keep_or_drop, line)
        copy = COPY_OF.search(line)
        return line[:copy.start()] if copy else line


@dataclass
class Listing:
    """What a swap post offers"""
    title: str
    offered: List[str] = field(default_factory=list)
    sold: List[str] = field(default_factory=list)


@dataclass
class SwapMatch:
    """A wanted fragrance found in a listing"""
    wanted: WantedFragrance
    text: str


def _offered_title(title: str, flair: str) -> Optional[str]:
    """Return the part of a title that is for sale or trade, or None if nothing is"""
    tags = list(TITLE_TAG.finditer(title))
    if not tags:
        return title if re.search(r'\bwt[st]\b', flair, re.IGNORECASE) else None

    offered, found, group = [], False, set()
    for index, tag in enumerate(tags):
        group.add(tag.group(1).lower())
        end = tags[index + 1].start() if index + 1 < len(tags) else len(title)
        segment = title[tag.end():end]
        if not normalize(segment) and index + 1 < len(tags):
            continue  # "[WTS] [WTT] ..." is one group of tags
        if 'wts' in group or group == {'wtt'}:
            found = True
            if group == {'wtt'}:
                segment = re.split(r'\bfor\b', segment, flags=re.IGNORECASE)[0]
            offered.append(segment)
        group = set()
    return ' '.join(offered) if found else None


def _clean(line: str) -> str:
    """Strip markdown and links from a line for display"""
    line = URL.sub('', MARKDOWN_LINK.sub(r'\1', line)).replace(STRUCK, '')
    line = re.sub(r'\\(.)', r'\1', line)
    return re.sub(r'\s+', ' ', re.sub(r'[*#`]+|&#x200b;|\u200b', '', line, flags=re.IGNORECASE)).strip(' >|-•')


def _names_nothing(line: str) -> bool:
    """Check for a line that only continues an item: a price, a size, "Full pres" """
    return all(not w.isalpha() or w in DESCRIPTORS for w in normalize(_clean(line)).split())


def parse_listing(post: Dict) -> Optional[Listing]:
    """
    Work out what a swap post still offers

    Returns:
        Listing, or None if the post isn't an open sale or trade
    """
    flair = post.get('link_flair_text') or ''
    if CLOSED_FLAIR.search(flair):
        return None
    title = _offered_title(html.unescape(post.get('title') or ''), flair)
    if title is None:
        return None

    listing = Listing(title=title)
    body = html.unescape(post.get('selftext') or '').replace('\\~', ' ')

    def mark_struck(match: re.Match) -> str:
        listing.sold.append(match.group(0).replace('~~', ''))
        return STRUCK

    body = STRIKETHROUGH.sub(mark_struck, body)

    in_wish_list = False
    for line in body.split('\n'):
        if not line.strip():
            continue

        if SOLD.search(line) and not NOT_SOLD.search(line):
            if STRUCK in line or normalize(_clean(line)) != 'sold':
                listing.sold.append(line)
            elif not listing.offered:
                return None  # The post opens with SOLD
            else:
                # A bare SOLD belongs to the item above, which can span several lines
                while listing.offered:
                    listing.sold.append(listing.offered.pop())
                    if not _names_nothing(listing.sold[-1]):
                        break
            continue

        want = WANTED_IN_RETURN.search(line)
        if want:
            rest = line[want.end():]
            in_wish_list = bool(LIST_FOLLOWS.search(rest)) or not normalize(rest)
            line = line[:want.start()]
        elif in_wish_list and (PRICE.search(line) or SALE_HEADER.search(line)):
            in_wish_list = False
        elif in_wish_list:
            continue

        if _clean(line):
            listing.offered.append(line)

    return listing


def find_wanted(post: Dict, wanted: List[WantedFragrance]) -> List[SwapMatch]:
    """
    Find want-list fragrances that a swap post offers

    Args:
        post: Post dictionary from Reddit client
        wanted: Parsed want list

    Returns:
        One match per wanted fragrance, with the listing text that names it
    """
    if not wanted:
        return []
    listing = parse_listing(post)
    if listing is None:
        return []

    whole_text = normalize(' '.join([listing.title, *listing.offered, *listing.sold]))
    matches = []
    for item in wanted:
        if not item.brand_in(whole_text):
            continue
        text = _matching_text(item, listing)
        if text is not None:
            matches.append(SwapMatch(wanted=item, text=text))
    return matches


def _price_lines_after(index: int, listing: Listing) -> List[str]:
    """Return the lines from an item down to its price, or nothing if no price follows"""
    parts = []
    for line in listing.offered[index + 1:index + 4]:
        if not _names_nothing(line):
            break
        parts.append(_clean(line))
        if PRICE.search(line):
            return parts
    return []


def _matching_text(item: WantedFragrance, listing: Listing) -> Optional[str]:
    """Return the line that offers the item plus its price line, or None if it isn't offered"""
    for index, line in enumerate(listing.offered):
        if item.named_in(line):
            text = _clean(line)
            if not PRICE.search(text):
                text = ' '.join([text, *_price_lines_after(index, listing)])
            return text[:200]

    if item.named_in(listing.title) and not any(item.named_in(line) for line in listing.sold):
        priced = next((_clean(line) for line in listing.offered if PRICE.search(line)), '')
        return priced[:200]
    return None
