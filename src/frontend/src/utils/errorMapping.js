/**
 * Error mapping from HTTP responses to user-facing error types
 */

export function mapHttpErrorToErrorState(status, body) {
  if (status === 429) {
    const retryAfter = body?.error?.retry_after_seconds ?? 3600;
    const minutes = Math.max(1, Math.ceil(retryAfter / 60));
    return {
      type: 'ip_limit',
      message: `Demo limit reached. Try again in ${minutes} minute${minutes === 1 ? '' : 's'}.`,
      retry_after: retryAfter,
    };
  }

  if (status === 503) {
    return {
      type: 'network_error',
      message: 'Service unavailable. Try again later.',
    };
  }

  if (status >= 500) {
    return {
      type: 'network_error',
      message: 'Server error. Please try again.',
    };
  }

  return {
    type: 'network_error',
    message: 'Connection error. Please check your network and try again.',
  };
}

/**
 * Map SSE stream error events to error states
 */
export function mapSSEErrorToErrorState(errorType, message, errorSource = null) {
  if (errorType === 'no_relevant_documents') {
    return {
      type: 'no_documents',
      message: message || 'No content found for this query. Try rephrasing your question.',
    };
  }

  if (errorType === 'daily_quota_exceeded') {
    return {
      type: 'daily_quota',
      message: 'Daily demo limit reached. Resets at midnight Pacific time.',
    };
  }

  if (errorType === 'rate_limit_exceeded') {
    const sourceLabel = errorSource === 'local_guard' ? 'Local guard' : 'Gemini';
    return {
      type: 'rate_limit',
      source: errorSource || 'gemini',
      message: `${sourceLabel} rate limit reached. ${message || 'Please retry later.'}`,
    };
  }

  // For service_unavailable, internal_error, and other errors, use the API message
  return {
    type: 'network_error',
    message: message || 'Connection lost. Please try again.',
  };
}
