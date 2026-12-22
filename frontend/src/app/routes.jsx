import { createBrowserRouter } from 'react-router-dom';
import { ROLES } from '../config/navConfig.js';
import { AppShell } from '../layout/AppShell.jsx';
import { RequireAuth, RoleRoute, RootRedirect } from './guards.jsx';
import LoginPage from '../pages/shared/LoginPage.jsx';
import CandidateRsvpPage from '../pages/shared/CandidateRsvpPage.jsx';
import StyleguidePage from '../pages/shared/StyleguidePage.jsx';
import ProfilePage from '../pages/shared/ProfilePage.jsx';
import RecruitmentDetailPage from '../pages/shared/RecruitmentDetailPage.jsx';
import { NotFoundPage } from '../pages/shared/ErrorPages.jsx';

import ResponsableDashboardPage from '../pages/responsable/ResponsableDashboardPage.jsx';
import ResponsableRequestsPage from '../pages/responsable/ResponsableRequestsPage.jsx';
import ResponsableAssistantPage from '../pages/responsable/ResponsableAssistantPage.jsx';
import ResponsableGridsPage from '../pages/responsable/ResponsableGridsPage.jsx';
import ResponsableShortlistsPage from '../pages/responsable/ResponsableShortlistsPage.jsx';
import ResponsableDecisionsPage from '../pages/responsable/ResponsableDecisionsPage.jsx';

import DrhDashboardPage from '../pages/drh/DrhDashboardPage.jsx';
import DrhRequestsPage from '../pages/drh/DrhRequestsPage.jsx';
import DrhOffersPage from '../pages/drh/DrhOffersPage.jsx';
import DrhDecisionsPage from '../pages/drh/DrhDecisionsPage.jsx';
import DrhHistoryPage from '../pages/drh/DrhHistoryPage.jsx';
import DrhUsersPage from '../pages/drh/DrhUsersPage.jsx';

import RecruteurDashboardPage from '../pages/recruteur/RecruteurDashboardPage.jsx';
import RecruteurOffersPage from '../pages/recruteur/RecruteurOffersPage.jsx';
import RecruteurApplicationsPage from '../pages/recruteur/RecruteurApplicationsPage.jsx';
import RecruteurSummariesPage from '../pages/recruteur/RecruteurSummariesPage.jsx';
import RecruteurFollowupPage from '../pages/recruteur/RecruteurFollowupPage.jsx';

import InterneBoardPage from '../pages/evaluateur-interne/InterneBoardPage.jsx';
import InternePlansPage from '../pages/evaluateur-interne/InternePlansPage.jsx';
import InternePlanningPage from '../pages/evaluateur-interne/InternePlanningPage.jsx';
import InterneTrackingPage from '../pages/evaluateur-interne/InterneTrackingPage.jsx';

import OperationnelInterviewsPage from '../pages/evaluateur-operationnel/OperationnelInterviewsPage.jsx';
import OperationnelEvaluationsPage from '../pages/evaluateur-operationnel/OperationnelEvaluationsPage.jsx';
import OperationnelAvailabilityPage from '../pages/evaluateur-operationnel/OperationnelAvailabilityPage.jsx';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <RootRedirect />,
  },
  {
    path: '/login',
    element: <LoginPage />,
  },
  {
    path: '/entretien/confirmer/:token',
    element: <CandidateRsvpPage />,
  },
  {
    path: '/rsvp/:token',
    element: <CandidateRsvpPage />,
  },
  {
    path: '/styleguide',
    element: <StyleguidePage />,
  },
  {
    path: '/impeccable',
    element: <StyleguidePage />,
  },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      {
        path: '/tableau-de-bord',
        element: (
          <RoleRoute
            viewsByRole={{
              [ROLES.RESPONSABLE]: ResponsableDashboardPage,
              [ROLES.DRH]: DrhDashboardPage,
              [ROLES.RECRUTEUR]: RecruteurDashboardPage,
            }}
          />
        ),
      },
      {
        path: '/mes-demandes',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableRequestsPage }} />,
      },
      {
        path: '/assistant',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableAssistantPage }} />,
      },
      {
        path: '/grilles-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableGridsPage }} />,
      },
      {
        path: '/preselections',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableShortlistsPage }} />,
      },
      {
        path: '/decisions-finales',
        element: (
          <RoleRoute
            viewsByRole={{
              [ROLES.RESPONSABLE]: ResponsableDecisionsPage,
              [ROLES.DRH]: DrhDecisionsPage,
            }}
          />
        ),
      },
      {
        path: '/demandes',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhRequestsPage }} />,
      },
      {
        path: '/offres-et-strategies',
        element: (
          <RoleRoute
            viewsByRole={{
              [ROLES.DRH]: DrhOffersPage,
              [ROLES.RECRUTEUR]: RecruteurOffersPage,
            }}
          />
        ),
      },
      {
        path: '/historique',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhHistoryPage }} />,
      },
      {
        path: '/utilisateurs-et-acces',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhUsersPage }} />,
      },
      {
        path: '/candidatures',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurApplicationsPage }} />,
      },
      {
        path: '/syntheses',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurSummariesPage }} />,
      },
      {
        path: '/suivi-candidats',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurFollowupPage }} />,
      },
      {
        path: '/tableau-d-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InterneBoardPage }} />,
      },
      {
        path: '/plans-d-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InternePlansPage }} />,
      },
      {
        path: '/planning',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InternePlanningPage }} />,
      },
      {
        path: '/suivi-evaluations',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InterneTrackingPage }} />,
      },
      {
        path: '/mes-entretiens',
        element: (
          <RoleRoute
            viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelInterviewsPage }}
          />
        ),
      },
      {
        path: '/evaluations',
        element: (
          <RoleRoute
            viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelEvaluationsPage }}
          />
        ),
      },
      {
        path: '/mes-disponibilites',
        element: (
          <RoleRoute
            viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelAvailabilityPage }}
          />
        ),
      },
      {
        path: '/recrutements/:id',
        element: <RecruitmentDetailPage />,
      },
      {
        path: '/profil',
        element: <ProfilePage />,
      },
    ],
  },
  {
    path: '*',
    element: <NotFoundPage />,
  },
]);
