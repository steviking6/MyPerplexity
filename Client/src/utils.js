export function hostname(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

// Comme côté serveur : des [n] isolés (pas `arr[0]`) et qui ne sont pas déjà un lien Markdown `[1](url)`.
// Les citations collées ([3][8]) sont regroupées pour ne pas être coupées par un retour à la ligne.
const CITATION_GROUP = /(?<!\w)(?:\[\d{1,3}\](?!\())+/g

/** Transforme `[3][8]` en lien `#cite-3,8`, rendu ensuite comme un groupe de pastilles cliquables. */
export function linkCitations(markdown) {
  return markdown.replace(CITATION_GROUP, (group) => {
    const ids = group.match(/\d+/g).join(',')
    return `[${ids}](#cite-${ids})`
  })
}
