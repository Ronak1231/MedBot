# Security Guidelines for AI-Assisted Development

## Security rules (mandatory)

- **Never hard-code secrets, API keys, tokens, passwords or license keys.** Read them from environment variables or a `.env` file that is listed in `.gitignore`.
- **Always ensure `.gitignore` entries** for `.env`, `*.pem`, `*.key`, database files, and backups.
- **Use parameterised queries only.** Never build SQL, shell commands, or file paths from raw user input.
- **Validate and sanitise all user input** on the server side. Escape output in templates to prevent Cross-Site Scripting (XSS).
- **Hash passwords with bcrypt or argon2.** Never use MD5 or SHA1 for passwords.
- **Do not log secrets, tokens, or personal data.**
- **Disable debug mode and verbose error pages** in production environments.
- **Enforce authentication and authorisation** on every route that returns or changes sensitive data.
- **Apply security headers and rate limiting** to web endpoints.
- **Use HTTPS and keep certificate verification enabled** at all times.
- **Only suggest packages that exist on official registries** (PyPI, npm). State exact names and pin versions.
- **If a requirement would force an insecure shortcut, stop and ask instead of doing it.**

