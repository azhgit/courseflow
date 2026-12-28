import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../../App.jsx';

const encoder = new TextEncoder();
const examples = { ok: true, json: async () => ({ examples: ['Example question'] }) };

function mockFetch(onQuery) {
  vi.spyOn(global, 'fetch').mockImplementation(async (url, options) =>
    String(url).endsWith('/query/stream') ? onQuery(options) : examples
  );
}

async function ask(user, question) {
  await user.type(screen.getByLabelText(/ask your question/i), question);
  await user.click(screen.getByRole('button', { name: /send/i }));
}

describe('request lifecycle', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('shows the rate limit instead of a connection error on HTTP 429', async () => {
    mockFetch(async () => ({
      ok: false,
      status: 429,
      json: async () => ({ error: { type: 'rate_limit_exceeded', retry_after_seconds: 600 } }),
    }));
    const user = userEvent.setup();
    render(<App />);

    await ask(user, 'Test question');

    expect(await screen.findByText(/try again in 10 minutes/i)).toBeInTheDocument();
    expect(screen.queryByText(/connection/i)).not.toBeInTheDocument();
  });

  it('cancels the running stream when a new chat starts', async () => {
    let signal;
    mockFetch(async (options) => {
      signal = options.signal;
      const body = new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode('data: {"type":"chunk","content":"Partial"}\n\n'));
          signal.addEventListener('abort', () =>
            controller.error(new DOMException('Aborted', 'AbortError'))
          );
        },
      });
      return { ok: true, body };
    });
    const user = userEvent.setup();
    render(<App />);
    await ask(user, 'Test question');
    await screen.findByText(/Partial/);

    await user.click(screen.getByRole('button', { name: /new chat/i }));
    await user.click(screen.getByRole('button', { name: /clear history/i }));

    expect(signal.aborted).toBe(true);
    await waitFor(() => expect(screen.queryByText(/Partial/)).not.toBeInTheDocument());
    expect(screen.queryByText(/request failed/i)).not.toBeInTheDocument();
    expect(screen.getByLabelText(/ask your question/i)).toBeEnabled();
  });
});
