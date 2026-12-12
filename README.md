# DroneHire

DroneHire is a modular, server-rendered Django project for a drone-hiring
platform. It provides a shared home page, role-based account registration, and
placeholder areas for operators, jobs, bookings, reviews, messaging, and clients.

## Features

- Django 5.2 project with a SQLite development database
- Shared Drishti design system, layout, and navigation in `templates/` and `static/`
- Modular Django applications for the platform domains
- Role-based account registration for clients and creators
- Email OTP verification for registration and login
- Email OTP password reset with expiring, single-use verification codes
- Branded HTML and plain-text OTP emails through Resend SMTP
- Django admin at `/admin/`
- Environment-based Django settings for local and production use
- Placeholder pages ready for models, views, forms, and workflows

## Technology

- Python 3.10 or later
- Django 5.2
- SQLite 3
- HTML and CSS templates

## Project structure

```text
DroneHire/
|-- config/          # Project settings, root URLs, WSGI, and ASGI
|-- accounts/        # Account and authentication functionality
|-- operators/       # Drone operator profiles and services
|-- jobs/            # Drone job listings and opportunities
|-- bookings/        # Job bookings and scheduling
|-- reviews/         # Ratings and feedback
|-- messaging/       # Conversations and messages
|-- panel/           # Shared home page
|-- clients/         # Client profiles
|-- templates/       # Shared and application templates
|-- static/          # Shared stylesheet and design tokens
|-- .env.example     # Example local environment configuration
|-- manage.py        # Django command-line entry point
|-- requirements.txt # Python dependencies
`-- README.md
```

## Prerequisites

Before setup, install:

- [Python 3.10 or later](https://www.python.org/downloads/)
- Git

Verify Python:

```powershell
python --version
```

## Local setup

From a terminal in the repository directory:

### 1. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3. Configure environment variables

Local development uses a built-in development secret key and debug mode.
Email delivery uses Resend and requires a Resend API key and a verified sender
address. In Resend, add and verify a domain, configure its requested DNS
records, and create an API key. Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set your Resend API key and sender address. Django loads `.env`
automatically at startup; `.env` is ignored by Git and should not be committed.
The project uses certifi's current CA bundle to validate Resend's SMTP TLS
certificate.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Insecure local-development key | Django signing key |
| `DJANGO_DEBUG` | `true` | Enables Django debug mode |
| `DJANGO_ALLOWED_HOSTS` | Empty | Comma-separated hostnames, for example `localhost,127.0.0.1` |
| `RESEND_API_KEY` | Empty | Resend API key, used as the SMTP password |
| `RESEND_FROM_EMAIL` | Empty | Sender address on a verified Resend domain |

The `.env.example` file contains all environment variables used by the
project. For production, provide these values through the hosting platform's
environment configuration instead of committing `.env`.

### 4. Prepare the database

```powershell
python manage.py migrate
```

This creates `db.sqlite3` in the project root.

### 5. Start the development server

```powershell
python manage.py runserver
```

Open:

- Home page: http://127.0.0.1:8000/
- Django admin: http://127.0.0.1:8000/admin/

The server watches for code changes and reloads automatically.

## Application routes

| Area | URL |
| --- | --- |
| Home | `/` |
| Account registration | `/accounts/register/` |
| Sign in | `/accounts/login/` |
| Password reset | `/accounts/password-reset/` |
| Operators | `/operators/` |
| Jobs | `/jobs/` |
| Bookings | `/bookings/` |
| Reviews | `/reviews/` |
| Messaging | `/messaging/` |
| Clients | `/clients/` |
| Admin | `/admin/` |

Account registration lets a person choose whether to hire a creator or register
as a creator, then collects their name, Swedish city, email, and password.
An email OTP must be verified before the account is created and signed in.
Sign-in also requires verifying an email OTP. Administrator access is created
separately with Django's `createsuperuser` command.

Password reset does not require signing in. The reset request sends a six-digit
code to the account email; it expires after 10 minutes and allows at most five
verification attempts. Registration, login, and password-reset OTP emails are
sent through Resend. The sender address must belong to a domain verified in
Resend. Set `RESEND_API_KEY` and `RESEND_FROM_EMAIL` in the same shell before
starting Django. Do not commit the API key or share it publicly. The project
does not load a `.env` file automatically.

## Create an administrator

Create a Django superuser to access the admin area:

```powershell
python manage.py createsuperuser
```

Enter the requested username, email address, and password, then open
http://127.0.0.1:8000/admin/.

## Common Django commands

Check project and configuration issues:

```powershell
python manage.py check
```

Create migration files after changing a model:

```powershell
python manage.py makemigrations
```

Apply pending migrations:

```powershell
python manage.py migrate
```

Run tests:

```powershell
python manage.py test
```

Open Django's interactive shell:

```powershell
python manage.py shell
```

Collect static files for a production deployment:

```powershell
python manage.py collectstatic
```

The shared design system stylesheet is in `static/css/main.css`. Django serves
it automatically during development; deployments should collect it with
`python manage.py collectstatic` and configure static-file hosting.

## Database reset

The SQLite database is for local development. To reset it, stop the server and
remove `db.sqlite3`, then recreate the schema:

```powershell
python manage.py migrate
```

Do not remove or reset the database in a shared or production environment.

## Production notes

For a production deployment:

1. Set `DJANGO_DEBUG=false`.
2. Set a unique, long `DJANGO_SECRET_KEY`.
3. Set `DJANGO_ALLOWED_HOSTS` to the exact comma-separated hostnames.
4. Replace SQLite and add a production database only if required.
5. Configure HTTPS, static-file hosting, media storage, logging, and backups.
6. Use a production WSGI or ASGI server instead of `runserver`.

`runserver` is intended for development only.

When debug mode is disabled, Django settings reject the built-in development
secret key. Production configuration must provide `DJANGO_SECRET_KEY`.

## Troubleshooting

### `python` is not recognized

Install Python and enable Python or its launcher on `PATH`. Use `py` instead
of `python` on Windows if needed:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

### PowerShell blocks virtual-environment activation

Allow scripts for the current PowerShell process:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Module or migration errors

From the repository root, confirm the virtual environment is active and run:

```powershell
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate
```
