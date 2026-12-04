# DroneHire

DroneHire is a server-rendered Django project organized into independent
applications:

- `accounts` - user accounts and authentication
- `operators` - drone operators and their profiles
- `jobs` - work opportunities
- `bookings` - job reservations and scheduling
- `reviews` - ratings and feedback
- `messaging` - conversations and messages
- `panel` - shared landing page and dashboard entry point
- `clients` - client profiles

Each application owns its Django app configuration and URL routes. Shared
server-rendered templates live in `templates/`.

## Local setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open `http://127.0.0.1:8000/` for the home page. The Django admin is available
at `/admin/`; create an administrator with `python manage.py createsuperuser`.

Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, and comma-separated
`DJANGO_ALLOWED_HOSTS` environment variables for deployment. The built-in
secret key fallback is for local development only.
