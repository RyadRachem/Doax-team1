"""Render only validated skill checks. Never send source lines or applicant IDs to the gateway."""
import json
import re

from app.core.gateway import GatewayError
from app.guardrails import output_check
from app.llm import BudgetExhausted
from app.prompts.loader import load_prompt


def answer(call, rows, client=None):
    fr = bool(re.search(r"\b(qui|pourquoi|quel\w*|poste|avec|des|les|trouve|cherche|en|pour|sur|utilise)\b",
                         call.question,re.I))
    phrases = {
        "met": ("Professional evidence supports", "Expérience professionnelle documentée pour"),
        "weak": ("Evidence is insufficient to verify the requirement for",
                 "Preuves insuffisantes pour vérifier le critère"),
        "missing": ("No evidence found for","Aucune preuve trouvée pour"),
        "review": ("Manual review required for","Vérification manuelle requise pour"),
    }
    sentences, references, gaps = [], [], []
    for row in rows:
        for check in row["checks"]:
            skill, status = check["skill"], check["status"]
            sentence = f"{phrases[status][int(fr)]} {skill}."
            ref = []
            if "citation" in check:
                cite = check["citation"]
                ref = [f"p{len(references)+1}"]
                references.append({"application_id":row["application_id"],"ref":ref[0],**cite})
            sentences.append((row["application_id"],sentence,ref))
            if status in ("missing","weak"):
                gaps.append(dict(criterion=skill,status=status,explanation=sentence,chunk_ids=ref))
    empty = "Aucune preuve trouvée." if fr else "No evidence found."
    explanation = " ".join(f"{app} — {text}" + (f" [{ids[0]}]" if ids else "")
                           for app,text,ids in sentences) or empty
    if gaps:
        explanation += (" Ces lacunes concernent le CV, pas les capacités de la personne." if fr else
                        " Missing CV evidence does not establish a lack of ability.")
    output_check(explanation)
    response = dict(answer=explanation,citations=references,source="local")
    if not client or not sentences:
        return response
    # Let the model order anonymous verified claims. Only the local renderer attaches IDs.
    gap_mode = call.tool == "why_not"
    if gap_mode and not gaps:
        return response
    prompt = load_prompt("why_not" if gap_mode else "answer_writer")
    clauses = {f"s{i}":text for i,(_,text,_) in enumerate(sentences)}
    order = []
    def validate(text):
        data = json.loads(text)
        if not isinstance(data,dict):
            raise ValueError("Unverified response")
        if gap_mode:
            items = data.get("gaps")
            if not isinstance(items,list) or len(items)!=len(gaps):
                raise ValueError("Missing gaps")
            remaining = list(range(len(gaps)))
            positions = [i for i,(_,text,_) in enumerate(sentences)
                         if any(g["explanation"]==text for g in gaps)]
            for item in items:
                index = next((i for i in remaining if gaps[i]==item),None)
                if index is None:
                    raise ValueError("Invalid gap")
                order.append(positions[index])
                remaining.remove(index)
            order.extend(i for i in range(len(sentences)) if i not in positions)
        else:
            keys = data.get("answer")
            if not isinstance(keys,str) or sorted(keys.split())!=sorted(clauses):
                raise ValueError("Invalid claim order")
            order.extend(int(k[1:]) for k in keys.split())
            refs = [{"chunk_id":k,"quotation":clauses[k]} for k in keys.split()]
            if data.get("citations")!=refs or data.get("no_evidence") is not False:
                raise ValueError("Unverified citation")
    try:
        client.call(prompt_name=prompt.name,prompt_version=prompt.version,
                    user_input=json.dumps({"task":"Prioritize the clearest gaps first. Preserve every field in each gap.",
                                           "gaps":gaps} if gap_mode else {
                        "task":"Prioritize strongest evidence first. Answer with all claim IDs separated by spaces. "
                               "Cite each ID and its exact claim in answer order.",
                        "claims":clauses}),validate=validate)
        lines = [f"{app} — {text}" + (f" [{ids[0]}]" if ids else "") for app,text,ids in sentences]
        response["answer"] = " ".join(lines[i] for i in order) + explanation[len(" ".join(lines)):]
        response["source"] = "model_ordered"
    except (GatewayError,BudgetExhausted,ValueError):
        response["source"] = "local_fallback"
    return response
