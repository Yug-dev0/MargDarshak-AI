import React from 'react';

export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Unexpected rendering error' };
  }

  componentDidCatch(error, info) {
    console.error('[ErrorBoundary] Uncaught UI error:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{
          minHeight: '100vh',
          background: '#090b10',
          color: '#f8fafc',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '24px',
          textAlign: 'center',
          gap: '12px',
          fontFamily: 'Inter, system-ui, sans-serif',
        }}>
          <div style={{ fontSize: '32px' }}>⚠️</div>
          <h1 style={{ fontSize: '20px', fontWeight: 700 }}>Command Center Hit an Unexpected Error</h1>
          <p style={{ color: '#94a3b8', maxWidth: '460px', fontSize: '13px' }}>{this.state.message}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            style={{
              background: '#f97316',
              color: '#fff',
              border: 'none',
              padding: '9px 18px',
              borderRadius: '8px',
              fontWeight: 600,
            }}
          >
            Reload Command Center
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
