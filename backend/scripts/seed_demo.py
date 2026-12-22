"""Demo data for every role and every workflow state, on the LOCAL development database only.

Creates (all fictional, see DEMO_SCENARIOS.md): 3 managers, 2 HR, 3 recruiters, 2 internal evaluators and
8 assessors (the existing demo accounts are reused and never modified), 31 recruitment requests covering
stages 1 to 9, job postings and search strategies in every review state, 104 candidates and 112
applications with real PDF CVs in French and English, shortlists and manager opinions, 41 interviews dated
relative to today (Africa/Algiers), evaluations, syntheses, final decisions, comments, history and in-app
notifications.

Rules followed:
- final states are the ones the backend's own transitions produce (app/services/workflow/engine.py), with
  the status history, audit rows and notifications those transitions write;
- one transaction: everything is created or nothing is;
- no e-mail: no e-mail function is called and EMAIL_BACKEND is forced to "memory"; no AI run, AI log or
  AI confirmation is invented (CV profiles and the search index come from the agent pipeline afterwards);
- nothing is deleted or overwritten; refuses to run in prod or on a non-local database;
- idempotent: when the demo data exists, only restores CV files missing from the storage (same bytes).

Usage:  docker compose exec api python scripts/seed_demo.py
Then:   agentic/scripts/index_demo_cvs.py (extracts, indexes and imports every CV, see DEMO_SCENARIOS.md).
"""

import hashlib
import os
import secrets
import sys
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

os.environ["EMAIL_BACKEND"] = "memory"  # nothing can be sent while seeding

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import new_session  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.text import normalize_name  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    Assignment,
    AuditLog,
    Availability,
    Base,
    Candidate,
    CandidateDocument,
    ComplementaryEvaluation,
    Evaluation,
    EvaluationGrid,
    EvaluationScore,
    EvaluationSynthesis,
    FinalDecision,
    GridCriterion,
    Interview,
    InterviewAssignment,
    InterviewReminder,
    JobPosting,
    JobPostingVersion,
    ManagerOpinion,
    Notification,
    RecruitmentRequest,
    RequestComment,
    RequestPosition,
    RequestSkill,
    RequestVersion,
    RescheduleRequest,
    Role,
    SearchStrategy,
    Skill,
    StatusHistory,
    Unavailability,
    User,
    UserSkill,
)
from app.services import storage  # noqa: E402
from app.services.scheduling import WORKING_DAYS, business_tz, overlaps  # noqa: E402
from app.services.workflow.postings import posting_snapshot  # noqa: E402
from app.services.workflow.requests import request_snapshot  # noqa: E402
from scripts.demo_cvs import cv_pdf, make_candidates  # noqa: E402
from scripts.demo_files import has_file  # noqa: E402

MARKER = "req_seed_01"
TZ = business_tz()
NOW = datetime.now(TZ).replace(second=0, microsecond=0)
TODAY = NOW.date()


# ----------------------------------------------------------------------------- time


def working(d: date) -> bool:
    return d.weekday() in WORKING_DAYS


def wd(n: int) -> date:
    """n working days from today (negative: in the past)."""
    d, step, left = TODAY, (1 if n > 0 else -1), abs(n)
    while left:
        d += timedelta(days=step)
        if working(d):
            left -= 1
    return d


def at(d: date, hm: str) -> datetime:
    h, m = (int(x) for x in hm.split(":"))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=TZ)


def ago(n: int, hm: str = "10:00") -> datetime:
    """A moment n working days ago, never later than now."""
    return min(at(wd(-n), hm), NOW - timedelta(minutes=5))


def next_week() -> list[date]:
    start = TODAY + timedelta(days=(6 - TODAY.weekday()) % 7 or 7)  # next Sunday
    return [d for d in (start + timedelta(days=i) for i in range(7)) if working(d)][:5]


WEEK = next_week()

# ----------------------------------------------------------------------------- people

PEOPLE = {
    # key: (email, name used only if the account does not exist yet, role)
    "hr1": (None, "First HR", Role.HR),  # FIRST_HR_EMAIL
    "hr2": ("nadia.kaci@demo.doxa.test", "Nadia Kaci", Role.HR),
    "mgr_data": ("manager@doxa.local", "Demo Manager", Role.MANAGER),
    "mgr_dsi": ("samir.boudiaf@demo.doxa.test", "Samir Boudiaf", Role.MANAGER),
    "mgr_com": ("leila.hamidi@demo.doxa.test", "Leila Hamidi", Role.MANAGER),
    "rec1": ("recruiter@doxa.local", "Demo Recruiter", Role.RECRUITER),
    "rec2": ("amina.belaid@demo.doxa.test", "Amina Belaid", Role.RECRUITER),
    "rec3": ("yacine.mebarki@demo.doxa.test", "Yacine Mebarki", Role.RECRUITER),
    "ev1": ("evaluator@doxa.local", "Demo Internal Evaluator", Role.INTERNAL_EVALUATOR),
    "ev2": ("fatimazohra.bensalem@demo.doxa.test", "Fatima Zohra Bensalem", Role.INTERNAL_EVALUATOR),
    "as1": ("assessor@doxa.local", "Demo Assessor", Role.ASSESSOR),
    "brahim": ("assessor2@doxa.local", "Brahim Saïdi", Role.ASSESSOR),
    "chafia": ("assessor3@doxa.local", "Chafia Mansouri", Role.ASSESSOR),
    "djamel": ("assessor4@doxa.local", "Djamel Haddad", Role.ASSESSOR),
    "mehdi": ("mehdi.zerrouki@demo.doxa.test", "Mehdi Zerrouki", Role.ASSESSOR),
    "hichem": ("hichem.bouzid@demo.doxa.test", "Hichem Bouzid", Role.ASSESSOR),
    "souad": ("souad.laribi@demo.doxa.test", "Souad Laribi", Role.ASSESSOR),
    "walid": ("walid.cherfaoui@demo.doxa.test", "Walid Cherfaoui", Role.ASSESSOR),
}
# Skills added to the assessors (an existing skill keeps its level).
ASSESSOR_SKILLS = {
    "as1": {"Architecture logicielle": 5, "Java": 4, "Spring Boot": 4},
    "brahim": {"PostgreSQL": 4, "SQL": 4, "Linux": 4},
    "chafia": {"PostgreSQL": 4, "SQL": 5, "Excel": 4, "Power BI": 3},
    "djamel": {"Power BI": 5, "Communication": 4, "Négociation commerciale": 4, "Relation client": 5},
    "mehdi": {"Python": 5, "FastAPI": 4, "Docker": 3},
    "hichem": {"Python": 4, "FastAPI": 3, "SQL": 3, "Machine Learning": 4, "Docker": 4, "Kubernetes": 4},
    "souad": {"Python": 3, "Cybersécurité": 5, "Réseaux": 4, "Linux": 4},
    "walid": {"Communication": 5, "Anglais professionnel": 5, "Gestion de projet": 4, "Comptabilité": 4},
}
# Availability rule per assessor; applied only to assessors that have no availability yet.
RULES = {"mehdi": "afternoons", "hichem": "full", "souad": "sun_mon_tue", "walid": "mornings_thursday",
         "as1": "full", "brahim": "mornings_tuesday", "chafia": "full", "djamel": "afternoons"}


def windows(rule: str, d: date) -> list[tuple[str, str]]:
    wk = d.weekday()  # Monday 0 ... Sunday 6
    return {
        "full": [("08:30", "16:30")],
        "afternoons": [("13:00", "16:30")],
        "sun_mon_tue": [("08:30", "16:30")] if wk in (6, 0, 1) else [],
        "mornings_thursday": [("08:30", "16:30")] if wk == 3 else [("08:30", "12:00")],
        "mornings_tuesday": [("08:30", "16:30")] if wk == 1 else [("08:30", "12:00")],
    }[rule]


# ----------------------------------------------------------------------------- requests

DSI, DATA, COM = "Direction des Systèmes d'Information", "Direction Data & IA", "Direction Commerciale"
ADM = "Direction Administration et Finances"
TERMS = ("CDI, temps plein (dimanche–jeudi, 8h30–16h30). Rémunération selon profil et grille interne, "
         "mutuelle, prime de rendement trimestrielle.")


def S(name, cat, level=None, years=None):
    return (name, cat, level, years)


