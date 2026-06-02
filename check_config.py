from master.core.config import settings
print("API_KEY:", repr(settings.api_key))
print("DB_HOST:", settings.database.host)
