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
