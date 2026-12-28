"""
Text for the game's "string" fields, which only take plain ASCII. The message server (astrond) stops, and takes
everyone's connection with it, when a server sends anything else: a curly quote typed on a phone is enough.
Anything typed by a person goes through plainText before a server sends it.
"""
import unicodedata

# characters with an obvious plain spelling that unicodedata would otherwise just drop
SPELLINGS = str.maketrans({
    '\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201b': "'", '\u2032': "'",
    '\u201c': '"', '\u201d': '"', '\u201e': '"', '\u201f': '"', '\u2033': '"',
    '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-', '\u2015': '-', '\u2212': '-',
    '\u2022': '*',
})


def plainText(text, limit=None):
    """The closest plain ASCII to text: quotes straightened, accents removed, emoji and control codes left out."""
    text = unicodedata.normalize('NFKD', str(text).translate(SPELLINGS))
    text = ''.join(c for c in text if c == '\n' or ' ' <= c <= '~')
    return text if limit is None else text[:limit]
