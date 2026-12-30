import { render, screen, waitFor } from '@testing-library/react';
import { SourcePreview } from '../SourcePreview.jsx';

async function renderSource(content, highlightTerms = []) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ ok: true, json: async () => ({ success: true, data: { content } }) }))
  );
  render(
    <SourcePreview
      sourceName="doc.md"
      sourcePath="docs/biology/doc.md"
      onClose={() => {}}
      highlightTerms={highlightTerms}
    />
  );
  // The preview is a portal on document.body
  await waitFor(() => expect(document.querySelector('.answer')).not.toBeNull());
  return document.querySelector('.answer');
}

describe('SourcePreview', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('renders Markdown without raw marks', async () => {
    const body = await renderSource('# Title\n\n**Key:** value\n\n- one\n- two');

    expect(screen.getByRole('heading', { name: 'Title' })).toBeInTheDocument();
    expect(screen.getByText('Key:').tagName).toBe('STRONG');
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(body).not.toHaveTextContent('*');
  });

  it('does not run HTML from documents or highlight terms', async () => {
    const body = await renderSource(
      'Text <img src=x onerror=alert(1)> <script>alert(1)</script> [link](javascript:alert(1))',
      ['<img src=x onerror=alert(1)>']
    );

    expect(body.querySelector('img, script')).toBeNull();
    expect(screen.getByText('link').getAttribute('href') ?? '').not.toContain('javascript');
  });

  it('highlights terms, also inside bold text', async () => {
    const body = await renderSource('A **Mark** and photosynthesis (light).', [
      'photo', 'photosynthesis', 'mark', '(light)',
    ]);

    const marks = [...body.querySelectorAll('mark')].map((m) => m.textContent);
    expect(marks).toEqual(['Mark', 'photosynthesis', '(light)']);
    expect(body).toHaveTextContent('A Mark and photosynthesis (light).');
  });

  it('hides the metadata block of scraped documents', async () => {
    const body = await renderSource('---\ntitle: X\nword_count: 5\n---\n\n# Real title\n\nBody\n\n---\n\nEnd');

    expect(body).not.toHaveTextContent('word_count');
    expect(body).toHaveTextContent('Real title');
    expect(body).toHaveTextContent('End');
  });

  it('shows an error instead of sample text when the request fails', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    render(
      <SourcePreview
        sourceName="photosynthesis.md"
        sourcePath="docs/biology/photosynthesis.md"
        onClose={() => {}}
      />
    );

    expect(await screen.findByText(/could not load this source/i)).toBeInTheDocument();
    expect(document.querySelector('.answer')).toBeNull();
    vi.restoreAllMocks();
  });
});
