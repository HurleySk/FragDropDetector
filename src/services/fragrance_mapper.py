"""
Works out which original fragrance a Montagne product is inspired by
"""

import logging
import re
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Brands the patterns below would cut in half
MULTI_WORD_BRANDS = {
    'MAISON FRANCIS KURKDJIAN': 'Maison Francis Kurkdjian',
    'MARC ANTOINE BARROIS': 'Marc-Antoine Barrois',
    'YVES SAINT LAURENT': 'Yves Saint Laurent',
    'VILHELM PARFUMERIE': 'Vilhelm Parfumerie',
    'PARFUMS DE MARLY': 'Parfums de Marly',
    'FRAGRANCE DU BOIS': 'Fragrance Du Bois',
    'TIZIANA TERENZI': 'Tiziana Terenzi',
    'MAISON MARGIELA': 'Maison Margiela',
    'FREDERIC MALLE': 'Frederic Malle',
    'LOUIS VUITTON': 'Louis Vuitton',
    'ORMONDE JAYNE': 'Ormonde Jayne',
    'MEMO PARIS': 'Memo Paris',
    'MIND GAMES': 'Mind Games',
    'TOM FORD': 'Tom Ford',
    'LE LABO': 'Le Labo',
    'BY KILIAN': 'By Kilian',
    'BOND NO': 'Bond No. 9',
}

# \w covers accented characters, as in ALTHAÏR and CÈDRE
PATTERNS = [
    # "INSPIRED BY PARFUMS DE MARLY LAYTON" - try multi-word first
    re.compile(r'INSPIRED BY\s+([\w\s&\.\']+?)\s+([\w\s\-\']+?)(?:\s*$|\s*-)', re.IGNORECASE | re.UNICODE),
    # "INSPIRED BY BRAND'S NAME" pattern
    re.compile(r'INSPIRED BY\s+([\w\s&\.]+?)\'S\s+([\w\s]+)', re.IGNORECASE | re.UNICODE),
    # Alternative patterns for edge cases
    re.compile(r'inspired by:\s*([^-]+?)\s*-\s*(.+)', re.IGNORECASE),
    re.compile(r'clone of\s+([\w\s&\.]+?)\s+([\w\s]+)', re.IGNORECASE | re.UNICODE),
    # Lenient patterns for typos and missing BY
    # "INSPIRED TOM FORD NAME" (missing BY)
    re.compile(r'INSPIRED\s+([A-Z][A-Z\s&\.]+?)\s+([\w\s\-\']+?)(?:\s*$|\s*-)', re.IGNORECASE | re.UNICODE),
    # "ISNPIRED BY BRAND NAME" (typo: missing S)
    re.compile(r'ISNPIRED BY\s+([\w\s&\.\']+?)\s+([\w\s\-\']+?)(?:\s*$|\s*-)', re.IGNORECASE | re.UNICODE),
]

BRAND_ALIASES = {
    'MFK': 'Maison Francis Kurkdjian',
    'PDM': 'Parfums de Marly',
    'YSL': 'Yves Saint Laurent',
    'TF': 'Tom Ford',
    'BVLGARI': 'Bvlgari',
    'BULGARI': 'Bvlgari',
    'BN9': 'Bond No. 9',
    'BOND NO': 'Bond No. 9',
}


def extract_original(product_name: str) -> Optional[Tuple[str, str]]:
    """
    Get the brand and name of the original fragrance from a product name

    Returns:
        (brand, fragrance name), or None if the product name doesn't say
    """
    text = product_name.upper()
    match = next(filter(None, (pattern.search(text) for pattern in PATTERNS)), None)
    if match is None:
        return None
    brand, fragrance = (group.strip() for group in match.groups())

    positions = {name: text.find(key) for key, name in MULTI_WORD_BRANDS.items() if key in text}
    if positions:
        # "INSPIRED BY L'IMMENSITE BY LOUIS VUITTON" names the fragrance first
        if fragrance.startswith('BY '):
            fragrance = brand
        brand = min(positions, key=positions.get)
        fragrance = _without_leading(fragrance, set(brand.upper().replace('-', ' ').split()))
    else:
        brand = BRAND_ALIASES.get(brand) or MULTI_WORD_BRANDS.get(brand) or _capitalize(brand)

    logger.info(f"Extracted original of '{product_name}': {brand} - {_capitalize(fragrance)}")
    return brand, _capitalize(fragrance)


def is_blend(original_name: Optional[str]) -> bool:
    """Check if a product mixes several fragrances, which Parfumo has no page for"""
    return ' AND ' in f' {original_name or ""}'.upper()


def _without_leading(text: str, words: set) -> str:
    """Drop the given words from the start of a text, unless nothing would be left"""
    parts = text.split()
    while parts and parts[0] in words:
        parts.pop(0)
    return ' '.join(parts) or text


def _capitalize(text: str) -> str:
    """Capitalize every word"""
    return ' '.join(word.capitalize() for word in text.split())
