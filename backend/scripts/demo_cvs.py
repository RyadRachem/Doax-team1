"""Fictional candidates and their CVs for scripts/seed_demo.py (French and English, real PDF files).

Everything here is deterministic (fixed random seed, reportlab invariant mode): the same candidate always
gets byte-identical PDF bytes, so re-running the seed can restore a missing file without changing its
SHA-256. The CV layout follows what the agent's local extractor reads (agentic/app/extraction): a header
"Name" / "Headline | City, Algérie", then headed sections, bullet lines for tasks, dates at line end.

Evidence is written on purpose, per profile type: professional use (action verb in an experience),
training only, academic project, or a bare mention in the skills list, or the skill is absent.
"""

import io
import random
import textwrap

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

FEMALE = ["Yasmine", "Amel", "Lina", "Imane", "Nesrine", "Meriem", "Rania", "Feriel", "Kenza", "Ines",
          "Sonia", "Asma", "Dounia", "Lamia", "Wafa", "Chaima", "Hiba", "Nour", "Selma", "Racha",
          "Thinhinane", "Tassadit", "Melissa", "Katia", "Lydia", "Salima", "Fella", "Ryma", "Samia", "Nawel"]
MALE = ["Karim", "Yacine", "Amine", "Mohamed", "Sofiane", "Riad", "Bilal", "Nassim", "Anis", "Islam",
        "Hamza", "Ilyes", "Abdelkader", "Mourad", "Rachid", "Fares", "Zakaria", "Adel", "Lotfi", "Omar",
        "Ayoub", "Redouane", "Aghiles", "Massinissa", "Juba", "Hocine", "Nabil", "Toufik", "Khaled", "Salim"]
LAST = ["Benali", "Bouzidi", "Khelifi", "Meziane", "Ait Ouali", "Hamadi", "Bensaid", "Cherif", "Ferhat",
        "Saidani", "Benamara", "Tahar", "Boukhalfa", "Mansour", "Rahmani", "Larbi", "Zerrouk", "Ouchene",
        "Amrani", "Slimani", "Djebbar", "Bouchama", "Hadj Ali", "Mokrani", "Belaidi", "Ghezali", "Abdi",
        "Bekkouche", "Messaoudi", "Hamidou", "Lounis", "Sahraoui", "Touati", "Yahiaoui", "Chikhi", "Brahimi",
        "Guerroudj", "Mekki", "Ziani", "Rezig", "Bensalah", "Kherbouche", "Ouali", "Medjahed", "Boudjema",
        "Nait Saada", "Iratni", "Mahdi", "Bouaziz", "Hamdi", "Kaddour", "Benmoussa", "Lakhdari", "Taleb"]
CITIES = ["Alger", "Oran", "Constantine", "Blida", "Béjaïa", "Tlemcen", "Sétif", "Annaba", "Tizi Ouzou",
          "Boumerdès"]
COMPANIES = [("Atlas Numérique", "Alger"), ("Hoggar Systèmes", "Oran"), ("Numidia Assurances", "Alger"),
             ("Cirta Data Lab", "Constantine"), ("Tassili Logistique", "Blida"), ("Medina Retail Group", "Oran"),
             ("Djurdjura Agro", "Tizi Ouzou"), ("Saoura Énergie Services", "Alger"),
             ("Banque Al Wifaq Digital", "Alger"), ("Tlemcen Textiles", "Tlemcen"),
             ("Béjaïa Port Solutions", "Béjaïa"), ("El Bahia Télécom", "Oran"), ("Kahina Pharma", "Sétif"),
             ("Seybouse Industries", "Annaba"), ("Zibans Distribution", "Biskra"), ("Rym Conseil", "Alger")]
SCHOOLS = ["Université des Sciences et de la Technologie Houari Boumediene (USTHB), Alger",
           "École nationale supérieure d'informatique (ESI), Alger",
           "Université Oran 1 Ahmed Ben Bella", "Université Constantine 2 Abdelhamid Mehri",
           "Université Abderrahmane Mira de Béjaïa", "Université Saad Dahlab Blida 1",
           "Université Abou Bekr Belkaid de Tlemcen", "École supérieure de commerce (ESC), Koléa",
           "Institut national des télécommunications et des TIC (INTTIC), Oran"]

