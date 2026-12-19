# Security

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's **Report a vulnerability** button on the
repository's Security tab, not in a public issue. Include steps to reproduce. You should get a
reply within a week.

## How the app treats submitted code

Submissions are untrusted input. The app parses them and never runs them.

- **Uploads:** size limit, secure file names, ZIP checks for path traversal, absolute paths,
  symbolic links, encryption, entry count and expanded size (including archives that lie about
  their size).
- **Git:** HTTPS only, host allow-list, no credentials in URLs, no interactive prompts,
  `protocol.file.allow=never`, no symlinks, a total time limit and a size cap. Branch/tag/commit
  names are checked against a strict pattern, so they cannot inject git options or refspecs.
  `.git` is deleted after the history is read.
- **Access tokens** (only when `ALLOW_GIT_TOKENS=1`): passed to git through `GIT_CONFIG_*`
  environment variables as an auth header for that host only. They never appear in a command
  line, URL, log line or the database, and are dropped after the clone. Turning this on means your
  users trust your server with their tokens.
- **Static analysers:** ruff and bandit read the files; they do not import or execute them.
- **Models:** admins cannot upload model files (unpickling runs code); they upload training CSVs.
- **Web:** hashed passwords, CSRF protection on every form, role checks on every route,
  open-redirect-safe login redirects.

## Deploying

- Set a random `SECRET_KEY`.
- Remove or change the demo accounts (`dev@`, `qa@`, `admin@test.com`), whose passwords are
  public.
- Run behind a WSGI server (the Docker image uses gunicorn) and HTTPS.
