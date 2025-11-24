# processing.py
import whisper
import torch
import torchaudio
import time
from pyannote.audio import Pipeline
from pyannote.audio.pipelines.utils.hook import ProgressHook
from config import USE_AUTH_TOKEN_HUGGING_FACE

def format_timestamp(seconds):
    minutes = int(seconds // 60)
    sec = int(seconds % 60)
    return f"{minutes}:{sec:02}"


def find_bucket(speakers, time_point):
    for i, speaker in enumerate(speakers):
        if speaker[0] <= time_point <= speaker[1]:
            return i
    return None


def get_speaker_list(diarization):
    speaker_list = []
    speaker_dict = {}

    for segment, track, speaker in diarization.itertracks(yield_label=True):
        if speaker not in speaker_dict:
            role = "Сотрудник" if len(speaker_dict) == 0 else "Клиент"
            speaker_dict[speaker] = role
        speaker_list.append([segment.start, segment.end, speaker_dict[speaker]])

    return speaker_list


def label_transcriptions(transcription, speakers):
    labeled_transcriptions = []
    agent_text = ""  # Текст сотрудника с таймкодами
    client_text = ""  # Текст клиента с таймкодами

    for segment in transcription["segments"]:
        segment_median = (segment["start"] + segment["end"]) / 2
        speaker_index = find_bucket(speakers, segment_median)

        if speaker_index is None:
            test_points = [
                segment["start"] + (segment["end"] - segment["start"]) * ratio
                for ratio in [0.25, 0.75, 0.95]
            ]
            for point in test_points:
                speaker_index = find_bucket(speakers, point)
                if speaker_index is not None:
                    break

        if speaker_index is not None:
            speaker_label = speakers[speaker_index][2]

            labeled_transcriptions.append({
                "timestamp": [segment["start"], segment["end"]],
                "text": f"{speakers[speaker_index][2]}: {segment['text']}",
                "speaker_label": speakers[speaker_index][2]
            })

            # Сохраняем в текстовые переменные с таймкодами
            if speaker_label.lower() == "сотрудник":
                agent_text += f"{segment['text']}\n"
            elif speaker_label.lower() == "клиент":
                client_text += f"{segment['text']}\n"

    return {
        "all": labeled_transcriptions,
        "agent": agent_text,
        "client": client_text
    }

# def preprocess_audio(input_path: str, output_path: str, sample_rate: int = 16000):
#     """
#     Предобрабатывает аудио:
#     - удаляет тишину по краям
#     - нормализует громкость
#     - снижает шум
#     - сохраняет WAV в нужном формате
#     """
#     # Загрузка и удаление тишины
#     audio = AudioSegment.from_file(input_path)
#     #trimmed_audio = effects.strip_silence(audio, silence_len=500, silence_thresh=-40)

#     # Нормализация громкости
#     normalized_audio = effects.normalize(audio)

#     # Временный WAV
#     temp_path = "temp_normalized.wav"
#     normalized_audio.export(temp_path, format="wav")

#     # Шумоподавление
#     y, sr = librosa.load(temp_path, sr=sample_rate)
#     y_denoised = nr.reduce_noise(y=y, sr=sr, prop_decrease=1.0, time_mask_smooth_ms=100, freq_mask_smooth_hz=200)

#     # Сохраняем финальный обработанный WAV
#     torchaudio.save(output_path, torch.tensor(y_denoised).unsqueeze(0), sample_rate=sr)

#     os.remove(temp_path)


def transcribe_with_diarization(audio_path, whisper_model_path, hf_token,prompt="Это диалог между сотрудником арены виртуальной реальности Аназер Ворлд и клиентом."):
    #torch.cuda.empty_cache()

    # Настройки для оптимизации CUDA
    # torch.backends.cudnn.benchmark = True
    # torch.backends.cuda.matmul.allow_tf32 = True
    # torch.backends.cudnn.allow_tf32 = True

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    try:
        model = whisper.load_model(whisper_model_path)
        model.eval()  # Переключаем в режим вывода
        print(f"Модель успешно загружена на {device}")
    except Exception as e:
        print(f"Ошибка загрузки модели: {e}")
        return None
    # processed_path = "processed.wav"
    # preprocess_audio(audio_path, processed_path)

    waveform, sample_rate = torchaudio.load(audio_path)

    diarization_pipeline = Pipeline.from_pretrained(
        "pyannote/speaker-diarization-3.1",
        use_auth_token=USE_AUTH_TOKEN_HUGGING_FACE
    )

    with ProgressHook() as hook:
        diarization = diarization_pipeline(
            {"waveform": waveform, "sample_rate": sample_rate},
            num_speakers=2,
            hook=hook
        )

    print(diarization)
    start_time = time.time()
    result = model.transcribe(
        audio_path,
        language="ru",
        beam_size=5,
        word_timestamps=False,
        initial_prompt=prompt,
        condition_on_previous_text=True
    )
    print(result['text'])
    # with torch.amp.autocast('cuda', dtype=torch.float16), torch.no_grad():
    #     result = model.transcribe(
    #         audio_path,
    #         language="ru",
    #         initial_prompt=prompt,
    #         word_timestamps=False,  # Включаем тайминги для слов
    #         condition_on_previous_text=True  # Учитываем контекст
    #     )

    end_time = time.time()
    print(f"Время транскрибации: {end_time - start_time:.2f} секунд")

    speaker_list = get_speaker_list(diarization)
    print(speaker_list)
    labeled_transcriptions = label_transcriptions(result, speaker_list)


    # Формируем чистый текст
    full_text = ""
    for trans in labeled_transcriptions["all"]:
        ts = f"[{format_timestamp(trans['timestamp'][0])} - {format_timestamp(trans['timestamp'][1])}]"
        full_text += f"{trans['text']} {ts}\n"
    
    dialog_text = format_chat_dialog(labeled_transcriptions)

    return result["text"],dialog_text, full_text

def format_chat_dialog(labeled_transcriptions):
    """
    Преобразует массив сегментов в форматированный диалог.

    Формат:
    [00:01 - 00:04] Сотрудник:
        Добрый день...

    Возвращает готовую строку.
    """

    def sec_to_timestamp(sec):
        """Преобразование секунд → mm:ss"""
        minutes = int(sec // 60)
        seconds = int(sec % 60)
        return f"{minutes:02d}:{seconds:02d}"

    output_lines = []

    for item in labeled_transcriptions.get("all", []):
        start, end = item["timestamp"]
        role = item["speaker_label"]
        text = item["text"]

        # Убираем "Сотрудник: ..." дубль в тексте (если Whisper его добавил)
        if text.startswith(role + ":"):
            text = text[len(role) + 1:].strip()

        # Формирование блока
        output_lines.append(
            f"[{sec_to_timestamp(start)} - {sec_to_timestamp(end)}] {role}:\n"
            f"    {text}\n"
        )

    return "\n".join(output_lines)


# # Проверка CUDA
# device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
# print("="*50)
# print("Диагностика CUDA:")
# print(f"PyTorch версия: {torch.__version__}")
# print(f"CUDA доступна: {torch.cuda.is_available()}")
# if torch.cuda.is_available():
#     print(f"CUDA версия: {torch.version.cuda}")
#     print(f"GPU: {torch.cuda.get_device_name(0)}")

# audio_path = "./audio/1min 26sec.mp3"
# result,labeled_text, full_text = transcribe_with_diarization(
#     audio_path=audio_path,
#     whisper_model_path="C:/Users/123/.cache/whisper/large-v2.pt",
#     hf_token=USE_AUTH_TOKEN_HUGGING_FACE
# )

# print(labeled_text)

# print(full_text)