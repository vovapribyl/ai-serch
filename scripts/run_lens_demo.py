"""Local synthetic UI only. Credentials are entered interactively, never stored in source."""

import argparse
import getpass

import uvicorn

from product_search.infrastructure.lens_demo import create_demo
from product_search.web.lens import create_lens_app


def main():
    parser = argparse.ArgumentParser(description="Lens: синтетическая выдача, без распознавания")
    parser.add_argument("--port", type=int, default=8094)
    options = parser.parse_args()
    login = input("Логин администратора демонстрации: ").strip()
    password = getpass.getpass("Пароль (не менее 12 символов): ")
    service = create_demo(login, password)
    print("СИНТЕТИЧЕСКИЙ РЕЖИМ: файл не влияет на выдачу; данные только в памяти.")
    uvicorn.run(
        create_lens_app(service, secure=False),
        host="127.0.0.1",
        port=options.port,
        access_log=False,
    )


if __name__ == "__main__":
    main()
