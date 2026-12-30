from app.main import create_app
from app.database.connection import DB_PATH


DEMO_DB_PATH = DB_PATH.parent / "demo_day16.db"

if not DEMO_DB_PATH.is_file():
    raise RuntimeError(
        "Demo database missing. Run "
        "python -m scripts.initialize_demo first."
    )

app = create_app(
    db_path=DEMO_DB_PATH,
    offline_demo=True,
)