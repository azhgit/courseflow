import { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { buildUrl } from '../api/client';
import { stripFrontMatter } from '../utils/sourceMarkdown.js';
import { AnswerMarkdown } from './AnswerMarkdown.jsx';

export function SourcePreview({ sourceName, sourcePath, onClose, highlightTerms = [] }) {
  const [content, setContent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    const fetchContent = async () => {
      try {
        const encodedPath = sourcePath
          .split('/')
          .map((segment) => encodeURIComponent(segment))
          .join('/');
        const response = await fetch(buildUrl(`/api/v1/source/${encodedPath}`));

        if (!response.ok) {
          if (response.status === 404) setError('Source file not found');
          else if (response.status === 403) setError('Access denied to this source');
          else setError('Failed to load source file');
          return;
        }

        const data = await response.json();
        if (data.success && data.data?.content) {
          setContent(data.data.content);
        } else {
          setError('Invalid response format');
        }
      } catch (err) {
        console.warn('Failed to load source:', err);
        setError('Could not load this source. Check your connection, then open it again.');
      } finally {
        setLoading(false);
      }
    };

    fetchContent();
  }, [sourcePath]);

  useEffect(() => {
    const handleKeyDown = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  // Responsive breakpoint: treat >=768px as "desktop/tablet" mode
  const isWide = true; // 所有裝置統一置中顯示

  if (typeof document === 'undefined') return null;

  return createPortal(
    <>
      {/* Backdrop */}
      <div
        style={{ position: 'fixed', inset: 0, zIndex: 9999, backgroundColor: 'rgba(0,0,0,0.6)' }}
        onClick={onClose}
      />

      {/*
        Outer positioner: full-screen flex container
        - Mobile (<768px):  align to bottom
        - Tablet/Desktop (>=768px): center both axes
        All in inline style → no Tailwind JIT dependency
      */}
      <div
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 10000,
          display: 'flex',
          alignItems: isWide ? 'center' : 'flex-end',
          justifyContent: isWide ? 'center' : 'stretch',
          pointerEvents: 'none',
        }}
      >
        {/*
          Modal panel
          - Mobile:  full width, 75vh height, rounded top only
          - Tablet+: max 600px wide, auto height capped at 85vh, fully rounded
        */}
        <div
          style={{
            pointerEvents: 'auto',
            display: 'flex',
            flexDirection: 'column',
            width: 'calc(100% - 32px)',
            maxWidth: '600px',
            maxHeight: '85vh',
            overflow: 'hidden',
            backgroundColor: '#ffffff',
            borderRadius: '16px',
            boxShadow: '0 8px 40px rgba(0,0,0,0.2)',
          }}
          onClick={(e) => e.stopPropagation()}
        >
          {/* Header */}
          <div style={{
            flexShrink: 0,
            borderBottom: '1px solid #E2E8F0',
            padding: '16px 24px',
            backgroundColor: '#ffffff',
          }}>
            <div className="flex items-center justify-between">
              <div className="min-w-0">
                <h2 className="truncate text-[18px] font-semibold text-[#0F172A]">
                  {sourceName}
                </h2>
                <p className="truncate text-[12px] text-[#94A3B8]">{sourceName}</p>
              </div>
              <button
                onClick={onClose}
                className="ml-4 flex h-8 w-8 flex-none items-center justify-center rounded-lg bg-[#F1F5F9] text-[#475569] transition-colors hover:bg-[#E2E8F0]"
                aria-label="Close"
              >
                <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                  <path d="M15 5L5 15M5 5L15 15" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
            </div>
          </div>

          {/* Scrollable Content */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '16px 24px' }}>
            {loading && (
              <div className="flex items-center justify-center py-10">
                <div className="h-6 w-6 animate-spin rounded-full border-2 border-[#E2E8F0] border-t-[#0D9488]" />
              </div>
            )}
            {error && (
              <div className="rounded-lg border border-[#FEE2E2] bg-[#FEF2F2] px-3 py-3">
                <p className="text-[13px] text-[#DC2626]">{error}</p>
              </div>
            )}
            {content && !loading && (
              <div className="source-document">
                <AnswerMarkdown content={stripFrontMatter(content)} highlightTerms={highlightTerms} />
              </div>
            )}
            {!content && !loading && !error && (
              <div className="flex items-center justify-center py-10">
                <p className="text-[14px] text-[#94A3B8]">No content available</p>
              </div>
            )}
          </div>

        </div>{/* end modal panel */}
      </div>{/* end positioner */}
    </>,
    document.body
  );
}
