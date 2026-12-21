"""Scheduling flows run by the real backend (internal evaluator only).

Preview: a dry run of /evaluation/replanning/apply plus one e-mail per candidate, in the language the
backend chose for them, with the backend's link placeholders ({{confirm_url:<id>}}).
Confirm: the same changes and the exact approved e-mails, with an approval (who, when, SHA-256 of the
text) and the pending action id as idempotency key. The backend substitutes signed links at send time
and sends nothing else to those candidates, so each one receives exactly one e-mail.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote

from app.actions.base import PrepareResult
from app.scheduling.preferences import preference
from app.core.exceptions import AgentError, BackendUnavailableError, PermissionDeniedError, StaleDataError
from app.core.permissions import Role
from app.manager.draft import normalize
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingActionCard
from app.tools.backend_http import approval

ZONE = ZoneInfo("Africa/Algiers")
SUBJECTS = {"fr": "Votre entretien", "en": "Interview update"}
CHANGE_KINDS = {"replace", "reschedule"}


def local(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise BackendUnavailableError("Backend returned a time without a time zone.")
    return dt.astimezone(ZONE)


def envelope(name, language, sections):
    english = language == "en"
    greeting = ("Hello" if english else "Bonjour") + (" " + name.strip() if name else "") + ","
    closing = "Doxa recruitment team" if english else "L’équipe recrutement Doxa"
    return "\n\n".join([greeting,*sections,closing])


def email(iv, start, kind, language, confirm, request, *, section=False):
    """Render a draft. Never default a missing CV language or invent meeting instructions."""
    english = language == "en"
    if language not in {"fr","en"}:
        raise ValueError("Unknown CV language")
    old = local(iv["starts_at"]).strftime("%Y-%m-%d %H:%M")
    when = start.astimezone(ZONE).strftime("%Y-%m-%d %H:%M") if start else ""
    change = {
        "replace": ("Your assessor changed. Your time is unchanged.", "Votre évaluateur change. L'horaire reste inchangé."),
        "reschedule": (f"Your interview moved from {old} to {when}.",f"Votre entretien passe du {old} au {when}."),
        "ask": ("Your assessor is unavailable. Please suggest another time.",
                "Votre évaluateur est indisponible. Merci de proposer un autre créneau."),
        "clarify": ("Please specify the date and time you prefer. No change has been made.",
                    "Merci de préciser la date et l'heure souhaitées. Aucun changement effectué."),
    }[kind][0 if english else 1]
    preparation = (iv.get("preparation") or "").strip()
    location = (iv.get("location") or "").strip()
    titles = {"hr":("HR","RH"), "technical":("Technical","technique"),
              "technique":("Technical","technique"), "situational":("Situational","de mise en situation"),
              "manager":("Manager","avec un manager")}
    title = titles.get(iv["type"], (iv["type"],iv["type"]))[0 if english else 1]
    heading = f"{title} interview" if english else f"Entretien {title}"
    if iv.get("job_title"):
        heading += " · " + iv["job_title"]
    if english:
        info = [f"Interviewer role: assessor · {iv['duration_minutes']} min",
                "Location or link: " + location if location else "Location or link to be confirmed.",
                "Prepare: " + preparation if preparation else "Preparation instructions are pending."]
    else:
        info = [f"Interlocuteur : évaluateur · {iv['duration_minutes']} min",
                "Lieu ou lien : " + location if location else "Lieu ou lien à confirmer.",
                "À préparer : " + preparation if preparation else "Consignes de préparation à confirmer."]
    timing = (when or old) + " (Africa/Algiers)"
    if kind == "ask":
        timing = ("Previous slot: " if english else "Ancien créneau : ") + timing
    lines = [heading,change,timing,*info]
    if start and confirm:
        lines.append(("Confirm my slot: " if english else "Confirmer mon créneau : ")+confirm)
    if request:
        lines.append(("Request another time: " if english else "Demander un autre créneau : ")+request)
    body = "\n".join(lines)
    return body if section else envelope(iv.get("candidate",{}).get("full_name"),language,[body])


class Stage7:
    def __init__(self, backend, user):
        if user.role != Role.internal_evaluator or not user.token:
            raise PermissionDeniedError("Le backend réserve la replanification à l'évaluateur interne.")
        self.backend, self.user = backend, user

    def get(self, route, **kwargs):
        return self.backend._request(self.user,"GET","/evaluation/"+route,**kwargs)

    def slots(self, iv, people, start):
        if not people:
            return []
        return self.backend._request(self.user,"POST","/evaluation/slots",json={
            "assessor_ids":sorted(set(people)), "duration_minutes":iv["duration_minutes"],
            "application_id":iv["application_id"], "interview_id":iv["id"],
            "from_time":start.isoformat(),"limit":10})

    def validate(self, changes):
        if not changes:
            return
        response = self.backend._request(self.user,"POST","/evaluation/replanning/apply",
                                         json={"changes":changes,"dry_run":True})
        if (response.get("applied") is not False or response.get("emails_queued") != 0 or
                {x["interview_id"] for x in response["items"]} != {x["interview_id"] for x in changes}):
            raise StaleDataError("Inconsistent backend preview.")

    def interviews(self, **filters):
        page = 1
        seen = set()
        while True:
            result = self.get("interviews", params={"page":page,"page_size":100,**filters})
            for item in result["items"]:
                if item["id"] in seen:
                    raise StaleDataError("Interview list changed during pagination.")
                seen.add(item["id"])
                yield item
            if len(seen) >= result["total"]:
                return
            if not result["items"]:
                raise StaleDataError("Incomplete interview list")
            page += 1

    def withdrawal(self, p):
        start = datetime.fromisoformat(p["date"]+"T"+p["start_time"]).replace(tzinfo=ZONE)
        end = datetime.fromisoformat(p["date"]+"T"+p["end_time"]).replace(tzinfo=ZONE)
        queue = {item["interview"]["id"]:item for item in self.get("replanning")}
        interviews = self.interviews(date_from=(start-timedelta(hours=8)).isoformat(),
                                     date_to=end.isoformat())
        name = p["assessor"].casefold().strip()
        hits = {}
        for iv in interviews:
            if iv["status"] not in {"proposed","invited","confirmed","to_reschedule"}:
                continue
            if local(iv["starts_at"])>=end or local(iv["ends_at"])<=start:
                continue
            for a in iv["assessors"]:
                if name in (a["assessor_id"].casefold(),a["assessor_name"].casefold(),
                            a["assessor_name"].split()[0].casefold()):
                    hits.setdefault(a["assessor_id"],{})[iv["id"]] = iv
        if len(hits)!=1:
            return PrepareResult("ambiguous" if hits else "not_found","Précisez l'identifiant de l'évaluateur.")
        aid, affected = next(iter(hits.items()))
        if len(affected)>50:
            return PrepareResult("blocked","Plus de 50 entretiens. Réduisez la période.")
        proposals, names = [], {}
        for key, iv in affected.items():
            item = queue.get(key)
            if not item or not any((v["withdrawn_assessor"] or {}).get("id")==aid for v in item["vacancies"]):
                return PrepareResult("blocked",f"{len(affected)} entretien(s). Désistement à enregistrer par l'évaluateur concerné avant replanification.")
            if item["interview"]["version"]!=iv["version"]:
                raise StaleDataError("Interview changed")
            assignments = []
            for vacancy in item["vacancies"]:
                available = [s for s in vacancy["suggestions"] if s["eligible"]]
                if not available:
                    break
                names[available[0]["assessor_id"]] = available[0]["full_name"]
                assignments.append(dict(skill_id=vacancy["skill_id"],assessor_id=available[0]["assessor_id"]))
            if len(assignments)==len(item["vacancies"]):
                proposals.append((iv,"replace",local(iv["starts_at"]),assignments))
                continue
            assignments = [dict(skill_id=v["skill_id"],assessor_id=v["withdrawn_assessor"]["id"])
                           for v in item["vacancies"] if v["withdrawn_assessor"]]
            people = [a["assessor_id"] for a in iv["assessors"] if a["status"]=="active"]
            people.extend(a["assessor_id"] for a in assignments)
            free = self.slots(iv,people,end) if len(assignments)==len(item["vacancies"]) else []
            chosen = next((local(s["starts_at"]) for s in free if local(s["starts_at"])>=end and
                all(not (other and kind=="reschedule" and other < local(s["ends_at"]) and
                    other+timedelta(minutes=prev["duration_minutes"])>local(s["starts_at"]))
                    for prev,kind,other,_ in proposals)),None)
            proposals.append((iv,"reschedule" if chosen else "ask",chosen,assignments if chosen else []))
        return self.preview("reschedule_after_withdrawal",proposals,names=names,
                            reason=p.get("reason") or "Désistement")

    def candidate(self,p):
        identifier = p["interview_id"]
        if not identifier.replace("-","").replace("_","").isalnum() or len(identifier)>40:
            return PrepareResult("invalid","Identifiant invalide.")
        iv = self.get("interviews/"+quote(identifier,safe=""))
        if iv["id"]!=identifier or iv["status"] not in ("invited","confirmed"):
            return PrepareResult("blocked","Entretien non modifiable.")
        now = datetime.now(ZONE)
        pref = preference(p["requested_message"], now.date())
        people = [a["assessor_id"] for a in iv["assessors"] if a["status"]=="active"]
        chosen = None
        if pref and not pref.expired(now):
            target = pref.earliest(now)
            options = sorted(self.slots(iv,people,target),key=lambda slot:local(slot["starts_at"]))
            for slot in options:
                start, end = local(slot["starts_at"]),local(slot["ends_at"])
                if start < target or start == local(iv["starts_at"]):
                    continue
                if (pref.period or pref.excluded is not None) and not pref.matches(start,end):
                    continue
                chosen = start
                break
        result = self.preview("candidate_reschedule_request",[(iv,"reschedule" if chosen else "clarify",chosen,[])],
                              reason="Demande du candidat · " + (pref.canonical() if pref else "à préciser"))
        if chosen and pref and not pref.matches(chosen,chosen+timedelta(minutes=iv["duration_minutes"])):
            result.card.warnings.append(f"Créneau demandé indisponible ({target.isoformat()}). Alternative proposée.")
        return result

    def preview(self, action, proposals, *, names=None, reason=""):
        changes, rows, snapshots = [], [], []
        grouped, warnings = {}, []
        names = dict(names or {})
        for iv,kind,start,assignments in proposals:
            if kind in {"replace","reschedule"}:
                change = dict(interview_id=iv["id"],version=iv["version"],option=kind,assignments=assignments)
                if kind=="reschedule":
                    change["starts_at"] = start.isoformat()
                changes.append(change)
            candidate = iv["candidate"]
            label = candidate["full_name"] or candidate["id"]
            language = iv.get("email_language") or "fr"
            blocks = grouped.setdefault(candidate["id"], {"name":label,"language":language,"sections":[],
                                                          "interviews":[],"kinds":set()})
            if blocks["language"] != language:
                return PrepareResult("blocked",f"{label} : langues d'e-mail différentes selon l'entretien. "
                                               "Traitez ces entretiens séparément.")
            blocks["sections"].append(email(iv,start,kind,language,"{{confirm_url:%s}}" % iv["id"],
                                            "{{reschedule_url:%s}}" % iv["id"],section=True))
            blocks["interviews"].append(iv["id"])
            blocks["kinds"].add(kind)
            if not (iv.get("preparation") or "").strip() or not (iv.get("location") or "").strip():
                warnings.append(f"{iv['id']} · Vérifier le lieu et les consignes de préparation.")
            names.update({a["assessor_id"]:a["assessor_name"] for a in iv["assessors"]})
            before = ", ".join(dict.fromkeys(a["assessor_name"] for a in iv["assessors"]))
            after = [a["assessor_name"] for a in iv["assessors"] if a["status"]=="active"]
            after.extend(names.get(a["assessor_id"],a["assessor_id"]) for a in assignments)
            note = {"replace":"Remplacement à horaire inchangé","reschedule":"Déplacement proposé",
                    "clarify":"Précision nécessaire, horaire inchangé","ask":"Demander les disponibilités"}[kind]
            note += f" · {iv['type']} · {iv['duration_minutes']} min · {iv.get('location') or 'Lieu à confirmer'}"
            if before:
                note += " · " + before
            if start and after:
                note += " → " + ", ".join(dict.fromkeys(after))
            rows.append(CardRow(label=f"{label} · {iv['id']}",before=local(iv["starts_at"]).isoformat(),
                after=start.isoformat() if start else None,kind=kind,note=note))
            snapshots.append([iv["id"],iv["version"],iv["application_id"],iv["starts_at"]])
        self.validate(changes)
        messages = []
        for candidate_id, item in sorted(grouped.items()):
            lang = item["language"]
            kind = ("replanning" if item["kinds"] & CHANGE_KINDS else
                    "availability_request" if "ask" in item["kinds"] else "clarification")
            messages.append(dict(candidate_id=candidate_id, interview_ids=item["interviews"], kind=kind,
                                 language=lang, subject=SUBJECTS[lang],
                                 body=envelope(item["name"],lang,item["sections"])))
        drafts = [f"{m['language'].upper()} · {m['subject']}\n{m['body']}" for m in messages]
        summary = f"{len(rows)} entretien(s) · {len(messages)} destinataire(s) · Africa/Algiers · {reason}"
        effects = [f"{len(changes)} entretien(s) modifié(s) dans le backend." if changes
                   else "Aucun entretien déplacé.",
                   f"{len(messages)} e-mail(s), un par candidat, exactement comme ci-dessous. "
                   "Les liens signés remplacent les {{…}} à l'envoi.", *drafts]
        card = PendingActionCard(action_id="",action_type=action,title="Replanification",summary=summary,
            status=ActionStatus.awaiting_confirmation,rows=rows,effects=effects,warnings=warnings,
            confirm_url="",cancel_url="")
        return PrepareResult("ready",summary,preview=dict(changes=changes,snapshots=snapshots,messages=messages,
            rows=[r.model_dump() for r in rows]),card=card)

    def replace(self, p):
        """Put another assessor on an interview the backend lists as « à replanifier » (after a withdrawal).

        The backend only allows a replacement on a vacant seat, and lists the eligible substitutes itself.
        """
        wanted = normalize(str(p.get("candidate") or ""))

        def matches(iv):
            label = normalize(iv["candidate"]["full_name"] or iv["candidate"]["id"])
            words = set(wanted.split())
            return wanted in (normalize(iv["id"]), label) or bool(words) and words <= set(label.split())

        items = [it for it in self.get("replanning") if matches(it["interview"])]
        if not items:
            if any(matches(iv) and iv["status"] in ("proposed","invited","confirmed") for iv in self.interviews()):
                return PrepareResult("blocked","Le backend ne remplace un évaluateur qu'après son désistement : "
                                               "l'entretien doit être « à replanifier ». L'évaluateur concerné doit "
                                               "d'abord se désister depuis son espace.")
            return PrepareResult("not_found","Aucun entretien à replanifier pour ce candidat.")
        if len(items) > 1:
            return PrepareResult("ambiguous","Plusieurs entretiens correspondent : lequel ?",
                                 options=[it["interview"]["id"] for it in items])
        iv, vacancies = items[0]["interview"], items[0]["vacancies"]
        if p.get("current_assessor"):
            current = normalize(str(p["current_assessor"]))
            vacancies = [v for v in vacancies if v["withdrawn_assessor"] and (
                v["withdrawn_assessor"]["id"] == p["current_assessor"]
                or normalize(v["withdrawn_assessor"]["full_name"] or "").startswith(current))]
        if not vacancies:
            return PrepareResult("not_found","Aucun poste vacant pour cet évaluateur sur cet entretien.")
        if len(items[0]["vacancies"]) > 1:
            return PrepareResult("blocked",f"{len(items[0]['vacancies'])} postes vacants sur cet entretien : "
                                           "utilisez la replanification après désistement.")
        vacancy = vacancies[0]
        new = normalize(str(p.get("new_assessor") or ""))
        found = [s for s in vacancy["suggestions"]
                 if s["assessor_id"] == p.get("new_assessor") or (new and normalize(s["full_name"]).startswith(new))]
        if not found:
            return PrepareResult("blocked",f"« {p.get('new_assessor')} » n'est pas proposé(e) par le backend pour "
                                           f"« {vacancy['skill_label']} » (compétence ou disponibilité).")
        if len(found) > 1:
            return PrepareResult("ambiguous","Plusieurs évaluateurs correspondent : lequel ?",
                                 options=[s["full_name"] for s in found])
        chosen = found[0]
        if not chosen["eligible"]:
            return PrepareResult("blocked",f"{chosen['full_name']} ne peut pas prendre ce créneau : "
                                           + ", ".join(chosen["reasons"] or ["indisponible"]) + ".")
        proposals = [(iv,"replace",local(iv["starts_at"]),
                      [dict(skill_id=vacancy["skill_id"],assessor_id=chosen["assessor_id"])])]
        return self.preview("replace_assessor",proposals,names={chosen["assessor_id"]:chosen["full_name"]},
                            reason=p.get("reason") or "Remplacement")

    def confirm(self,action):
        recompute = {"reschedule_after_withdrawal":self.withdrawal,"candidate_reschedule_request":self.candidate,
                     "replace_assessor":self.replace}[action.action_type]
        fresh = recompute(action.params)
        if fresh.status!="ready" or action.preview!=fresh.preview:
            raise StaleDataError("Nouvelle proposition requise.")
        changes, messages = action.preview["changes"], action.preview["messages"]
        moved = {c["interview_id"] for c in changes}
        with_change = [m for m in messages if moved & set(m["interview_ids"])]
        others = [m for m in messages if not moved & set(m["interview_ids"])]
        result, notes, emails = {}, [], 0
        if changes:
            body = dict(changes=changes,dry_run=False,messages=with_change)
            if with_change:
                body["approval"] = approval(self.user,action.id,with_change)
            out = self.backend._request(self.user,"POST","/evaluation/replanning/apply",
                                        headers={"Idempotency-Key":action.id},json=body)
            if out.get("applied") is not True:
                raise StaleDataError("Le backend n'a pas appliqué la replanification.")
            result["replanning"], emails = out, out.get("emails_queued", 0)
        if others:
            try:
                sent = self.backend.send_approved_messages(self.user,others,f"{action.id}.msg" if changes else action.id)
                result["messages"], emails = sent, emails + len(sent)
            except AgentError as exc:
                if not changes:
                    raise
                # The slots already moved: report the e-mail problem, never replay the replanning.
                result["messages_error"] = exc.message
                notes.append("Demandes de disponibilité non confirmées : vérifier dans « messages candidats ».")
        message = (f"{len(moved)} entretien(s) mis à jour. " if changes else "Aucun entretien déplacé. ")
        message += f"{emails} e-mail(s) mis en file d'envoi par le backend."
        card = ActionResultCard(action_id=action.id,action_type=action.action_type,status=ActionStatus.executed,
                                title="Replanification appliquée" if changes else "Message envoyé",
                                message=message,details=[r["label"] for r in action.preview["rows"]] + notes)
        return result, card