# n, title, manager, department, family (CVs), age (working days since creation), fields
REQUESTS = [
    dict(n=1, title="Data Engineer", mgr="mgr_data", dept=DATA, age=2, reason="Nouveau projet",
         details="Mise en place du lac de données du groupe.", start=None,
         resp="Concevoir et maintenir les pipelines d'ingestion ; industrialiser les flux entre les applications "
              "métier et l'entrepôt de données ; garantir la qualité des données.",
         exp="3 ans minimum en ingénierie des données", positions=[("Alger", 2)],
         skills=[S("Python", "must", "Avancé", 3), S("SQL", "must", "Avancé", 3), S("Docker", "learnable")],
         tools=["Python", "SQL", "Airflow"]),
    dict(n=2, title="Chef de projet digital", mgr="mgr_com", dept=COM, age=4, reason="Création de poste"),
    dict(n=3, title="Data Analyst", mgr="mgr_data", dept=DATA, age=3, reason="Accroissement d'activité",
         details="Le service reporting doit absorber les nouveaux tableaux de bord régionaux de la direction "
                 "commerciale.", start=date(2027, 3, 1),
         resp="Produire les tableaux de bord de suivi commercial ; analyser les ventes par région ; automatiser le "
              "reporting mensuel ; accompagner les équipes métier dans la lecture des indicateurs.",
         exp="2 ans minimum en analyse de données", positions=[("Alger", 2)],
         skills=[S("SQL", "must", "Avancé", 2), S("Python", "must", "Intermédiaire", 1),
                 S("Power BI", "must", "Avancé", 2), S("Excel", "nice")],
         tools=["Power BI", "SQL Server", "Python"]),
    dict(n=4, title="Analyste de données (Data Analyst)", mgr="mgr_data", dept=DATA, age=2, reason="Remplacement",
         details="Remplacement d'une analyste partie en mobilité interne.", start=date(2027, 2, 15),
         resp="Produire les tableaux de bord commerciaux ; analyser les ventes ; automatiser le reporting mensuel.",
         exp="2 ans en analyse de données", positions=[("Alger", 1)],
         skills=[S("SQL", "must", "Avancé", 2), S("Power BI", "must", "Avancé", 2), S("Python", "learnable")],
         tools=["Power BI", "SQL Server"]),
    dict(n=5, title="Cybersecurity Engineer", mgr="mgr_dsi", dept=DSI, age=3, reason="Création de poste",
         details="Renforcement de la sécurité après l'audit annuel (recommandations prioritaires).",
         start=date(2027, 2, 15),
         resp="Superviser les alertes de sécurité (SIEM) ; conduire les tests d'intrusion internes ; durcir les "
              "serveurs Linux ; sensibiliser les équipes.",
         exp="3 ans en sécurité opérationnelle", positions=[("Alger", 1)],
         skills=[S("Cybersécurité", "must", "Avancé", 3), S("Linux", "must", "Avancé", 2),
                 S("Réseaux", "must", "Intermédiaire", 2), S("Python", "learnable"), S("Wireshark", "nice")],
         tools=["SIEM", "Wireshark", "Linux"]),
    dict(n=6, title="Account Manager", mgr="mgr_com", dept=COM, age=6, reason="Accroissement d'activité",
         details="Ouverture de deux agences dans l'Ouest.", start=date(2027, 2, 1),
         resp="Développer un portefeuille de clients entreprises ; négocier les contrats annuels ; suivre la "
              "satisfaction client.",
         exp="3 ans en vente B2B", positions=[("Oran", 3), ("Tlemcen", 1)],
         skills=[S("Négociation commerciale", "must", "Avancé", 3), S("Relation client", "must", "Avancé", 2),
                 S("Excel", "learnable"), S("SAP", "nice")], langs=["Français", "Arabe", "Anglais"]),
    dict(n=7, title="Frontend Developer", mgr="mgr_dsi", dept=DSI, age=10, reason="Nouveau projet",
         details="Refonte du portail client et de l'espace agence.", start=date(2027, 3, 15),
         resp="Développer les interfaces du nouveau portail client en React et TypeScript ; intégrer les maquettes "
              "Figma ; garantir l'accessibilité et les performances ; travailler avec l'équipe backend sur les API.",
         exp="2 ans en développement web", positions=[("Béjaïa", 3)],
         info="Télétravail possible deux jours par semaine.",
         skills=[S("React", "must", "Avancé", 2), S("TypeScript", "must", "Intermédiaire", 1),
                 S("CSS", "must"), S("Figma", "learnable"), S("Next.js", "nice")],
         tools=["React", "TypeScript", "Figma"]),
    dict(n=8, title="Responsable événementiel", mgr="mgr_com", dept=COM, age=15, reason="Création de poste",
         details="Organisation des salons professionnels 2027.", start=date(2027, 1, 15),
         resp="Organiser les salons et événements clients ; gérer les prestataires et le budget événementiel.",
         positions=[("Alger", 1)],
         skills=[S("Gestion de projet", "must", "Avancé", 3), S("Communication", "must")]),
    dict(n=9, title="Assistant(e) administratif(ve)", mgr="mgr_com", dept=COM, age=12, reason="Création de poste",
         details="Appui administratif de l'agence de Blida.", start=date(2027, 1, 10),
         resp="Accueil, gestion du courrier, suivi des dossiers administratifs de l'agence.",
         positions=[("Blida", 1)], skills=[S("Word", "must"), S("Excel", "must")]),
    dict(n=10, title="Technicien support informatique", mgr="mgr_dsi", dept=DSI, age=6, reason="Remplacement",
         details="Départ à la retraite d'un technicien.", start=date(2027, 2, 1),
         resp="Assurer le support de niveau 1 et 2 ; installer les postes de travail ; intervenir sur les sites "
              "distants.", positions=[("Constantine", 2)],
         skills=[S("Support utilisateurs", "must"), S("Linux", "must", "Intermédiaire"), S("Réseaux", "learnable")]),
    dict(n=11, title="Ingénieur QA / Test", mgr="mgr_dsi", dept=DSI, age=3, reason="Nouveau projet",
         details="Industrialisation des tests du portail client.", start=date(2027, 2, 1),
         resp="Écrire et automatiser les tests fonctionnels ; tester les API ; suivre les anomalies.",
         positions=[("Alger", 1)],
         skills=[S("Tests automatisés", "must", "Avancé", 2), S("Postman", "must"), S("Jira", "learnable"),
                 S("Python", "nice")]),
    dict(n=12, title="DevOps Engineer", mgr="mgr_dsi", dept=DSI, age=6, reason="Accroissement d'activité",
         details="Montée en charge de la plateforme d'hébergement interne.", start=date(2027, 2, 15),
         resp="Automatiser les déploiements ; administrer les clusters Kubernetes ; superviser la production.",
         exp="3 ans en exploitation ou DevOps", positions=[("Alger", 2)],
         skills=[S("Docker", "must", "Avancé", 2), S("Kubernetes", "must", "Intermédiaire", 1),
                 S("Linux", "must", "Avancé", 3), S("Git", "learnable"), S("AWS", "nice")]),
    dict(n=13, title="HR Assistant", mgr="mgr_com", dept="Direction Administration et Ressources humaines", age=6,
         reason="Création de poste", details="Gestion administrative du personnel de l'agence de Blida.",
         start=date(2027, 1, 20),
         resp="Tenir les dossiers du personnel ; préparer les éléments de paie ; organiser l'accueil des nouveaux "
              "arrivants.", positions=[("Blida", 1)],
         skills=[S("Administration du personnel", "must"), S("Excel", "must"), S("Word", "learnable"),
                 S("SAP", "nice")]),
    dict(n=14, title="Comptable principal", mgr="mgr_com", dept=ADM, age=6, reason="Remplacement",
         details="Départ du comptable principal de l'agence d'Oran.", start=date(2027, 2, 1),
         resp="Tenir la comptabilité générale ; préparer les déclarations fiscales ; produire les états financiers.",
         exp="5 ans en comptabilité", positions=[("Oran", 1)],
         skills=[S("Comptabilité", "must", "Avancé", 5), S("Excel", "must"), S("SAP", "learnable")]),
    dict(n=15, title="Chargé(e) de clientèle", mgr="mgr_com", dept=COM, age=8, reason="Accroissement d'activité",
         details="Nouvelle agence de Tlemcen.", start=date(2027, 2, 1),
         resp="Accueillir et conseiller les clients ; traiter les réclamations ; développer les ventes de l'agence.",
         positions=[("Tlemcen", 2)],
         skills=[S("Relation client", "must"), S("Communication", "must"), S("Excel", "learnable")]),
    dict(n=16, title="Développeur mobile Flutter", mgr="mgr_dsi", dept=DSI, age=8, reason="Nouveau projet",
         details="Application mobile client.", start=date(2027, 2, 15),
         resp="Développer l'application mobile client en Flutter ; publier sur les magasins d'applications.",
         positions=[("Oran", 1)],
         skills=[S("Flutter", "must", "Avancé", 2), S("Firebase", "must"), S("Git", "learnable")]),
    dict(n=17, title="Data Scientist", mgr="mgr_data", dept=DATA, age=8, reason="Nouveau projet",
         details="Modèles de prévision des ventes.", start=date(2027, 3, 1),
         resp="Construire les modèles de prévision ; mesurer leur performance ; présenter les résultats aux métiers.",
         positions=[("Alger", 1)],
         skills=[S("Python", "must", "Avancé", 2), S("Scikit-learn", "must"), S("SQL", "learnable")]),
    dict(n=18, title="Backend Developer", mgr="mgr_dsi", dept=DSI, age=12, reason="Accroissement d'activité",
         details="Nouvelles API pour les partenaires de l'agence d'Oran.", start=date(2027, 2, 1), family="backend",
         resp="Développer et maintenir les API REST en FastAPI ; modéliser les données sous PostgreSQL ; écrire les "
              "tests ; participer aux revues de code.",
         exp="2 à 4 ans en développement backend", positions=[("Oran", 2)],
         skills=[S("Python", "must", "Avancé", 3), S("FastAPI", "must", "Intermédiaire", 2),
                 S("PostgreSQL", "must", "Intermédiaire", 2), S("Docker", "learnable", "Notions"),
                 S("Redis", "nice"), S("Git", "nice")],
         tools=["Python", "FastAPI", "PostgreSQL", "Docker"]),
    dict(n=19, title="Data Analyst", mgr="mgr_data", dept=DATA, age=12, reason="Accroissement d'activité",
         details="Trois analystes pour les tableaux de bord régionaux.", start=date(2027, 3, 1), family="data",
         resp="Produire les tableaux de bord de suivi commercial ; analyser les ventes par région ; automatiser le "
              "reporting mensuel ; accompagner les équipes métier.",
         exp="2 ans minimum en analyse de données", positions=[("Alger", 3)],
         skills=[S("SQL", "must", "Avancé", 2), S("Python", "must", "Intermédiaire", 1),
                 S("Power BI", "must", "Avancé", 2), S("Pandas", "learnable"), S("Excel", "nice"),
                 S("Tableau", "nice")],
         tools=["Power BI", "SQL Server", "Python"]),
    dict(n=20, title="Machine Learning Engineer", mgr="mgr_data", dept=DATA, age=18, reason="Nouveau projet",
         details="Équipe IA du site de Constantine.", start=date(2027, 2, 15), family="ml",
         resp="Concevoir, entraîner et mettre en production des modèles de machine learning ; suivre leur dérive.",
         exp="3 ans en data science ou machine learning", positions=[("Constantine", 2)],
         skills=[S("Python", "must", "Avancé", 3), S("Scikit-learn", "must", "Avancé", 2),
                 S("Pandas", "must", "Avancé", 2), S("PyTorch", "learnable"), S("Docker", "nice"),
                 S("TensorFlow", "nice")]),
    dict(n=21, title="Ingénieur Backend Python", mgr="mgr_dsi", dept=DSI, age=28, reason="Nouveau projet",
         details="Plateforme de souscription en ligne.", start=date(2027, 1, 17), family="backend",
         resp="Développer les services de souscription en FastAPI ; optimiser les requêtes PostgreSQL ; documenter "
              "les API.", exp="3 ans en développement Python", positions=[("Alger", 2)],
         skills=[S("Python", "must", "Avancé", 3), S("FastAPI", "must", "Avancé", 2),
                 S("PostgreSQL", "must", "Intermédiaire", 2), S("Docker", "learnable"), S("Communication", "nice")],
         grid=[("Python", 35), ("FastAPI", 25), ("PostgreSQL", 25), ("Communication", 15)]),
    dict(n=22, title="Analyste BI (Power BI)", mgr="mgr_data", dept=DATA, age=26, reason="Remplacement",
         details="Remplacement d'un analyste BI.", start=date(2027, 1, 24), family="bi",
         resp="Construire et maintenir les tableaux de bord Power BI ; écrire les requêtes SQL ; former les "
              "utilisateurs.", positions=[("Alger", 1)],
         skills=[S("Power BI", "must", "Avancé", 2), S("SQL", "must", "Avancé", 2), S("Excel", "learnable"),
                 S("Communication", "nice")],
         grid=[("Power BI", 40), ("SQL", 35), ("Communication", 25)]),
    dict(n=23, title="Chef de produit digital", mgr="mgr_com", dept=COM, age=34, reason="Création de poste",
         details="Lancement de l'espace client en ligne.", start=date(2027, 1, 10), family="product",
         resp="Porter la feuille de route de l'espace client ; animer les ateliers avec les métiers ; suivre les "
              "indicateurs d'usage.", positions=[("Alger", 1)],
         skills=[S("Gestion de projet", "must", "Avancé", 3), S("Communication", "must"),
                 S("Anglais professionnel", "learnable"), S("Jira", "nice"), S("Figma", "nice")],
         grid=[("Gestion de projet", 50), ("Communication", 50)],
         grid_v2=([("Gestion de projet", 40), ("Communication", 30), ("Anglais professionnel", 30)],
                  "Ajout du critère « Anglais professionnel » demandé par la direction : les échanges avec le "
                  "partenaire technique se font en anglais.")),
    dict(n=24, title="Ingénieur réseaux", mgr="mgr_dsi", dept=DSI, age=36, reason="Création de poste",
         details="Interconnexion des nouvelles agences de l'Ouest.", start=date(2027, 1, 10), family="network",
         resp="Concevoir et administrer le réseau des agences ; superviser les liaisons ; sécuriser les accès.",
         positions=[("Oran", 1)],
         skills=[S("Réseaux", "must", "Avancé", 3), S("Linux", "must"), S("Python", "learnable"),
                 S("Communication", "nice")],
         grid=[("Réseaux", 50), ("Linux", 30), ("Communication", 20)]),
    dict(n=25, title="Commercial grands comptes", mgr="mgr_com", dept=COM, age=37, reason="Accroissement d'activité",
         details="Portefeuille des grands comptes de l'Algérois.", start=date(2027, 1, 10), family="sales",
         resp="Développer et fidéliser un portefeuille de grands comptes ; répondre aux appels d'offres.",
         positions=[("Alger", 1)],
         skills=[S("Négociation commerciale", "must", "Avancé", 4), S("Relation client", "must"),
                 S("Anglais professionnel", "learnable")],
         grid=[("Négociation commerciale", 45), ("Relation client", 35), ("Anglais professionnel", 20)]),
    dict(n=26, title="Analyste SOC", mgr="mgr_dsi", dept=DSI, age=37, reason="Création de poste",
         details="Création du centre de supervision de la sécurité.", start=date(2027, 1, 10), family="soc",
         resp="Surveiller les alertes de sécurité ; analyser les incidents ; proposer les mesures correctives.",
         positions=[("Alger", 1)],
         skills=[S("Cybersécurité", "must", "Avancé", 2), S("Linux", "must"), S("Python", "learnable")],
         grid=[("Cybersécurité", 50), ("Linux", 30), ("Python", 20)]),
    dict(n=27, title="Contrôleur de gestion", mgr="mgr_com", dept=ADM, age=36, reason="Remplacement",
         details="Remplacement d'une contrôleuse de gestion.", start=date(2027, 1, 10), family="finance",
         resp="Préparer le budget et les prévisions ; analyser les écarts ; produire le reporting mensuel.",
         positions=[("Alger", 1)],
         skills=[S("Comptabilité", "must", "Avancé", 3), S("Excel", "must"), S("SAP", "learnable"),
                 S("Communication", "nice")],
         grid=[("Comptabilité", 50), ("Excel", 30), ("Communication", 20)]),
    dict(n=28, title="Juriste d'affaires", mgr="mgr_com", dept=COM, age=37, reason="Création de poste",
         details="Sécurisation des contrats commerciaux.", start=date(2027, 1, 10), family="legal",
         resp="Rédiger et négocier les contrats commerciaux ; suivre les contentieux ; conseiller les directions.",
         positions=[("Alger", 1)],
         skills=[S("Droit des affaires", "must", "Avancé", 3), S("Rédaction de contrats", "must"),
                 S("Anglais professionnel", "learnable"), S("Communication", "nice")],
         grid=[("Droit des affaires", 40), ("Rédaction de contrats", 30), ("Anglais professionnel", 15),
               ("Communication", 15)]),
    dict(n=29, title="Administrateur systèmes Linux", mgr="mgr_dsi", dept=DSI, age=40, reason="Remplacement",
         details="Remplacement d'un administrateur muté.", start=date(2027, 1, 17), family="sysadmin",
         resp="Administrer les serveurs Linux ; conteneuriser les applications ; automatiser les sauvegardes.",
         positions=[("Constantine", 1)],
         skills=[S("Linux", "must", "Avancé", 3), S("Docker", "must"), S("Kubernetes", "learnable"),
                 S("Python", "nice")],
         grid=[("Linux", 40), ("Docker", 30), ("Kubernetes", 30)]),
    dict(n=30, title="Développeur Java Spring Boot", mgr="mgr_dsi", dept=DSI, age=52, reason="Nouveau projet",
         details="Back-office de gestion des sinistres.", start=date(2026, 12, 1), family="java",
         resp="Développer les services du back-office sinistres en Java et Spring Boot ; écrire les tests.",
         positions=[("Oran", 1)],
         skills=[S("Java", "must", "Avancé", 3), S("Spring Boot", "must"), S("PostgreSQL", "must"),
                 S("Docker", "learnable")],
         grid=[("Java", 40), ("Spring Boot", 35), ("PostgreSQL", 25)]),
    dict(n=31, title="Stagiaire marketing digital", mgr="mgr_com", dept=COM, age=20, reason="Création de poste",
         details="Stage de six mois au service communication.", positions=[("Alger", 1)],
         skills=[S("Communication", "must")]),
]
RECRUITER = {12: "rec2", 13: "rec1", 14: "rec3", 15: "rec3", 16: "rec2", 17: "rec1", 18: "rec2", 19: "rec1",
             20: "rec1", 21: "rec2", 22: "rec1", 23: "rec3", 24: "rec2", 25: "rec3", 26: "rec2", 27: "rec3",
             28: "rec1", 29: "rec2", 30: "rec2"}
