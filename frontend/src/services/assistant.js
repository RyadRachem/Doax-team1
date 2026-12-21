const delay = (ms = 650) => new Promise((resolve) => setTimeout(resolve, ms));

export const EVIDENCE_LEVELS = {
  PRO_PROJECT: 'Projet professionnel',
  ACADEMIC_PROJECT: 'Projet académique',
  TRAINING_ONLY: 'Formation seule',
  MENTIONED_ONLY: 'Mentionné seulement',
  NO_EVIDENCE: 'Aucune preuve',
};

function createMessageId(prefix = 'msg') {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * Assistant IA simulé (réponses prédéfinies en français selon le rôle et l'intention).
 * L'assistant n'enregistre jamais de décision finale ni d'approbation de son propre chef.
 */
export async function sendAssistantPrompt({ role, prompt }) {
  await delay(700);
  const text = (prompt || '').trim().toLowerCase();

  if (text.includes('erreur') || text.includes('échec') || text.includes('bug')) {
    throw new Error(
      "Le service d'analyse est momentanément indisponible. Veuillez réessayer.",
    );
  }

  // Garde-fou métier : jamais de décision finale ni d'approbation automatique
  if (
    text.includes('décision finale') ||
    text.includes('approuver') ||
    text.includes('valider définitivement') ||
    text.includes('retenir')
  ) {
    return [
      {
        id: createMessageId('ast'),
        type: 'assistant',
        text: "Je ne peux ni approuver une étape ni enregistrer de décision finale. Seuls les acteurs habilités (Responsable et DRH pour l'accord conjoint, puis la DRH pour l'enregistrement) peuvent valider ces actions dans l'espace dédié.",
      },
    ];
  }

  // Cartes de candidats (Recruteur)
  if (
    text.includes('cv') ||
    text.includes('trouver') ||
    text.includes('correspond') ||
    text.includes('analyste') ||
    text.includes('clientèle')
  ) {
    return [
      {
        id: createMessageId('ast'),
        type: 'assistant',
        text: 'Voici deux candidatures les plus pertinentes identifiées pour le poste « Analyste de données » avec le niveau de preuve par critère :',
      },
      {
        id: createMessageId('cand'),
        type: 'candidate-card',
        candidate: {
          id: 'cand-104',
          name: 'Lina Cherifi',
          role: 'Analyste de données',
          matchScore: 91,
          matchLabel: 'Forte adéquation · 91 %',
          criteria: [
            { label: 'SQL & modélisation', evidence: EVIDENCE_LEVELS.PRO_PROJECT },
            { label: 'Tableaux de bord Power BI', evidence: EVIDENCE_LEVELS.PRO_PROJECT },
            { label: 'Python (pandas)', evidence: EVIDENCE_LEVELS.ACADEMIC_PROJECT },
            { label: 'Statistiques appliquées', evidence: EVIDENCE_LEVELS.TRAINING_ONLY },
          ],
          excerpt:
            '« Conception de 4 tableaux de bord Power BI sur des flux de ventes mensuels (120 000 lignes) et requêtes SQL d’audit qualité chez Mobilis Services. »',
        },
      },
      {
        id: createMessageId('cand'),
        type: 'candidate-card',
        candidate: {
          id: 'cand-219',
          name: 'Riad Benkhelifa',
          role: 'Analyste de données',
          matchScore: 76,
          matchLabel: 'Adéquation partielle · 76 %',
          criteria: [
            { label: 'SQL & modélisation', evidence: EVIDENCE_LEVELS.ACADEMIC_PROJECT },
            { label: 'Tableaux de bord Power BI', evidence: EVIDENCE_LEVELS.MENTIONED_ONLY },
            { label: 'Gestion de la relation client', evidence: EVIDENCE_LEVELS.NO_EVIDENCE },
          ],
          excerpt:
            '« Projet de fin d’études sur la segmentation clientèle avec PostgreSQL ; outil Power BI cité dans la rubrique compétences techniques. »',
        },
      },
    ];
  }

  // Rejet / Pourquoi pas X -> carte de confirmation d'écriture
  if (
    text.includes('rejet') ||
    text.includes('motifs') ||
    text.includes('écarter') ||
    text.includes('pourquoi pas')
  ) {
    if (text.includes('pourquoi pas')) {
      return [
        {
          id: createMessageId('ast'),
          type: 'assistant',
          text: "Le profil cité ne présente pas de preuve d'expérience sur le critère « Indispensable à l'arrivée » (SQL avancé sur base de production) : la compétence apparaît uniquement en « Mentionné seulement » sans projet associé.",
        },
      ];
    }

    return [
      {
        id: createMessageId('ast'),
        type: 'assistant',
        text: "J'ai préparé une proposition d'écartement avec un motif rédigé. Vérifiez et ajustez le motif avant de confirmer.",
      },
      {
        id: createMessageId('conf'),
        type: 'confirmation-card',
        action: {
          title: 'Écarter la candidature de Riad Benkhelifa',
          changeSummary: 'Passage du statut « En cours » à « Écartée »',
          affectedItems: ['Riad Benkhelifa — Analyste de données (#219)'],
          effects:
            'Le motif sera enregistré dans le journal de présélection et aucun e-mail ne sera envoyé automatiquement sans validation.',
          reasonLabel: 'Motif de rejet (modifiable)',
          defaultReason:
            'Expérience pratique insuffisante sur les outils de BI et absence de mise en production démontrée sur SQL.',
          expiresInSeconds: 120,
        },
      },
    ];
  }

  // Évaluateur interne : reprogrammation / organisation entretiens
  if (
    role === 'evaluateur_interne' ||
    text.includes('reprogramm') ||
    text.includes('organiser') ||
    text.includes('entretien')
  ) {
    if (text.includes('reprogramm') || text.includes('organiser')) {
      return [
        {
          id: createMessageId('ast'),
          type: 'assistant',
          text: 'Voici une proposition de créneau sans conflit pour le candidat concerné :',
        },
        {
          id: createMessageId('conf'),
          type: 'confirmation-card',
          action: {
            title: 'Reprogrammer l’entretien de Karim Boudiaf',
            changeSummary: 'Déplacement du jeudi 10 h 00 vers vendredi 14 h 30',
            affectedItems: [
              'Candidat : Karim Boudiaf (Chargé de clientèle Oran)',
              'Évaluateurs : Amel Khelifi, Mehdi Toumi',
            ],
            effects:
              'Met à jour le planning interne et prépare la notification de changement de créneau.',
            reasonLabel: 'Justification de reprogrammation (modifiable)',
            defaultReason:
              'Conflit détecté sur le créneau initial de Mehdi Toumi ; report sur le premier créneau commun disponible.',
            expiresInSeconds: 90,
          },
        },
      ];
    }
  }

  // Évaluateur opérationnel : préparation entretien / questions
  if (role === 'evaluateur_operationnel' || text.includes('préparer') || text.includes('question')) {
    return [
      {
        id: createMessageId('ast'),
        type: 'assistant',
        text: [
          'Pour votre prochain entretien (Chargé de clientèle — Oran), concentrez-vous sur les 3 compétences attribuées :',
          '1. Gestion des objections clients : demandez un exemple concret de client mécontent retenu.',
          '2. Maîtrise des indicateurs CRM : faites décrire le suivi quotidien des relances.',
          '3. Rigueur administrative : vérifiez la gestion des dossiers incomplets sous délai court.',
        ].join('\n'),
      },
    ];
  }

  return [
    {
      id: createMessageId('ast'),
      type: 'assistant',
      text: "Bien reçu. Vous pouvez me demander d'analyser des candidatures, de préparer un entretien, de suggérer des créneaux ou de rédiger un motif avant confirmation.",
    },
  ];
}