# Per job family: titles (fr masc, fr fem, en), tools usually seen alongside, objects of the work,
# degrees, a typical certification.
FAMILIES = {
    "backend": dict(title=("Développeur backend", "Développeuse backend", "Backend Developer"),
                    extra=["Git", "Linux", "Django", "Redis"],
                    obj_fr=["des API REST", "un service d'authentification", "des microservices de facturation",
                            "un module de paiement en ligne"],
                    obj_en=["REST APIs", "an authentication service", "billing microservices",
                            "an online payment module"],
                    degree=("Master en informatique", "MSc in Computer Science"),
                    cert="Python Institute PCAP"),
    "data": dict(title=("Analyste de données", "Analyste de données", "Data Analyst"),
                 extra=["Excel", "Pandas", "Tableau"],
                 obj_fr=["des tableaux de bord de suivi des ventes", "le reporting mensuel",
                         "des analyses de fidélité client", "des indicateurs de performance régionaux"],
                 obj_en=["sales tracking dashboards", "an automated monthly report", "customer retention analyses",
                         "regional performance indicators"],
                 degree=("Master en science des données", "MSc in Data Science"),
                 cert="Microsoft Certified: Power BI Data Analyst Associate (PL-300)"),
    "ml": dict(title=("Ingénieur machine learning", "Ingénieure machine learning", "Machine Learning Engineer"),
               extra=["NumPy", "SQL", "Git", "Docker"],
               obj_fr=["un modèle de prévision de la demande", "un modèle de détection de fraude",
                       "un moteur de recommandation de produits", "un modèle de scoring client"],
               obj_en=["a demand forecasting model", "a fraud detection model", "a product recommendation engine",
                       "a customer scoring model"],
               degree=("Master en intelligence artificielle", "MSc in Artificial Intelligence"),
               cert="TensorFlow Developer Certificate"),
    "bi": dict(title=("Analyste BI", "Analyste BI", "BI Analyst"), extra=["Excel", "Python"],
               obj_fr=["des tableaux de bord financiers", "un entrepôt de données commercial",
                       "un suivi des stocks par agence"],
               obj_en=["financial dashboards", "a sales data warehouse", "branch stock monitoring"],
               degree=("Master en systèmes d'information", "MSc in Information Systems"),
               cert="Microsoft Certified: Power BI Data Analyst Associate (PL-300)"),
    "product": dict(title=("Chef de produit digital", "Cheffe de produit digital", "Digital Product Manager"),
                    extra=["Jira", "Figma", "PowerPoint"],
                    obj_fr=["la feuille de route de l'application mobile", "le lancement d'un espace client en ligne",
                            "les ateliers de cadrage avec les métiers"],
                    obj_en=["the mobile app roadmap", "the launch of an online customer area",
                            "scoping workshops with business teams"],
                    degree=("Master en management des systèmes d'information", "MSc in Information Systems Management"),
                    cert="Professional Scrum Product Owner I (PSPO I)"),
    "network": dict(title=("Ingénieur réseaux", "Ingénieure réseaux", "Network Engineer"),
                    extra=["Wireshark", "Python"],
                    obj_fr=["l'interconnexion de douze agences", "la supervision du réseau étendu",
                            "la segmentation du réseau du siège"],
                    obj_en=["the interconnection of twelve branches", "wide area network monitoring",
                            "the head office network segmentation"],
                    degree=("Ingénieur d'État en télécommunications", "MEng in Telecommunications"),
                    cert="Cisco CCNA"),
    "sales": dict(title=("Chargé d'affaires grands comptes", "Chargée d'affaires grands comptes", "Key Account Manager"),
                  extra=["Excel", "PowerPoint", "SAP"],
                  obj_fr=["un portefeuille de quarante clients entreprises", "les appels d'offres publics",
                          "le renouvellement des contrats annuels"],
                  obj_en=["a portfolio of forty corporate clients", "public tenders", "annual contract renewals"],
                  degree=("Master en sciences commerciales", "MSc in Marketing and Sales"), cert=None),
    "soc": dict(title=("Analyste SOC", "Analyste SOC", "SOC Analyst"), extra=["Wireshark", "Git"],
                obj_fr=["la surveillance des alertes de sécurité", "les tests d'intrusion internes",
                        "le durcissement des serveurs"],
                obj_en=["security alert monitoring", "internal penetration tests", "server hardening"],
                degree=("Master en sécurité informatique", "MSc in Cybersecurity"), cert="CompTIA Security+"),
    "finance": dict(title=("Contrôleur de gestion", "Contrôleuse de gestion", "Management Controller"),
                    extra=["SAP", "Power BI"],
                    obj_fr=["le budget annuel de trois filiales", "le reporting mensuel à la direction générale",
                            "le suivi des coûts de production"],
                    obj_en=["the annual budget of three subsidiaries", "monthly reporting to the executive board",
                            "production cost monitoring"],
                    degree=("Master en finance et comptabilité", "MSc in Finance and Accounting"), cert=None),
    "legal": dict(title=("Juriste d'affaires", "Juriste d'affaires", "Corporate Lawyer"), extra=["Word"],
                  obj_fr=["les contrats commerciaux du groupe", "le suivi des contentieux fournisseurs",
                          "la conformité des appels d'offres"],
                  obj_en=["the group's commercial contracts", "supplier litigation follow-up", "tender compliance"],
                  degree=("Master en droit des affaires", "LLM in Business Law"), cert=None),
    "sysadmin": dict(title=("Administrateur systèmes", "Administratrice systèmes", "Systems Administrator"),
                     extra=["Git", "Python", "AWS"],
                     obj_fr=["l'hébergement des applications métier", "la sauvegarde des serveurs",
                             "la migration vers des conteneurs"],
                     obj_en=["business application hosting", "server backups", "the migration to containers"],
                     degree=("Master en réseaux et systèmes", "MSc in Networks and Systems"),
                     cert="Certified Kubernetes Administrator (CKA)"),
    "java": dict(title=("Développeur Java", "Développeuse Java", "Java Developer"), extra=["Git", "Angular"],
                 obj_fr=["un back-office de gestion des commandes", "des services de facturation",
                         "une plateforme de gestion des sinistres"],
                 obj_en=["an order management back office", "billing services", "a claims management platform"],
                 degree=("Ingénieur d'État en informatique", "MEng in Software Engineering"),
                 cert="Oracle Certified Professional, Java SE 17 Developer"),
}

