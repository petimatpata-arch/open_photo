import re
import time
from io import BytesIO

import requests
import vk_api
from vk_api.longpoll import VkLongPoll, VkEventType
from vk_api.utils import get_random_id

TOKEN = "vk1.a.Vi4tfI8nzxKmnVV6VuEXQQbgaN6hl9zdjJujZcRuMgqO2D1boILyfgynfIQ72gAq_r8TFG30_X7Ny82s1KLRK1-6PKL3lo05svaec1KR8RkbBUNOZzzTDsmLNjgON-a8Y9iS1YnvPIal3TQ1f9gMwxZnQG_l0y7aNWrGih-KCQHz30GXfN_PCVAodJhZwj-LEKPPEEgOJaEDxQu_WV7upw"
GROUP_ID = 241192928  # ID вашей группы без знака "-", например: 123456789

# Убираем хвостовые знаки препинания/скобки, которые часто прилипают к URL в тексте
URL_RE = re.compile(r"https?://[^\s]+[^\s.,!?)\]}\"']", re.IGNORECASE)

VK_API_VERSION = "5.199"
LONGPOLL_MODE = 2 | 8 | 64 | 128


def create_session():
    return vk_api.VkApi(token=TOKEN, api_version=VK_API_VERSION)


def create_longpoll(session):
    return VkLongPoll(session, group_id=GROUP_ID, wait=25, mode=LONGPOLL_MODE)


def find_image_url(url: str):
    """
    Если ссылка ведёт не на сам файл, пытается найти URL картинки в HTML.
    Возвращает кортеж (image_url, response) — если исходный ответ уже был
    картинкой, response можно переиспользовать и не скачивать её повторно.
    """
    response = requests.get(url, timeout=20, allow_redirects=True)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "").lower()
    if "image" in content_type:
        return response.url, response

    html = response.text
    patterns = [
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
    ]

    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1), None

    raise ValueError("По этой ссылке не удалось найти изображение.")


def download_image(url: str):
    """Скачивает изображение и возвращает BytesIO."""
    image_url, cached_response = find_image_url(url)

    if cached_response is not None:
        response = cached_response
    else:
        response = requests.get(image_url, timeout=30, allow_redirects=True)
        response.raise_for_status()

    content_type = response.headers.get("Content-Type", "").lower()
    if "image" not in content_type:
        raise ValueError("Ссылка не ведёт на изображение.")

    extension = "jpg"
    if "png" in content_type:
        extension = "png"
    elif "gif" in content_type:
        extension = "gif"
    elif "webp" in content_type:
        extension = "webp"
    elif "bmp" in content_type:
        extension = "bmp"

    buffer = BytesIO(response.content)
    buffer.name = f"photo.{extension}"
    return buffer


def send_photo_back(vk, peer_id: int, image_url: str):
    """Скачивает фото и отправляет в VK."""
    photo_data = download_image(image_url)
    upload = vk_api.VkUpload(vk)

    uploaded = upload.photo_messages(photos=[photo_data])
    if not uploaded:
        raise RuntimeError("Не удалось загрузить фото в VK.")

    photo = uploaded[0]
    attachment = f"photo{photo['owner_id']}_{photo['id']}"

    vk.messages.send(
        peer_id=peer_id,
        attachment=attachment,
        random_id=get_random_id(),
    )


def main():
    session = create_session()
    longpoll = create_longpoll(session)
    vk = session.get_api()

    print("Бот запущен. Отправьте ссылку на изображение.")

    while True:
        try:
            for event in longpoll.listen():
                if event.type != VkEventType.MESSAGE_NEW:
                    continue

                text = (event.text or "").strip()
                if not text:
                    continue

                urls = URL_RE.findall(text)
                if not urls:
                    continue

                peer_id = getattr(event, "peer_id", None) or event.user_id
                for url in urls:
                    try:
                        send_photo_back(vk, peer_id, url)
                    except Exception as exc:
                        vk.messages.send(
                            peer_id=peer_id,
                            message=f"Не удалось загрузить фото: {exc}",
                            random_id=get_random_id(),
                        )

        except Exception as exc:
            print(f"Ошибка Long Poll: {exc}. Переподключаюсь через 5 секунд...")
            time.sleep(5)
            try:
                session = create_session()
                longpoll = create_longpoll(session)
                vk = session.get_api()
            except Exception as reconnect_exc:
                print(f"Не удалось переподключиться: {reconnect_exc}")


if __name__ == "__main__":
    if TOKEN == "PASTE_YOUR_COMMUNITY_TOKEN_HERE":
        raise SystemExit("Сначала вставьте токен сообщества в TOKEN.")
    if GROUP_ID == 0:
        raise SystemExit("Сначала укажите GROUP_ID вашей группы.")

    main()