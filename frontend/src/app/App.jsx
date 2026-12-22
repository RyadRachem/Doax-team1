import { RouterProvider } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext.jsx';
import { ToastProvider } from '../components/ToastContext.jsx';
import { ErrorBoundary } from '../components/ErrorBoundary.jsx';
import { I18nProvider } from '../i18n/index.jsx';
import { router } from './routes.jsx';

export default function App() {
  return (
    <ErrorBoundary>
      <I18nProvider>
        <ToastProvider>
          <AuthProvider>
            <RouterProvider router={router} />
          </AuthProvider>
        </ToastProvider>
      </I18nProvider>
    </ErrorBoundary>
  );
}
