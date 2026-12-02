"""Detect reference-list / bibliography headings in several languages."""
import re

REF_HEADING_RE = re.compile(
    r"^\s*(?:[0-9IVX]+\.?\s*)?(references|reference list|bibliography|works cited|literature cited|"
    r"referencias|bibliografía|bibliographie|références|literatur|literaturverzeichnis|"
    r"riferimenti|bibliografia|referências)\s*:?\s*$", re.I)
