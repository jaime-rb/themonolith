# Profiles without password

Profiles identify a learner on this device. They **are not authentication**:
there is no password, email, recovery flow or permission system. Anyone with
access to the computer can open any profile. The purpose is data separation,
not access control.

## Model

`users` stores:

| Field | Purpose |
| --- | --- |
| `id` | Internal key used by every learning table |
| `username` | Stable technical slug derived from the name, unique (`ana`, `ana-2`) |
| `display_name` | Visible name, editable, 2–40 characters |
| `avatar_color` | One of seven palette colours |
| `preferred_level` | Practice level applied when the profile is selected |
| `target_exam` | Reserved for the exam objective |
| `last_active_at` | Updated on selection |
| `archived_at` | Hides the profile from the picker without deleting data |

## Session

1. `POST /api/profiles` or `POST /api/profiles/{id}/select` sets a cookie.
2. The cookie value is `"{user_id}.{issued_at}.{signature}"`, signed with
   HMAC-SHA256.
3. It is `HttpOnly`, `SameSite=Lax`, `Path=/`, valid for 180 days and
   `Secure` when `CAMBRIDGE_SESSION_COOKIE_SECURE=true`.
4. The secret comes from `CAMBRIDGE_SESSION_SECRET`. If absent, the backend
   generates one and stores it in `database/session.secret` (mode 0600,
   gitignored). Changing the secret invalidates all existing cookies.
5. `get_current_profile()` verifies the signature, expiry and that the profile
   exists and is not archived. It returns 401 otherwise.
6. A tampered signature, a forged id or an expired token is rejected.

The frontend never sends a user id. `fetch` uses `credentials: "include"` and the
Vite dev server proxies `/api`, so the cookie is same-origin.

## Isolation rules

- Every endpoint that reads or writes learning data depends on
  `get_current_profile`.
- Queries filter by the resolved `user_id`; nothing is trusted from the body.
- Deleting a profile removes its attempts, errors, progress, review schedule
  and sessions.
- The last remaining profile cannot be deleted or archived.
- Archiving keeps the data and hides the profile.

## Endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/profiles` | Non-archived profiles with attempt counts |
| GET | `/api/profiles/me` | `{profile: {...} | null}`; never 401 |
| GET | `/api/profiles/palette` | Available avatar colours |
| POST | `/api/profiles` | Create and select |
| PATCH | `/api/profiles/{id}` | Rename, recolour, change level, archive/unarchive |
| POST | `/api/profiles/{id}/select` | Switch active profile |
| POST | `/api/profiles/clear` | Remove the cookie |
| DELETE | `/api/profiles/{id}` | Delete profile and its data |

## Migration from the single-user version

`5028c9e177d4` adds `avatar_color`, `last_active_at` and `archived_at`, backfills
the colour, and enforces `NOT NULL`. The existing `local` user becomes the first
profile and keeps its history; the first request without a cookie now lands on
the profile picker instead of using a hardcoded id.

## Evolution path

When the product becomes multiuser, replace profile selection with real
authentication (email magic link or OAuth). The isolation key stays `user_id`,
so statistics, attempts and progress need no structural change.