VERB_FR = ["Développé {o} avec {s} pour {c}.", "Conçu et mis en place {o} avec {s}.",
           "Réalisé {o} en {s} pour les équipes métier.", "Automatisé {o} grâce à {s} en production."]
NONTECH = ("product", "sales", "finance", "legal")
NONTECH_FR = ["Réalisé {o} ({s}).", "Mis en place {o} en s'appuyant sur {s}.", "Conduit {o} : {s} au quotidien."]
NONTECH_EN = ["Managed {o} ({s}).", "Delivered {o} using {s}.", "Led {o}, applying {s} daily."]
VERB_EN = ["Developed {o} with {s} for {c}.", "Designed and deployed {o} using {s} in production.",
           "Built {o} with {s} for business teams.", "Automated {o} with {s} for {c}."]
MONTHS = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]


def _first(rng, gender):
    pool = FEMALE if gender == "f" else MALE
    return pool[rng.randrange(len(pool))]


def make_candidates(plan: list[dict], seed: int = 2026) -> list[dict]:
    """plan: one dict per candidate with family, archetype, lang, years and the job skills
    (must, learnable, nice). Adds name, city, email. Names are unique within the set."""
    rng = random.Random(seed)
    used, out = set(), []
    for i, p in enumerate(plan, 1):
        while True:
            gender = p.get("gender") or rng.choice("fm")
            first = p.get("first") or _first(rng, gender)
            last = p.get("last") or LAST[rng.randrange(len(LAST))]
            if (first, last) not in used:
                used.add((first, last))
                break
            p = {**p, "first": None, "last": None}
        slug = f"{first}.{last}".lower().replace(" ", "")
        for a, b in (("é", "e"), ("è", "e"), ("ï", "i"), ("ë", "e")):
            slug = slug.replace(a, b)
        out.append({**p, "n": i, "gender": gender, "first": first, "last": last,
                    "name": f"{first} {last}", "email": f"{slug}.{i:03d}@example.com",
                    "city": p.get("city") or CITIES[rng.randrange(len(CITIES))],
                    "seed": seed * 1000 + i})
    return out


