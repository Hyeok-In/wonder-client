import requests, json

def naver_recognize_speech_ncloud_long(path):
    # url = "https://clovaspeech-gw.ncloud.com/external/v1/9362/bb9833eab83ee65f51629bb3d913c81e0f184961b12e4918950cdc5fe88ea366/recognizer/upload"
    url = "https://clovaspeech-gw.ncloud.com/external/v1/4069/2f4fe92ea3262c74faa3946fe679c01e648a417cef27b99791e830fb85da966d/recognizer/upload"
    headers = {
            # 'X-CLOVASPEECH-API-KEY': 'b612f3f4dca5490d9f37a2e9153892b5'
            'X-CLOVASPEECH-API-KEY': 'bfc7e320bf964a8483c8f8b46e17dc71'
        }

    params = {
        "language": "ko-KR",
        "completion": "sync",
        "callback": "",
        "fullText": True
    }

    # 요청 전송
    with open(path, 'rb') as media_file:
        files = {
            'media': media_file,
            'params': (None, json.dumps(params), 'application/json')
        }
        response = requests.post(url, headers=headers, files=files)
    # 결과 출력
    stt_result = json.loads(response.text)
    print('stt_result : ', stt_result['text'])
    return stt_result['text']

