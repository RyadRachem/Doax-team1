# Endpoint checklist (phase 1)

Auth = authentication, Own = ownership/assignment, Stage = workflow stage. "n/a" = not applicable by design.

| Endpoint | Auth | Role | Own | Stage | Input validation | Errors | Tests |
|---|---|---|---|---|---|---|---|
| GET /health | open | n/a | n/a | n/a | n/a | 503 | test_health_ok_and_open, test_database_unavailable_gives_503 |
| POST /auth/login | open, rate limited | n/a | n/a | n/a | strict body | 401, 422, 429 | test_login_*, test_failed_login_is_audited_with_masked_email |
| POST /auth/refresh | refresh token | n/a | own family | n/a | strict body | 401, 422 | test_refresh_* |
| POST /auth/logout | JWT (pending ok) | any | own tokens | n/a | strict body | 401, 422 | test_logout_* |
| POST /auth/change-password | JWT (pending ok) | any | self | n/a | strict body, min length | 401, 422 | test_change_password_*, test_must_change_password_* |
| GET /auth/me | JWT (pending ok) | any | self | n/a | n/a | 401 | test_me_and_missing_or_bad_token |
| POST /users | JWT | hr | n/a | n/a | strict, email, role enum | 401, 403, 409, 422 | test_hr_creates_user_*, test_duplicate_email_conflict, test_create_user_validation_422 |
| GET /users | JWT | hr | n/a | n/a | page, page_size, role, is_active | 401, 403, 422 | test_list_pagination_and_filters |
| GET /users/{id} | JWT | hr | n/a | n/a | n/a | 401, 403, 404 | test_get_unknown_user_404 |
| PATCH /users/{id} | JWT | hr | n/a | n/a | strict, version | 401, 403, 404, 409, 422 | test_update_with_version_and_stale_conflict, test_hr_cannot_lock_themselves_out |

## Phase 2

| Endpoint | Auth | Role | Own | Stage | Input validation | Errors | Tests |
|---|---|---|---|---|---|---|---|
| POST /requests | JWT | manager | creates own | n/a | strict, partial allowed | 401, 403, 422 | test_manager_creates_incomplete_draft, test_only_manager_creates_requests, test_invalid_payloads_422 |
| GET /requests | JWT | manager, hr, recruiter, internal_evaluator | SQL scope | n/a | page, status, stage, sort allowlist | 401, 403, 422 | test_list_is_scoped_filtered_sorted_paginated, test_list_bad_params_422, test_assessor_sees_no_requests_and_is_refused |
| GET /requests/{id} | JWT | same | SQL scope, 404 | n/a | n/a | 401, 403, 404 | test_other_manager_cannot_see_or_edit_404, test_assignment_is_per_role_* |
| PATCH /requests/{id} | JWT | manager | owner, 404 | draft or returned | strict, version | 401, 403, 404, 409, 422 | test_update_*, test_cannot_edit_after_submission |
| POST /requests/{id}/submit | JWT | manager | owner, 404 | draft or returned | version; completeness | 401, 403, 404, 409, 422 + email | test_incomplete_submit_*, test_identical_missing_list_*, test_changed_missing_list_*, test_smtp_failure_*, test_format_errors_send_no_email |
| GET /requests/{id}/versions | JWT | manager, hr, recruiter, internal_evaluator | SQL scope | n/a | n/a | 404 | test_return_needs_comment_then_loop_back_to_manager |
| GET /requests/{id}/tracking | JWT | manager, hr | SQL scope | n/a | n/a | 403, 404 | test_tracking_* |
| GET, POST /requests/{id}/comments | JWT | manager, hr | SQL scope | any | non-blank body | 403, 404, 422 | test_comments_between_manager_and_hr |
| POST /requests/{id}/review/approve | JWT | hr | all | submitted | version | 403, 404, 409 | test_hr_approves, test_manager_cannot_review_own_request_403, test_review_* |
| POST /requests/{id}/review/return | JWT | hr | all | submitted | version, comment required | 403, 409, 422 | test_return_needs_comment_then_loop_back_to_manager |
| POST /requests/{id}/review/reject | JWT | hr | all | submitted | version, code from fixed list, text | 403, 409, 422 | test_reject_requires_code_and_text_and_is_final, test_database_refuses_rejected_without_reason |
| POST /assignments | JWT | hr | n/a | request approved | strict, role match, period | 403, 404, 409, 422 | test_assignment_validation, test_overlapping_*, test_only_hr_manages_assignments |
| GET /assignments | JWT | any | HR all, others own | n/a | paging, filters | 401, 422 | test_listing_assignments_* |
| PATCH /assignments/{id} | JWT | hr | n/a | n/a | version, end after start | 403, 404, 409, 422 | test_expired_assignment_removes_access, test_update_assignment_version_and_unknown |
