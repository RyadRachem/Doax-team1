import { useParams } from 'react-router-dom';
import { RolePlaceholderPage } from './RolePlaceholderPage.jsx';

export default function RecruitmentDetailPage() {
  const { id } = useParams();

  return (
    <RolePlaceholderPage
      title="Suivi complet du recrutement"
      description="Cette vue partagée regroupera le suivi en 9 étapes, la chronologie des actions, les documents et les actions propres au rôle actif (Phase 8)."
      recruitmentId={id}
    />
  );
}
