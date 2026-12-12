export function hostname(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

// Comme côté serveur : un [n] isolé (pas `arr[0]`) et qui n'est pas déjà un lien Markdown `[1](url)`
const CITATION = /(?<!\w)\[(\d{1,3})\](?!\()/g

/** Transforme les [n] en liens `#cite-n`, rendus ensuite comme des pastilles cliquables. */
export function linkCitations(markdown) {
  return markdown.replace(CITATION, '[$1](#cite-$1)')
}
