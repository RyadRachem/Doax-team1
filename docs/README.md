# Doxa CV import v1.0 — proposal for backend review

Fadoua's extraction pipeline will produce one profile per CV version. The backend owns the candidate, application, job and document records. This proposal defines the JSON exchanged between services. The backend team chooses its own tables.

## Decisions needed before the five-CV pilot

1. Can the backend provide a private mapping from PDF SHA-256 to application ID and document ID for five CVs? Include one row per application, even when the same PDF is reused. If the database is empty, agree on a seed manifest with job and application associations first. Never infer these from a filename, name or email.
2. Can the backend accept the proposed route, string IDs and fields? Please flag naming differences or required fields. Confirm the service authentication mechanism and who may import.
3. Can the backend return the four official IDs in the receipt? Confirm whether a revised CV gets a new document ID and how corrections to an existing extraction should be reviewed.

## Proposed exchange

An authenticated service sends one `POST /api/internal/candidates/import` per linked CV. See [sample request](request.example.json) and [sample receipt](response.example.json). Both are synthetic. The example digest is a placeholder. [Request schema](request.schema.json) and [response schema](response.schema.json) use JSON Schema Draft 2020-12.

The backend checks authorization, verifies document ownership and matches the lowercase SHA-256 against the original PDF bytes. It resolves the job and candidate from the application. The client cannot supply a candidate or job override.

| Outcome | Proposed response |
|---|---|
| First successful import | 201 with imported receipt |
| Same application, document, digest and identical normalized profile | 200 with unchanged receipt and the same IDs |
| Invalid or missing service credentials | 401 |
| Insufficient permission | 403 |
| Unknown or inaccessible association | 404 |
| Different digest or changed extraction for an already imported version | 409 for review, no silent overwrite |
| Invalid payload | 422 with field paths and error codes, no input values |

Write all related records in a single transaction. Enforce uniqueness on application ID plus document ID. A shared digest can save extraction work across applications but must never merge candidates or grant access.

## Mapping guidance

| Request field | Suggested storage and meaning |
|---|---|
| profile.contact | Restricted candidate contact fields. Preserve verified backend edits. Keep out of search indexes, LLM prompts and logs. |
| application_id, document_id, document_sha256 | Link an application to the correct CV version. |
| document_language | Detected document language, e.g. fr, en or unknown. Separate from languages the candidate lists. |
| profile.education, experiences, projects | CV-specific lists. Internships use experiences.kind. Partial dates use YYYY or YYYY-MM. Only explicit ongoing roles use present. |
| profile.skills, technologies, certifications, languages | Reported items. A skill name alone does not demonstrate professional experience. |
| profile.skill_evidence | Multiple entries per skill allowed. Page numbers start at 1. Chunk IDs are local to a document. Require an exact quote on the stated page before import. Confidence refers to extraction reliability. |
| profile.estimated_experience_months, stated_seniority | Leave unknown values null. Do not infer seniority from age or graduation year. |
| profile.quality_flags | Mark partial or uncertain extraction for review. Exclude unverifiable quotes. |

Missing optional scalars mean unknown. Empty lists mean no entries extracted. Neither should erase verified records. Do not include birth dates, age, gender, nationality, photographs or raw CV text. Schema validation rejects unexpected keys but cannot sanitize free text. Review free text before any transfer.

## Pilot acceptance

Import five linked CVs, compare the stored information against each source, then repeat the import. Verify stable IDs, no duplicate records and no access across jobs. Include an unknown contact field, a missing value and a mismatched document as negative tests. A missing optional value should be accepted. The other two must fail without a partial write.

The proposal is ready for review. No endpoint is assumed to exist yet.
