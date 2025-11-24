from flask import Flask,send_from_directory, request
import requests
import json
import re
import os
from datetime import datetime

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


#npm install -g localtunnel
#1. Запускаем Flask 2.заходим в косноль -> lt --port 5000 --subdomain myamobot
app = Flask(__name__)

#-----Для отправки траскрибации в тг--------
#TELEGRAM_CHAT_ID = 852267346
#TELEGRAM_BOT_TOKEN = "8178702870:AAGjWdlkavOxy3GVykeWngecjjMwFRkViiE"

AUDIO_FOLDER = os.path.join(os.path.dirname(__file__), "audio_files")
os.makedirs(AUDIO_FOLDER, exist_ok=True)



def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": text})

def is_lead_add(form):
    return any(key.startswith("leads[add]") for key in form.keys())

def is_lead_note(form):
    return any(key.startswith("leads[note]") for key in form.keys())


@app.route("/amo-webhook", methods=["POST"])
def amo_webhook():
    form = request.form.to_dict()
    print("=== RAW FORM DATA ===")
    # print(form)

    # 1) Создание сделки
    if is_lead_add(form):
        print(">>> СОБЫТИЕ: Создана сделка")
        lead_id = form.get("leads[add][0][id]")
        name = form.get("leads[add][0][name]")
        print("ID сделки:", lead_id)
        print("Название:", name)
        return "lead_add_ok"

    # 2) Добавлено примечание
    if is_lead_note(form):
        print(">>> СОБЫТИЕ: Добавлено примечание")
        lead_id = form.get("leads[note][0][note][element_id]")
        note_type = form.get("leads[note][0][note][note_type]")
        text_raw = form.get("leads[note][0][note][text]")
        timestamp_str = form.get("leads[note][0][note][timestamp_x]")

        if timestamp_str:
            # Преобразуем datetime → timestamp
            dt = datetime.strptime(timestamp_str, "%Y-%m-%d %H:%M:%S")
            timestamp_unix = int(dt.timestamp())

        text_dict = json.loads(text_raw)

        link = text_dict["LINK"]
        uniq =  str(timestamp_unix) +"_"+ text_dict["UNIQ"]
        if link:
            filename = f"{uniq}.mp3"
            local_path = download_audio_file(link, filename)

            if local_path:
                print("Аудиофайл успешно скачан.")

        print("ID сделки:", lead_id)
        print("Тип примечания:", note_type)
        print("Текст примечания:",  text_raw)
        return "note_ok"
    

def download_audio_file(url, filename):
    """
    Скачивает аудио по прямой ссылке и сохраняет его в /audio_files
    """
    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()

        filepath = os.path.join(AUDIO_FOLDER, filename)

        with open(filepath, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

        print(f"Файл сохранён: {filepath}")
        return filepath

    except Exception as e:
        print("Ошибка при скачивании файла:", e)
        return None


if __name__ == "__main__":
    app.run(port=5000)
