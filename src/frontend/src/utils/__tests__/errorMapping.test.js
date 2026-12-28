import { mapHttpErrorToErrorState, mapSSEErrorToErrorState } from '../errorMapping.js';

describe('error mapping', () => {
  it('tells rate-limited users when to retry', () => {
    const state = mapHttpErrorToErrorState(429, { error: { retry_after_seconds: 90 } });

    expect(state).toEqual({
      type: 'ip_limit',
      message: 'Demo limit reached. Try again in 2 minutes.',
      retry_after: 90,
    });
  });

  it('reports a connection error when there was no HTTP response', () => {
    expect(mapHttpErrorToErrorState(undefined, undefined).message).toMatch(/connection error/i);
  });

  it('explains the daily limit', () => {
    expect(mapSSEErrorToErrorState('daily_quota_exceeded', 'raw').type).toBe('daily_quota');
  });
});
