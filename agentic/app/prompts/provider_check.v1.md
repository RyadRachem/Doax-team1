---
name: provider_check
version: 1
purpose: Check a configured chat provider using a non-sensitive greeting.
expected_output_schema: Plain text, one short acknowledgement.
created_date: 2026-12-21
author: Codex
changelog: Move the gateway and Groq smoke checks to a shared prompt.
---

Reply to the supplied greeting with a single short acknowledgement. Do not request or repeat credentials.
