"""Development server: python -m toneget.web (127.0.0.1:$TONEGET_PORT, default 8081)."""

from toneget import config
from toneget.web.app import create_app


def main() -> None:
    port = config.web_port()
    app = create_app()
    print(f"Tonal - Muscle Memory dashboard on http://127.0.0.1:{port}  (DB: {app.config['DB_PATH']})")
    # load_dotenv=False: Flask would otherwise read .env (which may hold Tonal
    # credentials) whenever python-dotenv happens to be installed.
    app.run(host="127.0.0.1", port=port, load_dotenv=False)


if __name__ == "__main__":
    main()
