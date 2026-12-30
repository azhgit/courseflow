import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { rehypeHighlight } from '../utils/sourceMarkdown.js';

const REMARK_PLUGINS = [[remarkGfm, { singleTilde: false }]];

// Answers come from an LLM and sources from documents. react-markdown never renders raw HTML; images are dropped too,
// because loading one would let a crafted document send requests from the reader's browser.
const DISALLOWED = ['img'];

const COMPONENTS = {
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ),
  table: ({ children }) => (
    <div className="answer-table">
      <table>{children}</table>
    </div>
  ),
};

const NO_TERMS = [];

/**
 * AnswerMarkdown: Formatted assistant answer or source document
 * - isStreaming: show a cursor at the end
 * - highlightTerms: words to mark in the text
 */
export function AnswerMarkdown({ content, isStreaming = false, highlightTerms = NO_TERMS }) {
  return (
    <div className={`answer ${isStreaming ? 'answer-streaming' : ''}`}>
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        rehypePlugins={[[rehypeHighlight, highlightTerms]]}
        disallowedElements={DISALLOWED}
        components={COMPONENTS}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