def _skill_plan(c: dict) -> dict[str, set]:
    must, learn, nice = list(c["must"]), list(c["learnable"]), list(c["nice"])
    kind = c["archetype"]
    pro, training, academic, mentioned = set(), set(), set(), set()
    if kind in ("full", "senior"):
        pro = {*must, *learn}
        mentioned = set(nice[:1])
    elif kind == "missing_must":
        pro = set(must[:-1]) | set(learn)
    elif kind == "missing_learnable":
        pro = set(must)
        mentioned = set(nice[:1])
    elif kind == "mentioned":
        m = must[1 % len(must)]
        pro = (set(must) - {m}) | set(learn[:1])
        mentioned = {m}
    elif kind == "training":
        m = must[1 % len(must)]
        pro = (set(must) - {m}) | set(learn)
        training = {m}
    elif kind == "junior":
        pro = set(must[:1])
        academic = set(must[1:])
        training = set(learn)
    return dict(pro=pro, training=training, academic=academic, mentioned=mentioned)


def _dates(rng, years: int, n: int, lang: str) -> list[tuple[str, str]]:
    """n periods covering about `years`, most recent first, as (start, end) strings."""
    now_word = "présent" if lang == "fr" else "Present"
    out, end_year, end = [], 2026, None
    months_left = max(6, int(years * 12))
    for k in range(n):
        span = months_left if k == n - 1 else max(6, months_left // (n - k) + rng.randrange(-4, 5))
        months_left -= span
        start_year = end_year - span // 12 - (1 if span % 12 else 0)
        month = rng.randrange(12)
        out.append((f"{MONTHS[month]}/{start_year}", end or now_word))
        # The previous job ends the month before this one starts.
        end = f"{MONTHS[month - 1]}/{start_year}" if month else f"12/{start_year - 1}"
        end_year = start_year if month else start_year - 1
    return out


def cv_lines(c: dict) -> list[tuple[str, str]]:
    """The CV as (style, text) lines; style is name, sub, h (heading), p (paragraph) or b (bullet)."""
    rng, fam, fr = random.Random(c["seed"]), FAMILIES[c["family"]], c["lang"] == "fr"
    plan = _skill_plan(c)
    title = fam["title"][0 if c["gender"] == "m" else 1] if fr else fam["title"][2]
    years = c["years"]
    senior = c["archetype"] == "senior"
    junior = c["archetype"] == "junior"
    head = (f"{title} senior" if fr else f"Senior {title}") if senior else title
    lines = [("name", c["name"]), ("sub", f"{head} | {c['city']}, Algérie"), ("sub", c["email"])]

    lines.append(("h", "Profil" if fr else "Summary"))
    if fr:
        ans = "an" if years < 2 else "ans"
        lines.append(("p", f"{head} avec {years} {ans} d'expérience. Rigueur, sens du service et travail en équipe."))
    else:
        lines.append(("p", f"{head} with {years} years of experience. Reliable, client-focused team player."))

    lines.append(("h", "Expériences professionnelles" if fr else "Professional Experience"))
    pro = sorted(plan["pro"])
    extra = [t for t in fam["extra"] if t not in c["must"] and t not in c["learnable"]]
    if senior:
        pro += extra[:2]
    n_exp = 1 if (years < 3 or junior) else (2 if years < 7 else 3)
    periods = _dates(rng, years, n_exp, c["lang"])
    companies = rng.sample(COMPANIES, n_exp)
    buckets = [[] for _ in range(n_exp)]
    for k, s in enumerate(pro):
        buckets[k % n_exp].append(s)
    for k in range(n_exp):
        role = title
        if junior:
            role = ("Stagiaire " + title.lower()) if fr else f"{title} Intern"
        elif senior and k == 0:
            role = (f"{title} senior, responsable d'équipe" if fr else f"Lead {title}")
        start, end = periods[k]
        org, org_city = companies[k]
        lines.append(("p", f"{role} {start} – {end}"))
        lines.append(("p", f"{org} — {org_city}"))
        skills = buckets[k] or ([extra[k % len(extra)]] if extra else [])
        objs = fam["obj_fr"] if fr else fam["obj_en"]
        verbs = (NONTECH_FR if fr else NONTECH_EN) if c["family"] in NONTECH else (VERB_FR if fr else VERB_EN)
        for j, s in enumerate(skills):
            tmpl = verbs[(k + j) % len(verbs)]
            lines.append(("b", "• " + tmpl.format(o=objs[(k + j) % len(objs)], s=s, c=org)))
        if fr:
            lines.append(("b", "• Coordination avec les équipes métier et rédaction de la documentation."))
        else:
            lines.append(("b", "• Worked with business teams and wrote the technical documentation."))

    lines.append(("h", "Formation" if fr else "Education"))
    grad = 2026 - years - (0 if junior else 1)
    degree = fam["degree"][0 if fr else 1]
    school = rng.choice(SCHOOLS)
    lines.append(("p", f"{degree} (diplômé{'e' if c['gender'] == 'f' else ''} en {grad})" if fr
                  else f"{degree}, graduated {grad}"))
    lines.append(("p", school))

    if plan["academic"] or junior or rng.random() < 0.35:
        lines.append(("h", "Projets universitaires" if fr else "Academic Projects"))
        acad = sorted(plan["academic"]) or sorted(plan["pro"])[:1]
        objs = fam["obj_fr"] if fr else fam["obj_en"]
        for j, s in enumerate(acad[:3]):
            if fr:
                lines.append(("b", f"• Projet de fin d'études : {objs[j % len(objs)]}, réalisé avec {s}."))
            else:
                lines.append(("b", f"• Final-year project: {objs[j % len(objs)]}, built with {s}."))

    cert = fam["cert"] if (fam["cert"] and (senior or c["archetype"] in ("full", "training") and rng.random() < 0.6)) else None
    if cert:
        lines.append(("h", "Certifications"))
        lines.append(("p", f"{cert} ({2026 - rng.randrange(1, 4)})"))

    if plan["training"]:
        lines.append(("h", "Formations complémentaires" if fr else "Training"))
        for s in sorted(plan["training"]):
            if fr:
                lines.append(("b", f"• Formation {s} (35 h) — centre de formation agréé, {2026 - rng.randrange(1, 3)}"))
            else:
                lines.append(("b", f"• {s} online training course (30 h), {2026 - rng.randrange(1, 3)}"))

    listed = sorted(set(c["must"]) & (plan["pro"] | plan["mentioned"] | plan["academic"] | plan["training"]))
    listed += sorted(plan["mentioned"] - set(listed)) + [t for t in extra[:2] if t not in listed]
    lines.append(("h", "Compétences techniques" if fr else "Technical Skills"))
    lines.append(("p", ", ".join(dict.fromkeys(listed))))

    lines.append(("h", "Langues" if fr else "Languages"))
    lines.append(("p", "Arabe : langue maternelle ; Français : courant ; Anglais : professionnel" if fr
                  else "Arabic: native; French: fluent; English: professional"))
    return lines


def render_pdf(lines: list[tuple[str, str]]) -> bytes:
    """Byte-identical output for identical lines (reportlab invariant mode)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle("Curriculum vitae")
    width, height = A4
    y = height - 56
    styles = {"name": ("Helvetica-Bold", 16, 22, 70), "sub": ("Helvetica", 10.5, 15, 95),
              "h": ("Helvetica-Bold", 11.5, 19, 80), "p": ("Helvetica", 10, 14, 100),
              "b": ("Helvetica", 10, 14, 200)}
    for style, text in lines:
        font, size, gap, width_chars = styles[style]
        if style == "h":
            y -= 6
        for piece in textwrap.wrap(text, width_chars) or [""]:
            if y < 60:
                c.showPage()
                y = height - 56
            c.setFont(font, size)
            c.drawString(50, y, piece)
            y -= gap
    c.save()
    return buf.getvalue()


def cv_pdf(c: dict) -> bytes:
    return render_pdf(cv_lines(c))
