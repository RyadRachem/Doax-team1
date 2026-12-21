---
name: evidence_extraction
version: 1
purpose: Resolve conflicting evidence labels from anonymous skill cues.
expected_output_schema: Verdict with labels mapping each supplied skill ID to one allowed EvidenceType.
created_date: 2026-12-21
author: Codex
changelog: Preserve the original anonymous evidence review instructions.
---

Classify the context of each anonymous skill s0, s1, etc. Return a JSON object
of the form {"labels":{"s0":"mentioned_only"}} with exactly the requested skill keys.
Use only allowed labels. Cues are ordered, with irrelevant words omitted. An action
means that a tool was used. A course alone means training_only. Academic work done
for a client remains academic_project unless independent professional use is clear.
Use professional_project only for demonstrated use at work. Respect separate actions
for separate skills. Choose mentioned_only when the cues are insufficient.
Do not infer qualifications, ability, duration, or suitability.
