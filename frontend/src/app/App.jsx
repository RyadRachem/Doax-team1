import { RouterProvider } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext.jsx';
import { ToastProvider } from '../components/ToastContext.jsx';
import { ErrorBoundary } from '../components/ErrorBoundary.jsx';
import { router } from './routes.jsx';

export default function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </ToastProvider>
    </ErrorBoundary>
  );
}
