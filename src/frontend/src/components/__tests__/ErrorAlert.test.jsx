import { render, screen } from '@testing-library/react';
import { ErrorAlert } from '../ErrorAlert.jsx';
import { mapSSEErrorToErrorState } from '../../utils/errorMapping.js';

describe('ErrorAlert for Gemini limits', () => {
  it('says when the daily quota resets', () => {
    const error = mapSSEErrorToErrorState(
      'daily_quota_exceeded',
      'The daily Gemini quota is used up. It resets at midnight Pacific time.',
      'gemini'
    );
    render(<ErrorAlert error={error} />);

    expect(screen.getByText(/resets at midnight pacific time/i)).toBeInTheDocument();
    expect(screen.queryByText(/you can retry in/i)).not.toBeInTheDocument();
  });

  it('counts down for the per-minute limit', () => {
    const error = mapSSEErrorToErrorState(
      'rate_limit_exceeded',
      'Gemini is receiving too many requests. Try again in 20s.',
      'gemini'
    );
    render(<ErrorAlert error={error} />);

    expect(screen.getByText(/gemini quota\/rate limit reached/i)).toBeInTheDocument();
    expect(screen.getByText('20s')).toBeInTheDocument();
  });
});
