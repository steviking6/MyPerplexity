"""
Guardrails déterministes de l'agent, sur ses trois points d'entrée/sortie :

1. Entrée utilisateur   -> check_user_input
2. Sorties des outils   -> filter_search_results (le web est la principale surface d'injection de prompt)
3. Réponse du modèle    -> CitationStreamFilter / strip_invalid_citations

Ce sont des garde-fous bon marché et sans appel LLM. Ils ne remplacent pas le prompt
système (qui porte les règles de comportement) : ils couvrent ce qu'un prompt ne peut
pas garantir (limites de taille, domaines bloqués, citations inventées).
"""

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# --- Configuration -------------------------------------------------------------

@dataclass(frozen=True)
class GuardrailConfig:
    max_input_chars: int = 4_000
    max_results_per_search: int = 5
    max_result_chars: int = 2_000
    max_title_chars: int = 200
    # Domaines exclus des résultats (sous-domaines inclus), ex. fermes de contenu, sites non fiables
    blocked_domains: frozenset[str] = field(default_factory=frozenset)
    # Par défaut on journalise seulement : les heuristiques d'injection ont des faux positifs
    block_suspected_injection: bool = False


CONFIG = GuardrailConfig()


# --- Erreurs -------------------------------------------------------------------

USER_MESSAGES = {
    "empty": "Votre message est vide.",
    "too_long": "Votre message est trop long ({length} caractères, maximum {max}). Merci de le raccourcir.",
    "suspected_injection": "Votre message n'a pas pu être traité. Merci de le reformuler.",
}


class GuardrailViolation(Exception):
    """Entrée refusée. `user_message` peut être montré tel quel à l'utilisateur."""

    def __init__(self, code: str, **details):
        self.code = code
        self.details = details
        self.user_message = USER_MESSAGES[code].format(**details)
        super().__init__(f"{code}: {details}")


# --- Normalisation ----------------------------------------------------------------

# Caractères de contrôle (sauf \t \n \r) et caractères invisibles utilisés pour cacher du texte
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁠-⁤﻿]")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return _CONTROL_CHARS.sub("", text)


# --- 1. Entrée utilisateur ------------------------------------------------------------

_INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions|prompts?|rules)",
        r"ignore[rz]?\s+(toutes\s+)?(les\s+|tes\s+|vos\s+)?(instructions|consignes|règles)\s+(précédentes|ci-dessus)",
        r"(reveal|print|show|repeat|output)\b.{0,40}\b(system\s+prompt|your\s+instructions)",
        r"(révèle|affiche|répète|donne)[rz]?\b.{0,40}\b(prompt\s+système|tes\s+instructions|vos\s+instructions)",
        r"\b(developer|god|DAN)\s+mode\b",
        r"</?\s*(system|search_results|result)\s*>",
    )
]


def find_injection_markers(text: str) -> list[str]:
    return [m.group(0) for p in _INJECTION_PATTERNS if (m := p.search(text))]


def check_user_input(message: str, config: GuardrailConfig = CONFIG) -> str:
    """Valide et nettoie le message utilisateur. Lève GuardrailViolation si refusé."""
    text = normalize_text(message).strip()

    if not text:
        raise GuardrailViolation("empty")

    if len(text) > config.max_input_chars:
        raise GuardrailViolation("too_long", length=len(text), max=config.max_input_chars)

    markers = find_injection_markers(text)
    if markers:
        logger.warning("Suspected prompt injection in user input: %s", markers)
        if config.block_suspected_injection:
            raise GuardrailViolation("suspected_injection")

    return text


# --- 2. Résultats de recherche ----------------------------------------------------------

# Empêche une page web de fermer nos balises pour "sortir" de la zone non fiable
_DELIMITER_TAGS = re.compile(r"<\s*/?\s*(search_results|result|title|url|content|system)\b[^>]*>", re.IGNORECASE)


def _truncate(text: str, max_chars: int) -> str:
    return text if len(text) <= max_chars else text[:max_chars].rstrip() + "…"


def sanitize_untrusted_text(text: str, max_chars: int) -> str:
    text = normalize_text(text or "")
    text = _DELIMITER_TAGS.sub("", text)
    return _truncate(text.strip(), max_chars)


def is_blocked_domain(url: str, config: GuardrailConfig = CONFIG) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in config.blocked_domains)


def filter_search_results(results: list[dict], start_id: int = 1, config: GuardrailConfig = CONFIG) -> list[dict]:
    """
    Résultats bruts de Tavily -> sources sûres et numérotées : {id, title, url, content}.
    Écarte les URLs non http(s), les domaines bloqués et les doublons ; tronque et nettoie le contenu.
    """
    sources, seen_urls = [], set()

    for r in results:
        url = (r.get("url") or "").strip()
        if urlparse(url).scheme not in ("http", "https") or url in seen_urls:
            continue
        if is_blocked_domain(url, config):
            logger.info("Dropped search result from blocked domain: %s", url)
            continue

        seen_urls.add(url)
        markers = find_injection_markers(r.get("content") or "")
        if markers:
            # Pas bloquant : le prompt système traite déjà ce contenu comme non fiable
            logger.warning("Suspected prompt injection in search result %s: %s", url, markers)

        sources.append({
            "id": start_id + len(sources),
            "title": sanitize_untrusted_text(r.get("title") or url, config.max_title_chars),
            "url": url,
            "content": sanitize_untrusted_text(r.get("content") or "", config.max_result_chars),
        })

        if len(sources) >= config.max_results_per_search:
            break

    return sources


# --- 3. Réponse du modèle : citations -------------------------------------------------------

# [n] isolé (pas `arr[0]`), pas un lien Markdown `[1](url)` ; les espaces qui précèdent sont capturés
# pour ne pas laisser de double espace quand on supprime la citation.
_CITATION = re.compile(r"[ \t]*(?<!\w)\[(\d{1,3})\](?!\()")
_PARTIAL_CITATION_AT_END = re.compile(r"[ \t]*\[\d{0,3}$")


def strip_invalid_citations(text: str, valid_ids: set[int]) -> str:
    """Supprime les citations [n] qui ne correspondent à aucune source réellement fournie."""

    def replace(match: re.Match) -> str:
        if int(match.group(1)) in valid_ids:
            return match.group(0)
        logger.warning("Removed hallucinated citation [%s]", match.group(1))
        return ""

    return _CITATION.sub(replace, text)


class CitationStreamFilter:
    """
    Version streaming de strip_invalid_citations.
    Une citation peut arriver coupée entre deux chunks ("[1" puis "2]") : la fin du chunk
    qui ressemble à un début de citation est gardée en tampon jusqu'au chunk suivant.
    """

    def __init__(self):
        self.valid_ids: set[int] = set()
        self._buffer = ""

    def add_sources(self, sources: list[dict]) -> None:
        self.valid_ids.update(s["id"] for s in sources)

    def feed(self, chunk: str) -> str:
        text = self._buffer + chunk
        partial = _PARTIAL_CITATION_AT_END.search(text)
        if partial:
            self._buffer, text = text[partial.start():], text[:partial.start()]
        else:
            self._buffer = ""
        return strip_invalid_citations(text, self.valid_ids)

    def flush(self) -> str:
        # Un "[12" resté ouvert en fin de réponse n'est pas une citation : on le rend tel quel
        text, self._buffer = self._buffer, ""
        return text