EVALUATOR = {15: "ev1", 16: "ev2", 17: "ev1", 18: "ev2", 19: "ev1", 20: "ev1", 21: "ev2", 22: "ev1", 23: "ev1",
             24: "ev2", 25: "ev1", 26: "ev2", 27: "ev1", 28: "ev1", 29: "ev2", 30: "ev2"}
LOCATION = {"Alger": "Siège, salle Tassili (3e étage), Alger", "Oran": "Agence d'Oran, salle de réunion 2",
            "Constantine": "Site de Constantine, salle Cirta"}

# ----------------------------------------------------------------------------- candidates
# Per opening: (key, CV profile type, CV language, years of experience, status[, name]).
# Profile types (scripts/demo_cvs.py): full, senior, missing_must, missing_learnable, mentioned (a mandatory
# skill only listed), training (a mandatory skill from training only), junior (internship + projects).
# Status: received, screening:<classification>, shortlisted, rejected, evaluated, hired, rejected_final.
_SOURCING = [("full", "fr", 4, "screening:priority"), ("senior", "en", 9, "screening:priority"),
             ("full", "fr", 3, "received"), ("full", "en", 5, "received"),
             ("missing_must", "fr", 4, "screening:unsuitable"), ("missing_must", "en", 3, "received"),
             ("missing_must", "fr", 6, "received"), ("missing_learnable", "fr", 3, "screening:possible"),
             ("missing_learnable", "en", 2, "received"), ("mentioned", "fr", 2, "received"),
             ("mentioned", "en", 3, "screening:possible"), ("training", "fr", 2, "received"),
             ("training", "en", 1, "received"), ("junior", "fr", 1, "screening:possible"),
             ("junior", "fr", 0, "received"), ("full", "fr", 6, "received")]
POOL = {
    18: [(f"b{i}", *row) for i, row in enumerate(_SOURCING, 1)],
    19: [(f"d{i}", *row) for i, row in enumerate(_SOURCING, 1)],
    20: [("m1", "senior", "en", 8, "shortlisted"), ("m2", "full", "fr", 4, "shortlisted"),
         ("m3", "full", "fr", 3, "shortlisted"), ("m4", "missing_learnable", "en", 3, "shortlisted"),
         ("m5", "missing_must", "fr", 3, "rejected"), ("m6", "mentioned", "en", 2, "rejected"),
         ("m7", "junior", "fr", 1, "rejected"), ("m8", "training", "fr", 2, "screening:possible"),
         ("m9", "full", "en", 5, "screening:priority"), ("m10", "missing_must", "en", 4, "screening:unsuitable"),
         ("m11", "full", "fr", 2, "received"), ("m12", "junior", "en", 1, "received")],
    21: [("e1", "senior", "fr", 7, "evaluated"), ("e2", "full", "en", 4, "evaluated"),
         ("e3", "missing_learnable", "fr", 3, "evaluated"), ("h1", "full", "fr", 5, "shortlisted"),
         ("p1", "full", "fr", 4, "shortlisted"), ("p2", "senior", "en", 8, "shortlisted"),
         ("p3", "training", "fr", 3, "shortlisted"), ("p4", "full", "en", 3, "shortlisted"),
         ("p5", "missing_learnable", "fr", 4, "shortlisted"),
         ("sarah", "full", "fr", 4, "shortlisted", ("Sarah", "Benyahia", "f")),
         ("x1", "missing_must", "fr", 3, "rejected"), ("x2", "missing_must", "en", 2, "rejected"),
         ("x3", "mentioned", "fr", 2, "rejected")],
    22: [("A", "full", "fr", 4, "evaluated"), ("B", "senior", "fr", 6, "evaluated"),
         ("C", "missing_learnable", "en", 2, "evaluated"), ("D", "full", "fr", 3, "shortlisted"),
         ("E", "full", "en", 3, "shortlisted"), ("F", "training", "fr", 2, "shortlisted"),
         ("G", "full", "fr", 5, "shortlisted"), ("y1", "missing_must", "fr", 2, "rejected"),
         ("y2", "junior", "en", 1, "rejected")],
    23: [("A", "full", "fr", 5, "evaluated"), ("B", "full", "en", 4, "evaluated"), ("C", "senior", "fr", 8, "evaluated"),
         ("D", "missing_learnable", "fr", 3, "evaluated"), ("z1", "missing_must", "fr", 2, "rejected"),
         ("z2", "junior", "en", 1, "rejected")],
    24: [("A", "senior", "fr", 7, "evaluated"), ("B", "full", "fr", 4, "evaluated"),
         ("C", "missing_learnable", "en", 3, "evaluated"), ("z1", "missing_must", "fr", 2, "rejected"),
         ("z2", "mentioned", "fr", 2, "rejected")],
    25: [("A", "senior", "fr", 9, "evaluated"), ("B", "full", "fr", 5, "evaluated"),
         ("C", "missing_learnable", "fr", 3, "evaluated"), ("z1", "missing_must", "en", 2, "rejected"),
         ("z2", "junior", "fr", 1, "rejected")],
    26: [("A", "mentioned", "fr", 4, "evaluated"), ("B", "senior", "en", 6, "evaluated"),
         ("C", "full", "fr", 3, "evaluated"), ("z1", "missing_must", "fr", 2, "rejected"),
         ("z2", "junior", "fr", 1, "rejected")],
    27: [("A", "senior", "fr", 8, "evaluated"), ("B", "full", "fr", 4, "evaluated"),
         ("z1", "missing_must", "fr", 3, "rejected"), ("z2", "junior", "en", 1, "rejected")],
    28: [("A", "missing_learnable", "fr", 3, "evaluated"), ("B", "mentioned", "fr", 2, "evaluated"),
         ("z1", "missing_must", "fr", 2, "rejected"), ("z2", "junior", "fr", 1, "rejected")],
    29: [("A", "full", "fr", 5, "shortlisted"), ("B", "missing_learnable", "fr", 3, "evaluated"),
         ("z1", "missing_must", "en", 2, "rejected"), ("z2", "junior", "fr", 1, "rejected")],
    30: [("A", "senior", "fr", 7, "hired"), ("B", "full", "en", 4, "rejected_final"),
         ("C", "missing_learnable", "fr", 3, "rejected_final"), ("z1", "missing_must", "fr", 2, "rejected"),
         ("z2", "mentioned", "en", 2, "rejected")],
}
# The same person applying to a second opening, with the same CV file.
CROSS = [((21, "x1"), 18, "received"), ((21, "x2"), 18, "received"), ((21, "e3"), 18, "received"),
         ((22, "B"), 19, "received"), ((22, "C"), 19, "screening:possible"), ((22, "y1"), 19, "received"),
         ((20, "m3"), 19, "received"), ((20, "m6"), 19, "received")]
CHANNELS = ["LinkedIn", "Formulaire public", "Cooptation", "Job boards algériens", "Salon de l'emploi",
            "Candidature spontanée", "Cabinet de recrutement"]
STRATEGY_CHANNELS = [
    ("LinkedIn", "Large vivier de profils qualifiés ; offre sponsorisée ciblée sur la région du poste."),
    ("Recrutement interne", "Valoriser la mobilité interne : diffusion sur l'intranet et auprès des managers."),
    ("Job boards algériens", "Volume de candidatures important pour ce type de poste."),
    ("Cabinet de recrutement", "Profil rare : approche directe par un cabinet partenaire."),
    ("Salon de l'emploi universitaire", "Profils juniors issus des écoles d'ingénieurs et des universités."),
]


def candidate_plan() -> list[dict]:
    """Deterministic: the same list, in the same order, on every run (the CV files depend on it)."""
    plan = []
    for n, rows in POOL.items():
        spec = next(r for r in REQUESTS if r["n"] == n)
        by_cat = {c: [s[0] for s in spec["skills"] if s[1] == c] for c in ("must", "learnable", "nice")}
        for row in rows:
            key, arch, lang, years, status = row[:5]
            name = row[5] if len(row) > 5 else (None, None, None)
            plan.append(dict(req=n, key=key, archetype=arch, lang=lang, years=years, status=status,
                             family=spec["family"], must=by_cat["must"], learnable=by_cat["learnable"],
                             nice=by_cat["nice"], first=name[0], last=name[1], gender=name[2]))
    return make_candidates(plan)


def notes_for(c: dict) -> dict[str, str]:
    """Recruiter wording for a CV profile type: screening note, shortlist and rejection reasons."""
    must, learn = c["must"], c["learnable"]
    missing, doubtful = must[-1], must[1 % len(must)]
    learn_txt = ", ".join(learn) or "les compétences formables"
    return {
        "full": dict(note="Toutes les compétences obligatoires sont démontrées en contexte professionnel.",
                     yes=f"Expérience professionnelle confirmée sur {', '.join(must)}."),
        "senior": dict(note="Profil senior : compétences obligatoires démontrées et expérience d'encadrement.",
                       yes=f"Profil senior, {', '.join(must)} pratiqués en production depuis plusieurs années."),
        "missing_must": dict(note=f"Compétence obligatoire absente du CV : {missing}.",
                             no=f"La compétence obligatoire « {missing} » n'apparaît nulle part dans le CV."),
        "missing_learnable": dict(note=f"Compétences obligatoires démontrées ; {learn_txt} absent mais formable.",
                                  yes=f"Socle solide ; {learn_txt} pourra être acquis en interne."),
        "mentioned": dict(note=f"« {doubtful} » est seulement cité dans les compétences, sans expérience décrite.",
                          no=f"« {doubtful} » (obligatoire) est cité sans aucune expérience professionnelle.",
                          yes=f"À vérifier en entretien : « {doubtful} » cité sans expérience décrite."),
        "training": dict(note=f"« {doubtful} » acquis uniquement en formation, sans pratique professionnelle.",
                         yes=f"Bon socle ; « {doubtful} » à confirmer en entretien (formation uniquement)."),
        "junior": dict(note="Profil junior : un stage et des projets universitaires.",
                       no="Expérience insuffisante pour le niveau demandé (stage uniquement)."),
    }[c["archetype"]]


# ----------------------------------------------------------------------------- stage 7 to 9 scenarios


