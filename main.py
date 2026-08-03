import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from app import create_app  # noqa: E402

app = create_app()


def main():
    app.run(debug=True)


if __name__ == "__main__":
    main()
