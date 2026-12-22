import { Component } from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';
import { Card } from './Card.jsx';
import { Button } from './Button.jsx';

export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error instanceof Error ? error.message : 'Une erreur inattendue est survenue.',
    };
  }

  handleReset = () => {
    this.setState({ hasError: false, message: '' });
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: '100dvh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 'var(--space-6)',
            backgroundColor: 'var(--bg)',
          }}
        >
          <Card style={{ maxWidth: 480, width: '100%', textAlign: 'center' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 'var(--space-3)', color: 'var(--status-rejected-text)' }}>
              <AlertTriangle size={32} aria-hidden="true" />
            </div>
            <h1 className="rc-h1" style={{ marginBottom: 'var(--space-2)' }}>
              Erreur d&apos;affichage
            </h1>
            <p className="rc-muted" style={{ marginBottom: 'var(--space-4)' }}>
              {this.state.message}
            </p>
            <Button variant="primary" icon={RotateCcw} onClick={this.handleReset}>
              Recharger l&apos;application
            </Button>
          </Card>
        </div>
      );
    }

    return this.props.children;
  }
}
