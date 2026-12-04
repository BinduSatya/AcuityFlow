from app.config import Settings
from app.store import open_store


def main():
    settings = Settings()
    settings.validate_deployment()
    with open_store(settings):
        if settings.database_url:
            print("PostgreSQL demo runtime ready")
        else:
            print(f"Demo runtime ready: {settings.absolute(settings.runtime_file)}")


if __name__ == "__main__":
    main()
