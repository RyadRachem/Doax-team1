import {
  LayoutDashboard,
  FileText,
  ClipboardList,
  UserCheck,
  CheckCircle2,
  Inbox,
  Megaphone,
  History,
  Users,
  FileSpreadsheet,
  Mail,
  ClipboardCheck,
  Calendar,
  ListChecks,
  CalendarClock,
  ClipboardEdit,
  Clock,
} from 'lucide-react';

export const ROLES = {
  RESPONSABLE: 'responsable',
  DRH: 'drh',
  RECRUTEUR: 'recruteur',
  EVALUATEUR_INTERNE: 'evaluateur_interne',
  EVALUATEUR_OPERATIONNEL: 'evaluateur_operationnel',
};

export const ROLE_CONFIG = {
  [ROLES.RESPONSABLE]: {
    key: ROLES.RESPONSABLE,
    label: 'Responsable',
    landingPath: '/tableau-de-bord',
    hasAiPanel: false,
    aiStarters: [],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard },
      { label: 'Mes demandes', path: '/mes-demandes', icon: FileText },
      { label: "Grilles d'évaluation", path: '/grilles-evaluation', icon: ClipboardList },
      { label: 'Présélections', path: '/preselections', icon: UserCheck },
      { label: 'Décisions finales', path: '/decisions-finales', icon: CheckCircle2 },
    ],
  },
  [ROLES.DRH]: {
    key: ROLES.DRH,
    label: 'DRH',
    landingPath: '/tableau-de-bord',
    hasAiPanel: false,
    aiStarters: [],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard },
      { label: 'Demandes', path: '/demandes', icon: Inbox },
      { label: 'Offres et stratégies', path: '/offres-et-strategies', icon: Megaphone },
      { label: 'Décisions finales', path: '/decisions-finales', icon: CheckCircle2 },
      { label: 'Historique', path: '/historique', icon: History },
      { label: 'Utilisateurs et accès', path: '/utilisateurs-et-acces', icon: Users },
    ],
  },
  [ROLES.RECRUTEUR]: {
    key: ROLES.RECRUTEUR,
    label: 'Recruteur',
    landingPath: '/tableau-de-bord',
    hasAiPanel: true,
    aiStarters: [
      'Trouver des CV correspondants',
      'Pourquoi pas X ?',
      'Rédiger les motifs de rejet',
    ],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard },
      { label: 'Offres et stratégies', path: '/offres-et-strategies', icon: Megaphone },
      { label: 'Candidatures', path: '/candidatures', icon: Users },
      { label: 'Synthèses', path: '/syntheses', icon: FileSpreadsheet },
      { label: 'Suivi candidats', path: '/suivi-candidats', icon: Mail },
    ],
  },
  [ROLES.EVALUATEUR_INTERNE]: {
    key: ROLES.EVALUATEUR_INTERNE,
    label: 'Évaluateur interne',
    landingPath: '/tableau-d-evaluation',
    hasAiPanel: true,
    aiStarters: [
      'Reprogrammer les entretiens',
      'Organiser les entretiens des présélectionnés',
    ],
    navItems: [
      { label: "Tableau d'évaluation", path: '/tableau-d-evaluation', icon: LayoutDashboard },
      { label: "Plans d'évaluation", path: '/plans-d-evaluation', icon: ClipboardCheck },
      { label: 'Planning', path: '/planning', icon: Calendar },
      { label: 'Suivi des évaluations', path: '/suivi-evaluations', icon: ListChecks },
    ],
  },
  [ROLES.EVALUATEUR_OPERATIONNEL]: {
    key: ROLES.EVALUATEUR_OPERATIONNEL,
    label: 'Évaluateur opérationnel',
    landingPath: '/mes-entretiens',
    hasAiPanel: true,
    aiStarters: [
      'Préparer mon entretien',
      'Questions suggérées',
    ],
    navItems: [
      { label: 'Mes entretiens', path: '/mes-entretiens', icon: CalendarClock },
      { label: 'Évaluations', path: '/evaluations', icon: ClipboardEdit },
      { label: 'Mes disponibilités', path: '/mes-disponibilites', icon: Clock },
    ],
  },
};

export function getRoleMeta(role) {
  return ROLE_CONFIG[role] ?? null;
}

export function getNavItemsForRole(role) {
  return ROLE_CONFIG[role]?.navItems ?? [];
}

export function getLandingPathForRole(role) {
  return ROLE_CONFIG[role]?.landingPath ?? '/login';
}

export function getPageTitleForPath(role, pathname) {
  const items = getNavItemsForRole(role);
  const match = items.find((item) => item.path === pathname);
  if (match) return match.label;
  if (pathname.startsWith('/recrutements/')) return 'Détail du recrutement';
  if (pathname === '/profil') return 'Mon profil';
  return 'Recrutia';
}
