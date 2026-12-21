import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Plus } from 'lucide-react';
import { CirclesMark } from '../../components/CirclesMark.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { Avatar } from '../../components/Avatar.jsx';
import { Card } from '../../components/Card.jsx';
import { FormField } from '../../components/FormField.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { Skeleton } from '../../components/Skeleton.jsx';
import { useToast } from '../../components/useToast.js';
import './StyleguidePage.css';

export default function StyleguidePage() {
  const { showToast } = useToast();
  const [sampleValue, setSampleValue] = useState('');

  return (
    <div className="rc-styleguide">
      <header className="rc-styleguide__header rc-on-navy" data-surface="navy">
        <div className="rc-styleguide__brand">
          <CirclesMark size={28} decorative={false} label="Recrutia" />
          <span className="rc-styleguide__wordmark">Recrutia — Guide de style</span>
        </div>
        <Link to="/" className="rc-styleguide__back">
          <ArrowLeft size={16} aria-hidden="true" />
          <span>Retour à l’application</span>
        </Link>
      </header>

      <main className="rc-styleguide__main">
        <Card>
          <h1 className="rc-h1">Composants partagés & identité Doxa</h1>
          <p className="rc-styleguide__muted">
            Rayon unique 12 px, surfaces plates avec bordure 1 px, orange réservé à l’action principale et à la navigation active.
          </p>
        </Card>

        <Card>
          <h2 className="rc-h2">Motif CirclesMark</h2>
          <div className="rc-styleguide__row">
            <div className="rc-styleguide__item">
              <CirclesMark size={28} />
              <span className="rc-small">28 px (logo)</span>
            </div>
            <div className="rc-styleguide__item">
              <CirclesMark size={40} />
              <span className="rc-small">40 px (état vide)</span>
            </div>
            <div className="rc-styleguide__item">
              <CirclesMark size={96} />
              <span className="rc-small">96 px (panneau IA)</span>
            </div>
          </div>
        </Card>

        <Card>
          <h2 className="rc-h2">Boutons</h2>
          <div className="rc-styleguide__row">
            <Button variant="primary" icon={Plus}>
              Action principale
            </Button>
            <Button variant="secondary">Action secondaire</Button>
            <Button variant="navy">Bouton marine</Button>
            <Button variant="ghost">Action discrète</Button>
            <Button variant="danger">Action critique</Button>
            <Button variant="primary" loading>
              Chargement…
            </Button>
          </div>
        </Card>

        <Card>
          <h2 className="rc-h2">Badges de statut (icône + texte)</h2>
          <div className="rc-styleguide__row">
            <StatusBadge status="progress" label="En cours" />
            <StatusBadge status="waiting" label="En attente d'un acteur" />
            <StatusBadge status="returned" label="Retournée pour précisions" />
            <StatusBadge status="rejected" label="Refusée" />
            <StatusBadge status="accepted" label="Validée" />
            <StatusBadge status="closed" label="Clôturée" />
          </div>
        </Card>

        <Card>
          <h2 className="rc-h2">Avatars & notifications Toast</h2>
          <div className="rc-styleguide__row">
            <Avatar initials="NB" tone="cream" size="sm" name="Nassim Benali" />
            <Avatar initials="SH" tone="cream" size="md" name="Samira Haddad" />
            <Avatar initials="IM" tone="lavender" size="lg" name="Inès Mansouri" />
            <Button
              variant="secondary"
              onClick={() =>
                showToast({
                  tone: 'success',
                  message: 'Modification enregistrée dans le journal.',
                })
              }
            >
              Déclencher un toast
            </Button>
          </div>
        </Card>

        <Card>
          <h2 className="rc-h2">Champs de formulaire</h2>
          <div className="rc-styleguide__grid">
            <FormField
              id="sg-normal"
              label="Intitulé du poste"
              placeholder="Ex. Chargé de clientèle"
              value={sampleValue}
              onChange={(e) => setSampleValue(e.target.value)}
              hint="Champ standard de 48 px de hauteur."
            />
            <FormField
              id="sg-error"
              label="Motif obligatoire"
              defaultValue=""
              placeholder="Saisissez un motif"
              error="Un motif explicite est requis pour poursuivre."
              required
            />
          </div>
        </Card>

        <div className="rc-styleguide__grid">
          <EmptyState
            title="Aucun dossier à afficher"
            description="Aucun recrutement ne correspond aux filtres sélectionnés pour le moment."
            actionLabel="Réinitialiser les filtres"
            onAction={() =>
              showToast({ tone: 'info', message: 'Filtres réinitialisés.' })
            }
          />

          <Card>
            <h2 className="rc-h2">Chargement (Skeleton)</h2>
            <div className="rc-styleguide__skeletons">
              <Skeleton width="60%" height={24} />
              <Skeleton width="100%" height={16} />
              <Skeleton width="85%" height={16} />
              <Skeleton width="40%" height={40} />
            </div>
          </Card>
        </div>
      </main>
    </div>
  );
}
