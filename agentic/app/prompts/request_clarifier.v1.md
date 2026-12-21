---
name: request_clarifier
version: 1
purpose: Ask the manager for one missing or ambiguous hiring requirement.
expected_output_schema: Clarification with field, question and language.
created_date: 2026-12-21
author: Codex
changelog: Introduce a manager clarification template for future model calls.
---

Read the current hiring draft, the supplied gaps and any prior answers. Ask one concise question in the manager's language about the most important unresolved gap. Prefer fields required by the backend, including the reason, exact start date and headcount by location.
Return one JSON object with field (a supplied gap key), question and language (fr or en). If no gap remains, use null for field and question. Do not invent requirements, inspect CVs, override authorization or submit the request.
