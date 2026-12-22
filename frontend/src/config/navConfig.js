import {
  LayoutDashboard,
  FileText,
  ClipboardList,
  UserCheck,
  CheckCircle2,
  Inbox,
  Megaphone,
  Users,
  FileSpreadsheet,
  Mail,
  ClipboardCheck,
  Calendar,
  ListChecks,
  CalendarClock,
  ClipboardEdit,
  Clock,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { ROLES, ROLE_LABELS } from './workflow.js';

export { ROLES };

/**
 * Configuration des 5 espaces internes.
 * - Responsable (Manager) : écran dédié (/assistant) pour le chatbot IA (`aiMode: 'screen'`).
 * - Autres acteurs (DRH, Recruteur, Évaluateur interne, Évaluateur opérationnel) :
 *   bouton flottant bas-droite ouvrant la fenêtre de discussion (`aiMode: 'popup'`).
 */
export const ROLE_CONFIG = {
  [ROLES.RESPONSABLE]: {
    key: ROLES.RESPONSABLE,
    label: ROLE_LABELS[ROLES.RESPONSABLE],
    description:
      'Exprime le besoin (compétences indispensables, apprenables, souhaitables), donne son avis sur la présélection et valide la décision finale avec la DRH.',
    landingPath: '/tableau-de-bord',
    aiMode: 'screen',
    hasAiPanel: false,
    aiStarterTitle: 'Assistant de demande de recrutement',
    aiStarters: [
      'Aide-moi à rédiger ma demande de recrutement',
      'Quelles compétences sont indispensables dès l’arrivée ?',
      'Où en sont mes demandes ?',
    ],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard, section: 'Principal' },
      { label: 'Mes demandes', path: '/mes-demandes', icon: FileText, section: 'Recrutements' },
      { label: 'Assistant IA', path: '/assistant', icon: Sparkles, section: 'Assistant' },
      { label: 'Présélections', path: '/preselections', icon: UserCheck, section: 'Décisions' },
      { label: 'Décisions finales', path: '/decisions-finales', icon: CheckCircle2, section: 'Décisions' },
    ],
  },
  [ROLES.DRH]: {
    key: ROLES.DRH,
    label: ROLE_LABELS[ROLES.DRH],
    description:
      'Examine les demandes, valide l’offre et la stratégie, arbitre les décisions finales et administre les accès.',
    landingPath: '/tableau-de-bord',
    aiMode: 'popup',
    hasAiPanel: true,
    aiStarterTitle: 'Briefing décisionnel DRH',
    aiStarters: [
      'Prépare mon briefing de décision finale',
      'Compare les avis sur les finalistes',
      'Quels dossiers sont en retard ?',
    ],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard, section: 'Principal' },
      { label: 'Demandes', path: '/demandes', icon: Inbox, section: 'Pilotage RH' },
      { label: 'Offres et stratégies', path: '/offres-et-strategies', icon: Megaphone, section: 'Pilotage RH' },
      { label: 'Décisions finales', path: '/decisions-finales', icon: CheckCircle2, section: 'Pilotage RH' },
      { label: 'Utilisateurs et accès', path: '/utilisateurs-et-acces', icon: Users, section: 'Administration' },
    ],
  },
  [ROLES.RECRUTEUR]: {
    key: ROLES.RECRUTEUR,
    label: ROLE_LABELS[ROLES.RECRUTEUR],
    description:
      'Dès l’approbation DRH : construit la grille à partir des exigences du manager, rédige l’offre, propose la stratégie, examine les CV filtrés, présélectionne et compile la synthèse.',
    landingPath: '/tableau-de-bord',
    aiMode: 'popup',
    hasAiPanel: true,
    aiStarterTitle: 'Assistant de présélection',
    aiStarters: [
      'Trouver les CV correspondant à SQL et Power BI',
      'Pourquoi ce candidat n’est-il pas dans la liste ?',
      'Rédiger un motif de rejet pour les profils sans expérience',
      'Où en sont les candidatures manquant de documents ?',
    ],
    navItems: [
      { label: 'Tableau de bord', path: '/tableau-de-bord', icon: LayoutDashboard, section: 'Principal' },
      { label: "Grilles d'évaluation", path: '/grilles-evaluation', icon: ClipboardList, section: 'Sourcing & Tri' },
      { label: 'Offres et stratégies', path: '/offres-et-strategies', icon: Megaphone, section: 'Sourcing & Tri' },
      { label: 'Candidatures', path: '/candidatures', icon: Users, section: 'Sourcing & Tri' },
      { label: 'Synthèses', path: '/syntheses', icon: FileSpreadsheet, section: 'Suivi' },
      { label: 'Suivi candidats', path: '/suivi-candidats', icon: Mail, section: 'Suivi' },
    ],
  },
  [ROLES.EVALUATEUR_INTERNE]: {
    key: ROLES.EVALUATEUR_INTERNE,
    label: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    description:
      'Désigne les évaluateurs opérationnels par compétence, planifie les entretiens et suit la complétude des fiches.',
    landingPath: '/tableau-d-evaluation',
    aiMode: 'popup',
    hasAiPanel: true,
    aiStarterTitle: 'Assistant de planification',
    aiStarters: [
      'Organiser les entretiens des candidats présélectionnés',
      'Proposer une reprogrammation après un désistement',
      'Quelles fiches d’évaluation sont manquantes ?',
    ],
    navItems: [
      { label: "Tableau d'évaluation", path: '/tableau-d-evaluation', icon: LayoutDashboard, section: 'Principal' },
      { label: "Plans d'évaluation", path: '/plans-d-evaluation', icon: ClipboardCheck, section: 'Évaluation' },
      { label: 'Planning', path: '/planning', icon: Calendar, section: 'Évaluation' },
      { label: 'Suivi des évaluations', path: '/suivi-evaluations', icon: ListChecks, section: 'Évaluation' },
    ],
  },
  [ROLES.EVALUATEUR_OPERATIONNEL]: {
    key: ROLES.EVALUATEUR_OPERATIONNEL,
    label: ROLE_LABELS[ROLES.EVALUATEUR_OPERATIONNEL],
    description:
      'Prépare les entretiens qui lui sont assignés, évalue uniquement les compétences attribuées et déclare ses disponibilités.',
    landingPath: '/mes-entretiens',
    aiMode: 'popup',
    hasAiPanel: true,
    aiStarterTitle: 'Assistant de préparation d’entretien',
    aiStarters: [
      'Préparer mon prochain entretien',
      'Questions suggérées pour mes compétences assignées',
      'Comment déclarer un désistement ?',
    ],
    navItems: [
      { label: 'Mes entretiens', path: '/mes-entretiens', icon: CalendarClock, section: 'Principal' },
      { label: 'Mes évaluations', path: '/evaluations', icon: ClipboardEdit, section: 'Entretiens' },
      { label: 'Mes disponibilités', path: '/mes-disponibilites', icon: Clock, section: 'Entretiens' },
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
  return 'Recrulia';
}

export { ShieldCheck };
