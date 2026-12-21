/**
 * Comptes internes Doxa.
 * Cinq rôles métier uniquement — aucun compte candidat (les candidats sont des dossiers).
 */
export const MOCK_USERS = [
  {
    id: 'usr-nassim',
    email: 'nassim@doxa.dz',
    name: 'Nassim Benali',
    firstName: 'Nassim',
    initials: 'NB',
    role: 'responsable',
    jobTitle: 'Responsable commercial',
    department: 'Direction Commerciale',
    isDemo: true,
  },
  {
    id: 'usr-samira',
    email: 'samira@doxa.dz',
    name: 'Samira Haddad',
    firstName: 'Samira',
    initials: 'SH',
    role: 'drh',
    jobTitle: 'Directrice des ressources humaines',
    department: 'Direction des Ressources Humaines',
    isDemo: true,
  },
  {
    id: 'usr-ines',
    email: 'ines@doxa.dz',
    name: 'Inès Mansouri',
    firstName: 'Inès',
    initials: 'IM',
    role: 'recruteur',
    jobTitle: 'Chargée de recrutement',
    department: 'Direction des Ressources Humaines',
    isDemo: true,
  },
  {
    id: 'usr-amel',
    email: 'amel@doxa.dz',
    name: 'Amel Khelifi',
    firstName: 'Amel',
    initials: 'AK',
    role: 'evaluateur_interne',
    jobTitle: 'Évaluatrice interne — coordinatrice des évaluations',
    department: 'Talents & Évaluation',
    isDemo: true,
  },
  {
    id: 'usr-mehdi',
    email: 'mehdi@doxa.dz',
    name: 'Mehdi Toumi',
    firstName: 'Mehdi',
    initials: 'MT',
    role: 'evaluateur_operationnel',
    jobTitle: 'Évaluateur opérationnel — Relation client',
    department: 'Opérations & Métier',
    isDemo: true,
  },
  {
    id: 'usr-yacine',
    email: 'yacine@doxa.dz',
    name: 'Yacine Belkacem',
    firstName: 'Yacine',
    initials: 'YB',
    role: 'evaluateur_operationnel',
    jobTitle: 'Évaluateur opérationnel — Data & Finance',
    department: 'Opérations & Métier',
  },
  {
    id: 'usr-lotfi',
    email: 'lotfi@doxa.dz',
    name: 'Lotfi Rahmani',
    firstName: 'Lotfi',
    initials: 'LR',
    role: 'evaluateur_operationnel',
    jobTitle: 'Évaluateur opérationnel — Efficacité commerciale',
    department: 'Opérations & Métier',
  },
];

export function getDemoUsers() {
  return MOCK_USERS.filter((u) => u.isDemo);
}

export function getUserByName(name) {
  return MOCK_USERS.find((u) => u.name === name) ?? null;
}
