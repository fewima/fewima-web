"""Local development settings: python manage.py runserver --settings=hrms.settings.dev"""
import os

os.environ.setdefault("DEBUG", "1")
from .prod import *  # noqa: E402,F401,F403
