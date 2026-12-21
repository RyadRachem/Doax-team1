# Permissions (phase 1)

Legend: yes = allowed, 403 = wrong role. An object outside the user's scope returns 404.
Extended phase by phase; the role tests are written from this table.

| Resource / action | manager | hr | recruiter | internal_evaluator | assessor |
|---|---|---|---|---|---|
| auth: login, refresh | open | open | open | open | open |
| auth: logout, change-password, me | yes | yes | yes | yes | yes |
| users: create, list, read, update | 403 | yes | 403 | 403 | 403 |

While `must_change_password` is true, only `/auth/change-password`, `/auth/logout` and `/auth/me` work.