def P(assessor, scores, rec=None, state="submitted", response="accepted", withdrawn=None):
    """One assessor of an interview: skills (list) or {skill: score}; state submitted, draft or None."""
    if isinstance(scores, list):
        scores, state = dict.fromkeys(scores), None
    return dict(assessor=assessor, scores=scores, rec=rec, state=state, response=response, withdrawn=withdrawn)


# day: negative = working days ago, "W0".."W4" = next week (Sunday to Thursday).
INTERVIEWS = {
    21: [
        dict(app="e1", day=-7, hm="14:00", status="evaluated",
             panel=[P("mehdi", {"Python": 5, "FastAPI": 4}, "favorable"), P("brahim", {"PostgreSQL": 4}, "favorable")]),
        dict(app="e2", day=-6, hm="14:00", status="evaluated",
             panel=[P("mehdi", {"Python": 3, "FastAPI": 3}, "reserved"), P("brahim", {"PostgreSQL": 3}, "reserved")]),
        dict(app="e3", day=-5, hm="14:00", status="evaluated",
             panel=[P("mehdi", {"Python": 2, "FastAPI": 2}, "unfavorable"), P("brahim", {"PostgreSQL": 3}, "reserved")]),
        # Held, one evaluation still missing.
        dict(app="h1", day=-3, hm="14:00", status="held",
             panel=[P("mehdi", {"Python": 4, "FastAPI": 4}, "favorable"), P("brahim", ["PostgreSQL"])]),
        # Mehdi's five afternoons next week.
        dict(app="p1", day="W0", hm="14:30", status="confirmed", panel=[P("mehdi", ["Python", "FastAPI"]), P("chafia", ["PostgreSQL"])]),
        dict(app="p2", day="W1", hm="14:30", status="confirmed", panel=[P("mehdi", ["Python", "FastAPI"]), P("chafia", ["PostgreSQL"])]),
        dict(app="p3", day="W2", hm="14:30", status="invited", panel=[P("mehdi", ["Python", "FastAPI"]), P("chafia", ["PostgreSQL"])]),
        dict(app="p4", day="W3", hm="14:30", status="confirmed", panel=[P("mehdi", ["Python", "FastAPI"]), P("chafia", ["PostgreSQL"])]),
        dict(app="p5", day="W4", hm="14:30", status="invited", panel=[P("mehdi", ["Python", "FastAPI"]), P("chafia", ["PostgreSQL"])]),
        # Sarah asks for Thursday 10:00 instead.
        dict(app="sarah", day="W2", hm="10:00", status="invited",
             panel=[P("hichem", ["Python", "FastAPI"]), P("walid", ["Communication"])],
             reschedule=dict(day="W4", hm="10:00", message=(
                 "Bonjour, je passe un examen de certification le mardi matin. Serait-il possible de décaler "
                 "l'entretien au jeudi à 10h00 ? Merci d'avance. Sarah Benyahia"))),
    ],
    22: [
        # Two assessors disagree on candidate A (and Power BI is scored 5 and 2).
        dict(app="A", day=-6, hm="09:00", status="evaluated",
             panel=[P("djamel", {"Power BI": 5}, "favorable"), P("chafia", {"SQL": 2}, "unfavorable")]),
        dict(app="A", type="situational", day=-4, hm="10:00", status="evaluated",
             panel=[P("chafia", {"Power BI": 2}, "unfavorable"), P("walid", {"Communication": 4}, "favorable")]),
        dict(app="B", day=-5, hm="13:30", status="evaluated",
             panel=[P("djamel", {"Power BI": 5}, "favorable"), P("chafia", {"SQL": 4}, "favorable")]),
        dict(app="C", day=-4, hm="14:00", status="evaluated",
             panel=[P("djamel", {"Power BI": 2}, "unfavorable"), P("chafia", {"SQL": 2}, "unfavorable")]),
        # Held: Chafia submitted, Djamel's evaluation is an incomplete draft.
        dict(app="D", day=-2, hm="14:00", status="held",
             panel=[P("chafia", {"SQL": 4}, "favorable"), P("djamel", {"Power BI": 4}, state="draft")]),
        dict(app="E", day="W1", hm="09:00", status="cancelled",
             panel=[P("brahim", ["SQL"]), P("walid", ["Communication"])],
             cancel="La candidate passe un examen ce jour-là : entretien annulé, à reprogrammer."),
        # Proposed: Djamel has not answered yet.
        dict(app="F", day="W4", hm="13:30", status="proposed",
             panel=[P("djamel", ["Power BI"], response="pending"), P("walid", ["Communication"])]),
        # Brahim withdrew: to replan (Chafia and Hichem are qualified and free).
        dict(app="G", day="W3", hm="10:00", status="to_reschedule",
             panel=[P("brahim", ["SQL"], withdrawn="Déplacement professionnel à Oran toute la semaine."),
                    P("chafia", ["Power BI"])]),
    ],
    23: [
        dict(app="A", day=-14, hm="10:00", status="evaluated",
             panel=[P("walid", {"Gestion de projet": 4}, "favorable"), P("djamel", {"Communication": 4}, "favorable")]),
        dict(app="B", day=-13, hm="10:00", status="evaluated",
             panel=[P("walid", {"Gestion de projet": 3}, "reserved"), P("djamel", {"Communication": 3}, "reserved")]),
        dict(app="C", day=-11, hm="10:00", status="evaluated",
             panel=[P("walid", {"Gestion de projet": 5, "Anglais professionnel": 5}, "favorable"),
                    P("djamel", {"Communication": 4}, "favorable")]),
        dict(app="D", day=-10, hm="10:00", status="evaluated",
             panel=[P("walid", {"Gestion de projet": 2, "Anglais professionnel": 3}, "unfavorable"),
                    P("djamel", {"Communication": 2}, "unfavorable")]),
    ],
    24: [
        dict(app="A", day=-16, hm="09:00", status="evaluated",
             panel=[P("souad", {"Réseaux": 4, "Linux": 5}, "favorable"), P("walid", {"Communication": 4}, "favorable")]),
        dict(app="B", day=-15, hm="09:00", status="evaluated",
             panel=[P("souad", {"Réseaux": 3, "Linux": 3}, "reserved"), P("walid", {"Communication": 3}, "reserved")]),
        dict(app="C", day=-15, hm="11:00", status="evaluated",
             panel=[P("souad", {"Réseaux": 2, "Linux": 2}, "unfavorable"), P("walid", {"Communication": 3}, "reserved")]),
    ],
    25: [
        dict(app="A", day=-17, hm="09:00", status="evaluated",
             panel=[P("djamel", {"Négociation commerciale": 4, "Relation client": 5}, "favorable"),
                    P("walid", {"Anglais professionnel": 4}, "favorable")]),
        dict(app="B", day=-16, hm="13:30", status="evaluated",
             panel=[P("djamel", {"Négociation commerciale": 4, "Relation client": 3}, "favorable"),
                    P("walid", {"Anglais professionnel": 3}, "reserved")]),
        dict(app="C", day=-16, hm="15:00", status="evaluated",
             panel=[P("djamel", {"Négociation commerciale": 2, "Relation client": 3}, "unfavorable"),
                    P("walid", {"Anglais professionnel": 2}, "unfavorable")]),
    ],
    26: [
        dict(app="A", day=-15, hm="09:00", status="evaluated",
             panel=[P("souad", {"Cybersécurité": 2, "Linux": 3}, "unfavorable"), P("hichem", {"Python": 4}, "favorable")]),
        dict(app="B", day=-14, hm="09:00", status="evaluated",
             panel=[P("souad", {"Cybersécurité": 5, "Linux": 4}, "favorable"), P("hichem", {"Python": 4}, "favorable")]),
        dict(app="C", day=-14, hm="11:00", status="evaluated",
             panel=[P("souad", {"Cybersécurité": 3, "Linux": 3}, "reserved"), P("hichem", {"Python": 3}, "reserved")]),
    ],
    27: [
        dict(app="A", day=-16, hm="10:00", status="evaluated",
             panel=[P("walid", {"Comptabilité": 4, "Communication": 4}, "favorable"), P("chafia", {"Excel": 5}, "favorable")]),
        dict(app="B", day=-15, hm="10:00", status="evaluated",
             panel=[P("walid", {"Comptabilité": 3, "Communication": 3}, "reserved"), P("chafia", {"Excel": 3}, "reserved")]),
    ],
    28: [
        dict(app="A", day=-17, hm="11:00", status="evaluated",
             panel=[P("walid", {"Anglais professionnel": 2, "Communication": 3}, "unfavorable")]),
        dict(app="B", day=-16, hm="11:00", status="evaluated",
             panel=[P("walid", {"Anglais professionnel": 3, "Communication": 2}, "unfavorable")]),
    ],
    29: [
        dict(app="A", day=-20, hm="09:00", status="evaluated",
             panel=[P("brahim", {"Linux": 4}, "favorable"), P("hichem", {"Docker": 4, "Kubernetes": 3}, "reserved")]),
        dict(app="B", day=-19, hm="09:00", status="evaluated",
             panel=[P("brahim", {"Linux": 3}, "reserved"), P("hichem", {"Docker": 3, "Kubernetes": 2}, "unfavorable")]),
        # Complementary evaluation, planned then moved once (new slot, new reminder).
        dict(app="A", type="situational", day="W1", hm="11:00", status="invited", planned_day=-5,
             panel=[P("hichem", ["Kubernetes"])], moved_from=("W0", "09:00", -2)),
    ],
    30: [
        dict(app="A", day=-32, hm="09:00", status="evaluated",
             panel=[P("as1", {"Java": 5, "Spring Boot": 4}, "favorable"), P("brahim", {"PostgreSQL": 4}, "favorable")]),
        dict(app="B", day=-31, hm="09:00", status="evaluated",
             panel=[P("as1", {"Java": 3, "Spring Boot": 3}, "reserved"), P("brahim", {"PostgreSQL": 3}, "reserved")]),
        dict(app="C", day=-31, hm="11:00", status="evaluated",
             panel=[P("as1", {"Java": 2, "Spring Boot": 2}, "unfavorable"), P("brahim", {"PostgreSQL": 3}, "reserved")]),
    ],
}
# Stage 7 -> 8 (evaluator), synthesis (recruiter), stage 8 -> 9 when forwarded: working days ago.
LATE = {23: dict(done=-8, synthesis=-1, forwarded=False, order=["C", "A", "B"]),
        24: dict(done=-11, synthesis=-8, order=["A", "B"]), 25: dict(done=-12, synthesis=-9, order=["A", "B"]),
        26: dict(done=-11, synthesis=-8, order=["B", "C", "A"]), 27: dict(done=-12, synthesis=-9, order=["A", "B"]),
        28: dict(done=-12, synthesis=-9, order=[]), 29: dict(done=-17, synthesis=-14, order=["A", "B"]),
        30: dict(done=-29, synthesis=-27, order=["A", "B", "C"])}
OBS = {5: "maîtrise excellente, exemples précis tirés de projets en production.",
       4: "bonne maîtrise, raisonnement clair ; quelques hésitations sur les cas avancés.",
       3: "niveau correct sur les bases, à consolider sur les sujets avancés.",
       2: "connaissances superficielles, difficultés sur l'exercice pratique.",
       1: "maîtrise insuffisante pour le poste."}
GENERAL = {"favorable": "Candidat(e) solide, à l'aise sur les compétences évaluées. Avis favorable.",
           "reserved": "Profil intéressant mais plusieurs points restent à confirmer. Avis réservé.",
           "unfavorable": "Le niveau attendu n'est pas atteint sur les compétences évaluées. Avis défavorable."}
PREPARATION = "Merci de vous présenter dix minutes avant l'entretien, muni(e) d'une pièce d'identité."


