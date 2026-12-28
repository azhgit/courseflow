import { render, screen } from '@testing-library/react';
import { MessageBubble } from '../MessageBubble.jsx';

describe('MessageBubble', () => {
  it('renders user message styling', () => {
    const message = { id: '1', role: 'user', content: 'User text', status: 'complete' };
    const { container } = render(<MessageBubble message={message} />);

    expect(screen.getByText('User text')).toBeInTheDocument();
    // Updated class check to match new navy design
    const article = container.querySelector('article');
    expect(article).toHaveClass('bg-[#0F172A]');
  });

  it('renders assistant sources when complete', () => {
    const message = {
      id: '2',
      role: 'assistant',
      content: 'Answer',
      status: 'complete',
      sources: [{ name: 'doc-1.md' }],
    };

    render(<MessageBubble message={message} />);

    expect(screen.getByText('Answer')).toBeInTheDocument();
    expect(screen.getByText('doc-1.md')).toBeInTheDocument();
  });

  const renderAnswer = (content, status = 'complete') =>
    render(<MessageBubble message={{ id: '3', role: 'assistant', content, status }} />);

  it('renders bold text and lists in answers', () => {
    const { container } = renderAnswer(
      'The causes were:\n*   **Treaty of Versailles (1919):** Harsh terms.\n*   **Appeasement:** It failed.'
    );

    expect(screen.getByText('Treaty of Versailles (1919):').tagName).toBe('STRONG');
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(container).not.toHaveTextContent('*');
  });

  it('renders tables and inline code in answers', () => {
    renderAnswer('Use `await`.\n\n| A | B |\n|---|---|\n| 1 | 2 |');

    expect(screen.getByText('await').tagName).toBe('CODE');
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it('does not render HTML, images or script links from answers', () => {
    const { container } = renderAnswer(
      '<img src=x onerror=alert(1)> ![x](https://evil.example/x.png) [click](javascript:alert(1))'
    );

    expect(container.querySelector('article img')).toBeNull();
    expect(screen.getByText('click')).not.toHaveAttribute('href', expect.stringContaining('javascript'));
  });

  it('shows user messages exactly as typed', () => {
    render(
      <MessageBubble message={{ id: '4', role: 'user', content: 'What is **kwargs**?', status: 'complete' }} />
    );

    expect(screen.getByText('What is **kwargs**?')).toBeInTheDocument();
  });

  it('shows a cursor while an answer is streaming', () => {
    const { container } = renderAnswer('Partial **ans', 'in-progress');
    expect(container.querySelector('.answer-streaming')).not.toBeNull();
  });
});
