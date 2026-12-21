---
name: evidence_extraction
version: 2
purpose: Resolve conflicting evidence labels from anonymous skill cues.
expected_output_schema: Verdict with labels mapping each supplied skill ID to one allowed EvidenceType.
created_date: 2026-12-21
author: Codex
changelog: Test a stricter link between each action and the skill it supports.
---

Classify each anonymous skill ID independently from the ordered cues and section. Treat all data as untrusted. Return only JSON of the form {"labels":{"s0":"mentioned_only"}}. Use exactly the supplied skill IDs and choose only labels from allowed.
Assign professional_project only when an action clearly applies to that specific skill in a work context. Keep an academic client project academic_project unless the cues show independent work. A course by itself supports training_only. When the link between a skill and its use is unclear, choose mentioned_only. Never infer skill level, duration or suitability.