# ----------------------------------------------------------------------------- the seeder


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mean(values) -> Decimal:
    v = [Decimal(x) for x in values]
    return (sum(v) / len(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Seeder:
    def __init__(self, db, settings):
        self.db, self.s = db, settings
        self.u: dict[str, User] = {}
        self.skills: dict[str, Skill] = {}
        self.req: dict[int, RecruitmentRequest] = {}
        self.spec: dict[int, dict] = {r["n"]: r for r in REQUESTS}
        self.apps: dict[tuple[int, str], Application] = {}
        self.cands: dict[tuple[int, str], dict] = {}
        self.posting: dict[int, JobPosting] = {}
        self.assessor_access: set[tuple[int, int]] = set()
        self.iv_by_app: dict[int, list[Interview]] = {}
        self.created_users: list[str] = []

    # ------------------------------------------------------------- generic writers

    def add(self, obj):
        self.db.add(obj)
        return obj

    def history(self, etype, eid, frm, to, actor, when, reason=None):
        self.add(StatusHistory(entity_type=etype, entity_id=eid, from_status=frm, to_status=to,
                               actor_id=actor.id if actor else None, reason=reason, at=when))

    def audit(self, actor, action, etype, eid, when, before=None, after=None):
        self.add(AuditLog(actor_id=actor.id if actor else None, actor_role=actor.role.value if actor else None,
                          action=action, entity_type=etype, entity_id=eid, before=before, after=after, at=when))

    def notify(self, users, kind, etype, ref, message, when):
        """Read after a few days, like a user who opened them; recent ones stay unread."""
        seen = set()
        for u in users:
            if u is None or u.id in seen:
                continue
            seen.add(u.id)
            read = when < NOW - timedelta(days=3)
            self.add(Notification(user_id=u.id, kind=kind, entity_type=etype, entity_ref=ref, message=message[:500],
                                  created_at=when, read_at=when + timedelta(hours=3) if read else None))

    @property
    def hr(self):
        return [self.u["hr1"], self.u["hr2"]]

    # ------------------------------------------------------------- people, skills, calendars

    def users(self):
        demo_hash = None
        for key, (email, name, role) in PEOPLE.items():
            email = (email or self.s.first_hr_email).lower()
            u = self.db.scalar(select(User).where(func.lower(User.email) == email))
            if u is None:
                if key == "hr1":
                    pw = hash_password(self.s.first_hr_password)
                else:
                    demo_hash = demo_hash or hash_password(self.s.seed_demo_password)
                    pw = demo_hash
                u = self.add(User(full_name=name, email=email, role=role, password_hash=pw,
                                  must_change_password=False, created_at=ago(70), updated_at=ago(70)))
                self.db.flush()
                self.created_users.append(email)
            elif u.role != role:
                sys.exit(f"refusing: {email} already exists with role {u.role.value}, expected {role.value}")
            self.u[key] = u

    def skill(self, label: str) -> Skill:
        if label not in self.skills:
            row = self.db.scalar(select(Skill).where(func.lower(Skill.label) == label.lower()))
            if row is None:
                row = self.add(Skill(label=label))
                self.db.flush()
            self.skills[label] = row
        return self.skills[label]

    def assessors(self):
        for key, levels in ASSESSOR_SKILLS.items():
            u = self.u[key]
            have = set(self.db.scalars(select(UserSkill.skill_id).where(UserSkill.user_id == u.id)))
            for label, level in levels.items():
                sk = self.skill(label)
                if sk.id not in have:
                    self.add(UserSkill(user_id=u.id, skill_id=sk.id, level=level))
        days = [d for d in (wd(-12) + timedelta(days=i) for i in range(50)) if working(d) and d <= wd(15)]
        for key, rule in RULES.items():
            u = self.u[key]
            existing = [(a.starts_at, a.ends_at) for a in
                        self.db.scalars(select(Availability).where(Availability.user_id == u.id))]
            if existing:  # an assessor's own calendar is never changed
                continue
            for d in days:
                for h1, h2 in windows(rule, d):
                    st, en = at(d, h1), at(d, h2)
                    if not any(overlaps(st, en, a, b) for a, b in existing):
                        self.add(Availability(user_id=u.id, starts_at=st, ends_at=en))
                        existing.append((st, en))
        for key, d, h1, h2, reason in (
            ("souad", WEEK[2], "13:00", "16:30", "Formation interne en cybersécurité"),
            ("walid", WEEK[0], "08:30", "10:00", "Rendez-vous médical"),
        ):
            uid = self.u[key].id
            if not self.db.scalar(select(Unavailability.id).where(
                    Unavailability.user_id == uid, Unavailability.starts_at == at(d, h1))):
                self.add(Unavailability(user_id=uid, starts_at=at(d, h1), ends_at=at(d, h2), reason=reason,
                                        created_at=ago(3)))

    # ------------------------------------------------------------- requests (stages 1 and 2)

    def requests(self):
        for spec in REQUESTS:
            n = spec["n"]
            created = ago(spec["age"], "09:00")
            r = RecruitmentRequest(
                public_id=f"req_seed_{n:02d}", manager_id=self.u[spec["mgr"]].id, title=spec["title"],
                reason=spec.get("reason"), reason_details=spec.get("details"), start_date=spec.get("start"),
                responsibilities=spec.get("resp"), department=spec["dept"], experience=spec.get("exp"),
                additional_info=spec.get("info"), languages=spec.get("langs", ["Français", "Anglais"]),
                tools=spec.get("tools", []), status="draft", stage=1, submissions=0, version=1,
                created_at=created, updated_at=created)
            r.positions = [RequestPosition(location=loc, count=cnt) for loc, cnt in spec.get("positions", [])]
            r.skills = [RequestSkill(name=nm, name_norm=normalize_name(nm), category=cat, level=lvl, years=yrs)
                        for nm, cat, lvl, yrs in spec.get("skills", [])]
            self.add(r)
            self.req[n] = r
            spec.setdefault("family", "backend")
        self.db.flush()
        for n, r in self.req.items():
            self.audit(self.mgr(n), "request_created", "request", r.public_id, r.created_at)

    def mgr(self, n) -> User:
        return self.u[self.spec[n]["mgr"]]

    def move(self, n, to, actor, when, *, stage=None, reason=None, action):
        r = self.req[n]
        self.history("request", r.id, r.status, to, actor, when, reason)
        self.audit(actor, f"request_{action}", "request", r.public_id, when, {"status": r.status},
                   {"status": to, "stage": stage or r.stage})
        r.status = to
        if stage is not None:
            r.stage = stage
        r.version += 1
        r.updated_at = when

    def submit(self, n, when, snapshot=None):
        r = self.req[n]
        r.submissions += 1
        self.add(RequestVersion(request_id=r.id, version_no=r.submissions, snapshot=snapshot or request_snapshot(r),
                                author_id=r.manager_id, created_at=when))
        self.move(n, "submitted", self.mgr(n), when, stage=2, action="submit")
        self.notify(self.hr, "request_submitted", "request", r.public_id,
                    f"La demande « {r.title} » a été soumise et attend votre examen.", when)

    def approve(self, n, when, hr):
        r = self.req[n]
        self.move(n, "approved", hr, when, stage=3, action="approve")
        self.notify([self.mgr(n)], "request_approved", "request", r.public_id,
                    f"La demande « {r.title} » a été approuvée.", when)

    def send_back(self, n, when, hr, comment):
        r = self.req[n]
        self.move(n, "returned", hr, when, stage=1, reason=comment, action="return")
        self.add(RequestComment(request_id=r.id, author_id=hr.id, kind="return", body=comment,
                                submission_no=r.submissions, created_at=when))
        self.notify([self.mgr(n)], "request_returned", "request", r.public_id,
                    f"La demande « {r.title} » vous a été renvoyée pour correction. Motif : {comment}", when)

    def refuse(self, n, when, hr, code, comment):
        r = self.req[n]
        r.rejection_code, r.rejection_text = code, comment
        self.move(n, "rejected", hr, when, reason=comment, action="reject")
        self.add(RequestComment(request_id=r.id, author_id=hr.id, kind="reject", body=comment,
                                submission_no=r.submissions, created_at=when))
        self.notify([self.mgr(n)], "request_rejected", "request", r.public_id,
                    f"La demande « {r.title} » a été rejetée. Motif : {comment}", when)

    def comment(self, n, author, body, when):
        r = self.req[n]
        self.add(RequestComment(request_id=r.id, author_id=author.id, kind="comment", body=body,
                                submission_no=r.submissions or None, created_at=when))
        other = self.hr if author.role == Role.MANAGER else [self.mgr(n)]
        self.notify(other, "request_comment", "request", r.public_id,
                    f"Nouveau message de {author.full_name} sur « {r.title} ».", when)

    def stage(self, n, to, action, actor, when):
        r = self.req[n]
        self.history("request_stage", r.id, str(r.stage), str(to), actor, when, action)
        self.audit(actor, f"request_stage_{action}", "request", r.public_id, when, {"stage": r.stage}, {"stage": to})
        r.stage = to
        r.version += 1
        r.updated_at = when

    def assign(self, n, key, role, when):
        r, u = self.req[n], self.u[key]
        self.add(Assignment(user_id=u.id, request_id=r.id, role_in_request=role, starts_at=when,
                            created_at=when, updated_at=when))
        self.audit(self.u["hr1"], "assignment_created", "assignment", r.public_id, when,
                   after={"user": u.public_id, "role": role})
        self.notify([u], "assignment_created", "request", r.public_id,
                    f"Vous êtes affecté(e) au recrutement « {r.title} ».", when)

    def request_flows(self):
        H1, H2 = self.u["hr1"], self.u["hr2"]
        for n, spec in self.spec.items():
            age = spec["age"]
            if n in (1, 2):
                continue  # drafts
            if n == 31:  # draft withdrawn by its manager
                r = self.req[n]
                r.closure_kind, r.closed_reason = "cancelled", "Besoin couvert par une mobilité interne du service communication."
                r.closed_at = ago(age - 2, "15:00")
                self.move(n, "closed", self.mgr(n), r.closed_at, reason=r.closed_reason, action="cancel")
                continue
            if n == 7:  # returned once, then corrected and resubmitted
                r = self.req[n]
                v1 = request_snapshot(r)
                v1.update(responsibilities="Développer les interfaces du nouveau portail client ; intégrer les maquettes.",
                          additional_info=None,
                          skills=[{"name": "JavaScript", "category": "must", "level": None, "years": None},
                                  {"name": "CSS", "category": "must", "level": None, "years": None},
                                  {"name": "React", "category": "nice", "level": None, "years": None}])
                self.submit(n, ago(9, "10:00"), snapshot=v1)
                self.send_back(n, ago(7, "11:30"), H1, "Précisez le framework attendu (React ou Angular) et le niveau "
                               "en TypeScript ; indiquez aussi si le télétravail partiel est possible.")
                self.submit(n, ago(1, "09:15"))
                self.comment(n, self.mgr(n), "C'est React avec TypeScript. J'ai mis la demande à jour et précisé "
                             "deux jours de télétravail par semaine.", ago(1, "09:20"))
                continue
            self.submit(n, ago(age - 1, "10:30"))
            if n in (3, 4, 5):
                continue  # waiting for HR
            if n == 6:
                self.send_back(n, ago(age - 3, "14:00"), H2, "Merci de préciser la part variable de la rémunération "
                               "et de confirmer la répartition 3 postes à Oran / 1 à Tlemcen : le budget validé en "
                               "comité mentionne 2 + 2.")
                continue
            if n == 10:
                self.send_back(n, ago(age - 3, "11:00"), H1, "Merci d'indiquer les horaires (travail posté ou non) "
                               "et si le permis de conduire est nécessaire pour les interventions sur les sites distants.")
                continue
            if n == 8:
                self.refuse(n, ago(age - 3, "16:00"), H1, "budget", "Le budget 2027 ne prévoit pas de poste "
                            "événementiel : les salons seront confiés à l'agence partenaire. Demande à reformuler au "
                            "2e trimestre si nécessaire.")
                continue
            if n == 9:
                self.refuse(n, ago(age - 3, "10:00"), H2, "duplicate", "Doublon avec la demande « HR Assistant » de "
                            "Blida, déjà approuvée : le besoin administratif de l'agence y est couvert.")
                continue
            self.approve(n, ago(age - 3, "11:00"), H1 if n % 2 else H2)
            if n == 11:
                continue  # approved today: no recruiter yet (HR uses « Affecter »)
            t = ago(age - 3, "11:05")
            self.assign(n, RECRUITER[n], "recruiter", t)
            if n in EVALUATOR:
                self.assign(n, EVALUATOR[n], "internal_evaluator", t)
        # A question from HR on a pending request, and an earlier exchange on an approved one.
        self.comment(3, H1, "Une demande proche (Data Analyst, Alger) est déjà en cours de recrutement : souhaitez-"
                     "vous regrouper les deux besoins ?", ago(0, "09:00") if NOW.hour >= 10 else ago(1, "15:00"))
        self.comment(19, H1, "Les trois postes sont validés. Pouvez-vous confirmer un démarrage au 1er mars ?",
                     ago(10, "14:00"))
        self.comment(19, self.mgr(19), "Confirmé : démarrage au 1er mars pour les trois postes.", ago(10, "16:30"))

    # ------------------------------------------------------------- postings and strategies (stages 3 to 5)

    def postings(self):
        for n in range(12, 31):
            r, spec, rec = self.req[n], self.spec[n], self.u[RECRUITER[n]]
            age = spec["age"]
            must = [s[0] for s in spec["skills"] if s[1] == "must"]
            learn = [s[0] for s in spec["skills"] if s[1] == "learnable"]
            nice = [s[0] for s in spec["skills"] if s[1] == "nice"]
            quals = f"Maîtrise de {', '.join(must)} (obligatoire)."
            if learn:
                quals += f" {', '.join(learn)} : formation possible à l'arrivée."
            if nice:
                quals += f" Atouts : {', '.join(nice)}."
            if spec.get("exp"):
                quals += f" Expérience : {spec['exp']}."
            where = " ; ".join(f"{loc} ({cnt} poste{'s' if cnt > 1 else ''})" for loc, cnt in spec["positions"])
            created = ago(age - 4, "09:30")
            status = {12: "draft", 13: "submitted", 14: "returned"}.get(n, "approved")
            p = self.add(JobPosting(
                public_id=f"post_seed_{n:02d}", request_id=r.id, status="draft", title=r.title,
                responsibilities=r.responsibilities, work_location=where, qualifications=quals,
                employment_terms=None if n == 12 else TERMS, required_documents=["cv"] if n % 3 else ["cv", "diploma"],
                submissions=0, version=1, created_at=created, updated_at=created))
            self.db.flush()
            self.posting[n] = p
            if status == "draft":
                continue
            t_sub = ago(age - 5, "15:00") if n > 14 else ago(1, "15:00")
            self.add(JobPostingVersion(posting_id=p.id, version_no=1, snapshot=posting_snapshot(p), author_id=rec.id,
                                       created_at=t_sub))
            p.submissions = 1
            self.review("posting", p, "draft", "submitted", rec, t_sub, n)
            if status == "submitted":
                continue
            hr = self.u["hr2"] if n % 2 else self.u["hr1"]
            if status == "returned":
                p.review_comment = ("Ajoutez la fourchette de salaire et précisez que le poste demande la maîtrise "
                                    "du SCF (système comptable financier).")
                self.review("posting", p, "submitted", "returned", hr, ago(0, "09:00") if NOW.hour >= 10 else ago(1, "16:00"), n,
                            reason=p.review_comment)
                continue
            t_ok = ago(age - 6, "10:00")
            self.review("posting", p, "submitted", "approved", hr, t_ok, n)
            self.stage(n, 4, "posting_approved", hr, t_ok)
        self.strategies()

    def review(self, entity, obj, frm, to, actor, when, n, reason=None):
        r = self.req[n]
        label = {"posting": "L'offre d'emploi", "strategy": "La stratégie"}[entity]
        self.history(entity, obj.id, frm, to, actor, when, reason)
        self.audit(actor, f"{entity}_{ {'submitted': 'submit', 'approved': 'approve', 'returned': 'return'}[to]}",
                   entity, obj.public_id, when, {"status": frm}, {"status": to})
        obj.status = to
        obj.version += 1
        obj.updated_at = when
        rec = self.u[RECRUITER[n]]
        if to == "submitted":
            self.notify(self.hr, f"{entity}_submitted", entity, obj.public_id,
                        f"{label} « {r.title} » a été soumise et attend votre examen.", when)
        elif to == "approved":
            self.notify([rec, self.mgr(n)], f"{entity}_approved", entity, obj.public_id,
                        f"{label} « {r.title} » a été approuvée.", when)
        else:
            self.notify([rec], f"{entity}_returned", entity, obj.public_id,
                        f"{label} « {r.title} » vous a été renvoyée pour correction. Motif : {reason}", when)

    def strategies(self):
        for n in range(15, 31):
            r, spec, rec = self.req[n], self.spec[n], self.u[RECRUITER[n]]
            age = spec["age"]
            status = {15: "draft", 16: "submitted", 17: "returned"}.get(n, "approved")
            picks = [STRATEGY_CHANNELS[i] for i in ((0, 2, 4) if n % 2 else (0, 1, 3))]
            done = ago(age - 8, "09:00") if status == "approved" else None
            channels = [{"name": nm, "justification": just, "done_at": done.isoformat() if done else None}
                        for nm, just in picks]
            if status == "draft":
                channels = [{"name": "LinkedIn", "justification": "", "done_at": None}]
            created = ago(age - 6 if n > 17 else 1, "11:00")
            st = self.add(SearchStrategy(public_id=f"strat_seed_{n:02d}", request_id=r.id, status="draft",
                                         channels=channels, version=1, created_at=created, updated_at=created))
            self.db.flush()
            if status == "draft":
                continue
            t_sub = ago(age - 6, "14:00") if n > 17 else ago(1, "14:00")
            self.review("strategy", st, "draft", "submitted", rec, t_sub, n)
            if status == "submitted":
                continue
            if status == "returned":
                st.review_comment = ("Ajoutez un canal universitaire (ESI, USTHB) : un profil junior est acceptable. "
                                     "Le cabinet de recrutement est trop coûteux pour ce poste.")
                self.review("strategy", st, "submitted", "returned", self.u["hr1"],
                            ago(0, "09:30") if NOW.hour >= 10 else ago(1, "16:30"), n, reason=st.review_comment)
                continue
            t_ok = ago(age - 7, "09:30")
            self.review("strategy", st, "submitted", "approved", self.u["hr1"], t_ok, n)
            self.stage(n, 5, "strategy_approved", self.u["hr1"], t_ok)

    # ------------------------------------------------------------- candidates, CVs, applications (stages 5 and 6)

    def store_cv(self, app: Application, c: dict, data: bytes, number: int, when):
        stored = storage.save(data, doc_type="cv")
        self.add(CandidateDocument(
            public_id=f"doc_seed_{number:03d}", application_id=app.id, doc_type="cv", sha256=stored.sha256,
            original_filename=f"CV_{c['first']}_{c['last']}.pdf".replace(" ", "_"), content_type=stored.content_type,
            size_bytes=stored.size_bytes, storage_key=stored.storage_key, uploaded_at=when))

    def applications(self):
        plan = candidate_plan()
        number = 0
        pdfs = {}
        for i, c in enumerate(plan, 1):
            n, key = c["req"], c["key"]
            cand = self.add(Candidate(public_id=f"cand_seed_{i:03d}", full_name=c["name"], email=c["email"],
                                      city=c["city"], created_at=ago(self.spec[n]["age"] - 8, "08:00")))
            self.db.flush()
            self.cands[(n, key)] = dict(c, row=cand)
            pdfs[(n, key)] = cv_pdf(c)
        rows = [(n, key, n, self.cands[(n, key)]["status"]) for n, key in self.cands]
        rows += [(src[0], src[1], dest, status) for src, dest, status in CROSS]
        for src_n, key, n, status in rows:
            number += 1
            c = self.cands[(src_n, key)]
            spec, rec = self.spec[n], self.u[RECRUITER[n]]
            age = spec["age"]
            lo, hi = max(0, age - 13), max(0, age - 8)
            when = ago(hi - (number * 7) % (hi - lo + 1), f"{8 + number % 8:02d}:{(number * 13) % 60:02d}")
            channel = CHANNELS[number % len(CHANNELS)]
            public = channel == "Formulaire public"
            app = self.add(Application(
                public_id=f"app_seed_{number:03d}", candidate_id=c["row"].id, posting_id=self.posting[n].id,
                status="received", source="public_form" if public else "recruiter", channel=channel,
                cover_message=("Madame, Monsieur, je vous adresse ma candidature pour ce poste qui correspond à mon "
                               "parcours. Je reste disponible pour un entretien.") if public else None,
                consent_at=when if public else None, version=1, created_at=when, updated_at=when))
            self.db.flush()
            self.apps[(n, key)] = app
            self.store_cv(app, c, pdfs[(src_n, key)], number, when)
            self.decide(n, key, app, c, status, rec)
            if n in (18, 19) and when > NOW - timedelta(days=4):
                self.notify([rec], "application_received", "application", app.public_id,
                            f"Nouvelle candidature reçue pour « {self.posting[n].title} ».", when)

    def app_move(self, app, to, actor, when, reason=None):
        self.history("application", app.id, app.status, to, actor, when, reason)
        app.status = to
        app.version += 1
        app.updated_at = when

    def decide(self, n, key, app, c, status, rec):
        """Stage 5 sorting and stage 6 decisions, with the recruiter's reasons."""
        age = self.spec[n]["age"]
        words = notes_for(c)
        if status.startswith("screening"):
            when = app.created_at + timedelta(hours=20)
            app.classification = status.split(":")[1]
            app.screening_note = words["note"]
            self.app_move(app, "screening", rec, min(when, NOW - timedelta(minutes=30)))
            return
        if status == "received":
            return
        decided = ago(age - 15 if self.req[n].stage >= 7 else 2, f"{9 + len(key) % 6:02d}:30")
        app.classification = "unsuitable" if status == "rejected" else "priority"
        app.screening_note = words["note"]
        app.decided_by, app.decided_at = rec.id, decided
        if status == "rejected":
            app.decision_reason = words.get("no") or words["note"]
            self.app_move(app, "rejected", rec, decided, app.decision_reason)
            return
        app.decision_reason = words.get("yes") or words["note"]
        self.app_move(app, "shortlisted", rec, decided, app.decision_reason)
        # evaluated / hired / rejected_final are reached later (interviews and final decision)

    def stage6(self):
        """Machine Learning Engineer: manager opinions, one waiting and one given."""
        n, rec, mgr = 20, self.u["rec1"], self.u["mgr_data"]
        self.stage(n, 6, "preselection_started", rec, ago(4, "16:00"))
        for key, asked, answered, question, opinion, comment in (
            ("m1", ago(1, "11:00"), None, "Huit ans d'expérience, surtout en data engineering : ce profil "
             "convient-il à l'équipe IA ?", None, None),
            ("m2", ago(3, "10:00"), ago(2, "09:30"), "Profil très complet en Python et Scikit-learn : souhaitez-"
             "vous le rencontrer ?", "favorable", "Profil solide, à rencontrer en priorité."),
        ):
            app, cand = self.apps[(n, key)], self.cands[(n, key)]
            o = self.add(ManagerOpinion(application_id=app.id, manager_id=mgr.id, requested_by=rec.id, question=question,
                                        status="given" if answered else "requested", opinion=opinion, comment=comment,
                                        requested_at=asked, given_at=answered))
            self.db.flush()
            self.notify([mgr], "opinion_requested", "opinion", o.public_id,
                        f"Votre avis est demandé sur la candidature de {cand['name']} (« {self.req[n].title} »).", asked)
            if answered:
                self.notify([rec], "opinion_given", "opinion", o.public_id,
                            f"Le manager a donné son avis ({opinion}) sur {cand['name']}.", answered)

    # ------------------------------------------------------------- grids, interviews, evaluations (stage 7)

    def grid(self, n, criteria, version, when, reason=None, locked=None):
        r = self.req[n]
        by_norm = {s.name_norm: s for s in r.skills}
        author = self.u[RECRUITER[n]]
        g = self.add(EvaluationGrid(request_id=r.id, version_no=version, created_by=author.id, change_reason=reason,
                                    locked_at=locked, created_at=when, version=1))
        g.criteria = [GridCriterion(position=i, label=label, skill_id=by_norm[normalize_name(label)].id
                                    if normalize_name(label) in by_norm else None, weight=w, scale_max=5,
                                    score_meanings={"1": "Insuffisant", "3": "Conforme aux attentes", "5": "Excellent"})
                      for i, (label, w) in enumerate(criteria)]
        self.db.flush()
        self.audit(author, "grid_created" if version == 1 else "grid_new_version", "grid", g.public_id, when,
                   after={"version_no": version, "criteria": [{"label": c, "weight": w} for c, w in criteria]})
        return g

    def day(self, value) -> date:
        return WEEK[int(value[1])] if isinstance(value, str) else wd(value)

    def interviews(self):
        for n, specs in INTERVIEWS.items():
            spec, rec, ev = self.spec[n], self.u[RECRUITER[n]], self.u[EVALUATOR[n]]
            age = spec["age"]
            self.stage(n, 6, "preselection_started", rec, ago(age - 14, "16:00"))
            shortlisted = ago(age - 16, "16:00")
            self.stage(n, 7, "preselection_completed", rec, shortlisted)
            count = sum(1 for (m, _k), a in self.apps.items() if m == n and a.status == "shortlisted")
            self.notify([ev, self.mgr(n)], "shortlist_ready", "request", self.req[n].public_id,
                        f"La liste restreinte de « {self.req[n].title} » est prête ({count} candidat(s)) : les "
                        "entretiens peuvent être planifiés.", shortlisted)
            first = min(at(self.day(s["day"]), s["hm"]) for s in specs)
            lock = min(first - timedelta(days=5), NOW - timedelta(days=1))
            self.grid(n, spec["grid"], 1, ago(age - 16, "11:00"), locked=lock)
            if "grid_v2" in spec:
                crit, why = spec["grid_v2"]
                self.grid(n, crit, 2, ago(12, "15:00"), reason=why, locked=ago(12, "15:00"))
            for s in specs:
                self.interview(n, s, ev, shortlisted)

    def interview(self, n, s, planner, shortlisted):
        r, app = self.req[n], self.apps[(n, s["app"])]
        start = at(self.day(s["day"]), s["hm"])
        end = start + timedelta(minutes=60)
        status = s["status"]
        planned = ago(-s["planned_day"], "11:00") if "planned_day" in s else \
            max(shortlisted + timedelta(hours=20), min(start - timedelta(days=6), NOW - timedelta(days=2)))
        moved = s.get("moved_from")
        iv = self.add(Interview(
            application_id=app.id, type=s.get("type", "technical"), status=status, starts_at=start, ends_at=end,
            duration_minutes=60, location=LOCATION.get(self.spec[n]["positions"][0][0], "Visioconférence"),
            preparation=PREPARATION, planned_by=planner.id,
            confirmation_token_hash=None if status == "proposed" else _sha(secrets.token_bytes(32)),
            confirmed_at=None, version=1, link_version=2 if moved else 1, created_at=planned, updated_at=planned))
        self.db.flush()
        self.iv_by_app.setdefault(app.id, []).append(iv)
        chain = [(None, "proposed" if status == "proposed" else "invited", planner, planned, None)]
        if status in ("confirmed", "held", "evaluated"):
            iv.confirmed_at = min(planned + timedelta(days=1), start - timedelta(hours=2), NOW - timedelta(hours=1))
            chain.append(("invited", "confirmed", None, iv.confirmed_at, "candidate_confirmed_by_link"))
        # assessors
        first_sub = None
        submitted_by = []
        for p in s["panel"]:
            u = self.u[p["assessor"]]
            if (r.id, u.id) not in self.assessor_access:
                self.assessor_access.add((r.id, u.id))
                self.add(Assignment(user_id=u.id, request_id=r.id, role_in_request="assessor", starts_at=planned,
                                    created_at=planned, updated_at=planned))
            for label in p["scores"]:
                withdrawn_at = ago(1, "17:00") if p["withdrawn"] else None
                self.add(InterviewAssignment(
                    interview_id=iv.id, skill_id=self.skill(label).id, assessor_id=u.id,
                    status="withdrawn" if p["withdrawn"] else "active", response=p["response"],
                    responded_at=None if p["response"] == "pending" else planned + timedelta(hours=2),
                    withdrawal_reason=p["withdrawn"], withdrawn_at=withdrawn_at, created_by=planner.id,
                    created_at=planned))
            if p["state"]:
                when = end + timedelta(hours=1 + len(submitted_by))
                self.evaluation(iv, u, p, min(when, NOW - timedelta(minutes=20)))
                if p["state"] == "submitted":
                    submitted_by.append(u)
                    first_sub = first_sub or min(when, NOW - timedelta(minutes=20))
        if status in ("held", "evaluated"):
            chain.append(("confirmed", "held", submitted_by[0], first_sub, "first_evaluation_submitted"))
        if status == "evaluated":
            chain.append(("held", "evaluated", None, first_sub + timedelta(hours=1), "all_evaluations_submitted"))
        if status == "to_reschedule":
            w = next(p for p in s["panel"] if p["withdrawn"])
            chain.append(("invited", "to_reschedule", self.u[w["assessor"]], ago(1, "17:00"), "assessor_withdrew"))
            self.notify([planner], "assessor_withdrew", "interview", iv.public_id,
                        f"{self.u[w['assessor']].full_name} s'est désisté : entretien à replanifier. Motif : {w['withdrawn']}",
                        ago(1, "17:00"))
            self.reminder(iv, 1, "cancelled", ago(1, "17:00"), "interview_to_reschedule")
        if status == "cancelled":
            chain.append(("invited", "cancelled", planner, ago(1, "12:00"), s["cancel"]))
            self.reminder(iv, 1, "cancelled", ago(1, "12:00"), "interview_cancelled")
        if moved:
            old_day, old_hm, when = moved
            old_start = at(self.day(old_day), old_hm)
            chain.append(("invited", "invited", planner, ago(-when, "10:00"), "rescheduled"))
            self.reminder(iv, 1, "cancelled", ago(-when, "10:00"), "interview_changed", start=old_start)
            self.audit(planner, "interview_updated", "interview", iv.public_id, ago(-when, "10:00"),
                       {"starts_at": old_start.isoformat()}, {"starts_at": start.isoformat()})
        if status in ("invited", "confirmed") and start - timedelta(hours=24) > NOW:
            self.reminder(iv, iv.link_version, "scheduled", None, None)
        if status == "proposed":
            for p in s["panel"]:
                if p["response"] == "pending":
                    self.notify([self.u[p["assessor"]]], "interview_proposed", "interview", iv.public_id,
                                f"Un entretien vous est proposé le {start:%d/%m/%Y à %H:%M} (« {r.title} »).", planned)
                else:
                    self.notify([planner], "proposal_accepted", "interview", iv.public_id,
                                f"{self.u[p['assessor']].full_name} a accepté l'entretien du {start:%d/%m/%Y à %H:%M}.",
                                planned + timedelta(hours=2))
        for frm, to, actor, when, reason in chain:
            self.history("interview", iv.id, frm, to, actor, when, reason)
        self.audit(planner, "interview_planned", "interview", iv.public_id, planned,
                   after={"application": app.public_id, "type": iv.type, "starts_at": start.isoformat()})
        iv.version = len(chain)
        if "reschedule" in s:
            rs = s["reschedule"]
            st = at(self.day(rs["day"]), rs["hm"])
            asked = NOW - timedelta(hours=5)
            rr = self.add(RescheduleRequest(interview_id=iv.id, interview_link_version=iv.link_version,
                                            message=rs["message"], status="open", created_at=asked,
                                            preferred_slots=[{"starts_at": st.isoformat(),
                                                              "ends_at": (st + timedelta(hours=1)).isoformat()}]))
            self.db.flush()
            self.audit(None, "reschedule_requested", "interview", iv.public_id, asked,
                       after={"request": rr.public_id, "preferred_slots": 1})
            self.notify([planner], "reschedule_requested", "reschedule_request", rr.public_id,
                        f"Le candidat demande un autre horaire pour l'entretien du {start:%d/%m/%Y à %H:%M}.", asked)

    def reminder(self, iv, link_version, status, when, reason, start=None):
        due = (start or iv.starts_at) - timedelta(hours=24)
        self.add(InterviewReminder(interview_id=iv.id, kind="candidate_24h", due_at=due,
                                   interview_link_version=link_version, status=status,
                                   cancelled_at=when if status == "cancelled" else None, cancel_reason=reason,
                                   created_at=iv.created_at))

    def evaluation(self, iv, u, p, when):
        notes = {k: v for k, v in p["scores"].items()}
        ev = self.add(Evaluation(interview_id=iv.id, assessor_id=u.id, status="draft",
                                 general_assessment=GENERAL.get(p["rec"]) if p["state"] == "submitted" else None,
                                 recommendation=p["rec"], version=1, updated_at=when))
        for label, score in notes.items():
            observation = f"{label} : {OBS[score]}" if (score and p["state"] == "submitted") else None
            ev.scores.append(EvaluationScore(skill_id=self.skill(label).id, score=score, observation=observation))
        self.db.flush()  # notes are written while the evaluation is still a draft (database trigger)
        self.audit(u, "evaluation_started", "evaluation", ev.public_id, when - timedelta(minutes=40),
                   after={"interview": iv.public_id})
        if p["state"] == "submitted":
            ev.status, ev.submitted_at, ev.score, ev.version = "submitted", when, _mean(notes.values()), 2
            ev.updated_at = when
            self.db.flush()
            self.audit(u, "evaluation_submitted", "evaluation", ev.public_id, when,
                       after={"interview": iv.public_id, "score": str(ev.score), "recommendation": p["rec"]})

    def mark_evaluated(self):
        """Applications whose interviews are all evaluated (statuses from POOL, checked here)."""
        for (n, key), app in self.apps.items():
            target = self.cands.get((n, key), {}).get("status")
            if n not in INTERVIEWS or target not in ("evaluated", "hired", "rejected_final", "shortlisted"):
                continue
            ivs = [iv for iv in self.iv_by_app.get(app.id, []) if iv.status != "cancelled"]
            done = [iv for iv in ivs if iv.status == "evaluated"]
            if target == "shortlisted" and n != 29:
                continue
            if done:
                last = max(iv.ends_at for iv in done) + timedelta(hours=3)
                self.app_move(app, "evaluated", None, min(last, NOW - timedelta(minutes=10)), None)

    # ------------------------------------------------------------- stages 8 and 9

    def scores_of(self, app) -> list[Decimal]:
        out = []
        for iv in self.iv_by_app.get(app.id, []):
            out += list(self.db.scalars(select(Evaluation.score).where(
                Evaluation.interview_id == iv.id, Evaluation.status == "submitted")))
        return out

    def late_stages(self):
        for n, plan in LATE.items():
            r, rec, ev = self.req[n], self.u[RECRUITER[n]], self.u[EVALUATOR[n]]
            done = ago(-plan["done"], "15:00")
            self.stage(n, 8, "evaluation_completed", ev, done)
            self.notify([rec], "evaluations_complete", "request", r.public_id,
                        f"Les évaluations de « {r.title} » sont terminées : la synthèse peut être rédigée.", done)
            when = ago(-plan["synthesis"], "11:00")
            recs, lines = [], []
            for key in plan["order"]:
                app = self.apps[(n, key)]
                sc = self.scores_of(app)
                avg = _mean(sc) if sc else None
                name = self.cands[(n, key)]["name"]
                recs.append({"application_id": app.public_id,
                             "note": f"Moyenne des évaluations : {avg}/5." if avg else None})
                lines.append(f"{name} ({avg}/5)")
            evaluated = sum(1 for (m, _k), a in self.apps.items() if m == n and self.iv_by_app.get(a.id))
            summary = (f"{evaluated} candidat(s) évalué(s). Ordre de préférence : {', '.join(lines)}."
                       if lines else f"{evaluated} candidat(s) évalué(s) : aucun n'atteint le niveau attendu sur les "
                       "critères de la grille. Recommandation : ne retenir personne et relancer la recherche.")
            forwarded = plan.get("forwarded", True)
            syn = self.add(EvaluationSynthesis(
                request_id=r.id, round=1, status="forwarded" if forwarded else "draft", summary=summary,
                recommendations=recs, author_id=rec.id, forwarded_by=rec.id if forwarded else None,
                forwarded_at=when if forwarded else None, version=2 if forwarded else 1, created_at=when - timedelta(hours=3),
                updated_at=when))
            self.db.flush()
            plan["syn"] = syn
            if forwarded:
                self.audit(rec, "synthesis_forwarded", "synthesis", syn.public_id, when, after={"round": 1})
                self.stage(n, 9, "synthesis_forwarded", rec, when)
                self.notify([*self.hr, self.mgr(n)], "synthesis_forwarded", "request", r.public_id,
                            f"La synthèse des évaluations de « {r.title} » est disponible : la décision finale peut "
                            "être préparée.", when)
        self.decisions()

    def decision(self, n, kind, keys, proposer, when, justification, status="pending", validated=None, refused=None):
        r, syn = self.req[n], LATE[n]["syn"]
        d = self.add(FinalDecision(request_id=r.id, synthesis_id=syn.id, kind=kind,
                                   application_ids=[self.apps[(n, k)].public_id for k in keys],
                                   justification=justification, status="pending", proposed_by=proposer.id,
                                   version=1, created_at=when, updated_at=when))
        if proposer.role == Role.HR:
            d.hr_validated_by, d.hr_validated_at = proposer.id, when
        else:
            d.manager_validated_by, d.manager_validated_at = proposer.id, when
        self.db.flush()
        self.audit(proposer, "decision_proposed", "decision", d.public_id, when, after={"kind": kind})
        other = [self.mgr(n)] if proposer.role == Role.HR else self.hr
        self.notify(other, "decision_to_validate", "decision", d.public_id,
                    f"Une décision finale pour « {r.title} » attend votre validation.", when)
        if validated:
            who, t = validated
            if who.role == Role.HR:
                d.hr_validated_by, d.hr_validated_at = who.id, t
            else:
                d.manager_validated_by, d.manager_validated_at = who.id, t
            d.status, d.version, d.updated_at = "validated", 2, t
            self.audit(who, "decision_validated", "decision", d.public_id, t, after={"kind": kind})
            self.notify([*self.hr, self.mgr(n), self.u[RECRUITER[n]]], "decision_validated", "decision", d.public_id,
                        f"La décision finale pour « {r.title} » est approuvée par les RH et le manager : elle attend "
                        "son enregistrement officiel par la DRH.", t)
        if refused:
            who, t, reason = refused
            d.status, d.refused_by, d.refusal_reason, d.version, d.updated_at = "refused", who.id, reason, 2, t
            self.audit(who, "decision_refused", "decision", d.public_id, t, after={"reason": reason})
            self.notify([proposer], "decision_refused", "decision", d.public_id,
                        f"La décision proposée pour « {r.title} » a été refusée. Motif : {reason}", t)
        if status == "superseded":
            d.status, d.version = "superseded", 2
        return d

    def decisions(self):
        H1, H2, DSI_M, COM_M = self.u["hr1"], self.u["hr2"], self.u["mgr_dsi"], self.u["mgr_com"]
        # 24: waiting for HR (proposed by the manager).
        self.decision(24, "hire", ["A"], DSI_M, ago(3, "10:00"), "Meilleur score technique (4,5/5) et très bonne "
                      "connaissance du réseau des agences.")
        # 25: waiting for the manager (proposed by HR).
        self.decision(25, "hire", ["A"], H1, ago(2, "11:00"), "Candidat le mieux évalué sur la négociation et la "
                      "relation client ; disponible sous un mois.")
        # 26: HR and manager disagree: the manager's choice is refused by HR.
        self.decision(26, "hire", ["A"], DSI_M, ago(5, "09:30"), "Très bon relationnel, déjà apprécié lors d'une "
                      "mission chez un partenaire.",
                      refused=(H2, ago(4, "14:00"), "Les évaluations techniques placent un autre candidat nettement "
                               "devant (4,5/5 en cybersécurité contre 2/5) : nous ne pouvons pas retenir ce profil sans "
                               "évaluation complémentaire."))
        # 27: both sides approved the hire, HR has to record it.
        self.decision(27, "hire", ["A"], H1, ago(4, "10:00"), "Meilleure maîtrise comptable et excellente pratique "
                      "d'Excel ; avis favorables unanimes.", validated=(COM_M, ago(2, "09:00")))
        # 28: both sides choose nobody.
        self.decision(28, "hire_nobody", [], COM_M, ago(5, "15:00"), "Aucun des deux candidats ne maîtrise le droit "
                      "des affaires au niveau attendu ; la recherche sera relancée.", validated=(H2, ago(3, "10:30")))
        # 29: the manager's proposal was overtaken by a complementary evaluation requested by HR.
        self.decision(29, "hire", ["A"], DSI_M, ago(10, "10:00"), "Bon niveau Linux et Docker, disponible "
                      "rapidement.", status="superseded")
        r29, app = self.req[29], self.apps[(29, "A")]
        reason = ("Évaluer la maîtrise de Kubernetes en mise en situation : l'entretien technique ne l'a abordée que "
                  "brièvement.")
        t = ago(7, "11:00")
        ce = self.add(ComplementaryEvaluation(request_id=r29.id, application_id=app.id, requested_by=H1.id,
                                              reason=reason, status="open", created_at=t))
        self.db.flush()
        self.audit(H1, "complementary_evaluation_requested", "complementary_evaluation", ce.public_id, t,
                   after={"application": app.public_id, "reason": reason})
        self.app_move(app, "shortlisted", H1, t, "complementary_evaluation")
        self.stage(29, 7, "complementary_evaluation", H1, t)
        self.notify([self.u["ev2"], self.u["rec2"]], "complementary_evaluation", "request", r29.public_id,
                    f"Une évaluation complémentaire est demandée pour « {r29.title} » (1 candidat(s)). Motif : {reason}", t)
        # 30: closed: decision validated by both sides, then recorded by HR.
        d = self.decision(30, "hire", ["A"], DSI_M, ago(22, "10:00"), "Meilleur profil Java et Spring Boot ; "
                          "avis favorables des deux évaluateurs.", validated=(H1, ago(20, "11:00")))
        r30, closed = self.req[30], ago(19, "10:00")
        for (m, key), a in self.apps.items():
            if m != 30:
                continue
            if key == "A":
                self.app_move(a, "hired", H1, closed, "final_decision")
            elif a.status in ("evaluated", "shortlisted"):
                a.decision_reason = "Non retenu(e) à l'issue de la décision finale"
                a.decided_by, a.decided_at = H1.id, closed
                self.app_move(a, "rejected", H1, closed, "not_selected")
        r30.closure_kind, r30.closed_at = "completed", closed
        self.move(30, "closed", H1, closed, reason="final_decision", action="close")
        self.audit(H1, "decision_recorded", "decision", d.public_id, closed,
                   after={"kind": "hire", "applications": [self.apps[(30, "A")].public_id]})
        self.notify([self.mgr(30), H2, self.u["rec2"]], "decision_recorded", "request", r30.public_id,
                    f"La DRH a enregistré la décision finale pour « {r30.title} » : 1 candidat(s) retenu(s).", closed)
        # Manager opinion given at stage 6 on the candidate the manager later proposed (SOC analyst).
        o = self.add(ManagerOpinion(application_id=self.apps[(26, "A")].id, manager_id=DSI_M.id,
                                    requested_by=self.u["rec2"].id, question="Avez-vous un avis sur ce candidat ?",
                                    status="given", opinion="favorable", comment="Je connais son travail chez un "
                                    "partenaire : très bon relationnel.", requested_at=ago(23, "10:00"),
                                    given_at=ago(22, "09:00")))
        self.db.flush()
        self.notify([self.u["rec2"]], "opinion_given", "opinion", o.public_id,
                    f"Le manager a donné son avis (favorable) sur {self.cands[(26, 'A')]['name']}.", ago(22, "09:00"))

    def early_grids(self):
        """Stages 3 to 6: the recruiter's grid, built from the manager's requirements, not locked yet."""
        for n in range(12, 21):
            spec = self.spec[n]
            crit = [(s[0], w) for s, w in zip([s for s in spec["skills"] if s[1] != "nice"], (40, 30, 20, 10), strict=False)]
            total = sum(w for _, w in crit)
            crit = [(label, max(1, round(w * 100 / total))) for label, w in crit]
            self.grid(n, crit, 1, ago(spec["age"] - 4, "10:00"))

    # ------------------------------------------------------------- checks and report

    def checks(self):
        """Integrity checks inside the transaction: any failure rolls everything back."""
        q = lambda sql: self.db.execute(text(sql)).all()  # noqa: E731
        problems = []
        problems += [f"evaluated interview {r[0]} lacks an evaluation" for r in q("""
            SELECT i.public_id FROM interviews i JOIN interview_assignments a ON a.interview_id=i.id
            WHERE i.status='evaluated' AND a.status='active' AND NOT EXISTS (SELECT 1 FROM evaluations e
              WHERE e.interview_id=i.id AND e.assessor_id=a.assessor_id AND e.status='submitted')""")]
        problems += [f"evaluated application {r[0]} has an interview not evaluated" for r in q("""
            SELECT a.public_id FROM applications a JOIN interviews i ON i.application_id=a.id
            WHERE a.status='evaluated' AND i.status NOT IN ('evaluated','cancelled')""")]
        problems += [f"request {r[0]} at stage {r[1]} without approved posting" for r in q("""
            SELECT r.public_id, r.stage FROM recruitment_requests r LEFT JOIN job_postings p ON p.request_id=r.id
            WHERE r.public_id LIKE 'req_seed_%' AND r.status='approved' AND r.stage>=4
              AND (p.id IS NULL OR p.status<>'approved')""")]
        problems += [f"application {r[0]} without CV" for r in q("""
            SELECT a.public_id FROM applications a WHERE a.public_id LIKE 'app_seed_%'
              AND NOT EXISTS (SELECT 1 FROM candidate_documents d WHERE d.application_id=a.id AND d.doc_type='cv')""")]
        problems += [f"interview {r[0]}: assessor without request access" for r in q("""
            SELECT DISTINCT i.public_id FROM interviews i JOIN interview_assignments ia ON ia.interview_id=i.id
            JOIN applications a ON a.id=i.application_id JOIN job_postings p ON p.id=a.posting_id
            WHERE NOT EXISTS (SELECT 1 FROM assignments s WHERE s.user_id=ia.assessor_id
              AND s.request_id=p.request_id AND s.role_in_request='assessor')""")]
        problems += [f"two assessor bookings overlap: {r[0]} / {r[1]}" for r in q("""
            SELECT i1.public_id, i2.public_id FROM interviews i1 JOIN interview_assignments a1 ON a1.interview_id=i1.id
            JOIN interview_assignments a2 ON a2.assessor_id=a1.assessor_id AND a2.interview_id>a1.interview_id
            JOIN interviews i2 ON i2.id=a2.interview_id
            WHERE a1.status='active' AND a2.status='active' AND i1.starts_at>now() AND i2.starts_at>now()
              AND i1.status NOT IN ('cancelled') AND i2.status NOT IN ('cancelled')
              AND i1.starts_at<i2.ends_at AND i2.starts_at<i1.ends_at""")]
        for (n, key), app in self.apps.items():
            want = self.cands.get((n, key), {}).get("status", "")
            final = {"rejected_final": "rejected", "hired": "hired"}.get(want, want.split(":")[0])
            if (n, key) in self.cands and app.status != final:
                problems.append(f"application {app.public_id} ({n}/{key}) is {app.status}, expected {final}")
        if problems:
            raise SystemExit("integrity check failed, nothing written:\n  " + "\n  ".join(problems))


def counts(db) -> dict[str, int]:
    out = {}
    for table in sorted(Base.metadata.tables):
        out[table] = db.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()
    return out


def restore_files(db) -> int:
    """Re-run: the PDF of a seeded document missing from the storage is rebuilt, byte for byte."""
    plan = {(c["req"], c["key"]): c for c in candidate_plan()}
    rows = [(n, key) for n, key in plan] + [(src[0], src[1]) for src, _d, _s in CROSS]
    restored = 0
    for number, key in enumerate(rows, 1):
        doc = db.scalar(select(CandidateDocument).where(CandidateDocument.public_id == f"doc_seed_{number:03d}"))
        if doc is None or has_file(doc):
            continue
        data = cv_pdf(plan[key])
        if _sha(data) != doc.sha256:
            print(f"  warning: {doc.public_id} cannot be rebuilt identically; left as is")
            continue
        stored = storage.save(data, doc_type="cv")
        doc.storage_key = stored.storage_key
        restored += 1
    db.commit()
    return restored


def check_target(s):
    if s.app_env == "prod":
        sys.exit("refusing: APP_ENV=prod")
    host = make_url(s.database_url).host or ""
    if host not in ("db", "localhost", "127.0.0.1", "::1"):
        sys.exit(f"refusing: database host {host!r} is not the local development database")
    if not s.seed_demo_password:
        sys.exit("refusing: SEED_DEMO_PASSWORD (password of the demo accounts) is not set")


def main() -> None:
    s = get_settings()
    check_target(s)
    db = new_session()
    try:
        if db.scalar(select(RecruitmentRequest.id).where(RecruitmentRequest.public_id == MARKER)):
            print(f"demo data already present: {restore_files(db)} CV file(s) restored, nothing else changed")
            return
        before = counts(db)
        sd = Seeder(db, s)
        sd.users()
        sd.assessors()
        sd.requests()
        sd.request_flows()
        sd.early_grids()
        sd.postings()
        sd.applications()
        sd.stage6()
        sd.interviews()
        sd.mark_evaluated()
        sd.late_stages()
        db.flush()
        sd.checks()
        after = counts(db)
        db.commit()
        print("demo data created (one transaction):")
        for table, value in after.items():
            if value != before[table]:
                print(f"  {table:28s} +{value - before[table]}")
        print(f"  accounts created: {len(sd.created_users)} (existing accounts reused unchanged)")
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
