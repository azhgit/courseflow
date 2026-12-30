/**
 * Helpers for showing a source document as Markdown.
 */

/** Remove the YAML block that scraped documents start with. */
export function stripFrontMatter(text) {
  return text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '');
}

/**
 * rehype plugin: wrap each match of the terms in <mark>.
 *
 * It changes text nodes only, so terms and documents can never add HTML.
 */
export function rehypeHighlight(terms) {
  const escaped = terms
    .filter(Boolean)
    .sort((a, b) => b.length - a.length) // longest first, so "photosynthesis" wins over "photo"
    .map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (escaped.length === 0) return undefined;
  const pattern = new RegExp(`(${escaped.join('|')})`, 'gi');

  const markText = (node) => {
    if (node.type !== 'text') {
      if (node.children) node.children = node.children.flatMap(markText);
      return [node];
    }
    // split() with a capture group puts the matches at the odd positions
    return node.value.split(pattern).flatMap((value, i) => {
      if (!value) return [];
      const text = { type: 'text', value };
      return i % 2
        ? [{ type: 'element', tagName: 'mark', properties: {}, children: [text] }]
        : [text];
    });
  };

  return (tree) => {
    markText(tree);
  };
}
