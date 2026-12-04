from app.config import Settings
from app.store import JsonStore


def main():
    settings = Settings()
    settings.validate_deployment()
    store = JsonStore(
        settings.absolute(settings.seed_file),
        settings.absolute(settings.runtime_file),
        settings.demo_password,
    )
    print(f"Demo runtime ready: {store.runtime}")


if __name__ == "__main__":
    main()
