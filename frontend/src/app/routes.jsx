import { createBrowserRouter } from 'react-router-dom';
import { ROLES } from '../config/navConfig.js';
import { AppShell } from '../layout/AppShell.jsx';
import { RequireAuth, RoleRoute, RootRedirect } from './guards.jsx';
import LoginPage from '../pages/shared/LoginPage.jsx';
import StyleguidePage from '../pages/shared/StyleguidePage.jsx';
import ProfilePage from '../pages/shared/ProfilePage.jsx';
import RecruitmentDetailPage from '../pages/shared/RecruitmentDetailPage.jsx';
import { NotFoundPage } from '../pages/shared/ErrorPages.jsx';
import { RolePlaceholderPage } from '../pages/shared/RolePlaceholderPage.jsx';

function makePlaceholder(title, description) {
  return function PlaceholderRoute() {
    return <RolePlaceholderPage title={title} description={description} />;
  };
}

const ResponsableDashboard = makePlaceholder(
  'Tableau de bord Responsable',
  'Suivi de vos demandes de recrutement sur les 9 étapes et identification de l’acteur ayant la main (Phase 5).',
);
const ResponsableRequests = makePlaceholder(
  'Mes demandes',
  'Liste de vos demandes, création avec compétences qualifiées et resoumission après retour pour précisions (Phase 5).',
);
const ResponsableGrids = makePlaceholder(
  "Grilles d'évaluation",
  'Définition des critères pondérés, barèmes et gestion des versions verrouillées dès le début des entretiens (Phase 5).',
);
const ResponsableShortlists = makePlaceholder(
  'Présélections',
  'Consultation des profils présélectionnés par le recruteur, CV et avis du responsable (Phase 5).',
);
const ResponsableDecisions = makePlaceholder(
  'Décisions finales',
  'Comparatif final des candidats et validation conjointe avec la DRH (Phase 5).',
);

const DrhDashboard = makePlaceholder(
  'Tableau de bord DRH',
  'Files de validation prioritaires : demandes à examiner, stratégies à approuver, décisions finales et indicateurs d’ancienneté (Phase 8).',
);
const DrhRequests = makePlaceholder(
  'Demandes de recrutement',
  'Revue complète des besoins et compétences, approbation, retour pour précisions ou refus motivé (Phase 8).',
);
const DrhOffers = makePlaceholder(
  'Offres et stratégies',
  'Validation ou renvoi des projets d’annonces et des stratégies de sourcing proposées par les recruteurs (Phase 8).',
);
const DrhDecisions = makePlaceholder(
  'Décisions finales',
  'Espace de décision DRH : synthèse, avis du responsable, matrice comparative et enregistrement officiel (Phase 8).',
);
const DrhHistory = makePlaceholder(
  'Historique complet',
  'Journal chronologique des versions, auteurs et dates avec export PDF (Phase 8).',
);
const DrhUsers = makePlaceholder(
  'Utilisateurs et accès',
  'Gestion des comptes internes, délégations temporaires avec date de fin et journal d’audit (Phase 8).',
);

const RecruteurDashboard = makePlaceholder(
  'Tableau de bord Recruteur',
  'Vue kanban par étape du processus et liste de tâches prioritaires (Phase 6).',
);
const RecruteurOffers = makePlaceholder(
  'Offres et stratégies',
  'Rédaction des annonces versionnées et définition des canaux de recherche soumis à la DRH (Phase 6).',
);
const RecruteurApplications = makePlaceholder(
  'Candidatures',
  'Traitement de plus de 300 candidatures avec recherche, filtres, visionneuse de CV et motifs obligatoires (Phase 6).',
);
const RecruteurSummaries = makePlaceholder(
  'Synthèses',
  'Tableau comparatif des candidats par critère, notes consolidées et transmission à la DRH (Phase 6).',
);
const RecruteurFollowup = makePlaceholder(
  'Suivi candidats',
  'Historique des e-mails envoyés aux candidats, modèles et prévisualisation avant envoi groupé (Phase 6).',
);

