from dotenv import load_dotenv
import os
import io
import sys
import time
import urllib.request
import subprocess
import wave
import contextlib


load_dotenv()
api_id = os.getenv('CLOVA_TTS_API_KEY_ID')
api_key = os.getenv('CLOVA_TTS_API_KEY')


def naver_api(tts_text):

    try:
        encText = urllib.parse.quote(tts_text)
        data = "speaker=nara&volume=0&speed=0&pitch=0&format=mp3&text=" + encText
        url = "https://naveropenapi.apigw.ntruss.com/tts-premium/v1/tts"
        request = urllib.request.Request(url)
        request.add_header("X-NCP-APIGW-API-KEY-ID", api_id)
        request.add_header("X-NCP-APIGW-API-KEY", api_key)

        start_time = time.time()

        response = urllib.request.urlopen(request, data=data.encode('utf-8'))
        rescode = response.getcode()

        if rescode == 200:
            response_body = response.read()
            end_time = time.time()
            elapsed_time = end_time - start_time

            with open('/home/hdc/h1/tts.wav', 'wb') as f:
                f.write(response_body)
            with contextlib.closing(wave.open('/home/hdc/h1/tts_stereo.wav', 'rb')) as f:
                frames = f.getnframes()
                rate = f.getframerate()
                duration = frames / float(rate)


            speaker_num = os.getenv('SPEAKER_NUM')
            subprocess.run([
                'ffmpeg', '-y', '-i', '/home/hdc/h1/tts.wav',
                "-ac", '2', '/home/hdc/h1/tts_stereo.wav',
                "-loglevel", "quiet"
            ])
            # print(f"TTS 스테레오 파일 저장 완료 (소요 시간: {time.time() - start_time :.2f}초)")

            subprocess.run([
                'aplay', '-D', f'plughw:{speaker_num},0',
                "/home/hdc/h1/tts_stereo.wav"
            ])
            # print(f"TTS 스테레오 재생 완료 (소요 시간: {time.time() - start_time :.2f}초)")
        else:
            print("Error Code:", rescode)

    except Exception as e:
        print("TTS Error:", e)
    return duration