const InterneBoard = makePlaceholder(
  "Tableau d'évaluation",
  'Vue d’avancement des évaluations par dossier de recrutement (Phase 7).',
);
const InternePlans = makePlaceholder(
  "Plans d'évaluation",
  'Compétences à évaluer, type d’entretien par candidat et affectation des évaluateurs par compétence (Phase 7).',
);
const InternePlanning = makePlaceholder(
  'Planning des entretiens',
  'Calendrier, détection de conflits, vue avant/après reprogrammation et suivi des réponses candidats (Phase 7).',
);
const InterneTracking = makePlaceholder(
  'Suivi des évaluations',
  'Détection des fiches manquantes et relance des évaluateurs (Phase 7).',
);

const OperationnelInterviews = makePlaceholder(
  'Mes entretiens',
  'Entretiens à venir avec horaires, modalités et compétences exactes à évaluer (Phase 4).',
);
const OperationnelEvaluations = makePlaceholder(
  'Évaluations',
  'Fiches générées depuis la grille : notes par critère, observations obligatoires, sauvegarde auto et verrouillage après soumission (Phase 4).',
);
const OperationnelAvailability = makePlaceholder(
  'Mes disponibilités',
  'Déclaration des créneaux indisponibles et désistement motivé signalant les entretiens à reprogrammer (Phase 4).',
);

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
    path: '/styleguide',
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
              [ROLES.RESPONSABLE]: ResponsableDashboard,
              [ROLES.DRH]: DrhDashboard,
              [ROLES.RECRUTEUR]: RecruteurDashboard,
            }}
          />
        ),
      },
      {
        path: '/mes-demandes',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableRequests }} />,
      },
      {
        path: '/grilles-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableGrids }} />,
      },
      {
        path: '/preselections',
        element: <RoleRoute viewsByRole={{ [ROLES.RESPONSABLE]: ResponsableShortlists }} />,
      },
      {
        path: '/decisions-finales',
        element: (
          <RoleRoute
            viewsByRole={{
              [ROLES.RESPONSABLE]: ResponsableDecisions,
              [ROLES.DRH]: DrhDecisions,
            }}
          />
        ),
      },
      {
        path: '/demandes',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhRequests }} />,
      },
      {
        path: '/offres-et-strategies',
        element: (
          <RoleRoute
            viewsByRole={{
              [ROLES.DRH]: DrhOffers,
              [ROLES.RECRUTEUR]: RecruteurOffers,
            }}
          />
        ),
      },
      {
        path: '/historique',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhHistory }} />,
      },
      {
        path: '/utilisateurs-et-acces',
        element: <RoleRoute viewsByRole={{ [ROLES.DRH]: DrhUsers }} />,
      },
      {
        path: '/candidatures',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurApplications }} />,
      },
      {
        path: '/syntheses',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurSummaries }} />,
      },
      {
        path: '/suivi-candidats',
        element: <RoleRoute viewsByRole={{ [ROLES.RECRUTEUR]: RecruteurFollowup }} />,
      },
      {
        path: '/tableau-d-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InterneBoard }} />,
      },
      {
        path: '/plans-d-evaluation',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InternePlans }} />,
      },
      {
        path: '/planning',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InternePlanning }} />,
      },
      {
        path: '/suivi-evaluations',
        element: <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_INTERNE]: InterneTracking }} />,
      },
      {
        path: '/mes-entretiens',
        element: (
          <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelInterviews }} />
        ),
      },
      {
        path: '/evaluations',
        element: (
          <RoleRoute viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelEvaluations }} />
        ),
      },
      {
        path: '/mes-disponibilites',
        element: (
          <RoleRoute
            viewsByRole={{ [ROLES.EVALUATEUR_OPERATIONNEL]: OperationnelAvailability }}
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
